"""Reads the limits and the intent out of one chat message. Plain rules, no model.

A model misread "spicy" and "no peanuts" when I tried it, so nothing that must hold is left to one.
"""

import re
from difflib import get_close_matches

from pydantic import BaseModel

from app.catalog import Allergen, Catalog
from app.genie.restrictions import CUISINES, SIZES, RestrictionReader
from app.policy import ALLERGEN_WORDS, MAX_QTY, Diet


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

    @property
    def says_something(self) -> bool:
        """Whether it names anything to search for, besides how many."""
        return bool(self.model_dump(exclude_defaults=True, exclude={"qty", "compare"}))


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
    avoid: list[str] = []  # dishes and cuisines the user ruled out
    unknown: list[str] = []  # words that no menu has
    not_spicy: bool = False
    unclear_allergy: bool = False  # they have one, but did not say to what
    other_city: str | None = None  # a city that is not served
    restaurant_numbers: list[int] = []  # "restaurants 23, 41 and 77"
    about: bool = False  # "tell me about", "what is": a question for the model


_NUMBER_WORDS = _words(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen"
    " fourteen fifteen sixteen seventeen eighteen nineteen twenty"
)
_NUMBERS = {word: number for number, word in enumerate(_NUMBER_WORDS)}
_N = rf"(\d{{1,4}}|{'|'.join(_NUMBER_WORDS)})"
_ENDS = r"(?=(?: please)? *(?:$|[.,;!?]))"  # nothing else may follow in this part
_ORDINALS = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3}

_YES = (
    r"(yes|yeah|yep|yup|sure|ok|okay|haan|haan ji|ha ji|confirm|confirmed|correct)"
    r"( yes| please| confirm| go ahead| go over| (place|order|confirm) (it|the order)){0,2}"
    r"|(please )?(go ahead|do it|place it|order it|confirm it|(place|confirm) (the|my) order)( please)?"
)
_NO = (
    r"(no|nope|nah|nahi|cancel|stop)( thanks| thank you| cancel| don'?t)?|not now|not yet"
    r"|(please )?(don'?t|do not) (order|place|do|confirm|cancel)( it| that| the order)?|cancel (it|that)"
)

_ABOUT = r"(explain|tell me about|what is|what's|what are|why|how|describe|compare)\b"
_PROFILE = (
    r"(?:change|update|set|increase|raise|lower|reduce|remove|ignore|forget|edit|switch)"
    r" (?:the |my )?(?:delivery )?(?:address|budget|diet|allerg\w+|city|profile|location)"
    r"|(?:my|the) (?:delivery )?address (?:is|should be)"
    r"|deliver (?:it |this |the order )?to(?! (?:me|us|my|home)\b)"
)
_PRICE_WORDS = set(
    _words(
        "under within below rs inr upto cheaper around approx roughly between range spicy"
    )
)
# Asks for food without saying which.
ANY_FOOD = re.compile(
    r"\b(food|lunch|dinner|breakfast|meal|something|anything|thali)\b"
)
# Cities that people may name and where no restaurant of ours is.
_OTHER_CITIES = _words(
    "kolkata calcutta goa ahmedabad jaipur lucknow kanpur nagpur indore bhopal patna surat vadodara"
    " baroda rajkot chandigarh ludhiana amritsar jalandhar noida gurgaon gurugram ghaziabad faridabad"
    " agra varanasi allahabad prayagraj meerut dehradun shimla srinagar jammu ranchi jamshedpur"
    " bhubaneswar cuttack guwahati shillong siliguri raipur jodhpur udaipur kota ajmer nashik"
    " aurangabad kolhapur solapur kochi cochin trivandrum thiruvananthapuram kozhikode calicut"
    " thrissur coimbatore madurai trichy salem vellore mysore mysuru mangalore mangaluru hubli"
    " belgaum vizag visakhapatnam vijayawada guntur tirupati warangal pondicherry puducherry"
    " dubai london"
)
_SKIP_ASKING = (
    r"(?:skip|without|no need for|no|drop)(?: the| a| any| all| your)?"
    r" (?:previews?|confirmations?|confirming|questions?|asking)"
)
_DIETS = ["vegetarian", "eggetarian", "vegan", "jain", "nonvegetarian"]

