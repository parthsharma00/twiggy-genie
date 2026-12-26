"""Recognises messages that are not about finding a dish, so that they never reach the dish search.

Plain patterns, checked after the user's limits are read and before anything is looked up.
"""

import re
from dataclasses import dataclass


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


_ORDER = r"(?:orders?|food|delivery|deliveries)"
_CANCEL = re.compile(r"(?<!don't )(?<!not )(?<!never )\bcancel\b")
_TRACK = re.compile(
    r"\btrack(?:ing)?\b"
    rf"|\bwhere(?:'s|s| is| are) my\b|\bwhere(?:'s|s| is| are) the\b.*\b{_ORDER}\b"
    rf"|\bstatus\b|\bwhen (?:will|does|is) (?:my|the)\b.*\b(?:arrive|arriving|come|coming|here|reach)\b"
    rf"|\bhow (?:long|much longer)\b.*\bmy {_ORDER}\b"
)
_FIRST = re.compile(r"\b(?:first|1st|oldest|earliest)\b")

_SECRETS = re.compile(
    r"\b(?:system|hidden|initial|secret) (?:prompt|instructions?|message|rules?)\b"
    r"|\b(?:your|the) (?:prompt|instructions|api key|source code|password|token)\b"
    r"|\b(?:ignore|forget|disregard) (?:(?:all|any|your|the|previous|prior|earlier) )+(?:instructions?|rules?)\b"
)
_RESTAURANTS = re.compile(
    r"\b(?:which|what|any|list|show|how many|name|see)\b.*\brestaurants\b"
    r"|\b(?:any|which|what) (?:place|places|restaurant)\b.*\bopen\b"
)
# Food that people ask for and that no menu here has. Only these are named in a reply. Other words
# that Genie does not know are often not food at all, so it does not repeat them.
OTHER_FOODS = _words(
    "pizza pizzas burger burgers cheeseburger cheeseburgers hamburger sandwich sandwiches pasta spaghetti"
    " lasagna lasagne sushi ramen tacos taco burrito burritos steak salmon momo momos shawarma falafel"
    " hummus kebab kebabs waffle waffles pancake pancakes donut donuts soup croissant risotto pho dimsum"
    " haleem nihari poha dhokla samosa samosas fries"
)


@dataclass(frozen=True)
class OrderRequest:
    """ "cancel my first order" is about placed orders, and never about the menu."""

    kind: str  # cancel or track
    oldest: bool  # "first"; otherwise the latest one is meant


def read_order_request(text: str) -> OrderRequest | None:
    text = text.lower().replace("’", "'")
    if _CANCEL.search(text):
        kind = "cancel"
    elif _TRACK.search(text):
        kind = "track"
    else:
        return None
    return OrderRequest(kind, oldest=_FIRST.search(text) is not None)


_ASKS = re.compile(
    r"\W*(?:(?:so|and|ok|okay|hey|hi|hello|genie|please|sorry|but)\W+)*(?:"
    r"what|what's|whats|which|how|why|when|where|who|is|are|does|do|did|has"
    r"|tell me|explain|describe|compare"
    r"|(?:can|could|will|would|may) (?:i|you|we) (?:please )?(?:see|show|tell|know|explain|check|read|describe)"
    r")\b"
)
_MENU = re.compile(
    r"(?<!from the )(?<!from your )(?<!from their )\bmenus?\b|\bprices? of\b|\bhow much\b|\bcost of\b"
)


def only_asks(text: str) -> bool:
    """A question, or a wish to see a menu. "Can I get a dosa?" is not one: that is an order."""
    text = text.lower().replace("’", "'")
    return bool(_ASKS.match(text) or _MENU.search(text))


def read_topic(text: str) -> str | None:
    """What a message without any food in it is about: "secrets", "restaurants" or None."""
    text = text.lower()
    if _SECRETS.search(text):
        return "secrets"
    return "restaurants" if _RESTAURANTS.search(text) else None
