"use strict";
const $ = id => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids);
  return node;
};
const PREVIEW_MS = 2000, GLYPH = { down: "\uE70D" };
let api, cfg, screensNow = [], apps = [], installed = new Set(), busy = false;

/* ---------- desk: monitors in their real arrangement ---------- */

// Fit the monitors into a box. Pure, so it can be tested without a page.
function arrange(list, width, height) {
  if (!list.length) return [];
  const GAP = 16, LABEL = 32, EDGE = 6;
  const left = Math.min(...list.map(s => s.left)), top = Math.min(...list.map(s => s.top));
  const spanX = Math.max(...list.map(s => s.left + s.width)) - left;
  const spanY = Math.max(...list.map(s => s.top + s.height)) - top;
  // How many monitors sit fully before this one, sideways or above.
  const depth = (s, start, size, cross, crossSize) => {
    const before = list.filter(o => o !== s && o[start] + o[size] <= s[start] &&
      o[cross] < s[cross] + s[crossSize] && s[cross] < o[cross] + o[crossSize]);
    return before.length ? 1 + Math.max(...before.map(o => depth(o, start, size, cross, crossSize))) : 0;
  };
  const cols = list.map(s => depth(s, "left", "width", "top", "height"));
  const rows = list.map(s => depth(s, "top", "height", "left", "width"));
  const maxCol = Math.max(...cols), maxRow = Math.max(...rows);
  const scale = Math.max(0.01, Math.min(
    (width - EDGE * 2 - GAP * maxCol) / spanX,
    (height - EDGE * 2 - LABEL - (LABEL + GAP) * maxRow) / spanY));
  const usedW = spanX * scale + GAP * maxCol;
  const usedH = spanY * scale + LABEL + (LABEL + GAP) * maxRow;
  const x0 = (width - usedW) / 2, y0 = Math.max(EDGE, (height - usedH) / 2);
  return list.map((s, i) => ({
    x: Math.round(x0 + (s.left - left) * scale + GAP * cols[i]),
    y: Math.round(y0 + (s.top - top) * scale + (LABEL + GAP) * rows[i]),
    w: Math.round(s.width * scale), h: Math.round(s.height * scale),
  }));
}

const skipped = id => cfg.skipped_screens.includes(id);

function drawDesk() {
  const desk = $("desk"), same = desk.children.length === screensNow.length &&
    screensNow.every((s, i) => desk.children[i].dataset.id === s.id);
  if (!same) desk.replaceChildren(...screensNow.map(s => {
    const img = el("img", { alt: "", draggable: false });
    img.style.visibility = "hidden";
    const tile = el("button", { className: "screen" }, el("span", { className: "shot" }, img), el("span", { className: "name" }));
    tile.dataset.id = s.id;
    tile.onclick = () => toggleScreen(s.id);
    return tile;
  }));
  arrange(screensNow, desk.clientWidth, desk.clientHeight).forEach((b, i) => {
    const s = screensNow[i], tile = desk.children[i], on = !skipped(s.id);
    Object.assign(tile.style, { left: b.x + "px", top: b.y + "px", width: b.w + "px" });
    tile.firstChild.style.height = b.h + "px";
    tile.setAttribute("aria-pressed", on);
    tile.title = on ? "Click to skip this screen" : "Click to include this screen";
    const detail = !on ? "skipped" : b.w > 170 ? `${s.width} × ${s.height}${s.primary ? ", main" : ""}` : "";
    tile.lastChild.replaceChildren(`Screen ${s.number} `, el("small", { textContent: detail }));
  });
  drawCapture();
}

function toggleScreen(id) {
  const list = skipped(id) ? cfg.skipped_screens.filter(x => x !== id) : [...cfg.skipped_screens, id];
  save("skipped_screens", list);
  drawDesk();
}

function drawCapture() {
  const n = screensNow.filter(s => !skipped(s.id)).length;
  $("captureText").textContent = n === 0 ? "No screens" : n === 1 ? "Capture 1 screen" : `Capture ${n} screens`;
}

