// Connects the page to Cognito (auth.js) and the backend (api.js).
// Values from the backend are always written with textContent, never innerHTML.
import * as auth from "./auth.js";
import * as api from "./api.js";

const $ = (id) => document.getElementById(id);
const formatPrice = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format;
const dateFormat = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" });
const formatDate = (iso) => dateFormat.format(new Date(iso));

// ---------- Shared helpers ----------

// Confirmations disappear by themselves. Errors stay until the next action.
let noticeTimer;
function notify(message, isError = false) {
  clearTimeout(noticeTimer);
  if (message && !isError) noticeTimer = setTimeout(() => notify(""), 6000);
  $("notice").textContent = message;
  $("notice").classList.toggle("is-error", isError);
  $("notice").hidden = !message;
}

// Runs an action with its button disabled. Errors go to showError (the notice by default).
async function run(button, action, showError = (message) => notify(message, true)) {
  button.disabled = true;
  button.classList.add("is-busy");
  notify("");
  try {
    await action();
  } catch (error) {
    if (error instanceof api.SessionExpiredError) {
      await auth.signOut();
      document.querySelectorAll("dialog[open]").forEach((dialog) => dialog.close());
      showSignedOut();
      notify("Your session ended. Sign in again to continue.", true);
    } else {
      showError(error instanceof TypeError ? "Can't reach the server. Check your connection and try again." : error.message);
    }
  } finally {
    button.disabled = false;
    button.classList.remove("is-busy");
  }
}

function onSubmit(formId, handler, showError) {
  $(formId).addEventListener("submit", (event) => {
    event.preventDefault();
    run(event.submitter || event.target.querySelector("[type=submit]"), () => handler(event.target), showError);
  });
}

const onClick = (id, handler, showError) =>
  $(id).addEventListener("click", (event) => run(event.currentTarget, handler, showError));

const readOrderForm = (form) => ({
  customer_name: form.customer_name.value.trim(),
  product_description: form.product_description.value.trim(),
  price: Number(form.price.value),
});

// ---------- Screens ----------

function showAuthForm(name) {
  for (const form of ["signin", "signup", "confirm"]) $(`form-${form}`).hidden = form !== name;
  if (name !== "confirm") pending = null;
  notify("");
}

function showSignedOut() {
  $("app-view").hidden = true;
  $("auth-view").hidden = false;
  showAuthForm("signin");
  // Clear the previous business's data from the page.
  cachedOrders = [];
  clearFilters(false);
  $("orders-body").replaceChildren();
  $("orders-table").hidden = true;
  $("orders-empty").hidden = true;
  $("orders-no-match").hidden = true;
  $("summary").textContent = "Opening your order book";
  $("details-list").replaceChildren();
  $("report-result").replaceChildren();
  $("alerts-result").textContent = "";
  $("form-create").reset();
  $("form-find").reset();
  resetPhoto();
}

async function showSignedIn() {
  $("auth-view").hidden = true;
  $("app-view").hidden = false;
  $("account-email").textContent = auth.currentEmail();
  notify("");
  await loadOrders();
}

// ---------- Sign-up, sign-in, sign-out ----------

// The account waiting for its code. The password stays in memory only, to sign in right after confirming.
let pending = null;

function askForCode(email, password) {
  pending = { email, password };
  $("confirm-email").textContent = email;
  showAuthForm("confirm");
}

document.querySelectorAll("[data-show]").forEach((button) =>
  button.addEventListener("click", () => showAuthForm(button.dataset.show))
);

onSubmit("form-signup", async (form) => {
  const email = form.email.value.trim();
  const password = form.password.value;
  await auth.signUp(email, password);
  form.reset();
  askForCode(email, password);
});

onSubmit("form-confirm", async (form) => {
  const { email, password } = pending;
  await auth.confirmSignUp(email, form.code.value.trim());
  form.reset();
  showAuthForm("signin"); // where the user lands if the automatic sign-in below fails
  $("form-signin").email.value = email;
  await auth.signIn(email, password);
  $("form-signin").reset();
  await showSignedIn();
  notify("Email confirmed. Your order book is ready.");
});

