// PayTick 設定檔：在瀏覽器裡讀（TOML → 物件）、檢查、寫（物件 → TOML）。
//
// 對應 Python 的 paytick/config.py：欄位、預設值、檢查規則、輸出格式都跟它一致，
// 產生的檔案可以直接給 paytick 用。tests/test_site_config.py 會用 Node 跑這個檔案，
// 確認「網頁產生的設定檔」讓 Python 讀到的內容跟原本一模一樣。
//
// 只支援 PayTick 設定檔會用到的 TOML 子集：表格 [x]、key = value、字串、數字、布林、
// 陣列（可跨行）、行內表格 { a = 1 }、註解。不需要任何外部函式庫，離線也能用。

export const WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
export const MARQUEES = ["coin", "fish", "spiral", "rainbow", "wave", "ecg", "stars", "text"];
export const HOLIDAY_RULES = ["before", "after", "none"];
export const DEFAULT_TREATS = [
  { name: "珍奶", price: 65, icon: "🧋" },
  { name: "便當", price: 110, icon: "🍱" },
  { name: "拉麵", price: 300, icon: "🍜" },
  { name: "電影票", price: 350, icon: "🎬" },
  { name: "火鍋", price: 700, icon: "🍲" },
  { name: "按摩", price: 1200, icon: "💆" },
  { name: "遊戲片", price: 1800, icon: "🎮" },
  { name: "一晚住宿", price: 3000, icon: "🏨" },
];

// ======================================================================
// TOML 讀取
// ======================================================================

export class TomlError extends Error {
  constructor(message, line) {
    super(line ? `第 ${line} 行：${message}` : message);
    this.line = line;
  }
}

