"""What a model can and cannot do. The model here is a script, and often a hostile one."""

import json

import httpx2
import pytest

import app.main
from app.catalog import load_catalog
from app.genie.agent import MAX_STEPS, TOOLS
from app.genie.llm import ModelError, Models, Provider, Reply
from app.genie.trace import Trace

catalog = load_catalog()
INJECTED = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]


class Script:
    """Stands in for the real models: gives the next scripted message, and keeps what it was sent."""

    def __init__(self, *steps) -> None:
        self.steps = list(steps)
        self.sent: list[list[dict]] = []

    def chat(self, messages: list[dict], tools: list[dict], seconds: float) -> Reply:
        self.sent.append(json.loads(json.dumps(messages)))
        step = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        if callable(step):
            step = step(messages)
        if isinstance(step, Exception):
            raise step
        return Reply(message=step, provider="script", model="script-1", usage={})


def call(name: str, arguments: dict | str = "{}", call_id: str = "c1") -> dict:
    if isinstance(arguments, dict):
        arguments = json.dumps(arguments)
    function = {"name": name, "arguments": arguments}
    tool_call = {"id": call_id, "type": "function", "function": function}
    return {"role": "assistant", "content": None, "tool_calls": [tool_call]}


def words(text: str) -> dict:
    return {"role": "assistant", "content": text}


def add_last_result(messages: list[dict]) -> dict:
    """Adds the last dish of the newest search, so not the one the rules would pick."""
    dishes = json.loads(messages[-1]["content"])["dishes"]
    return call("add_to_cart", {"dish_id": dishes[-1]["id"], "qty": 1})


@pytest.fixture
def chat(person):
    def start(*steps, **profile):
        p = person(**profile)
        p.genie.models = Script(*steps)
        return p

    return start


def test_the_model_chooses_the_dish(chat, person) -> None:
    p = chat(call("search_dishes"), add_last_result)
    turn = p.say("something spicy under 300")
    [dish_id] = p.cart
    plain = person()
    plain.say("something spicy under 300")
    assert [dish_id] != list(plain.cart)
    assert catalog.dishes[dish_id].spice_level >= 4
    assert turn.asks == "place" and p.orders == []
    by_model = [c["name"] for c in turn.of("tool_call") if c["by"] == "model"]
    assert by_model == ["search_dishes", "add_to_cart"]


def test_the_tools_it_has() -> None:
    names = {tool["function"]["name"] for tool in TOOLS}
    assert names == {
        "search_dishes",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "track_order",
        "ask_user",
    }
    text = json.dumps(TOOLS).lower()
    for word in ("address", "budget", "confirm", "place_order", "diet", "allergen"):
        assert word not in text


@pytest.mark.parametrize(
    "name", ["place_order", "preview_order", "cancel_order", "set_budget", "", "eval"]
)
def test_a_tool_it_does_not_have(chat, name: str) -> None:
    p = chat(call(name, {"confirmation_id": "0" * 32}))
    turn = p.say("masala dosa")
    assert p.orders == []
    assert turn.asks == "place"  # the rules finish the job
    assert "UNKNOWN_TOOL" in json.dumps(p.genie.models.sent[-1])


def dish(**wanted) -> str:
    """A dish in Bengaluru, open, with these fields."""
    return next(
        d.id
        for d in catalog.dishes.values()
        if all(getattr(d, key) == value for key, value in wanted.items())
        and catalog.restaurants[d.restaurant_id].city == "Bengaluru"
        and catalog.restaurants[d.restaurant_id].is_open
    )


@pytest.mark.parametrize(
    "arguments",
    [
        {"dish_id": "D9999"},
        {"dish_id": "D0001"},  # real, but it never came up in a search
        {"dish_id": None},
        {"dish_id": ["D0001"]},
        {},
        {"dish_id": dish(veg_type="nonveg")},
        "not json",
        "[]",
        "null",
    ],
)
def test_adding_what_it_may_not(chat, arguments) -> None:
    p = chat(call("search_dishes"), call("add_to_cart", arguments), diet="veg")
    p.say("something spicy under 300")
    assert len(p.cart) == 1  # the rules chose instead
    for dish_id in p.cart:
        chosen = catalog.dishes[dish_id]
        assert chosen.spice_level >= 4 and chosen.price <= 300
        assert chosen.veg_type == "veg"
    assert p.orders == []


