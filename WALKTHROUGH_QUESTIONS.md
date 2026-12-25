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
