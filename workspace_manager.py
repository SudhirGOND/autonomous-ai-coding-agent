import difflib
import io
import os
import posixpath
import shutil
import tempfile
import time
import uuid
import zipfile

from functions.path_utils import IGNORED_DIRS, resolve_safe_path

UPLOAD_ROOT = os.path.join(tempfile.gettempdir(), "aiagent_uploads")
MAX_FILES_LIST = 500
MAX_ZIP_FILES = 300
MAX_ZIP_UNCOMPRESSED_BYTES = 20 * 1024 * 1024  # 20 MB
MAX_SNAPSHOT_FILE_BYTES = 512 * 1024  # 512 KB


def list_workspace_files(repo_dir: str, max_files: int = MAX_FILES_LIST) -> list[dict]:
    """List regular files inside repo_dir, ignoring build/venv/vcs directories."""
    repo_abs = os.path.abspath(repo_dir)
    if not os.path.isdir(repo_abs):
        raise FileNotFoundError(f"Directory does not exist: {repo_dir}")

    items: list[dict] = []
    for root, dirs, files in os.walk(repo_abs):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
        for filename in sorted(files):
            full_path = os.path.join(root, filename)
            rel_path = os.path.relpath(full_path, repo_abs).replace("\\", "/")
            try:
                size = os.path.getsize(full_path)
            except OSError:
                size = 0
            items.append(
                {
                    "path": rel_path,
                    "size": size,
                    "is_python": filename.endswith(".py"),
                }
            )
            if len(items) >= max_files:
                return items
    return items


def read_workspace_file(repo_dir: str, rel_path: str, max_chars: int = 50000) -> str:
    """Safely read a workspace file for UI preview."""
    target_abs, err = resolve_safe_path(repo_dir, rel_path)
    if err:
        raise PermissionError(err)
    if not os.path.isfile(target_abs):
        raise FileNotFoundError(f'File not found: "{rel_path}"')
    with open(target_abs, "r", encoding="utf-8", errors="replace") as f:
        content = f.read(max_chars)
        if f.read(1):
            content += f"\n... [Truncated at {max_chars} characters]"
    return content


def snapshot_workspace(repo_dir: str) -> dict[str, str]:
    """Capture text contents of files in repo_dir for diff computation without Git."""
    repo_abs = os.path.abspath(repo_dir)
    snap: dict[str, str] = {}
    for item in list_workspace_files(repo_abs):
        if item["size"] > MAX_SNAPSHOT_FILE_BYTES:
            continue
        full_path = os.path.join(repo_abs, item["path"])
        try:
            with open(full_path, "r", encoding="utf-8") as f:
                snap[item["path"]] = f.read()
        except (UnicodeDecodeError, OSError):
            continue
    return snap


def compute_snapshot_diff(repo_dir: str, original_snapshot: dict[str, str]) -> str:
    """Compute unified diff comparing current workspace files against original_snapshot."""
    current = snapshot_workspace(repo_dir)
    all_paths = sorted(set(original_snapshot.keys()) | set(current.keys()))
    diffs: list[str] = []

    for path in all_paths:
        before = original_snapshot.get(path, "")
        after = current.get(path, "")
        if before == after:
            continue
        diff_lines = list(
            difflib.unified_diff(
                before.splitlines(),
                after.splitlines(),
                fromfile=f"a/{path}",
                tofile=f"b/{path}",
                lineterm="",
            )
        )
        if diff_lines:
            diffs.extend(diff_lines)

    return "\n".join(diffs)


def _sanitize_upload_relpath(raw_name: str) -> str | None:
    normalized = raw_name.replace("\\", "/").lstrip("/")
    if not normalized or normalized.endswith("/"):
        return None
    cleaned = posixpath.normpath(normalized)
    if cleaned in (".", "..") or cleaned.startswith("../") or posixpath.isabs(cleaned):
        return None
    parts = cleaned.split("/")
    if any(part in IGNORED_DIRS or part == ".." for part in parts):
        return None
    return cleaned


def create_upload_workspace(files: list[tuple[str, bytes]]) -> tuple[str, str, dict[str, str]]:
    """Create an isolated temp workspace from uploaded files or a single .zip archive.

    Includes Zip-Slip protection, file count caps, and uncompressed size limits.
    Returns (upload_id, workspace_dir, original_snapshot).
    """
    if not files:
        raise ValueError("No files uploaded.")

    os.makedirs(UPLOAD_ROOT, exist_ok=True)
    upload_id = uuid.uuid4().hex[:12]
    workspace_dir = os.path.join(UPLOAD_ROOT, upload_id)
    os.makedirs(workspace_dir, exist_ok=True)

    total_bytes = 0
    written_count = 0

    for raw_name, payload in files:
        if raw_name.lower().endswith(".zip"):
            try:
                zf = zipfile.ZipFile(io.BytesIO(payload))
            except zipfile.BadZipFile as e:
                raise ValueError(f"Invalid zip archive '{raw_name}': {e}") from e

            with zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    rel_path = _sanitize_upload_relpath(info.filename)
                    if not rel_path:
                        continue
                    written_count += 1
                    if written_count > MAX_ZIP_FILES:
                        raise ValueError(f"Zip archive exceeds {MAX_ZIP_FILES} file limit.")
                    total_bytes += info.file_size
                    if total_bytes > MAX_ZIP_UNCOMPRESSED_BYTES:
                        raise ValueError("Uploaded archive exceeds 20 MB uncompressed limit.")

                    dest_abs, err = resolve_safe_path(workspace_dir, rel_path)
                    if err:
                        raise ValueError(f"Blocked unsafe zip entry '{info.filename}'")
                    os.makedirs(os.path.dirname(dest_abs), exist_ok=True)
                    with zf.open(info, "r") as src, open(dest_abs, "wb") as dst:
                        dst.write(src.read())
        else:
            rel_path = _sanitize_upload_relpath(raw_name)
            if not rel_path:
                raise ValueError(f"Unsafe or invalid filename: '{raw_name}'")
            written_count += 1
            total_bytes += len(payload)
            if total_bytes > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise ValueError("Uploaded files exceed 20 MB limit.")

            dest_abs, err = resolve_safe_path(workspace_dir, rel_path)
            if err:
                raise ValueError(f"Blocked unsafe file path '{raw_name}'")
            os.makedirs(os.path.dirname(dest_abs), exist_ok=True)
            with open(dest_abs, "wb") as dst:
                dst.write(payload)

    if written_count == 0:
        raise ValueError("No valid files were found in the upload.")

    snapshot = snapshot_workspace(workspace_dir)
    return upload_id, workspace_dir, snapshot


def export_workspace_zip(repo_dir: str) -> bytes:
    """Package all non-ignored files in repo_dir into an in-memory zip archive."""
    repo_abs = os.path.abspath(repo_dir)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in list_workspace_files(repo_abs):
            full_path = os.path.join(repo_abs, item["path"])
            if os.path.isfile(full_path):
                zf.write(full_path, arcname=item["path"])
    return buf.getvalue()


def cleanup_expired_uploads(max_age_seconds: int = 3600) -> int:
    """Remove temporary upload directories older than max_age_seconds."""
    if not os.path.isdir(UPLOAD_ROOT):
        return 0
    now = time.time()
    removed = 0
    for entry in os.listdir(UPLOAD_ROOT):
        full_path = os.path.join(UPLOAD_ROOT, entry)
        if not os.path.isdir(full_path):
            continue
        try:
            age = now - os.path.getmtime(full_path)
            if age > max_age_seconds:
                shutil.rmtree(full_path, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed
