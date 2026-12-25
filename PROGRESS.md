# Progress

**Now:** M3 done, except one manual step: place a full order from MCP Inspector (M3-08 stays false until then).
**Next:** the smoke deploy, then M4.
**Open:** answer the questions in WALKTHROUGH_QUESTIONS.md before the freeze.
**Before the smoke deploy:** Postgres needs a driver (`psycopg`), a new dependency to approve.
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