async function refreshPreviews() {
  if (!document.hidden && !busy) {
    try {
      const list = await api.previews();
      screensNow = list.map(p => p.screen);
      drawDesk();
      list.forEach((p, i) => {
        const img = $("desk").children[i].querySelector("img");
        img.src = p.url;
        img.style.visibility = "";
      });
    } catch (e) { console.error(e); }
  }
  setTimeout(refreshPreviews, PREVIEW_MS);
}

/* ---------- settings ---------- */

function save(name, value) {
  cfg[name] = value;
  return api.set(name, value);
}

/* ---------- prompts ---------- */

const activePrompt = () => cfg.prompts.find(p => p.id === cfg.active_prompt);

function drawChips() {
  const chips = $("chips"), active = activePrompt();
  chips.replaceChildren(...cfg.prompts.map(p => {
    const on = p === active, chip = el("div", { className: "chip" + (on ? " on" : "") });
    const main = el("button", { textContent: p.name, onclick: () => pickPrompt(p) });
    main.setAttribute("aria-pressed", on);
    chip.append(main);
    if (on) {
      const more = el("button", { className: "more", textContent: GLYPH.down });
      more.setAttribute("aria-label", `Options for ${p.name}`);
      more.onclick = () => openMenu(more, [
        { text: "Rename", run: () => namePrompt(p) },
        { text: "Delete", run: () => removePrompt(p) },
      ]);
      chip.append(more);
    }
    return chip;
  }));
  const text = $("prompt").value.trim(), slot = [];
  if (active && text && text !== active.text.trim())
    slot.push(chipButton("Save changes", async () => take(await api.save_prompt(active.id, active.name, text))));
  if (text && !cfg.prompts.some(p => p.text.trim() === text))
    slot.push(chipButton("Save as new", () => namePrompt(null)));
  $("saveSlot").replaceChildren(...slot);
  fadeChips();
}

// Fade the row only on the side that has more prompts.
function fadeChips() {
  const c = $("chips"), more = c.scrollWidth - c.clientWidth;
  c.style.setProperty("--l", c.scrollLeft > 4 ? "28px" : "0px");
  c.style.setProperty("--r", more - c.scrollLeft > 4 ? "28px" : "0px");
}

const chipButton = (text, run) =>
  el("div", { className: "chip save" }, el("button", { textContent: text, onclick: run }));

function take(result) {
  cfg.prompts = result.prompts;
  cfg.active_prompt = result.active;
  drawChips();
}

function pickPrompt(p) {
  $("prompt").value = p.text;
  save("active_prompt", p.id);
  save("prompt_text", p.text);
  drawChips();
  document.querySelector(".chip.on").scrollIntoView({ inline: "nearest", block: "nearest" });
}

function namePrompt(p) {
  const text = p ? p.text : $("prompt").value.trim();
  const input = el("input", { value: p ? p.name : "", placeholder: "Name this prompt", maxLength: 40 });
  input.setAttribute("aria-label", "Prompt name");
  let done = false;
  const finish = async keep => {
    if (done) return;
    done = true;
    if (keep && input.value.trim()) take(await api.save_prompt(p ? p.id : null, input.value, text));
    else drawChips();
  };
  input.onkeydown = e => {
    if (e.key === "Enter") finish(true);
    if (e.key === "Escape") { e.stopPropagation(); finish(false); }
  };
  input.onblur = () => finish(true);
  if (p) document.querySelector(".chip.on").replaceWith(input);
  else $("saveSlot").replaceChildren(input);
  input.focus();
  input.select();
  input.scrollIntoView({ inline: "nearest", block: "nearest" });
}

async function removePrompt(p) {
  const index = cfg.prompts.indexOf(p);
  cfg.prompts = await api.delete_prompt(p.id);
  cfg.active_prompt = null;
  drawChips();
  setStatus("ok", `Deleted ${p.name}.`, { text: "Undo", run: async () => {
    cfg.prompts = await api.put_back_prompt(p, index);
    pickPrompt(cfg.prompts[index]);
    setIdle();
  } });
}

