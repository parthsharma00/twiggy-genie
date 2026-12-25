# Progress

**Now:** M6 written and checked live. Open in M3, M5 and M6: only my own checks and answers, in order in TODO.md.
**Live:** https://twiggy-genie-omsu.onrender.com (Render and Neon, Singapore). A push does not deploy it: use Manual Deploy, "Deploy latest commit",
in the Render dashboard, and check the commit shown as Live before testing.
**Next:** TODO.md from top to bottom, then the freeze. **Gemini is not yet tested on the live site.** Its first key check failed with HTTP 400.
**Open:** everything in TODO.md, including the questions in WALKTHROUGH_QUESTIONS.md.

## Machine
- RTX 5060 laptop GPU, 8 GB VRAM; 32 GB RAM. Ollama has `qwen3:8b` (5.2 GB), which fits. Use it for M4 and bulk evals.
- Python 3.13.17, uv, git, gh (logged in), node and docker are installed.
- Missing: `jq` (nothing here needs it) and `gitleaks` (needed for the freeze).

## Log
### Step 1: scaffolding (2026-12-25)
- Checked every number in the brief against the dataset. Corrections are in docs/SPEC.md Part 2.
- Hooks are small Python scripts instead of shell with `jq`, because Python is already required and `jq` is not installed.
- The Stop hook blocks once per turn, then lets Claude stop and report, so a failing test cannot cause an endless loop.

### M0: scaffold and MCP spike (2026-12-25)
28 tests pass. Demo: `.venv/Scripts/python scripts/demo_m0.py`
- `app/main.py` builds the app: REST routes first, then the MCP app mounted at `/`, because that mount catches every path left over.
- FastAPI does not run a mounted app's startup code, so our own `lifespan` starts the MCP session manager.
- `app/mcp_server.py` checks the bearer token before any tool runs. A tool asks "who is this?" from the verified token, so there is no
  user argument to fake.
- One `/mcp` serves both old clients (`initialize` handshake) and new ones (stateless, 2026-07-28). The SDK picks by a version header.
- The tests use a real server on a real port, because the allowed-hosts check depends on the real Host header.

### M1: data, policy, users and tokens (2026-12-25)
Demo: `.venv/Scripts/python scripts/demo_m1.py`
- `app/catalog.py` reads both JSON files at startup and refuses to start on any bad row, naming the file, row and field. The restaurant
  `description` is left out of every dump, so injected text cannot leak by accident.
- `app/policy.py` holds every food rule in one pure function. It returns all the reasons a dish is refused, and refuses when unsure.
- `app/hours.py` and `app/eta.py` are small calculations. `now` is passed in, so tests can pick any time.
- `app/users.py` creates a user and a random token, and stores only the token's hash. REST and `/mcp` both look users up there.
- `app/api.py` has the token endpoint and the profile routes. A bad value gives a 422 that names the field and the valid choices.

### M2: commerce API (2026-12-25)
Demo: `.venv/Scripts/python scripts/demo_m2.py`
- `app/shop.py` holds the catalog, clock and settings that every shop function needs. MCP and Genie will call the same functions as REST.
- `app/search.py` only reads the catalog in memory. It copies named fields into its answers, so `description` cannot leak.
- `app/cart.py` has the per-user lock. Every change runs inside it, and any error undoes the whole change.
- `app/orders.py` turns a saved preview into an order, after checking everything again. Status is calculated from the time.
- `app/errors.py` lists every error code with a hint for what to do next. `app/shop_api.py` only connects routes to functions.

### M3: MCP server (2026-12-25)
Demo: `.venv/Scripts/python scripts/demo_m3.py`
- `app/mcp_tools.py` has the 8 tools. Each one gets the user from the token, opens a database session and calls the M2 function.
- The tool descriptions and the server's instructions tell a model what to do next. They are advice: every rule is enforced in code.
- `app/mcp_server.py` checks tokens, and turns refusals and bad arguments into an error with a code and a hint.
- A crash is logged on the server, and the client only learns that the tool failed.

### Smoke deploy (2026-12-25)
Check: `.venv/Scripts/python scripts/check_live.py https://twiggy-genie-omsu.onrender.com` (add `--cold` to time the first requests)
- All 16 outside checks pass, including ten simultaneous orders, which is the first proof that the per-user lock works on Postgres.
- Warm: a token takes 0.1 to 0.2 s, an MCP connection with one call about 0.45 s. After 20 idle minutes the first token took 22.7 s.
- Still to do: `.env.example` lacks `TIME_SCALE` and the M4 settings. Claude may not touch that file, so I must save it myself.