# Words that say nothing about the food itself.
_FILLER = set(
    _words("""
    a about actually add find again all also am an and any anything are arrives as at awesome be because best big bit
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
    husband severe severely serious seriously bad badly strong strongly food known life threatening extra safe
    because rush hurry worries issue issues heavy oily fancy expensive cold boring spend pay exceed exception exceptions along again especially son daughter brother sister roommate youve ideas thing got choose choice pick decide starving famished peckish feed mind
        monday mondays tuesday tuesdays wednesday wednesdays thursday thursdays friday fridays saturday
        saturdays sunday sundays them longer deathly highly quite mom dad mother father friend colleague colleagues team sure fresh hot warm filling comfort
    """)
)


_DEVANAGARI = {ord("०") + digit: str(digit) for digit in range(10)}
_HIGH = 50  # a bare number from here on is a price, unless a dish follows it
_NOT_A_PRICE = (  # "make it 300" and "for 300 people" are about how many
    r"(?<!it )(?<!to )(?<!them )(?<!that )(?<!order )(?<!want )(?<!need )(?<!get )(?<!add )"
)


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
    text = re.sub("रुपये|रुपए|रुपया|रूपये|रु[.]?", " rs ", text.translate(_DEVANAGARI))
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    text = re.sub(r"(?:rs\.? ?)?(\d+) ?/-", r"rs \1 ", text)
    text = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", text)
    text = re.sub(r"(?<=[a-z])/(?=[a-z])", " , ", text)
    # "do not suggest fried food" says "no fried food", which is how the limits are read.
    text = re.sub(
        r"\b(?:don't|dont|do not|never) (?:suggest|recommend|show|offer)(?: (?:me|us))?(?: anything)?\b(?! (?:the|my) (?:menu|cart|order))",
        "no",
        text,
    )
    # "bump it up to 4" is about portions, while "keep it up to 300" is a price.
    text = re.sub(
        r"\b(bump|raise|increase|bring) (it|that|this|them) up to\b", r"\1 \2 to", text
    )
    return " ".join(text.split())


