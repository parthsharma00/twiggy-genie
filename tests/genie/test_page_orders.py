"""What the page needs to keep every live order on screen. How it looks was checked in a browser."""


def test_every_live_order_stays_after_a_later_order_and_a_cancel(person, clock) -> None:
    p = person()
    for text in ("kathi roll", "yes", "masala dosa", "yes"):
        p.say(text)
        clock.advance(seconds=5)
    for text in ("cancel my last order", "yes"):
        p.say(text)
    assert [order["status"] for order in p.orders] == ["CANCELLED", "PLACED"]
    assert "Kathi Roll" in p.orders[1]["lines"][0]["name"]


def test_the_page_draws_a_card_for_each_order_and_not_only_the_latest(api) -> None:
    script = api.get("/static/app.js").text
    assert "orders.filter(" in script and "newOrderCard" in script
    assert "const [latest]" not in script  # it used to keep only the first one
