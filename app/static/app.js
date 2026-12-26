"use strict";
// Draws what the server says. It decides nothing: every rule is checked on the server.
// All text goes in with textContent, so nothing from a menu can become part of the page's code.

const $ = (id) => document.getElementById(id);
const noLimits = (limits) => limits.filter((words) => words.startsWith("no ")).map((words) => words.slice(3));
const KEY = "twiggy-token";
const ORDER_QUESTIONS = ["place", "over_budget", "high_value"];
const BUTTONS = {
  place: ["Yes, place the order", "Cancel"],
  over_budget: ["Yes, go over my budget", "Cancel"],
  high_value: ["Yes, I am sure", "Cancel"],
  replace_cart: ["Yes, start a new cart", "Keep my cart"],
  cancel_order: ["Yes, cancel the order", "Keep the order"],
};

const STARTERS = ["Something spicy under 300", "Masala dosa", "A light dinner"]; // sent as if typed

let token = localStorage.getItem(KEY);
let question = null; // what Genie is waiting for
let preview = null; // the ticket to confirm
let cart = null;
let orders = []; // all of them, the latest first
let order = null; // the one to follow live: the latest that is on its way, or else the latest
let allergens = []; // from the profile
let avoided = []; // allergens and foods to leave out, in words
let busy = false;

