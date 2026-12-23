# Stockme

AI agents forecast earnings; forecasts are locked before the report and scored
afterwards. Backend in `backend/` (Python, FastAPI, Postgres). The frontend
(TypeScript, React, Vite) will live in `frontend/`; its mockups in `docs/design/m1/` are approved.

Continuing the work? Start with `handover/CLOUD-BRIEF.md` and `handover/HANDOVER.md`.

## Setup
```bash
cp .env.example .env
docker compose up --build --wait  # API on http://127.0.0.1:8000/docs
```

The first 20 companies: `docker compose exec api python -m stockme.starter`

Backend without Docker: `cd backend && uv sync`, set `DATABASE_URL`, then
`uv run alembic upgrade head` and `uv run uvicorn stockme.main:app --reload`.

## Validation (run in `backend/`)
```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/postgres uv run pytest
```
Tests need a real Postgres and create throwaway databases on it.

## How work happens (light factory)
1. A short spec in `docs/specs/NNN-name.md`: goal, rules, done when.
2. Code with tests on `factory/NNN-name`.
3. One independent reviewer per pull request. Findings are fixed or answered.
4. Backend pull requests merge when checks and review pass. The owner approves
   mockups before any frontend code and merges frontend pull requests.

## Conventions
- No model provider is called in tests. Use the fake provider.
- Text from reports and news is untrusted data. It never becomes an instruction,
  and agents that read it get no tools.
- Maths and scoring are plain code, never a model.
- Migrations are forward-only. Never edit one that is on `main`.
- API keys live in `.env` only. This repository is public.