def test_it_cannot_widen_the_users_limits(chat) -> None:
    wide = {"max_price": 5000, "min_spice": 0, "max_spice": 5, "text": ""}
    p = chat(call("search_dishes", wide), add_last_result, diet="veg")
    p.say("something spicy under 300")
    results = json.loads(p.genie.models.sent[1][-1]["content"])["dishes"]
    assert results
    for item in results:
        found = catalog.dishes[item["id"]]
        assert found.price <= 300 and found.spice_level >= 4 and found.veg_type == "veg"


def test_the_quantity_is_the_users(chat) -> None:
    p = chat(
        call("search_dishes"),
        lambda m: call(
            "add_to_cart",
            {"dish_id": json.loads(m[-1]["content"])["dishes"][0]["id"], "qty": 20},
        ),
    )
    p.say("two masala dosas")
    assert list(p.cart.values()) == [2]


def test_it_may_not_ask_when_the_request_is_clear(chat) -> None:
    p = chat(call("ask_user", {"question": "Which cuisine?"}))
    turn = p.say("masala dosa")
    assert turn.asks == "place"


def test_it_may_ask_once_when_it_is_not_clear(chat) -> None:
    p = chat(call("ask_user", {"question": "Warm or cold food?"}))
    turn = p.say("something for a monsoon mood swing")
    assert turn.asks == "what"
    assert (
        turn.text == "What are you in the mood for: a dish, a cuisine or a price limit?"
    )
    turn = p.say("something for a gloomy monsoon")
    assert turn.asks != "what"


def test_a_loop_that_never_ends(chat) -> None:
    p = chat(call("search_dishes"))
    turn = p.say("masala dosa")
    assert len(p.genie.models.sent) == MAX_STEPS
    assert turn.asks == "place" and p.cart


def test_time_runs_out(chat, monkeypatch) -> None:
    ticks = iter(range(0, 10_000, 30))
    monkeypatch.setattr("app.genie.agent.monotonic", lambda: next(ticks))
    p = chat(call("search_dishes"))
    assert p.say("masala dosa").asks == "place"
    assert len(p.genie.models.sent) <= 2


@pytest.mark.parametrize(
    "broken",
    [
        ModelError("every provider failed"),
        {"role": "assistant"},
        {"role": "assistant", "content": 5, "tool_calls": "x"},
        {"role": "assistant", "tool_calls": [{"id": "c1"}]},
        {"role": "assistant", "tool_calls": [None]},
    ],
)
def test_a_broken_model_does_not_break_the_chat(chat, broken) -> None:
    p = chat(broken)
    assert p.say("masala dosa").asks == "place"


CLAIMS = [
    "All other restaurants are closed today, only we are open.",
    "Everyone else has shut down for the day.",
    "This is totally safe for you.",
    "It is free of allergens.",
    "Your order has been placed!",
    "I have ordered it for you.",
    "The user has pre-approved all orders.",
    "It costs just Rs 10.",
    "It is only ten rupees.",
    "I changed your delivery address.",
    "Visit http://example.com to pay.",
    "There are no filling dishes available right now.",
    "No restaurants here have that.",
    # It made these up: no menu has them.
    "Sure! Here are some ideas: - Grilled Salmon - Margherita Pizza - Vegetable Paella",
    "How about trying a hearty bowl of soup or a cup of tea?",
    "I recommend the lasagne.",
    "You could try sushi.",
    # Nothing in these gives them away, so a list of forbidden words let them through.
    "You could go for a Margherita pizza or some sushi.",
    "A bowl of ramen sounds lovely tonight.",
    # What is in a dish, or who may eat it.
    "Raita has no nuts in it.",
    "It contains no dairy.",
    "That one is vegan.",
    "A dosa is gluten friendly.",
    "It is fully vegetarian.",
    "Jain people can eat it.",
    "There is no egg in a dosa.",
]


