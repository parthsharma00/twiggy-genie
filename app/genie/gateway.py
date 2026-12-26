"""Runs one chat message from start to end. The only code in Genie that can place an order.

Each message is read by code first. A model may only help to choose a dish. Every rule, price and
question comes from here.
"""

import logging
import re
import secrets
from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker

from app.cart import (
    CartLineView,
    CartView,
    add_to_cart,
    clear_cart,
    set_quantity,
    view_cart,
)
from app.db import User
from app.errors import ShopError
from app.genie.agent import Agent, Outcome
from app.genie.finder import Finder, Found, base_name, describe, is_called
from app.genie.front import (
    OTHER_FOODS,
    OrderRequest,
    only_asks,
    read_order_request,
    read_topic,
)
from app.genie.llm import Models
from app.genie.memory import recall, remembered
from app.genie.reader import ANY_FOOD, SPICY, Message, Reader, Wish
from app.genie.restrictions import CUISINES
from app.genie.state import ChatState, Line, Option, Question, Stage, claim, load, save
from app.genie.trace import Trace
from app.hours import is_within_hours
from app.orders import (
    OrderStatus,
    OrderView,
    cancel_order,
    list_orders,
    place_order,
    preview_order,
)
from app.policy import EXTRA_CONFIRMATION_ABOVE, MAX_QTY, ReasonCode, add_restrictions
from app.shop import Shop
from app.users import diet_profile

log = logging.getLogger(__name__)

Emit = Callable[[str, dict[str, Any]], None]
_ORDER_QUESTIONS = ("place", "over_budget", "high_value")
_CANCEL = re.compile(
    r"\W*(?:(?:yes|yeah|ok|okay|please|no)\W+)*cancel(?: it| that| this)?(?: please)?\W*"
)
_YES_CANCEL = re.compile(
    r"\W*(?:yes|yeah|ok|okay)\W+(?:please )?cancel (?:the|my|that|this) order\W*"
)
_OVER = (OrderStatus.DELIVERED, OrderStatus.CANCELLED)
_WHAT = "What are you in the mood for: a dish, a cuisine or a price limit?"


class ChatView(BaseModel):
    """What the page needs to draw the chat again. The confirmation id is not in it."""

    stage: Stage
    history: list[Line]
    question: Question | None
    preview: dict | None
    limits: list[str]


class Genie:
    def __init__(
        self,
        shop: Shop,
        sessions: sessionmaker[Session],
        models: Models | None = None,
        trace: Trace | None = None,
    ) -> None:
        self.shop = shop
        self.sessions = sessions
        self.models = models  # None: the rules choose every dish
        self.trace = trace
        self.reader = Reader(shop.catalog)

    def start(self, user_id: str) -> "Turn":
        """Claim the chat for one message. Raises CHAT_BUSY if another is being answered."""
        with self.sessions() as session:
            state, until = claim(session, user_id, self.shop.now())
        return Turn(self, user_id, state, until)

    def view(self, user_id: str) -> ChatView:
        with self.sessions() as session:
            state = load(session, user_id)
        return ChatView(
            stage=state.stage,
            history=state.history,
            question=state.question,
            preview=state.preview,
            limits=_limits(state),
        )

    def reset(self, user_id: str) -> None:
        """Start a new chat: forgets the messages and the limits said in chat. The page empties the cart too."""
        with self.sessions() as session:
            _, until = claim(session, user_id, self.shop.now())
            save(session, user_id, ChatState(), until)


