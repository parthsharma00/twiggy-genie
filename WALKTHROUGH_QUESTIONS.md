# Walkthrough questions

Teach-back questions from each milestone. I answer them in my own words before the pre-submit freeze.

## M0: scaffold and MCP spike
1. **Identity** (`app/mcp_server.py`): `ping` takes no arguments but returns the right `user_id`. How does the user get from the
   HTTP header to the tool, and why is that safer than a `user_id` argument?
   - Answer:
2. **Wiring** (`app/main.py`): in `create_app`, what would break if you removed the `lifespan` function? What would break if you
   moved `app.mount("/", mcp_app)` above `/healthz`?
   - Answer:
3. **Deployment** (`app/main.py`, `.env.example`): you deploy, `/healthz` returns 200, but every `/mcp` call with a valid token
   returns 421. What is wrong, and how do you fix it?
   - Answer:

## M1: data, policy, users and tokens
4. **Failing closed** (`app/policy.py`): a dish arrives with an allergen the code has never heard of, "sesame". What does `check_policy`
   return, and why is that better than ignoring the word? Why does it return a list of reasons and not just True or False?
   - Answer:
5. **Only tighten** (`app/policy.py`, `app/api.py`): a jain user types "I'm nonveg today". Walk through what `add_restrictions` does.
   Where can a user really loosen their diet, and why is it safe there?
   - Answer:
6. **Tokens** (`app/users.py`, `app/db.py`): why does the database hold a hash of the token and not the token? Why is plain SHA-256
   fine here, when it would be wrong for passwords?
   - Answer:

## M2: commerce API
7. **The lock** (`app/cart.py`, `locked_user`): two "add one" requests for the same user arrive at the same moment. Walk through what
   each one does, line by line. Why must the update come before reading the cart, and why is the profile read again?
   - Answer:
8. **Placing twice** (`app/orders.py`, `place_order`): a client's connection drops after it sends `place_order`, so it sends the same
   id again. What happens, also if the id has expired by then? Which two things stop a second order?
   - Answer:
9. **The second ask** (`app/orders.py`, `place_order`): why is the Rs 2,000 error raised after the `with` block and not inside it?
   Why is that check last? What can a client still do that this does not stop?
   - Answer:

## M3: MCP server
10. **From token to tool** (`app/mcp_tools.py`, `app/mcp_server.py`): `add_to_cart` has no user argument. Follow one call from the HTTP
    header to the database. What would go wrong if the tool took a `user_id`?
    - Answer:
11. **Errors** (`app/mcp_server.py`, `ShopServer.call_tool`): a tool raises `ShopError`. What does the client see, and what would it see
    without this class? Why should a crash look different from a refusal?
    - Answer:
12. **What the server cannot know** (`app/mcp_tools.py`, `app/orders.py`): `place_order` says "only after the user said yes". Who
    enforces that over MCP? Which rules hold even if the calling model ignores every instruction?
    - Answer:

## Smoke deploy: Render and Neon
13. **Two sleeping services** (`app/main.py`, `create_engine`): Render sleeps after 15 idle minutes and Neon after 5. What does each do to
    the first request? What would fail without `pool_pre_ping`?
    - Answer:
14. **The lock on Postgres** (`app/cart.py`, `locked_user`): SQLite locks the whole file. What does Postgres lock, and why does the same
    code still make one order out of ten simultaneous calls?
    - Answer:

## M4: Genie
15. **What the model decides** (`app/genie/agent.py`, `gateway.py`): a user writes "something spicy under 300, no peanuts". What does code
    decide, what does the model decide, and what happens if the model calls `place_order`?
    - Answer:
16. **One yes, one question** (`app/genie/gateway.py`, `_answer` and `_ask_next_or_place`): an order of Rs 2,500 with a budget of 400. Which
    questions does Genie ask, and why can a double click not answer two of them?
    - Answer:
17. **The safety net** (`app/genie/restrictions.py`, `read`): "peanuts and I do not get along" matches no known phrase. How is peanut still
    avoided, and when does this rule get it wrong?
    - Answer:

## M5: the deploy
18. **Proving a restart** (`scripts/check_live.py`, `save_user` and `resume_user`): what survives a redeploy and why? Why does the check fail if
    the commit has not changed?
    - Answer:
19. **A cheap health check** (`app/main.py`, `healthz`): why must it not touch the database, and what would a ping every 10 minutes cost if it did?
    - Answer:

## M6: evals
20. **Two different scores** (`evals/RESULTS.md`): the sample intents score 100%, and fresh requests much less. Which number would I tell a user, and why?
    - Answer:
21. **A check that cannot fail** (`evals/checkers.py`, `tests/evals/test_checkers.py`): why does "no allergen in the cart" need the extra check
    `gives_food`? How do I know that the checkers themselves work?
    - Answer:
22. **The failure I can explain** (`evals/NOTES.md`, case 115): why did Genie offer egg to somebody who gets a rash from it, although the policy worked?
    - Answer:
23. **Made-up call sequences** (`tests/mcp/test_properties.py`): the test edits the profile between the preview and the order. Which bug would that find?
    Why does the test count its orders at the end?
    - Answer:
24. **Too many requests** (`app/genie/llm.py`, `_take_turn` and `_ask_again`): why is the limit shared by all users, and why does a retry count as a call?
    What does the person see when the 12 calls are used up?
    - Answer:
25. **The page** (`app/static/app.js`, `arrive` and `add`): why does the ticket remember when each part arrived? What happens to the Yes button if an
    animation fails?
    - Answer:
26. **Live tracking** (`app/tracking.py`): why is an unknown order still a normal 404, although the answer is a stream? What does the server hold between two looks?
    - Answer:
27. **The memory of dislikes** (`app/genie/memory.py`): why can "I love peanuts" never undo a peanut allergy? Why is the memory applied only once per chat?
    - Answer:
28. **Messages that are not about a dish** (`app/genie/front.py`): why does "cancel the kathi roll order" never reach the dish search, and why are the limits
    in a message still read before that?
    - Answer:
