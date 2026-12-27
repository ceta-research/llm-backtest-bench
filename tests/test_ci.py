import subprocess
import sys
from pathlib import Path

import pytest
import yaml


@pytest.fixture
def workflow():
    path = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"
    return yaml.safe_load(path.read_text())


@pytest.fixture
def job(workflow):
    return workflow["jobs"]["check"]


def test_checks_pull_request_head(workflow, job):
    assert workflow["on"] == "pull_request"
    checkout = next(
        s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@")
    )
    assert checkout["with"]["ref"] == "${{ github.event.pull_request.head.sha }}"
    assert checkout["with"]["persist-credentials"] is False


def test_read_only_hosted_runner(workflow, job):
    assert job["runs-on"].startswith("ubuntu-")
    assert job.get("permissions", workflow["permissions"]) == {"contents": "read"}
    assert "secrets" not in str(workflow).lower()


def check_command(job, module):
    assert not job.get("continue-on-error")
    for step in job["steps"]:
        args = step.get("run", "").split()
        if args[:3] == ["python", "-m", module]:
            assert not step.get("continue-on-error")
            return [sys.executable, *args[1:]]
    pytest.fail(f"Missing check for {module}")


@pytest.mark.parametrize("package", ["lib", "m7"])
def test_syntax_error_fails_until_fixed(job, tmp_path, package):
    command = check_command(job, "compileall")
    for directory in ("lib", "m7"):
        (tmp_path / directory).mkdir()
    source = tmp_path / package / "example.py"
    source.write_text("def broken(:\n")
    assert subprocess.run(command, cwd=tmp_path).returncode == 1
    source.write_text("value = 1\n")
    subprocess.run(command, cwd=tmp_path, check=True)


def test_discovers_new_failing_tests(job, tmp_path):
    command = check_command(job, "pytest")
    (tmp_path / "tests").mkdir()
    test = tmp_path / "tests/test_example.py"
    test.write_text("def test_example():\n    assert False\n")
    result = subprocess.run(command, cwd=tmp_path)
    assert result.returncode == pytest.ExitCode.TESTS_FAILED
    test.write_text("def test_example():\n    assert True\n")
    subprocess.run(command, cwd=tmp_path, check=True)
