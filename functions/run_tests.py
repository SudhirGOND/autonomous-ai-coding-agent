import importlib.util
import os
import re
import sys

from functions.path_utils import resolve_safe_path
from functions.sandbox_runner import check_docker_ready, run_in_sandbox


def _has_pytest_installed() -> bool:
    return importlib.util.find_spec("pytest") is not None


def _will_use_docker(sandbox_mode: str) -> bool:
    if sandbox_mode == "docker":
        return True
    if sandbox_mode == "auto":
        ready, _ = check_docker_ready()
        return ready
    return False


def _build_test_command(
    working_dir_abs: str,
    test_target: str | None,
    runner: str,
    use_docker: bool = False,
) -> list[str]:
    chosen = runner
    if chosen == "auto":
        if use_docker:
            chosen = "pytest"
        elif test_target and os.path.basename(test_target) == "tests.py":
            chosen = "unittest"
        elif os.path.isfile(os.path.join(working_dir_abs, "tests.py")) and not _has_pytest_installed():
            chosen = "unittest"
        elif _has_pytest_installed():
            chosen = "pytest"
        else:
            chosen = "unittest"

    if chosen == "pytest":
        cmd = [sys.executable, "-m", "pytest", "-v", "--tb=short"]
        if test_target:
            cmd.append(test_target)
        return cmd

    # unittest
    if test_target:
        return [sys.executable, "-m", "unittest", test_target, "-v"]
    return [sys.executable, "-m", "unittest", "discover", "-v"]


def _summarize_test_output(combined: str, returncode: int) -> str:
    ran_match = re.search(r"Ran (\d+) tests? in", combined)
    pytest_match = re.findall(r"(\d+)\s+(passed|failed|error|errors|skipped)", combined)
    status = "PASSED" if returncode == 0 else "FAILED"
    parts = [f"Status: {status} (exit_code={returncode})"]
    if ran_match:
        parts.append(f"unittest_ran={ran_match.group(1)}")
    elif pytest_match:
        summary = ", ".join(f"{cnt} {lbl}" for cnt, lbl in pytest_match)
        parts.append(f"pytest_summary=({summary})")
    return " | ".join(parts)


def run_tests(
    working_directory: str,
    test_target: str | None = None,
    runner: str = "auto",
    sandbox_mode: str = "auto",
    timeout: int = 30,
) -> str:
    """Run the repository's test suite inside the configured sandbox and return structured results."""
    try:
        working_dir_abs = os.path.realpath(working_directory)
        if test_target:
            target_abs, err = resolve_safe_path(working_directory, test_target)
            if err:
                return err
            if not os.path.exists(target_abs):
                return f'Error: Test target "{test_target}" does not exist'

        if runner not in ("auto", "pytest", "unittest"):
            return f'Error: Invalid runner "{runner}". Choose auto, pytest, or unittest.'

        use_docker = _will_use_docker(sandbox_mode)
        cmd = _build_test_command(working_dir_abs, test_target, runner, use_docker=use_docker)
        res = run_in_sandbox(
            working_directory=working_dir_abs,
            command=cmd,
            mode=sandbox_mode,
            timeout=timeout,
        )

        combined = "\n".join(p for p in [res.stdout, res.stderr] if p).strip()
        summary = _summarize_test_output(combined, res.returncode)
        sandbox_note = f"Sandbox: {res.mode_used}"
        if res.fallback_reason:
            sandbox_note += f" (fallback: {res.fallback_reason})"

        if len(combined) > 8000:
            combined = combined[:4000] + "\n... [output truncated] ...\n" + combined[-3500:]

        return f"{summary}\n{sandbox_note}\n\n{combined}".strip()
    except Exception as e:
        return f"Error running tests: {e}"


schema_run_tests = {
    "type": "function",
    "function": {
        "name": "run_tests",
        "description": (
            "Execute the repository's test suite (pytest or unittest) inside an isolated sandbox "
            "(Docker when available, or scoped local subprocess) to verify failures and confirm fixes."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "test_target": {
                    "type": "string",
                    "description": "Optional specific test file or directory relative to working directory.",
                },
                "runner": {
                    "type": "string",
                    "enum": ["auto", "pytest", "unittest"],
                    "description": "Test framework to use (default 'auto').",
                },
            },
        },
    },
}
