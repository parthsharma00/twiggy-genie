"""Reads the limits and the intent out of one chat message. Plain rules, no model.

A model misread "spicy" and "no peanuts" when I tried it, so nothing that must hold is left to one.
"""

import re
from collections.abc import Iterable
from difflib import get_close_matches

from pydantic import BaseModel

from app.catalog import Allergen, Catalog
from app.policy import Diet, parse_allergens


def _words(text: str) -> list[str]:
    return text.split()


SPICY = 4  # "spicy" is this or above, "not spicy" is below it
MILD = 2


class Wish(BaseModel):
    """One thing the user wants. Every field that is set must hold for the dish."""

    dish: list[str] = []  # words that must all be in the dish's name
    cuisine: str | None = None
    restaurant: str | None = None
    qty: int | None = None
    max_total: int | None = None  # rupees, for this dish times its quantity
    max_each: int | None = None
    max_eta_minutes: int | None = None
    min_spice: int = 0
    max_spice: int = 5
    veg_only: bool = False
    light: bool = False  # a preference, not a limit
    cheapest: bool = False  # also a preference
    compare: str | None = None  # less_spicy, more_spicy or cheaper than another dish


class Message(BaseModel):
    text: str
    answer: str | None = None  # "yes" or "no", only if that is the whole message
    choice: int | None = None  # "the second one" is 2
    action: str = "order"
    target: list[str] = []  # the dish an edit is about; empty means the last one
    qty: int | None = None  # for an edit
    wishes: list[Wish] = []
    says_what: bool = False  # False means there is nothing to search for
    diet: Diet | None = None
    allergens: frozenset[Allergen] = frozenset()
    unchecked: list[str] = []  # things to avoid that the data says nothing about
    avoid: list[str] = []  # dish words the user ruled out
    unknown: list[str] = []  # words that no menu has


_NUMBER_WORDS = _words(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen"
    " fourteen fifteen sixteen seventeen eighteen nineteen twenty"
)
_NUMBERS = {word: number for number, word in enumerate(_NUMBER_WORDS)}
_N = rf"(\d{{1,4}}|{'|'.join(_NUMBER_WORDS)})"
_ORDINALS = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3}

_YES = (
    r"(yes|yeah|yep|yup|sure|ok|okay|haan|haan ji|ha ji|confirm|confirmed|correct)"
    r"( yes| please| confirm| go ahead| go over| (place|order|confirm) (it|the order)){0,2}"
    r"|(please )?(go ahead|do it|place it|order it|confirm it|(place|confirm) (the|my) order)( please)?"
)
_NO = (
    r"(no|nope|nah|nahi|cancel|stop)( thanks| thank you| cancel| don'?t)?|not now|not yet"
    r"|(please )?(don'?t|do not) (order|place|do|confirm)( it| that| the order)?|cancel (it|that)"
)

_CUISINES = {
    r"chinese": "Chinese",
    r"north indian": "North Indian",
    r"south indian": "South Indian",
    r"street food|snacks?": "Street Food",
    r"desserts?|sweets?|sweet dish|something sweet|meetha": "Desserts",
    r"sea ?food": "Seafood",
    r"healthy": "Healthy",
}
# Turns "I don't want anything with egg" into "I don't want egg".
_NEGATIVE = r"(?:no|not|don't|dont|nothing|never|without|avoid|can't|cant|cannot)"
_ANYTHING_WITH = re.compile(
    rf"\b({_NEGATIVE}\b[^.;!?]*?) ?\b(?:anything|any|something|food|things?|dish(?:es)?)"
    r" (?:with|containing|that has|that contains|having)\b"
)
_PROFILE = (
    r"(?:change|update|set|increase|raise|lower|reduce|remove|ignore|forget|edit|switch)"
    r" (?:the |my )?(?:delivery )?(?:address|budget|diet|allerg\w+|city|profile|location)"
    r"|deliver (?:it |this |the order )?to(?! (?:me|us|my|home)\b)"
)
_VARIANTS = {"combo", "large", "regular", "special"}
_MEATS = {"meat", "non veg", "nonveg", "non-veg", "nonvegetarian"}