let promptTimer;
const flushPrompt = () => {
  clearTimeout(promptTimer);
  return $("prompt").value === cfg.prompt_text ? null : save("prompt_text", $("prompt").value);
};

/* ---------- status ---------- */

function setStatus(kind, text, action) {
  $("status").className = kind;
  $("statusText").textContent = text;
  $("statusAction").replaceChildren();
  if (action) $("statusAction").append(el("button", { textContent: action.text, onclick: action.run }));
}

function setIdle() {
  const off = !hotkeys.capture;
  setStatus(off ? "error" : "idle", off
    ? `${cfg.hotkey} is taken by another app.`
    : `Ready. ${cfg.hotkey} works from any app.`,
    off && { text: "Change shortcut", run: openSettings });
}

/* ---------- target ---------- */

function targetName(id) {
  return id === "api" ? "Answer here" : apps.find(a => a.id === id)?.name || "Choose";
}

function drawTarget() {
  $("targetBtn").textContent = targetName(cfg.target);
  document.body.classList.toggle("api", cfg.target === "api");
}

function chooseTarget() {
  openMenu($("targetBtn"), [
    ...apps.map(a => ({ text: a.name, checked: cfg.target === a.id, off: !installed.has(a.id) && "Not installed",
      run: () => { save("target", a.id); drawTarget(); } })),
    { text: "Answer here", checked: cfg.target === "api", hint: cfg.target === "api" ? "" : "Your API key", run: () => {
      save("target", "api"); drawTarget();
      if (!hasKey) openSettings("apiKey");
    } },
  ], true);
}

/* ---------- menu ---------- */

let menuOwner;
function openMenu(owner, items, radio) {
  const menu = $("menu"), again = menuOwner === owner;
  closeMenu();
  if (again) return;
  menuOwner = owner;
  menu.replaceChildren(...items.map(it => {
    const b = el("button", { textContent: it.text });
    b.setAttribute("role", radio ? "menuitemradio" : "menuitem");
    if (radio) b.setAttribute("aria-checked", !!it.checked);
    if (it.off || it.hint) b.append(el("small", { textContent: it.off || it.hint }));
    if (it.off) b.setAttribute("aria-disabled", "true");
    b.onclick = () => { if (!it.off) { closeMenu(); it.run(); } };
    return b;
  }));
  menu.hidden = false;
  const r = owner.getBoundingClientRect(), h = menu.offsetHeight;
  menu.style.left = Math.max(8, Math.min(r.left, innerWidth - menu.offsetWidth - 8)) + "px";
  menu.style.top = (r.top - h - 6 > 8 ? r.top - h - 6 : r.bottom + 6) + "px";
  owner.setAttribute("aria-expanded", "true");
  menu.firstChild.focus({ focusVisible: false });
}
function closeMenu(refocus) {
  if (!menuOwner) return;
  $("menu").hidden = true;
  menuOwner.setAttribute("aria-expanded", "false");
  if (refocus) menuOwner.focus();
  menuOwner = null;
}
$("menu").onkeydown = e => {
  const list = [...$("menu").children], i = list.indexOf(document.activeElement);
  if (e.key === "ArrowDown") list[(i + 1) % list.length].focus();
  else if (e.key === "ArrowUp") list[(i - 1 + list.length) % list.length].focus();
  else return;
  e.preventDefault();
};
addEventListener("mousedown", e => {
  if (menuOwner && !$("menu").contains(e.target) && !menuOwner.contains(e.target)) closeMenu();
});
addEventListener("blur", () => closeMenu());

/* ---------- settings panel ---------- */

