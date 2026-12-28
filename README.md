# Stockme

AI agents argue about whether a share goes up, or whether a company beats its earnings
estimate. Their forecast is locked before the outcome is known, compared with Polymarket
and with one model alone, then scored against what really happened.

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

If another project already uses port 8080, 8000 or 5432, change `WEB_PORT`, `API_PORT` or `DB_PORT`
in `.env`. The app is then at the new `WEB_PORT`.

| Screen | What it is for |
|---|---|
| Ask | Choose a question and a team, watch them argue, see the forecast lock |
| Forecasts | See who says what, and who was closest. Add companies and reports, and let forecasts start by themselves |
| Lab | Compare the agents with the others and with other versions, see how sure a difference is, and test ideas from wrong calls |
| Invest | A preview with play money and invented companies |

It has one user and no login. Keep it on your own machine.
