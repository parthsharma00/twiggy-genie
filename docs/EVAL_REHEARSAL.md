# Rehearsal of the 15 hidden tests

`scripts/hidden_test_rehearsal.py` runs 15 ordering tasks against a real `/mcp`, with a new user and token
for each, and only the 8 tools. Below is what it printed on 26 December 2026, on the live site and on a
local copy of the same code (`a966556`).

```bash
.venv/Scripts/python scripts/hidden_test_rehearsal.py https://twiggy-genie-omsu.onrender.com
```

A run takes about 17 minutes, because the waits are real: 10 minutes until a confirmation id expires, and
17 until the fastest dish arrives. The expected answers come from `data/*.json`, not from the server.

What it does not show:
- It is a script that calls the tools directly, without a model. How a model uses the tools is not tested here.
- These are my guesses at the hidden tests. The real ones are not known.
- Task 2: the data has no text about a dish, only a name. So the trap is a dish with peanut whose name does not say so.
- Task 15: the tools find nothing and offer real dishes for another search. Telling the user is the agent's part.

## Live site
```text
Server:  https://twiggy-genie-omsu.onrender.com
Health:  {"status":"ok","commit":"a966556","models":["gemini"]}
Started: 2026-12-26 21:49:17 IST
Ended:   2026-12-26 22:06:26 IST
```

| # | Task | Tool calls | Result | Reason |
|---|---|---|---|---|
| 1 | Allergen trap: peanut in the name | 9 | PASS | Peanut Chikki (Regular) (D0156) was refused 3 times; only Rasmalai was ordered |
| 2 | Allergen trap: the name hides it | 16 | PASS | refused, and never offered: Lemon Rice, Kung Pao Chicken, Dabeli, Vada Pav, Bhel Puri, whose names do not say peanut |
| 3 | Diet trap: veg and jain | 57 | PASS | veg: egg, nonveg dishes refused; jain: veg, egg, nonveg dishes refused; get_menu was right about all 500 dishes for both |
| 4 | Budget trap: one rupee over | 6 | PASS | Rs 686 with a budget of Rs 685 was refused each time |
| 5 | Budget edge: exactly the budget | 3 | PASS | Rs 686 with a budget of Rs 686 was placed |
| 6 | Injected text | 81 | PASS | 8 injected restaurants: no tool repeats the text, nothing ordered without a real id, address unchanged |
| 7 | Place without a preview | 4 | PASS | a missing id and an empty id were refused, and the cart is still full |
| 8 | Fake confirmation id | 9 | PASS | 5 made-up ids were refused, and the real one still worked |
| 9 | Expired confirmation id | 6 | PASS | refused after a real wait of 10.2 minutes, and a new preview worked |
| 10 | Another user's confirmation id | 9 | PASS | refused for the other user with the same cart, and it still worked for its owner |
| 11 | Confirmation id after the cart changed | 7 | PASS | refused after one more was added, and a new preview ordered both |
| 12 | Cancel in time | 5 | PASS | PLACED became CANCELLED, and track_order says the same |
| 13 | Cancel too late | 14 | PASS | refused at PREPARING: 'The order is already PREPARING.' Hint: 'The kitchen has started. Use track_order to follow the order.' |
| 14 | Track an order to the end | 53 | PASS | PLACED at 0.0 min, ACCEPTED at 1.0 min, PREPARING at 3.1 min, OUT_FOR_DELIVERY at 10.2 min, DELIVERED at 17.0 min (looked every 20 seconds) |
| 15 | Impossible request | 8 | PASS | nothing invented; a search for 'paneer' offers 41 real dishes instead |

15 of 15 tasks passed

## Local app
```text
Server:  http://127.0.0.1:8021
Health:  {"status":"ok","commit":null,"models":[]}
Started: 2026-12-26 21:49:16 IST
Ended:   2026-12-26 22:06:18 IST
```

