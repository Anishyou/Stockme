# Stockme

AI agents forecast earnings; forecasts are locked before the report and scored
afterwards. Backend in `backend/` (Python, FastAPI, Postgres), frontend in `frontend/`
(TypeScript, React, Vite), built after the mockups in `docs/design/m1/`.

Continuing the work? Start with `handover/CLOUD-BRIEF.md` and `handover/HANDOVER.md`.

## Setup
```bash
cp .env.example .env
docker compose up --build --wait  # App on http://127.0.0.1:8080, API on :8000/docs
```

The first 20 companies: `docker compose exec api python -m stockme.starter`

Backend without Docker: `cd backend && uv sync`, set `DATABASE_URL`, then
`uv run alembic upgrade head` and `uv run uvicorn stockme.main:app --reload`.

Frontend without Docker: `cd frontend && npm ci && npm run dev`, on
http://localhost:5173. It passes `/api` on to port 8000, or to `API_URL`.

## Validation

In `backend/`:
```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/postgres uv run pytest
```
Tests need a real Postgres and create throwaway databases on it.

In `frontend/`:
```bash
npm run lint && npm run types && npm test && npm run build
npm run api:check                 # API types up to date? `npm run api:types` renews them
```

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
- In the browser, such text is shown as text, never as HTML.
- Colours, type and easing live in `frontend/src/styles/tokens.css`. Every colour has a light and a
  dark value there, and no component holds a colour. The public pages add a few in
  `frontend/src/site/look.css`. See spec 038.
- Maths and scoring are plain code, never a model.
- Migrations are forward-only. Never edit one that is on `main`.
- API keys live in `.env` only. This repository is public.
