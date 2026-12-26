"use strict";
// Follows the latest live order. Loaded after app.js and uses its names: token, order, busy,
// followed, over, orderMoved and readEvents. Without this file, app.js asks every 15 seconds,
// as it does for any older order that is also on its way.

const RETRY = 15000; // milliseconds to wait after a stream has ended or failed
const SILENCE = 90000; // the minutes change every minute, so a longer silence is a dead connection
let nextTry = 0;

/** Whether this stream still belongs to the order on screen. */
function isCurrent(stream) {
  return (
    followed === stream &&
    !$("chat").hidden && // hidden after signing out, until the next user's order is loaded
    !document.hidden &&
    token === stream.token &&
    order !== null &&
    order.order_id === stream.id &&
    !over(order.status)
  );
}

/** Closes a stream that is not wanted any more, and opens one if there is an order to follow. */
function checkStream() {
  const now = Date.now();
  if (followed && now - followed.heard > SILENCE) {
    followed.stop.abort();
    followed = null;
    nextTry = now + RETRY; // app.js asks in the meantime
  }
  if (followed && !isCurrent(followed)) {
    followed.stop.abort();
    followed = null;
  }
  const wanted = !$("chat").hidden && !document.hidden && order && !over(order.status);
  if (wanted && !followed && now >= nextTry) followLive();
}

async function followLive() {
  // Set before the first wait, so there can never be two streams.
  const stream = { token, id: order.order_id, stop: new AbortController(), heard: Date.now() };
  followed = stream;
  try {
    // Not EventSource, which cannot send the token in a header.
    const response = await fetch(`/api/orders/${stream.id}/events`, {
      headers: { Authorization: `Bearer ${stream.token}` },
      signal: stream.stop.signal,
    });
    if (!response.ok) return;
    for await (const { data } of readEvents(response)) {
      stream.heard = Date.now();
      // While Genie answers, the chat owns the order, and loads it again when it is done.
      if (busy || !isCurrent(stream)) continue;
      orderMoved(data);
    }
  } catch {
    // Closed by us, or the connection was lost. app.js asks until the next stream is open.
  } finally {
    stream.stop.abort();
    if (followed === stream) {
      followed = null;
      nextTry = Date.now() + RETRY;
    }
  }
}

setInterval(checkStream, 1000);
document.addEventListener("visibilitychange", checkStream);