let hasKey = false, hotkeys = {}, returnFocus;
function openSettings(focusId) {
  returnFocus = document.activeElement;
  $("settings").inert = false;
  $("app").inert = true;
  $("settings").classList.add("open");
  $("scrim").classList.add("open");
  $(typeof focusId === "string" ? focusId : "closeSettings").focus({ focusVisible: typeof focusId === "string" });
  if (hasKey) api.models().then(drawModels);
}
function closeSettings() {
  if (listening) stopListening();
  $("app").inert = false;
  $("settings").classList.remove("open");
  $("scrim").classList.remove("open");
  $("settings").inert = true;
  returnFocus?.focus({ focusVisible: false });
}

function drawModels(list) {
  const all = [...new Set([cfg.api_model, ...(list && list.length ? list : suggested)])];
  $("api_model").replaceChildren(...all.map(m => el("option", { value: m, textContent: m })));
  $("api_model").value = cfg.api_model;
}
let suggested = [];

function drawKey() {
  $("keyForm").hidden = hasKey;
  $("keySaved").hidden = !hasKey;
}

$("keyForm").onsubmit = async e => {
  e.preventDefault();
  const note = $("keyNote");
  note.className = "note";
  note.textContent = "Checking the key with OpenAI";
  const r = await api.save_key($("apiKey").value);
  note.textContent = r.ok ? "" : r.error;
  note.classList.toggle("bad", !r.ok);
  if (!r.ok) return;
  $("apiKey").value = "";
  hasKey = true;
  cfg.api_model = r.model;
  drawKey();
  drawModels(r.models);
};
$("forgetKey").onclick = async () => { await api.forget_key(); hasKey = false; drawKey(); };

let listening = null;
function drawHotkeys() {
  document.querySelectorAll("[data-hotkey]").forEach(b => {
    b.classList.remove("listening");
    b.textContent = cfg[b.dataset.hotkey === "area" ? "area_hotkey" : "hotkey"];
  });
  $("captureKey").textContent = cfg.hotkey.replaceAll("+", " ");
  $("areaBtn").title = `Capture part of the screen (${cfg.area_hotkey})`;
}
function hotkeyNote(text, bad) {
  $("hotkeyNote").textContent = text;
  $("hotkeyNote").classList.toggle("bad", !!bad);
}
async function stopListening() {
  listening = null;
  drawHotkeys();
  hotkeyNote("Click a shortcut, then press the new keys.");
  await api.record_hotkey(false);
}
document.querySelectorAll("[data-hotkey]").forEach(b => {
  b.onclick = async () => {
    if (listening) return stopListening();
    listening = b.dataset.hotkey;
    b.classList.add("listening");
    b.textContent = "Press keys";
    hotkeyNote("Esc keeps the current shortcut. If nothing happens, another app is using those keys.");
    await api.record_hotkey(true);
  };
  b.onblur = () => { if (listening === b.dataset.hotkey) stopListening(); };
});
function keyName(e) {
  if (/^Key[A-Z]$/.test(e.code)) return e.code[3];
  if (/^Digit\d$/.test(e.code)) return e.code[5];
  if (/^F\d+$/.test(e.code)) return e.code;
  return { PrintScreen: "PrintScreen", Pause: "Pause", Insert: "Insert", Home: "Home", End: "End",
    Space: "Space" }[e.code] || "";
}
async function recordKey(e) {
  e.preventDefault();
  e.stopPropagation();
  if (e.key === "Escape") return stopListening();
  if (["Control", "Alt", "Shift", "Meta", "AltGraph"].includes(e.key) || e.repeat) return;
  const key = keyName(e);
  if (!key) return hotkeyNote("Use a letter, a number or an F key.", true);
  const text = [e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.metaKey && "Win", key]
    .filter(Boolean).join("+");
  const which = listening;
  listening = null;
  const r = await api.set_hotkey(which, text);
  if (r.ok) {
    cfg[which === "area" ? "area_hotkey" : "hotkey"] = text;
    hotkeys[which] = true;
    if (!busy) setIdle();
  }
  drawHotkeys();
  hotkeyNote(r.ok ? `${text} is ready.` : r.error, !r.ok);
}

/* ---------- answers ---------- */

