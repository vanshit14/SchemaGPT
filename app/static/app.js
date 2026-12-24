"use strict";

const byId = id => document.getElementById(id);
const composer = byId("composer");
const input = byId("question");
const recent = byId("recent");
const views = document.querySelectorAll(".views button");
let questions = [];
let original = "";
let exchanges = [];
let prompt = "";
let busy = false;

// Treat database values, model output and user text as plain text.
function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function startQuestion(text = "") {
  original = "";
  exchanges = [];
  prompt = "";
  byId("welcome").hidden = byId("examples").hidden = false;
  byId("conversation").hidden = byId("output").hidden = byId("error").hidden = true;
  composer.hidden = false;
  input.value = text;
  input.placeholder = "Ask a question about your data…";
  input.setAttribute("aria-label", "Database question");
  byId("run").firstElementChild.textContent = "Run query";
  input.focus();
}

byId("new-query").onclick = () => startQuestion();
for (const example of document.querySelectorAll(".examples-grid button")) {
  example.onclick = () => startQuestion(example.textContent.trim());
}
byId("history").onclick = () => {
  const list = byId("history-list");
  list.replaceChildren();
  if (!questions.length) list.append(element("p", "No questions yet."));
  for (const text of questions) {
    const button = element("button", text);
    button.onclick = () => {
      recent.close();
      startQuestion(text);
    };
    list.append(button);
  }
  recent.showModal();
};
byId("dismiss").onclick = () => recent.close();

function showView(id) {
  for (const button of views) {
    const panel = byId(button.getAttribute("aria-controls"));
    panel.hidden = panel.id !== id;
    button.setAttribute("aria-pressed", String(!panel.hidden));
  }
}
for (const button of views) {
  button.onclick = () => showView(button.getAttribute("aria-controls"));
}

function showResults({result, sql, query_plan}) {
  const table = document.querySelector("#results table");
  table.replaceChildren();
  const header = table.createTHead().insertRow();
  for (const name of result.columns) header.append(element("th", name));
  const body = table.createTBody();
  for (const values of result.rows) {
    const row = body.insertRow();
    for (const value of values) row.insertCell().textContent = value ?? "NULL";
  }
  const count = result.rows.length;
  byId("row-count").textContent = result.truncated ? `Showing the first ${count} rows. More rows matched.`
    : count ? `${count} row${count === 1 ? "" : "s"}` : "No matching rows.";
  byId("sql").textContent = sql;
  byId("plan").textContent = JSON.stringify(query_plan, null, 2);
  showView("results");
  byId("output").hidden = false;
}

function showAnswer(data) {
  byId("welcome").hidden = byId("examples").hidden = true;
  byId("conversation").hidden = false;
  byId("original").textContent = original;
  const history = byId("exchanges");
  history.replaceChildren();
  for (const item of exchanges) {
    history.append(element("p", item.clarification_question), element("strong", item.answer));
  }
  const tables = byId("tables");
  tables.replaceChildren("Retrieved tables");
  for (const name of data.retrieved_tables) tables.append(element("code", name));
  byId("interpretation").textContent = data.interpretation;
  byId("prompt").textContent = "";
  prompt = data.clarification_question;
  composer.hidden = true;
  if (data.status === "ready") {
    byId("status").textContent = "Query interpretation";
    showResults(data);
  } else if (data.status === "insufficient_schema") {
    byId("status").textContent = "Missing schema information";
  } else if (exchanges.length >= 5) {
    byId("status").textContent = "Clarification limit reached";
    byId("prompt").textContent = "Start a new query with all the details in one question.";
  } else {
    byId("status").textContent = "Clarification needed";
    byId("prompt").textContent = prompt;
    composer.hidden = false;
    input.value = "";
    input.placeholder = "Type your answer…";
    input.setAttribute("aria-label", prompt);
    byId("run").firstElementChild.textContent = "Continue";
    input.focus();
  }
}

input.onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    composer.requestSubmit();
  }
};

composer.onsubmit = async event => {
  event.preventDefault();
  const text = input.value.trim();
  if (busy || !text) return;
  // A follow-up sends the whole exchange. Commit it only after a successful reply.
  const payload = prompt ? {
    question: original,
    clarifications: [...exchanges, {clarification_question: prompt, answer: text}],
  } : {question: text};
  const buttonText = byId("run").firstElementChild;
  const previousLabel = buttonText.textContent;
  busy = input.readOnly = byId("run").disabled = true;
  byId("new-query").disabled = byId("history").disabled = true;
  byId("examples").hidden = byId("error").hidden = true;
  const started = performance.now();
  const elapsed = () => ((performance.now() - started) / 1000).toFixed(1) + " s";
  buttonText.textContent = "Running…";
  const timer = setInterval(() => { buttonText.textContent = "Running · " + elapsed(); }, 500);
  try {
    const response = await fetch(prompt ? "/clarify" : "/ask", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      const fallback = response.status === 422 ? "Check your question and clarification length."
        : "Query failed. Please try again.";
      throw new Error(typeof error.detail === "string" ? error.detail : fallback);
    }
    const data = await response.json();
    original = payload.question;
    exchanges = payload.clarifications ?? [];
    questions = [original, ...questions.filter(item => item !== original)].slice(0, 10);
    byId("elapsed").textContent = elapsed();
    showAnswer(data);
  } catch (error) {
    byId("error").textContent = error instanceof TypeError
      ? "Could not reach SchemaGPT. Check the local server and try again." : error.message;
    byId("error").hidden = false;
    byId("examples").hidden = Boolean(prompt);
    buttonText.textContent = previousLabel;
  } finally {
    clearInterval(timer);
    busy = input.readOnly = byId("run").disabled = false;
    byId("new-query").disabled = byId("history").disabled = false;
  }
};
