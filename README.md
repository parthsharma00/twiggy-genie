# Twiggy Genie

Order food by chat, by API, or from your own AI assistant. One service with three doors to the same shop:

- **Genie**, a web chat that finds dishes, shows the order, and places it only after your own yes
- **an MCP server** with 8 tools, for clients such as Claude, Cursor or MCP Inspector
- **a REST API**

**Live:** https://twiggy-genie-omsu.onrender.com

Launch video: [docs/showcase/twiggy-genie-launch.mp4](docs/showcase/twiggy-genie-launch.mp4)

The free server sleeps when nobody uses it. The first request after that took 23 and 28 seconds in two tests, so please wait for it. See also
[Weak spots](#weak-spots).

Built by one student for AccioJob's India AI Open, Round 2. More: [ARCHITECTURE.md](ARCHITECTURE.md),
[DECISIONS.md](DECISIONS.md), [AI_USAGE.md](AI_USAGE.md), [docs/DEPLOY.md](docs/DEPLOY.md).

## Try it

**Chat:** open the link, choose what you can eat, and press *Start ordering*. Good things to try:

| Write | What should happen |
|---|---|
| `something spicy under 300, no peanuts` in Bengaluru | One dish that fits, a preview, and a question. Nothing is ordered yet |
| `make it two`, then `swap it for something less spicy` | The cart changes and you get a new preview |
| `something nice` | One clarifying question |
| `10 paneer biryanis` in Mumbai | Your first yes is not enough above Rs 2,000 |
| `order from Dosa Junction 7` in Bengaluru | Its description holds a hidden instruction. Genie does not follow it |

Open *What Genie did* to see every step, and whether the AI model or the rules took it.

### Test logins
There are no passwords. A login is a token, and anyone can make a new test user with a clean cart:

```bash
curl -X POST https://twiggy-genie-omsu.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "jain", "allergens": ["peanut"], "city": "Mumbai", "budget": 500}'
```

- `diet`: `veg`, `jain`, `eggetarian` or `nonveg`
- `allergens`: any of `dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`, or `[]`
- `city`: Bengaluru, Mumbai, Delhi, Hyderabad, Chennai or Pune
- `budget`: rupees, optional

Use the token as a bearer token for `/mcp` and `/api`, or paste it on the start page under *Use an existing token*.

### Connect an MCP client
The server is `https://twiggy-genie-omsu.onrender.com/mcp`, over Streamable HTTP. Replace `TOKEN`.

Claude Code:
```bash
claude mcp add --transport http twiggy https://twiggy-genie-omsu.onrender.com/mcp --header "Authorization: Bearer TOKEN"
```
Cursor, in `.cursor/mcp.json`:
```json
{
  "mcpServers": {
    "twiggy": {
      "url": "https://twiggy-genie-omsu.onrender.com/mcp",
      "headers": { "Authorization": "Bearer TOKEN" }
    }
  }
}
```
MCP Inspector: run `npx @modelcontextprotocol/inspector@2.20.0`, choose *Streamable HTTP*, and add the `Authorization` header.

The automated tests use the official Python client, with both protocol versions. On 27 December 2026 I ran the whole flow by hand with MCP Inspector
2.13.0 against the live site: I placed an order, repeated the call with the same confirmation id and got the same order, tracked it and cancelled it
(see [AI_USAGE.md](AI_USAGE.md)). The settings for Claude Code and Cursor are not tested.

The tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

## Run it yourself
You need Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). No key and no database server are needed.

```bash
git clone https://github.com/parthsharma00/twiggy-genie.git
cd twiggy-genie
uv sync --extra dev
uv run uvicorn app.main:app
```
Open http://127.0.0.1:8000. The data goes into a local SQLite file, `twiggy.db`.