export function parseToml(text) {
  const src = text.replace(/\r\n?/g, "\n");
  let i = 0;
  const root = {};
  let table = root;
  const lineAt = (pos) => src.slice(0, pos).split("\n").length;
  const fail = (msg) => { throw new TomlError(msg, lineAt(i)); };

  const skipSpaces = () => { while (src[i] === " " || src[i] === "\t") i++; };
  const skipComment = () => { if (src[i] === "#") while (i < src.length && src[i] !== "\n") i++; };
  // 陣列、行內表格裡可以跨行，也可以有註解
  const skipAll = () => {
    for (;;) {
      skipSpaces();
      if (src[i] === "#") { skipComment(); continue; }
      if (src[i] === "\n") { i++; continue; }
      return;
    }
  };

  function parseKey() {
    skipSpaces();
    if (src[i] === '"') return parseBasicString();
    if (src[i] === "'") return parseLiteralString();
    const m = /^[A-Za-z0-9_-]+/.exec(src.slice(i));
    if (!m) fail("這裡應該是名稱（key）");
    i += m[0].length;
    return m[0];
  }

  function parseBasicString() {
    i++; // 跳過開頭的 "
    let out = "";
    for (;;) {
      const c = src[i];
      if (c === undefined || c === "\n") fail("字串沒有結束的引號");
      i++;
      if (c === '"') return out;
      if (c !== "\\") { out += c; continue; }
      const e = src[i++];
      const map = { b: "\b", t: "\t", n: "\n", f: "\f", r: "\r", '"': '"', "\\": "\\" };
      if (e in map) out += map[e];
      else if (e === "u" || e === "U") {
        const n = e === "u" ? 4 : 8;
        const hex = src.slice(i, i + n);
        if (!/^[0-9A-Fa-f]+$/.test(hex) || hex.length !== n) fail("\\u 後面要接十六進位數字");
        out += String.fromCodePoint(parseInt(hex, 16));
        i += n;
      } else fail(`不認識的跳脫字元 \\${e}`);
    }
  }

  function parseLiteralString() {
    i++;
    const end = src.indexOf("'", i);
    const nl = src.indexOf("\n", i);
    if (end < 0 || (nl >= 0 && nl < end)) fail("字串沒有結束的引號");
    const out = src.slice(i, end);
    i = end + 1;
    return out;
  }

  function parseValue() {
    skipSpaces();
    const c = src[i];
    if (c === '"') return parseBasicString();
    if (c === "'") return parseLiteralString();
    if (c === "[") return parseArray();
    if (c === "{") return parseInlineTable();
    const rest = src.slice(i);
    let m;
    if ((m = /^(true|false)(?![\w-])/.exec(rest))) { i += m[0].length; return m[1] === "true"; }
    if ((m = /^\d{4}-\d{2}-\d{2}(?![\d:T])/.exec(rest))) { i += m[0].length; return m[0]; } // 沒加引號的日期
    // 後面不能接 : → 09:00 這種沒加引號的時間會落到下面的錯誤訊息，提醒要加引號
    if ((m = /^[+-]?(\d[\d_]*)(\.\d[\d_]*)?([eE][+-]?\d+)?(?![\w.:])/.exec(rest))) {
      i += m[0].length;
      return Number(m[0].replace(/_/g, ""));
    }
    fail("看不懂這個值（字串要加引號，例如 \"09:00\"）");
  }

  function parseArray() {
    i++;
    const out = [];
    for (;;) {
      skipAll();
      if (src[i] === "]") { i++; return out; }
      out.push(parseValue());
      skipAll();
      if (src[i] === ",") { i++; continue; }
      if (src[i] === "]") { i++; return out; }
      fail("陣列裡的值要用逗號分隔，最後用 ] 結束");
    }
  }

  function parseInlineTable() {
    i++;
    const out = {};
    skipSpaces();
    if (src[i] === "}") { i++; return out; }
    for (;;) {
      const k = parseKey();
      skipSpaces();
      if (src[i] !== "=") fail(`「${k}」後面要接 =`);
      i++;
      out[k] = parseValue();
      skipSpaces();
      if (src[i] === ",") { i++; continue; }
      if (src[i] === "}") { i++; return out; }
      fail("行內表格 { ... } 裡要用逗號分隔，最後用 } 結束");
    }
  }

  while (i < src.length) {
    skipSpaces();
    const c = src[i];
    if (c === "\n") { i++; continue; }
    if (c === "#") { skipComment(); continue; }
    if (c === undefined) break;
    if (c === "[") {
      if (src[i + 1] === "[") fail("不支援 [[...]] 陣列表格");
      i++;
      const name = parseKey();
      skipSpaces();
      if (src[i] !== "]") fail("表格名稱後面要接 ]");
      i++;
      if (Object.prototype.hasOwnProperty.call(root, name)) fail(`[${name}] 重複出現`);
      table = root[name] = {};
    } else {
      const k = parseKey();
      skipSpaces();
      if (src[i] !== "=") fail(`「${k}」後面要接 =`);
      i++;
      if (Object.prototype.hasOwnProperty.call(table, k)) fail(`「${k}」重複出現`);
      table[k] = parseValue();
    }
    skipSpaces();
    skipComment();
    if (i < src.length && src[i] !== "\n") fail("一行只能放一個設定");
  }
  return root;
}

// ======================================================================
// 預設值與正規化（跟 config.py 的 from_dict 一樣）
// ======================================================================

/** 班表的一天：字串、陣列或空 → 時段字串陣列，例如 ["09:00-12:00", "13:00-18:00"]、[] 代表不上班。 */
export function shiftSpans(v) {
  const parts = typeof v === "string" ? [v] : Array.isArray(v) ? v : [];
  return parts.map((x) => String(x).trim()).filter(Boolean);
}

export function defaults() {
  return {
    salary: { type: "monthly", monthly: null, hourly: 0, voluntary_pension_percent: 0, nhi_dependents: 0 },
    employment: { start_date: "" },
    shifts: { ...Object.fromEntries(WEEKDAYS.map((d) => [d, []])), holiday_work: false, rest_day: "" },
    shift_dates: {},
    schedule: { start: "09:00", end: "18:00", break_start: "12:00", break_end: "13:00" },
    brackets: { labor: 0, nhi: 0, pension: 0 },
    payday: { day: 5, holiday_rule: "before" },
    calendar: { extra_holidays: [], extra_workdays: [] },
    checkin: { auto: true, initial_days: 0 },
    blocks: { minutes: 60 },
    display: { mini: false, marquee: "coin", marquee_text: "準時下班！", easter_eggs: true },
    move: { enabled: true, minutes: 50, bell: false },
    treats: { enabled: true, items: DEFAULT_TREATS.map((t) => ({ ...t })) },
    goals: { enabled: true, items: [] },
  };
}

