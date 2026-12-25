"""Random calls to the MCP tools, in any order. Whatever a client does, some things must stay true.

The food rules come from evals/checkers.py, which reads the raw JSON files and not the app's policy.
"""

import json
import random
from collections import Counter

import pytest
from support import shopper

from evals.checkers import DISHES, EATS, RESTAURANTS

ALLERGENS = ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
STEPS = 120

pytestmark = pytest.mark.anyio


def may_eat(dish: dict, diet: str, allergens: list[str]) -> bool:
    return (
        dish["veg_type"] in EATS[diet]
        and (diet != "jain" or dish["jain_friendly"] is True)
        and not set(dish["allergens"]) & set(allergens)
        and RESTAURANTS[dish["restaurant_id"]]["is_open"] is True
    )


@pytest.mark.parametrize("seed", range(8))
async def test_no_sequence_of_calls_breaks_a_rule(live_url: str, seed: int) -> None:
    pick = random.Random(seed)
    diet = pick.choice(list(EATS))
    allergens = pick.sample(ALLERGENS, pick.randint(0, 3))
    budget = pick.choice([None, 1500, 5000])
    # A few restaurants only, so that dishes often meet in one cart.
    places = pick.sample(sorted(RESTAURANTS), 4)
    dishes = [d["id"] for d in DISHES.values() if d["restaurant_id"] in places]
    seen_ids = ["0" * 32]
    orders: dict[str, str] = {}  # confirmation id -> order id
    previews: dict[str, dict] = {}
    asked_again: set[str] = set()  # confirmations that were refused once above Rs 2,000
    refusals: Counter[str] = Counter()

    profile = {"city": "Pune", "diet": diet, "allergens": allergens, "budget": budget}
    async with shopper(live_url, "2026-07-28", **profile) as user:
        for _ in range(STEPS):
            tool = pick.choice(
                ["add_to_cart"] * 5
                + ["preview_order"] * 3
                + ["place_order"] * 4
                + ["view_cart"]
            )
            arguments = {
                "add_to_cart": {
                    "dish_id": pick.choice(dishes),
                    "qty": pick.choice([1, 1, 2, 5, 20, 21, 0, -1]),
                    "replace_cart": pick.random() < 0.3,
                },
                "place_order": {"confirmation_id": pick.choice(seen_ids[-3:])},
            }.get(tool, {})
            answer = await user.client.call_tool(tool, arguments)
            if answer.is_error:
                # A crash has no such code, and fails here.
                error = json.loads(answer.content[0].text)["error"]
                code = error["code"]
                refusals.update({code, *error["reasons"]})
                if code == "HIGH_VALUE_CONFIRMATION_REQUIRED":
                    assert arguments["confirmation_id"] not in asked_again
                    asked_again.add(arguments["confirmation_id"])
                continue
            result = answer.structured_content

            assert result["total"] == sum(
                line["line_total"] for line in result["lines"]
            )
            for line in result["lines"]:
                dish = DISHES[line["dish_id"]]
                assert may_eat(dish, diet, allergens), (seed, dish["id"])
                assert line["line_total"] == dish["price"] * line["qty"]
                assert 1 <= line["qty"] <= 20
            assert (
                len(
                    {
                        DISHES[line["dish_id"]]["restaurant_id"]
                        for line in result["lines"]
                    }
                )
                <= 1
            )

            if tool == "preview_order":
                seen_ids.append(result["confirmation_id"])
                previews[result["confirmation_id"]] = result
            if tool == "place_order":
                shown = previews[arguments["confirmation_id"]]
                assert result["lines"] == shown["lines"]
                if result["total"] > 2000:
                    assert arguments["confirmation_id"] in asked_again
                assert budget is None or result["total"] <= budget
                # The same confirmation always gives the same order.
                known = orders.setdefault(
                    arguments["confirmation_id"], result["order_id"]
                )
                assert known == result["order_id"]

        saved = user.rest.get("/api/orders").json()
        assert {order["order_id"] for order in saved} == set(orders.values())
        assert len(saved) == len(orders)
    # The sequence must have met the rules it is meant to test.
    assert orders, "nothing was ordered"
    if diet != "nonveg":
        assert refusals["DIET_VIOLATION"]
    if any(set(DISHES[d]["allergens"]) & set(allergens) for d in dishes):
        assert refusals["ALLERGEN_CONFLICT"] or refusals["DIET_VIOLATION"]
    assert refusals["CONFIRMATION_INVALID"] and refusals["CART_RESTAURANT_MISMATCH"]