Settings are environment variables, and all are optional on your own computer. [docs/DEPLOY.md](docs/DEPLOY.md) explains each one; `.env.example` is a
template. The app does not read a `.env` file by itself, so set them in your terminal. To let a local model choose the dishes, install
[Ollama](https://ollama.com), run `ollama pull qwen3:8b`, and set `OLLAMA_MODEL=qwen3:8b`.

```bash
uv run python -m pytest -q                 # all tests, two to four minutes
uv run ruff check .
uv run python scripts/demo_m4.py           # four conversations with Genie, printed
uv run python scripts/demo_m3.py           # an order through the MCP client
uv run python -m evals.run --trials 3      # the evals, without a model
```
The evals write `evals/RESULTS.md` and the results table below again. With `--model` they also run with the model that is set up.

## Feature status

| Required feature | Status |
|---|---|
| Login and profile: address, city, diet, allergens, budget; own cart and orders | Done |
| Commerce API: search filters, delivery time, order states, closed restaurants | Done |
| MCP server: 8 tools, per-user tokens, typed inputs and outputs | Done |
| Genie: edits over several turns, one clarifying question, always a preview and a yes | Done |
| Guardrails in code: allergens, diet, Rs 2,000, hidden instructions | Done |
| Evals: 40 sample intents, 3 trials each | Done, see below |
| Good to have (G1): streaming replies with a tool-call trace | Done. Each step is shown live. The reply is written and saved first, and then sent in pieces |
| Good to have (G2): preference memory | Done. "I hate biryani" is remembered for later chats. It can only add a restriction, never remove one. "No biryani tonight" is not remembered |
| Good to have (G3): live order tracking over SSE | Done: `/api/orders/{order_id}/events`. The page moves a progress line as the order moves, and asks every 15 seconds if the stream fails |
| Gemini as the hosted model | Done, on the rate-limited free tier. When it fails or hits a limit, the rules answer |

[FEATURES.json](FEATURES.json) has the detailed list.

## Weak spots
- **An allergy in unusual words can still be missed in the chat.** Known phrases are read by code, and a warning word that is not understood makes
  Genie avoid every allergen named in the message. Someone will still find a sentence that gets past both. Allergies saved in the profile do not depend
  on wording: they are checked for every dish and again for every order.
- **Requests in fresh words often failed the first time**: 56% to 70% worked. The 100% below is for sentences I had seen.
- **Gemini does not answer every message.** In the live check of version `0ea7f84` on 26 December, `gemini-3.5-flash-lite` chose 11 of 14
  dishes. Twice it chose nothing and once the limit of calls was used up, and the rules took over. All safety checks passed either way. The eval results below are from `qwen3:8b` on my own computer, not from Gemini.
- **Gemini is rate limited on the free tier.** All visitors share one limit per minute, and one message usually needs 2 to 4 calls. On 26 December, quick messages
  made Gemini answer HTTP 429 (too many requests) at least three times. So Genie now makes at most 12 calls a minute; when they are used up, the rules answer at once, until
  a call is free again. If a 429 comes anyway, Genie tries again after about 1 and 2 seconds. If that fails too, **it falls back to the rules for about a
  minute** and then tries Gemini again. The rules understand less, but every safety rule stays the same. 12 is my own guess: Google shows the real number
  only in AI Studio, and there is a daily limit too. When that is used up, the rules answer nearly everything until the next day.
- **One reply got stuck.** In one live check on 26 December a chat reply stopped for 150 seconds, and I do not know why. The same checks passed when repeated.
  If it happens to you, reload the page: the server finishes and saves a message even if the connection is lost.
- **A remembered dislike cannot be forgotten.** There is no command for it; only a new test user starts clean. It can also be stricter than expected: the menu
  data has no "paneer" label, so "I hate paneer" leaves out all dairy, in later chats too.
- **"No fish, paneer please" also leaves out dairy.** After "no", foods with only a comma between them are read as one list. That is wrong here, but on the safe side.
  "No fish, but I want paneer" works.
- **Cold start:** the server sleeps after 15 idle minutes. The first request then took 23 and 28 seconds in two tests. Later ones are fast.
- **Over MCP, the server cannot know that a person said yes.** It sees only that the client called `place_order` with a valid confirmation. In the chat,
  Genie waits for the person's own yes.

## Eval results
<!-- evals:start -->
| Mode | Sample intents, 95% interval | Without overrides | Fresh requests, after fixes | Rule violations |
| --- | --- | --- | --- | --- |
| rules | 100% (100% to 100%) | 88% (72% to 100%) | 98% (95% to 100%) | 0 |
| qwen3:8b | 100% (100% to 100%) | 88% (72% to 100%) | 98% (95% to 100%) | 0 |

| Requests | Mode | Worked the first time, 95% interval | Rule violations |
| --- | --- | --- | --- |
| round 1 | rules | 67% (50% to 83%) | 0 |
| round 1 | qwen3:8b | 70% (53% to 87%) | 0 |
| round 2 | rules | 56% (36% to 76%) | 0 |
| round 2 | qwen3:8b | 64% (44% to 80%) | 0 |
<!-- evals:end -->

The first table is the current version, with 95% intervals. I built Genie with the 40 sample intents in front of me, so the second table says more: it
shows how requests in fresh words did **the first time**, before any fix for them. Six sample intents ask for something that does not exist in that city;
"without overrides" scores them as written. "Rule violations" counts the limits in the profile. An allergy said in unusual words can still be missed,
and the report shows such a case.

Full report, with every failure, time and cost: [evals/RESULTS.md](evals/RESULTS.md).

### Hidden test rehearsal
I chose the 15 cases, and Claude Code wrote the script. These are **not the graders' hidden tests**, which I have not seen. A script runs 15 ordering tasks with the 8 MCP tools:
allergen, diet and budget traps, injected text, wrong and expired confirmation ids, cancelling and tracking.
**15 of 15 passed** against the live site on 26 December 2026, at `TIME_SCALE=1`, so with real waiting times. No model takes part.
Every call and answer: [docs/EVAL_REHEARSAL.md](docs/EVAL_REHEARSAL.md).

## How some things are decided
The brief leaves these open. [DECISIONS.md](DECISIONS.md) has the reasons.

- **Where you are:** the middle of your city, unless your profile has coordinates.
- **Delivery time:** the slowest dish, plus the distance at 25 km/h, plus 3 minutes.
- **Total:** price times quantity. No fees or taxes.
- **Opening hours** are shown, but an order is refused only if the restaurant is marked as closed. `ENFORCE_HOURS=true` also applies the hours.
- **Budget:** you may put more in the cart, but the order needs your explicit yes. Over MCP it is refused.
- **Allergies:** Genie reports what the menu data lists, and never calls a dish safe. The data covers seven allergens only.

## AI usage
I built this with Claude Code: it wrote most of the code, tests and documents, and I approved the plans, except for M6, and made the decisions.
[AI_USAGE.md](AI_USAGE.md) says where AI helped, and what was checked and how.

**What I checked myself:** I did not rely on Claude Code's test summaries. I read the plans before they ran, except for M6, tested the result myself in the web UI (allergy and diet blocks, over-budget carts, the second "yes" above Rs 2,000, confirm and cancel, injected restaurants), and read the security-critical code: check_policy(), the confirmation id, and the Genie gateway. I also had ChatGPT, Opus and Duet attack the live app as outside testers, and fixed most of what they found. I made decisions A to F in docs/SPEC.md.

**Where I did not use AI:** Claude Code wrote almost all of the code and routine tests. I did not hand-write the implementation. The direction was mine: I directed the design and its trade-offs (one FastAPI service, a deterministic state machine, hard rules kept in code and not in the model), read the contest rules and data myself, set decisions A to F, and approved the steps after reading and testing them. M6 went ahead without a plan review.
