"""New chat starts without the old dishes, and nothing left over is carried along silently."""


def test_new_chat_on_the_page_empties_the_cart(api) -> None:
    script = api.get("/static/app.js").text
    new_chat = script[script.index('$("new-chat").addEventListener') :]
    new_chat = new_chat[: new_chat.index("});")]
    # In this order: a refused new chat (still answering) must not cost the cart.
    assert (
        new_chat.index('"/api/chat"')
        < new_chat.index('"/api/cart"')
        < new_chat.index("open()")
    )


def test_what_the_page_does_leaves_nothing_behind(person) -> None:
    p = person()
    p.say("masala dosa")
    for path in ("/api/chat", "/api/cart"):
        assert p.api.delete(path, headers=p.headers).status_code == 200
    turn = p.say("lemon rice")
    [line] = turn.of("preview")[0]["lines"]
    assert "Lemon Rice" in line["name"]


def test_a_cart_from_somewhere_else_is_mentioned(person) -> None:
    """The API keeps the cart, and another app may have filled it. Genie then says so."""
    p = person()
    p.say("masala dosa")
    p.genie.reset(p.user_id)
    turn = p.say("lemon rice")
    assert "Your cart already had 1 x Masala Dosa" in turn.text
    assert "already had" not in p.say("make the lemon rice 2").text
