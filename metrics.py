from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import os
import uuid


@dataclass
class RunTelemetry:
    """Structured telemetry for a single agent execution or benchmark task."""

    task: str
    repo: str
    model: str
    sandbox_mode: str
    sandbox_backend: str = "auto"
    started_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    turns: int = 0
    tool_calls: list[str] = field(default_factory=list)
    patch_attempts: int = 0
    repair_attempts: int = 0
    resolved_on_attempt: int | None = None
    failure_category: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    duration_seconds: float = 0.0
    status: str = "unknown"
    final_response: str = ""


def save_run_report(telemetry: RunTelemetry, output_dir: str = "runs") -> str:
    """Persist run telemetry as a unique JSON report for observability and benchmarking."""
    os.makedirs(output_dir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    uid = uuid.uuid4().hex[:6]
    path = os.path.join(output_dir, f"run_{stamp}_{uid}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(asdict(telemetry), f, indent=2)
    return path
