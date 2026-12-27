import json
import os
import subprocess
import sys
from datetime import date
from unittest.mock import Mock, call

import pytest

from m7 import llm, run


@pytest.fixture
def saved_run(tmp_path):
    config = {
        "exchange": "india", "exchanges": ["BSE", "NSE"],
        "model": "claude-opus", "prompt_variant": "v3_expert",
        "thinking_tokens": 8000, "effort": "high",
        "start_year": 2022, "end_year": 2023,
        "pairs_per_rebalance": 3, "rebalance_frequency": "annual",
        "timestamp": "2024-01-02T03:04:05",
    }
    (tmp_path / "config.json").write_text(json.dumps(config))
    return tmp_path


@pytest.fixture
def cli(saved_run, monkeypatch):
    runner_dir = saved_run / ".m7-runner"
    runner_dir.mkdir()
    stub = saved_run / "claude"
    stub.write_text(
        '#!/bin/sh\n'
        'printf "%s\\n" "$@" > flags\n'
        'cat >> prompts\n'
        """echo '{"result":"PICK: X"}'\n"""
    )
    stub.chmod(0o755)
    monkeypatch.setenv("HOME", str(saved_run))
    monkeypatch.setenv("PATH", str(saved_run) + os.pathsep + os.environ["PATH"])
    monkeypatch.delenv("TS_API_KEY", raising=False)

    def invoke(module, *args):
        return subprocess.run(
            [sys.executable, "-m", module, *args, saved_run],
            check=True, text=True, stdout=subprocess.PIPE,
        ).stdout

    return invoke


def test_resume_with_saved_pairs_and_stub_cli(saved_run, cli):
    pairs = [
        {
            "pair_id": name, "rebalance_date": "2022-01-01",
            "stock_x": {"metrics": {"P/E": pe}}, "stock_y": {"metrics": {"P/E": 15}},
            "forward_return_x": 0.1, "forward_return_y": 0.0,
            "difficulty": "medium", "winner": "X",
        }
        for name, pe in [("done", 10), ("failed", 11), ("new", 12)]
    ]
    (saved_run / "pairs.json").write_text(json.dumps(pairs))
    config_path = saved_run / "config.json"
    original = config_path.read_bytes()
    log = saved_run / "llm_calls.jsonl"
    log.write_text(
        '{"pair_id":"failed","error":"timeout","latency_ms":3000}\n'
        '{"pair_id":"done","pick":"Y","model":"claude-opus","prompt_variant":"v3_expert"}'
    )
    previous = log.read_bytes()

    output = cli("m7.run", "--resume")
    assert "india (BSE, NSE)" in output
    assert "2022-2023 | Pairs/date: 3" in output
    assert config_path.read_bytes() == original
    results = json.loads((saved_run / "results.json").read_text())
    assert results["config"] == json.loads(original)
    assert results["llm_results_count"] == 3
    assert log.read_bytes().startswith(previous)
    calls = llm.load_llm_results(log)
    assert [r["pair_id"] for r in calls] == ["failed", "done", "failed", "new"]
    assert [r["pick"] for r in calls[2:]] == ["X", "X"]
    runner_dir = saved_run / ".m7-runner"
    flags = (runner_dir / "flags").read_text().splitlines()
    for flag, value in [("--model", "opus"), ("--effort", "high"), ("--max-thinking-tokens", "8000")]:
        assert flags[flags.index(flag) + 1] == value
    assert "--system-prompt" in flags
    assert "Which anonymized stock" in (runner_dir / "prompts").read_text()

    summary = (saved_run / "summary.json").read_bytes()
    assert json.loads(summary)["n_pairs"] == 3
    assert json.loads(summary)["model"] == "claude-opus"
    cli("m7.analyze")
    report = (saved_run / "report.md").read_bytes()
    cli("m7.run", "--resume")
    assert llm.load_llm_results(log) == calls
    cli("m7.run", "--evaluate")
    cli("m7.analyze")
    assert (saved_run / "summary.json").read_bytes() == summary
    assert (saved_run / "report.md").read_bytes() == report


def test_resume_with_external_pairs_keeps_saved_settings(saved_run, cli):
    source = saved_run / "external.json"
    source.write_text('[{"difficulty":"hard"}]')
    output = cli("m7.run", "--pairs-only", "--model", "claude-haiku", "--prompt", "v2_cot",
                 "--pairs-file", source, "--resume")
    assert "Model: claude-opus | Prompt: v3_expert" in output
    assert json.loads((saved_run / "pairs.json").read_text()) == json.loads(source.read_text())


def test_resume_before_pairs_were_saved(saved_run, monkeypatch):
    fetch = Mock()
    generate = Mock(return_value=[])
    monkeypatch.setattr(run, "fetch_and_cache", fetch)
    monkeypatch.setattr(run, "generate_pairs", generate)
    monkeypatch.setattr(sys, "argv", [
        "m7.run", "--resume", str(saved_run), "--pairs-only", "--verbose", "--api-key", "test",
    ])
    run.main()

    exchanges = ["BSE", "NSE"]
    fetch.assert_called_once_with(exchanges, 2022, 2023, api_key="test", verbose=True)
    assert generate.call_args_list == [
        call(fetch.return_value, date(year, 1, 1), exchanges, n_pairs=3, verbose=True)
        for year in (2022, 2023)
    ]
    assert (saved_run / "pairs.json").is_file()


@pytest.mark.parametrize("contents", [None, "{", "{}", "[]"])
def test_resume_requires_readable_config(tmp_path, contents, monkeypatch):
    path = tmp_path / "config.json"
    if contents is not None:
        path.write_text(contents)
    source = tmp_path / "external.json"
    source.write_text("[]")
    monkeypatch.setattr(sys, "argv", [
        "m7.run", "--resume", str(tmp_path), "--pairs-file", str(source), "--pairs-only",
    ])
    with pytest.raises(SystemExit, match="config.json"):
        run.main()
    assert not (tmp_path / "pairs.json").exists()
    assert (path.read_text() if path.exists() else None) == contents


def test_retry_until_a_pair_has_a_valid_pick(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "_find_claude", lambda: "stub")
    log = tmp_path / "llm_calls.jsonl"
    log.write_text(
        '{"pair_id":"ok","pick":"Y"}\n'
        '{"pair_id":"ok","error":"late error"}\n'
        '{"pair_id":"bad","pick":null,"parse_error":"empty response"}\n'
        '{"pair_id":"missing"}\n'
        'incomplete line'
    )
    pairs = [{"pair_id": pid} for pid in ("ok", "bad", "missing")]
    invoke = Mock(side_effect=[
        {"pair_id": "bad", "error": "timeout"},
        {"pair_id": "missing", "pick": "Y"},
        {"pair_id": "bad", "pick": "X"},
    ])
    monkeypatch.setattr(llm.LLMRunner, "_call_claude", invoke)
    for _ in range(3):
        runner = llm.LLMRunner("claude-haiku", "v1_direct", tmp_path)
        results = runner.run(pairs)
    assert invoke.call_args_list == [call(pairs[1]), call(pairs[2]), call(pairs[1])]
    assert any(r.get("error") == "timeout" for r in llm.load_llm_results(log))
    assert {row["pair_id"]: row["pick"] for row in results} == {
        "ok": "Y", "bad": "X", "missing": "Y",
    }
