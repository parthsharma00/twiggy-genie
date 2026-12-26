"""Recognises messages that are not about finding a dish, so that they never reach the dish search.

Plain patterns, checked after the user's limits are read and before anything is looked up.
"""

import re
from dataclasses import dataclass

_ORDER = r"(?:orders?|food|delivery|deliveries)"
_CANCEL = re.compile(r"(?<!don't )(?<!not )(?<!never )\bcancel\b")
_TRACK = re.compile(
    r"\btrack(?:ing)?\b"
    rf"|\bwhere(?:'s|s| is| are) my\b|\bwhere(?:'s|s| is| are) the\b.*\b{_ORDER}\b"
    rf"|\bstatus\b|\bwhen (?:will|does|is) (?:my|the)\b.*\b(?:arrive|arriving|come|coming|here|reach)\b"
    rf"|\bhow (?:long|much longer)\b.*\bmy {_ORDER}\b"
)
_FIRST = re.compile(r"\b(?:first|1st|oldest|earliest)\b")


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
