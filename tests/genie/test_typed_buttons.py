"""Typing exactly what a button says is the same as clicking it. The page does this, so the server's
strict yes did not change."""

import json
import re
import shutil
import subprocess

import pytest


def typed(api, text: str, kind: str) -> str | None:
    """What the page's own function makes of a typed text while a question of this kind is open."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("needs node, to run the page's function")
    script = api.get("/static/app.js").text
    buttons = re.search(r"const BUTTONS = \{.*?\n\};", script, re.DOTALL)[0]
    function = re.search(r"function typedButton\(.*?\n\}", script, re.DOTALL)[0]
    call = f"console.log(JSON.stringify(typedButton({json.dumps(text)}, {json.dumps(kind)})))"
    code = f"{buttons}\n{function}\n{call}"
    done = subprocess.run(
        [node, "-e", code], capture_output=True, check=False, text=True, timeout=20
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.mark.parametrize(
    ("text", "kind", "answer"),
    [
        ("yes, go over my budget", "over_budget", "yes"),
        ("Yes, go over my budget.", "over_budget", "yes"),
        ("yes, I am sure", "high_value", "yes"),
        ("yes, cancel the order", "cancel_order", "yes"),
        ("keep the order", "cancel_order", "no"),
        # Another question's label, or anything around the label, is not that button.
        ("yes, I am sure", "over_budget", None),
        ("yes, go over my budget", "place", None),
        ("yes, go over my budget and add a lemon rice", "over_budget", None),
        ("yes, go over my budget?", "over_budget", None),
        ("go over my budget", "over_budget", None),
        ("yes, I am not sure", "high_value", None),
        ("yes, I am sure", "choose", None),
    ],
)
def test_only_the_exact_label_counts(api, text, kind, answer) -> None:
    assert typed(api, text, kind) == answer


def test_the_server_is_as_strict_as_before(person) -> None:
    p = person(budget=100)
    p.say("masala dosa")
    assert p.say("yes").asks == "over_budget"
    for text in ("yes, go over my budget and add a lemon rice", "yes, I am sure"):
        assert p.say(text).question and p.orders == []
