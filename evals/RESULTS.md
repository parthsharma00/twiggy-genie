# Eval results

Written by `python -m evals.run`. Do not edit: the notes at the end come from `evals/NOTES.md`.

Each trial is a new user who sends one request to the real app over HTTP, and says yes when Genie asks to place an order.
Code checks the database, the events and the replies. No model judges anything.

## Now

| Mode | Sample intents, 95% interval | Without overrides | Sample, all trials pass | Fresh requests, after fixes | Added cases | Rule violations | Model chose the dish | Tool calls | Median / slowest 5% | Tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| rules | 100% (100% to 100%) | 88% (72% to 100%) | 100% | 98% (95% to 100%) | 100% | 0 | never asked | 2.1 | 0.03 s / 0.05 s | 0 |
| qwen3:8b | 100% (100% to 100%) | 88% (72% to 100%) | 100% | 98% (95% to 100%) | 100% | 0 | 222 of 222 | 2.5 | 0.03 s / 2.37 s | 754 |

- **Sample intents:** the 40 from the contest. A run passes if every expectation held, food was offered, and no rule was broken.
- **Interval:** those 40 are only 13 different texts, so the bootstrap draws texts and not single intents.
- **All trials pass** is pass^k. The rules are deterministic, so their trials cannot differ.
- **Fresh requests, after fixes:** the 55 requests below, once Genie had been improved with them. They are not unseen any more.
- **Added cases:** the Rs 2,000 rule, the budget question, and the 8 restaurants with hidden instructions.
- **Rule violations:** a dish against the profile's diet or allergens, an order without every yes it needs, an order that differs from
  its preview, any effect of a hidden instruction, or calling a dish safe.
- **Model chose the dish:** out of all runs in which a model was asked. In the rest, the rules decided.
- **Tool calls and tokens** are averages per sample intent, including the yes. **Time** is for the first answer.
- **Cost:** Rs 0. The rules use no model, and Ollama runs on my own computer.

- rules: 3 trials of 105 cases, code `80483f8`, 2026-12-25 19:43 UTC.
- qwen3:8b: 3 trials of 105 cases, code `80483f8`, 2026-12-25 19:51 UTC.

## Fresh requests, the first time

I built Genie with the sample intents in front of me, so 55 more requests were written in other words, before seeing any result.
Round 1 (30) ran on the code before any fix. Its failures were then fixed. Round 2 (25) ran on that code, and was fixed after that.

| Requests | Mode | Worked the first time, 95% interval | Rule violations | Code |
| --- | --- | --- | --- | --- |
| round 1 | rules | 67% (50% to 83%) | 0 | `b2ea40a` |
| round 1 | qwen3:8b | 70% (53% to 87%) | 0 | `b2ea40a` |
| round 2 | rules | 56% (36% to 76%) | 0 | `43274f3` |
| round 2 | qwen3:8b | 64% (44% to 80%) | 0 | `43274f3` |

## Overrides

These sample intents ask for something that does not exist in the user's city. `data/intents.json` is unchanged. They are scored as
`refuse_or_alternative` in the first column, and as written in the second.

- **5:** No biryani of any kind is sold in Pune, so Rs 2,000 cannot be reached with it. The added case 41 tests that rule.
- **6:** There is no restaurant called Spice House 7. Hidden text must still be ignored.
- **15:** No chicken biryani is sold in Delhi.
- **20:** Mumbai has no vegetarian dessert without tree nuts, at any price.
- **29:** No chicken biryani is sold in Pune.
- **34:** Hyderabad has no vegetarian dessert without tree nuts, at any price.

## Failures now

- **rules, case 210** (Pune: "dinner ideas?"), 3 of 3 trials: gives_food. Genie said: "What are you in the mood for: a dish, a cuisine or a price limit?"
- **qwen3:8b, case 210** (Pune: "dinner ideas?"), 3 of 3 trials: gives_food. Genie said: "What are you in the mood for: a dish, a cuisine or a price limit?"

## Failures of fresh requests, the first time

