# Progress

**Now:** M0 done: one FastAPI app serves `/healthz` and an authenticated `/mcp` with a temporary `ping` tool.
**Next:** M1. Exit command: `python -m pytest -q tests/unit tests/contract/test_eval_token.py`
**Open:** answer the questions in WALKTHROUGH_QUESTIONS.md before the freeze.
**For M3:** any request with an `Origin` header gets a 403 on `/mcp` (no origins are allowed). Check MCP Inspector, then decide.
**For M5:** set `ALLOWED_HOSTS` to the deployed host, or every `/mcp` call returns 421.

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
