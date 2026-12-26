# Architecture

One Python process serves everything. REST, MCP and Genie are thin layers over the same shop functions, so a rule exists only once.

## Diagram

```mermaid
flowchart TB
  person([Person in a browser]) --> page["Web page: app/static"]
  page -->|"POST /api/chat, events back"| routes[Chat routes]
  page -->|"token, profile, cart, orders"| rest
  outside([Claude, Cursor, Inspector]) -->|"/mcp with a bearer token"| mcp[MCP server: 8 tools]
  other([Any program]) -->|"/api with a bearer token"| rest[REST API]

  subgraph service["One FastAPI service on Render"]
    routes --> gateway[Genie gateway]
    gateway --> reader["Reader: limits, allergies, edits"]
    gateway --> finder["Finder: ranks what fits"]
    gateway --> agent["Model loop: picks one dish"]
    gateway --> shop
    mcp --> shop
    rest --> shop
    shop["Shop: search, cart, orders"] --> policy{{"check_policy: diet, allergens, closed, one restaurant, quantity"}}
    shop --> catalog[(Catalog in memory)]
  end

  agent -.->|"optional"| models["Gemini, Groq, OpenRouter or Ollama"]
  shop --> db[("Postgres on Neon, or SQLite")]
  gateway --> db
```

## How an order through Genie works

```mermaid
sequenceDiagram
  actor U as User
  participant G as Gateway (code)
  participant M as Model
  participant S as Shop (code)
  U->>G: something spicy under 300, no peanuts
  G->>G: read the limits, add "no peanuts" to this chat
  G->>M: the request, and tools that only return dishes that fit
  M->>G: add_to_cart(D2114)
  G->>S: add_to_cart, then preview_order
  S->>S: check_policy, both times
  S-->>G: preview and confirmation id
  G-->>U: preview card and "Shall I place it?" (the id stays here)
  U->>G: yes
  Note over G: over budget or above Rs 2,000: one more question each
  G->>S: place_order(id)
  S->>S: check the id, the cart, the policy and the budget again
  S-->>G: one order, even if this is repeated
  G-->>U: placed
```

## The seven layers

| Layer | Where | What it does |
|---|---|---|
| Model call | `app/genie/llm.py` | One client for four providers. A failure moves to the next one, and the failed one rests for a minute. After a 429 it first tries twice more. Gemini gets at most 12 calls a minute |
| System prompt | `app/genie/agent.py` | Short. It helps the model do well, but no rule depends on it |
| Retrieval | `app/genie/finder.py`, `app/search.py` | Filters and a simple ranking over the catalog in memory. No vector database: 3,000 rows with exact fields need exact filters |
| Tools | `app/mcp_tools.py`, `app/genie/agent.py` | 8 for MCP clients. 6 for Genie's own model, without preview, place or cancel |
| Permissions | `app/mcp_server.py`, `app/users.py` | The user comes only from the token. Another user's cart or order looks as if it does not exist |
| Guardrails | `app/policy.py`, `app/genie/gateway.py`, `app/genie/restrictions.py` | Diet, allergens, confirmation, budget, Rs 2,000. All in code |
| Cache and router | `app/catalog.py`, `app/genie/gateway.py` | The catalog stays in memory. The gateway decides what needs a model at all: edits, yes and no, and clear refusals do not |

The other files:

| Files | What they do |
|---|---|
| `app/main.py`, `app/settings.py` | Build the service, and read the environment variables once at startup |
| `app/api.py`, `app/shop_api.py`, `app/genie/routes.py` | The routes: users and profiles, the shop, and the chat with its page |
| `app/shop.py`, `app/cart.py`, `app/orders.py` | The shop functions that REST, MCP and Genie share |
| `app/hours.py`, `app/eta.py`, `app/errors.py` | Opening hours, delivery time, and every error code with its hint |
| `app/genie/reader.py`, `app/genie/state.py`, `app/genie/trace.py` | Read a message, keep the chat in the database, and write the optional trace file |
| `app/genie/front.py` | Recognises messages that are not about a dish, such as cancel, track and questions, before any dish search |
| `app/genie/memory.py` | Remembers lasting dislikes, and adds them to the first message of a new chat |
| `app/tracking.py` | Sends one order as a stream of events until it is delivered or cancelled |
| `app/db.py` | The tables below. `memories` is in `app/genie/memory.py` |
| `app/static/` | The page, in plain HTML, CSS and JavaScript without a build step. It draws what the server says and decides nothing |

