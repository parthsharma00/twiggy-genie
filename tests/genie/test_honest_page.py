"""What the page shows is what is true: over-budget offers say so, and nothing looks added that is not."""

from genie.test_agent import add_last_result, call, chat  # noqa: F401 - a fixture


def test_offers_over_the_budget_say_so(person) -> None:
    turn = person(budget=300).say("what dosas do you have")
    labels = {
        "over your budget" in option["detail"]: option["detail"]
        for option in turn.question["options"]
    }
    assert "Rs 343" in labels[True] and "Rs 272" in labels[False]
    assert "Rs 343, over your budget" in turn.text


def test_offers_count_the_quantity(person) -> None:
    turn = person(budget=300).say("do you have 2 masala dosas")
    assert all("over your budget" in o["detail"] for o in turn.question["options"])


def test_other_matches_over_the_budget_say_so(person) -> None:
    text = person(budget=280).say("masala dosa from Sweet Corner 85").text
    assert "over your budget" not in text  # Rs 272 fits
    text = person(budget=100).say("masala dosa").text
    assert "Mysore Masala Dosa (Rs 272, over your budget)" in text


def test_no_label_without_a_budget(person) -> None:
    assert "over your budget" not in person().say("what dosas do you have").text


def test_a_choice_of_the_model_is_not_shown_as_added(chat) -> None:  # noqa: F811
    p = chat(call("search_dishes"), add_last_result)
    turn = p.say("something for football night")
    assert p.cart == {}
    [result] = [r for r in turn.of("tool_result") if r["name"] == "add_to_cart"]
    assert result["summary"] != "done" and "nothing added yet" in result["summary"]


def test_the_total_is_never_a_number_in_between(api) -> None:
    script = api.get("/static/app.js").text
    assert "countTo" not in script and "shownTotal" not in script
