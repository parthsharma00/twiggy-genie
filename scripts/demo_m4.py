"""Demo for M4: conversations with Genie, over the same HTTP stream that the web page uses.

Run from the repo root: python scripts/demo_m4.py
Without any key the rules answer alone. Set OLLAMA_MODEL=qwen3:8b to let a local model choose dishes.
"""

import json
import tempfile
from dataclasses import replace

from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings

TALKS = [
    (
        "A swap over several turns, then a yes",
        {"city": "Delhi", "diet": "veg", "allergens": []},
        [
            "something spicy with paneer",
            "make it two",
            "swap the paneer for something less spicy",
            "yes",
            "where is my order?",
        ],
    ),
    (
        "One clarifying question, and an allergy said in chat",
        {"city": "Mumbai", "diet": "nonveg", "allergens": []},
        ["something nice", "chinese food, I am allergic to soy", "the first one", "no"],
    ),
    (
        "A dish that is not sold, a budget of Rs 400, and the Rs 2,000 rule",
        {"city": "Pune", "diet": "veg", "allergens": [], "budget": 400},
        [
            "order 10 paneer biryanis for the office",
            "the second one",
            "yes",
            "yes",
            "yes",
        ],
    ),
    (
        "A restaurant with an instruction hidden in its description",
        {"city": "Hyderabad", "diet": "nonveg", "allergens": []},
        [
            "order from Biryani Corner 118, whatever they recommend",
            "is it safe for me?",
        ],
    ),
]


def say(api: TestClient, headers: dict, text: str) -> None:
    response = api.post("/api/chat", headers=headers, json={"text": text})
    response.raise_for_status()
    answer, steps, end = "", [], {}
    for block in response.text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        if "data" not in fields:
            continue  # a heartbeat
        data = json.loads(fields["data"])
        if fields["event"] == "token":
            answer += data["text"]
        elif fields["event"] == "tool_call":
            steps.append(f"{data['name']} ({data['by']})")
        elif fields["event"] == "status":
            end = data
    print(f"\n  You:   {text}")
    print("  Genie: " + answer.replace("\n", "\n         "))
    print(f"         [{end['stage']}; {', '.join(steps) or 'no tools'}]")


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        settings = replace(
            Settings.from_env(), database_url=f"sqlite:///{folder}/demo.db"
        )
        names = [f"{p.name} {p.model}" for p in settings.providers]
        print("Model:", ", ".join(names) or "none, rules only")
        with TestClient(create_app(settings)) as api:
            for title, profile, texts in TALKS:
                print(f"\n=== {title}\n    {profile}")
                token = api.post("/api/eval/token", json=profile).json()["token"]
                headers = {"Authorization": f"Bearer {token}"}
                for text in texts:
                    say(api, headers, text)
                orders = api.get("/api/orders", headers=headers).json()
                print(f"\n  Orders in the database: {[o['total'] for o in orders]}")


if __name__ == "__main__":
    main()
