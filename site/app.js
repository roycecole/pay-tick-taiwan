// PayTick 介紹頁的互動：即時示範、截圖分頁、下載連結（中英切換在 common.js）。不依賴任何外部函式庫。
(() => {
  "use strict";
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

  const { repo } = window.PayTick;
  let lang = window.PayTick.lang;
  const applyLang = () => { lang = window.PayTick.lang; renderCaption(); renderOs(); };

  // ---------- 下載：連到最新 Release 的固定檔名，並標出訪客的系統 ----------
  const detectOs = () => {
    const ua = navigator.userAgent;
    const platform = (navigator.userAgentData?.platform || navigator.platform || "").toLowerCase();
    if (/win/.test(platform) || /Windows/.test(ua)) return "windows-amd64";
    if (/mac/.test(platform) || /Mac OS X/.test(ua)) {
      // 瀏覽器分不太出 Apple 晶片與 Intel；新的 Mac 幾乎都是 Apple 晶片，用它當預設
      return "macos-arm64";
    }
    if (/linux/.test(platform) && !/Android/.test(ua)) return "linux-x86_64";
    return null;
  };
  const os = detectOs();
  const osLabel = {
    "windows-amd64": "Windows",
    "macos-arm64": { zh: "Mac（Apple 晶片）", en: "Mac (Apple silicon)" },
    "linux-x86_64": "Linux",
  };
  // 雙擊版：Windows 是單一 PayTick.exe，Mac 是內含 PayTick.app 的 zip；Linux 只有離線安裝包
  const appFile = { "windows-amd64": "PayTick-windows.exe", "macos-arm64": "PayTick-mac-apple-silicon.zip", "macos-x86_64": "PayTick-mac-intel.zip" };
  const zipUrl = (t, kind) => {
    if (!repo) return null;
    const file = kind === "app" && appFile[t] ? appFile[t] : `paytick-${t}.zip`;
    return `${repo}/releases/latest/download/${file}`;
  };
  $$(".dl").forEach((a) => {
    const url = zipUrl(a.dataset.target, a.dataset.kind);
    if (url) a.href = url;
    else { a.removeAttribute("href"); a.setAttribute("aria-disabled", "true"); }
    a.classList.toggle("mine", a.dataset.target === os && a.dataset.kind === "app");
  });
  if (!repo) $("[data-no-repo]").hidden = false;
  function renderOs() {
    const btn = $("[data-os-button]");
    const name = $("[data-os-name]");
    if (!os) { name.textContent = ""; return; }
    const l = osLabel[os];
    name.textContent = `· ${typeof l === "string" ? l : l[lang]}`;
    const url = zipUrl(os, os === "linux-x86_64" ? undefined : "app");
    if (url) btn.href = url;
  }

  // ---------- 截圖分頁 ----------
  const captions = {
    dashboard: { zh: "完整儀表板：每秒賺、今日累積、工作區塊、久坐提醒、戰利品、存錢目標、發薪與放假倒數。", en: "The full dashboard: per-second pay, today's total, work blocks, movement reminder, treats, savings goal, payday and weekend countdowns." },
    mini: { zh: "迷你模式：只有 6 行，放在終端機角落（這裡用魚群跑馬燈）。", en: "Mini mode: just 6 lines for a corner of your terminal (shown with the fish marquee)." },
    week: { zh: "週檢視：本週每天賺了多少，今天即時更新，之後的日子灰色預估。", en: "Week view: what you earned each day; today updates live and future days are grey estimates." },
    goals: { zh: "存錢目標：每天實領的一部分存進目標，預計哪天達成、還要工作幾小時。", en: "Savings goals: put part of each day's pay towards a goal and see when you'll get there." },
    hourly: { zh: "時薪制：週六第 9 小時起進入加班，每秒賺跳成 ×1.34。", en: "Hourly pay: from the 9th hour on Saturday, overtime kicks in and the rate jumps to ×1.34." },
    shift: { zh: "paytick shift：接下來的班表、時數、稅前工資、國定假日照給與休息日加班。", en: "paytick shift: upcoming shifts with hours, pay, paid holidays and rest-day overtime." },
  };
  let shot = "dashboard";
  function renderCaption() {
    $("[data-caption]").textContent = captions[shot][lang];
    $("[data-shot-img]").alt = captions[shot][lang];
  }
  $$(".tabs button").forEach((b) => b.addEventListener("click", () => {
    shot = b.dataset.shot;
    $$(".tabs button").forEach((x) => x.setAttribute("aria-selected", String(x === b)));
    $("[data-shot-img]").src = `img/${shot}.svg`;
    renderCaption();
  }));

  // ---------- 即時示範 ----------
  // 跟程式一樣「由時間推算」：config.example.toml 月薪 40,000、勞退自提 0、09:00–18:00、午休 12–13。
  // 2026 年 11 月實質月薪 38,376 ÷ 21 個上班日 ÷ 8 小時 ÷ 3600 秒 ≈ 每秒 0.0635 元（與 paytick breakdown 相同）
  const PER_SECOND = 38376 / 21 / 8 / 3600;
  const SPANS = [[9 * 3600, 12 * 3600], [13 * 3600, 18 * 3600]];
  const WORK = 8 * 3600;
  const fmt = (n, d) => n.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  const two = (n) => String(n).padStart(2, "0");
  const el = {
    today: $("[data-today]"), rate: $("[data-rate]"), status: $("[data-status]"), clock: $("[data-clock]"),
    progress: $("[data-progress]"), pct: $("[data-pct]"), off: $("[data-off]"), ding: $("[data-ding]"),
  };
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const t0 = performance.now();
  let lastYuan = -1;
  let dingTimer = 0;

  function secondsNow(now) {
    return now.getHours() * 3600 + now.getMinutes() * 60 + now.getSeconds() + now.getMilliseconds() / 1000;
  }
  function tick() {
    const now = new Date();
    let sec = secondsNow(now);
    const weekend = now.getDay() === 0 || now.getDay() === 6;
    let demo = false;
    // 不在上班時間（或週末）時，改用「下午 14:30 開始」的示範，數字照樣會跳
    const working = !weekend && SPANS.some(([a, b]) => sec >= a && sec < b);
    if (!working) { demo = true; sec = 14.5 * 3600 + (performance.now() - t0) / 1000; }
    const elapsed = SPANS.reduce((s, [a, b]) => s + Math.max(0, Math.min(sec, b) - a), 0);
    const earned = Math.min(elapsed, WORK) * PER_SECOND;
    const zh = lang === "zh";
    const half = sec < 12 * 3600 ? (zh ? "上午" : "morning") : (zh ? "下午" : "afternoon");
    el.status.textContent = demo ? (zh ? "示範・上班中・下午" : "Demo · working (afternoon)") : `${zh ? "上班中・" : "Working · "}${half}`;
    el.status.classList.toggle("off", demo);
    const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = Math.floor(sec % 60);
    el.clock.textContent = `${two(h)}:${two(m)}:${two(s)}.${String(Math.floor((sec % 1) * 1000)).padStart(3, "0")}`;
    el.today.textContent = fmt(Math.floor(earned * 10000) / 10000, 4);
    el.rate.textContent = `+NT$ ${fmt(PER_SECOND, 4)}`;
    const pct = Math.min(elapsed / WORK, 1);
    el.progress.style.width = `${(pct * 100).toFixed(2)}%`;
    el.pct.textContent = `${(pct * 100).toFixed(1)}%`;
    const left = Math.max(0, 18 * 3600 - sec);
    el.off.textContent = zh ? `下班倒數 ${two(Math.floor(left / 3600))}:${two(Math.floor(left % 3600 / 60))}`
                            : `Clock off in ${two(Math.floor(left / 3600))}:${two(Math.floor(left % 3600 / 60))}`;
    // 每多賺 1 元「叮」一下
    const yuan = Math.floor(earned);
    if (lastYuan >= 0 && yuan > lastYuan) {
      el.ding.classList.add("show");
      clearTimeout(dingTimer);
      dingTimer = setTimeout(() => el.ding.classList.remove("show"), 800);
    }
    lastYuan = yuan;
  }

  window.PayTick.onLang(applyLang);
  tick();
  // 動畫減量：改成每秒更新一次；一般情況約每 50 毫秒更新，看得到毫秒在跳
  setInterval(tick, reduced ? 1000 : 50);
})();
