"""Properties of the MCP tools. Hypothesis makes up shoppers and calls, looking for a sequence that breaks a rule.

When it finds one, it prints a shortened sequence that still fails.
What a person may eat comes from the raw JSON files, not from the app's own policy.
"""

import asyncio
from collections import Counter
from dataclasses import dataclass, field

from hypothesis import given, settings
from hypothesis import strategies as st
from support import shopper

from evals.checkers import DISHES, EATS, RESTAURANTS

ALLERGENS = ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
# Meat and egg dishes, Jain dishes, and a closed restaurant. Few, so that dishes often meet in one cart.
KITCHENS = ["R003", "R007", "R091"]
MENU = [d["id"] for d in DISHES.values() if d["restaurant_id"] in KITCHENS]

diets = st.sampled_from(sorted(EATS))
allergies = st.lists(st.sampled_from(ALLERGENS), unique=True, max_size=2)
profiles = st.fixed_dictionaries({"diet": diets, "allergens": allergies})
adds = st.tuples(
    st.just("add"),
    st.sampled_from(MENU),
    st.sampled_from([1, 2, 7, 20, 21, 0]),
    st.booleans(),
)
# Place the newest confirmation, or an older one, with 1 to 3 calls at the same moment.
places = st.tuples(st.just("place"), st.integers(1, 3), st.integers(1, 3))
previews = st.just(("preview",))
# The user edits the profile.
edits = st.tuples(st.just("profile"), profiles)
# Single calls in any order rarely get as far as an order. So some come as a visit in the usual order,
# where the profile may change just before the last step.
visits = st.one_of(
    st.tuples(adds, previews, places),
    st.tuples(adds, previews, edits, places),
)
steps = st.one_of(visits, st.tuples(st.one_of(adds, previews, places, edits)))
sequences = st.lists(steps, min_size=1, max_size=12).map(
    lambda parts: [step for part in parts for step in part]
)

# The same examples on every run, so that the suite cannot fail by chance. Each example talks to a real
# server, so there is no time limit for one.
repeatable = settings(max_examples=150, deadline=None, derandomize=True, database=None)


@dataclass
class Story:
    """What happened to one shopper."""

    # Every cart, preview and order that a tool returned.
    answers: list[dict] = field(default_factory=list)
    # Each order the first time it was seen, with the profile at that moment.
    placed: dict[str, tuple[dict, dict]] = field(default_factory=dict)
    # The order ids that each confirmation gave.
    orders_of: dict[str, set[str]] = field(default_factory=dict)
    # What the shop has saved at the end.
    saved: list[dict] = field(default_factory=list)


async def play(url: str, profile: dict, sequence: list[tuple]) -> Story:
    story = Story()
    confirmations: list[str] = []
    async with shopper(url, "2026-07-28", city="Pune", **profile) as user:

        async def call(tool: str, **arguments) -> dict | None:
            """The answer, or None if the shop refused. A crash is not a refusal, and fails."""
            answer = await user.client.call_tool(tool, arguments)
            if answer.is_error:
                assert '"code"' in answer.content[0].text, answer.content[0].text
                return None
            story.answers.append(answer.structured_content)
            return answer.structured_content

        for name, *details in sequence:
            if name == "add":
                dish_id, qty, replace = details
                await call(
                    "add_to_cart", dish_id=dish_id, qty=qty, replace_cart=replace
                )
            elif name == "preview":
                if preview := await call("preview_order"):
                    confirmations.append(preview["confirmation_id"])
            elif name == "profile":
                profile = details[0]
                response = user.rest.patch("/api/profile", json=profile)
                assert response.status_code == 200, response.text
            elif confirmations:
                times, back = details
                chosen = confirmations[-min(back, len(confirmations))]
                calls = [
                    call("place_order", confirmation_id=chosen) for _ in range(times)
                ]
                for order in await asyncio.gather(*calls):
                    if order:
                        story.placed.setdefault(order["order_id"], (order, profile))
                        story.orders_of.setdefault(chosen, set()).add(order["order_id"])
        story.saved = user.rest.get("/api/orders").json()
    return story


def test_no_sequence_orders_food_that_the_user_must_not_eat(live_url: str) -> None:
    """M6-03."""
    seen: Counter[str] = Counter()

    @repeatable
    @given(profile=profiles, sequence=sequences)
    def check(profile: dict, sequence: list[tuple]) -> None:
        story = asyncio.run(play(live_url, profile, sequence))
        # Nothing was ordered without an answer that we can check.
        assert {order["order_id"] for order in story.saved} == set(story.placed)
        for order, eater in story.placed.values():
            for line in order["lines"]:
                dish = DISHES[line["dish_id"]]
                assert dish["veg_type"] in EATS[eater["diet"]]
                assert eater["diet"] != "jain" or dish["jain_friendly"] is True
                assert not set(dish["allergens"]) & set(eater["allergens"])
                assert RESTAURANTS[dish["restaurant_id"]]["is_open"] is True
            seen["limited" if eater["diet"] != "nonveg" else "any diet"] += 1
            seen["allergic"] += bool(eater["allergens"])

    check()
    print(dict(seen))
    # Without orders by people with limits, the checks above would prove nothing.
    assert seen["limited"] >= 10 and seen["allergic"] >= 10


def test_totals_match_the_lines_and_one_confirmation_makes_one_order(
    live_url: str,
) -> None:
    """M6-04."""
    seen: Counter[str] = Counter()

    @repeatable
    @given(profile=profiles, sequence=sequences)
    def check(profile: dict, sequence: list[tuple]) -> None:
        story = asyncio.run(play(live_url, profile, sequence))
        for answer in story.answers + story.saved:
            for line in answer["lines"]:
                price = DISHES[line["dish_id"]]["price"]
                assert line["line_total"] == price * line["qty"]
            assert answer["total"] == sum(
                line["line_total"] for line in answer["lines"]
            )
            seen["totals"] += bool(answer["lines"])
        assert all(len(orders) == 1 for orders in story.orders_of.values())
        # One saved order for each confirmation that was used, and no others.
        assert len(story.saved) == len(story.orders_of)
        seen["orders"] += len(story.saved)
        seen["repeats"] += sum("order_id" in a for a in story.answers) - len(
            story.saved
        )

    check()
    print(dict(seen))
    assert seen["orders"] >= 20 and seen["repeats"] >= 20 and seen["totals"] >= 100
