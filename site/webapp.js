// PayTick 網頁版：在瀏覽器裡用 Pyodide 執行 paytick.web.WebApp（跟程式版同一份 Python），這支檔案只負責畫面。
// 設定、請假、簽到存在 localStorage，不會上傳。不依賴任何外部函式庫（Pyodide 也放在自己網站的 py/ 底下）。
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const lang = () => window.PayTick?.lang || "zh";
const T = (zh, en) => (lang() === "zh" ? zh : en);

const KEYS = { toml: "paytick-config-toml", leaves: "paytick-leaves", checkins: "paytick-checkins" };
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* 私密模式：這次用完就沒了 */ } },
  del(k) { try { localStorage.removeItem(k); } catch { /* 同上 */ } },
};

// ?at=2026-11-27T14:30:00+08:00 ：用指定時間當「現在」（示範與測試用，時間照常往前走）
const atParam = new URLSearchParams(location.search).get("at");
const offset = atParam && !Number.isNaN(Date.parse(atParam)) ? Date.parse(atParam) - Date.now() : 0;
const nowMs = () => Date.now() + offset;

let py = null;
let app = null;
let timer = 0;

// ---------- 區塊切換 ----------
function show(id) {
  for (const s of ["welcome", "loading", "dash"]) $("#" + s).hidden = s !== id;
}
function progress(pct, note) {
  $("[data-progress]").value = pct;
  if (note) $("[data-loading-note]").textContent = note;
}
function welcomeError(msg) {
  const el = $("[data-welcome-error]");
  el.textContent = msg;
  el.hidden = !msg;
}

// ---------- 載入 Pyodide 與 paytick ----------
function loadScript(src) {
  return new Promise((resolve, reject) => {
    const s = Object.assign(document.createElement("script"), { src, onload: resolve, onerror: () => reject(new Error(`載入失敗：${src}`)) });
    document.head.append(s);
  });
}

async function loadEngine() {
  if (py) return;
  progress(8, T("下載 Python…", "Downloading Python…"));
  await loadScript("py/pyodide.js");
  progress(20);
  py = await loadPyodide({ indexURL: new URL("py/", location.href).href }); // eslint-disable-line no-undef
  progress(60, T("安裝 paytick…", "Installing paytick…"));
  const manifest = await (await fetch("py/manifest.json")).json();
  let done = 0;
  for (const name of manifest.wheels) {
    const buf = await (await fetch(`py/wheels/${name}`)).arrayBuffer();
    py.unpackArchive(buf, "wheel"); // 純 Python 的 wheel，直接解開到 site-packages
    progress(60 + (++done / manifest.wheels.length) * 35);
  }
  py.runPython("from paytick.web import WebApp");
  progress(100);
}

function createApp(toml) {
  py.globals.set("_toml", toml);
  py.globals.set("_leaves", store.get(KEYS.leaves) || "{}");
  py.globals.set("_checkins", store.get(KEYS.checkins) || "[]");
  if (app) app.destroy();
  app = py.runPython("WebApp(_toml, _leaves, _checkins)");
}

// Python 的例外訊息最後一行才是人看得懂的（例如「ConfigError: 月薪必須…」）
const pyMessage = (e) => String(e?.message || e).trim().split("\n").filter(Boolean).pop().replace(/^\w+(\.\w+)*Error: /, "");

async function start(toml, { fromWelcome = false } = {}) {
  show("loading");
  try {
    await loadEngine();
    createApp(toml);
  } catch (e) {
    if (fromWelcome || !app) {
      // 設定有問題：不要留著壞掉的設定
      store.del(KEYS.toml);
      show("welcome");
      welcomeError(T(`設定檔有問題：${pyMessage(e)}`, `There's a problem with the config: ${pyMessage(e)}`));
    }
    return;
  }
  store.set(KEYS.toml, toml);
  show("dash");
  loop();
}

// ---------- 畫面 ----------
// 進度條：Python 給的是 █▅░ 這種字元畫的條，這裡換算成比例，改用 CSS 畫（任何寬度的螢幕都放得下）
const BAR = /^[█▉▊▋▌▍▎▏░▁▂▃▄▅▆▇┊ ]+$/;
const EIGHTHS = { "█": 8, "▉": 7, "▊": 6, "▋": 5, "▌": 4, "▍": 3, "▎": 2, "▏": 1, "▇": 7, "▆": 6, "▅": 5, "▄": 4, "▃": 3, "▂": 2, "▁": 1, "░": 0 };
function barFraction(text) {
  let sum = 0, n = 0;
  for (const ch of text) {
    if (ch in EIGHTHS) { sum += EIGHTHS[ch]; n += 8; }
  }
  return n ? sum / n : 0;
}
let signature = "";
const cells = []; // [{v, n, row}]