/** TOML 讀出來的物件 → 完整的設定（缺的欄位補預設值）。 */
export function normalize(raw) {
  const c = defaults();
  const sec = (k) => (raw && typeof raw[k] === "object" && !Array.isArray(raw[k]) ? raw[k] : {});
  const take = (k) => { for (const [key, v] of Object.entries(sec(k))) if (key in c[k]) c[k][key] = v; };
  for (const k of ["salary", "employment", "schedule", "brackets", "payday", "checkin", "blocks", "display", "move"]) take(k);
  const cal = sec("calendar");
  c.calendar.extra_holidays = (cal.extra_holidays || []).map(String);
  c.calendar.extra_workdays = (cal.extra_workdays || []).map(String);
  const sh = sec("shifts");
  for (const d of WEEKDAYS) c.shifts[d] = shiftSpans(sh[d]);
  c.shifts.holiday_work = Boolean(sh.holiday_work ?? false);
  c.shifts.rest_day = String(sh.rest_day ?? "").trim().toLowerCase();
  c.shift_dates = Object.fromEntries(Object.entries(sec("shift_dates")).map(([d, v]) => [d, shiftSpans(v)]));
  const tr = sec("treats");
  c.treats.enabled = Boolean(tr.enabled ?? true);
  if (Array.isArray(tr.items)) c.treats.items = tr.items.map((t) => ({ name: t?.name ?? "", price: t?.price ?? null, icon: t?.icon ?? "" }));
  const gl = sec("goals");
  c.goals.enabled = Boolean(gl.enabled ?? true);
  if (Array.isArray(gl.items)) {
    c.goals.items = gl.items.map((g) => ({
      name: g?.name ?? "", amount: g?.amount ?? null, percent: g?.percent ?? 10,
      since: g?.since ?? "", saved: g?.saved ?? 0, icon: g?.icon ?? "",
    }));
  }
  // 沒寫 break_start 時預設 12:00；寫了空字串代表不休息（跟 Python 一樣）
  const sched = sec("schedule");
  if (!("break_start" in sched)) c.schedule.break_start = "12:00";
  if (!("break_end" in sched)) c.schedule.break_end = "13:00";
  return c;
}

/** 列出 TOML 裡 PayTick 不認識的欄位（網頁會提醒：這些不會出現在產生的檔案裡）。 */
export function unknownKeys(raw) {
  const known = defaults();
  const out = [];
  for (const [k, v] of Object.entries(raw || {})) {
    if (!(k in known)) { out.push(`[${k}]`); continue; }
    if (k === "shift_dates" || typeof v !== "object" || Array.isArray(v)) continue;
    for (const key of Object.keys(v)) if (!(key in known[k])) out.push(`${k}.${key}`);
  }
  return out;
}

// ======================================================================
// 檢查（跟 config.py 的 validate 與各種 _parse_* 一樣）
// ======================================================================

const isNum = (v) => typeof v === "number" && Number.isFinite(v);
const isInt = (v) => isNum(v) && Number.isInteger(v);

export function parseTime(s) {
  // Python：h, m = s.split(":")；time(int(h), int(m)) → 接受 "9:00"，小時 0–23、分鐘 0–59
  const m = /^\s*(\d{1,2}):(\d{1,2})\s*$/.exec(String(s ?? ""));
  if (!m) return null;
  const h = Number(m[1]), mi = Number(m[2]);
  return h < 24 && mi < 60 ? h * 3600 + mi * 60 : null;
}

export function isDate(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s ?? ""));
  if (!m) return false;
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
  return d.getUTCFullYear() === +m[1] && d.getUTCMonth() === +m[2] - 1 && d.getUTCDate() === +m[3];
}

