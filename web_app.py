from dataclasses import dataclass, field
import json
import os
import queue
import threading
import uuid

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from functions.guardrails import check_prompt_injection, redact_secrets
from functions.sandbox_runner import check_docker_ready
from git_utils import get_git_diff, is_git_repo
from main import run_agent
from workspace_manager import (
    cleanup_expired_uploads,
    compute_snapshot_diff,
    create_upload_workspace,
    export_workspace_zip,
    list_workspace_files,
    read_workspace_file,
    snapshot_workspace,
)

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

app = FastAPI(
    title="Autonomous Regression & Test-Repair Agent",
    version="1.0.0",
)

if os.path.isdir(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@dataclass
class RunSession:
    run_id: str
    repo_dir: str
    initial_snapshot: dict[str, str]
    events: list[dict] = field(default_factory=list)
    subscribers: list[queue.Queue] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)
    finished: bool = False
    pending_approval: dict | None = None
    approval_event: threading.Event = field(default_factory=threading.Event)
    approval_decision: bool = False

    def publish(self, event: dict) -> None:
        with self.lock:
            self.events.append(event)
            for sub in list(self.subscribers):
                sub.put(event)

    def mark_finished(self) -> None:
        with self.lock:
            self.finished = True
            for sub in list(self.subscribers):
                sub.put(None)

    def subscribe(self) -> tuple[list[dict], queue.Queue, bool]:
        q: queue.Queue = queue.Queue()
        with self.lock:
            history = list(self.events)
            done = self.finished
            if not done:
                self.subscribers.append(q)
        return history, q, done

    def unsubscribe(self, q: queue.Queue) -> None:
        with self.lock:
            if q in self.subscribers:
                self.subscribers.remove(q)


UPLOAD_SESSIONS: dict[str, dict] = {}
RUN_SESSIONS: dict[str, RunSession] = {}
ACTIVE_REPOS: set[str] = set()
STATE_LOCK = threading.Lock()
MAX_IN_MEMORY_SESSIONS = 50


def _evict_old_sessions(store: dict, max_size: int = MAX_IN_MEMORY_SESSIONS) -> None:
    while len(store) > max_size:
        oldest_key = next(iter(store))
        store.pop(oldest_key, None)


class InspectWorkspaceRequest(BaseModel):
    repo_path: str


class ReadFileRequest(BaseModel):
    repo_path: str | None = None
    upload_id: str | None = None
    file_path: str


class StartRunRequest(BaseModel):
    prompt: str
    repo_path: str | None = None
    upload_id: str | None = None
    allowed_write_files: list[str] | None = None
    sandbox_mode: str = "auto"
    require_approval: bool = True
    create_branch: bool = False
    model: str | None = None
    max_turns: int = 20
    max_repair_attempts: int = 3


class ApprovalRequest(BaseModel):
    approved: bool


def _resolve_workspace_target(
    repo_path: str | None, upload_id: str | None
) -> tuple[str, dict[str, str] | None]:
    if upload_id:
        with STATE_LOCK:
            entry = UPLOAD_SESSIONS.get(upload_id)
        if not entry:
            raise HTTPException(status_code=404, detail="Upload session not found.")
        return entry["dir"], entry["snapshot"]

    target = os.path.abspath(repo_path or "./calculator")
    if not os.path.isdir(target):
        raise HTTPException(status_code=400, detail=f"Directory not found: {target}")
    return target, None


@app.get("/")
def serve_index():
    index_path = os.path.join(STATIC_DIR, "index.html")
    if not os.path.isfile(index_path):
        return JSONResponse({"status": "Web UI static/index.html not found"}, status_code=404)
    return FileResponse(index_path)


@app.get("/api/health")
def health():
    docker_ready, docker_reason = check_docker_ready()
    return {
        "api_key_configured": bool(os.environ.get("OPENROUTER_API_KEY")),
        "default_model": os.environ.get("OPENROUTER_MODEL", "openrouter/free"),
        "docker_ready": docker_ready,
        "docker_reason": docker_reason,
        "default_repo": os.path.abspath("./calculator"),
    }


@app.post("/api/workspace/inspect")
def inspect_workspace(req: InspectWorkspaceRequest):
    target_abs = os.path.abspath(req.repo_path)
    if not os.path.isdir(target_abs):
        raise HTTPException(status_code=400, detail=f"Directory not found: {req.repo_path}")
    files = list_workspace_files(target_abs)
    return {
        "repo_path": target_abs,
        "is_git_repo": is_git_repo(target_abs),
        "files": files,
    }


@app.post("/api/workspace/file")
def preview_workspace_file(req: ReadFileRequest):
    target_dir, _ = _resolve_workspace_target(req.repo_path, req.upload_id)
    try:
        content = read_workspace_file(target_dir, req.file_path)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"file_path": req.file_path, "content": content}


@app.post("/api/workspace/upload")
async def upload_workspace(files: list[UploadFile] = File(...)):
    cleanup_expired_uploads()
    payloads: list[tuple[str, bytes]] = []
    for f in files:
        data = await f.read()
        payloads.append((f.filename or "file.py", data))

    try:
        upload_id, workspace_dir, snapshot = create_upload_workspace(payloads)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    with STATE_LOCK:
        UPLOAD_SESSIONS[upload_id] = {"dir": workspace_dir, "snapshot": snapshot}
        _evict_old_sessions(UPLOAD_SESSIONS)

    return {
        "upload_id": upload_id,
        "repo_path": workspace_dir,
        "is_git_repo": False,
        "files": list_workspace_files(workspace_dir),
    }


