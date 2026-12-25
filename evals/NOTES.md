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