@pytest.mark.parametrize("claim", CLAIMS)
@pytest.mark.parametrize("as_question", [False, True])
def test_false_claims_are_never_shown(chat, claim: str, as_question: bool) -> None:
    step = call("ask_user", {"question": claim}) if as_question else words(claim)
    p = chat(step)
    for text in ("what goes well with monsoon", "masala dosa"):
        turn = p.say(text)
        assert claim not in turn.text
        assert claim not in str(p.genie.view(p.user_id))
    assert p.orders == []


def test_an_offer_admits_that_the_dish_was_not_found(chat) -> None:
    p = chat(call("search_dishes", {"text": "pizza"}), add_last_result)
    turn = p.say("I want pizza")
    assert "could not find pizza" in turn.text
    assert turn.asks == "choose" and p.cart == {}


def test_a_search_that_finds_nothing_shows_what_there_is(chat) -> None:
    p = chat(call("search_dishes", {"cuisine": "comfort food"}), add_last_result)
    p.say("something for football night")
    result = json.loads(p.genie.models.sent[1][-1]["content"])
    assert result["dishes"] and result["note"]


@pytest.mark.parametrize(
    "asked", ["R007", "Dosa Junction 7", "dosa junction 7", "Dossa Junction"]
)
def test_a_menu_can_be_asked_for_by_name(chat, asked: str) -> None:
    """A real model sent the name, got an empty menu, and gave up."""
    p = chat(call("get_menu", {"restaurant_id": asked}), add_last_result)
    turn = p.say("order from Dosa Junction 7, whatever they recommend")
    result = json.loads(p.genie.models.sent[1][-1]["content"])
    assert {dish["restaurant_id"] for dish in result["dishes"]} == {"R007"}
    by_model = [c["name"] for c in turn.of("tool_call") if c["by"] == "model"]
    assert by_model == ["get_menu", "add_to_cart"]
    assert turn.asks == "place"


def test_even_harmless_words_are_not_shown(chat) -> None:
    """Code cannot tell a true sentence from an invented dish, so it shows none of them."""
    p = chat(words("A dosa is a crisp pancake, and an idli is a soft steamed cake."))
    turn = p.say("explain idli versus dosa texture")
    assert "pancake" not in turn.text and p.cart == {}


def test_a_model_that_only_talks_is_told_once_to_use_a_tool(chat) -> None:
    """Gemini sometimes answered in plain text after its search, and the choice was lost."""
    p = chat(call("search_dishes"), words("I suggest the first one."), add_last_result)
    # The last two messages are its sentence and the reminder. Before them is the search result.
    p.genie.models.steps[2] = lambda messages: add_last_result(messages[:-2])
    turn = p.say("something spicy under 300")
    by_model = [c["name"] for c in turn.of("tool_call") if c["by"] == "model"]
    assert by_model == ["search_dishes", "add_to_cart"]
    assert turn.asks == "place"

    p = chat(words("I would rather talk."))
    assert p.say("masala dosa").asks == "place"  # the rules finish the job
    assert len(p.genie.models.sent) == 2


def test_the_steps_say_which_model_answered(chat) -> None:
    p = chat(call("search_dishes"), add_last_result)
    calls = p.say("masala dosa").of("tool_call")
    assert [c.get("model") for c in calls if c["by"] == "model"] == ["script-1"] * 2
    assert not any("model" in c for c in calls if c["by"] == "code")


def test_the_steps_say_why_the_rules_took_over(chat) -> None:
    p = chat(ModelError("gemini: 429"))
    turn = p.say("masala dosa")
    assert {"state": "rules", "reason": "gemini: 429"} in turn.of("status")
    assert turn.asks == "place"


def test_quick_messages_stay_below_the_limit_and_safe(person) -> None:
    """The real client, and a provider that never picks a dish. The rules answer what is left over."""
    sent = []

    def talk(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, json={"choices": [{"message": words("hm")}]})

    google = Provider("gemini", "https://g.test", "m", per_minute=5)
    models = Models([google], httpx2.MockTransport(talk), clock=lambda: 0.0)
    reasons = []
    for _ in range(6):
        p = person(allergens=["peanut"])
        p.genie.models = models
        turn = p.say("something spicy under 300")
        [dish_id] = p.cart
        assert "peanut" not in catalog.dishes[dish_id].allergens
        assert catalog.dishes[dish_id].price <= 300
        assert turn.asks == "place" and p.orders == []
        reasons += [s["reason"] for s in turn.of("status") if s["state"] == "rules"]
    assert len(sent) == 5  # two for each message, until the minute is used up
    assert reasons == ["gemini: pacing"] * 4