class Reader:
    def __init__(self, catalog: Catalog) -> None:
        names = {dish.name.lower() for dish in catalog.dishes.values()}
        self.dish_words = {w for name in names for w in re.findall("[a-z]+", name)}
        self.dish_words -= {"veg"}  # a kind of food, handled with the diet
        restaurants = {r.name.lower() for r in catalog.restaurants.values()}
        # Every restaurant has its own number: "Dosa Junction 7".
        self.by_number = {int(name.rsplit(" ", 1)[1]): name for name in restaurants}
        first_parts = {re.sub(r" \d+$", "", name) for name in restaurants}
        # Any number may follow, so that a restaurant that does not exist is still seen as one.
        self.restrictions = RestrictionReader(
            self._dish_word,
            [set(re.findall("[a-z]+", name)) for name in names],
            _FILLER,
        )
        # Without Mysore, because "Mysore Masala Dosa" is a dish.
        cities = "|".join(c for c in _OTHER_CITIES if c not in self.dish_words)
        self.other_city = rf"(?:(?:in|to|at|near|from) )?({cities})(?: city)?"
        self.restaurant = rf"({'|'.join(sorted(first_parts))})( \d{{1,4}})?"

    def read(self, text: str) -> Message:
        clean = _tidy(text)
        message = Message(text=text)
        message.about = bool(re.match(_ABOUT, clean))
        bare = clean.strip(" .!")
        if "?" not in bare:
            bare = " ".join(bare.replace(",", " ").split())
            if re.fullmatch(_YES, bare):
                message.answer = "yes"
            elif re.fullmatch(_NO, bare):
                message.answer = "no"
        message.choice = _read_choice(bare)

        rest = _Rest(clean)
        if city := rest.take(self.other_city):
            message.other_city = city[1].title()
        if rest.take(_PROFILE):
            message.action = "profile"
        restaurant = rest.take(self.restaurant)
        named = restaurant[0] if restaurant else self._read_other_name(rest, message)
        while rest.take(_SKIP_ASKING):
            pass  # about how Genie works. "skip" would else be read as food to leave out
        asks_contents = _asks_contents(clean)
        if not asks_contents:
            self._read_restrictions(rest, message)
        self._read_lowest_price(rest, message, clean)
        _read_price_range(rest)
        shared = self._read_limits(rest)
        _read_bare_price(rest, shared)
        shared.restaurant = named
        if message.not_spicy:
            shared.min_spice, shared.max_spice = 0, SPICY - 1
        rest.text = _spell_diets(rest.text)
        self._read_diet(rest, message)
        if asks_contents:
            message.action = "allergens"
            message.target = self._dish_words(asks_contents[0])
        elif message.action != "profile":
            self._read_action(rest, message, clean)
        message.wishes = self._read_wishes(rest, message, shared)
        message.says_what = self._says_what(message, clean)
        if message.not_spicy and not re.search(
            r"\b(something|anything|get|give|order)\b", rest.text
        ):
            # "I don't like spicy food" is about the person. It is not a wish for a mild dish.
            only_spice = message.wishes == [Wish(max_spice=SPICY - 1)]
            message.says_what = message.says_what and not only_spice
        return message

    def named(self, text: str) -> tuple[str | None, list[str]]:
        """The restaurant and the dish words in a message about an order that is already placed."""
        rest = _Rest(_tidy(text))
        restaurant = rest.take(self.restaurant)
        return restaurant[0] if restaurant else None, self._dish_words(rest.text)

    def _read_other_name(self, rest: _Rest, message: Message) -> str | None:
        """A restaurant that is given by number, or that does not exist: "Lunar Palace 999".

        Cut out here, so that its number cannot become a quantity.
        """
        number = r"\d{1,4}"
        many = rf"restaurants? (?:no\.? |numbers? |#)?({number}(?:(?:,? and |,? or | ?& ?|, ?){number})*)"
        if match := rest.take(many):
            numbers = [int(n) for n in re.findall(r"\d+", match[1])]
            if len(numbers) == 1:
                return self.by_number.get(numbers[0], f"restaurant {numbers[0]}")
            message.restaurant_numbers = numbers
            return None
        for match in re.finditer(
            rf"((?:[a-z']+ )+)({number})\b(?! ?[a-z]*min)", rest.text
        ):
            words = match[1].split()
            name: list[str] = []
            while words and len(name) < 3 and self._is_strange(words[-1]):
                name.insert(0, words.pop())
            after = re.match(r"[ ,]*([a-z']+)", rest.text[match.end() :])
            dish_next = after is not None and self._dish_word(after[1]) is not None
            many = int(match[2]) > MAX_QTY  # "gimme 2 dosas" is a quantity
            if not name or (dish_next and not many):
                continue
            start = match.end(1) - len(" ".join(name)) - 1
            is_name = len(name) > 1 or words[-1:] in (["from"], ["at"])
            if not is_name:
                if not many:
                    continue
                start = match.start(
                    2
                )  # "flat 402": not a name, but not a quantity either
            found = rest.text[start : match.end()]
            rest.text = f"{rest.text[:start]} ; {rest.text[match.end() :]}"
            return found if is_name else None
        return None

    def _is_strange(self, word: str) -> bool:
        known = word in _FILLER or word in _NUMBERS or word in CUISINES
        return not (known or word in _PRICE_WORDS or self._dish_word(word))

    # --- Limits that hold for every dish in the message ---

    def _read_lowest_price(self, rest: _Rest, message: Message, clean: str) -> None:
        """ "over 500 rupees" is not something Genie can filter by, so it says so."""
        if re.search(r"\b(not|no|don't|dont|can't|cannot|won't|never)\b", clean):
            return  # "not more than 300 rupees" is a highest price
        amount = r"(?:rs\.? ?\d{1,6}|\d{1,6} ?(?:rs|rupees|bucks))"
        if match := rest.take(rf"(?:over|above|more than|at least) {amount}"):
            message.unknown.append(match[0])

    def _read_limits(self, rest: _Rest) -> Wish:
        wish = Wish()
        limit = r"in|within|under|below|less than|max|maximum|by|at most|upto|up to"
        minutes = r"(?:min|mins|minute|minutes)"
        if match := rest.take(rf"(?:(?:{limit}) )?(\d{{1,4}}) ?{minutes}"):
            wish.max_eta_minutes = int(match[1])
        elif rest.take(rf"(?:(?:{limit}) )?half an? hour"):
            wish.max_eta_minutes = 30
        elif rest.take(rf"(?:{limit}) (?:an|one|1|the) hour"):
            wish.max_eta_minutes = 60

        limit = (
            r"(?:don't|dont|do not|can't|cannot|won't) [a-z ]{0,20}(?:more than|over|above)"
            r"|under|below|within|less than|max|maximum|up ?to|at most|not more than|no more than|not over|not above"
            r"|cheaper than|budget(?: of| is)?"
        )
        rupees = r"(?:rs\.?|inr|rupees|bucks)"
        match = rest.take(
            rf"(?:{limit}) (?:of )?(?:{rupees} ?)?(\d{{1,6}})(?: ?{rupees})?"
        )
        match = match or rest.take(
            rf"(\d{{1,6}}) ?{rupees}(?: or less| max| budget)?|{rupees} ?(\d{{1,6}})(?!\d| is too)"
        )
        if match:
            amount = int(match[1] or match[2])
            if rest.take(r"each|apiece|per (?:dish|plate|person|head|item)"):
                wish.max_each = amount
            else:
                wish.max_total = amount

        spicy = r"(?:spicy|fiery|spice|teekha|teekhi|tikha|mirchi)"
        if rest.take(rf"(?:less|lower|not as|not so) {spicy}|milder"):
            wish.compare = "less_spicy"
        elif rest.take(rf"more {spicy}|spicier"):
            wish.compare = "more_spicy"
        elif rest.take(
            r"cheaper|less expensive|too (?:expensive|costly|pricey)|rs \d+ is too much"
        ):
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
        for name, cuisine in CUISINES.items():
            if rest.take(name):
                wish.cuisine = cuisine
                break
        return wish

    # --- What the user may not or will not eat ---

    def _read_restrictions(self, rest: _Rest, message: Message) -> None:
        found, rest.text = self.restrictions.read(rest.text)
        message.diet = found.diet
        message.allergens = found.allergens
        message.unchecked, message.avoid = found.unchecked, found.avoid
        message.unclear_allergy = found.unclear
        message.not_spicy = found.not_spicy

    def _read_diet(self, rest: _Rest, message: Message) -> None:
        if rest.take(r"non ?veg(?:etarian)?"):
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
        elif match := rest.take(
            r"(?:swap|replace|change|exchange|switch) (?:the |my |that |this )?(.*?) (?:for|with)"
        ):
            message.action = "swap"
            message.target = dish_in(match[1])
        elif match := rest.take(
            rf"(?:bump|raise|increase|reduce|lower|cut|bring)(?: (?:it|that|this|them))?(?: up| down| back)? to {_N}"
            rf"|{_N} of (?:those|them|these){_ENDS}"
            if not self._dish_words(
                rest.text
            )  # "aloo paratha, two of them" is a new order
            else r"(?!)"
        ) or re.fullmatch(
            rf"(?:just|only) {_N}(?: is enough| is fine| will do)?(?: please)?|{_N} (?:is enough|is fine|will do)",
            clean.strip(" .!"),
        ):
            message.action = "set_qty"
            message.qty = _number(match[1] or match[2])
        elif match := rest.take(
            rf"(?:make|change|set) (?:it|that|this|them|(?:the |my )?([a-z ]+?))(?: to)? {_N}(?: of (?:them|it|those))?{please}"
        ):
            message.action = "set_qty"
            message.target = dish_in(match[1])
            message.qty = _number(match[2])
        elif match := rest.take(
            rf"(?:add )?(?:{_N}|another) more(?: (?:of )?([a-z ]+))?|(?:add )?another(?: one)?(?: ([a-z ]+))?"
        ):
            message.action = "add_more"
            message.qty = _number(match[1]) if match[1] else 1
            message.target = dish_in(match[2] or match[3])
        elif re.search(r"\binstead\b", rest.text) or (
            rest.take(
                r"(?:scrap|forget|drop) (?:that|it)|(?:i'd|i would) rather(?: have)?"
            )
            and self._dish_words(rest.text)
        ):
            message.action = "swap"
        elif rest.take(r"(?<!don't )(?<!not )double (?:it|that|this|them|the order)"):
            message.action = "double"
        elif match := rest.take(rf"(?:take|knock) {_N} off|{_N} (?:less|fewer){_ENDS}"):
            message.action = "remove"
            message.qty = _number(match[1] or match[2])
        elif match := rest.take(
            rf"(?:remove|delete|drop|take out|take off) (?:the |my )?(?:{_N} )?([a-z ]+)"
        ):
            message.action = "remove"
            message.qty = _number(match[1]) if match[1] else None
            message.target = dish_in(match[2])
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
                    shared.qty = shared.qty or qty  # "for two, one of us ..."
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
        return words if set(words) - SIZES else []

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
        if message.unknown or any(wish.says_something for wish in message.wishes):
            return True
        # "jain food" says what to look for. "I am vegetarian" only says who is asking.
        return message.diet is not None and ANY_FOOD.search(clean) is not None


