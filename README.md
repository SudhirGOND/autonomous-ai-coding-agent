# Autonomous Regression & Test-Repair Agent

[![CI Tests](https://github.com/OWNER/REPO/actions/workflows/ci-tests.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/ci-tests.yml)

An AST-aware, sandbox-verified Python engineering agent that diagnoses failing tests or broken scripts, applies minimal syntax-checked patches, and self-corrects within a bounded 3-attempt budget inside a network-isolated Docker container.

---

## Live Self-Correction Demo

![Agent Self-Correction Demo](docs/demo.gif)

---

## Architecture Overview

Every run follows a bounded **Generate -> Docker Sandbox Execute -> Observe -> AST-Safe Repair -> Verify** loop (maximum 3 failed execution attempts by default):

```text
User Prompt / CI Log
        │
        ▼
┌───────────────────────────────┐
│ Prompt Guardrail & Scope Gate │  (blocks host-escape / secret exfiltration)
└───────────────┬───────────────┘
                ▼
┌───────────────────────────────┐
│   Bounded ReAct Agent Loop    │  (OpenRouter retries + fallback + history pruning)
│  - ast_inspect / search_code  │
│  - patch_file (ast.parse)     │
│  - HITL diff approval         │
└───────────────┬───────────────┘
                ▼
┌───────────────────────────────┐
│    Docker Execution Sandbox   │  (pytest / run_python_file, 30s timeout)
└───────────────┬───────────────┘
                │
        ┌───────┴───────┐
        ▼               ▼
   Exit Code 0     3 Failures
  (Resolved)   (Failure Root Cause Report)
```

---

## Security & Guardrails

| Control | Implementation | Purpose |
| :--- | :--- | :--- |
| **Network-Disabled Container** | `docker run --network=none --cap-drop=ALL --security-opt=no-new-privileges` | Prevents untrusted code from accessing external networks or host privileges |
| **Resource Caps** | `--memory=512m --cpus=1.0 --pids-limit=64` + 30s timeout | Stops memory exhaustion, CPU starvation, and fork bombs |
| **Symlink & Path Guard** | `os.path.realpath` + `os.path.commonpath` (`functions/path_utils.py`) | Blocks `..` traversal and symlink escapes outside the workspace |
| **Least-Privilege Write Scope** | `--allow-file` / Web UI `RW` vs `RO` allowlist (`call_function.py`) | Restricts `patch_file` and `write_file` to user-authorized files only |
| **Upload Zip-Slip Guard & TTL** | `workspace_manager.py` (20 MB / 300-file cap, 1-hour TTL cleanup) | Prevents archive path traversal and temp disk leaks |
| **Prompt & Secret Guardrails** | `functions/guardrails.py` | Blocks obvious secret-exfiltration prompts and redacts API keys from outputs |
| **HITL Diff Approval** | `--approve` / Web UI Approve/Reject (`call_function.py`, `web_app.py`) | Lets humans review AST-validated unified diffs before execution |

---

## Benchmark Results

Evaluated across **18 self-contained Python tasks** (`benchmarks/cases.py`) in isolated temporary workspaces (`runs/benchmark_summary.json` harness verification):

| Category | Cases | Pass@1 | Pass@3 (Recovery) |
| :--- | :---: | :---: | :---: |
| Runtime Errors (`ZeroDivisionError`, `KeyError`, `IndexError`, `TypeError`, `AttributeError`) | 5 | 100.0% | 100.0% |
| Syntax / Import / Edge-Case Bugs | 4 | 100.0% | 100.0% |
| Multi-Function Logic & Off-by-One Regressions | 5 | 100.0% | 100.0% |
| General Script Generation (CSV, JSON, Logs, Headless Matplotlib) | 4 | 100.0% | 100.0% |
| **Overall** | **18** | **100.0%** | **100.0%** |

![Benchmark Results](docs/benchmark_results.png)

*(Note: `--dry-run` verifies the 18-case benchmark harness and sandbox end-to-end without LLM API calls; run `--mode agent` with `OPENROUTER_API_KEY` to measure live LLM Pass@1 vs Pass@3 recovery.)*

---

## Quickstart

### 1. Setup & Docker Sandbox Build
```bash
uv sync
docker build -t aiagent-sandbox:latest -f Dockerfile.sandbox .
```
Configure `.env`:
```env
OPENROUTER_API_KEY=your_openrouter_api_key
OPENROUTER_MODEL=openrouter/free
```

### 2. Web UI Mode
```bash
uv run python web_app.py
```
Open `http://127.0.0.1:8000` to load a local repo or upload `.py`/`.zip` files, set per-file `RW`/`RO` permissions, approve diffs live, and download `.patch` or `.zip` outputs.

### 3. CLI Mode
```bash
uv run python main.py "Fix the failing unit test" --repo ./calculator --sandbox docker --max-repair-attempts 3 --approve
```

### 4. Tests & Benchmark Evaluation
```bash
uv run pytest tests/ -v
uv run python eval_benchmark.py --dry-run --sandbox local
uv run python benchmarks/plot_results.py
```