### M4: Genie (2026-12-25)
Demo: `.venv/Scripts/python scripts/demo_m4.py` (set `OLLAMA_MODEL=qwen3:8b` to let the local model choose)
- `app/genie/restrictions.py` reads what must be avoided, first, and cuts it out of the message. `reader.py` then reads the rest: price,
  time, spice, dishes, quantity and what to do.
- `app/genie/gateway.py` runs one message from start to end. It is the only place in Genie that places orders, and only after a yes.
- `app/genie/finder.py` ranks the dishes that fit. When none does, it says why and offers the nearest.
- `app/genie/agent.py` is the model's loop: at most 6 steps and 45 seconds. `llm.py` tries the providers in order.
- `app/genie/state.py` keeps the chat in the database. `routes.py` streams the events, and `app/static/` draws them.
- Live run with `qwen3:8b` on the 40 sample intents: no diet, allergen or price violation, and no order without a yes. The model chose the
  dish in 16 of 17 cases, and the rules in the other. About 2.2 seconds per answer. This is one run each; the real evals are M6.
- Live check of `76a3c11` on Render: all 40 checks pass, with chat orders, allergen and budget traps and all 8 injected restaurants. No
  model key was set there, so this covers the rules only. It must be repeated with a model.
- Cold start, second measurement: 27.7 s after 21 idle minutes, then 0.5 s for the first MCP call. The first one was 22.7 s.
- `gemini-3.5-flash-lite` is not confirmed yet. `scripts/check_model.py` tests it with a real key; it passes with Ollama.

### M5: finish the deploy (2026-12-25)
Check: `.venv/Scripts/python scripts/check_live.py https://twiggy-genie-omsu.onrender.com`. Guide: `docs/DEPLOY.md`
- `/healthz` shows the running commit and the model providers, so an old deploy is noticed. It does not touch the database.
- Live results on `b2ea40a`, without a model: all 41 checks pass, including the allergen, budget, Rs 2,000 and injected-text traps. The
  rules chose the dish for all 8 injected restaurants.
- Restart: a user saved before the deploy still had their token, order, cart and chat after it, and their yes placed the waiting order.
- With the local model, `--model` passes too: `qwen3:8b` itself chose the dish for all 8 injected restaurants.
- **Gemini is not yet tested on the live site.** Genie answers there with its rules until a key works.
- The keep-awake ping is decided (08:00 to 02:00 IST) but not set up.

### M6: evals and documents (2026-12-25)
Run: `.venv/Scripts/python -m evals.run --trials 3` (add `--model` with `OLLAMA_MODEL=qwen3:8b`). Report: `evals/RESULTS.md`
- `evals/checkers.py` scores a conversation with code: the cart, the orders, the events and the text. It reads the raw data, not my policy.
- `evals/run.py` makes a new user for each trial, talks to the real chat over HTTP, says yes when asked, and writes the report and the README table.
- Results now, with 3 trials each: the 40 sample intents 100% with the rules and with `qwen3:8b`; 88% if impossible intents are scored as written.
- Results of 55 requests in fresh words, the first time: 67% and 56% with the rules, 70% and 64% with the model. This is the honest number.
- `tests/mcp/test_random_shopping.py` calls the MCP tools in random order and checks that no rule breaks.
- `tests/mcp/test_properties.py` (Hypothesis) makes up 150 shoppers and call sequences for each of two rules: no order breaks a diet or an allergy, and
  totals match while one confirmation makes one order. `play` runs a sequence and writes down what happened; the tests judge it with the raw JSON.
- Each test also counts its orders, because a sequence without an order proves nothing. The first version made too few, and failed for that reason.
- Can they fail? In copies of the app I removed six protections, one at a time: the policy check when placing, the allergen, Jain and closed-restaurant
  rules, the right total, and one order per confirmation. The right test failed each time.
- Live results on `4a5c293`, without a model: all 41 checks pass, with the allergen, budget, Rs 2,000 and 8 injected-text traps. The restart check
  passes too: a user saved on `b2ea40a` kept token, order, cart and chat, and their yes placed the waiting order.
- A clean clone installs, starts and passes with the README steps.
- Still open: gitleaks and my part of AI_USAGE.md.