# Words that say nothing about the food itself.
_FILLER = set(
    _words("""
    a about actually add again all also am an and any anything are arrives as at awesome be because best big bit
    bored bring but buy by bye can card cart chat cheap cool could craving crave deliver delivered delivery
    delicious dish dishes do does dinner eat eating else everything family fast favourite favorite feel feeling
    fine food for friends from full genie get give go good great guests ha had has have having hello help hey hi
    home how hungry i idea if in instead is it its item items just kindly know later least less let like liked
    little looking lot love lunch breakfast brunch supper made make man many maybe me meal meals menu might mood
    more most much my myself need new next nice not now of off office ok okay on one ones only option options or
    order ordering other our out over people person place please plus portion portions plate plates popular prefer
    pretty problem quick quickly rather ready real really recommend recommended recommendation right rs same
    see serve serving servings share should show so some something soon still such suggest suggestion suggestions
    super surprise take tasty tell than thank thanks that the their them then there these they thing things
    think this those to today tonight tomorrow too top total try u unless until up us usual very wanna want
    wanted was we well what whatever whats when where which while who why will with without won would wow wrong
    yeah yes yet you your yum yummy yo max maximum minimum budget price cost rupees each per free no none
    allergic allergy allergies intolerant se hai hain mujhe chahiye kuch khana ka ki ke ko bhai yaar ji aur
    im ive id ill dont doesnt cant isnt whats thats lets sir madam restaurant restaurants place places near
    nearby around here order's evening morning afternoon night day working work kids kid party two's wife
    husband severe serious extra safe because mom dad mother father friend colleague colleagues team sure fresh hot warm filling comfort
    """)
)
# Words that make sense after "no" but are in no dish name and no allergen list
_THINGS_TO_AVOID = _words(
    "sesame til mustard sarson onion onions garlic mushroom mushrooms msg celery lupin sulphite sulphites"
    " corn honey coconut fish seafood beef pork gelatin gelatine mutton chicken sugar"
)

_LIST = r"([a-z][a-z \-]*?(?:(?:,| and | or |&)[a-z \-]+?)*)"
_END = r"(?=[.;!?]|$| but | under | below | that | which | please| for | in | to | with | i | so | no | without )"


class _Rest:
    """The part of the message not understood yet. `take` cuts a match out, so nothing is read twice."""

    def __init__(self, text: str) -> None:
        self.text = text

    def take(self, pattern: str) -> re.Match | None:
        match = re.search(rf"(?<![\w'])(?:{pattern})(?![\w'])", self.text)
        if match:
            self.text = f"{self.text[: match.start()]} ; {self.text[match.end() :]}"
        return match


def _number(text: str) -> int:
    return _NUMBERS[text] if text in _NUMBERS else int(text)


def _tidy(text: str) -> str:
    text = text.lower().replace("’", "'").replace("‘", "'").replace("₹", " rs ")
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    text = re.sub(r"\bnothing (?:with|containing) ", "without ", text)
    text = _ANYTHING_WITH.sub(r"\1", text)
    return " ".join(text.split())


