# Final Year Project Report & Presentation Guide

**Project Title:** Autonomous Regression & Test-Repair Agent with AST-Guided Patching and Secure Sandboxing

---

## 1. Abstract

Software maintenance and regression debugging consume a large share of engineering time in continuous integration (CI/CD) pipelines. Although general-purpose Large Language Models (LLMs) can suggest code snippets, applying them directly to live repositories introduces three practical problems: excessive token overhead from sending whole files, syntax regressions caused by full-file rewrites, and security risks when executing untrusted AI-generated code directly on the host machine.

This project implements a focused **Autonomous Regression & Test-Repair Agent** that resolves failing test cases through a closed-loop workflow: **Reproduce -> AST Inspect -> Minimal Patch -> Sandboxed Verification**. Users retain strict control over repository boundaries through per-file write allowlists, Human-in-the-Loop (HITL) unified diff approvals, isolated `.zip`/file upload workspaces, and network-disabled Docker container execution.

---

## 2. Problem Statement & Objectives

### Limitations of Naive LLM Coding Assistants
1. **Unverified Suggestions:** Standard chat prompts output code without executing the project's test suite to prove the fix works.
2. **Whole-File Overwrites:** Rewriting entire files wastes context tokens and risks accidental edits outside the buggy function.
3. **Host Execution Risk:** Running LLM-triggered scripts directly on a developer's machine exposes local files and network access.
4. **Lack of Permission Granularity:** Most agents assume full write access across the entire workspace.

### Core Objectives
- **Surgical Context Extraction:** Use Python's `ast` module (`ast_inspect.py`) to expose module outlines and single-symbol implementations rather than dumping entire files.
- **Pre-Write Syntax Integrity:** Validate every proposed edit with `ast.parse` (`patch_file.py`) before touching disk, generating a clean unified diff.
- **Least-Privilege Access Control:** Enforce user-selected `RW` / `RO` file allowlists at runtime (`call_function.py`) and protect uploads against Zip-Slip path traversal (`workspace_manager.py`).
- **Isolated Verification:** Run `pytest` / `unittest` inside an unprivileged Docker container (`Dockerfile.sandbox`, `sandbox_runner.py`) with zero network access and strict resource caps.
- **Reproducible Evaluation:** Capture token usage, turn count, latency, and pass/fail status (`metrics.py`, `eval_benchmark.py`) across standardized bug cases.

---

## 3. System Architecture

```mermaid
flowchart TD
    User[Developer / Web UI / CI Log] --> API[FastAPI Backend - web_app.py or CLI - main.py]
    API --> Scope[Access Control & Workspace Manager]
    Scope --> Loop[ReAct Agent Loop]
    Loop -->|1. Reproduce| Tests[run_tests -> sandbox_runner.py]
    Tests -->|Isolated Container| Docker[Docker Sandbox --network=none]
    Loop -->|2. Locate| Search[search_code & ast_inspect]
    Loop -->|3. Minimal Edit| Patch[patch_file - AST syntax check]
    Patch -->|4. HITL Gate| Approval[User Diff Approval]
    Approval -->|Approved| Tests
    Loop -->|5. Telemetry| Logs[JSON Run Metrics & Git Diff]
```

### Module Responsibilities