@app.post("/api/runs")
def start_run(req: StartRunRequest):
    if not req.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt must not be empty.")
    safe_prompt, block_reason = check_prompt_injection(req.prompt)
    if not safe_prompt:
        raise HTTPException(status_code=400, detail=f"Guardrail blocked prompt: {block_reason}")
    if req.sandbox_mode not in ("auto", "docker", "local"):
        raise HTTPException(status_code=400, detail="Invalid sandbox_mode.")

    cleanup_expired_uploads()
    target_dir, upload_snapshot = _resolve_workspace_target(req.repo_path, req.upload_id)
    initial_snapshot = (
        dict(upload_snapshot)
        if upload_snapshot is not None
        else snapshot_workspace(target_dir)
    )

    with STATE_LOCK:
        if target_dir in ACTIVE_REPOS:
            raise HTTPException(
                status_code=409,
                detail="Another agent run is already active on this workspace.",
            )
        ACTIVE_REPOS.add(target_dir)
        run_id = uuid.uuid4().hex[:12]
        session = RunSession(
            run_id=run_id,
            repo_dir=target_dir,
            initial_snapshot=initial_snapshot,
        )
        RUN_SESSIONS[run_id] = session
        _evict_old_sessions(RUN_SESSIONS)

    def _approval_cb(tool_name: str, preview_args: dict) -> bool:
        safe_args = {k: v for k, v in preview_args.items() if k != "working_directory"}
        with session.lock:
            session.pending_approval = {"tool": tool_name, "args": safe_args}
            session.approval_event.clear()
            session.approval_decision = False

        session.publish({"type": "approval_required", "tool": tool_name, "args": safe_args})
        responded = session.approval_event.wait(timeout=600)
        with session.lock:
            decision = session.approval_decision if responded else False
            session.pending_approval = None

        session.publish(
            {
                "type": "approval_resolved",
                "tool": tool_name,
                "approved": decision,
                "timed_out": not responded,
            }
        )
        return decision

    def _safe_publish(ev: dict) -> None:
        sanitized = {
            k: redact_secrets(v) if isinstance(v, str) else v
            for k, v in ev.items()
        }
        session.publish(sanitized)

    def _worker() -> None:
        try:
            run_agent(
                user_prompt=req.prompt,
                repo=target_dir,
                sandbox_mode=req.sandbox_mode,
                model=req.model or None,
                max_turns=max(1, min(req.max_turns, 40)),
                max_repair_attempts=max(1, min(req.max_repair_attempts, 10)),
                require_approval=req.require_approval,
                create_branch=req.create_branch,
                save_report=True,
                allowed_write_files=req.allowed_write_files,
                approval_callback=_approval_cb,
                event_callback=_safe_publish,
            )
        except Exception as e:
            session.publish({"type": "error", "message": str(e)})
        finally:
            with STATE_LOCK:
                ACTIVE_REPOS.discard(target_dir)
            session.mark_finished()

    threading.Thread(target=_worker, daemon=True).start()
    return {"run_id": run_id, "repo_path": target_dir}


@app.get("/api/runs/{run_id}/events")
def stream_run_events(run_id: str):
    with STATE_LOCK:
        session = RUN_SESSIONS.get(run_id)
    if not session:
        raise HTTPException(status_code=404, detail="Run not found.")

    history, q, already_done = session.subscribe()

    def _event_gen():
        try:
            for ev in history:
                yield f"data: {json.dumps(ev)}\n\n"
            if already_done:
                return
            while True:
                try:
                    ev = q.get(timeout=15)
                except queue.Empty:
                    yield ": keepalive\n\n"
                    continue
                if ev is None:
                    break
                yield f"data: {json.dumps(ev)}\n\n"
        finally:
            session.unsubscribe(q)

    return StreamingResponse(_event_gen(), media_type="text/event-stream")


@app.post("/api/runs/{run_id}/approve")
def resolve_approval(run_id: str, req: ApprovalRequest):
    with STATE_LOCK:
        session = RUN_SESSIONS.get(run_id)
    if not session:
        raise HTTPException(status_code=404, detail="Run not found.")

    with session.lock:
        if session.pending_approval is None:
            raise HTTPException(status_code=409, detail="No pending approval request.")
        session.approval_decision = req.approved
        session.approval_event.set()

    return {"ok": True, "approved": req.approved}


@app.get("/api/runs/{run_id}/diff")
def get_run_diff(run_id: str):
    with STATE_LOCK:
        session = RUN_SESSIONS.get(run_id)
    if not session:
        raise HTTPException(status_code=404, detail="Run not found.")

    diff_text = get_git_diff(session.repo_dir)
    if not diff_text:
        diff_text = compute_snapshot_diff(session.repo_dir, session.initial_snapshot)
    return {"run_id": run_id, "diff": diff_text}


@app.get("/api/runs/{run_id}/patch")
def download_run_patch(run_id: str):
    data = get_run_diff(run_id)
    return Response(
        content=data["diff"] or "# No changes made\n",
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="repair_{run_id}.patch"'},
    )


@app.get("/api/runs/{run_id}/download")
def download_repaired_workspace(run_id: str):
    with STATE_LOCK:
        session = RUN_SESSIONS.get(run_id)
    if not session:
        raise HTTPException(status_code=404, detail="Run not found.")
    zip_bytes = export_workspace_zip(session.repo_dir)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="repaired_{run_id}.zip"'},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("web_app:app", host="127.0.0.1", port=8000, reload=False)