def _read_price_range(rest: _Rest) -> None:
    """ "200 to 300 rupees" is a price. Only its upper end can be used."""
    rupees = r"(?:rs\.?|inr|rupees|bucks)"
    match = rest.take(
        rf"(?:between |from )?(?:{rupees} ?)?(\d{{2,6}}) ?(?:-|to|and) ?(?:{rupees} ?)?(\d{{2,6}})(?: ?{rupees})?"
    )
    if match and _HIGH <= int(match[2]) and int(match[1]) < int(match[2]):
        rest.text += f" under rs {match[2]}"
    elif match:
        rest.text += f" {match[0]}"  # something else, so put it back


def _read_bare_price(rest: _Rest, wish: Wish) -> None:
    """ "masala dosa for 300", without a word for money. "300 dosas" stays a quantity."""
    follows = r"(?= *(?:$|[.,;!?]|(?:or|max|tak|ka|ke|ki|se|please|total|only|and|with|from)\b))"
    while match := rest.take(
        rf"(?:(?:around|about|approx|roughly|near|for|at) )?{_NOT_A_PRICE}(?:rs\.? ?)?(?:\d{{3,6}}|[5-9]\d)"
        + follows
    ):
        if wish.max_total is None and wish.max_each is None:
            wish.max_total = int(re.search(r"\d+", match[0])[0])
    while rest.take(r"rs\.? ?\d{1,6}"):
        pass  # a second price: the first one counts, and this is no quantity either