| Module | Role |
| :--- | :--- |
| [main.py](file:///c:/Users/ASUS/Documents/aiagent/main.py) | Orchestrates the multi-turn OpenRouter tool-calling loop, CI log ingestion, and telemetry recording. |
| [web_app.py](file:///c:/Users/ASUS/Documents/aiagent/web_app.py) | Serves the Web UI, SSE event stream, HITL approval endpoint, diff endpoint, and `.patch`/`.zip` downloads. |
| [workspace_manager.py](file:///c:/Users/ASUS/Documents/aiagent/workspace_manager.py) | Lists repository files, safely unpacks uploaded files/zips, and computes non-Git snapshot diffs. |
| [call_function.py](file:///c:/Users/ASUS/Documents/aiagent/call_function.py) | Dispatches tool calls, enforces per-file write allowlists, and triggers HITL diff previews. |
| [ast_inspect.py](file:///c:/Users/ASUS/Documents/aiagent/functions/ast_inspect.py) | Parses Python files into symbol outlines and exact symbol line slices. |
| [patch_file.py](file:///c:/Users/ASUS/Documents/aiagent/functions/patch_file.py) | Performs unique snippet replacement with pre-write `ast.parse` validation and unified diff output. |
| [sandbox_runner.py](file:///c:/Users/ASUS/Documents/aiagent/functions/sandbox_runner.py) | Executes tests inside hardened Docker containers (`--network=none`, `--cap-drop=ALL`) or scoped local fallback. |
| [eval_benchmark.py](file:///c:/Users/ASUS/Documents/aiagent/eval_benchmark.py) | Evaluates the agent across 6 reproducible regression cases in temporary workspaces. |

---

## 4. Security & Sandboxing Controls

1. **Path Traversal Prevention (`functions/path_utils.py`)**: Every file read, search, write, and execution checks `os.path.commonpath` against the authorized working directory.
2. **Zip-Slip Protection (`workspace_manager.py`)**: Uploaded archives reject `..` or absolute paths, enforce a 300-file cap, and limit total uncompressed payload to 20 MB.
3. **Least-Privilege Write Scope (`call_function.py`)**: Users can restrict writes to specific files; unauthorized `patch_file` or `write_file` attempts are rejected before execution.
4. **Docker Container Hardening (`functions/sandbox_runner.py`, `Dockerfile.sandbox`)**:
   - Runs as non-root `sandboxuser`
   - `--network=none` disables outbound/inbound network access
   - `--memory=512m`, `--cpus=1.0`, `--pids-limit=64` prevent resource exhaustion / fork bombs
   - `--cap-drop=ALL` and `--security-opt=no-new-privileges` minimize container privileges
5. **Human-in-the-Loop Gate**: Every destructive or execution tool call can pause for explicit user confirmation with a live unified diff preview.

---

## 5. HOD Presentation Demo Checklist

1. **Show Automated Verification First:**
   ```powershell
   uv run python -m unittest discover -s tests -v
   uv run python eval_benchmark.py --mode dry-run --sandbox local
   ```
2. **Launch the Web Dashboard:**
   ```powershell
   uv run python web_app.py
   ```
   Open `http://127.0.0.1:8000` and demonstrate:
   - Loading `./calculator` (or uploading a buggy `.py`/`.zip` project).
   - Unchecking **Allow all** and authorizing write access to only one file (`RW` vs `RO` demonstration).
   - Running a repair task with **Require Human Approval (HITL)** enabled, inspecting the live AST tool calls and unified diff preview, clicking **Approve**, and downloading the `.patch`.
3. **Highlight Telemetry & CI/CD Integration:**
   - Open a saved report in `runs/run_*.json` to show turn count, token consumption, and execution duration.
   - Show [ci-repair.yml](file:///c:/Users/ASUS/Documents/aiagent/.github/workflows/ci-repair.yml) to explain how failed CI tests trigger automated repair in GitHub Actions.

---

## 6. Anticipated Viva Questions & Answers

- **Q: How is this different from ChatGPT or Cursor?**  
  *A:* General assistants generate unverified text or rely on full-file edits inside an IDE. This system targets automated regression repair with AST-level context slicing, pre-write syntax checks, per-file write allowlists, and network-isolated Docker test verification.
- **Q: Why use AST inspection instead of reading full files?**  
  *A:* Sending only symbol outlines and the target method lowers token consumption and reduces prompt noise on larger modules.
- **Q: What happens if the LLM suggests broken Python syntax?**  
  *A:* `patch_file` runs `ast.parse` on the candidate result in memory before writing to disk; if a `SyntaxError` is detected, the patch is rejected without corrupting the file.
- **Q: Why run tests in Docker with `--network=none`?**  
  *A:* AI-generated code or untrusted uploaded repositories should never execute with unrestricted host filesystem or internet access. Docker resource caps and dropped capabilities contain blast radius.