## What the page receives

`POST /api/chat` answers with server-sent events: `status`, `tool_call`, `tool_result`, `cart_update`, `preview` and `token`. The steps arrive while
Genie works. Code writes and saves the reply first, and then sends it in pieces as `token` events.

`GET /api/orders/{order_id}/events` sends the event `order`: at once, and again when the status or the minutes left change. The server looks in the database
every 5 seconds and holds no connection in between. It ends after delivery, a cancellation or about 10 minutes, and the page then opens a new one. The page
uses `fetch`, because the browser's `EventSource` cannot send the token. While no stream is open, it asks `/api/orders` every 15 seconds.

## Data model

```mermaid
erDiagram
  users ||--|| carts : has
  carts ||--o{ cart_items : holds
  users ||--o{ tokens : "logs in with"
  users ||--o{ confirmations : previews
  users ||--o{ orders : places
  users ||--o| chats : "talks in"
  users ||--o| memories : "dislikes"
  confirmations ||--o| orders : "becomes at most one"
  users { string id PK
          string city
          string diet
          json allergens
          int budget "null means no limit"
          string address }
  carts { string user_id PK
          int version "updating it is the lock" }
  cart_items { string user_id PK
               string dish_id PK
               int qty }
  tokens { string token_hash PK "only the hash is stored"
           string user_id FK }
  confirmations { string id PK "128 random bits"
                  string fingerprint "hash of lines, prices, address, location"
                  datetime expires_at "10 minutes"
                  bool asked "first ask above Rs 2000" }
  orders { string id PK
           string confirmation_id UK
           json lines "names and prices are copied"
           int total
           datetime placed_at
           datetime cancelled_at "empty unless cancelled" }
  chats { string user_id PK
          json state
          datetime busy_until "one message at a time" }
  memories { string user_id PK
             json allergens
             json avoid "dish words and cuisines"
             json unchecked "foods the data does not list" }
```

The diagram leaves out the less important columns. Restaurants and dishes are not in the database. They are read from `data/` at startup, checked strictly, and never change.
An order's status is worked out from `placed_at` and the clock. Only a cancellation is stored.

## What keeps it correct

- **One policy function.** `check_policy` is pure, returns every reason, and refuses when something is unknown. It runs when adding,
  previewing and placing.
- **One lock per user.** Every cart, order or profile change first updates the user's `carts` row, so two requests at once wait for each other.
- **One order per confirmation.** The database has a unique key on it, and a repeated call returns the same order.
- **One yes per question.** Each question has an id, and the page answers with that id. A double click cannot confirm the next one.
- **Hidden instructions.** The restaurant `description` is never copied into any answer, tool result or prompt. The model has no tool that could
  order something or change the address.

## Trade-offs

| Choice | Gained | Given up |
|---|---|---|
| Code reads limits and allergies, not the model | Predictable, testable, works without a model | Unusual wording can be missed. A safety net then avoids every allergen named, which is sometimes too strict |
| Rules-only mode | The chat works when every provider is down | It understands less than a good model would |
| The model's own words are never shown; it can only pick a dish id | It cannot invent a dish, or claim that one is safe | No small talk, and no answers to general questions about food |
| One process, one worker | Simple; nothing to keep in sync | Limited throughput. Users, carts, orders and chats are in the database, but the count of Gemini calls is in memory, so more workers would have to share it |
| Free Render and Neon | No cost | About 30 seconds to wake up; no automatic deploys |
| Status worked out from the time | No background job that can stop | It is a simulation, not a real kitchen |
| Hours shown but not enforced | Orders work at any time of day for testing | Less realistic. `ENFORCE_HOURS=true` changes it |

**The known gap:** over MCP, a "yes" is a tool call made by somebody else's model, so the server cannot prove that a person meant it. It enforces what it
can: a valid, fresh id for exactly this cart, every rule checked again, and a forced second call above Rs 2,000. In Genie the person is really there, so
the gateway checks their own words. See the end of [DECISIONS.md](DECISIONS.md).
