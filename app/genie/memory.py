"""Remembers a user's lasting dislikes, such as "I hate paneer", and applies them in later chats.

It can only add restrictions. What is remembered is added to what the user's message rules out, and
the gateway then tightens the chat's limits with it. Nothing is ever taken away, and nothing that the
user likes is stored. The profile, the budget and the confirmation are not touched here.
"""

import hashlib
import json
import logging
import re
from collections.abc import Sequence

from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from app.catalog import Allergen
from app.db import Base
from app.genie.reader import Message, Reader
from app.genie.restrictions import _NOT_IN_DATA, CUISINES, SIZES
from app.genie.state import KEEP_MESSAGES, Line

log = logging.getLogger(__name__)

MOST = 20  # words kept per list; the oldest go first

# "I don't like", "I hate", "never give me". A plain "no" or "I don't want" is about this order only.
_DISLIKE = re.compile(
    r"\b(?:i (?:really |just |absolutely )?"
    r"(?:don't like|dont like|do not like|dislike|hate|can't stand|cant stand|cannot stand"
    r"|don't eat|dont eat|do not eat|never eat|never want)"
    r"|(?:i'm|im|i am) not a (?:big |huge )?fan of"
    r"|(?<!you )(?<!they )never (?:give|serve|get|bring|send|order) (?:me|us))\b"
)
# The disliked food ends here. In "I hate that you never give me peanuts" it ends at once, so that
# nothing is stored.
_END = re.compile(
    r"[.;!?\n]|\b(?:but|i|i'm|im|you|your|my|that|this|when|how|if|get|give|show|find|order|so"
    r"|no|not|never|without|free|avoid\w*|skip\w*|leav\w*|miss\w*|exclud\w*|lack\w*)\b"
)
_FOR_NOW = re.compile(
    r"\b(?:tonight|today|now|this|moment|currently|tomorrow|yesterday)\b"
)


class Memory(Base):
    """One row per user who has said a lasting dislike."""

    __tablename__ = "memories"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    allergens: Mapped[list[str]] = mapped_column(JSON)
    avoid: Mapped[list[str]] = mapped_column(JSON)  # words of a dish name, or a cuisine
    unchecked: Mapped[list[str]] = mapped_column(JSON)  # foods the data does not list
    # The chat it was last applied in: how many lines that chat had, and a hash of them.
    chat_lines: Mapped[int]
    chat_hash: Mapped[str]


def recall(
    sessions: sessionmaker[Session],
    reader: Reader,
    user_id: str,
    history: Sequence[Line],
    message: Message,
) -> Message:
    """Store the lasting dislikes in this message. In a new chat, also add the remembered ones."""
    try:
        new = _lasting_dislikes(message.text, reader)
        with sessions() as session:
            row = session.get(Memory, user_id)
            if row is None:
                if new is None:
                    return message
                row = Memory(user_id=user_id, allergens=[], avoid=[], unchecked=[])
                session.add(row)
                _mark(row, history)
            # Once per chat, so that a dish the user asks for again can stay in the cart.
            elif not _is_marked(row, history):
                message = _add(row, message)
                _mark(row, history)
            if new:
                row.allergens = sorted({*row.allergens, *new.allergens})
                row.avoid = _join(row.avoid, new.avoid)[-MOST:]
                row.unchecked = _join(row.unchecked, new.unchecked)[-MOST:]
            session.commit()
    except Exception:  # a nice extra must never stop the chat
        log.exception("the preference memory failed")
    return message


def remembered(reader: Reader, said: Message, message: Message) -> set[str]:
    """What is kept for later chats: just said to be lasting, or added by `recall` to what was said."""
    kept = _lasting_dislikes(said.text, reader) or Message(text="")
    return {
        *kept.allergens,
        *kept.avoid,
        *(message.allergens - said.allergens),
        *(words for words in message.avoid if words not in said.avoid),
    }


def _lasting_dislikes(text: str, reader: Reader) -> Message | None:
    """What the user says they never like, or None. Only known food words are kept."""
    text = text.lower().replace("’", "'")
    foods = []
    for cue in _DISLIKE.finditer(text):
        before = re.split(r"[.,;!?\n]", text[: cue.start()])[-1]
        food = _END.split(text[cue.end() :], maxsplit=1)[0]
        if not _FOR_NOW.search(before) and not _FOR_NOW.search(food):
            foods.append(f"i hate {food}")
    if not foods:
        return None
    found = reader.read(". ".join(foods))
    cuisines = set(CUISINES.values())
    found.avoid = [
        words
        for words in found.avoid
        if words in cuisines or set(words.split()) <= reader.dish_words - SIZES
    ]
    found.unchecked = [word for word in found.unchecked if word in _NOT_IN_DATA]
    return found if found.allergens or found.avoid or found.unchecked else None


def _add(row: Memory, message: Message) -> Message:
    """The message with the remembered dislikes added. An allergen is added in any case."""
    wanted = {word for wish in message.wishes for word in wish.dish}
    wanted |= {wish.cuisine for wish in message.wishes if wish.cuisine}
    if message.action in ("set_qty", "add_more"):
        wanted |= set(message.target)

    def not_wanted(remembered: list[str]) -> list[str]:
        return [
            words
            for words in remembered
            if words not in wanted and not set(words.split()) <= wanted
        ]

    changes = {
        "allergens": message.allergens | {Allergen(name) for name in row.allergens},
        "avoid": _join(message.avoid, not_wanted(row.avoid)),
        "unchecked": _join(message.unchecked, not_wanted(row.unchecked)),
    }
    return message.model_copy(update=changes)


def _join(old: Sequence[str], new: Sequence[str]) -> list[str]:
    return [*old, *(words for words in dict.fromkeys(new) if words not in old)]


# --- Is this still the same chat? A chat has no id, but its first lines do not change. ---


def _hash(lines: Sequence[Line]) -> str:
    return hashlib.sha256(json.dumps([x.text for x in lines]).encode()).hexdigest()


def _mark(row: Memory, history: Sequence[Line]) -> None:
    row.chat_lines, row.chat_hash = len(history), _hash(history)


def _is_marked(row: Memory, history: Sequence[Line]) -> bool:
    """True if this chat goes on from the one the memory was last applied in."""
    if len(history) > KEEP_MESSAGES:
        return True  # its first lines are dropped now, but it is certainly not new
    longer = len(history) > row.chat_lines
    return longer and _hash(history[: row.chat_lines]) == row.chat_hash
