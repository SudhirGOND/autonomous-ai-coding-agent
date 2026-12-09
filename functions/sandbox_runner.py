from dataclasses import dataclass
import os
import shutil
import subprocess
import sys


DEFAULT_DOCKER_IMAGE = "aiagent-sandbox:latest"


@dataclass
class SandboxResult:
    mode_used: str
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    fallback_reason: str | None = None


def check_docker_ready(image: str = DEFAULT_DOCKER_IMAGE) -> tuple[bool, str]:
    """Return (ready, reason) indicating whether Docker daemon and sandbox image are available."""
    if not shutil.which("docker"):
        return False, "docker CLI not found in PATH"

    try:
        info = subprocess.run(
            ["docker", "image", "inspect", image],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if info.returncode != 0:
            err = (info.stderr or info.stdout or "image inspect failed").strip().splitlines()[0]
            return False, f"Docker image '{image}' unavailable ({err})"
        return True, "ready"
    except Exception as e:
        return False, f"Docker check failed: {e}"


def run_in_sandbox(
    working_directory: str,
    command: list[str],
    mode: str = "auto",
    timeout: int = 30,
    docker_image: str = DEFAULT_DOCKER_IMAGE,
) -> SandboxResult:
    """Execute a command inside an isolated Docker container or local subprocess fallback.

    mode:
      - 'docker': require Docker isolation; fail clearly if Docker/image is unavailable.
      - 'local': run directly in a local subprocess scoped to working_directory.
      - 'auto': use Docker if daemon + image are ready, otherwise fall back to 'local'.
    """
    working_dir_abs = os.path.abspath(working_directory)
    fallback_reason: str | None = None

    use_docker = False
    if mode in ("docker", "auto"):
        ready, reason = check_docker_ready(docker_image)
        if ready:
            use_docker = True
        elif mode == "docker":
            return SandboxResult(
                mode_used="docker",
                returncode=1,
                stdout="",
                stderr=(
                    f"Docker sandbox required but unavailable: {reason}.\n"
                    f"Build it with: docker build -t {docker_image} -f Dockerfile.sandbox ."
                ),
            )
        else:
            fallback_reason = reason
    elif mode != "local":
        return SandboxResult(
            mode_used="none",
            returncode=1,
            stdout="",
            stderr=f"Invalid sandbox mode: {mode}",
        )

    if use_docker:
        # Map 'python' inside container to python3/python in image
        container_cmd = ["python", *command[1:]] if command and command[0] == sys.executable else command
        docker_cmd = [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--memory=512m",
            "--cpus=1.0",
            "--pids-limit=64",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-v",
            f"{working_dir_abs}:/workspace",
            "-w",
            "/workspace",
            docker_image,
            *container_cmd,
        ]
        try:
            proc = subprocess.run(
                docker_cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return SandboxResult(
                mode_used="docker",
                returncode=proc.returncode,
                stdout=proc.stdout,
                stderr=proc.stderr,
            )
        except subprocess.TimeoutExpired as e:
            return SandboxResult(
                mode_used="docker",
                returncode=124,
                stdout=e.stdout or "",
                stderr=f"Docker execution timed out after {timeout}s",
                timed_out=True,
            )

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    local_cmd = [sys.executable, *command[1:]] if command and command[0] == "python" else command
    try:
        proc = subprocess.run(
            local_cmd,
            cwd=working_dir_abs,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        return SandboxResult(
            mode_used="local",
            returncode=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            fallback_reason=fallback_reason,
        )
    except subprocess.TimeoutExpired as e:
        return SandboxResult(
            mode_used="local",
            returncode=124,
            stdout=e.stdout or "",
            stderr=f"Local sandbox execution timed out after {timeout}s",
            timed_out=True,
            fallback_reason=fallback_reason,
        )
