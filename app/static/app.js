"use strict";
// Draws what the server says. It decides nothing: every rule is checked on the server.
// All text goes in with textContent, so nothing from a menu can become part of the page's code.

const $ = (id) => document.getElementById(id);
const KEY = "twiggy-token";
const ORDER_QUESTIONS = ["place", "over_budget", "high_value"];
const BUTTONS = {
  place: ["Yes, place the order", "Not yet"],
  over_budget: ["Yes, go over my budget", "No, stop here"],
  high_value: ["Yes, I am sure", "No, stop here"],
  replace_cart: ["Yes, start a new cart", "Keep my cart"],
  cancel_order: ["Yes, cancel the order", "Keep the order"],
};

let token = localStorage.getItem(KEY);
let question = null; // what Genie is waiting for
let preview = null; // the ticket to confirm
let cart = null;
let order = null; // the latest order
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

// --- Drawing ---

function addMessage(role, text) {
  const item = make("li", text, role);
  $("messages").append(item);
  item.scrollIntoView({ block: "nearest" });
  return item;
}

function drawTicket() {
  const ticket = $("ticket");
  const source = preview || cart;
  ticket.replaceChildren();
  if (!source || !source.lines.length) {
    if (order) {
      const left = order.minutes_left ? `, about ${order.minutes_left} minutes left` : "";
      const status = order.status.toLowerCase().replaceAll("_", " ");
      ticket.append(make("h2", `Order ${status}`));
      ticket.append(make("p", `${order.restaurant_name}, ${rupees(order.total)}${left}`));
      drawLines(ticket, order);
    } else {
      ticket.append(make("h2", "Your order"));
      ticket.append(make("p", "Nothing here yet. Ask for a dish, a cuisine or a price."));
    }
    return;
  }

  ticket.append(make("h2", source.restaurant_name));
  drawLines(ticket, source);
  if (!preview) return;
  ticket.append(make("p", `To: ${preview.address}`));
  ticket.append(make("p", `About ${preview.eta_minutes} minutes`));
  for (const note of preview.notes) ticket.append(make("p", note, "note"));
  if (question && ORDER_QUESTIONS.includes(question.kind)) {
    if (question.kind !== "place") ticket.append(make("p", question.text, "note"));
    const actions = make("div", undefined, "actions");
    actions.append(...yesAndNo());
    ticket.append(actions);
  }
}

function drawLines(ticket, source) {
  const table = make("table");
  for (const line of source.lines) {
    const row = table.insertRow();
    row.append(make("td", `${line.qty} x`), make("td", line.name), make("td", rupees(line.line_total)));
  }
  const foot = table.createTFoot().insertRow();
  foot.append(make("td", ""), make("td", "Total"), make("td", rupees(source.total)));
  ticket.append(table);
}

function yesAndNo() {
  const [yes, no] = BUTTONS[question.kind];
  const id = question.id; // the question on screen now, not whichever comes next
  return [button(yes, () => send("yes", id), "main"), button(no, () => send("no", id))];
}

function drawAnswers() {
  const answers = $("answers");
  answers.replaceChildren();
  if (!question || ORDER_QUESTIONS.includes(question.kind)) return;
  question.options.forEach((option, index) => {
    const choice = button(option.name, () => send(String(index + 1), question.id));
    choice.append(make("small", option.detail));
    answers.append(choice);
  });
  if (BUTTONS[question.kind]) answers.append(...yesAndNo());
}

function draw() {
  drawTicket();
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
  } else if ($("steps").lastElementChild) {
    $("steps").lastElementChild.append(make("div", data.summary, data.ok ? "" : "refused"));
  }
  $("trace-count").textContent = `(${$("steps").children.length} steps)`;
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
  const answer = addMessage("genie busy", "Looking...");
  let finished = false;
  let started = false;
  try {
    const response = await api("POST", "/api/chat", { text, reply_to: replyTo || "none" });
    for await (const { name, data } of readEvents(response)) {
      if (name === "token") {
        if (!started) answer.textContent = "";
        started = true;
        answer.classList.remove("busy");
        answer.textContent += data.text;
        answer.scrollIntoView({ block: "nearest" });
      } else if (name === "tool_call" || name === "tool_result") {
        addStep(name, data);
      } else if (name === "cart_update") {
        cart = data;
        preview = null; // it was for the old cart
        drawTicket();
      } else if (name === "preview") {
        preview = data;
        drawTicket();
      } else if (data.state === "thinking") {
        answer.textContent = "Thinking...";
      } else if (data.state === "error") {
        throw new Error(data.message);
      } else if (data.state === "done") {
        finished = true;
        question = data.question;
        if (data.stage !== "AWAITING_CONFIRMATION") preview = null;
      }
    }
    if (!finished) throw new Error("The connection was lost.");
    if (!started) answer.remove();
    order = (await get("/api/orders"))[0] || null;
  } catch (error) {
    answer.className = "failed";
    answer.textContent = `${error.message} Your cart is as shown.`;
    if (token) await load().catch(() => {});
  } finally {
    busy = false;
    draw();
  }
}

// --- Starting ---

async function load() {
  const [chat, newCart, orders, profile] = await Promise.all(
    ["/api/chat", "/api/cart", "/api/orders", "/api/profile"].map(get),
  );
  question = chat.question;
  preview = chat.preview;
  cart = newCart;
  order = orders[0] || null;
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
  $("start-error").textContent = "";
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
  }
});

$("say").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("text").value.trim();
  if (!text || busy) return;
  $("text").value = "";
  send(text, question && question.id);
});

$("new-chat").addEventListener("click", async () => {
  try {
    await api("DELETE", "/api/chat");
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

if (token) open().catch(() => show(false));
