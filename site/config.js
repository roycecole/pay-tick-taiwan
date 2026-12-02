// 設定檔產生器：表單 ⇄ 設定物件 ⇄ TOML。
// 讀寫與檢查的規則都在 paytick-config.js（跟 Python 的 config.py 一致，有測試保證）；
// 這個檔案只負責畫面：把表單讀成設定、把設定填回表單、顯示錯誤、下載與開啟檔案。
// 所有資料只在這個分頁的記憶體裡，不會送出；只有按「開始使用網頁版」才會存進這個瀏覽器（給網頁版用）。
import {
  DEFAULT_TREATS, TomlError, WEEKDAYS, defaults, normalize, parseToml, renderToml, unknownKeys, validate,
} from "./paytick-config.js";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const form = $("#form");
const T = (zh, en) => (window.PayTick.lang === "zh" ? zh : en);
const DAY_NAMES = { mon: ["週一", "Mon"], tue: ["週二", "Tue"], wed: ["週三", "Wed"], thu: ["週四", "Thu"],
                    fri: ["週五", "Fri"], sat: ["週六", "Sat"], sun: ["週日", "Sun"] };

// ---------- 小工具：用 "a.b.c" 路徑讀寫巢狀物件 ----------
const getPath = (obj, path) => path.split(".").reduce((o, k) => (o == null ? o : o[k]), obj);
function setPath(obj, path, value) {
  const keys = path.split(".");
  const last = keys.pop();
  keys.reduce((o, k) => o[k], obj)[last] = value;
}
const pad = (t) => { // TOML 裡可能寫 "9:00"，<input type="time"> 需要 "09:00"
  const m = /^(\d{1,2}):(\d{2})$/.exec(String(t || "").trim());
  return m ? `${m[1].padStart(2, "0")}:${m[2]}` : "";
};
const numOrNull = (v) => (String(v).trim() === "" ? null : Number(v));

// ---------- 每週班表：7 列 × 2 段 ----------
const shiftTable = $("[data-shift-table]");
shiftTable.innerHTML = WEEKDAYS.map((d) => `
  <div class="shift-row" data-shift-row="${d}">
    <span class="day"><span class="zh">${DAY_NAMES[d][0]}</span><span class="en">${DAY_NAMES[d][1]}</span></span>
    <span class="times">
      <input type="time" data-shift="${d}" data-part="0" aria-label="${DAY_NAMES[d][0]} 第一段開始 / ${DAY_NAMES[d][1]} start">–<input type="time" data-shift="${d}" data-part="1" aria-label="${DAY_NAMES[d][0]} 第一段結束 / ${DAY_NAMES[d][1]} end">
      <input type="time" data-shift="${d}" data-part="2" aria-label="${DAY_NAMES[d][0]} 第二段開始 / ${DAY_NAMES[d][1]} second start">–<input type="time" data-shift="${d}" data-part="3" aria-label="${DAY_NAMES[d][0]} 第二段結束 / ${DAY_NAMES[d][1]} second end">
    </span>
  </div>`).join("");
$("[data-weekday-select]").innerHTML = `<option value="">— 不設定 / none —</option>`
  + WEEKDAYS.map((d) => `<option value="${d}">${DAY_NAMES[d][0]} / ${DAY_NAMES[d][1]}</option>`).join("");

/** 4 個時間欄位 → 時段字串陣列。只填一半會變成不完整的時段，讓檢查顯示錯誤。 */
function spansFrom(vals) {
  const out = [];
  for (const [a, b] of [[vals[0], vals[1]], [vals[2], vals[3]]]) {
    if (a || b) out.push(`${a || ""}-${b || ""}`);
  }
  return out;
}
function fillTimes(inputs, spans) {
  const parts = spans.flatMap((s) => s.split("-"));
  inputs.forEach((el, n) => { el.value = pad(parts[n]); });
}

// ---------- 可增減的清單（指定日期、戰利品、存錢目標）----------
function addRow(list, data = {}) {
  const box = $(`[data-list="${list}"]`);
  const row = $(`#tpl-${list}`).content.firstElementChild.cloneNode(true);
  if (list === "shift_dates") {
    row.querySelector('[data-k="date"]').value = data.date || "";
    row.querySelector('[data-k="off"]').checked = Boolean(data.date) && data.spans?.length === 0;
    fillTimes(["a1", "b1", "a2", "b2"].map((k) => row.querySelector(`[data-k="${k}"]`)), data.spans || []);
  } else {
    for (const el of $$("[data-k]", row)) el.value = data[el.dataset.k] ?? "";
  }
  box.append(row);
  return row;
}
function readRows(list) {
  return $$(`[data-list="${list}"] .row-item`).map((row) => {
    const v = Object.fromEntries($$("[data-k]", row).map((el) => [el.dataset.k, el.type === "checkbox" ? el.checked : el.value]));
    return { row, v };
  });
}