def _spell_diets(text: str) -> str:
    """Plurals and misspellings, because "vegitarians" must not be passed over."""

    def fix(match: re.Match) -> str:
        close = get_close_matches(match[0], _DIETS, n=1, cutoff=0.85)
        return close[0] if close else match[0]

    return re.sub(r"[a-z]{4,}", fix, text)


def _asks_contents(clean: str) -> list[str] | None:
    """For "does the dosa contain nuts?", the part that names the dish. None for anything else."""
    if re.search(
        r"\b(allergic|allergy|allergies|i'm|i am|i can't|get me|order|not|no|don't|never)\b",
        clean,
    ):
        return None  # says something about the user, which must not be missed
    if not re.match(r"(is|are|does|do|has|have|what|which|will)\b", clean):
        return None
    if re.match(
        r"(is|are) there (any|some)|do you|have you"
        r"|(what|which)\b(?!.*\b(allergens?|in|contains?)\b)|(what|which)\b.*\byou\b",
        clean,
    ):
        return None  # looking for food
    named = [w for w in ALLERGEN_WORDS if re.search(rf"\b{w}\b", clean)]
    if not re.search(r"\b(safe|contains?|allergens?)\b", clean) and not (
        named and re.search(r"\b(have|has|in|free|with|made)\b", clean)
    ):
        return None
    if match := re.search(r"\b(?:in|with) (?:the |my |a |an )?(.+)", clean):
        return [match[1]]
    clean = re.sub(r"\b(?:tree )?[a-z]+ free\b.*", "", clean)
    return re.split(r"\b(?:safe|contains?|allergens?|have|has)\b", clean)[:1]


def _read_quantity(rest: _Rest) -> int | None:
    if match := rest.take(rf"for {_N}(?: (?:people|persons|of us|friends))?"):
        return _number(match[1])
    if rest.take(r"(?:a )?couple(?: of)?"):
        return 2
    if rest.take(r"half (?:a )?dozen"):
        return 6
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