const esc = s => s.replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const inline = s => esc(s)
  .split(/(`[^`]+`)/).map(part => part[0] === "`" && part.length > 1
    ? `<code>${part.slice(1, -1)}</code>`
    : part.replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>"))
  .join("");

// Enough Markdown for chat answers. Everything is escaped before tags are added.
function markdown(text) {
  const lines = text.replace(/\r/g, "").split("\n"), out = [];
  const cells = l => l.trim().replace(/^\||\|$/g, "").split("|").map(c => inline(c.trim()));
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    let m;
    if (/^\s*```/.test(line)) {
      const code = [];
      for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) code.push(lines[i]);
      i++;
      out.push(`<pre><code>${esc(code.join("\n"))}</code></pre>`);
    } else if ((m = line.match(/^#{1,6}\s+(.*)/))) {
      out.push(`<h4>${inline(m[1])}</h4>`); i++;
    } else if (/^\s*([-*•]|\d+[.)])\s+/.test(line)) {
      const ordered = /^\s*\d/.test(line), items = [], start = parseInt(line.trim(), 10);
      const re = ordered ? /^\s*\d+[.)]\s+(.*)/ : /^\s*[-*•]\s+(.*)/;
      while (i < lines.length && (m = lines[i].match(re))) { items.push(`<li>${inline(m[1])}</li>`); i++; }
      out.push(ordered ? `<ol start="${start}">${items.join("")}</ol>` : `<ul>${items.join("")}</ul>`);
    } else if (line.includes("|") && /^\s*\|?[\s:|-]*-[\s:|-]*\|[\s:|-]*$/.test(lines[i + 1] || "")) {
      const head = cells(line).map(c => `<th>${c}</th>`).join(""), rows = [];
      for (i += 2; i < lines.length && lines[i].includes("|"); i++)
        rows.push(`<tr>${cells(lines[i]).map(c => `<td>${c}</td>`).join("")}</tr>`);
      out.push(`<table><tr>${head}</tr>${rows.join("")}</table>`);
    } else if (!line.trim() || /^\s*(---+|\*\*\*+)\s*$/.test(line)) {
      i++;
    } else {
      const para = [line];
      for (i++; i < lines.length && lines[i].trim() && !/^\s*(```|#{1,6}\s|[-*•]\s|\d+[.)]\s)/.test(lines[i]) &&
        !(lines[i].includes("|") && (lines[i + 1] || "").includes("-|")); i++) para.push(lines[i]);
      out.push(`<p>${para.map(inline).join("<br>")}</p>`);
    }
  }
  return out.join("");
}

let reply = null, replyText = "", drawQueued = false;
function openAnswer(on) {
  $("answer").classList.toggle("open", on);
  $("answer").inert = !on;
  $("showAnswer").hidden = on || !$("thread").firstChild;
}
function paintReply() {
  drawQueued = false;
  if (!reply) return;
  const t = $("thread"), atEnd = t.scrollHeight - t.scrollTop - t.clientHeight < 40;
  reply.innerHTML = markdown(replyText);
  if (atEnd) t.scrollTop = t.scrollHeight;
}
function asking(on) {
  $("followBtn").textContent = on ? "\uE71A" : "\uE74A";
  $("followBtn").setAttribute("aria-label", on ? "Stop" : "Ask");
  $("followBtn").title = on ? "Stop" : "Ask";
}
let streaming = false;
const events = {
  status: e => setStatus(e.kind, e.text),
  busy: e => { busy = e.on; document.body.classList.toggle("busy", busy); },
  shutter: e => document.querySelectorAll(".screen").forEach(s => {
    if (!e.ids.includes(s.dataset.id)) return;
    s.classList.remove("shutter");
    void s.offsetWidth;
    s.classList.add("shutter");
  }),
  need_key: () => openSettings("apiKey"),
  question: e => {
    if (e.first) $("thread").replaceChildren();
    const pics = e.pictures ? ` (${e.pictures} ${e.pictures === 1 ? "picture" : "pictures"})` : "";
    reply = el("div", { className: "reply live" });
    replyText = "";
    $("thread").append(el("div", { className: "ask", textContent: e.text + pics }), reply);
    $("thread").scrollTop = $("thread").scrollHeight;
    streaming = true;
    asking(true);
    openAnswer(true);
  },
  answer: e => {
    replyText += e.piece;
    if (!drawQueued) { drawQueued = true; setTimeout(paintReply, 40); }
  },
  answer_end: e => {
    paintReply();
    reply?.classList.remove("live");
    if (e.error) reply?.append(el("p", { className: "fail", textContent: e.error }));
    streaming = false;
    asking(false);
  },
};
window.stc = { on: e => events[e.type]?.(e), arrange, markdown };

