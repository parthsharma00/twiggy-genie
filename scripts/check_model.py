"""Check that the model keys in the environment really work, one provider at a time.

Run from the repo root, with the key only in your own terminal: python scripts/check_model.py
It makes 2 to 4 small requests per provider, and never prints a key.
"""

import json
import re
import sys
import time

import httpx2

from app.genie.agent import TOOLS
from app.genie.llm import Models, Provider
from app.settings import Settings

QUESTION = [
    {"role": "system", "content": "Use the tools to choose one dish for the person."},
    {"role": "user", "content": "I would like a masala dosa"},
]
DISHES = {"dishes": [{"id": "D0001", "name": "Masala Dosa", "price": 343}], "total": 1}


def models_offered(provider: Provider) -> list[str]:
    """The model ids this key may use, as the provider lists them."""
    headers = {"Authorization": f"Bearer {provider.api_key or 'none'}"}
    url = f"{provider.base_url}/models"
    response = httpx2.get(url, headers=headers, timeout=20)
    response.raise_for_status()
    return [model["id"].removeprefix("models/") for model in response.json()["data"]]


def reason(response: httpx2.Response) -> str:
    """The provider's own code words, such as API_KEY_INVALID. Never its text, which may quote the request."""
    codes = re.findall(r'"([A-Z][A-Z_]{5,})"', response.text)
    if "API_KEY_INVALID" in codes:
        return (
            "API_KEY_INVALID: this is not a working key. Copy it again, without spaces."
        )
    return ", ".join(dict.fromkeys(codes))


def choose_a_dish(provider: Provider) -> str:
    """The same two steps that Genie needs: search, then add. Returns what went wrong, or nothing."""
    models = Models([provider])
    messages = list(QUESTION)
    searched = False
    try:
        for _ in range(3):
            message = models._ask(provider, messages, TOOLS, 20).message
            calls = message.get("tool_calls") or []
            names = [call["function"]["name"] for call in calls]
            print(f"      it called: {', '.join(names) or 'nothing'}")
            if "add_to_cart" in names:
                call = calls[names.index("add_to_cart")]
                chosen = json.loads(call["function"]["arguments"]).get("dish_id")
                right = searched and chosen == "D0001"
                return "" if right else f"it chose {chosen!r} without a search result"
            searched = searched or "search_dishes" in names
            if not calls:
                return "it answered without using a tool"
            messages.append(message)
            messages += [
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps(DISHES),
                }
                for call in calls
            ]
        return "it never chose a dish"
    finally:
        models.close()


def check(provider: Provider) -> bool:
    print(f"\n{provider.name}, model {provider.model}")
    step = "the key itself was refused"
    try:
        offered = models_offered(provider)
        step = "the key works, but the model did not answer"
        known = provider.model in offered
        print(f"      listed for this key: {'yes' if known else 'NO'}")
        if not known:
            print(f"      some that are: {', '.join(sorted(offered)[:40])}")
        started = time.perf_counter()
        problem = choose_a_dish(provider)
    except httpx2.HTTPStatusError as error:
        problem = f"HTTP {error.response.status_code} {reason(error.response)} ({step})"
    except (httpx2.HTTPError, ValueError, LookupError, TypeError) as error:
        problem = type(error).__name__
    print(
        f"FAIL  {problem}"
        if problem
        else f"PASS  {time.perf_counter() - started:.1f} s"
    )
    return not problem


if __name__ == "__main__":
    providers = Settings.from_env().providers
    if not providers:
        sys.exit(
            "No model is set. Set GEMINI_API_KEY, or another one, in this terminal."
        )
    results = [check(provider) for provider in providers]
    sys.exit(0 if all(results) else 1)