/** 班表一天的檢查，回傳 { zh, en } 錯誤訊息或 null（對應 _parse_shift 與 shift_seconds）。 */
export function shiftError(spans) {
  if (spans.length === 0) return null;
  if (spans.length > 2) return { zh: "最多兩段（中間一段休息）", en: "At most two parts (one break in between)" };
  const pts = [];
  for (const p of spans) {
    const [a, b, extra] = p.split("-");
    const ta = parseTime(a), tb = parseTime(b);
    if (extra !== undefined || ta === null || tb === null) {
      return { zh: `格式須為 HH:MM-HH:MM，收到「${p}」`, en: `Must be HH:MM-HH:MM, got "${p}"` };
    }
    if (ta === tb) return { zh: "上下班時間不可相同", en: "Start and end can't be the same" };
    pts.push(ta, tb);
  }
  // 依 [上班, 休息開始, 休息結束, 下班] 的順序，比前一個早就是跨過午夜（+1 天）
  const order = pts.length === 2 ? pts : [pts[0], pts[1], pts[2], pts[3]];
  let day = 0, prev = null, first = null, last = null;
  for (const t of order) {
    let s = t + day;
    if (prev !== null && s < prev) { day += 86400; s += 86400; }
    if (first === null) first = s;
    prev = last = s;
  }
  if (last - first >= 86400) return { zh: "一個班不可超過 24 小時（兩段的順序要對）", en: "A shift can't be 24 hours or longer (check the order of the parts)" };
  return null;
}

/**
 * 檢查設定，回傳 [{ path, msg, en }]（msg 中文、en 英文），空陣列代表沒問題。
 * path 是欄位位置（例如 "salary.monthly"、"goals.items.0.name"），網頁用它把錯誤標在欄位上。
 */