function sizeFollow() {
  const t = $("followText");
  t.style.height = "32px";
  t.style.height = Math.min(110, t.scrollHeight) + "px";
}
$("followText").oninput = sizeFollow;
$("followText").onkeydown = e => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("follow").requestSubmit(); }
};
$("follow").onsubmit = e => {
  e.preventDefault();
  if (streaming) return api.stop_answer();
  const text = $("followText").value.trim();
  if (!text || busy) return;
  $("followText").value = "";
  sizeFollow();
  api.follow_up(text);
};
$("copyBtn").onclick = async () => {
  if (!replyText) return;
  await api.copy_text(replyText);
  $("copyBtn").textContent = "\uE73E";
  setTimeout(() => { $("copyBtn").textContent = "\uE8C8"; }, 1400);
};
$("showAnswer").onclick = () => openAnswer(true);
$("closeAnswer").onclick = () => { if (streaming) api.stop_answer(); openAnswer(false); };

/* ---------- wiring ---------- */

const capture = async area => {
  if (busy) return;
  await flushPrompt();
  area ? api.capture_area() : api.capture();
};
$("captureBtn").onclick = () => capture(false);
$("areaBtn").onclick = () => capture(true);
$("targetBtn").onclick = chooseTarget;
$("settingsBtn").onclick = openSettings;
$("closeSettings").onclick = $("scrim").onclick = closeSettings;
$("openPictures").onclick = () => api.open_pictures();
$("prompt").oninput = () => {
  clearTimeout(promptTimer);
  promptTimer = setTimeout(flushPrompt, 200);
  drawChips();
};
$("chips").onscroll = fadeChips;
$("chips").addEventListener("wheel", e => { $("chips").scrollLeft += e.deltaY || e.deltaX; }, { passive: true });
for (const id of ["new_chat", "auto_send", "keep_on_top", "close_to_tray", "save_captures"])
  $(id).onchange = () => save(id, $(id).checked);
$("api_model").onchange = () => save("api_model", $("api_model").value);
addEventListener("keydown", e => {
  if (listening) return recordKey(e);
  if (e.key === "Escape") {
    if (menuOwner) closeMenu(true);
    else if ($("settings").classList.contains("open")) closeSettings();
  }
  if (e.key === "Enter" && e.ctrlKey && !$("app").inert) capture(false);
}, true);
new ResizeObserver(() => { if (cfg) { drawDesk(); fadeChips(); } }).observe($("desk"));

async function start() {
  api = window.pywebview.api;
  const b = await api.boot();
  cfg = b.settings;
  apps = b.apps;
  installed = new Set(b.installed);
  hasKey = b.has_key;
  hotkeys = b.hotkeys;
  suggested = b.models;
  screensNow = b.screens;
  $("prompt").value = cfg.prompt_text;
  for (const id of ["new_chat", "auto_send", "keep_on_top", "close_to_tray", "save_captures"]) $(id).checked = cfg[id];
  $("version").textContent = `ScreenToChatGPT ${b.version}`;
  drawTarget(); drawChips(); drawHotkeys(); drawKey(); drawModels(); drawDesk();
  b.notice ? setStatus("error", b.notice) : setIdle();
  refreshPreviews();
}
if (window.pywebview?.api?.boot) start();
else addEventListener("pywebviewready", start, { once: true });
