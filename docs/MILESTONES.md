# Milestones

One milestone per session. The brief's text is verbatim; "Exit command" lines are added.
All commands use the project venv (`.venv/Scripts/python`).

## The brief
- M0 Scaffold: repo layout, uv/venv, pins, `.gitattributes`, hooks, CI-less local checks, verify the `mcp` v2 API by reading the installed package and writing a tiny spike (one tool, bearer auth, mounted in FastAPI, called from the Python client). Exit: `python -m pytest -q` green on the spike.
- M1 Data and auth: ingest and validate data, `check_policy`, opening-hours and ETA functions, users/tokens, `/api/eval/token`, profile. Exit: unit and contract tests for diet matrix, allergens, overnight hours, token endpoint green.
- M2 Commerce API: search, menu, cart, preview/place/track/cancel, simulator, REST routes. Exit: API tests, including expired/replayed/tampered confirmation, cross-user access (IDOR) returns not found.
- M3 MCP server: the 8 tools with typed schemas on top of the same service layer, both protocol eras tested, `tools/list` snapshot test. Exit: Python-client test suite plus a manual MCP Inspector run I do myself.
- M4 Genie: gateway, state machine, LLM interface, SSE chat, static UI with cart preview card and trace drawer. Exit: scripted conversation tests in deterministic mode; then a live run with Ollama.
- M5 Deploy: Dockerfile or Render start command, Neon, `/healthz`, env docs, keep-warm plan. Exit: black-box check of the LIVE URL from a clean environment: token endpoint, Inspector, one full order through Genie, incognito browser.
- M6 Evals and docs: evals, README (setup, test logins, feature status, eval results, AI usage log, MCP client config snippets), ARCHITECTURE.md (use the seven-layer view: model call, system prompt, retrieval/search, tools, permissions, guardrails, cache/router), DECISIONS.md final pass.

## Exit commands

| M | Exit command | Also needed |
|---|---|---|
| M0 | `python -m pytest -q tests/spike` | spike: one tool, bearer auth, mounted in FastAPI, called by the Python client |
| M1 | `python -m pytest -q tests/unit tests/contract/test_eval_token.py` | |
| M2 | `python -m pytest -q tests/unit tests/contract tests/api` | |
| M3 | `python -m pytest -q tests/mcp` | manual MCP Inspector run by me |
| M4 | `python -m pytest -q tests/genie` | live run with Ollama |
| M5 | `python scripts/check_live.py $LIVE_URL` | manual incognito and Inspector check |
| M6 | `python -m evals.run --trials 3` | README.md complete; ARCHITECTURE.md has a diagram, data model and trade-offs; AI_USAGE.md covers all three parts |

Every milestone also needs the full suite green: `python -m pytest -q && python -m ruff check .`

## Time budget

Written Fri 25 Dec, 10:40 IST. The deadline is Sat 26 Dec, 23:59 IST: about 37 hours on the clock, including sleep.
The brief's 28 working hours do not fit comfortably, so this targets 23.5.

| Block | Hours | Finish by |
|---|---|---|
| M0 | 1.5 | Fri 13:00 |
| M1 | 2.5 | Fri 16:00 |
| M2 | 3.5 | Fri 20:00 |
| M3, then a smoke deploy | 3.5 | Sat 00:00 |
| M4 | 5 | Sat 13:00 |
| M5 | 1.5 | Sat 15:00 |
| M6 | 4 | Sat 20:00 |
| Freeze | 2 | Sat 22:00 |

Two changes from the brief: a smoke deploy right after M3 (the hidden tests hit the live MCP server, so deployment
problems must show up early), and Hypothesis suite B plus UI polish are cut now, not at hour 14. The freeze is 2 hours, not 3.

Allowing for sleep, about 29 awake hours are left, so there are only about 5 spare. The 27th is not a buffer.
Keep 45 minutes after the freeze to rehearse the three walkthrough topics aloud.

**If behind, cut in this order** (replaces the brief's order):
1. The rest of the Hypothesis suite, and all bonus work
2. The trace drawer
3. Live order tracking over SSE (G3)
4. Eval trials from 3 to 2, keeping at least 25 intents

**Never cut:** contract exactness, the live deploy and the early one after M3, guardrails, README, ARCHITECTURE.md, the AI usage log.

## Out of scope until M0 to M6 are green (in this order of value if time remains)
Time-of-day suggestions, Hinglish handling (also report English vs Hinglish pass rates), browser voice (Web Speech API), preference memory, group orders (a trap; last). No vector databases, no agent frameworks, no OAuth.

## Gates at the end of every milestone
(1) full suite green with command output shown; (2) a demo command whose output I can read; (3) run the `reviewer` subagent on the diff against docs/SPEC.md; (4) you ask me 2 or 3 questions about the module and I answer aloud in chat; (5) update PROGRESS.md and FEATURES.json; (6) commit. If we are behind at hour 14, cut in this order: Hypothesis suite B, UI polish, all bonus items.

## Pre-submit freeze (last 3 hours)
No new features. Run: gitleaks over full history, `pip-audit`, `ruff`, `mypy`, `bandit`; confirm `.env.example`; confirm the README test steps work on a clean clone; hit the live URL from an incognito window and from MCP Inspector; confirm the repo is public.