export function validate(c) {
  const errs = [];
  const err = (path, msg, en = msg) => errs.push({ path, msg, en });
  const s = c.salary;
  if (!["monthly", "hourly"].includes(s.type)) err("salary.type", "計薪方式須為 monthly（月薪）或 hourly（時薪）", "Pay type must be monthly or hourly");
  const hourly = s.type === "hourly";
  if (hourly) {
    if (!isNum(s.hourly) || s.hourly <= 0) err("salary.hourly", "時薪須大於 0", "Hourly rate must be greater than 0");
    const anyWeekly = WEEKDAYS.some((d) => c.shifts[d].length);
    const anyDate = Object.values(c.shift_dates).some((v) => v.length);
    if (!anyWeekly && !anyDate) err("shifts", "時薪制至少要排一天班", "Hourly pay needs at least one shift");
  } else {
    if (!isNum(s.monthly) || s.monthly <= 0) err("salary.monthly", "月薪必須大於 0", "Monthly salary must be greater than 0");
    const sc = c.schedule;
    const st = parseTime(sc.start), en = parseTime(sc.end);
    if (st === null) err("schedule.start", "上班時間格式須為 HH:MM", "Start time must be HH:MM");
    if (en === null) err("schedule.end", "下班時間格式須為 HH:MM", "End time must be HH:MM");
    if (st !== null && en !== null && en <= st) err("schedule.end", "下班時間必須晚於上班時間（月薪制不支援跨日班）", "End time must be after start time (monthly pay doesn't support overnight hours)");
    const bs = sc.break_start ? parseTime(sc.break_start) : null;
    const be = sc.break_end ? parseTime(sc.break_end) : null;
    if (sc.break_start && bs === null) err("schedule.break_start", "休息開始格式須為 HH:MM", "Break start must be HH:MM");
    if (sc.break_end && be === null) err("schedule.break_end", "休息結束格式須為 HH:MM", "Break end must be HH:MM");
    if (!sc.break_start !== !sc.break_end) err("schedule.break_end", "休息起訖需同時設定或同時留空", "Set both break times or leave both empty");
    else if (bs !== null && be !== null && st !== null && en !== null && !(st <= bs && bs < be && be <= en)) {
      err("schedule.break_start", "休息時間必須落在上下班時間內，且開始早於結束", "The break must be within working hours and start before it ends");
    }
  }
  if (!isNum(s.voluntary_pension_percent) || s.voluntary_pension_percent < 0 || s.voluntary_pension_percent > 6) {
    err("salary.voluntary_pension_percent", "勞退自提率須在 0–6% 之間", "Voluntary pension must be 0–6%");
  }
  if (!isInt(s.nhi_dependents) || s.nhi_dependents < 0) err("salary.nhi_dependents", "健保眷屬人數須為 0 以上的整數", "Health-insurance dependants must be a whole number, 0 or more");
  if (c.employment.start_date && !isDate(c.employment.start_date)) err("employment.start_date", "到職日格式須為 YYYY-MM-DD", "Start date must be YYYY-MM-DD");

  for (const d of WEEKDAYS) {
    const e = shiftError(c.shifts[d]);
    if (e) err(`shifts.${d}`, e.zh, e.en);
  }
  if (c.shifts.rest_day && !WEEKDAYS.includes(c.shifts.rest_day)) err("shifts.rest_day", "休息日須為 mon–sun 其中之一", "Rest day must be one of mon–sun");
  for (const [d, spans] of Object.entries(c.shift_dates)) {
    if (!isDate(d)) err(`shift_dates.${d}`, `日期格式須為 YYYY-MM-DD，收到「${d}」`, `Date must be YYYY-MM-DD, got "${d}"`);
    const e = shiftError(spans);
    if (e) err(`shift_dates.${d}`, e.zh, e.en);
  }
  for (const k of ["labor", "nhi", "pension"]) {
    const v = c.brackets[k];
    if (!isInt(v) || v < -1) err(`brackets.${k}`, "級距須為 0（自動）、-1（不在這份工作投保）或公司申報的金額", "Use 0 (automatic), -1 (not insured through this job) or the declared amount");
  }
  if (!isInt(c.payday.day) || c.payday.day < 1 || c.payday.day > 31) err("payday.day", "發薪日須在 1–31 之間", "Payday must be 1–31");
  if (!HOLIDAY_RULES.includes(c.payday.holiday_rule)) err("payday.holiday_rule", "發薪日遇假日規則須為 before、after 或 none", "Holiday rule must be before, after or none");
  for (const k of ["extra_holidays", "extra_workdays"]) {
    c.calendar[k].forEach((d, n) => { if (!isDate(d)) err(`calendar.${k}.${n}`, `日期格式須為 YYYY-MM-DD，收到「${d}」`, `Date must be YYYY-MM-DD, got "${d}"`); });
  }
  if (!isInt(c.checkin.initial_days) || c.checkin.initial_days < 0) err("checkin.initial_days", "過去簽到天數不可為負數", "Extra check-in days can't be negative");
  const bm = c.blocks.minutes;
  if (!isInt(bm) || (bm !== 0 && (bm < 10 || bm > 240))) err("blocks.minutes", "工作區塊須為 0（關閉）或 10–240 分鐘", "Work blocks must be 0 (off) or 10–240 minutes");
  if (!MARQUEES.includes(c.display.marquee)) err("display.marquee", "跑馬燈樣式不在清單裡", "Unknown marquee style");
  if (!isInt(c.move.minutes) || c.move.minutes < 10 || c.move.minutes > 180) err("move.minutes", "久坐提醒須在 10–180 分鐘之間", "Movement reminder must be 10–180 minutes");
  c.treats.items.forEach((t, n) => {
    if (!String(t.name).trim() || !isNum(t.price) || t.price <= 0) err(`treats.items.${n}`, "每個戰利品都要有名稱，且價格大於 0", "Each treat needs a name and a price above 0");
  });
  const names = new Set();
  c.goals.items.forEach((g, n) => {
    const p = `goals.items.${n}`;
    if (!String(g.name).trim() || !isNum(g.amount) || g.amount <= 0) err(p, "每個目標都要有名稱，且金額大於 0", "Each goal needs a name and an amount above 0");
    if (names.has(g.name)) err(p, "目標名稱不可重複", "Goal names must be unique");
    names.add(g.name);
    if (!isNum(g.percent) || g.percent <= 0 || g.percent > 100) err(p, "存錢比例須在 1–100 之間（可有小數）", "Saving percentage must be 1–100");
    if (!isNum(g.saved) || g.saved < 0) err(p, "已存金額不可為負數", "Amount saved can't be negative");
    const since = g.since || c.employment.start_date;
    if (!since) err(p, "需要開始存的日期（或先填到職日）", "Needs a start date (or fill in your employment start date)");
    else if (!isDate(since)) err(p, "開始日期格式須為 YYYY-MM-DD", "Start date must be YYYY-MM-DD");
  });
  return errs;
}