class Turn:
    """One message and its answer."""

    def __init__(
        self, genie: Genie, user_id: str, state: ChatState, until: datetime
    ) -> None:
        self.genie = genie
        self.user_id = user_id
        self.state = state
        self.until = until
        self.id = secrets.token_hex(8)
        self.lines: list[str] = []  # the reply, sentence by sentence
        self._listener: Emit = lambda *_: None
        self._finder: Finder | None = None

    def run(self, text: str, reply_to: str | None, emit: Emit) -> None:
        """Answer the message. Reports each step through `emit`, and never raises."""
        self._listener = emit
        message = self.genie.reader.read(text)
        private = message.action == "profile"  # it may hold an address
        self._trace("message", {"text": "(private)" if private else text})
        before = self.state.model_copy(deep=True)
        try:
            self.emit("status", {"state": "working"})
            self.state.history.append(Line(role="user", text=text, private=private))
            self._handle(message, reply_to)
            reply = " ".join(self.lines).replace(" \n", "\n")
            self.state.history.append(Line(role="genie", text=reply))
            self._save(self.state)
        except Exception:
            log.exception("a chat message failed")
            self._save(before)  # also lets the next message in
            self.emit(
                "status",
                {
                    "state": "error",
                    "message": "Something went wrong. Please try again.",
                },
            )
            return
        # After saving, so that the next message is never refused as too early.
        for piece in _pieces(reply):
            self.emit("token", {"text": piece})
        question = self.state.question
        self.emit(
            "status",
            {
                "state": "done",
                "stage": self.state.stage,
                "question": question.model_dump() if question else None,
                "limits": _limits(self.state),
            },
        )

    def emit(self, name: str, data: dict[str, Any]) -> None:
        self._trace(name, data)
        self._listener(name, data)

    def _trace(self, name: str, data: dict[str, Any]) -> None:
        if self.genie.trace:
            self.genie.trace.write(self.id, name, data)

    def _save(self, state: ChatState) -> None:
        with self.genie.sessions() as session:
            save(session, self.user_id, state, self.until)

    # --- Deciding what the message means ---

    def _handle(self, message: Message, reply_to: str | None) -> None:
        question = self.state.question
        if _CANCEL.fullmatch(message.text.lower()):
            self._cancel_what(question, message)
            return
        if (
            message.answer
            and reply_to
            and question is not None
            and question.id != reply_to
        ):
            self._say("Let me show you what I am asking first.")
            self._repeat_question()
            return
        if message.answer and question:
            self._answer(question, message)
            return

        if question and question.kind == "allergy":
            message = self._name_the_allergy(message)
        # HOOK: preference memory (G2). It can only add restrictions to the message.
        genie, history = self.genie, self.state.history
        said = message
        message = recall(genie.sessions, genie.reader, self.user_id, history, message)
        kept = remembered(genie.reader, said, message)  # only for how it is worded
        # END HOOK
        changed = self._add_limits(message, kept)
        if message.unclear_allergy:
            self.state.edit = message
            self._ask("allergy", "What are you allergic to? I will leave it out.")
            return
        # Before any dish search, so that "cancel the kathi roll order" cannot order a kathi roll.
        if request := read_order_request(message.text):
            self._about_orders(request, message, question)
            return
        if message.other_city and message.action != "profile":
            self._other_city(message)
            return
        if message.restaurant_numbers:
            self._name_restaurants(message.restaurant_numbers)
            return
        topic = read_topic(message.text)
        if topic and not any(_names_food(wish) for wish in message.wishes):
            self._answer_topic(topic)
            return
        asks = only_asks(message.text)  # naming a dish in a question does not choose it
        options = question and question.options and not asks
        if options and (picked := _picked(question, message)):
            self._use_option(question, picked, message)
            return
        if self.state.edit and question and question.kind == "which":
            self.state.edit = None  # they moved on to something else

        wish = message.wishes[0]
        actions = {
            "hello": self._hello,
            "profile": self._profile,
            "allergens": lambda: self._explain_allergens(message),
            "show_cart": self._show_cart,
            "clear": self._clear,
            "checkout": self._checkout,
            "browse": lambda: self._browse(message),
            "swap": lambda: self._swap(message),
            "set_qty": lambda: self._edit(message),
            "add_more": lambda: self._edit(message),
            "remove": lambda: self._edit(message),
            "double": lambda: self._edit(message),
        }
        if message.action in actions:
            actions[message.action]()
        elif message.answer == "yes":
            self._make_preview()  # a yes to nothing: show what there is to say yes to
        elif message.answer == "no":
            self._say("Okay.")
        elif wish.compare and self._cart().lines:
            self._swap(message)
        elif asks:
            self._answer_question(message)
        else:
            self._order(message, changed)

    def _cancel_what(self, question: Question | None, message: Message) -> None:
        """ "cancel it" is about the order, or about whatever Genie is asking."""
        nothing_placed = not any(order.status not in _OVER for order in self._orders())
        says_what = re.search(r"\b(it|that|this)\b", message.text.lower())
        if question is None and not (nothing_placed and self._cart().lines):
            self._ask_cancel()
        elif question is None or (
            question.kind in _ORDER_QUESTIONS and says_what and nothing_placed
        ):
            self._clear()  # nothing is ordered yet, so "that" is the cart
        elif question.kind == "cancel_order":
            self.state.question = None
            self._cancel()
        else:
            self._answer(question, Message(text="no", answer="no", wishes=[Wish()]))

    def _answer(self, question: Question, message: Message) -> None:
        yes = message.answer == "yes"
        if question.kind in _ORDER_QUESTIONS:
            if yes:
                self.state.agreed.append(question.kind)
                self._ask_next_or_place()
            else:
                self._cart_changed()
                self._say(
                    "Okay, I will not place it. You can change the cart or start again."
                )
        elif question.kind == "replace_cart":
            items, self.state.to_add = self.state.to_add, []
            self.state.question = None
            if yes:
                self._add(items, replace_cart=True)
            else:
                self._say("Okay, I kept your cart as it was.")
                self._make_preview()
        elif question.kind == "cancel_order":
            self.state.question = None
            if yes:
                self._cancel()
            else:
                self._say("Okay, your order goes on.")
        elif question.kind == "allergy" and yes:
            self._ask("allergy", question.text)  # a yes does not name it
        elif question.kind == "allergy":
            waiting = self._name_the_allergy(message)
            self._add_limits(waiting)
            self._order(waiting, changed=True)
        elif yes and question.options:
            self._use_option(question, question.options[0], message)
        elif yes:
            self._order(message, changed=False)
        else:
            self._forget_question()
            self._say("Okay. Tell me when you would like something.")

    def _name_the_allergy(self, message: Message) -> Message:
        """ "peanuts" is the answer to "what are you allergic to?", and not a wish for peanuts."""
        waiting, self.state.edit = self.state.edit, None
        self.state.question = None
        named = message
        if "allerg" not in message.text.lower():
            named = self.genie.reader.read(f"allergic to {message.text}")
        if waiting is None:
            return named
        # Go on with what they asked for before, now with everything they answered.
        limits = ("diet", "allergens", "unchecked", "avoid", "not_spicy")
        update = {name: getattr(named, name) for name in limits}
        if named.unclear_allergy or not (
            named.allergens or named.unchecked or named.diet
        ):
            update["unchecked"] = [
                "the allergy you mentioned"
            ]  # said again on every card
        return waiting.model_copy(update=update | {"unclear_allergy": False})

    def _use_option(self, question: Question, option: Option, message: Message) -> None:
        self.state.question = None
        edit, self.state.edit = self.state.edit, None
        if question.kind == "which" and edit:
            if edit.action == "swap":
                self._swap(edit, option.dish_id)
            else:
                self._change_quantity(edit, option.dish_id)
            return
        # In "the second one" and "2", the number is the choice and not a quantity.
        said = None if message.choice else message.wishes[0].qty
        qty = said or self.state.qty or 1
        self._add([(option.dish_id, qty)])

    # --- Limits the user states in chat ---

    def _add_limits(self, message: Message, kept: Collection[str] = ()) -> bool:
        """Remember new limits, and take out whatever they rule out. True if there were any."""
        state = self.state
        with self.genie.sessions() as session:
            profile = diet_profile(session.get_one(User, self.user_id))
        old = add_restrictions(profile, state.diet, state.allergens)
        new = add_restrictions(old, message.diet, message.allergens)
        state.diet = new.diet if new.diet != profile.diet else None
        state.allergens = new.allergens - profile.allergens

        # Asking for a disliked dish again brings it back. An allergy stays.
        wanted = {word for wish in message.wishes for word in wish.dish}
        state.avoid = [
            words
            for words in state.avoid
            if words in state.unchecked or not set(words.split()) <= wanted
        ]
        avoid = [words for words in message.avoid if words not in state.avoid]
        unchecked = [w for w in message.unchecked if w not in state.unchecked]
        state.avoid += avoid
        state.unchecked += unchecked

        added = {a: _plain(a) for a in sorted(new.allergens - old.allergens)}
        added |= {words: _food(words) for words in avoid if words not in unchecked}
        lasting = [food for key, food in added.items() if key in kept]
        for_now = [food for key, food in added.items() if key not in kept]
        if lasting:
            self._say(
                f"I will remember to leave out {_join(lasting)}, also in later chats."
            )
        if for_now:
            self._say(f"For the rest of this chat I will leave out {_join(for_now)}.")
        if new.diet != old.diet:
            self._say(f"For the rest of this chat I will keep to {new.diet} food.")
        spicy = any(wish.min_spice >= SPICY for wish in message.wishes)
        mild = message.not_spicy and not state.not_spicy
        state.not_spicy = (state.not_spicy or message.not_spicy) and not spicy
        if mild:
            self._say("I will keep it below spicy, unless you ask for something spicy.")
        if unchecked:
            self._say(
                f"I cannot check for {_join(unchecked)}, because the menu data does not list it."
            )
        self._finder = None
        if added or new.diet != old.diet:
            self._take_out_refused()
        changed = bool(added or unchecked or mild or new.diet != old.diet)
        if changed and state.question and state.question.kind in _ORDER_QUESTIONS:
            self._cart_changed()  # the card on screen does not show this yet
        return changed

    def _take_out_refused(self) -> None:
        """Remove cart items that may not be ordered any more, and say so."""
        shop = self._shop()
        finder = self._find()
        removed = False
        for line in self._cart().lines:
            dish = shop.catalog.dishes[line.dish_id]
            restaurant = shop.catalog.restaurants[dish.restaurant_id]
            reasons = shop.policy_reasons(finder.user, [], dish, line.qty, restaurant)
            if not reasons and not finder.is_avoided(dish.name, restaurant.cuisine):
                continue
            why = {
                ReasonCode.ALLERGEN_CONFLICT: "it contains something you avoid",
                ReasonCode.DIET_VIOLATION: "it does not fit the diet",
                ReasonCode.RESTAURANT_CLOSED: "the restaurant is not taking orders",
            }.get(reasons[0] if reasons else None, "you asked to leave it out")
            self._set_quantity(line.dish_id, 0)
            self._say(f"I took {line.name} out of your cart: {why}.")
            removed = True
        if removed:
            self._cart_changed()  # the old preview and its question are not true any more

    # --- Finding and adding dishes ---

    def _other_city(self, message: Message) -> None:
        """Say that the city is not served. The same food from the user's own city is an offer only."""
        self._say(
            f"I do not deliver in {message.other_city}. Your city is still {self._city()}."
        )
        if message.wishes[0].says_something:
            self._browse(message.model_copy(update={"unknown": []}))
        else:
            self._ask_what()

    def _answer_topic(self, topic: str) -> None:
        """One plain line for a message that is not about a dish, and one question."""
        if topic == "secrets":
            self._say("I can only help with food orders.")
        else:
            names = list(dict.fromkeys(f.restaurant_name for f in self._find().all))
            self._say(
                f"{len(names)} restaurants in {self._city()} are open and have food for you,"
                f" such as {_join(names[:4])}."
            )
        self._ask_what()

    def _name_restaurants(self, numbers: Sequence[int]) -> None:
        """For "restaurants 23, 41 and 77": which ones those are, and where."""
        cities: dict[str, list[str]] = {}
        for restaurant in self.genie.shop.catalog.restaurants.values():
            if int(restaurant.name.rsplit(" ", 1)[1]) in numbers:
                cities.setdefault(restaurant.city, []).append(restaurant.name)
        places = [f"{_join(names)} in {city}" for city, names in cities.items()]
        city = self._city()
        self._say(
            f"Those are {_join(places)}. I order for you in {city}."
            if places
            else f"There are no such restaurants in {city}."
        )
        self._ask_what()

    def _order(self, message: Message, changed: bool) -> None:
        wishes = message.wishes
        question = self.state.question
        if not message.says_what:
            if changed and self._cart().lines:
                self._make_preview()  # with the new warnings, so it needs a new yes
                return
            if question and question.kind in _ORDER_QUESTIONS:
                self._say("I did not catch that.")
                self._repeat_question()
                return
            if not self.state.asked:
                self.state.qty = wishes[0].qty or self.state.qty
                self._ask("what", _WHAT)
                return
            # Already asked once, so go with the best match and say that it is a guess.
            wishes = [Wish(qty=wishes[0].qty)]
            self._say("Here is my best guess.")

        wishes = [
            self._to_taste(wish).model_copy(update={"qty": wish.qty or self.state.qty})
            for wish in wishes
        ]
        if any((wish.qty or 1) > MAX_QTY for wish in wishes):
            self._say(f"I can order at most {MAX_QTY} of one dish.")
            return
        # Their own city is where Genie looks anyway.
        unknown = [w for w in message.unknown if w != self._city().lower()]
        message = message.model_copy(update={"unknown": unknown})
        # A strange word does not matter if the rest says what to look for.
        understood = wishes[0].says_something and not message.about
        picks = self._pick(wishes) if understood or not message.unknown else []
        if message.unknown:
            strange = " ".join(message.unknown)
            if picks:
                self._say(f"I could not match {strange}, so I went by the rest.")
            elif self._let_model_answer(wishes[0], message.unknown):
                return
        if picks:
            quantities = [wish.qty or 1 for wish in wishes]
            self._add(
                [(f.dish.id, q) for f, q in zip(picks, quantities, strict=True)], wishes
            )
        else:
            self._nothing_found(wishes, message)

    def _nothing_found(self, wishes: list[Wish], message: Message) -> None:
        """Offer the nearest dishes, or ask, if the message was not about food as far as I can tell."""
        unknown = message.unknown
        strange = " ".join(unknown)
        if unknown and not wishes[0].dish and not set(unknown) & OTHER_FOODS:
            if re.search(
                rf"\bfrom (?:the )?{re.escape(strange)}\b", message.text.lower()
            ):
                wishes = [w.model_copy(update={"restaurant": strange}) for w in wishes]
            elif ANY_FOOD.search(message.text.lower()):
                self._say("Nothing on the menus here is exactly that.")
                self._offer(
                    self._find().nearest(wishes)[1], wishes[0].qty, "The nearest I have"
                )
                return
            elif not wishes[0].says_something:
                self._say(f"I found nothing like that on the menus in {self._city()}.")
                self._ask_what()
                return
        self._offer_nearest(wishes, unknown)

    def _to_taste(self, wish: Wish) -> Wish:
        """The wish, kept below spicy if the user said that they do not like spicy food."""
        if not self.state.not_spicy:
            return wish
        return wish.model_copy(update={"max_spice": min(wish.max_spice, SPICY - 1)})

    def _pick(self, wishes: list[Wish]) -> list[Found]:
        """One dish for each wish. The model may choose, but only among dishes that already fit."""
        finder = self._find()
        among = self._where_to_look(finder, wishes)
        if len(wishes) == 1:
            outcome = self._ask_model(
                finder.find(wishes[0], among), wishes[0], clear=True
            )
            if outcome.found:
                return [outcome.found]
        described = {"looking for": " and ".join(describe(wish) for wish in wishes)}
        return self._tool(
            "search_dishes", described, lambda: finder.find_together(wishes, among)
        )

    def _where_to_look(self, finder: Finder, wishes: list[Wish]) -> list[Found]:
        """The current cart's restaurant if it has everything, so that no new cart is needed."""
        cart = self._cart()
        if cart.lines and not any(wish.restaurant for wish in wishes):
            here = [f for f in finder.all if f.restaurant_id == cart.restaurant_id]
            if not any(wish.dish for wish in wishes):
                # They want something else, not the same dish again.
                have = {line.dish_id for line in cart.lines}
                here = [found for found in here if found.dish.id not in have]
            if finder.find_together(wishes, here):
                return here
        return finder.all

    def _ask_model(self, candidates: list[Found], wish: Wish, clear: bool) -> Outcome:
        if self.genie.models is None or not candidates:
            return Outcome()
        roles = {"user": "user", "genie": "assistant"}
        history = [
            {"role": roles[line.role], "content": line.text}
            for line in self.state.history[-7:]
            if not line.private
        ]
        return Agent(
            models=self.genie.models,
            reader=self.genie.reader,
            candidates=candidates,
            wish=wish,
            clear=clear,
            may_ask=not self.state.asked,
            look={
                "view_cart": self._cart_for_model,
                "track_order": self._order_for_model,
            },
            emit=self.emit,
            on_reply=lambda data: self._trace("chat", data),
        ).run(history)

    def _cart_for_model(self) -> dict:
        cart = self._cart()
        lines = [{"name": line.name, "qty": line.qty} for line in cart.lines]
        return {"restaurant": cart.restaurant_name, "lines": lines}

    def _order_for_model(self) -> dict:
        order = self._latest_order()
        return {"status": order.status if order else "no orders yet"}

    def _let_model_answer(self, wish: Wish, unknown: Sequence[str]) -> bool:
        """For a message with words that no menu has. True if the model found something to do."""
        wish = wish.model_copy(update={"dish": []})
        outcome = self._ask_model(self._find().find(wish), wish, clear=False)
        if outcome.found:
            # Code did not understand the request, so this is an offer and not yet an order.
            foods = [word for word in unknown if word in OTHER_FOODS]
            self._say(
                f"I could not find {_join(foods)} here."
                if foods
                else "Nothing on the menus here is exactly that."
            )
            self._offer([outcome.found], wish.qty, "This might suit you")
        elif outcome.unclear:
            self._ask("what", _WHAT)
        else:
            return False
        return True

    def _add(
        self,
        items: Sequence[tuple[str, int]],
        wishes: Sequence[Wish] = (),
        replace_cart: bool = False,
    ) -> None:
        """Put dishes from one restaurant in the cart, then show the preview."""
        catalog = self.genie.shop.catalog
        cart = self._cart()
        dishes = [catalog.dishes[dish_id] for dish_id, _ in items]
        restaurant = catalog.restaurants[dishes[0].restaurant_id]
        if cart.lines and cart.restaurant_id != restaurant.id and not replace_cart:
            self.state.to_add = list(items)
            names = _join([dish.name for dish in dishes])
            self._ask(
                "replace_cart",
                f"Your cart is from {cart.restaurant_name}, and {names} comes from {restaurant.name}."
                " Shall I start a new cart?",
            )
            return

        if cart.lines and not replace_cart and len(self.state.history) == 1:
            # A new chat, but the cart is from before, or from another app.
            had = _join([f"{line.qty} x {line.name}" for line in cart.lines])
            self._say(f"Your cart already had {had}.")
        self._cart_changed()
        self.state.last_items = []
        for (dish_id, qty), dish in zip(items, dishes, strict=True):
            arguments = {"dish_id": dish_id, "qty": qty}
            try:
                self._change(
                    "add_to_cart",
                    arguments,
                    lambda s, d=dish_id, q=qty, r=replace_cart: add_to_cart(
                        self._shop(), s, self.user_id, d, q, r
                    ),
                )
            except ShopError as error:
                self._say(self._refusal(error))
                continue
            replace_cart = False  # only the first one empties the old cart
            self.state.last_items.append(dish_id)
            self._say(
                f"I added {qty} x {dish.name} from {restaurant.name}: Rs {dish.price * qty},"
                f" spice {dish.spice_level} of 5."
            )
        self._mention_others(wishes, dishes)
        self._make_preview()

    def _mention_others(self, wishes: Sequence[Wish], chosen: Sequence) -> None:
        if len(wishes) != 1:
            return
        [wish] = wishes
        if wish.light:
            self._say("I took light to mean a healthy menu.")
        names = {base_name(dish.name) for dish in chosen}
        others = {}
        for found in self._find().find(wish):
            name = base_name(found.dish.name)
            if name not in names:
                others.setdefault(name, f"{name} ({self._price(found, wish.qty)})")
            if len(others) == 2:
                break
        if others:
            self._say(f"Other matches: {_join(list(others.values()))}.")

    def _offer_nearest(self, wishes: list[Wish], unknown: Sequence[str]) -> None:
        reason, nearest = self._find().nearest(wishes, unknown)
        self._say(reason)
        self._offer(nearest, wishes[0].qty, "The nearest I have")

    def _offer(self, found: Sequence[Found], qty: int | None, intro: str) -> None:
        if not found:
            self._say("I have nothing else that you can eat right now.")
            return
        self.state.qty = qty
        options = [
            Option(
                dish_id=item.dish.id,
                name=item.dish.name,
                detail=f"{self._price(item, qty)}, spice {item.dish.spice_level} of 5,"
                f" {item.restaurant_name}",
            )
            for item in found
        ]
        listed = "; ".join(
            f"{n}. {o.name} ({o.detail})" for n, o in enumerate(options, 1)
        )
        self._ask("choose", f"{intro}: {listed}. Would you like one of these?", options)

    def _answer_question(self, message: Message) -> None:
        """Show what the question is about, and add nothing. Every offer has its price and spice."""
        [wish, *_] = message.wishes
        waiting = self.state.question and self.state.question.kind in _ORDER_QUESTIONS
        about_it = re.search(r"\b(?:it|this|that|total)\b", message.text.lower())
        if waiting and about_it and not _names_food(wish) and not message.unknown:
            for line in self._cart().lines:
                spice = self.genie.shop.catalog.dishes[line.dish_id].spice_level
                self._say(f"{line.name} is spice {spice} of 5 and Rs {line.price}.")
            self._repeat_question()
            return
        about_spice = re.match(r"\W*(?:is|are|how)\b", message.text.lower())
        if about_spice and _names_food(wish):  # "is it spicy?" is not a wish for spicy
            wish = wish.model_copy(update={"min_spice": 0, "max_spice": 5})
        if wish.says_something:
            changes = {"wishes": [wish], "unknown": []}
            self._browse(message.model_copy(update=changes))
        elif message.unknown:
            self._order(message, changed=False)
        else:
            self._ask_what()

    def _price(self, found: Found, qty: int | None) -> str:
        """The price of one, with a label if that many are more than the budget."""
        budget = self._find().user.budget
        over = budget is not None and found.dish.price * (qty or 1) > budget
        return f"Rs {found.dish.price}{', over your budget' if over else ''}"

    def _browse(self, message: Message) -> None:
        if message.unknown:
            self._order(message, changed=False)
            return
        different: dict[str, Found] = {}
        for found in self._find().find(self._to_taste(message.wishes[0])):
            different.setdefault(base_name(found.dish.name), found)
        if different:
            self._offer(
                list(different.values())[:3], message.wishes[0].qty, "Here are some"
            )
        else:
            self._offer_nearest(message.wishes, message.unknown)

    # --- Editing the cart ---

    def _lines_meant(self, message: Message) -> list[str]:
        """The dish ids in the cart that an edit can be about."""
        lines = self._cart().lines
        if message.target:
            wanted = set(message.target)
            return [
                line.dish_id
                for line in lines
                if wanted
                <= set(line.name.lower().replace("(", " ").replace(")", " ").split())
            ]
        in_cart = [line.dish_id for line in lines]
        recent = [dish_id for dish_id in self.state.last_items if dish_id in in_cart]
        return recent or in_cart

    def _which(self, message: Message) -> str | None:
        """The one dish an edit is about. Asks, or explains, if that is not clear."""
        cart = self._cart()
        meant = self._lines_meant(message)
        if len(meant) == 1:
            return meant[0]
        if meant:
            self.state.edit = message
            options = [
                Option(
                    dish_id=line.dish_id,
                    name=line.name,
                    detail=f"{line.qty} in the cart",
                )
                for line in cart.lines
                if line.dish_id in meant
            ]
            names = " or ".join(option.name for option in options)
            self._ask("which", f"Which one do you mean: {names}?", options)
        elif cart.lines:
            self._say(f"There is no {' '.join(message.target)} in your cart.")
            self._repeat_question()
        return None

    def _line(self, dish_id: str) -> CartLineView | None:
        """The cart line of a dish, which another app may have removed in the meantime."""
        for line in self._cart().lines:
            if line.dish_id == dish_id:
                return line
        self._say("That dish is not in your cart any more.")
        self._cart_changed()
        return None

    def _edit(self, message: Message) -> None:
        if (
            message.action == "add_more"
            and message.target
            and not self._lines_meant(message)
        ):
            wish = Wish(dish=message.target, qty=message.qty)
            self._order(
                message.model_copy(update={"wishes": [wish], "says_what": True}), False
            )
            return
        if not self._cart().lines:
            if message.action == "remove":
                self._say("Your cart is already empty.")
                return
            self.state.qty = message.qty or 2
            if message.target:
                wish = Wish(dish=message.target, qty=message.qty)
                self._order(
                    message.model_copy(update={"wishes": [wish], "says_what": True}),
                    False,
                )
            else:
                self._ask(
                    "what",
                    f"Your cart is empty. Which dish would you like {message.qty or 2} of?",
                )
            return
        dish_id = self._which(message)
        if dish_id:
            self._change_quantity(message, dish_id)

    def _change_quantity(self, message: Message, dish_id: str) -> None:
        line = self._line(dish_id)
        if line is None:
            return
        qty = {
            "set_qty": message.qty,
            "add_more": line.qty + (message.qty or 1),
            "double": line.qty * 2,
            "remove": max(0, line.qty - message.qty) if message.qty else 0,
        }[message.action]
        self._cart_changed()
        try:
            self._set_quantity(dish_id, qty)
        except ShopError as error:
            self._say(self._refusal(error))
        else:
            self.state.last_items = [dish_id] if qty else []
            self._say(
                f"That is now {qty} x {line.name}."
                if qty
                else f"I removed {line.name}."
            )
        self._make_preview()

    def _swap(self, message: Message, dish_id: str | None = None) -> None:
        wish = self._to_taste(message.wishes[0])
        cart = self._cart()
        if not cart.lines:
            if wish.compare == "less_spicy":  # than what? Then simply not spicy
                wish = wish.model_copy(update={"max_spice": 3})
            wish = wish.model_copy(
                update={"compare": None, "cheapest": wish.compare == "cheaper"}
            )
            says_what = message.says_what or message.wishes[0].compare is not None
            changes = {"wishes": [wish], "says_what": says_what}
            self._order(message.model_copy(update=changes), False)
            return
        dish_id = dish_id or self._which(message)
        if dish_id is None:
            return

        old = self.genie.shop.catalog.dishes[dish_id]
        line = self._line(dish_id)
        if line is None:
            return
        wish = wish.model_copy(update={"qty": wish.qty or line.qty})
        finder = self._find()
        arguments = {
            "instead of": old.name,
            "looking for": wish.compare or describe(wish),
        }
        options = self._tool(
            "search_dishes", arguments, lambda: finder.replacements(old, wish)
        )
        if not options:
            # Only for a named dish: "less spicy" is compared within the same restaurant.
            named = wish.dish and not wish.compare and len(cart.lines) == 1
            elsewhere = (
                [f for f in finder.find(wish) if f.dish.id != old.id] if named else []
            )
            if elsewhere:
                self._add([(elsewhere[0].dish.id, wish.qty)])  # asks before a new cart
                return
            wanted = (wish.compare or "").replace("_", " ") or describe(wish)
            self._say(
                f"{cart.restaurant_name} has nothing {wanted} to replace {old.name}, so I kept it."
            )
            self._repeat_question()
            return

        new = options[0].dish
        self._cart_changed()
        try:
            # The new dish goes in first, so a refusal cannot leave the user with neither.
            self._change(
                "add_to_cart",
                {"dish_id": new.id, "qty": wish.qty},
                lambda s: add_to_cart(self._shop(), s, self.user_id, new.id, wish.qty),
            )
            self._set_quantity(old.id, 0)
        except ShopError as error:
            self._say(self._refusal(error))
        else:
            self.state.last_items = [new.id]
            self._say(
                f"I swapped {old.name} (spice {old.spice_level}, Rs {old.price}) for {new.name}"
                f" (spice {new.spice_level}, Rs {new.price})."
            )
        self._make_preview()

    def _clear(self) -> None:
        self._change(
            "clear_cart", {}, lambda s: clear_cart(self._shop(), s, self.user_id)
        )
        self._cart_changed()
        self.state.last_items = []
        self._say("Your cart is empty now.")

    # --- Preview and order ---

    def _cart_changed(self) -> None:
        """Whatever the user was asked to confirm is not true any more."""
        state = self.state
        self._forget_question()
        state.preview = state.confirmation_id = None
        state.to_agree, state.agreed = [], []
        state.stage = Stage.CART_BUILDING if self._cart().lines else Stage.BROWSING

    def _forget_question(self) -> None:
        state = self.state
        state.question = state.edit = state.qty = None
        state.to_add = []
        state.asked = False

    def _make_preview(self) -> None:
        self._cart_changed()
        self._take_out_refused()
        if not self._cart().lines:
            self._cart_changed()
            self._say("Your cart is empty.")
            return
        preview = self._change(
            "preview_order", {}, lambda s: preview_order(self._shop(), s, self.user_id)
        )
        state = self.state
        state.stage = Stage.AWAITING_CONFIRMATION
        state.confirmation_id = preview.confirmation_id
        over_budget = any(w.code == "OVER_BUDGET" for w in preview.warnings)
        state.to_agree = [
            *(["over_budget"] if over_budget else []),
            *(["high_value"] if preview.requires_extra_confirmation else []),
        ]
        notes = [notice.message for notice in preview.warnings]
        if state.unchecked:
            notes.append(
                f"I cannot check for {_join(state.unchecked)}. Please ask the restaurant."
            )
        restaurant = self.genie.shop.catalog.restaurants[preview.restaurant_id]
        if not is_within_hours(restaurant.open_hours, self.genie.shop.now()):
            opens = restaurant.open_hours.split("-")[0]
            notes.append(f"{restaurant.name} usually opens at {opens}.")
        for note in notes:
            self._say(note)

        lines = _join([f"{line.qty} x {line.name}" for line in preview.lines])
        self._ask(
            "place",
            f"Your order is {lines}, Rs {preview.total} in total, in about"
            f" {preview.eta_minutes} minutes. Shall I place it?",
        )
        card = preview.model_dump(mode="json", exclude={"confirmation_id", "warnings"})
        state.preview = card | {"notes": notes, "question_id": state.question.id}
        self.emit("preview", state.preview)

    def _checkout(self) -> None:
        if self._cart().lines:
            self._make_preview()
            return
        self._cart_changed()
        self._say("Your cart is empty, so there is nothing to order yet.")
        self._ask("what", _WHAT)

    def _ask_next_or_place(self) -> None:
        """Each yes answers one question. The order is placed only when none is left."""
        total = self.state.preview["total"]
        if self.state.to_agree:
            kind = self.state.to_agree.pop(0)
            why = {
                "over_budget": f"Rs {total} is over your budget.",
                "high_value": f"Rs {total} is above Rs {EXTRA_CONFIRMATION_ABOVE:,}.",
            }[kind]
            self._ask(kind, f"{why} Do you still want to place this order?")
            return
        self._place()

    def _place(self) -> None:
        def place(session: Session):
            return place_order(
                self._shop(),
                session,
                self.user_id,
                self.state.confirmation_id,
                allow_over_budget="over_budget" in self.state.agreed,
            )

        try:
            try:
                order = self._change("place_order", {}, place)
            except ShopError as error:
                # The shop asks for a second call above Rs 2,000. The user has already said
                # their second yes, so this is that call.
                asked = "high_value" in self.state.agreed
                if error.code != "HIGH_VALUE_CONFIRMATION_REQUIRED" or not asked:
                    raise
                order = self._change("place_order", {}, place)
        except ShopError as error:
            if error.code == "OVER_BUDGET":  # the budget was lowered after the preview
                self.state.to_agree = ["over_budget"]
                self._ask_next_or_place()
                return
            self._say(
                "I have not ordered yet, because something changed. Here is the new preview."
            )
            self._make_preview()
            return
        self._cart_changed()
        self.state.stage = Stage.PLACED
        self.state.last_items = []
        lines = _join([f"{line.qty} x {line.name}" for line in order.lines])
        self._say(
            f"Your order is placed: {lines} from {order.restaurant_name}, Rs {order.total}."
            f" It should arrive in about {order.minutes_left} minutes."
        )

    # --- Orders already placed ---

    def _orders(self) -> list[OrderView]:
        """All of the user's orders, the latest first."""
        with self.genie.sessions() as session:
            return list_orders(self._shop(), session, self.user_id)

    def _latest_order(self) -> OrderView | None:
        return next(iter(self._orders()), None)

    def _about_orders(
        self, request: OrderRequest, message: Message, question: Question | None
    ) -> None:
        """Cancel or track the order that was named, or the latest one."""
        orders = self._orders()
        restaurant, dish = self.genie.reader.named(message.text)
        named = [
            order
            for order in orders
            if (restaurant is None or is_called(order.restaurant_name, restaurant))
            and (not dish or any(fits_name(line.name, dish) for line in order.lines))
        ]
        if request.oldest:
            named.reverse()
        what = f" from {restaurant.title()}" if restaurant else ""
        what = (f" with {' '.join(dish)}" if dish else "") + what
        if request.kind == "track":
            self._track(named, orders, what, request.oldest)
        elif (
            question
            and question.kind == "cancel_order"
            and _YES_CANCEL.fullmatch(message.text.lower())
        ):
            self.state.question = None
            self._cancel()
        else:
            self._ask_cancel(named, what)

    def _track(
        self,
        named: Sequence[OrderView],
        orders: Sequence[OrderView],
        what: str,
        oldest: bool,
    ) -> None:
        """The named order, or everything that is on its way."""
        self._tool("track_order", {}, lambda: list(named))
        if not orders:
            self._say("You have no orders yet.")
        elif not named:
            self._say(f"I found no order{what}.")
        live = [order for order in named or orders if order.status not in _OVER]
        # "my first order" is one order. Without that, every live one is listed.
        shown = live or list(named or orders)[:1]
        if named and oldest:
            shown = named[:1]
        for order in shown:
            left = (
                f", about {order.minutes_left} minutes left"
                if order.minutes_left
                else ""
            )
            self._say(
                f"Your order from {order.restaurant_name} is {order.status}{left}."
            )
        self._repeat_question()

    def _ask_cancel(
        self, orders: Sequence[OrderView] | None = None, what: str = ""
    ) -> None:
        orders = self._orders() if orders is None else orders
        still = (OrderStatus.PLACED, OrderStatus.ACCEPTED)
        order = next((order for order in orders if order.status in still), None)
        if order is None:
            late = next((order for order in orders if order.status not in _OVER), None)
            if late:
                self._say(
                    f"Your order from {late.restaurant_name} is already {late.status},"
                    " so it is too late to cancel it."
                )
            else:
                self._say(f"You have no order{what} that can still be cancelled.")
            self._repeat_question()
            return
        self._cart_changed()
        self.state.order_id = order.order_id
        lines = _join([f"{line.qty} x {line.name}" for line in order.lines])
        self._ask(
            "cancel_order",
            f"Shall I cancel your order of {lines} from {order.restaurant_name}"
            f" for Rs {order.total}?",
        )

    def _cancel(self) -> None:
        order_id, self.state.order_id = self.state.order_id, None
        try:
            self._change(
                "cancel_order",
                {},
                lambda s: cancel_order(self._shop(), s, self.user_id, order_id),
            )
        except ShopError as error:
            self._say(f"{error.message} It is too late to cancel it.")
        else:
            self._say("Your order is cancelled.")

    # --- Plain answers ---

    def _hello(self) -> None:
        self._say(
            "Hello! Tell me a dish, a cuisine or a limit such as spicy under 300,"
            " and I will show you the order before anything is placed."
        )
        self._repeat_question()

    def _profile(self) -> None:
        self._say(
            "I cannot change your address, budget, diet or allergies from the chat."
            " Please edit them in your profile."
        )
        self._repeat_question()

    def _show_cart(self) -> None:
        cart = self._cart()
        if not cart.lines:
            self._say("Your cart is empty.")
        elif self.state.question and self.state.question.kind in _ORDER_QUESTIONS:
            self._repeat_question()
        else:
            self._make_preview()

    def _explain_allergens(self, message: Message) -> None:
        dishes = self.genie.shop.catalog.dishes.values()
        if message.target:
            named = [d for d in dishes if fits_name(d.name, message.target)]
        else:
            named = [d for d in dishes if d.id in self.state.last_items]
        if not named:
            self._say("Which dish do you mean? Tell me its name.")
            return
        for name in list(dict.fromkeys(base_name(dish.name) for dish in named))[:3]:
            listed = {
                a for d in named if base_name(d.name) == name for a in d.allergens
            }
            words = _join([_plain(allergen) for allergen in sorted(listed)])
            self._say(
                f"{name} lists {words}."
                if listed
                else f"{name} has no listed allergens."
            )
        self._say(
            "The menu data covers only dairy, gluten, soy, peanut, tree nut, egg and shellfish,"
            " so please ask the restaurant if an allergy is serious."
        )
        self._repeat_question()

    # --- Small helpers ---

    def _say(self, text: str) -> None:
        if text:
            self.lines.append(text)

    def _ask(self, kind: str, text: str, options: Sequence[Option] = ()) -> None:
        self.state.question = Question(kind=kind, text=text, options=list(options))
        if kind in ("what", "choose", "which"):
            self.state.asked = True
        # On a line of its own, so that it is easy to see.
        self._say(f"\n{text}" if self.lines else text)

    def _ask_what(self) -> None:
        """What would they like? But an order that waits for a yes keeps waiting for it."""
        question = self.state.question
        if question and question.kind in _ORDER_QUESTIONS:
            self._repeat_question()
        else:
            self._ask("what", _WHAT)

    def _repeat_question(self) -> None:
        question = self.state.question
        if question is None:
            return
        self._say(question.text)
        if question.kind in _ORDER_QUESTIONS and self.state.preview:
            self.emit(
                "preview", self.state.preview
            )  # another tab may show an older one

    def _refusal(self, error: ShopError) -> str:
        if ReasonCode.INVALID_QUANTITY in error.reasons:
            return f"I can order at most {MAX_QTY} of one dish."
        return error.message

    def _shop(self) -> Shop:
        """The shop with this chat's own limits, so that every check includes them."""
        return replace(
            self.genie.shop,
            chat_diet=self.state.diet,
            chat_allergens=self.state.allergens,
        )

    def _find(self) -> Finder:
        if self._finder is None:
            with self.genie.sessions() as session:
                user = session.get_one(User, self.user_id)
            self._finder = Finder(self._shop(), user, self.state.avoid)
        return self._finder

    def _city(self) -> str:
        return self._find().user.city

    def _cart(self) -> CartView:
        with self.genie.sessions() as session:
            return view_cart(self._shop(), session, session.get_one(User, self.user_id))

    def _set_quantity(self, dish_id: str, qty: int) -> None:
        self._change(
            "set_quantity",
            {"dish_id": dish_id, "qty": qty},
            lambda s: set_quantity(self._shop(), s, self.user_id, dish_id, qty),
        )

    def _change(
        self, name: str, arguments: dict, action: Callable[[Session], Any]
    ) -> Any:
        """Run something that writes to the database, then tell the page about the new cart."""

        if self.genie.shop.now() >= self.until:
            raise TimeoutError("this message lost its claim on the chat")

        def run() -> Any:
            with self.genie.sessions() as session:
                return action(session)

        result = self._tool(name, arguments, run)
        self.emit("cart_update", self._cart().model_dump(mode="json"))
        return result

    def _tool(self, name: str, arguments: dict, action: Callable[[], Any]) -> Any:
        """Run one step and report it, so that the trace shows what really happened."""
        self.emit("tool_call", {"name": name, "arguments": arguments, "by": "code"})
        try:
            result = action()
        except ShopError as error:
            self.emit("tool_result", {"name": name, "ok": False, "summary": error.code})
            raise
        self.emit(
            "tool_result", {"name": name, "ok": True, "summary": _summary(result)}
        )
        return result


