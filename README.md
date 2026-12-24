# Stockme

AI agents argue about whether a company will beat its earnings estimate. Their
forecast is locked before the report, then scored against the real result.

The point is an honest track record, not stock tips. Version 1 trades on paper
only and has a single user.

> Research project. Not investment advice.

## Start it
You need Docker.

```sh
cp .env.example .env
docker compose up --build --wait
docker compose exec api python -m stockme.starter   # adds the first 20 companies
```

Then open http://localhost:8080. Without any key, the agents are fakes that cost nothing
and make their answers up, so you can try everything. `.env.example` explains each setting.

| Screen | What it is for |
|---|---|
| Run | Prepare agents, watch them argue, see the forecast lock |
| Reports | Add companies and reports, read forecasts, record results |
| Lab | Compare versions, and see how sure a difference is |

It has one user and no login. Keep it on your own machine.