onClick("btn-resend", async () => {
  await auth.resendCode(pending.email);
  notify(`New code sent to ${pending.email}.`);
});

onSubmit("form-signin", async (form) => {
  const email = form.email.value.trim();
  try {
    await auth.signIn(email, form.password.value);
  } catch (error) {
    if (error.code !== "UserNotConfirmedException") throw error;
    askForCode(email, form.password.value);
    form.reset();
    return;
  }
  form.reset();
  await showSignedIn();
});

onClick("btn-signout", async () => {
  await auth.signOut();
  showSignedOut();
});

// ---------- Orders ----------

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
let cachedOrders = [];

function clearFilters(rerender = true) {
  $("filter-query").value = "";
  $("filter-min-price").value = "";
  $("filter-max-price").value = "";
  if (rerender) renderOrders();
}

function filterOrders(orders) {
  const rawQuery = $("filter-query").value.trim().toLowerCase();
  const tokens = rawQuery ? rawQuery.split(/\s+/) : [];
  const rawMin = $("filter-min-price").value.trim();
  const rawMax = $("filter-max-price").value.trim();
  const minPrice = rawMin === "" ? null : Number(rawMin);
  const maxPrice = rawMax === "" ? null : Number(rawMax);
  const isFiltered = tokens.length > 0 || minPrice !== null || maxPrice !== null;

  const matched = isFiltered
    ? orders.filter((order) => {
        const price = Number(order.price);
        if (minPrice !== null && Number.isFinite(minPrice) && price < minPrice) return false;
        if (maxPrice !== null && Number.isFinite(maxPrice) && price > maxPrice) return false;
        if (tokens.length > 0) {
          const haystack = `${order.customer_name} ${order.product_description} ${order.order_id}`.toLowerCase();
          if (!tokens.every((token) => haystack.includes(token))) return false;
        }
        return true;
      })
    : orders;

  return { matched, isFiltered };
}

function renderOrders(highlightOrderId = null) {
  const { matched, isFiltered } = filterOrders(cachedOrders);
  $("orders-body").replaceChildren(...matched.map(orderRow));
  $("orders-table").hidden = matched.length === 0;
  $("orders-empty").hidden = cachedOrders.length > 0;
  $("orders-no-match").hidden = cachedOrders.length === 0 || matched.length > 0;
  $("btn-clear-filters").hidden = !isFiltered;

  const status = $("filter-status");
  if (isFiltered && cachedOrders.length > 0) {
    status.textContent = `Showing ${matched.length} of ${cachedOrders.length} ${cachedOrders.length === 1 ? "order" : "orders"}`;
    status.hidden = false;
  } else {
    status.textContent = "";
    status.hidden = true;
  }

  $("summary").textContent = cachedOrders.length
    ? `${cachedOrders.length} ${cachedOrders.length === 1 ? "order" : "orders"} in your book`
    : "Your book is ready for its first order";
  findRow(highlightOrderId)?.animate([{ backgroundColor: "#cdd6fb" }, { backgroundColor: "transparent" }], 1800);
}

// newOrderId: an order that was just created, to highlight in the list.
async function loadOrders(newOrderId = null) {
  let { orders } = await api.listOrders($("sort").value);
  if (newOrderId && !orders.some((order) => order.order_id === newOrderId)) {
    // The DynamoDB index behind the list updates a moment after the table, so ask once more.
    await pause(700);
    ({ orders } = await api.listOrders($("sort").value));
  }
  cachedOrders = orders;
  renderOrders(newOrderId);
}

for (const id of ["filter-query", "filter-min-price", "filter-max-price"]) {
  $(id).addEventListener("input", () => renderOrders());
}
$("btn-clear-filters").addEventListener("click", () => clearFilters(true));

const findRow = (orderId) => [...$("orders-body").rows].find((row) => row.dataset.orderId === orderId);

// A deleted order turns into the yellow copy and drops toward the "Deleted orders" section.
async function animateDeletion(orderId) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches || document.hidden) return;
  const row = findRow(orderId);
  if (!row) return;
  const yellow = "#ffd23f";
  row.animate(
    [
      { backgroundColor: "transparent" },
      { backgroundColor: yellow, offset: 0.35 },
      { backgroundColor: yellow, opacity: 1, transform: "none", offset: 0.55 },
      { backgroundColor: yellow, opacity: 0, transform: "translateY(3rem) rotate(1deg)" },
    ],
    { duration: 800, easing: "ease-in-out", fill: "forwards" }
  );
  await pause(800);
}

