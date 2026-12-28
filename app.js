"use strict";

const menuViewport = document.getElementById("menu-viewport");
let menu = menuViewport.querySelector(".menu-page");
const menuTooltip = document.getElementById("menu-tooltip");
const confirmButton = document.getElementById("confirm-button");
const cancelButton = document.getElementById("cancel-button");
const startOverButton = document.getElementById("start-over-button");
const output = document.getElementById("output");
const folderPaths = document.getElementById("folder-paths");
const summaryTop = document.getElementById("run-summary-top");
const summaryBottom = document.getElementById("run-summary-bottom");
const promptText = document.getElementById("prompt-text");
const textForm = document.getElementById("text-form");
const textResponse = document.getElementById("text-response");
const tips = {
  "Remove Samples": "Scan Music\\IMPORT and Music\\COLLECTION together, then preview samples before moving them to Music\\SAMPLES.",
  "Process Music": "Dedupe Music\\IMPORT into Music\\COLLECTION: preview winners, then apply after confirmation.",
  "Dedupe Collection": "Keep the best copy in Music\\COLLECTION and move duplicate copies to Music\\DUPLICATES.",
  "High-Confidence Only": "Preview only high-confidence samples.",
  "High + Possible": "Preview high-confidence and possible samples.",
  "Move None": "Leave all files in IMPORT and COLLECTION and return to the main menu.",
  "Move Samples": "Move the previewed samples to Music\\SAMPLES, replacing files at matching paths.",
  "Cancel": "Go back without moving files.",
  "Quit": "Stop the application.",
  "Process": "Apply the previewed changes.",
  "Move Duplicates": "Move the previewed duplicate copies to Music\\DUPLICATES without deleting them.",
  "Acoustic Fingerprint Settings": "Enable or disable review-only acoustic matching and choose its minimum similarity.",
  "Toggle Fingerprint Review": "Turn local Chromaprint candidate detection on or off.",
  "Set Similarity Threshold": "Choose how similar acoustic fingerprints must be before a candidate is shown.",
  "Keep Both": "Leave both possible acoustic matches in their current locations.",
  "80% - broader review": "Show more possible matches; expect more candidates that need manual checking.",
  "90% - balanced": "Default candidate cutoff. Similarity is a review score, not proof of identity.",
  "95% - stricter review": "Show only stronger fingerprint similarities.",
  "98% - very strict": "Show only very strong fingerprint similarities.",
};

let offset = 0;
let currentPrompt = null;
let selected = null;
let busy = false;
let connectionMessage = "";
let outputLines = [{runs: []}];
let ansiColor = "";
let ansiBold = false;
let menuMode = "main";
let pendingNavigation = null;
let animating = false;
let answeredPromptId = null;
let renderedPromptId = null;
let connected = false;
let serverGeneration = null;

