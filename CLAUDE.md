# CLAUDE.md

## Before you change anything

- The data step needs `TS_API_KEY`: export it or pass `--api-key`. No code reads `.env`. When present it holds credentials: never quote it.
- Every model run costs Claude subscription time. The four full runs took about 14 hours for 13,200 calls (`RESULTS.md`). Start one only when asked, and try changes with `--pairs 5 --start-year 2024 --end-year 2025` first.

<!-- shared:public-rules v3. Every public repo of ours carries this block word for word; change it in all of them at once, never in one repo alone. -->
## Rules for every change

- Never commit a server address, or anything else that isn't meant to be public.
- Treat the default branch as released code: it can reach users without a further step.
- One copy of everything. Never copy a block of code: reuse it, or move it into a shared helper. Instructions follow the same rule: each rule lives in one file and other files point to it, so nothing can drift apart. Keep files and functions small, and write a code comment only where the code needs one.
<!-- /shared:public-rules -->

## What this is

llm-backtest-bench benchmarks LLMs on financial signal generation. Its one experiment, M7, shows Claude two anonymized stocks with 15 metrics each, asks which will return more over 6 months, and scores the answers against 14 heuristic baselines. [README.md](README.md) holds the results summary, usage examples and flag table.

## Layout

- `m7/`: the M7 package. The README's "Project Structure" says what each module does. `python3 -m m7.run` is the CLI. `python3 -m m7.analyze` compares finished runs, or writes `report.md` into one.
- `lib/`: backtest helpers. `m7` imports only `lib/ts_client.py` (the TradingStudio API client) and `lib/data_utils.py`.
- `RESULTS.md` is the full M7 write-up, `RESEARCH.md` the literature review, `METHODOLOGIES.md` the plan for experiments M1 to M10.
- `data/` (parquet cache) and `outputs/runs/<run>/` (one folder per run) are gitignored. Both are created under the current directory, so run everything from the repo root.

## Setup from a fresh clone

The README asks for Python 3.10 or later; these steps use 3.11. From the repo root:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

- Model runs need the `claude` CLI installed and logged in, and the `~/.m7-runner/CLAUDE.md` persona from the README's "Runner Directory" section.
- `--evaluate <run_dir>` and `python3 -m m7.analyze <run_dir>...` need neither the key nor the CLI.

## Tests and CI gates

The [Python checks workflow](.github/workflows/ci.yml) compiles `lib` and `m7` and runs pytest on each pull request's head commit. The checks don't need an API key.

To repeat the checks locally, [create and activate the venv](#setup-from-a-fresh-clone) and run the workflow's `run` steps from the repo root. The install step includes pytest and PyYAML, which aren't runtime dependencies.

For a local CLI smoke test, run `python3 -m m7.run --help`.

This checks the data and pair steps and makes no LLM calls (not run here: needs `TS_API_KEY`):

```bash
python3 -m m7.run --exchange us --pairs-only --pairs 10 --start-year 2024 --end-year 2025 --verbose
```

## How changes ship

Merging to `main` doesn't build or deploy anything. No code writes `README.md` or `RESULTS.md`. Edit their numbers by hand from run outputs.

## Gotchas

- `m7/llm.py` runs `claude` with `cwd` set to `~/.m7-runner` (`CLI_RUNNER_DIR`), so benchmark calls load that folder's persona and never this file. Keep `CLI_RUNNER_DIR` and the `cwd=` argument as they are.
- If `~/.m7-runner` is missing, every LLM call fails and is logged as an error.
- `--resume` reads nothing back from the run's `config.json`. Pass the original `--model`, `--prompt`, `--thinking-tokens` and `--effort` again, or the remaining pairs run on the defaults. The README's resume example omits them.
- `--resume` treats every pair in `llm_calls.jsonl` as done, failed calls included. Delete the error lines to retry those pairs.
- Without `--pairs-file`, `--resume` runs the data step again for the `--exchange` and year flags given (default US, 2015 to 2025) and needs `TS_API_KEY`. `--resume <run_dir> --pairs-file <run_dir>/pairs.json` skips it.
- The cache in `data/` expires after 24 hours (`CACHE_MAX_AGE_HOURS` in `m7/data.py`), and a later run fetches everything again. The README's "Data" section gives the sizes.
- `model_id` in `m7/config.py` is only a label in the results. The CLI gets the alias `haiku`, `sonnet` or `opus`, so the model called is whatever the installed CLI maps that alias to.
- `BLOG_POST.md` and `REDDIT_POST.md` are post drafts that quote the M7 numbers. Update them only when asked.
- The `lib/` docstrings describe strategy folders (`qarp/`, `piotroski/`), a `fetch_data()` and a `METHODOLOGY.md` that aren't in this repo.
- `.venv/` isn't in `.gitignore`. Keep it out of commits.