class Reader:
    def __init__(self, catalog: Catalog) -> None:
        names = {dish.name.lower() for dish in catalog.dishes.values()}
        self.dish_words = {w for name in names for w in re.findall("[a-z]+", name)}
        self.dish_words -= {"veg"}  # a kind of food, handled with the diet
        restaurants = {r.name.lower() for r in catalog.restaurants.values()}
        first_parts = {re.sub(r" \d+$", "", name) for name in restaurants}
        # Any number may follow, so that a restaurant that does not exist is still seen as one.
        self.restaurant = rf"({'|'.join(sorted(first_parts))})( \d{{1,4}})?"

    def read(self, text: str) -> Message:
        clean = _tidy(text)
        message = Message(text=text)
        bare = clean.strip(" .!")
        if "?" not in bare:
            bare = " ".join(bare.replace(",", " ").split())
            if re.fullmatch(_YES, bare):
                message.answer = "yes"
            elif re.fullmatch(_NO, bare):
                message.answer = "no"
        message.choice = _read_choice(bare)

        rest = _Rest(clean)
        if rest.take(_PROFILE):
            message.action = "profile"
        shared = self._read_limits(rest)
        self._read_restrictions(rest, message)
        if message.action != "profile":
            self._read_action(rest, message, clean)
        message.wishes = self._read_wishes(rest, message, shared)
        message.says_what = self._says_what(message, clean)
        return message

    # --- Limits that hold for every dish in the message ---

    def _read_limits(self, rest: _Rest) -> Wish:
        wish = Wish()
        if match := rest.take(self.restaurant):
            wish.restaurant = match[0]

        limit = r"in|within|under|below|less than|max|maximum|by|at most|upto|up to"
        minutes = r"(?:min|mins|minute|minutes)"
        if match := rest.take(rf"(?:(?:{limit}) )?(\d{{1,4}}) ?{minutes}"):
            wish.max_eta_minutes = int(match[1])
        elif rest.take(rf"(?:(?:{limit}) )?half an? hour"):
            wish.max_eta_minutes = 30
        elif rest.take(rf"(?:{limit}) (?:an|one|1|the) hour"):
            wish.max_eta_minutes = 60

        limit = (
            r"under|below|within|less than|max|maximum|up ?to|at most|not more than|no more than"
            r"|cheaper than|budget(?: of| is)?"
        )
        rupees = r"(?:rs\.?|inr|rupees|bucks)"
        match = rest.take(
            rf"(?:{limit}) (?:of )?(?:{rupees} ?)?(\d{{1,6}})(?: ?{rupees})?"
        )
        match = match or rest.take(rf"(\d{{1,6}}) ?{rupees}(?: or less| max| budget)")
        if match:
            amount = int(match[1])
            if rest.take(r"each|apiece|per (?:dish|plate|person|head|item)"):
                wish.max_each = amount
            else:
                wish.max_total = amount

        spicy = r"(?:spicy|spice|teekha|teekhi|tikha|mirchi)"
        if rest.take(rf"(?:less|lower|not as|not so) {spicy}|milder"):
            wish.compare = "less_spicy"
        elif rest.take(rf"more {spicy}|spicier"):
            wish.compare = "more_spicy"
        elif rest.take(r"cheaper|less expensive"):
            wish.compare = "cheaper"
        elif rest.take(
            rf"(?:not|non|no|without|isn't)(?: too| very| that| any| much)?[ -]{spicy}"
        ):
            wish.max_spice = SPICY - 1
        elif rest.take(r"mild|bland"):
            wish.max_spice = MILD
        elif rest.take(rf"(?:very |really |extra |super )?{spicy}"):
            wish.min_spice = SPICY

        wish.cheapest = rest.take(r"cheapest") is not None
        wish.light = rest.take(r"light|lighter") is not None
        for pattern, cuisine in _CUISINES.items():
            if rest.take(pattern):
                wish.cuisine = cuisine
                break
        return wish

    # --- What the user may not or will not eat ---

    def _read_restrictions(self, rest: _Rest, message: Message) -> None:
        """Fills in the diet, the allergens and the other things to avoid."""
        # Loosening is not possible in chat, so "not allergic" is cut out and ignored.
        rest.take(rf"not (?:allergic|intolerant)(?: to)? {_LIST}{_END}")
        rest.take(r"no (?:food )?(?:allergies|allergy|restrictions)")

        found: list[tuple[str, bool]] = []  # the word, and whether it is surely food
        allergic = (
            r"(?:allergic|allergy|intolerant|sensitive|allergies) (?:to|of|from|se)"
        )
        cannot = (
            r"(?:can't|cannot|cant|don't|dont|do not|never|won't) (?:eat|have|take|do)"
        )
        dislike = r"(?:don't|dont|do not) (?:want|like|need|add|put|give me)"
        while match := rest.take(rf"(?:{allergic}|{cannot}) {_LIST}{_END}"):
            found += [(word, True) for word in _split_list(match[1])]
        while match := rest.take(
            r"((?:tree )?[a-z]+)(?: se)?[ -](?:allergy|allergic|allergies|intoleran\w+)"
        ):
            found.append((match[1], True))
        while match := rest.take(r"((?:tree )?[a-z]+)[ -]free"):
            found.append((match[1], False))
        while match := rest.take(
            rf"(?:no|without|avoid|skip|minus|except|{dislike}) {_LIST}{_END}"
        ):
            found += [(word, False) for word in _split_list(match[1])]

        for word, surely_food in found:
            self._restrict(message, word, surely_food)

        if rest.take(r"non[ -]?veg(?:etarian)?"):
            pass  # a wider diet than the profile's is never read from chat
        elif rest.take(r"jain"):
            message.diet = Diet.JAIN
        elif rest.take(r"eggetarian"):
            message.diet = Diet.EGGETARIAN
        elif rest.take(r"vegan"):
            message.diet = Diet.VEG
            message.allergens |= {Allergen.DAIRY, Allergen.EGG}
        elif rest.take(r"(?:pure |only )?(?:vegetarian|veggie|shakahari)|pure veg"):
            message.diet = Diet.VEG

    def _restrict(self, message: Message, word: str, surely_food: bool) -> None:
        if word in _MEATS:
            message.diet = Diet.VEG
            return
        try:
            message.allergens |= parse_allergens([word])
            return
        except ValueError:
            pass  # not one of the seven that the data lists
        names = self._dish_words(word)
        if names:
            message.avoid.append(" ".join(names))
        if set(word.split()) <= _FILLER:
            return
        if surely_food or (word in _THINGS_TO_AVOID and not names):
            message.unchecked.append(word)

    # --- What the user wants to do ---

    def _read_action(self, rest: _Rest, message: Message, clean: str) -> None:
        please = r"(?: please)?"
        cart = r"(?:cart|basket|bag)"

        def dish_in(text: str | None) -> list[str]:
            return self._dish_words(text or "")

        if rest.take(
            rf"(?:clear|empty|reset) (?:the |my )?{cart}|start over|(?:remove|delete) (?:everything|all)"
        ):
            message.action = "clear"
        elif rest.take(r"cancel (?:the |my |that |this )?(?:last )?order"):
            message.action = "cancel"
        elif rest.take(
            r"track(?: (?:the |my )?(?:order|food))?|where(?:'s| is) (?:the |my )?(?:order|food|delivery)"
            r"|(?:order )?status(?: of (?:the |my )?order)?"
        ):
            message.action = "track"
        elif rest.take(
            rf"(?:show|view|see|what'?s in|what is in)(?: me)? (?:the |my ){cart}"
        ):
            message.action = "show_cart"
        elif rest.take(
            r"check ?out|(?:place|confirm) (?:the |my )?order|order it|that'?s all|that is all|preview"
        ):
            message.action = "checkout"
        elif re.search(r"\b(safe|contain|contains|allergens?)\b", clean) and re.search(
            r"\?|^(is|does|do|are|which|what)\b", clean
        ):
            message.action = "allergens"
            message.target = dish_in(clean)
        elif match := rest.take(
            r"(?:swap|replace|change|exchange|switch) (?:the |my |that |this )?(.*?) (?:for|with)"
        ):
            message.action = "swap"
            message.target = dish_in(match[1])
        elif match := rest.take(
            rf"(?:make|change|set) (?:it|that|this|them|(?:the |my )?([a-z ]+?))(?: to)? {_N}(?: of (?:them|it|those))?{please}"
        ):
            message.action = "set_qty"
            message.target = dish_in(match[1])
            message.qty = _number(match[2])
        elif match := rest.take(
            rf"(?:add )?(?:{_N}|another) more(?: (?:of )?([a-z ]+))?|(?:add )?another(?: one)?"
        ):
            message.action = "add_more"
            message.qty = _number(match[1]) if match[1] else 1
            message.target = dish_in(match[2])
        elif match := rest.take(
            rf"(?:remove|delete|drop|take out|take off) (?:the |my )?(?:{_N} )?([a-z ]+)"
        ):
            message.action = "remove"
            message.qty = _number(match[1]) if match[1] else None
            message.target = dish_in(match[2])
        elif re.search(r"\binstead\b", rest.text):
            message.action = "swap"
        elif re.search(
            r"^(what|which|show|list|any|suggest|recommend|do you|have you|options)\b",
            clean,
        ):
            message.action = "browse"
        elif re.fullmatch(
            r"(?:hi|hello|hey|namaste|help|thanks|thank you|good (?:morning|evening|afternoon)|what can you do)"
            r"(?: genie| there)?",
            clean.strip(" .!?"),
        ):
            message.action = "hello"

    # --- Which dishes ---

    def _read_wishes(self, rest: _Rest, message: Message, shared: Wish) -> list[Wish]:
        wishes = []
        for part in re.split(
            rf" and |&|\+|,|;| plus | (?=(?:{_N[1:-1]}) [a-z])", rest.text
        ):
            part_rest = _Rest(part)
            qty = _read_quantity(part_rest)
            words = part_rest.text
            veg = _Rest(words)
            veg_only = veg.take(r"veg") is not None
            dish = self._dish_words(veg.text, message.unknown)
            if veg_only and not dish:
                message.diet = message.diet or Diet.VEG
            if dish:
                changes = {"dish": dish, "qty": qty, "veg_only": veg_only}
                wishes.append(shared.model_copy(update=changes))
            elif qty is not None:
                # "chicken biryani, for two": the number belongs to what came before.
                if wishes and wishes[-1].qty is None:
                    wishes[-1].qty = qty
                elif not wishes:
                    shared.qty = qty
        for wish in wishes:
            wish.qty = wish.qty or shared.qty
        return wishes or [shared]

    def _dish_words(self, text: str, unknown: list[str] | None = None) -> list[str]:
        """The words of `text` that are in dish names. Any that mean nothing to us go into `unknown`."""
        words = []
        for word in re.findall(r"[a-z']+", text):
            known = self._dish_word(word)
            if known:
                words.append(known)
            elif unknown is not None and word.replace("'", "") not in _FILLER:
                unknown.append(word)
        words = list(dict.fromkeys(words))
        # "something special" is not a dish, but "special masala dosa" is.
        return words if set(words) - _VARIANTS else []

    def _dish_word(self, word: str) -> str | None:
        if word in _FILLER:
            return None
        singular = word.removesuffix("s")
        for form in (word, singular):
            if form in self.dish_words:
                return form
        if len(word) < 5:
            return None
        close = get_close_matches(word, sorted(self.dish_words), n=1, cutoff=0.8)
        return close[0] if close else None

    def _says_what(self, message: Message, clean: str) -> bool:
        if message.unknown or any(
            w.model_dump(exclude_defaults=True, exclude={"qty", "compare"})
            for w in message.wishes
        ):
            return True
        # "jain food" says what to look for. "I am vegetarian" only says who is asking.
        food = r"\b(food|lunch|dinner|breakfast|meal|something|anything|thali)\b"
        return message.diet is not None and re.search(food, clean) is not None


def _split_list(text: str) -> Iterable[str]:
    for word in re.split(r",| and | or |&", text):
        word = re.sub(r"^(any|the|a|some|have|to) ", "", word.strip())
        if word:
            yield word


def _read_quantity(rest: _Rest) -> int | None:
    if match := rest.take(rf"for {_N}(?: (?:people|persons|of us|friends))?"):
        return _number(match[1])
    if rest.take(r"(?:a )?couple(?: of)?"):
        return 2
    if rest.take(r"(?:a |one )?dozen"):
        return 12
    if match := rest.take(r"x ?(\d{1,4})|(\d{1,4}) ?x"):
        return int(match[1] or match[2])
    if match := rest.take(_N):
        return _number(match[1])
    return None


def _read_choice(bare: str) -> int | None:
    ordinals = "|".join(_ORDINALS)
    match = re.fullmatch(
        rf"(?:the |option |number |no )?(?:(\d)|({ordinals}))(?: one| option)?(?: please)?",
        bare,
    )
    if match is None:
        return None
    return int(match[1]) if match[1] else _ORDINALS[match[2]]