function make(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(text, action, className) {
  const node = make("button", text, className);
  node.type = "button";
  node.disabled = busy;
  node.addEventListener("click", action);
  return node;
}

function icon(name) {
  const space = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(space, "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(space, "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

const rupees = (amount) => `Rs ${amount.toLocaleString("en-IN")}`;

async function api(method, path, body) {
  const headers = { Authorization: `Bearer ${token}` };
  if (body) headers["Content-Type"] = "application/json";
  const response = await fetch(path, { method, headers, body: body && JSON.stringify(body) });
  if (response.status === 401) {
    signOut();
    throw new Error("Please start again.");
  }
  if (!response.ok) throw new Error(await problem(response));
  return response;
}

async function problem(response) {
  const body = await response.json().catch(() => ({}));
  if (body.error) return `${body.error.message} ${body.error.hint}`;
  if (Array.isArray(body.detail)) return body.detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join(". ");
  return "Something went wrong. Please try again.";
}

const get = async (path) => (await api("GET", path)).json();

// --- Movement ---
// CSS does the moving. Without it, or with "reduce motion", everything is simply there.

const GAP = 70; // milliseconds between two things that arrive together
const ARRIVE = 500;
const calm = matchMedia("(prefers-reduced-motion: reduce)");
let turn = 0; // when the next one may start
let arrivals = new Map(); // what is on the ticket, and when each part arrived

/** Lets an element fade in, after the ones before it. */
function arrive(node, start) {
  const now = performance.now();
  if (start === undefined) start = turn = Math.max(now, turn + GAP);
  if (now - start < ARRIVE) {
    node.classList.add("arrive");
    node.style.animationDelay = `${start - now}ms`; // below zero: it is already on its way
  }
  return start;
}

function arriving(node) {
  arrive(node);
  return node;
}

// --- Drawing ---

function addMessage(role, text) {
  const item = make("li", text, role);
  $("messages").append(item);
  item.scrollIntoView({ block: "nearest" });
  return item;
}

function setBusyText(answer, text) {
  const dots = make("span", undefined, "dots");
  dots.setAttribute("aria-hidden", "true");
  dots.append(make("i"), make("i"), make("i"));
  answer.replaceChildren(dots, text);
}

let earlier = new Map(); // `arrivals` of the drawing before this one

/** Adds a part to the ticket. A part that was already there does not arrive again. */
function add(parent, key, node) {
  arrivals.set(key, arrive(node, earlier.get(key)));
  parent.append(node);
  return node;
}

function drawTicket() {
  const source = preview || cart;
  const filled = Boolean(source && source.lines.length);
  earlier = arrivals;
  arrivals = new Map();
  $("ticket").replaceChildren();
  $("ticket").hidden = !filled && Boolean(order);
  const card = make("div", undefined, "card");
  if (!filled) {
    shownTotal = 0;
    card.append(make("h2", "Your order"));
    card.append(make("p", "Nothing here yet. Ask for a dish, a cuisine or a price."));
    $("ticket").append(card);
    return;
  }

  if (preview) card.classList.add("lift");
  add($("ticket"), preview ? `preview ${preview.question_id}` : "cart", card);
  card.append(make("h2", source.restaurant_name));
  drawLines(card, source);
  if (preview) {
    const facts = make("p", undefined, "facts");
    facts.append(icon("ride"), `About ${preview.eta_minutes} minutes, to ${preview.address}`);
    card.append(facts);
  }
  for (const text of warnings()) {
    const note = make("p", undefined, "note");
    note.append(icon("warn"), make("span", text));
    add(card, text, note);
  }
  if (preview && question && ORDER_QUESTIONS.includes(question.kind)) {
    const actions = make("div", undefined, "actions");
    actions.append(...yesAndNo());
    add(card, `answer ${question.id}`, actions);
  }
}

/** What to know before saying yes. The server found all of it; this only puts it together. */
function warnings() {
  const kind = question && question.kind;
  const found = preview ? [...preview.notes] : cart.warnings.map((warning) => warning.message);
  if (avoided.length) found.push(`Avoiding: ${avoided.join(", ")}. Allergen lists can be incomplete.`);
  if (!preview) return found;
  if (kind === "over_budget" || kind === "high_value") return [question.text, ...found];
  if (preview.requires_extra_confirmation) found.unshift("Above Rs 2,000, so Genie will ask you twice.");
  return found;
}

function drawLines(card, source) {
  const list = make("ul", undefined, "lines");
  for (const line of source.lines) {
    const row = make("li");
    const name = make("span", line.name);
    if (line.qty > 1) name.append(make("small", `${rupees(line.price)} each`));
    row.append(make("b", `${line.qty} x`), name, make("span", rupees(line.line_total), "price"));
    add(list, `${line.dish_id} ${line.qty}`, row);
  }
  const total = make("p", "Total", "total");
  const amount = make("strong", rupees(source.total));
  total.append(amount);
  card.append(list, total);
  try {
    countTo(amount, source.total);
  } catch {
    amount.textContent = rupees(source.total); // moving numbers must never stop an order
  }
}

let shownTotal = 0; // the number on screen, also half way through counting
let count = { to: 0, from: 0, start: 0 };

/** Counts up or down to the new total. A plain timer sets the right number, whatever the animation does. */
function countTo(node, to) {
  if (calm.matches) return;
  if (count.to !== to) count = { to, from: shownTotal, start: performance.now() };
  const { from, start } = count;
  const rest = 600 - (performance.now() - start);
  if (rest <= 0) return;
  node.textContent = rupees(shownTotal);
  setTimeout(() => { node.textContent = rupees(to); }, rest + 50);
  const step = () => {
    if (!node.isConnected) return;
    const done = Math.min(1, (performance.now() - start) / 600);
    shownTotal = done < 1 ? Math.round(from + (to - from) * (1 - (1 - done) ** 3)) : to;
    node.textContent = rupees(shownTotal);
    if (done < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

const STAGES = [
  ["PLACED", "Placed", "receipt"],
  ["ACCEPTED", "Accepted", "check"],
  ["PREPARING", "Preparing", "pot"],
  ["OUT_FOR_DELIVERY", "On its way", "ride"],
  ["DELIVERED", "Delivered", "home"],
];
const over = (status) => status === "DELIVERED" || status === "CANCELLED";

function setOrders(list) {
  orders = list;
  order = orders.find(({ status }) => !over(status)) || orders[0] || null;
}

/** News about one order. The others stay as they are. */
function orderMoved(news) {
  setOrders(orders.map((old) => (old.order_id === news.order_id ? news : old)));
  drawOrder();
}

/** A card for every order on its way, and for the latest one when it is over and nothing is in the cart. */
function drawOrder() {
  const panel = $("order");
  const cartFilled = Boolean((preview || cart)?.lines.length);
  const shown = orders.filter(({ status }, index) => !over(status) || (index === 0 && !cartFilled));
  panel.hidden = !shown.length;
  const cards = new Map([...panel.children].map((card) => [card.dataset.id, card]));
  // Cards stay, so that the line can move on from where it was. Only what changed is moved.
  for (const [id, card] of cards) if (!shown.some((one) => one.order_id === id)) card.remove();
  shown.forEach((one, index) => {
    const card = cards.get(one.order_id) || newOrderCard(one);
    if (panel.children[index] !== card) panel.insertBefore(card, panel.children[index] || null);
    if (!cards.has(one.order_id)) card.getBoundingClientRect(); // so that the line starts empty and then fills
    drawStatus(card, one);
  });
}

function newOrderCard(order) {
  const card = make("section", undefined, "card");
  card.dataset.id = order.order_id;
  const track = make("ol", undefined, "track");
  track.append(make("li", undefined, "fill"));
  track.firstChild.setAttribute("aria-hidden", "true");
  for (const [, label, name] of STAGES) {
    const stage = make("li", undefined, "stage");
    stage.append(icon(name), make("span", label));
    track.append(stage);
  }
  const lines = make("p", order.lines.map((line) => `${line.qty} x ${line.name}`).join(", "));
  card.append(make("h2"), make("p", undefined, "when"), track, lines);
  card.append(make("p", `${order.restaurant_name}, ${rupees(order.total)}`));
  return card;
}

function drawStatus(panel, order) {
  const status = order.status.toLowerCase().replaceAll("_", " ");
  panel.querySelector("h2").textContent = `Order ${status}`;
  const left = order.minutes_left;
  panel.querySelector(".when").textContent = left && !over(order.status) ? `About ${left} minutes left` : "";
  const now = STAGES.findIndex(([name]) => name === order.status);
  const track = panel.querySelector(".track");
  track.hidden = now < 0; // cancelled
  track.dataset.step = now;
  track.querySelectorAll(".stage").forEach((stage, index) => {
    stage.classList.toggle("done", index <= now);
    stage.classList.toggle("now", index === now && !over(order.status));
    if (index === now) stage.setAttribute("aria-current", "step");
    else stage.removeAttribute("aria-current");
  });
}

let followed = null; // the open live stream, if any: see tracking.js

/** Orders move on by themselves, so look again now and then. The live stream follows only one of them. */
async function followOrder() {
  const live = orders.filter(({ status }) => !over(status)).length;
  if (!token || busy || document.hidden || live <= (followed ? 1 : 0)) return;
  const owner = token;
  try {
    const latest = await get("/api/orders");
    if (owner !== token || busy) return;
    setOrders(latest);
    drawOrder();
  } catch {
    // The next look may work.
  }
}
setInterval(followOrder, 15000);

function yesAndNo() {
  const [yes, no] = BUTTONS[question.kind];
  const id = question.id; // the question on screen now, not whichever comes next
  return [button(yes, () => send("yes", id), "main"), button(no, () => send("no", id))];
}

function drawAnswers() {
  const answers = $("answers");
  answers.replaceChildren();
  if (!question && !busy && !$("messages").querySelector(".user")) {
    for (const text of STARTERS) answers.append(arriving(button(text, () => send(text))));
  }
  if (!question || ORDER_QUESTIONS.includes(question.kind)) return;
  question.options.forEach((option, index) => {
    const choice = button(option.name, () => send(String(index + 1), question.id));
    choice.append(make("small", option.detail));
    answers.append(busy ? choice : arriving(choice));
  });
  if (BUTTONS[question.kind]) answers.append(...yesAndNo().map((choice) => (busy ? choice : arriving(choice))));
}

function draw() {
  drawTicket();
  drawOrder();
  drawAnswers();
  $("say").querySelector("button").disabled = busy;
  $("new-chat").disabled = $("sign-out").disabled = busy;
}

function addStep(name, data) {
  if (name === "tool_call") {
    const item = make("li");
    const who = data.by === "model" ? "AI model" : "Genie's rules";
    item.append(make("code", data.name), document.createTextNode(` by ${who}`));
    const given = Object.entries(data.arguments).map(([key, value]) => `${key}: ${value}`);
    if (given.length) item.append(make("div", given.join(", ")));
    $("steps").append(item);
    arrive(item);
    $("steps").scrollTop = $("steps").scrollHeight; // only this list, never the page
  } else if ($("steps").lastElementChild) {
    $("steps").lastElementChild.append(make("div", data.summary, data.ok ? "" : "refused"));
  }
  const steps = $("steps").children.length;
  $("trace-count").textContent = steps === 1 ? "1 step" : `${steps} steps`;
}

// --- Talking ---

async function* readEvents(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop();
    for (const block of blocks) {
      const fields = {};
      for (const line of block.split("\n")) {
        const colon = line.indexOf(": ");
        if (colon > 0) fields[line.slice(0, colon)] = line.slice(colon + 2);
      }
      if (fields.event) yield { name: fields.event, data: JSON.parse(fields.data) };
    }
  }
}

async function send(text, replyTo) {
  if (busy) return;
  busy = true;
  draw();
  addMessage("user", text);
  const answer = addMessage("genie busy", "");
  setBusyText(answer, "Looking");
  let finished = false;
  let started = false;
  let placed = false;
  try {
    const response = await api("POST", "/api/chat", { text, reply_to: replyTo || "none" });
    for await (const { name, data } of readEvents(response)) {
      if (name === "token") {
        if (!started) answer.replaceChildren();
        started = true;
        answer.classList.remove("busy");
        answer.append(make("span", data.text, "piece"));
        answer.scrollIntoView({ block: "nearest" });
      } else if (name === "tool_call" || name === "tool_result") {
        addStep(name, data);
      } else if (name === "cart_update") {
        cart = data;
        preview = null; // it was for the old cart
        drawTicket();
        drawOrder();
      } else if (name === "preview") {
        preview = data;
        drawTicket();
        drawOrder();
      } else if (data.state === "thinking") {
        setBusyText(answer, "Thinking about the best dish");
      } else if (data.state === "error") {
        throw new Error(data.message);
      } else if (data.state === "done") {
        finished = true;
        question = data.question;
        avoided = [...new Set([...allergens, ...noLimits(data.limits)])];
        if (data.stage !== "AWAITING_CONFIRMATION") preview = null;
      }
    }
    if (!finished) throw new Error("The connection was lost.");
    if (!started) answer.remove();
    const before = orders.length;
    setOrders(await get("/api/orders"));
    placed = orders.length > before;
  } catch (error) {
    answer.className = "failed";
    answer.textContent = `${error.message} Your cart is as shown.`;
    if (token) await load().catch(() => {});
  } finally {
    busy = false;
    draw();
    // The newest message first, and then what needs an answer. On a phone that is below the chat.
    const panel = preview ? $("ticket") : placed && $("order");
    for (const news of [$("messages").lastElementChild, $("answers").lastElementChild, panel]) {
      if (news) news.scrollIntoView({ block: "nearest" });
    }
  }
}

/** "yes" or "no" if the text is exactly what a button of the open question says, and else null. */
function typedButton(text, kind) {
  const plain = (words) => words.trim().toLowerCase().replace(/[.!]$/, "");
  const pressed = (BUTTONS[kind] || []).findIndex((label) => plain(label) === plain(text));
  return ["yes", "no"][pressed] || null;
}

// --- Starting ---

if (matchMedia("(min-width: 801px)").matches) $("trace").open = true; // there is room for it

async function load() {
  const [chat, newCart, allOrders, profile] = await Promise.all(
    ["/api/chat", "/api/cart", "/api/orders", "/api/profile"].map(get),
  );
  question = chat.question;
  preview = chat.preview;
  cart = newCart;
  setOrders(allOrders);
  allergens = profile.allergens.map((word) => word.replace("_", " "));
  avoided = [...new Set([...allergens, ...noLimits(chat.limits)])];
  const avoids = profile.allergens.map((word) => `no ${word.replace("_", " ")}`);
  const budget = profile.budget ? [`up to ${rupees(profile.budget)}`] : [];
  $("who").textContent = [profile.city, profile.diet, ...avoids, ...budget].join(", ");
  $("address-form").elements.address.value = profile.address;
  return chat;
}

async function open() {
  const chat = await load();
  $("messages").replaceChildren();
  $("steps").replaceChildren();
  $("trace-count").textContent = "";
  addMessage("genie", "What would you like to eat? I will show you the order before anything is placed.");
  for (const line of chat.history) addMessage(line.role, line.text);
  show(true);
  draw();
  $("text").focus();
}

function show(chatting) {
  $("loading").hidden = true;
  $("start").hidden = chatting;
  $("chat").hidden = $("who").hidden = $("menu").hidden = !chatting;
}

function signOut() {
  localStorage.removeItem(KEY);
  token = null;
  show(false);
}

$("start-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  const submit = event.target.querySelector(".main");
  $("start-error").textContent = "";
  submit.disabled = true;
  submit.textContent = "Setting the table";
  try {
    token = form.get("token").trim();
    if (!token) {
      const response = await fetch("/api/eval/token", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          city: form.get("city"),
          diet: form.get("diet"),
          allergens: form.getAll("allergens"),
          budget: form.get("budget") ? Number(form.get("budget")) : null,
        }),
      });
      if (!response.ok) throw new Error(await problem(response));
      token = (await response.json()).token;
    }
    await open();
    localStorage.setItem(KEY, token);
  } catch (error) {
    $("start-error").textContent = error.message;
  } finally {
    submit.disabled = false;
    submit.textContent = "Start ordering";
  }
});

$("say").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("text").value.trim();
  if (!text || busy) return;
  $("text").value = "";
  const pressed = question && typedButton(text, question.kind);
  send(pressed || text, question && question.id);
});

$("new-chat").addEventListener("click", async () => {
  try {
    await api("DELETE", "/api/chat"); // refused while Genie is still answering, and then the cart stays
    await api("DELETE", "/api/cart");
    await open();
  } catch (error) {
    addMessage("failed", error.message);
  }
});

$("sign-out").addEventListener("click", signOut);

$("address-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api("PATCH", "/api/profile", { address: event.target.elements.address.value });
    $("address-note").textContent = "Saved. Any open preview will be shown again before you order.";
  } catch (error) {
    $("address-note").textContent = error.message;
  }
});

if (token) {
  $("start").hidden = true; // no flash of the first page while the chat loads
  $("loading").hidden = false;
  open().catch(() => show(false));
}