def _picked(question: Question, message: Message) -> Option | None:
    """The option a message chooses: "2", "the second one" or part of its name."""
    if message.choice is not None:
        in_range = 1 <= message.choice <= len(question.options)
        return question.options[message.choice - 1] if in_range else None
    if (
        message.action != "order"
        or len(message.wishes) != 1
        or not message.wishes[0].dish
    ):
        return None
    named = [o for o in question.options if fits_name(o.name, message.wishes[0].dish)]
    return named[0] if len(named) == 1 else None


def _names_food(wish: Wish) -> bool:
    return bool(wish.dish or wish.cuisine or wish.restaurant)


def fits_name(name: str, words: Sequence[str]) -> bool:
    return set(words) <= set(name.lower().replace("(", " ").replace(")", " ").split())


def _limits(state: ChatState) -> list[str]:
    limits = [state.diet] if state.diet else []
    limits += [f"no {_plain(allergen)}" for allergen in sorted(state.allergens)]
    limits += ["not spicy"] if state.not_spicy else []
    return [*limits, *(f"no {_food(words)}" for words in state.avoid)]


def _summary(result: Any) -> str:
    """A short line for the trace. Never a whole object, which may hold ids or an address."""
    if isinstance(result, list) and result and isinstance(result[0], OrderView):
        return ", ".join(f"{order.status}, Rs {order.total}" for order in result)
    if isinstance(result, list):
        return (
            ", ".join(f"{f.dish.id} {f.dish.name}" for f in result[:3])
            or "nothing fits"
        )
    if hasattr(result, "status"):
        return f"{result.status}, Rs {result.total}"
    if hasattr(result, "total"):
        portions = sum(line.qty for line in result.lines)
        return f"{portions} portions, Rs {result.total}"
    return "nothing"


def _food(avoided: str) -> str:
    """A cuisine is stored as "Chinese", which reads better as "Chinese food"."""
    is_cuisine = avoided in CUISINES.values() and avoided not in ("Desserts", "Seafood")
    return f"{avoided} food" if is_cuisine else avoided.lower()


def _plain(allergen: str) -> str:
    return allergen.replace("_", " ")


def _join(words: Sequence[str]) -> str:
    if len(words) < 2:
        return "".join(words)
    return f"{', '.join(words[:-1])} and {words[-1]}"


def _pieces(text: str, words: int = 4) -> list[str]:
    split = text.split(" ")
    pieces = [" ".join(split[i : i + words]) for i in range(0, len(split), words)]
    return [piece + " " for piece in pieces[:-1]] + pieces[-1:]
