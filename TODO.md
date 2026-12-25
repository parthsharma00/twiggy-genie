# My list

Things only I can do. Delete this file before the final submission.

## Soon
- [ ] **Gemini key.** The first check failed with HTTP 400. Run it again in my own terminal; it now says which step failed:
  ```
  $env:GEMINI_API_KEY = [Net.NetworkCredential]::new('', (Read-Host 'Gemini key' -AsSecureString)).Password; .venv/Scripts/python scripts/check_model.py; Remove-Item Env:GEMINI_API_KEY
  ```
  - "the key itself was refused": the pasted text is not a working key. Copy it again from Google AI Studio (Get API key), without spaces or quotes.
  - "the key works, but the model did not answer": the model id is the problem. The output lists the models that the key may use. Pick one, and
    set it as `GEMINI_MODEL`.
  - PASS: add `GEMINI_API_KEY` in Render under Environment, then Manual Deploy. After that Claude runs `check_live.py URL --model`.
- [ ] **Manual Deploy** in Render whenever `app/`, `data/`, `pyproject.toml` or `uv.lock` changed. Changes to documents, tests and evals need none.
- [ ] **Manual Deploy now**, for the M6 fixes. `/healthz` must show the latest commit that changed `app/`. Then tell Claude to run the live checks.
- [ ] **Incognito order** (M5-03): open https://twiggy-genie-omsu.onrender.com in an incognito window, press Start ordering, write "masala dosa", press
  "Yes, place the order", and see "Order placed".
- [ ] **MCP Inspector order** (M3-08). Get a token, then start Inspector:
  ```
  (Invoke-RestMethod -Method Post -ContentType application/json -Uri https://twiggy-genie-omsu.onrender.com/api/eval/token -Body '{"diet":"veg","allergens":[],"city":"Bengaluru"}').token
  npx @modelcontextprotocol/inspector@2.20.0
  ```
  Connect with Streamable HTTP to `https://twiggy-genie-omsu.onrender.com/mcp`, with the header `Authorization: Bearer <token>`. Call `search_restaurants`,
  `get_menu`, `add_to_cart`, `preview_order`, then `place_order` with the confirmation id, and `track_order` with the order id.
- [ ] **Keep-awake ping.** At a service such as cron-job.org, open `https://twiggy-genie-omsu.onrender.com/healthz` every 10 minutes, **only from 08:00 to
  02:00 IST**. Around the clock could use up Render's 750 free hours, and Render then suspends the site until the next month.

## Decide
- [ ] **May Claude add `hypothesis` as a dev dependency?** M6-03 and M6-04 name it. It would be used only by tests. Until then, `tests/mcp/test_random_shopping.py` does a simpler version of the same with Python's own `random`.

## Before the freeze
- [ ] **Walkthrough questions:** answer all of WALKTHROUGH_QUESTIONS.md in my own words.
- [ ] **AI_USAGE.md:** fill in which AI chat I used for the first research, check that its description is right, and write "Where I did not use AI".
- [ ] **`.env.example`:** add the names listed in `docs/DEPLOY.md`. Claude may not open this file.
- [ ] **gitleaks:** install it, and run it over the whole history. A search by Claude for common key formats found nothing, but that is not the same.
- [ ] Check that the repository is public, and submit before **Sat 26 Dec, 23:59 IST**.