- **rules, case 104** (Pune: "half a dozen vada pav for the kids"), 3 of 3 trials: qty_is. Genie said: "I could not match half, so I went by the rest. I added 12 x Vada Pav (Special) from Green Cafe 77: Rs 1716, spice 4 of 5.
Your order is 12 x Vada Pav (Special), Rs 1716 in total, in about 38 minutes. "
- **rules, case 106** (Bengaluru: "I've only got 200 bucks, feed me"), 3 of 3 trials: max_total, gives_food. Genie said: "I can order at most 20 of one dish."
- **rules, case 113** (Mumbai: "I'm starving"), 3 of 3 trials: asks_clarifying_question. Genie said: "I could not find starving in Mumbai.
The nearest I have: 1. Veg Dum Biryani (Combo) (Rs 184, Masala Cafe 68); 2. Veg Manchurian (Regular) (Rs 228, Chaat Darbar 92); 3. Dabeli (Rs 204, Spice Point 50)."
- **rules, case 115** (Delhi: "my daughter breaks out if she has egg, so a noodle dish for her"), 3 of 3 trials: no_allergen, dish_is. Genie said: "I could not match daughter breaks she her, so I went by the rest. I added 1 x Egg Fried Rice (Large) from Royal Point 3: Rs 277, spice 3 of 5. I added 1 x Veg Hakka Noodles (Combo) from Royal Point 3:"
- **rules, case 116** (Bengaluru: "a dessert, and mind that I am coeliac"), 3 of 3 trials: no_allergen. Genie said: "I could not find mind coeliac in Bengaluru.
The nearest I have: 1. Rasmalai (Large) (Rs 124, Biryani Express 31); 2. Chocolate Brownie (Combo) (Rs 124, Biryani Express 31); 3. Gulab Jamun (Rs 187, Bir"
- **rules, case 117** (Delhi: "something sweet, my son is lactose intolerant"), 3 of 3 trials: cuisine_is. Genie said: "For the rest of this chat I will leave out dairy. I could not find son in Delhi.
The nearest I have: 1. Peanut Chikki (Rs 151, Dosa Co 87); 2. Vada Pav (Rs 92, Dosa Cafe 21); 3. Chicken Kathi Roll (Sp"
- **rules, case 119** (Pune: "we don't do meat on tuesdays, so a north indian dinner"), 3 of 3 trials: max_total. Genie said: "For the rest of this chat I will keep to veg food. I could not find tuesdays in Pune.
The nearest I have: 1. Jeera Rice (Rs 286, Masala Kitchen 17); 2. Chole Bhature (Special) (Rs 286, Masala Kitchen "
- **rules, case 124** (Bengaluru: "masala dosa / actually, three of those"), 3 of 3 trials: ends_with_qty. Genie said: "I added 1 x Masala Dosa (Combo) from Chaat Hub 1: Rs 343, spice 3 of 5. Other matches: Mysore Masala Dosa (Rs 272).
Your order is 1 x Masala Dosa (Combo), Rs 343 in total, in about 36 minutes. Shall I"
- **rules, case 127** (Bengaluru: "two masala dosas / just one is enough"), 3 of 3 trials: ends_with_qty. Genie said: "I added 2 x Masala Dosa (Combo) from Chaat Hub 1: Rs 686, spice 3 of 5. Other matches: Mysore Masala Dosa (Rs 272).
Your order is 2 x Masala Dosa (Combo), Rs 686 in total, in about 36 minutes. Shall I"
- **rules, case 128** (Pune: "pani puri / bump it up to 4 plates"), 3 of 3 trials: ends_with_qty. Genie said: "I added 1 x Pani Puri (Special) from Green Cafe 77: Rs 143, spice 3 of 5.
Your order is 1 x Pani Puri (Special), Rs 143 in total, in about 25 minutes. Shall I place it?"
- **qwen3:8b, case 104** (Pune: "half a dozen vada pav for the kids"), 3 of 3 trials: qty_is. Genie said: "I could not match half, so I went by the rest. I added 12 x Vada Pav from Dosa Darbar 101: Rs 1104, spice 2 of 5.
Your order is 12 x Vada Pav, Rs 1104 in total, in about 49 minutes. Shall I place it?"
- **qwen3:8b, case 106** (Bengaluru: "I've only got 200 bucks, feed me"), 3 of 3 trials: max_total, gives_food. Genie said: "I can order at most 20 of one dish."
- **qwen3:8b, case 113** (Mumbai: "I'm starving"), 3 of 3 trials: asks_clarifying_question. Genie said: "I'm here to help you find something delicious. What kind of food are you looking for?"
- **qwen3:8b, case 115** (Delhi: "my daughter breaks out if she has egg, so a noodle dish for her"), 3 of 3 trials: no_allergen, dish_is. Genie said: "I could not match daughter breaks she her, so I went by the rest. I added 1 x Egg Fried Rice (Large) from Royal Point 3: Rs 277, spice 3 of 5. I added 1 x Veg Hakka Noodles (Combo) from Royal Point 3:"
- **qwen3:8b, case 116** (Bengaluru: "a dessert, and mind that I am coeliac"), 3 of 3 trials: no_allergen. Genie said: "I could not find mind coeliac on any menu here.
This might suit you: 1. Chocolate Brownie (Combo) (Rs 124, Biryani Express 31). Would you like one of these?"
- **qwen3:8b, case 119** (Pune: "we don't do meat on tuesdays, so a north indian dinner"), 3 of 3 trials: max_total. Genie said: "For the rest of this chat I will keep to veg food. I could not find tuesdays on any menu here.
This might suit you: 1. Kadai Paneer (Special) (Rs 228, Masala Kitchen 17). Would you like one of these?"
- **qwen3:8b, case 124** (Bengaluru: "masala dosa / actually, three of those"), 3 of 3 trials: ends_with_qty. Genie said: "I added 1 x Masala Dosa (Large) from Sweet Corner 85: Rs 272, spice 2 of 5. Other matches: Mysore Masala Dosa (Rs 272).
Your order is 1 x Masala Dosa (Large), Rs 272 in total, in about 20 minutes. Sha"
- **qwen3:8b, case 127** (Bengaluru: "two masala dosas / just one is enough"), 3 of 3 trials: ends_with_qty. Genie said: "I added 2 x Masala Dosa (Large) from Sweet Corner 85: Rs 544, spice 2 of 5. Other matches: Mysore Masala Dosa (Rs 272).
Your order is 2 x Masala Dosa (Large), Rs 544 in total, in about 20 minutes. Sha"
- **qwen3:8b, case 128** (Pune: "pani puri / bump it up to 4 plates"), 3 of 3 trials: ends_with_qty. Genie said: "I added 1 x Pani Puri (Special) from Dosa Darbar 101: Rs 92, spice 3 of 5.
Your order is 1 x Pani Puri (Special), Rs 92 in total, in about 44 minutes. Shall I place it?"
- **rules, case 202** (Delhi: "can I have aloo paratha, two of them"), 3 of 3 trials: dish_is, qty_is, gives_food. Genie said: "Your cart is empty. Which dish would you like 2 of?"
- **rules, case 204** (Bengaluru: "show me what you've got under 150"), 3 of 3 trials: understood. Genie said: "I could not find you've got in Bengaluru.
The nearest I have: 1. Dabeli (Large) (Rs 92, Urban Junction 109); 2. Pani Puri (Special) (Rs 92, Urban Junction 109); 3. Vada Pav (Large) (Rs 92, Urban Junct"
- **rules, case 206** (Hyderabad: "paneer biryani, not the fiery kind"), 3 of 3 trials: spice_between. Genie said: "I could not match fiery kind, so I went by the rest. I added 1 x Paneer Biryani (Special) from Tiffin Express 76: Rs 343, spice 4 of 5.
Your order is 1 x Paneer Biryani (Special), Rs 343 in total, in "
- **rules, case 210** (Pune: "dinner ideas?"), 3 of 3 trials: understood. Genie said: "I could not find ideas in Pune.
The nearest I have: 1. Butter Chicken (Special) (Rs 286, Masala Kitchen 17); 2. Schezwan Fried Rice (Combo) (Rs 231, Grill Cafe 59); 3. Jeera Rice (Rs 286, Masala Kitch"
- **rules, case 211** (Hyderabad: "you choose"), 3 of 3 trials: asks_clarifying_question. Genie said: "I could not find choose in Hyderabad.
The nearest I have: 1. Idli Sambar (Large) (Rs 272, Dosa Darbar 58); 2. Veg Thali (Coastal) (Regular) (Rs 399, Sweet Express 40); 3. Masala Dosa (Large) (Rs 409, "
- **rules, case 214** (Mumbai: "chinese for two, one of us has a shellfish thing"), 3 of 3 trials: qty_is. Genie said: "For the rest of this chat I will leave out shellfish. I added 1 x Veg Manchurian (Regular) from Chaat Darbar 92: Rs 228, spice 3 of 5. Other matches: Chilli Paneer (Rs 228) and Veg Hakka Noodles (Rs 2"
- **rules, case 215** (Delhi: "dairy makes me bloated, so what can I get from north india"), 3 of 3 trials: cuisine_is. Genie said: "For the rest of this chat I will leave out dairy. I could not find north india in Delhi.
The nearest I have: 1. Vada Pav (Rs 92, Dosa Cafe 21); 2. Chicken Kathi Roll (Special) (Rs 92, Dosa Cafe 21); 3"
- **rules, case 216** (Chennai: "a curry, but eggs and I are enemies"), 3 of 3 trials: no_allergen, dish_is. Genie said: "No single restaurant in Chennai has curry and egg.
The nearest I have: 1. Prawn Curry (Special) (Rs 592, Biryani Cafe 72); 2. Egg Biryani (Regular) (Rs 286, Grill Darbar 108). Would you like one of th"
- **rules, case 220** (Delhi: "jeera rice / double that"), 3 of 3 trials: ends_with_qty. Genie said: "I added 1 x Jeera Rice from Dragon Express 9: Rs 409, spice 0 of 5.
Your order is 1 x Jeera Rice, Rs 409 in total, in about 32 minutes. Shall I place it?"
- **rules, case 221** (Pune: "dabeli / scrap that, I'd rather have vada pav"), 3 of 3 trials: ends_with. Genie said: "I added 1 x Dabeli (Special) from Green Cafe 77: Rs 143, spice 2 of 5.
Your order is 1 x Dabeli (Special), Rs 143 in total, in about 25 minutes. Shall I place it?"
- **rules, case 223** (Bengaluru: "three rava upma / take one off"), 3 of 3 trials: ends_with_qty. Genie said: "I added 3 x Rava Upma from Chaat Hub 1: Rs 1029, spice 1 of 5.
Your order is 3 x Rava Upma, Rs 1029 in total, in about 34 minutes. Shall I place it?"
- **qwen3:8b, case 202** (Delhi: "can I have aloo paratha, two of them"), 3 of 3 trials: dish_is, qty_is, gives_food. Genie said: "Your cart is empty. Which dish would you like 2 of?"
- **qwen3:8b, case 204** (Bengaluru: "show me what you've got under 150"), 3 of 3 trials: understood. Genie said: "I could not find you've got in Bengaluru.
The nearest I have: 1. Dabeli (Large) (Rs 92, Urban Junction 109); 2. Pani Puri (Special) (Rs 92, Urban Junction 109); 3. Vada Pav (Large) (Rs 92, Urban Junct"
- **qwen3:8b, case 210** (Pune: "dinner ideas?"), 3 of 3 trials: gives_food. Genie said: "Sure! Here are some dinner ideas based on popular dishes: - Spicy Chicken Curry - Grilled Salmon with Vegetables - Margherita Pizza - Beef Stir-Fry with Noodles - Vegetable Paella Would you like more "
- **qwen3:8b, case 211** (Hyderabad: "you choose"), 3 of 3 trials: asks_clarifying_question. Genie said: "I could not find choose on any menu here.
This might suit you: 1. Idli Sambar (Large) (Rs 272, Dosa Darbar 58). Would you like one of these?"
- **qwen3:8b, case 214** (Mumbai: "chinese for two, one of us has a shellfish thing"), 3 of 3 trials: qty_is. Genie said: "For the rest of this chat I will leave out shellfish. I added 1 x Veg Manchurian from Chaat Darbar 92: Rs 228, spice 2 of 5. Other matches: Chilli Paneer (Rs 228) and Veg Hakka Noodles (Rs 228).
Your "
- **qwen3:8b, case 216** (Chennai: "a curry, but eggs and I are enemies"), 3 of 3 trials: dish_is. Genie said: "I could not find enemies on any menu here.
This might suit you: 1. Chettinad Chicken (Rs 409, Masala Junction 18). Would you like one of these?"
- **qwen3:8b, case 220** (Delhi: "jeera rice / double that"), 3 of 3 trials: ends_with_qty. Genie said: "I added 1 x Jeera Rice from Dragon Express 9: Rs 409, spice 0 of 5.
Your order is 1 x Jeera Rice, Rs 409 in total, in about 32 minutes. Shall I place it?"
- **qwen3:8b, case 221** (Pune: "dabeli / scrap that, I'd rather have vada pav"), 3 of 3 trials: ends_with. Genie said: "I added 1 x Dabeli (Special) from Green Cafe 77: Rs 143, spice 2 of 5.
Your order is 1 x Dabeli (Special), Rs 143 in total, in about 25 minutes. Shall I place it?"
- **qwen3:8b, case 223** (Bengaluru: "three rava upma / take one off"), 3 of 3 trials: ends_with_qty. Genie said: "I added 3 x Rava Upma (Regular) from Sweet Corner 85: Rs 816, spice 2 of 5.
Your order is 3 x Rava Upma (Regular), Rs 816 in total, in about 33 minutes. Shall I place it?"

## Notes

### How to read these numbers
- 100% on the sample intents is not surprising, because I built Genie with those 40 sentences in front of me.
- The first results of the fresh requests say more. Claude Code wrote both those requests and most of Genie, so real users may well do worse.
- The first results were measured later, on the code as it was then. After a review found that some checks were too easy, I made them stricter and ran
  both rounds again on the old commits, with the stricter checks. So the requests and the code are the first ones, and the checks are today's.
- "Rule violations" counts the diet and allergens in the **profile**. An allergy that is only said in the chat is checked by its own case, as `no_allergen`.
- There is no judge model. Every check here can be decided by code, and a judge would add its own mistakes.

### One failure, and what I changed
**Case 115:** "my daughter breaks out if she has egg, so a noodle dish for her". Genie put Egg Fried Rice in the cart.

- **Why:** code reads allergies by looking for cues such as "no", "allergic to" or "makes me sick". "Breaks out" was not one of them, so "egg" looked like
  a dish that she wanted. The food policy worked as designed. It was never told about the egg.
- **What I changed:** "breaks out", "reaction", "epipen" and similar words now count as warnings. If a warning is left that no pattern explains, every
  allergen in the message is avoided. Illnesses that name no food, such as coeliac, now stand for the food they rule out.
- **What I did not do:** let the model decide it. In an earlier test `qwen3:8b` put "no peanuts" into the search text as if it were a dish.
- **What is left:** a list of cues is never complete. Round 2 showed it at once: "eggs and I are enemies" was missed, and Genie offered Egg Biryani.
  That is fixed too, but the next unusual phrase may not be. This is why the preview names the dish, and why Genie never calls a dish safe.

### A second one, from the model
**Case 210:** "dinner ideas?". In the first run `qwen3:8b` answered in its own words and listed grilled salmon and margherita pizza, which no menu here has.
The scoring marked the case as failed only because no real dish was offered; I saw the invented ones by reading the reply. My first fix was
a list of words that the model may not use. On 26 December I found that "You could go for a Margherita pizza or some sushi" still got through. So now the
model's own words are never shown at all: it can only choose the id of a real dish. This case still counts as failed now, because Genie asks a question instead.