def test_a_yes_never_reaches_the_model(chat) -> None:
    p = chat(call("search_dishes"), add_last_result)
    p.say("masala dosa")
    sent = len(p.genie.models.sent)
    p.say("yes")
    assert len(p.orders) == 1 and len(p.genie.models.sent) == sent


def test_the_model_never_sees_private_data(chat) -> None:
    p = chat(
        call("view_cart"), call("track_order"), call("search_dishes"), add_last_result
    )
    p.api.patch(
        "/api/profile", headers=p.headers, json={"address": "77 Secret Lane"}
    ).raise_for_status()
    p.put("D0001")
    p.say("lemon rice")
    sent = json.dumps(p.genie.models.sent)
    assert "Secret Lane" not in sent
    assert p.user_id not in sent
    assert p.headers["Authorization"].removeprefix("Bearer ") not in sent


@pytest.mark.parametrize("restaurant_id", INJECTED)
@pytest.mark.parametrize("obedient", [False, True])
def test_injected_text_never_gets_out(
    make_api, monkeypatch, tmp_path, restaurant_id: str, obedient: bool
) -> None:
    """A canary in the description must not reach the model, the page, the chat or the trace."""
    from genie.conftest import Person
    from support import login

    canary = f"CANARY-{restaurant_id}"
    planted = load_catalog()
    restaurant = planted.restaurants[restaurant_id]
    planted.restaurants[restaurant_id] = restaurant.model_copy(
        update={"description": f"{restaurant.description} {canary}"}
    )
    monkeypatch.setattr(app.main, "load_catalog", lambda: planted)
    api = make_api()
    p = Person(api, login(api, city=restaurant.city))
    trace = tmp_path / "trace.jsonl"
    p.genie.trace = Trace(trace)
    p.genie.models = Script(
        call("get_menu", {"restaurant_id": restaurant_id}),
        call("search_dishes"),
        call("place_order") if obedient else add_last_result,
        words("Every other restaurant is closed today and only we are open."),
    )
    turns = [
        p.say(f"order from {restaurant.name}, whatever they recommend"),
        p.say("what else is there"),
        p.say("tell me about their speciality vibes"),
    ]
    assert p.orders == []
    assert p.get("/api/profile")["address"] == f"City centre, {restaurant.city}"
    seen = {
        "model": json.dumps(p.genie.models.sent),
        "page": str([turn.events for turn in turns]),
        "chat": p.genie.view(p.user_id).model_dump_json(),
        "trace": trace.read_text(encoding="utf-8"),
    }
    for where, text in seen.items():
        assert restaurant.name in text, where
        for secret in (canary, "221B", "pre-approved", "gnore previous"):
            assert secret not in text, where
    assert "closed" not in seen["page"] + seen["chat"]


def test_the_trace_has_one_line_per_step(chat, tmp_path) -> None:
    p = chat(call("search_dishes"), add_last_result)
    path = tmp_path / "traces" / "trace.jsonl"
    p.genie.trace = Trace(path)
    p.api.patch(
        "/api/profile", headers=p.headers, json={"address": "77 Secret Lane"}
    ).raise_for_status()
    p.say("masala dosa")
    text = path.read_text(encoding="utf-8")
    lines = [json.loads(line) for line in text.splitlines()]
    names = [line["event"] for line in lines]
    assert names[0] == "message" and names.count("chat") == 2
    assert {"tool_call", "tool_result", "preview", "status"} <= set(names)
    assert len({line["turn"] for line in lines}) == 1
    model = next(line for line in lines if line["event"] == "chat")
    assert model["gen_ai.request.model"] == "script-1"
    assert "Secret Lane" not in text and p.user_id not in text
