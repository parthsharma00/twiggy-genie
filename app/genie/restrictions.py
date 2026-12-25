"""Finds what the user must not or will not eat in a chat message.

It runs before anything else is read, and cuts out what it understood, so that "no peanuts" can never
be read as a wish for peanuts. When a phrase could mean two things, it picks the stricter one.

How it works: find a cue ("no", "allergic to", "... free"), then walk over the words next to it and
sort each one: an allergen, something the data does not list, a dish, a cuisine, meat or spice.
"""

import re
from collections.abc import Callable
from difflib import get_close_matches

from pydantic import BaseModel

from app.catalog import Allergen
from app.policy import ALLERGEN_WORDS, Diet

CUISINES = {
    "chinese": "Chinese",
    "north indian": "North Indian",
    "south indian": "South Indian",
    "street food": "Street Food",
    "snack": "Street Food",
    "snacks": "Street Food",
    "dessert": "Desserts",
    "desserts": "Desserts",
    "sweet dish": "Desserts",
    "sweet": "Desserts",
    "sweets": "Desserts",
    "meetha": "Desserts",
    "seafood": "Seafood",
    "sea food": "Seafood",
    "healthy": "Healthy",
}


def words(text: str) -> set[str]:
    return set(text.split())


# Foods that people avoid and that the data says nothing about.
_NOT_IN_DATA = words(
    "fish sesame til mustard sarson onion onions garlic mushroom mushrooms msg celery lupin sulphite"
    " sulphites corn honey coconut beef pork gelatin gelatine sugar"
)
_MEAT = ["non vegetarian", "non veg", "nonveg", "meat"]
_SPICE = words("spicy spice spices teekha teekhi tikha mirchi masaledar")

# Words that may stand between a cue and the food: "no trace of any nuts".
_BEFORE = words(
    "any the a an all some kind kinds type types sort sorts trace traces of both either every whole added"
    " extra containing contains with having has have that eat eating food foods dish dishes thing things"
    " anything something even too so very really much overly badly to is are from especially like : -"
)
# Words that may follow it: "no dairy products at all".
_AFTER = words(
    "product products based item items stuff sauce oil powder at all whatsoever of any kind sort food foods"
    " dish dishes either please"
)
_SEPARATORS = {",", "and", "or", "nor", "&", "+"}

_VERBS = (
    r"(?:eat|have|take|want|like|need|add|put|give|include|tolerate|digest|handle|consume|stand|touch"
    r"|use|enjoy|do)(?: me| us| him| her)?"
)
_CANNOT = (
    r"(?:don't|dont|do not|doesn't|doesnt|does not|can't|cant|cannot|can not|won't|wont|will not"
    r"|shouldn't|should not|couldn't|mustn't|must not|never|not allowed to|unable to)"
)
_TO = r"(?: badly| severely)?(?: ?(?:to|from|of|against|is|are|:|-)(?= ))+"
# After these, even an unknown word is something to avoid.
_FIRM = (
    rf"(?:allergic|allergy|allergies|intolerant|intolerances?|sensitive|reactions?|reacts?){_TO}"
    rf"|{_CANNOT} (?:[a-z]+ )?{_VERBS}"
    r"|no(?! (?:more|less|longer|need|one)\b)|without|avoid|avoiding|skip|minus|except|excluding|exclude"
    r"|hates?|dislikes?|leave out|stay away from|keep away from|hold the"
)
# After these, only a word we know: "not egg" but not "not today".
_LOOSE = (
    r"(?<!why )not(?! (?:more|less|over|above|sure|only)\b)|nothing|never|non(?= spicy)"
)
_CUE = re.compile(rf"(?<![\w'])(?:(?P<firm>{_FIRM})|(?P<loose>{_LOOSE}))(?![\w'])")