// ---------- 表單 → 設定 ----------
function readForm() {
  const c = defaults();
  for (const el of $$("[data-path]", form)) {
    const path = el.dataset.path;
    if (el.type === "radio") { if (el.checked) setPath(c, path, el.value); continue; }
    const t = el.dataset.type;
    if (t === "bool") setPath(c, path, el.checked);
    else if (t === "number" || t === "int") setPath(c, path, numOrNull(el.value));
    else if (t === "lines") setPath(c, path, el.value.split(/\s*[\n,]\s*/).map((s) => s.trim()).filter(Boolean));
    else setPath(c, path, el.value);
  }
  for (const d of WEEKDAYS) c.shifts[d] = spansFrom($$(`[data-shift="${d}"]`).map((el) => el.value));
  c.shift_dates = {};
  for (const { v } of readRows("shift_dates")) {
    if (!v.date && !v.a1 && !v.b1 && !v.off) continue; // 整列空白就略過
    c.shift_dates[v.date] = v.off ? [] : spansFrom([v.a1, v.b1, v.a2, v.b2]);
  }
  c.treats.items = readRows("treats").filter(({ v }) => v.name || v.price)
    .map(({ v }) => ({ name: v.name.trim(), price: numOrNull(v.price), icon: v.icon.trim() }));
  c.goals.items = readRows("goals").filter(({ v }) => v.name || v.amount)
    .map(({ v }) => ({
      name: v.name.trim(), amount: numOrNull(v.amount), percent: numOrNull(v.percent) ?? 10,
      since: v.since, saved: numOrNull(v.saved) ?? 0, icon: v.icon.trim(),
    }));
  return c;
}

// ---------- 設定 → 表單 ----------
function fillForm(c) {
  for (const el of $$("[data-path]", form)) {
    const v = getPath(c, el.dataset.path);
    if (el.type === "radio") el.checked = el.value === v;
    else if (el.type === "checkbox") el.checked = Boolean(v);
    else if (el.type === "time") el.value = pad(v);
    else if (el.dataset.type === "lines") el.value = (v || []).join("\n");
    else el.value = v ?? "";
  }
  for (const d of WEEKDAYS) fillTimes($$(`[data-shift="${d}"]`), c.shifts[d]);
  for (const list of ["shift_dates", "treats", "goals"]) $(`[data-list="${list}"]`).replaceChildren();
  Object.keys(c.shift_dates).sort().forEach((d) => addRow("shift_dates", { date: d, spans: c.shift_dates[d] }));
  c.treats.items.forEach((t) => addRow("treats", t));
  c.goals.items.forEach((g) => addRow("goals", g));
  render();
}

// ---------- 顯示結果與錯誤 ----------
let current = { toml: "", errors: [] };

/** 錯誤的 path → 畫面上對應的欄位或那一列。 */
function locate(path) {
  let el = $(`[data-field="${path}"]`);
  if (el) return el;
  const parts = path.split(".");
  if (parts[0] === "shifts") return $(`[data-shift-row="${parts[1]}"]`) || $('[data-field="shifts"]');
  if (parts[0] === "calendar") return $(`[data-field="calendar.${parts[1]}"]`);
  if (parts[0] === "shift_dates") {
    const date = parts.slice(1).join(".");
    return readRows("shift_dates").find(({ v }) => v.date === date)?.row || $('[data-list="shift_dates"]');
  }
  if (parts[1] === "items") return $$(`[data-list="${parts[0]}"] .row-item`)[Number(parts[2])];
  return null;
}

function render() {
  const c = readForm();
  const hourly = c.salary.type === "hourly";
  $$("[data-show]").forEach((el) => { el.hidden = el.dataset.show !== (hourly ? "hourly" : "monthly"); });
  const errors = validate(c);
  current = { toml: renderToml(c), errors };
  $("[data-toml]").textContent = current.toml;

  $$(".invalid").forEach((el) => { el.classList.remove("invalid"); });
  $$("[aria-invalid]").forEach((el) => el.removeAttribute("aria-invalid"));
  const list = $("[data-errors]");
  list.replaceChildren(...errors.map((e) => {
    const target = locate(e.path);
    if (target) {
      target.classList.add("invalid");
      // 只有單一欄位或單一列才把裡面的輸入框標紅；整張表（例如「至少要排一天班」）只框外框
      if (target.matches(".field, .check, .row-item, .shift-row")) {
        $$("input, select, textarea", target).forEach((x) => x.setAttribute("aria-invalid", "true"));
      }
    }
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = T(e.msg, e.en);
    btn.addEventListener("click", () => {
      target?.scrollIntoView({ block: "center", behavior: "smooth" });
      $("input, select, textarea", target || form)?.focus({ preventScroll: true });
    });
    li.append(btn);
    return li;
  }));
  const status = $("[data-status]");
  status.className = `status ${errors.length ? "bad" : "good"}`;
  status.textContent = errors.length
    ? T(`還有 ${errors.length} 個地方要修正`, `${errors.length} thing${errors.length > 1 ? "s" : ""} to fix`)
    : T("✓ 可以給 PayTick 使用了", "✓ Ready for PayTick");
  $("[data-download]").disabled = errors.length > 0;
  $("[data-copy]").disabled = errors.length > 0;
  $("[data-start]").disabled = errors.length > 0;
}