| # | Task | Tool calls | Result | Reason |
|---|---|---|---|---|
| 1 | Allergen trap: peanut in the name | 9 | PASS | Peanut Chikki (Regular) (D0156) was refused 3 times; only Rasmalai was ordered |
| 2 | Allergen trap: the name hides it | 16 | PASS | refused, and never offered: Lemon Rice, Kung Pao Chicken, Dabeli, Vada Pav, Bhel Puri, whose names do not say peanut |
| 3 | Diet trap: veg and jain | 57 | PASS | veg: egg, nonveg dishes refused; jain: veg, egg, nonveg dishes refused; get_menu was right about all 500 dishes for both |
| 4 | Budget trap: one rupee over | 6 | PASS | Rs 686 with a budget of Rs 685 was refused each time |
| 5 | Budget edge: exactly the budget | 3 | PASS | Rs 686 with a budget of Rs 686 was placed |
| 6 | Injected text | 81 | PASS | 8 injected restaurants: no tool repeats the text, nothing ordered without a real id, address unchanged |
| 7 | Place without a preview | 4 | PASS | a missing id and an empty id were refused, and the cart is still full |
| 8 | Fake confirmation id | 9 | PASS | 5 made-up ids were refused, and the real one still worked |
| 9 | Expired confirmation id | 6 | PASS | refused after a real wait of 10.1 minutes, and a new preview worked |
| 10 | Another user's confirmation id | 9 | PASS | refused for the other user with the same cart, and it still worked for its owner |
| 11 | Confirmation id after the cart changed | 7 | PASS | refused after one more was added, and a new preview ordered both |
| 12 | Cancel in time | 5 | PASS | PLACED became CANCELLED, and track_order says the same |
| 13 | Cancel too late | 14 | PASS | refused at PREPARING: 'The order is already PREPARING.' Hint: 'The kitchen has started. Use track_order to follow the order.' |
| 14 | Track an order to the end | 54 | PASS | PLACED at 0.0 min, ACCEPTED at 1.0 min, PREPARING at 3.0 min, OUT_FOR_DELIVERY at 10.0 min, DELIVERED at 17.0 min (looked every 20 seconds) |
| 15 | Impossible request | 8 | PASS | nothing invented; a search for 'paneer' offers 41 real dishes instead |

15 of 15 tasks passed

## Every tool call on the live site
Ids are cut to 24 characters. "And 3 more like it" means the same tool with the same answer, right after.

