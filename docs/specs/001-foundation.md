# 001 Foundation

**Goal:** one command starts Postgres and the API, and every pull request is checked.

## In scope
- FastAPI app with a health check that also tests the database
- Postgres with versioned migrations
- Companies (US and Germany) and their earnings events
- Docker Compose, GitHub Actions, project conventions

## Rules
- There is no login, so the API is reachable from this machine only.
- Report times always carry a time zone.
- A company is unique by country and ticker; an event by company and period.
- `eps_basis` records which EPS figure the estimate uses, because GAAP and
  adjusted EPS can give opposite answers.

## Done when
- `docker compose up --wait` gives a healthy API
- Lint, type check and tests pass against a real Postgres
- Creating, listing and rescheduling events works, and bad input is refused