function orderRow(order) {
  const row = document.createElement("tr");
  row.dataset.orderId = order.order_id;
  const cell = (className, ...content) => {
    const td = document.createElement("td");
    td.className = className;
    td.append(...content);
    row.append(td);
  };
  const button = (text, className, handler) => {
    const element = document.createElement("button");
    element.type = "button";
    element.className = className;
    element.textContent = text;
    element.addEventListener("click", () => run(element, handler));
    return element;
  };

  const product = document.createElement("p");
  product.textContent = order.product_description;

  cell("order-name", button(order.customer_name, "link", () => showDetails(order.order_id)), product);
  cell("order-date", formatDate(order.creation_date));
  cell("num", formatPrice(order.price));
  cell(
    "row-actions",
    button("Details", "quiet", () => showDetails(order.order_id)),
    button("Edit", "quiet", async () => openEdit(order)),
    button("Delete", "quiet", async () => openDelete(order))
  );
  return row;
}

async function showDetails(orderId) {
  const { order } = await api.getOrder(orderId);
  const fields = {
    "Order ID": order.order_id,
    Customer: order.customer_name,
    Product: order.product_description,
    Price: formatPrice(order.price),
    Created: formatDate(order.creation_date),
    "Last changed": formatDate(order.last_modified_date),
  };
  $("details-list").replaceChildren(
    ...Object.entries(fields).flatMap(([name, value]) => {
      const dt = document.createElement("dt");
      const dd = document.createElement("dd");
      dt.textContent = name;
      dd.textContent = value;
      dd.dir = "auto";
      return [dt, dd];
    })
  );
  $("dialog-details").showModal();
}

onSubmit("form-create", async (form) => {
  const { order } = await api.createOrder(readOrderForm(form));
  form.reset();
  resetPhoto();
  clearFilters(false);
  await loadOrders(order.order_id);
  notify(`Order added for ${order.customer_name}.`);
});

onSubmit("form-find", async (form) => {
  await showDetails(form.order_id.value.trim());
});

$("sort").addEventListener("change", (event) => run(event.target, () => loadOrders()));

let selectedOrder = null;

function openEdit(order) {
  selectedOrder = order;
  const form = $("form-edit");
  form.customer_name.value = order.customer_name;
  form.product_description.value = order.product_description;
  form.price.value = order.price;
  $("edit-error").textContent = "";
  $("dialog-edit").showModal();
}

onSubmit(
  "form-edit",
  async (form) => {
    await api.updateOrder(selectedOrder.order_id, readOrderForm(form));
    $("dialog-edit").close();
    await loadOrders();
    notify("Changes saved.");
  },
  (message) => showDialogError("edit", message)
);

function openDelete(order) {
  selectedOrder = order;
  $("delete-summary").textContent = `${order.customer_name}: ${order.product_description}, ${formatPrice(order.price)}`;
  $("delete-error").textContent = "";
  $("dialog-delete").showModal();
}

onSubmit(
  "form-delete",
  async () => {
    await api.deleteOrder(selectedOrder.order_id);
    $("dialog-delete").close();
    await animateDeletion(selectedOrder.order_id);
    await loadOrders();
    notify("Order deleted.");
  },
  (message) => showDialogError("delete", message)
);

// The dialog may already be closed if the error came from reloading the list.
function showDialogError(name, message) {
  if ($(`dialog-${name}`).open) $(`${name}-error`).textContent = message;
  else notify(message, true);
}

document.querySelectorAll("[data-close]").forEach((button) =>
  button.addEventListener("click", () => button.closest("dialog").close())
);

// ---------- Deleted orders: alerts and PDF report ----------

const showAlertsResult = (message) => ($("alerts-result").textContent = message);

onClick("btn-subscribe", async () => {
  const { status, business_email: email } = await api.subscribe();
  showAlertsResult(
    status === "subscribed"
      ? `Alerts are on for ${email}.`
      : `Almost done. Open the email sent to ${email} and choose "Confirm subscription". Then choose "Turn on alerts" again to check that they're on.`
  );
}, showAlertsResult);

