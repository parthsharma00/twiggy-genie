"""Errors a caller can act on. Each has a code that never changes and a hint saying what to do next."""

from collections.abc import Sequence

from app.policy import ReasonCode

HINTS = {
    "CANNOT_VERIFY": "The data needed to check this dish is missing, so it is refused. Choose another dish.",
    "DIET_VIOLATION": "This dish does not fit the user's diet. Choose a dish marked allowed in get_menu.",
    "ALLERGEN_CONFLICT": "This dish contains something the user is allergic to. Choose a dish marked allowed in get_menu.",
    "RESTAURANT_CLOSED": "This restaurant is not taking orders. Use search_restaurants to find an open one.",
    "CART_RESTAURANT_MISMATCH": "A cart holds dishes from one restaurant. Stay with it, or add with replace_cart=true to start a new cart.",
    "INVALID_QUANTITY": "Use a whole number so that the dish's total in the cart is from 1 to 20.",
    "RESTAURANT_NOT_FOUND": "Use a restaurant id from search_restaurants, for example R001.",
    "DISH_NOT_FOUND": "Use a dish id from get_menu, for example D0001.",
    "CART_EMPTY": "Add a dish with add_to_cart first.",
    "CONFIRMATION_INVALID": "Call preview_order and use the confirmation id it returns.",
    "CONFIRMATION_EXPIRED": "Call preview_order again, show the user the new preview, and use the new id.",
    "CART_CHANGED": "The cart, a price or the address changed. Call preview_order again and show the user the new preview.",
    "OVER_BUDGET": "Ask the user to confirm a higher budget, or remove items from the cart.",
    "HIGH_VALUE_CONFIRMATION_REQUIRED": "Ask the user again, then call place_order again with the same id.",
    "ORDER_NOT_FOUND": "Use an order id returned by place_order.",
    "ORDER_NOT_CANCELLABLE": "The kitchen has started. Use track_order to follow the order.",
    "CHAT_BUSY": "Wait for the answer, then send the message again.",
    "INVALID_ARGUMENTS": "Correct the arguments that the message names, then call the tool again.",
}


class ShopError(Exception):
    def __init__(
        self, code: str, message: str, reasons: Sequence[ReasonCode] = ()
    ) -> None:
        super().__init__(message)
        self.code = str(code)
        self.message = message
        self.hint = HINTS[self.code]
        self.reasons = [str(reason) for reason in reasons]  # every policy reason

    def to_dict(self) -> dict:
        """The same shape over REST and MCP."""
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "hint": self.hint,
                "reasons": self.reasons,
            }
        }