function build(groups) {
  const host = $("[data-groups]");
  host.replaceChildren();
  cells.length = 0;
  for (const g of groups) {
    const sec = Object.assign(document.createElement("section"), { className: `card g g-${g.kind}` });
    const h = Object.assign(document.createElement("h2"), { textContent: g.title });
    const dl = document.createElement("dl");
    for (const r of g.rows) {
      const row = Object.assign(document.createElement("div"), { className: "row" });
      const dt = Object.assign(document.createElement("dt"), { textContent: r.k });
      const dd = document.createElement("dd");
      const v = Object.assign(document.createElement("span"), { className: "v" });
      const n = Object.assign(document.createElement("span"), { className: "n" });
      const meter = Object.assign(document.createElement("span"), { className: "meter", hidden: true });
      meter.setAttribute("role", "progressbar");
      meter.setAttribute("aria-label", r.k);
      meter.append(document.createElement("i"));
      dd.append(v, meter, n);
      row.append(dt, dd);
      dl.append(row);
      cells.push({ v, n, row, meter, key: r.k });
    }
    sec.append(h, dl);
    host.append(sec);
  }
}

function render(f) {
  const sig = f.groups.map((g) => g.title + g.rows.map((r) => r.k).join(",")).join("|");
  if (sig !== signature) { signature = sig; build(f.groups); }
  $("[data-clock]").textContent = f.clock;
  $("[data-status]").textContent = f.status;
  $("[data-sched]").textContent = f.sched;
  $("[data-stream]").textContent = f.stream;
  let i = 0;
  for (const g of f.groups) {
    for (const r of g.rows) {
      const c = cells[i++];
      if (c.v.textContent !== r.v) c.v.textContent = r.v;
      if (c.n.textContent !== r.n) c.n.textContent = r.n;
      const isBar = BAR.test(r.v);
      c.v.hidden = isBar;
      c.meter.hidden = !isBar;
      if (isBar) {
        const pct = Math.round(barFraction(r.v) * 1000) / 10;
        c.meter.firstChild.style.width = `${pct}%`;
        c.meter.setAttribute("aria-valuenow", String(pct));
      }
      if (c.key === "今日累積") c.row.classList.toggle("ding", f.ding > 0);
    }
  }
  const warn = $("[data-warn]");
  warn.hidden = !f.warnings.length;
  warn.textContent = f.warnings.join("；");
  const today = f.groups[0].rows[1]?.v;
  document.title = f.working && today ? `${today} · PayTick` : T("網頁版 · PayTick 薪秒跳", "Web app · PayTick");
  if (f.dirty) store.set(KEYS.checkins, JSON.stringify(f.checkins));
  document.body.classList.toggle("working", f.working);
}

function loop() {
  clearTimeout(timer);
  let delay = 1000;
  try {
    if (!document.hidden) {
      const f = JSON.parse(app.frame(nowMs()));
      render(f);
      // 上班中每 100 毫秒更新一次（顯示毫秒跳動）；其他時段每秒一次就夠了，省電
      delay = f.working ? 100 : 1020 - (nowMs() % 1000);
    }
  } catch (e) {
    $("[data-warn]").hidden = false;
    $("[data-warn]").textContent = T(`計算出錯：${pyMessage(e)}`, `Calculation error: ${pyMessage(e)}`);
    return;
  }
  timer = setTimeout(loop, delay);
}
document.addEventListener("visibilitychange", () => { if (app && !document.hidden) loop(); });

// ---------- 歡迎頁：三種開始方式 ----------
$("[data-open]").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  welcomeError("");
  await start(await file.text(), { fromWelcome: true });
  e.target.value = "";
});
$("[data-example]").addEventListener("click", async () => {
  welcomeError("");
  try {
    await start(await (await fetch("config.example.toml")).text(), { fromWelcome: true });
  } catch (e) {
    welcomeError(String(e.message || e));
  }
});

// ---------- 工具列 ----------
const leaves = () => { try { return JSON.parse(store.get(KEYS.leaves) || "{}"); } catch { return {}; } };

function renderLeaveList() {
  const ul = $("[data-leave-list]");
  ul.replaceChildren();
  const entries = Object.entries(leaves()).sort();
  if (!entries.length) {
    ul.append(Object.assign(document.createElement("li"), { className: "muted", textContent: T("目前沒有", "None") }));
    return;
  }
  for (const [day, v] of entries) {
    const label = typeof v === "string" ? v : `${v.type}（${v.half}）`;
    const li = document.createElement("li");
    const b = Object.assign(document.createElement("button"), { type: "button", className: "link", textContent: "✕" });
    b.setAttribute("aria-label", T(`取消 ${day}`, `Remove ${day}`));
    b.addEventListener("click", () => setLeave(day, ""));
    li.append(`${day}　${label}　`, b);
    ul.append(li);
  }
}

