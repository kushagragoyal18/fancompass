/**
 * FanCompass frontend.
 *
 * Plain JavaScript, no dependencies. All dynamic content is inserted with
 * textContent (never innerHTML) so assistant/user text can't inject markup.
 */
"use strict";

const els = {
  stadiumSelect: document.getElementById("stadium-select"),
  aiBadge: document.getElementById("ai-badge"),
  chatLog: document.getElementById("chat-log"),
  chatForm: document.getElementById("chat-form"),
  chatInput: document.getElementById("chat-input"),
  sendBtn: document.getElementById("send-btn"),
  gateList: document.getElementById("gate-list"),
  transportList: document.getElementById("transport-list"),
};

/** Conversation history sent to the backend (bounded to the last 10 turns). */
const history = [];
const MAX_HISTORY = 10;

async function fetchJSON(url, options) {
  const res = await fetch(url, options);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${res.status})`);
  }
  return res.json();
}

function addMessage(text, role, sourceNote) {
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  const p = document.createElement("p");
  p.textContent = text;
  div.appendChild(p);
  if (sourceNote) {
    const note = document.createElement("span");
    note.className = "source-note";
    note.textContent = sourceNote;
    div.appendChild(note);
  }
  els.chatLog.appendChild(div);
  els.chatLog.scrollTop = els.chatLog.scrollHeight;
  return div;
}

async function sendMessage(message) {
  addMessage(message, "user");
  els.sendBtn.disabled = true;
  const pending = addMessage("Thinking…", "assistant");
  try {
    const data = await fetchJSON("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message,
        stadium_id: els.stadiumSelect.value,
        history: history.slice(-MAX_HISTORY),
      }),
    });
    pending.remove();
    addMessage(
      data.reply,
      "assistant",
      data.source === "fallback" ? "offline mode (rule-based answer)" : null
    );
    history.push({ role: "user", content: message });
    history.push({ role: "assistant", content: data.reply });
  } catch (err) {
    pending.remove();
    addMessage(err.message, "error");
  } finally {
    els.sendBtn.disabled = false;
    els.chatInput.focus();
  }
}

// ------------------------------------------------------------ live panel

function levelSpan(level) {
  const span = document.createElement("span");
  span.className = `level ${level}`;
  span.textContent = level.replace("_", " ");
  return span;
}

async function refreshLivePanel() {
  const id = els.stadiumSelect.value;
  if (!id) return;
  try {
    const [gates, transport] = await Promise.all([
      fetchJSON(`/api/stadiums/${id}/gates`),
      fetchJSON(`/api/stadiums/${id}/transport`),
    ]);
    els.gateList.replaceChildren(
      ...gates.gates.map((g) => {
        const li = document.createElement("li");
        const name = document.createElement("span");
        name.textContent = `${g.name} · ~${g.estimated_wait_minutes} min`;
        li.append(name, levelSpan(g.congestion));
        return li;
      })
    );
    els.transportList.replaceChildren(
      ...transport.map((t) => {
        const li = document.createElement("li");
        const name = document.createElement("span");
        name.textContent = t.name;
        const status = document.createElement("span");
        status.className = `level ${t.crowding === "busy" ? "high" : "low"}`;
        status.textContent = t.delay_minutes ? `+${t.delay_minutes} min` : t.crowding;
        li.append(name, status);
        return li;
      })
    );
  } catch {
    /* transient refresh errors are non-fatal; next tick retries */
  }
}

// ------------------------------------------------------------ bootstrap

async function init() {
  try {
    const [stadiums, health] = await Promise.all([
      fetchJSON("/api/stadiums"),
      fetchJSON("/api/health"),
    ]);
    els.stadiumSelect.replaceChildren(
      ...stadiums.map((s) => {
        const opt = document.createElement("option");
        opt.value = s.id;
        opt.textContent = `${s.name} — ${s.city}`;
        return opt;
      })
    );
    els.aiBadge.textContent = health.ai_enabled ? "AI: Claude" : "AI: offline mode";
    els.aiBadge.classList.toggle("ai", health.ai_enabled);
    await refreshLivePanel();
  } catch (err) {
    addMessage(`Could not load stadium data: ${err.message}`, "error");
  }
}

els.chatForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const message = els.chatInput.value.trim();
  if (!message) return;
  els.chatInput.value = "";
  sendMessage(message);
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => sendMessage(chip.dataset.q));
});

els.stadiumSelect.addEventListener("change", () => {
  history.length = 0; // stadium changed — prior context no longer applies
  refreshLivePanel();
});

setInterval(refreshLivePanel, 30000);
init();
