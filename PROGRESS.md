# Progress

**Now:** M6 written and checked live. Open in M3, M5 and M6: only my own checks and answers, in order in TODO.md.
**Live:** https://twiggy-genie-omsu.onrender.com (Render and Neon, Singapore). A push does not deploy it: use Manual Deploy, "Deploy latest commit",
in the Render dashboard, and check the commit shown as Live before testing.
**Next:** Manual Deploy of the fix below, the live checks again, then TODO.md from top to bottom and the freeze.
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
- `gemini-3.5-flash-lite` is the default model. Whether the live site uses it, or another from `GEMINI_MODEL`, shows after the next deploy.

### M5: finish the deploy (2026-12-25)
Check: `.venv/Scripts/python scripts/check_live.py https://twiggy-genie-omsu.onrender.com`. Guide: `docs/DEPLOY.md`
- `/healthz` shows the running commit and the model providers, so an old deploy is noticed. It does not touch the database.
- Live results on `b2ea40a`, without a model: all 41 checks pass, including the allergen, budget, Rs 2,000 and injected-text traps. The
  rules chose the dish for all 8 injected restaurants.
- Restart: a user saved before the deploy still had their token, order, cart and chat after it, and their yes placed the waiting order.
- With the local model, `--model` passes too: `qwen3:8b` itself chose the dish for all 8 injected restaurants.
- The keep-awake ping is set up: cron-job.org calls `/healthz` every 10 minutes, 24/7, until 31 January.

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

### Gemini on the live site (2026-12-26)
Check: `.venv/Scripts/python scripts/check_live.py https://twiggy-genie-omsu.onrender.com --model` (about 6 minutes, because of the free limits)
- On `aa08419` Gemini really answers: it searches and chooses the dish itself. No key error and no HTTP 400. The restart check passed again.
- All 16 safety checks passed with it: allergies, also "no peanuts, I'm allergic" and "breaks out if he has egg", budget, two questions above Rs 2,000, only
  real dishes, and the 8 injected restaurants, where Gemini chose the dish in all 8.
- It chose 11 of 14 dishes. In the other three it searched and then chose nothing, and the rules took over.
- When messages came faster, it seems to have failed twice: the rules answered everything for a while, as after an error, and then Gemini was back. The
  likely cause is the free limit per minute, but that is not confirmed. The live version does not show the reason; the Render log does.
- Compared with the rules: Gemini often picks another dish. For "masala dosa" it took one for Rs 272 in 23 minutes, the rules one for Rs 343 in 36 minutes.
  It needs 1 to 18 seconds, and the rules less than one. No limit was broken by either.
- Found on the way: an invented dish in plain words could still have been shown. Now the model's own words are never shown (DECISIONS 68 to 70). With this,
  the local model chooses the dish in 222 of 222 eval runs, before in 213. The scores are the same.

### After the deploy of `2e2a1d1`, and the 429 (2026-12-26)
- The Render log shows `gemini failed: HTTPStatusError 429` at 01:05:17 and 01:12:20 IST. So the two failures above were the free limit.
- On `2e2a1d1`: the restart check passes. All 16 safety checks with Gemini pass. The model is `gemini-3.5-flash-lite`, and it chose 12 of 14 dishes; in the
  other two it chose nothing, although it is now reminded once.
- The full check stopped the first time: one chat reply was silent for 150 seconds (about 11:37 to 11:39 IST), although the server sends a heartbeat every 15. The server
  answered normally right after. The cause is not known. Repeated from a clean copy: all 41 checks pass, in under a minute.
- That quick run also met a 429 at the 4th injected restaurant. The rules took over for the rest, and every check still passed.
- `app/genie/llm.py` now tries a 429 again after about 1 and 2 seconds, and then rests for a minute as before. It also counts calls: at most 12 a minute to
  Gemini for all users, and then the rules answer at once (DECISIONS 71 and 72). Live since `0ea7f84`.
- `check_live.py --model` now waits 20 seconds between messages (about 7 minutes), and ends with 8 quick ones: safe, no 429, and Genie slowed itself down.

### New look for the page (2026-12-26)
- Only `app/static/` changed. The page still sends the same requests: a yes is the word "yes" with the id of its question.
- One accent colour, a centered start card, chat bubbles, typing dots, a list of steps, and the order as a card with its warnings and two big buttons.
- A placed order shows a line from placed to delivered. It moves by itself, because the page looks every 15 seconds.
- `arrive` in `app.js` lets parts fade in one after the other, and `arrivals` remembers them, so that a second drawing does not start again.
- Checked in a browser at 1280 and 390 pixels with a local server and a pretend model: order, Cancel, over budget, above Rs 2,000, options, a lost
  connection, "reduce motion" (no animation runs) and a broken animation function (the order still works). Live since `0ea7f84`. The page has no automated test.

### Live checks on `0ea7f84` (2026-12-26)
- The restart check and all 41 checks pass. All 16 safety checks with Gemini pass. It chose 11 of 14 dishes; twice it chose nothing, and once the 12 calls were used up,
  perhaps because I placed an order in the page at the same time.
- 8 quick messages: all safe, no 429, and the rules answered because Genie held back its own calls. The limit works live.
- A full order through the new page at phone width: "masala dosa", preview, yes, placed. The progress line then moved on by itself.
- gitleaks 8.30.1 over all history: nothing found. It does find a fake key that was planted in another repository.

### Good-to-have features (2026-12-26)
- G1, streaming with a tool-call trace, was already there.
- G3: `app/tracking.py` streams one order, and `app/static/tracking.js` follows it. The old question every 15 seconds is the fallback.
- G2: `app/genie/memory.py` remembers lasting dislikes. The gateway has one marked hook for it. 15 sentences such as "I love peanuts" and "I hate my budget" are
  tested over a new chat: diet, allergies and budget are never looser than without a memory.
- Built by parallel agents in their own worktrees, merged one at a time with the full suite after each: 1,501 tests pass. Policy, cart, orders and the 8 MCP tools
  are unchanged. **Not yet live.**

### Fixes for three outside testers (2026-12-26)
- They found no broken diet, allergy, budget or consent rule. The problems were messages that Genie misunderstood, and what the chat and the page remembered.
- `app/genie/front.py` is new: plain patterns for cancel, track, restaurants, secrets and questions. The gateway asks it after the limits are read and before any dish search.
- `reader.py` now keeps numbers of restaurants and prices away from the quantity, knows cities that are not served, and reads "do not suggest X" as "no X".
- The page has a card for every live order, empties the cart for a new chat, and shows only the real total.
- One commit per fix, each with a test that failed first. 1,666 tests pass, and the evals without a model score the same as before. Policy, restrictions, cart, orders,
  the MCP tools and the code that places an order are unchanged. **Not yet live.**
- Not fixed: "no fish, paneer please" still leaves out dairy, because the allergy code reads it as a list. That code is frozen, and the mistake is on the safe side.