// ======================================================================
// TOML 輸出（跟 config.py 的 render_toml 同樣的格式與註解）
// ======================================================================

const q = (s) => `"${String(s ?? "").replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;
const num = (v) => (isNum(v) ? String(v) : "0");
const bool = (v) => (v ? "true" : "false");
const pad = (s, w) => s + " ".repeat(Math.max(1, w - s.length)); // 讓行尾註解大致對齊
const line = (kv, comment) => (comment ? `${pad(kv, 32)}# ${comment}` : kv);

function shiftText(spans) {
  if (!spans.length) return '""';
  if (spans.length === 1) return q(spans[0]);
  return `[${spans.map(q).join(", ")}]`;
}

export function renderToml(c) {
  const s = c.salary;
  const sc = c.schedule;
  const out = [];
  out.push("# PayTick 薪秒跳 設定檔",
    "# 修改後重新執行 paytick 即生效。也可用 `paytick config` 以問答方式修改。",
    "# 這個檔案由 PayTick 網站的設定檔產生器建立。",
    "",
    "[salary]",
    line(`type = ${q(s.type)}`, "monthly 月薪制／hourly 時薪制（時薪制請填 hourly 與下方 [shifts]）"),
    line(`monthly = ${num(s.monthly)}`, "月薪（稅前經常性薪資，元）"),
    line(`hourly = ${num(s.hourly)}`, "時薪（稅前，元；時薪制使用）"),
    line(`voluntary_pension_percent = ${num(s.voluntary_pension_percent)}`, "勞退自願提繳率 0–6（%）"),
    line(`nhi_dependents = ${num(s.nhi_dependents)}`, "健保眷屬人數（計費最多 3 人）"),
    "",
    "[employment]",
    line(`start_date = ${q(c.employment.start_date)}`, "到職日 YYYY-MM-DD，留空代表全月在職"),
    "",
    "[shifts]",
    '# 時薪制的每週班表（[salary] type = "hourly" 時使用）。"" = 不上班；',
    '# 中間有休息就寫兩段，例如 ["09:00-12:00", "13:00-18:00"]（休息不計薪）。',
    ...WEEKDAYS.map((d) => `${d} = ${shiftText(c.shifts[d])}`),
    line(`holiday_work = ${bool(c.shifts.holiday_work)}`, "國定假日照班表上班（工資加倍）；false = 放假、工資照給"),
    line(`rest_day = ${q(c.shifts.rest_day)}`, "休息日（例如 \"sun\"）：這天上班算休息日加班（1.34／1.67／2.67 倍）"),
    "",
    "[shift_dates]",
    '# 指定日期的班表，蓋過上面的每週班表；"" = 那天不上班。例如加班、換班、臨時請別人代班。',
    "# 也可用 `paytick shift set 2026-12-24 17:00-22:00`、`paytick shift off 日期`、`paytick shift clear 日期`。",
    ...Object.keys(c.shift_dates).sort().map((d) => `${q(d)} = ${shiftText(c.shift_dates[d])}`),
    "",
    "[schedule]",
    "# 月薪制的上下班時間（時薪制改看上面的 [shifts]）",
    line(`start = ${q(sc.start)}`, "上班時間 HH:MM"),
    line(`end = ${q(sc.end)}`, "下班時間 HH:MM（不支援跨日班）"),
    line(`break_start = ${q(sc.break_start)}`, "休息開始，不休息請留空 \"\""),
    line(`break_end = ${q(sc.break_end)}`, "休息結束，不休息請留空 \"\""),
    "",
    "[brackets]",
    "# 公司實際申報的級距（元）。0 = 依月薪自動對應分級表；-1 = 不在這份工作投保（例如健保依附家人）。",
    "# 時薪制會自動使用勞保的部分工時級距；健保沒有部分工時級距（最低一級為最低工資）。",
    line(`labor = ${num(c.brackets.labor)}`, "勞保投保薪資"),
    line(`nhi = ${num(c.brackets.nhi)}`, "健保投保金額"),
    line(`pension = ${num(c.brackets.pension)}`, "勞退月提繳工資"),
    "",
    "[payday]",
    line(`day = ${num(c.payday.day)}`, "每月發薪日 1–31，當月無此日取月底"),
    line(`holiday_rule = ${q(c.payday.holiday_rule)}`, "遇假日：before 提前 / after 順延 / none 不調整"),
    "",
    "[calendar]",
    "# 公司自訂放假日或上班日，格式 YYYY-MM-DD；會覆蓋政府行事曆。",
    `extra_holidays = [${[...c.calendar.extra_holidays].sort().map(q).join(", ")}]`,
    `extra_workdays = [${[...c.calendar.extra_workdays].sort().map(q).join(", ")}]`,
    "",
    "[checkin]",
    line(`auto = ${bool(c.checkin.auto)}`, "上班日開啟儀表板時自動簽到"),
    line(`initial_days = ${num(c.checkin.initial_days)}`, "到職日前或另外要加計的簽到天數"),
    "",
    "[blocks]",
    "# 工作區塊：把上午、下午各切成幾段，一次只要專心完成「這一段」。",
    line(`minutes = ${num(c.blocks.minutes)}`, "每段幾分鐘（10–240），0 = 不顯示"),
    "",
    "[display]",
    line(`mini = ${bool(c.display.mini)}`, "啟動時使用迷你模式（儀表板按 m 切換）"),
    "# 跑馬燈樣式（儀表板按 s 切換）：coin 金幣、fish 魚群、spiral 螺旋、rainbow 彩虹、",
    "# wave 波浪、ecg 心電圖、stars 星空、text 自訂文字",
    `marquee = ${q(c.display.marquee)}`,
    line(`marquee_text = ${q(c.display.marquee_text)}`, 'marquee = "text" 時捲動的文字'),
    line(`easter_eggs = ${bool(c.display.easter_eggs)}`, "隨機彩蛋（吉利數字、特別時刻、隨機小語）"),
    "",
    "[move]",
    "# 久坐提醒：連續上班幾分鐘就提醒起來動一動；午休、下班自動歸零，儀表板按空白鍵表示「我動過了」。",
    `enabled = ${bool(c.move.enabled)}`,
    line(`minutes = ${num(c.move.minutes)}`, "坐多久提醒一次（10–180 分鐘）"),
    line(`bell = ${bool(c.move.bell)}`, "提醒時終端機嗶一聲"),
    "",
    "[treats]",
    "# 戰利品里程碑：把今日累積換算成「賺到了什麼」。順序不拘，會自動依價格排序。",
    '# icon 可留空 ""（若終端機的 emoji 對不齊）。',
    `enabled = ${bool(c.treats.enabled)}`,
    "items = [",
    ...c.treats.items.map((t) => `  { name = ${q(t.name)}, price = ${num(t.price)}, icon = ${q(t.icon)} },`),
    "]",
    "",
    "[goals]",
    "# 存錢目標：每天實領的 percent% 存進這個目標，從 since 那天開始算；saved 是 since 之前已經存的。",
    "# 多個目標各自獨立；儀表板顯示清單中第一個還沒達成的，按 g 看全部。",
    `enabled = ${bool(c.goals.enabled)}`,
    "items = [",
    ...c.goals.items.map((g) => `  { name = ${q(g.name)}, amount = ${num(g.amount)}, percent = ${num(g.percent)}, `
      + `since = ${q(g.since || c.employment.start_date)}, saved = ${num(g.saved)}, icon = ${q(g.icon)} },`),
    "]",
    "");
  return out.join("\n");
}