onClick("btn-unsubscribe", async () => {
  await api.unsubscribe();
  showAlertsResult("Alerts are off.");
}, showAlertsResult);

onClick("btn-report", async () => {
  const result = $("report-result");
  result.textContent = "Creating your report.";
  try {
    const report = await api.createDeletedOrdersReport();
    const link = document.createElement("a");
    link.href = report.download_url;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = "Download PDF report";
    const count = report.deleted_orders_count;
    const minutes = Math.round(report.expires_in_seconds / 60);
    result.replaceChildren(link, ` (${count} deleted ${count === 1 ? "order" : "orders"}, link works for ${minutes} minutes)`);
  } catch (error) {
    result.textContent = "";
    if (error.status !== 404) throw error;
    result.textContent = "No deleted orders to report.";
  }
}, (message) => ($("report-result").textContent = message));

// ---------- Extension: describe a product from a photo (Amazon Rekognition) ----------

const MAX_PHOTO_SIDE = 1600;
let photoRequest = 0; // lets us ignore the answer for a photo that was since replaced

// Shrinks the photo in the browser, so the request stays far below the 5 MB Rekognition limit.
async function photoToJpeg(file) {
  const bitmap = await createImageBitmap(file).catch(() => {
    throw new Error("This file can't be read as a photo. Try a JPG or PNG.");
  });
  const scale = Math.min(1, MAX_PHOTO_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/jpeg", 0.85);
}

function resetPhoto() {
  photoRequest += 1;
  $("photo-result").hidden = true;
  $("photo-frame").classList.remove("is-scanning");
  $("photo-preview").removeAttribute("src");
  $("photo-suggestions").replaceChildren();
}

function escapeRegExp(str) {
  return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function syncSuggestionButtons() {
  const value = $("form-create").product_description.value;
  $("photo-suggestions")
    .querySelectorAll("button.suggestion")
    .forEach((button) => {
      const phrase = button.dataset.suggestion || "";
      const pattern = new RegExp(`(^|\\s)${escapeRegExp(phrase)}($|\\s)`, "i");
      button.disabled = Boolean(phrase) && pattern.test(value);
    });
}

$("form-create").product_description.addEventListener("input", syncSuggestionButtons);

function suggestionButton(text, title) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "suggestion";
  button.textContent = text;
  button.title = title;
  button.dataset.suggestion = text;
  button.addEventListener("click", () => {
    const input = $("form-create").product_description;
    input.value = [input.value.trim(), text].filter(Boolean).join(" ");
    syncSuggestionButtons();
  });
  return button;
}

$("photo-input").addEventListener("change", (event) => {
  const file = event.target.files[0];
  resetPhoto();
  if (!file) return;
  const thisRequest = photoRequest;
  const isCurrent = () => thisRequest === photoRequest;

  run(event.target, async () => {
    const dataUrl = await photoToJpeg(file);
    if (!isCurrent()) return;
    $("photo-preview").src = dataUrl;
    $("photo-result").hidden = false;
    $("photo-status").textContent = "Reading the photo.";

    $("photo-frame").classList.add("is-scanning");
    const { labels, text_lines: lines } = await api
      .analyzePhoto(dataUrl.split(",")[1])
      .finally(() => isCurrent() && $("photo-frame").classList.remove("is-scanning"));
    if (!isCurrent()) return;
    $("photo-status").textContent =
      labels.length + lines.length ? "Tap the words that fit your product:" : "Nothing recognised. Try a clearer photo.";
    $("photo-suggestions").replaceChildren(
      ...lines.map((line) => suggestionButton(line, "Text found in the photo")),
      ...labels.map((label) => suggestionButton(label.name, `${Math.round(label.confidence)}% confidence`))
    );
    syncSuggestionButtons();
  }, (message) => {
    if (!isCurrent()) return;
    $("photo-result").hidden = false;
    $("photo-status").textContent = message;
  });
});

// ---------- Start ----------

if (auth.currentEmail()) run($("sort"), showSignedIn);
else showSignedOut();