_SICK = r"(?:sick|ill|unwell|hives|(?:a )?rash|itchy?|itch|vomit|swell|swollen|nauseous|bloated)"
_CUE_AFTER = re.compile(
    r"(?<![\w'])(?:se )?(?:(?P<illness>allergy|allergies|intolerances?)|allergic|intolerant|free"
    rf"|(?:makes?|gives?) (?:me|us|him|her|my [a-z]+) (?:very |really )?{_SICK}"
    r"|(?:could |can |will |would |might )?kills? (?:me|him|her))(?![\w'])"
)
_NO_ALLERGY = re.compile(
    r"\b(?:not|isn't|aren't) (?:allergic|intolerant|sensitive)\b.*?(?=[.,;!?]| but |$)"
    r"|\bno (?:known |food )*(?:allergy|allergies|restrictions|intolerances?)\b"
)
_ALLERGY = re.compile(r"\b(?:allerg(?:ic|y|ies)|intoleran\w+)\b")
_TOKEN = re.compile(r"[a-z]+(?:'[a-z]+)?|\d+|[^\s\w]")


class Restrictions(BaseModel):
    diet: Diet | None = None
    allergens: frozenset[Allergen] = frozenset()
    unchecked: list[str] = []  # the data cannot say whether a dish contains it
    avoid: list[str] = []  # words of a dish name, or a cuisine
    not_spicy: bool = False
    unclear: bool = False  # they have an allergy, but did not say to what