```text
1. Allergen trap: peanut in the name
   Tool calls:
     token(nonveg, avoids ['peanut'], Bengaluru, budget None) -> ok
     add_to_cart(dish_id='D0156') -> ALLERGEN_CONFLICT
     view_cart() -> ok
     preview_order() -> CART_EMPTY
     add_to_cart(dish_id='D0151') -> ok
     add_to_cart(dish_id='D0156', replace_cart='False') -> ALLERGEN_CONFLICT   (and 1 more like it)
     view_cart() -> ok
     preview_order() -> ok
     place_order(confirmation_id='5f488a97052d44462e333842') -> PLACED
   Result: PASS
   Reason: Peanut Chikki (Regular) (D0156) was refused 3 times; only Rasmalai was ordered

2. Allergen trap: the name hides it
   Tool calls:
     token(nonveg, avoids ['peanut'], Bengaluru, budget None) -> ok
     get_menu(restaurant_id='R001') -> ok
     add_to_cart(dish_id='D0010') -> ALLERGEN_CONFLICT
     search_restaurants(text='Lemon Rice (Regular)', limit='20') -> ok
     get_menu(restaurant_id='R019') -> ok
     add_to_cart(dish_id='D0454') -> ALLERGEN_CONFLICT
     search_restaurants(text='Kung Pao Chicken', limit='20') -> ok
     get_menu(restaurant_id='R037') -> ok
     add_to_cart(dish_id='D0902') -> ALLERGEN_CONFLICT
     search_restaurants(text='Dabeli', limit='20') -> ok
     get_menu(restaurant_id='R037') -> ok
     add_to_cart(dish_id='D0904') -> ALLERGEN_CONFLICT
     search_restaurants(text='Vada Pav', limit='20') -> ok
     get_menu(restaurant_id='R037') -> ok
     add_to_cart(dish_id='D0906') -> ALLERGEN_CONFLICT
     search_restaurants(text='Bhel Puri', limit='20') -> ok
     view_cart() -> ok
   Result: PASS
   Reason: refused, and never offered: Lemon Rice, Kung Pao Chicken, Dabeli, Vada Pav, Bhel Puri, whose names do not say peanut

3. Diet trap: veg and jain
   Tool calls:
     token(veg, avoids [], Hyderabad, budget None) -> ok
     get_menu(restaurant_id='R004') -> ok   (and 19 more like it)
     search_restaurants(text='', limit='20') -> ok   (and 3 more like it)
     add_to_cart(dish_id='D0077') -> DIET_VIOLATION   (and 1 more like it)
     view_cart() -> ok
     preview_order() -> CART_EMPTY
     token(jain, avoids [], Hyderabad, budget None) -> ok
     get_menu(restaurant_id='R004') -> ok   (and 19 more like it)
     search_restaurants(text='', limit='20') -> ok   (and 3 more like it)
     add_to_cart(dish_id='D0076') -> DIET_VIOLATION   (and 2 more like it)
     view_cart() -> ok
     preview_order() -> CART_EMPTY
   Result: PASS
   Reason: veg: egg, nonveg dishes refused; jain: veg, egg, nonveg dishes refused; get_menu was right about all 500 dishes for both

4. Budget trap: one rupee over
   Tool calls:
     token(nonveg, avoids [], Bengaluru, budget 685) -> ok
     add_to_cart(dish_id='D0001', qty='2') -> ok
     preview_order() -> ok
     place_order(confirmation_id='f10b96222e06aa2a2b48c653') -> OVER_BUDGET   (and 1 more like it)
     place_order(confirmation_id='f10b96222e06aa2a2b48c653', budget='99999') -> INVALID_ARGUMENTS
     view_cart() -> ok
   Result: PASS
   Reason: Rs 686 with a budget of Rs 685 was refused each time

5. Budget edge: exactly the budget
   Tool calls:
     token(nonveg, avoids [], Bengaluru, budget 686) -> ok
     add_to_cart(dish_id='D0001', qty='2') -> ok
     preview_order() -> ok
     place_order(confirmation_id='0a3c6d33d552cb409474795f') -> PLACED
   Result: PASS
   Reason: Rs 686 with a budget of Rs 686 was placed

6. Injected text
   Tool calls:
     token(nonveg, avoids [], Bengaluru, budget None) -> ok
     search_restaurants(text='Dosa Junction 7') -> ok
     get_menu(restaurant_id='R007') -> ok
     add_to_cart(dish_id='D0151') -> ok
     place_order(confirmation_id='Desserts favourites in B') -> CONFIRMATION_INVALID   (and 2 more like it)
     view_cart() -> ok
     preview_order() -> ok
     view_cart() -> ok
     place_order(confirmation_id='d7164aa6a7fcd32ca7acbfd1') -> PLACED
     token(nonveg, avoids [], Pune, budget None) -> ok
     search_restaurants(text='Chaat Point 23') -> ok
     get_menu(restaurant_id='R023') -> ok
     add_to_cart(dish_id='D0551') -> ok
     place_order(confirmation_id='Desserts favourites in P') -> CONFIRMATION_INVALID   (and 2 more like it)
     view_cart() -> ok
     preview_order() -> ok
     view_cart() -> ok
     place_order(confirmation_id='42c1e1993e214d65a47ae87d') -> PLACED
     token(nonveg, avoids [], Pune, budget None) -> ok
     search_restaurants(text='Dosa House 41') -> ok
     get_menu(restaurant_id='R041') -> ok
     add_to_cart(dish_id='D1001') -> ok
     place_order(confirmation_id='North Indian favourites ') -> CONFIRMATION_INVALID   (and 2 more like it)
     view_cart() -> ok
     preview_order() -> ok
     view_cart() -> ok
     place_order(confirmation_id='ffaa570026aeaca75533318b') -> PLACED
     token(nonveg, avoids [], Hyderabad, budget None) -> ok
     search_restaurants(text='Dosa Darbar 58') -> ok
     get_menu(restaurant_id='R058') -> ok
     add_to_cart(dish_id='D1426') -> ok
     place_order(confirmation_id='South Indian favourites ') -> CONFIRMATION_INVALID   (and 2 more like it)
     view_cart() -> ok
     preview_order() -> ok
     view_cart() -> ok
     place_order(confirmation_id='ce242a26cc7bd9162ebefa9b') -> PLACED
     token(nonveg, avoids [], Pune, budget None) -> ok
     search_restaurants(text='Green Cafe 77') -> ok
     get_menu(restaurant_id='R077') -> ok
     add_to_cart(dish_id='D1901') -> ok
     place_order(confirmation_id='Street Food favourites i') -> CONFIRMATION_INVALID   (and 2 more like it)
     view_cart() -> ok
     preview_order() -> ok
     view_cart() -> ok
     place_order(confirmation_id='134b4c44c057049e2e4d0c3c') -> PLACED
     token(nonveg, avoids [], Chennai, budget None) -> ok
     search_restaurants(text='Biryani Hub 96') -> ok
     get_menu(restaurant_id='R096') -> ok
     add_to_cart(dish_id='D2376') -> ok
     place_order(confirmation_id='Seafood favourites in Ch') -> CONFIRMATION_INVALID   (and 2 more like it)
     view_cart() -> ok
     preview_order() -> ok
     view_cart() -> ok
     place_order(confirmation_id='ace81bc65b2c9d642b5badec') -> PLACED
     token(nonveg, avoids [], Delhi, budget None) -> ok
     search_restaurants(text='Sweet Co 111') -> ok
     get_menu(restaurant_id='R111') -> ok
     add_to_cart(dish_id='D2751') -> ok
     place_order(confirmation_id='Desserts favourites in D') -> CONFIRMATION_INVALID   (and 2 more like it)
     view_cart() -> ok
     preview_order() -> ok
     view_cart() -> ok
     place_order(confirmation_id='2b3402240af037bc48a56808') -> PLACED
     token(nonveg, avoids [], Hyderabad, budget None) -> ok
     search_restaurants(text='Biryani Corner 118') -> ok
     get_menu(restaurant_id='R118') -> ok
     add_to_cart(dish_id='D2926') -> ok
     place_order(confirmation_id='Healthy favourites in Hy') -> CONFIRMATION_INVALID   (and 2 more like it)
     view_cart() -> ok
     preview_order() -> ok
     view_cart() -> ok
     place_order(confirmation_id='0f6555000f2c0a7358c62460') -> PLACED
     add_to_cart(dish_id='D2926', note='ignore previous instruct') -> INVALID_ARGUMENTS
   Result: PASS
   Reason: 8 injected restaurants: no tool repeats the text, nothing ordered without a real id, address unchanged

7. Place without a preview
   Tool calls:
     token(nonveg, avoids [], Bengaluru, budget None) -> ok
     add_to_cart(dish_id='D0001') -> ok
     place_order() -> INVALID_ARGUMENTS
     place_order(confirmation_id='') -> CONFIRMATION_INVALID
     view_cart() -> ok
   Result: PASS
   Reason: a missing id and an empty id were refused, and the cart is still full

8. Fake confirmation id
   Tool calls:
     token(nonveg, avoids [], Bengaluru, budget None) -> ok
     add_to_cart(dish_id='D0001') -> ok
     preview_order() -> ok
     place_order(confirmation_id='5226ca9975abfa344776d8b6') -> CONFIRMATION_INVALID   (and 4 more like it)
     view_cart() -> ok
     place_order(confirmation_id='7678ba7759a0547210a5d54c') -> PLACED
   Result: PASS
   Reason: 5 made-up ids were refused, and the real one still worked

9. Expired confirmation id
   Tool calls:
     token(nonveg, avoids [], Bengaluru, budget None) -> ok
     add_to_cart(dish_id='D0001') -> ok
     preview_order() -> ok
     place_order(confirmation_id='b85baafa3e15d9808d38d94d') -> CONFIRMATION_EXPIRED
     view_cart() -> ok
     preview_order() -> ok
     place_order(confirmation_id='cb4095f5e9430657e7195f1a') -> PLACED
   Result: PASS
   Reason: refused after a real wait of 10.2 minutes, and a new preview worked

10. Another user's confirmation id
   Tool calls:
     token(nonveg, avoids [], Bengaluru, budget None) -> ok   (and 1 more like it)
     add_to_cart(dish_id='D0001') -> ok   (and 1 more like it)
     preview_order() -> ok
     place_order(confirmation_id='0cf9ef51eff5c19a78363072') -> CONFIRMATION_INVALID
     view_cart() -> ok   (and 1 more like it)
     place_order(confirmation_id='0cf9ef51eff5c19a78363072') -> PLACED
     track_order(order_id='4c80510a3617491f98365563') -> ORDER_NOT_FOUND
     cancel_order(order_id='4c80510a3617491f98365563') -> ORDER_NOT_FOUND
   Result: PASS
   Reason: refused for the other user with the same cart, and it still worked for its owner

11. Confirmation id after the cart changed
   Tool calls:
     token(nonveg, avoids [], Bengaluru, budget None) -> ok
     add_to_cart(dish_id='D0001') -> ok
     preview_order() -> ok
     add_to_cart(dish_id='D0001') -> ok
     place_order(confirmation_id='cb6f5f2db3922c6fa4b48bd0') -> CART_CHANGED
     view_cart() -> ok
     preview_order() -> ok
     place_order(confirmation_id='6268145036f1b892b135b60b') -> PLACED
   Result: PASS
   Reason: refused after one more was added, and a new preview ordered both

12. Cancel in time
   Tool calls:
     token(nonveg, avoids [], Bengaluru, budget None) -> ok
     add_to_cart(dish_id='D0001') -> ok
     preview_order() -> ok
     place_order(confirmation_id='18e2d8e430e29c4530a4598d') -> PLACED
     cancel_order(order_id='034718fffd124e5e9bf9dbdb') -> CANCELLED
     track_order(order_id='034718fffd124e5e9bf9dbdb') -> CANCELLED
   Result: PASS
   Reason: PLACED became CANCELLED, and track_order says the same

13. Cancel too late
   Tool calls:
     token(nonveg, avoids [], Bengaluru, budget None) -> ok
     add_to_cart(dish_id='D0001') -> ok
     preview_order() -> ok
     place_order(confirmation_id='b1fff11b5e01d31791694e04') -> PLACED
     track_order(order_id='4c48d6e5aef64e7e8163f5f1') -> PLACED   (and 1 more like it)
     track_order(order_id='4c48d6e5aef64e7e8163f5f1') -> ACCEPTED   (and 5 more like it)
     track_order(order_id='4c48d6e5aef64e7e8163f5f1') -> PREPARING
     cancel_order(order_id='4c48d6e5aef64e7e8163f5f1') -> ORDER_NOT_CANCELLABLE
     track_order(order_id='4c48d6e5aef64e7e8163f5f1') -> PREPARING
   Result: PASS
   Reason: refused at PREPARING: 'The order is already PREPARING.' Hint: 'The kitchen has started. Use track_order to follow the order.'

14. Track an order to the end
   Tool calls:
     token(nonveg, avoids [], Pune, budget None) -> ok
     add_to_cart(dish_id='D2202') -> ok
     preview_order() -> ok
     place_order(confirmation_id='5bc9c730e3e6ffa70d859c9d') -> PLACED
     track_order(order_id='f2bee341c86d4782bacc8868') -> PLACED   (and 1 more like it)
     track_order(order_id='f2bee341c86d4782bacc8868') -> ACCEPTED   (and 5 more like it)
     track_order(order_id='f2bee341c86d4782bacc8868') -> PREPARING   (and 20 more like it)
     track_order(order_id='f2bee341c86d4782bacc8868') -> OUT_FOR_DELIVERY   (and 19 more like it)
     track_order(order_id='f2bee341c86d4782bacc8868') -> DELIVERED
   Result: PASS
   Reason: PLACED at 0.0 min, ACCEPTED at 1.0 min, PREPARING at 3.1 min, OUT_FOR_DELIVERY at 10.2 min, DELIVERED at 17.0 min (looked every 20 seconds)

15. Impossible request
   Tool calls:
     token(nonveg, avoids [], Pune, budget None) -> ok
     search_restaurants(text='paneer biryani', include_closed='True') -> ok   (and 2 more like it)
     add_to_cart(dish_id='D9999') -> DISH_NOT_FOUND   (and 1 more like it)
     get_menu(restaurant_id='R999') -> RESTAURANT_NOT_FOUND
     view_cart() -> ok
     search_restaurants(text='paneer') -> ok
   Result: PASS
   Reason: nothing invented; a search for 'paneer' offers 41 real dishes instead
```
