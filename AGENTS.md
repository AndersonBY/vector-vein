# AGENTS.md — VectorVein Desktop

Canonical repository routing map for AI coding agents working in `vector-vein`. Keep this file under 90 lines; place subsystem designs and release notes in `docs/`.

## 1. Repository Layout

- `backend/` — Python 3.14 (`>=3.14,<3.15`) desktop runtime (`pywebview`, FastAPI/Uvicorn, stdlib in-process `workflow_runtime`/diskcache, Peewee/SQLite, embedded Qdrant, `vv-agent==1.3.0`, `vv-llm==0.10.13`, `mcp==2.3.0`).
  - `backend/main.py` / `backend/run_fullstack_dev.py` — desktop and full-stack dev entrypoints.
  - `backend/cli.py` — headless workflow CLI (`pdm run cli`).
  - `backend/api/` — HTTP/IPC handlers exposed to the Vue frontend.
  - `backend/task_agent/` — S1-ledger autonomous Task Agent runtime, inspector, permissions, and scheduling.
  - `backend/knowledge_base/` — single-owner embedded Qdrant + SQLite FTS5 hybrid retrieval (`Vekai`).
  - `backend/nodes/` & `backend/worker/` — visual workflow DAG nodes, execution worker, timeline, and recovery.
  - `backend/database/` & `backend/migrations/` — Peewee models, migration runner, and automatic pre-upgrade backup verifier.
  - `backend/tests/` — pytest suite covering Task Agent, Knowledge Base, workflows, migrations, and permissions.
- `frontend/` — Vue 3.5 + Vite 8 + Pinia 4 + Vue Router 5 + Ant Design Vue 4 + Vue Flow (`Node.js 22.x`, `pnpm 11`).
- `docs/` — architecture and user/developer guides (`EN` + `ZH`).

## 2. Core Commands

### Frontend (`cd frontend`)
- Install: `pnpm install`
- Dev server: `pnpm dev`
- Unit tests: `pnpm test` (`node --test`)
- Lint: `pnpm lint` (`eslint .`)
- Production build: `pnpm build`

### Backend (`cd backend`)
- Install: `pdm install` (macOS: `pdm install -G mac`)
- Build frontend into backend static assets: `pdm run build-front`
- Run desktop app: `pdm run dev` (or full-stack dev: `pdm run fullstack-dev`)
- Unit tests: `pdm run test` (`pytest tests`)
- Lint: `pdm run lint` (`ruff check .`)
- Type check: `pdm run typecheck` (`ty check --python-version 3.14 .`)
- Package desktop archive: `pdm run build` (debug: `pdm run build-debug`)

## 3. Engineering & Contract Invariants

1. **Zero Silent Fallbacks**: Do not swallow errors with bare `except:` or `except Exception: pass`. Use `vv_agent` / `vv_llm` canonical contracts directly (no regex model-name or character-ratio token heuristics). Where subsystems must degrade gracefully (such as progress cache or post-commit vector cleanup), catch explicit exception types and emit structured warnings without logging document or credential contents.
2. **Data & Upgrade Safety**: Never bypass the pre-migration `data/` ZIP backup + verification gate (`docs/getting-started.md`). Never commit runtime databases, `backend/data/`, `backend/.env`, or user workspace artifacts.
3. **Single-Owner Embedded Qdrant**: Only the owner desktop process opens `EmbeddedVectors`; metadata checks must use `knowledge_base.selected_bases` / `storage.selected_metadata` without constructing an owner client.
4. **Bilingual/Trilingual Docs Parity**: Keep `README.md`, `README_zh.md`, and `README_ja.md` synchronized when changing version baselines, prerequisites, or setup steps.

## 4. Documentation Index (`docs/`)

- Setup & Upgrade: `docs/getting-started.md`, `docs/getting-started_zh.md`, `TUTORIAL.md`
- Build, Test & Packaging: `docs/development.md`, `docs/development_zh.md`
- Task Agent & Skills/MCP: `docs/task-agent-runtime.md`, `docs/task-agent-skills-mcp.md`, `docs/task-agent-scheduling.md`
- Models & Endpoints: `docs/model-selection.md`, `docs/model-endpoint-test.md`
- Knowledge Base: `docs/knowledge-bases.md`
- Workflows & CLI: `docs/reliable-workflows.md`, `docs/cli.md`, `docs/workflow-timeline.md`, `docs/workflow-recovery.md`, `docs/workflow-stopping.md`, `docs/workflow-feedback.md`
