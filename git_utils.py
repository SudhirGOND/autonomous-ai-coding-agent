from datetime import datetime, timezone
import os
import subprocess


def _run_git(repo_dir: str, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=os.path.abspath(repo_dir),
        capture_output=True,
        text=True,
        timeout=15,
    )


def is_git_repo(repo_dir: str) -> bool:
    try:
        res = _run_git(repo_dir, ["rev-parse", "--is-inside-work-tree"])
        return res.returncode == 0 and res.stdout.strip() == "true"
    except Exception:
        return False


def create_repair_branch(repo_dir: str, prefix: str = "ai-repair") -> tuple[bool, str]:
    """Create and check out a new branch for safe agent edits."""
    if not is_git_repo(repo_dir):
        return False, "Not a git repository; skipping branch creation."

    status = _run_git(repo_dir, ["status", "--porcelain"])
    if status.returncode == 0 and status.stdout.strip():
        return False, "Working tree has uncommitted changes; skipping automatic branch creation."

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    branch_name = f"{prefix}/{stamp}"
    res = _run_git(repo_dir, ["checkout", "-b", branch_name])
    if res.returncode != 0:
        return False, f"Failed to create branch {branch_name}: {res.stderr.strip()}"
    return True, branch_name


def get_git_diff(repo_dir: str) -> str:
    """Return unstaged + staged git diff for modified tracked files."""
    if not is_git_repo(repo_dir):
        return ""
    res = _run_git(repo_dir, ["diff"])
    if res.returncode != 0:
        return ""
    return res.stdout.strip()
