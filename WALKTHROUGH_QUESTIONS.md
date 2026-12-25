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