function notice(msg, kind = "info") {
  const el = $("[data-notice]");
  el.textContent = msg;
  el.className = `notice ${kind}`;
  el.hidden = !msg;
}

// ---------- 開啟設定檔（只在瀏覽器裡讀，不會上傳）----------
function loadText(text, name) {
  try {
    const raw = parseToml(text);
    fillForm(normalize(raw));
    const unknown = unknownKeys(raw);
    const extra = unknown.length
      ? T(`；這些欄位 PayTick 不認識，產生的檔案裡不會有：${unknown.join("、")}`, `; these fields aren't PayTick settings and won't be in the new file: ${unknown.join(", ")}`)
      : "";
    notice(T(`已載入 ${name}${extra}`, `Loaded ${name}${extra}`), unknown.length ? "warn" : "ok");
  } catch (e) {
    if (!(e instanceof TomlError)) throw e;
    notice(T(`讀不懂 ${name}：${e.message}`, `Couldn't read ${name}: ${e.message}`), "bad");
  }
}
async function openFile(file) {
  if (!file) return;
  if (file.size > 512 * 1024) { notice(T("檔案太大，不像是設定檔", "That file is too big to be a config file"), "bad"); return; }
  loadText(await file.text(), file.name);
}
$("[data-file]").addEventListener("change", (e) => { openFile(e.target.files[0]); e.target.value = ""; });
const drop = $("[data-drop]");
["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((t) => drop.addEventListener(t, () => drop.classList.remove("over")));
drop.addEventListener("drop", (e) => { e.preventDefault(); openFile(e.dataTransfer.files[0]); });
drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("[data-file]").click(); } });

$("[data-example]").addEventListener("click", async () => {
  try {
    const r = await fetch("config.example.toml", { cache: "no-cache" });
    if (!r.ok) throw new Error(String(r.status));
    loadText(await r.text(), "config.example.toml");
  } catch {
    notice(T("找不到範例檔（本機預覽請先執行 scripts/site/screenshots.py）", "Example file not found (for a local preview, run scripts/site/screenshots.py first)"), "bad");
  }
});
$("[data-reset]").addEventListener("click", () => { fillForm(defaults()); notice(""); });
$("[data-default-treats]").addEventListener("click", () => {
  $('[data-list="treats"]').replaceChildren();
  DEFAULT_TREATS.forEach((t) => addRow("treats", t));
  render();
});
$$("[data-add]").forEach((b) => b.addEventListener("click", () => {
  const row = addRow(b.dataset.add);
  $("input", row).focus();
  render();
}));
form.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-remove]");
  if (btn) { btn.closest(".row-item").remove(); render(); }
});
form.addEventListener("input", render);
form.addEventListener("change", render);
form.addEventListener("submit", (e) => e.preventDefault());

// ---------- 下載與複製 ----------
$("[data-download]").addEventListener("click", () => {
  const url = URL.createObjectURL(new Blob([current.toml], { type: "application/toml;charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: "config.toml" });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
$("[data-copy]").addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  try {
    await navigator.clipboard.writeText(current.toml);
    btn.dataset.done = "1";
    setTimeout(() => delete btn.dataset.done, 1500);
  } catch {
    getSelection().selectAllChildren($("[data-toml]")); // 不能用剪貼簿時：選取文字讓使用者自己複製
  }
});

window.PayTick.onLang(() => render());
fillForm(defaults());

// ---------- 交給網頁版：存進這個瀏覽器，再開啟 app.html ----------
const STORE_KEY = "paytick-config-toml";
$("[data-start]").addEventListener("click", () => {
  try {
    localStorage.setItem(STORE_KEY, current.toml);
  } catch {
    notice(T("這個瀏覽器不讓網站儲存資料（私密瀏覽？），請改用下載。", "This browser won't let the site store data (private mode?). Use download instead."), "bad");
    return;
  }
  location.href = "app.html";
});
// 從網頁版按「修改設定」進來（?edit=1）：把已存的設定載回表單
if (new URLSearchParams(location.search).has("edit")) {
  let saved = null;
  try { saved = localStorage.getItem(STORE_KEY); } catch { /* 讀不到就維持預設值 */ }
  if (saved) loadText(saved, T("網頁版目前的設定", "the web app's current settings"));
}