function clean(text) {
  return text.replace(/\x1b\[[0-?]*[ -/]*[@-~]/g, "").replace(/\r/g, "");
}

function displayPrompt(prompt) {
  return prompt.menu === "main" ? "Choose an option:" : clean(prompt.prompt);
}

function escapeHtml(text) {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function renderLine(line) {
  return line.runs.map(run => {
    const styles = [];
    if (run.color) styles.push(`color:${run.color}`);
    if (run.bold) styles.push("font-weight:bold");
    const text = escapeHtml(run.text);
    return styles.length ? `<span style="${styles.join(";")}">${text}</span>` : text;
  }).join("");
}

function showOutput() {
  const html = outputLines.map(renderLine).join("\n") + escapeHtml(connectionMessage);
  if (output.innerHTML === html) return;
  const atBottom = output.scrollHeight - output.scrollTop - output.clientHeight < 30;
  output.innerHTML = html;
  if (atBottom) output.scrollTop = output.scrollHeight;
}

function setAnsiStyle(sequence) {
  if (!sequence.endsWith("m")) return;
  const codes = sequence.slice(2, -1).split(";").map(Number);
  for (let index = 0; index < codes.length; index++) {
    const code = codes[index];
    if (code === 0) {
      ansiColor = "";
      ansiBold = false;
    } else if (code === 1) {
      ansiBold = true;
    } else if (code === 22) {
      ansiBold = false;
    } else if (code === 38 && codes[index + 1] === 5) {
      const palette = {
        180: "#d7af87", 208: "#ff7a00", 221: "#ffd400",
      };
      ansiColor = palette[codes[index + 2]] || "";
      index += 2;
    } else {
      const palette = {
        91: "#ff5252", 92: "#39ff14", 93: "#ffd400",
        96: "#00e5ff", 97: "#ffffff",
      };
      if (palette[code]) ansiColor = palette[code];
    }
  }
}

function appendOutput(text) {
  const parts = text.match(/\x1b\[[0-?]*[ -/]*[@-~]|[\s\S]/g) || [];
  for (const part of parts) {
    if (part.startsWith("\x1b[")) {
      setAnsiStyle(part);
      continue;
    }
    const char = part;
    const last = outputLines.length - 1;
    if (char === "\r") {
      outputLines[last] = {runs: []};
    } else if (char === "\n") {
      outputLines.push({runs: []});
    } else {
      const line = outputLines[last];
      const style = `${ansiColor}|${ansiBold}`;
      const run = line.runs[line.runs.length - 1];
      if (run && run.style === style) {
        run.text += char;
      } else {
        line.runs.push({style, color: ansiColor, bold: ansiBold, text: char});
      }
    }
  }
}

function updateFolders(folders) {
  if (!folders) return;
  for (const [name, path] of Object.entries(folders)) {
    const target = folderPaths.querySelector(`[data-folder="${name}"]`);
    if (target) target.textContent = path;
  }
  folderPaths.hidden = false;
}

function renderSummary(summary) {
  if (!summary || !Array.isArray(summary.items)) return;
  for (const panel of [summaryTop, summaryBottom]) {
    panel.replaceChildren();
    const title = document.createElement("div");
    title.className = "run-summary-title";
    title.textContent = summary.title || "Run summary";
    panel.append(title);
    for (const item of summary.items) {
      const row = document.createElement("div");
      row.className = `summary-${item.kind}`;
      row.textContent = `${item.label}: ${item.value}`;
      panel.append(row);
    }
    panel.hidden = false;
  }
}

function resetSessionDisplay() {
  offset = 0;
  currentPrompt = null;
  selected = null;
  answeredPromptId = null;
  renderedPromptId = null;
  pendingNavigation = null;
  outputLines = [{runs: []}];
  ansiColor = "";
  ansiBold = false;
  summaryTop.replaceChildren();
  summaryBottom.replaceChildren();
  summaryTop.hidden = true;
  summaryBottom.hidden = true;
  promptText.textContent = "";
  menu.replaceChildren();
  showOutput();
}

function updateControls() {
  confirmButton.disabled = true;
  cancelButton.disabled = !connected;
  startOverButton.disabled = !connected || busy || !currentPrompt || currentPrompt.menu !== "main";
  textForm.hidden = true;
  if (!currentPrompt || busy || animating) return;
  if (currentPrompt.choices === null) {
    textForm.hidden = false;
    return;
  }
  confirmButton.disabled = selected === null;
}

function showMenu(next, direction) {
  const previous = menu;
  menu = next;
  menuViewport.append(next);
  if (!direction || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    previous.remove();
    return;
  }
  animating = true;
  previous.inert = true;
  previous.setAttribute("aria-hidden", "true");
  next.inert = true;
  previous.classList.add(`exit-${direction}`);
  next.classList.add(`enter-${direction}`);
  let finished = false;
  const finish = () => {
    if (finished) return;
    finished = true;
    previous.remove();
    next.classList.remove(`enter-${direction}`);
    next.inert = false;
    animating = false;
    updateControls();
  };
  next.addEventListener("animationend", finish, {once: true});
  setTimeout(finish, 450);
}

function render() {
  menuTooltip.hidden = true;
  if (!currentPrompt || busy) {
    if (pendingNavigation) {
      menu.querySelectorAll("button").forEach(button => { button.disabled = true; });
    } else {
      menu.replaceChildren();
    }
    updateControls();
    return;
  }
  promptText.textContent = displayPrompt(currentPrompt);
  if (currentPrompt.menu) menuMode = currentPrompt.menu;
  const direction = pendingNavigation && pendingNavigation.to === currentPrompt.menu
    ? pendingNavigation.direction : null;
  pendingNavigation = null;
  const scrollTop = renderedPromptId === currentPrompt.id ? menu.scrollTop : 0;
  renderedPromptId = currentPrompt.id;
  const next = document.createElement("div");
  next.className = "menu-page";
  next.tabIndex = 0;
  next.setAttribute("aria-label", "Menu options");
  const choices = currentPrompt.choices;
  if (choices === null) {
    showMenu(next, direction);
    next.scrollTop = scrollTop;
    updateControls();
    return;
  }
  const confirmations = currentPrompt.confirmations;
  const cancel = choices.find(([value]) => value === "q");
  const directConfirm = confirmations.length === 1 && choices.length === 2 && cancel;
  if (directConfirm) selected = confirmations[0];
  choices.forEach(([value, label], index) => {
    if (value === "q" || (directConfirm && value === selected)) return;
    const wrapper = document.createElement("div");
    wrapper.className = "menu-item";
    wrapper.dataset.tip = tips[label] || `Select ${label} for review.`;
    const button = document.createElement("button");
    button.type = "button";
    button.className = `color-${index % 5}`;
    button.textContent = label.toUpperCase();
    button.setAttribute("aria-describedby", "menu-tooltip");
    button.setAttribute("aria-pressed", String(value === selected));
    button.addEventListener("click", () => {
      if (confirmations.includes(value)) {
        selected = value;
        promptText.textContent = `${displayPrompt(currentPrompt)}\nSelected: ${label}. ${tips[label] || ""}\nPress Confirm to continue.`;
        updateControls();
        menu.querySelectorAll("button").forEach(item => item.setAttribute("aria-pressed", String(item === button)));
      } else {
        answer(value);
      }
    });
    wrapper.append(button);
    next.append(wrapper);
  });
  showMenu(next, direction);
  next.scrollTop = scrollTop;
  updateControls();
}

async function answer(value) {
  if (!currentPrompt || busy) return;
  const id = currentPrompt.id;
  busy = true;
  render();
  try {
    const response = await fetch("answer", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({id, value}),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
    answeredPromptId = id;
    currentPrompt = null;
    selected = null;
    promptText.textContent = "";
    textResponse.value = "";
  } catch (error) {
    pendingNavigation = null;
    connectionMessage = `\nUnable to send response: ${error.message}\n`;
    showOutput();
  } finally {
    busy = false;
    render();
  }
}

confirmButton.addEventListener("click", () => {
  if (selected !== null) answer(selected);
});
startOverButton.addEventListener("click", async () => {
  if (startOverButton.disabled) return;
  busy = true;
  updateControls();
  promptText.textContent = "Starting a fresh session...";
  try {
    const response = await fetch("restart", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({}),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
    resetSessionDisplay();
  } catch (error) {
    connectionMessage = `\nUnable to start over: ${error.message}\n`;
    showOutput();
  } finally {
    busy = false;
    render();
    updateControls();
  }
});
cancelButton.addEventListener("click", async () => {
  if (!connected) return;
  if (!busy && currentPrompt && currentPrompt.choices === null) {
    answer("");
  } else if (!busy && currentPrompt && currentPrompt.choices.some(([value]) => value === "q")) {
    answer("q");
  } else if (!busy && currentPrompt && selected !== null) {
    selected = null;
    render();
  } else if (!busy && currentPrompt && currentPrompt.menu) {
    promptText.textContent = "No operation is running.";
  } else {
    try {
      const response = await fetch("cancel", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({}),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
      promptText.textContent = "Cancellation requested; waiting for a safe stopping point.";
    } catch (error) {
      connectionMessage = `\nUnable to cancel: ${error.message}\n`;
      showOutput();
    }
  }
});
textForm.addEventListener("submit", event => {
  event.preventDefault();
  answer(textResponse.value);
});

function showMenuTooltip(item) {
  if (!item || !item.dataset.tip) return;
  menuTooltip.textContent = `• ${item.dataset.tip}`;
  menuTooltip.hidden = false;
  const rect = item.getBoundingClientRect();
  const tip = menuTooltip.getBoundingClientRect();
  let left = rect.right + 8;
  let top = rect.top;
  if (left + tip.width > window.innerWidth - 8) {
    left = Math.max(8, Math.min(rect.left, window.innerWidth - tip.width - 8));
    top = rect.bottom + 8;
  }
  if (top + tip.height > window.innerHeight - 8) {
    top = Math.max(8, rect.top - tip.height - 8);
  }
  menuTooltip.style.left = `${left}px`;
  menuTooltip.style.top = `${top}px`;
}

menuViewport.addEventListener("pointerover", event => {
  showMenuTooltip(event.target.closest(".menu-item"));
});
menuViewport.addEventListener("pointerout", event => {
  const item = event.target.closest(".menu-item");
  if (item && !item.contains(event.relatedTarget)) menuTooltip.hidden = true;
});
menuViewport.addEventListener("focusin", event => {
  showMenuTooltip(event.target.closest(".menu-item"));
});
menuViewport.addEventListener("focusout", () => { menuTooltip.hidden = true; });
menuViewport.addEventListener("scroll", () => { menuTooltip.hidden = true; }, true);
window.addEventListener("scroll", () => { menuTooltip.hidden = true; }, true);
window.addEventListener("resize", () => { menuTooltip.hidden = true; });

async function poll() {
  try {
    const generation = serverGeneration === null ? "" : `&generation=${serverGeneration}`;
    const response = await fetch(`state?offset=${offset}${generation}`, {cache: "no-store"});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const state = await response.json();
    connected = !state.stopped;
    connectionMessage = "";
    if (serverGeneration !== null && serverGeneration !== state.generation) {
      resetSessionDisplay();
    }
    serverGeneration = state.generation;
    updateFolders(state.folders);
    if (state.summary) renderSummary(state.summary);
    if (state.output) appendOutput(state.output);
    offset = state.offset;
    showOutput();
    const nextPrompt = state.prompt?.id === answeredPromptId ? null : state.prompt;
    if (nextPrompt) answeredPromptId = null;
    if (!busy && (nextPrompt?.id || null) !== (currentPrompt?.id || null)) {
      currentPrompt = nextPrompt;
      selected = null;
      promptText.textContent = "";
      textResponse.value = currentPrompt?.choices === null ? currentPrompt.default || "" : "";
      render();
    }
    if (state.stopped) {
      updateControls();
      promptText.textContent = "The application has stopped. Restart the browser launcher to use it again.";
      return;
    }
  } catch (error) {
    connected = false;
    connectionMessage = `\nCannot connect to the local application: ${error.message}\n`;
    showOutput();
    currentPrompt = null;
    render();
  }
  setTimeout(poll, 500);
}

if (location.protocol === "http:") {
  poll();
}
