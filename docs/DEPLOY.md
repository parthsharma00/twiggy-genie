# Deploying Twiggy Genie

One Python process on **Render** (free) serves the REST API, `/mcp`, the chat and the web page. The data is in **Neon** Postgres (free).
Both run in Singapore. Live: https://twiggy-genie-omsu.onrender.com

## Set it up
1. **Neon:** create a project in Singapore with Postgres. Copy the **pooled** connection string.
2. **Render:** create a Web Service from this repository, in Singapore, on the Free plan.

| Render setting | Value |
|---|---|
| Build command | `uv sync --frozen` |
| Start command | `uv run --frozen --no-sync uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` |
| Health check path | `/healthz` |

3. Add the variables below, then deploy. The tables are created at the first start.

One worker is enough, and the start command says so because Render may ask for more through `WEB_CONCURRENCY`.

## Environment variables
Secrets go only into Render's Environment page. They are never in this repository.

| Name | Needed | Meaning |
|---|---|---|
| `DATABASE_URL` | yes, secret | The Neon string. Without it, a local SQLite file is used, which Render deletes at every restart |
| `ALLOWED_HOSTS` | yes | The public host name, for example `twiggy-genie-omsu.onrender.com`. Any other host gets a 421 from `/mcp` |
| `ENFORCE_HOURS` | no, `false` | `true` also refuses orders outside a restaurant's opening hours |
| `TIME_SCALE` | no, `1` | `60` makes one real second count as an order minute, for demos |
| `GEMINI_API_KEY` | no, secret | Turns on the first model provider |
| `GEMINI_MODEL` | no, `gemini-3.5-flash-lite` | |
| `GROQ_API_KEY`, `GROQ_MODEL` | no; key is secret | Second provider. Model: `openai/gpt-oss-120b` |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | no; key is secret | Third provider. Needs both, because it has no default model |
| `OLLAMA_MODEL`, `OLLAMA_BASE_URL` | no | A model on your own computer, for development. The URL is `http://localhost:11434` unless set |
| `TRACE_FILE` | no | Writes every chat step to this file. It holds messages, so leave it off in public |

Render sets `PORT` and `RENDER_GIT_COMMIT` itself. Without any model, Genie answers with its rules.

## Deploy a new version
A push does **not** deploy, because the service was made from a public repository URL.
1. Push to `main`.
2. In Render: **Manual Deploy**, then **Deploy latest commit**.
3. Open `/healthz`. It shows the running commit and the model providers.

## Check it
Run these from a clone of the repository, after `uv sync --extra dev`. `URL` is the address of the site. They create test users and orders there.
The check without an option first compares the code of the clone with the live commit, and stops if they differ.
```
uv run python scripts/check_model.py                 # does my model key work? Run it with the key in your own terminal
uv run python scripts/check_live.py URL              # version, tokens, MCP, orders, chat, traps
uv run python scripts/check_live.py URL --model      # the model answers, and allergies, budget and injected text hold. About 7 minutes
uv run python scripts/check_live.py URL --save       # before a deploy
uv run python scripts/check_live.py URL --resume     # after it, with a new commit: is the data still there?
uv run python scripts/check_live.py URL --cold       # the first requests after 20 idle minutes
```

## Sleeping
Render's free service sleeps after 15 idle minutes. Waking it took 23 and 28 seconds in two tests, and Render says about a minute.
Neon sleeps after 5 minutes and wakes in under a second.

To avoid the wait, cron-job.org opens `/healthz` every 10 minutes, 24/7, until 31 January, because graders can test at any hour. After that I delete
the job. A workspace has 750 free hours a month, and when they run out Render suspends its free services until the next month. Around the clock uses
744 in a 31-day month, so **keep no other free service in the same workspace**. `/healthz` does not touch the database, so Neon can still sleep, and
wakes on the first real query.

## When something is wrong
| What you see | Likely cause |
|---|---|
| The page or a new route is missing | An old version is running. Compare the commit in `/healthz` |
| `/mcp` answers 421 | `ALLOWED_HOSTS` does not hold the public host name |
| `/mcp` answers 403 | The request has an `Origin` header, so it comes from a web page. That is refused on purpose |
| The service does not start | Render's log names the setting or the data row that is wrong |
| `models` is `[]` in `/healthz` | The key is missing, or was added after the last deploy |
| `models` is right, but the rules answer | The provider refused or was too slow. The log says `gemini failed`, and the chat event `status` gives the same reason, such as `HTTPStatusError 429` (too many calls, also after two retries). It is tried again after a minute. `gemini: pacing` is not an error: Genie used its own 12 calls for this minute (`GEMINI_PER_MINUTE` in `app/settings.py`) |