function setLeave(day, kind, part = "全天") {
  try {
    store.set(KEYS.leaves, app.set_leave(day, kind, part));
  } catch (e) {
    alert(pyMessage(e));
  }
  renderLeaveList();
  loop();
}

const actions = {
  moved() { app.moved(nowMs()); loop(); },
  leave() {
    const d = $("[data-leave-date]");
    if (!d.value) d.value = new Date(nowMs() + 8 * 3600e3).toISOString().slice(0, 10); // 台北日期
    renderLeaveList();
    $("#dlg-leave").showModal();
  },
  verify() {
    const m = $("[data-verify-month]");
    if (!m.value) { // 預設上個月
      const t = new Date(nowMs() + 8 * 3600e3);
      t.setUTCMonth(t.getUTCMonth() - 1);
      m.value = t.toISOString().slice(0, 7);
    }
    $("#dlg-verify").showModal();
  },
  breakdown() {
    const b = JSON.parse(app.breakdown(nowMs()));
    const t = $("[data-breakdown]");
    t.replaceChildren(...b.rows.map(([k, v]) => {
      const tr = document.createElement("tr");
      tr.append(Object.assign(document.createElement("th"), { textContent: k, scope: "row" }),
        Object.assign(document.createElement("td"), { textContent: v }));
      return tr;
    }));
    $("#dlg-breakdown").showModal();
  },
  export() {
    const url = URL.createObjectURL(new Blob([store.get(KEYS.toml) || ""], { type: "application/toml;charset=utf-8" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: "config.toml" });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
  reset() {
    if (!confirm(T("清除這個瀏覽器裡的設定、請假與簽到紀錄？（無法復原，建議先匯出設定）", "Clear the settings, leave and check-ins stored in this browser? (This can't be undone — export your config first.)"))) return;
    Object.values(KEYS).forEach(store.del);
    location.reload();
  },
};
$$("[data-act]").forEach((b) => b.addEventListener("click", () => actions[b.dataset.act]()));

$("[data-leave-save]").addEventListener("click", () => {
  const day = $("[data-leave-date]").value;
  if (day) setLeave(day, $("[data-leave-kind]").value, $("[data-leave-part]").value);
});
$("[data-leave-remove]").addEventListener("click", () => {
  const day = $("[data-leave-date]").value;
  if (day) setLeave(day, "");
});

$("[data-verify-go]").addEventListener("click", () => {
  const out = $("[data-verify-result]");
  const amount = $("[data-verify-amount]").value;
  if (amount === "" || Number(amount) < 0) { out.textContent = T("請輸入薪資單上的實領金額", "Enter the take-home pay from your payslip"); return; }
  const fmt = (x) => Number(x).toLocaleString("en-US", { maximumFractionDigits: 0 });
  let v;
  try {
    v = JSON.parse(app.verify(nowMs(), String(amount), $("[data-verify-month]").value));
  } catch (e) {
    out.textContent = pyMessage(e);
    return;
  }
  const lines = [];
  if (v.empty) {
    lines.push(T(`${v.year} 年 ${v.month} 月在設定的到職日之前（或沒有排班），沒有資料可以比。`, `${v.year}-${v.month} is before your start date (or has no shifts), so there's nothing to compare.`));
  } else {
    lines.push(`${v.year} 年 ${v.month} 月　薪資單 NT$ ${fmt(v.actual)}　·　${T("計算", "calculated")} NT$ ${fmt(v.expected)}`);
    if (v.matches) lines.push(T("✓ 相符（差 1 元以內是四捨五入）", "✓ Match (within NT$1 is rounding)"));
    else {
      const more = Number(v.diff) > 0;
      lines.push(T(`✗ 薪資單比計算${more ? "多" : "少"} NT$ ${fmt(Math.abs(v.diff))}`, `✗ The payslip is NT$ ${fmt(Math.abs(v.diff))} ${more ? "higher" : "lower"}`));
      if (v.findings.length) {
        lines.push(T("可能的原因（每個都是單獨一個假設）：", "Likely causes (each tested alone):"));
        v.findings.forEach((f) => lines.push(`• ${f.label} → NT$ ${fmt(f.amount)}`));
      } else {
        lines.push(more
          ? T("找不到單一原因。常見是獎金、津貼、加班費，這些這裡沒有計算。", "No single cause found. Bonuses, allowances and overtime are common, and aren't calculated here.")
          : T("找不到單一原因。常見是福利金、所得稅扣繳、遲到曠職、借支，或勞保、健保級距不同。", "No single cause found. Common ones: welfare fund, income-tax withholding, lateness, advances, or different insurance brackets."));
      }
    }
  }
  out.replaceChildren(...lines.map((t) => Object.assign(document.createElement("p"), { textContent: t })));
});

// ---------- 開始 ----------
(async function boot() {
  const toml = store.get(KEYS.toml);
  if (!toml) { show("welcome"); return; }
  await start(toml);
})();