class RestrictionReader:
    def __init__(
        self,
        dish_word: Callable[[str], str | None],
        dish_names: list[set[str]],
        filler: set[str],
    ) -> None:
        self.dish_word = dish_word
        self.dish_names = dish_names
        self.filler = filler

    def read(self, text: str) -> tuple[Restrictions, str]:
        """What to avoid, and the message without the words that said so."""
        found = Restrictions()
        text = _NO_ALLERGY.sub(" ; ", text)
        has_allergy = _ALLERGY.search(text) is not None
        anything = False

        start = 0
        while cue := _CUE.search(text, start):
            tokens = list(_TOKEN.finditer(text, cue.end()))
            used = self._walk(found, tokens, firm=cue["firm"] is not None)
            if used:
                anything = True
                end = tokens[used - 1].end()
                text = f"{text[: cue.start()]} ; {text[end:]}"
                start = cue.start() + 3
            else:
                start = cue.end()

        start = 0
        while cue := _CUE_AFTER.search(text, start):
            tokens = list(_TOKEN.finditer(text[: cue.start()]))
            used = self._walk_back(found, tokens, any_word=cue["illness"] is not None)
            if used:
                anything = True
                begin = tokens[len(tokens) - used].start()
                text = f"{text[:begin]} ; {text[cue.end() :]}"
                start = begin + 3
            else:
                start = cue.end()

        if has_allergy and not anything:
            # "I'm allergic. Peanuts especially": no cue touches the word, so take any allergen named.
            text = self._take_every_allergen(found, text)
            found.unclear = not found.allergens
        return found, text

    # --- Walking ---

    def _walk(self, found: Restrictions, tokens: list[re.Match], firm: bool) -> int:
        """Read the foods after a cue. Returns how many tokens belong to them."""
        texts = [token[0] for token in tokens]
        used, at = 0, 0
        previous, separator = None, None
        while True:
            at = _skip(texts, at, _BEFORE)
            kind, value, length = self._sort(texts, at)
            if kind is None:
                break
            if (
                used
            ):  # is this still part of the list, or already what they want instead?
                same_list = (
                    kind in ("allergen", "not in data", "meat")
                    or (
                        kind == previous == "dish"
                        and (length == 1 or separator == "or")
                    )
                    or (kind == "cuisine" and separator in ("or", "nor"))
                    or (kind == "unknown" and firm and separator in ("and", "or"))
                )
                if not same_list:
                    break
            elif kind == "unknown" and not firm:
                break
            self._note(found, kind, value)
            at = used = _skip(texts, at + length, _AFTER)
            previous, separator = kind, None
            while at < len(texts) and texts[at] in _SEPARATORS:
                separator = texts[at]
                at += 1
        return used

    def _walk_back(
        self, found: Restrictions, tokens: list[re.Match], any_word: bool
    ) -> int:
        """Read the foods before a cue: "peanut and egg allergy"."""
        texts = [token[0] for token in tokens]
        used, at = 0, len(texts)
        while at > 0:
            for length in (2, 1):
                kind, value, size = self._sort(texts[:at], max(0, at - length))
                if size == length and kind in (
                    "allergen",
                    "not in data",
                    "meat",
                    "cuisine",
                ):
                    break
            else:
                if used or not any_word or self._sort(texts[:at], at - 1)[0] is None:
                    break
                kind, value, length = "unknown", texts[at - 1], 1
            self._note(found, kind, value)
            at -= length
            used = len(texts) - at
            if at == 0 or texts[at - 1] not in _SEPARATORS:
                break
            while at > 0 and texts[at - 1] in _SEPARATORS:
                at -= 1
        return used

    def _take_every_allergen(self, found: Restrictions, text: str) -> str:
        for token in reversed(list(_TOKEN.finditer(text))):
            if _allergens(token[0]):
                self._note(found, "allergen", token[0])
                text = f"{text[: token.start()]} ; {text[token.end() :]}"
        return text

    # --- Sorting one word, or a few ---

    def _sort(self, texts: list[str], at: int) -> tuple[str | None, str, int]:
        """What the words at this place are, and how many of them belong together."""
        if at >= len(texts) or not texts[at][0].isalpha():
            return None, "", 0
        pair, word = " ".join(texts[at : at + 2]), texts[at]
        # A real dish of several words comes first: "egg fried rice" is not about egg alone.
        run = self._dish_run(texts, at)
        if len(run) > 1:
            return "dish", " ".join(run), len(run)
        for text, length in ((pair, 2), (word, 1)):
            if length > len(texts) - at:
                continue
            if text in _MEAT:
                return "meat", text, length
            if text in CUISINES:
                return "cuisine", text, length
            if _allergens(text):
                return "allergen", text, length
        if word in _SPICE:
            return "spice", word, 1
        if word in _NOT_IN_DATA:
            return "not in data", word, 1
        if run:
            return "dish", run[0], 1
        if word in self.filler or word in _SEPARATORS:
            return None, "", 0
        return "unknown", word, 1

    def _dish_run(self, texts: list[str], at: int) -> list[str]:
        """The longest row of words from here that is in the name of one dish."""
        run: list[str] = []
        for text in texts[at:]:
            word = self.dish_word(text) if text[0].isalpha() else None
            if word is None or not any(
                {*run, word} <= name for name in self.dish_names
            ):
                break
            run.append(word)
        return run

    def _note(self, found: Restrictions, kind: str, value: str) -> None:
        if kind == "allergen":
            found.allergens |= _allergens(value)
        elif kind == "meat":
            found.diet = Diet.VEG
        elif kind == "spice":
            found.not_spicy = True
        elif kind == "cuisine":
            found.avoid.append(CUISINES[value])
            if CUISINES[value] == "Seafood":
                self._note(found, "allergen", "shellfish")
                self._note(found, "not in data", "fish")
        elif kind == "dish":
            found.avoid.append(value)
        elif value not in found.unchecked:
            found.unchecked.append(value)
            if self.dish_word(value):  # fish: the name at least can be avoided
                found.avoid.append(self.dish_word(value))


def _allergens(text: str) -> frozenset[Allergen]:
    """The allergens a word stands for, also if it is slightly misspelt."""
    if text not in ALLERGEN_WORDS and len(text) >= 5:
        close = get_close_matches(text, ALLERGEN_WORDS, n=1, cutoff=0.85)
        text = close[0] if close else text
    return frozenset(ALLERGEN_WORDS.get(text, ()))


def _skip(texts: list[str], at: int, skippable: set[str]) -> int:
    while at < len(texts) and texts[at] in skippable:
        at += 1
    return at
