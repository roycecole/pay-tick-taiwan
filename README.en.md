# PayTick 薪秒跳

[![Latest release](https://img.shields.io/github/v/release/roycecole/pay-tick-taiwan)](https://github.com/roycecole/pay-tick-taiwan/releases/latest)
[![CI](https://github.com/roycecole/pay-tick-taiwan/actions/workflows/ci.yml/badge.svg)](https://github.com/roycecole/pay-tick-taiwan/actions/workflows/ci.yml)

[繁體中文](README.md) · **English** · 🌐 [Website](https://paytick.shyetech.com/) · 🛠️ [Online config builder](https://paytick.shyetech.com/config.html)

A terminal dashboard that shows how much you've earned at work so far, updating live. PayTick takes your monthly salary,
subtracts Taiwan's labour insurance, employment insurance, National Health Insurance and voluntary pension contributions,
and turns the take-home pay into a per-second rate that ticks up while you work. It also counts down to payday and the
weekend, handles leave deductions, tracks savings goals, and reminds you to get up and move.

> 🌐 **Try it and download: <https://paytick.shyetech.com/>**
> See a live demo, download offline packages for Windows, macOS and Linux, or build your config file right in the browser.

> The on-screen interface is in Traditional Chinese. See the [glossary](#on-screen-glossary) below for what each label means.

```
╭──────────────────────────────────────────────────────────────╮
│ 💰 PayTick 薪秒跳               2026-11-27 (五) 14:30:00.000 │
│ 狀態：上班中・下午                 09:00-18:00 休12:00-13:00 │
│ $  ·  ¢  ·  $  ·  ¢  ·  $  ·  ¢  ·  $  ·  ¢  ·  $  ·  ¢  ·   │
│ 每秒賺              +NT$ 0.0635 每毫秒 0.000063              │
│ 今日累積         NT$ 1,027.9285                              │
│ 目前累積        NT$ 35,749.0714 11 月計薪 21 天              │
│ 本月預期             NT$ 38,376 實質月薪，未請假             │
│ 上月實領             NT$ 38,376 10 月全月 · 計薪 20 天       │
│ 累計簽到日                 1 天                              │
│ 今日進度   ███████████████████████░░░░░░░░░░░░░░░░░░   56.2% │
│ 工作區塊   ███┊█▅░░░            第 5/8 段  剩 30:00          │
│ 午休       ✓ 已休息             12:00–13:00                  │
│ 久坐提醒   再 10:00             已坐 40 分 · 空白鍵 = 動過了 │
│ 今日戰利品 🍣 藏壽司 ×1         已解鎖 6/8                   │
│ 下一個     ██▋░░░░░░░░░ 🎮 遊戲片  再 3時22分                │
│ 存錢目標   ✈️ 日本旅行          還要 111 天 · 2027/5/17      │
│ 已存       █▋░░░░░░░░░░ 14.2996%  NT$ 7,149 / 50,000         │
│ ──────────────────────────────────────────────────────────── │
│ 距離發薪日                 7 天 (2026-12-04)                 │
│ 發薪日倒數    6 天 09:30:00.000                              │
│ 發薪週期   ███████████████████████████████▉░░░░░░░░░   77.9% │
│ 放假倒數      0 天 03:30:00.000 11/28（六）起放 2 天         │
│ 下個連假                  28 天 行憲紀念日連假 12/25 起 3 天 │
│                                         paytick.shyetech.com │
╰── l 請假·w 週·y 年·g 目標·m 迷你·s 跑馬燈·空白 動過·q 離開 ──╯
```

```
Take-home pay  = salary − labour ins. − employment ins. − health ins. − voluntary pension
Hourly rate    = take-home pay ÷ workdays this month ÷ hours per day
Per-second     = hourly rate ÷ 3600
```

## Features

- **Live pay**: earned per second, earned today, earned this month and expected take-home pay, refreshed 30 times a second while you work, plus last month's take-home pay to check against your payslip.
- **Monthly or hourly pay**: a monthly salary, or hourly pay for part-time and shift work (weekly shift pattern, paid or double-paid public holidays).
- **Taiwan rules**: 2026/2027 insurance and pension brackets, public holidays and make-up workdays, payday moved earlier or later when it falls on a holiday, and pro-rated pay for your first month.
- **Leave**: annual, personal, sick and official leave, full day or half day, with automatic pay deductions.
- **Sense of time**: work blocks, lunch countdown, time until you clock off, until the weekend, until the next long weekend, and until payday.
- **Small goals**: treat milestones (how many bowls of ramen today paid for) and savings goals (how many days until that trip to Japan).
- **Week and year views**: what you earned each day this week and each month this year.
- **Movement reminders**: a nudge to stand up every 50 minutes of sitting.
- **Fun extras**: 8 marquee styles, a mini mode, random easter eggs.
- **Fully offline**: never connects to the internet, with offline install packages for Windows, macOS and Linux.

---

## Quick start

### 1. Install

Pick one way to use it:

**0. Web app (nothing to install or download)**

Open <https://paytick.shyetech.com/app.html>, create your settings with the form (or open your `config.toml`, or try the example), and you get the same dashboard as the app.

- The calculation runs in your browser using **the very same Python** as the app (through [Pyodide](https://pyodide.org/)), so insurance deductions, hourly overtime, leave and the holiday calendar come out identical.
- Your settings, leave and check-ins stay in this browser (localStorage) and are never uploaded. To move to another computer, press "Export config" and take the `config.toml` with you.
- The first visit downloads about 14 MB for the engine; after that it comes from the cache, works offline, and can be added to a phone's home screen.
- Available now: live pay and countdowns, treats, savings goals, move reminders, leave, breakdown and payslip check. Week/year views and mini mode are still app-only, and the dashboard text is Chinese only for now.

**A. Double-click app (easiest: no Python, no internet)**

Download the file for your computer from the [Releases](https://github.com/roycecole/pay-tick-taiwan/releases/latest) page:

| Computer | File |
| --- | --- |
| Windows 10 / 11 (64-bit) | `PayTick-windows.exe` |
| Mac (M1/M2/M3/M4) | `PayTick-mac-apple-silicon.zip` |
| Mac (Intel) | `PayTick-mac-intel.zip` |

- **Windows**: double-click `PayTick.exe`. If a blue "Windows protected your PC" box appears, click "More info" → "Run anyway".
- **Mac**: unzip to get `PayTick.app` (you can drag it to Applications). The first time, **right-click → Open**, then click Open again; after that, a plain double-click works.
- The first run asks a few questions to create your settings; after that, every double-click shows the dashboard, and `q` quits. The config lives at `%APPDATA%\paytick\config.toml` on Windows and `~/.config/paytick/config.toml` on Mac.
- These apps don't carry a paid developer signature, so the system warns you the first time. They never go online, and the source is in this repository — you can build them yourself (see Development).
- Prefer commands? Run it from a terminal with arguments, for example `PayTick.exe verify 28887` on Windows or `PayTick.app/Contents/Resources/PayTick/PayTick verify 28887` on Mac.

**B. Offline package (needs Python 3.11+, no internet)**

For people who want a pip install or to modify the code. You need **Python 3.11 or newer** ([download Python](https://www.python.org/downloads/); on Windows, tick "Add python.exe to PATH" during setup). Download the zip for your computer from the same Releases page:

| Computer | File |
| --- | --- |
| Windows (64-bit) | `paytick-windows-amd64.zip` |
| Mac (M1/M2/M3/M4) | `paytick-macos-arm64.zip` |
| Mac (Intel) | `paytick-macos-x86_64.zip` |
| Linux (x86_64) | `paytick-linux-x86_64.zip` |

Unzip it, then:
- **Windows**: double-click `install.bat`. When it finishes, run `paytick.bat` in the same folder.
- **macOS/Linux**: open a terminal in the folder, run `bash install.sh`, then start it with `./paytick`.

**C. From source**

```bash
git clone https://github.com/roycecole/pay-tick-taiwan.git
cd pay-tick-taiwan
python3 -m venv .venv
.venv/bin/pip install -e .
```

Windows (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\pip install -e .
```

Then run `.venv/bin/paytick` (Windows: `.venv\Scripts\paytick`), or activate the venv first (`source .venv/bin/activate`; on Windows `.venv\Scripts\activate`) and just type `paytick`.

### 2. First run: enter your salary and hours

```bash
paytick
```

The first run asks a few questions and creates your config file: start date, pay type (monthly or hourly), salary or hourly rate and shifts, working hours, lunch break,
voluntary pension rate, health-insurance dependants, payday and so on. Press Enter to accept a default when you're not sure.
The config file is saved to:

- macOS/Linux: `~/.config/paytick/config.toml`
- Windows: `%APPDATA%\paytick\config.toml`

You can also use the [online config builder](https://paytick.shyetech.com/config.html): fill in the form and save `config.toml` to the location above.
It can open an existing config to edit it too (handled entirely in your browser, never uploaded).

To change settings later, run `paytick config` to go through the questions again, or edit the file in any text editor
(`paytick config --path` tells you where it is). Every option is explained in [config.example.toml](config.example.toml).

### 3. Everyday use

Start `paytick` when you get to work and leave it open. The keys you'll use most:

| Key | What it does |
| --- | --- |
| `l` | Leave: pick a date on the calendar and press Enter; `t` changes the leave type, `h` switches full day / morning / afternoon |
| `w` / `y` | What you earned this week / this year |
| `g` | Savings goals |
| `m` | Mini mode (just 6 lines, good for a corner of the screen) |
| `s` | Next marquee style |
| Space | After a movement reminder, press it once you've moved to restart the timer |
| `q` | Quit |

### 4. Things to try

```bash
paytick breakdown                                      # how your pay is calculated: insurance, pension, daily/hourly/per-second rates
paytick verify 28887                                   # check a payslip against the tool (last month; --month 2026-11 for another)
paytick goals add 日本旅行 50000 --percent 20 --icon ✈️   # save 20% of each day's take-home pay for a Japan trip
paytick --at "2026-12-31 17:59:50"                      # pretend it's a different time (watch the last seconds of the year)
paytick --mini --marquee fish                           # mini mode with the fish marquee
```

> **Tip**: on Windows, use **Windows Terminal** (built into Windows 11) for the best Chinese, emoji and animation support.
> If emoji don't line up, set `icon = ""` in the config file.

### 5. Uninstall

PayTick doesn't change system settings, your PATH or the registry. Everything lives in two places: **the program** and **your settings and records**.

**① Remove the program** (depending on how you installed it)

| Installed with | How to remove it |
| --- | --- |
| Double-click app | Delete `PayTick.exe` (Windows) or `PayTick.app` (Mac). Nothing else was installed |
| Offline package | Delete the whole unzipped folder (its `venv` and `paytick.bat` / `paytick` go with it) |
| From source | Delete the project folder; to remove only the package and keep the source, run `.venv/bin/pip uninstall paytick` (Windows: `.venv\Scripts\pip uninstall paytick`) |
| pip in another environment | `pip uninstall paytick` |

**② Delete your settings and records** (salary, check-ins, leave and savings goals are stored here; skip this step if you might come back)

Find the location first:

```bash
paytick config --path
```

Delete the whole folder (**back it up first**; this can't be undone):

```bash
rm -rf ~/.config/paytick
```

Windows (PowerShell):

```powershell
Remove-Item -Recurse -Force "$env:APPDATA\paytick"
```

If you keep your config somewhere else (a `paytick.toml` in some folder, or a path given with `--config` or the `PAYTICK_CONFIG` environment variable),
also delete that `paytick.toml` and the `checkins.json`, `leaves.json` and `data/` next to it.

---

## On-screen glossary

| Label | Meaning |
| --- | --- |
| 狀態 | Status: 上班前 before work · 上班中・上午/下午 working, morning/afternoon · 休息時間 break · 已下班 finished for the day · 請假 on leave |
| 每秒賺 | Earned per second right now (0 outside working hours) |
| 今日累積 | Earned today |
| 目前累積 | Earned this month so far |
| 本月預期 | Expected take-home pay this month (after leave deductions) |
| 上月實領 | Last month's take-home pay, worked out the same way, to check against your payslip (hidden if you hadn't started yet) |
| 累計簽到日 | Days checked in |
| 今日進度 | Progress through today's working hours |
| 工作區塊 | Work blocks: the morning and afternoon split into chunks (default 60 minutes) |
| 午休 | Lunch break countdown |
| 久坐提醒 | Movement reminder: time until the next nudge, and how long you've been sitting |
| 今日戰利品 / 下一個 | Treats today paid for / the next treat and how long until you've earned it |
| 存錢目標 / 已存 | Savings goal / amount saved so far, with the estimated finish date |
| 距離發薪日 / 發薪日倒數 | Days until payday / countdown to payday |
| 發薪週期 | Progress through the current pay cycle |
| 放假倒數 | Time until your next day off starts (usually Friday evening) |
| 下個連假 | Days until the next long weekend (3+ days off) |

---

## Commands

| Command | What it does |
| --- | --- |
| `paytick` | Live dashboard (30 frames a second, millisecond precision, animations, keyboard controls) |
| `paytick --mini` / `--full` | Mini mode / full dashboard |
| `paytick --marquee fish` | Choose the marquee style |
| `paytick --fps 60` / `--no-anim` | Change the refresh rate / turn animations off |
| `paytick --once` | Print the dashboard once and exit |
| `paytick --at "2026-11-27 14:30:00" --once` | Calculate as if it were a given time |
| `paytick breakdown` | Deductions, leave deductions, expected take-home pay, and daily/hourly/per-second rates |
| `paytick verify AMOUNT` | Check a payslip: AMOUNT is the take-home pay on it (last month by default, `--month YYYY-MM` for another). A match shows ✓; otherwise it lists likely causes, such as a deduction the company skipped, a different bracket or number of dependents, leave not deducted, or a gap of exactly whole days or hours |
| `paytick week` / `paytick year` | Print the week view / year view |
| `paytick goals` | Savings goal progress and estimated finish dates |
| `paytick goals add 日本旅行 50000 -p 20 --icon ✈️` | Add a savings goal (`--saved` amount already saved, `--since` start date) |
| `paytick goals remove 日本旅行` | Remove a savings goal |
| `paytick shift` | Hourly pay: upcoming shifts (`set` a date, `off` for a day off, `clear` to go back to the weekly pattern) |
| `paytick checkin` | Check in manually (once a day) |
| `paytick config` | Create or change settings by answering questions (`--show` prints it, `--path` prints its location) |

Every command accepts `--config PATH` (`-c`) to use a specific config file, and `--help`.

## Config file

PayTick looks for a config file in this order: the `--config` option → the `PAYTICK_CONFIG` environment variable →
`paytick.toml` in the current folder → `~/.config/paytick/config.toml` (Windows: `%APPDATA%\paytick\config.toml`).
If none exists, running `paytick` starts the setup questions.

See [config.example.toml](config.example.toml) for every field (comments are in Chinese). The same folder also holds:

| File | Contents |
| --- | --- |
| `checkins.json` | Check-in history |
| `leaves.json` | Leave days (edit with `l` on the dashboard) |
| `data/` | Your own rate and calendar files (optional, see "About the data") |

These files contain salary information, so PayTick makes them readable and writable only by you.

| Section | What it controls |
| --- | --- |
| `[salary]` | Pay type (monthly/hourly), monthly salary or hourly rate, voluntary pension % (0–6), health-insurance dependants |
| `[shifts]` | Weekly shift pattern for hourly pay, and whether you work public holidays |
| `[employment]` | Start date (first month is pro-rated) |
| `[schedule]` | Start and end of the working day and lunch break (monthly pay) |
| `[brackets]` | Insurance brackets your employer actually declared (0 = work it out from the pay, -1 = not insured through this job) |
| `[payday]` | Payday and whether it moves earlier or later on holidays |
| `[calendar]` | Extra company holidays and workdays |
| `[checkin]` | Automatic check-in |
| `[blocks]` | Work block length in minutes (0 = off) |
| `[display]` | Mini mode, marquee style and text, easter eggs |
| `[move]` | Movement reminder interval and terminal bell |
| `[treats]` | Treat milestones |
| `[goals]` | Savings goals |

## Keyboard and leave

On the dashboard:

| Key | What it does |
| --- | --- |
| `l` | Open the leave calendar |
| `w` | Week view |
| `y` | Year view |
| `g` | Savings goals |
| `m` | Switch between mini mode and the full dashboard |
| `s` | Next marquee style |
| Space | Movement reminder: "I've moved", restart the timer |
| `q` / Ctrl+C | Quit |

Your choices for `m` and `s` are saved to `[display]` in the config file (only that line changes; everything else, including comments, is kept) and used next time.

In the leave calendar:

| Key | What it does |
| --- | --- |
| ← → ↑ ↓ | Move between days (↑↓ moves a week) |
| `[` `]` / PgUp PgDn | Previous / next month |
| `t` / `1`–`4` | Leave type: 特休 annual, 事假 personal, 病假 sick, 公假 official |
| `h` | Full day, morning or afternoon (½ on the calendar means half a day) |
| Enter / Space | Set leave; press again with the same type and half to remove it |
| Del / Backspace | Remove leave |
| Esc / `l` / `q` | Back to the dashboard |

Leave is saved in `leaves.json` next to the config file, which you can also edit by hand:
`{"2026-12-03": "事假", "2026-12-10": {"type": "病假", "half": "上午"}}`.

One day's wage for deductions is the monthly salary ÷ 30, and half a day counts as 0.5. Annual and official leave are
paid, sick leave is half paid and personal leave is unpaid (your company's rules take precedence).

A half day is split at the lunch break (morning = start of work to start of lunch, afternoon = end of lunch to end of work),
or at the midpoint of the day if there's no lunch break. The pay for the half you're on leave is added at the start of
the day; the other half accumulates second by second as usual.

- **本月預期 (expected this month)**: take-home pay minus leave deductions.
- **上月實領 (last month)**: last month's take-home pay from the same settings, including last month's leave, so you can check it against what was paid in. It's hidden if you hadn't started yet, and says 到職起 (from start date) if you started that month.
- Leave days don't tick up: the whole day's pay (daily rate minus deduction) is added at once, so at the end of the month "earned this month" equals "expected this month".
- Full days of leave don't count as check-in days; half days still do, because you worked the other half.

## Hourly pay (part-time and shift workers)

If you're paid by the hour, choose `hourly` when you run `paytick config`, or write in the config file:

```toml
[salary]
type = "hourly"
hourly = 200                       # hourly rate before deductions

[shifts]
mon = "10:00-15:00"                # one stretch
wed = "10:00-15:00"
sat = ["09:00-12:00", "13:00-18:00"]   # two stretches with an unpaid hour in between
holiday_work = false               # public holidays: false = day off with pay / true = you work at double pay

[brackets]
labor = 11100                      # labour-insurance wage your employer declared (enter part-time brackets as declared)
nhi = -1                           # -1 = not insured through this job (e.g. covered as a family dependant)
```

- **Which days are workdays**: whatever `[shifts]` says, weekends included. Days without a shift show 沒排班 ("no shift").
- **Earned per second** = hourly rate × take-home share ÷ 3600. The take-home share is (this month's scheduled pay − insurance and voluntary pension) ÷ scheduled pay,
  which spreads the fixed monthly deductions evenly over every paid second, so at the end of the month "earned this month" equals "expected take-home pay".
- **A public holiday on a shift day** is a paid day off by default: that day's pay is added at the start of the day. With `holiday_work = true` you work it and earn double per second.
- **Leave** is based on that day's scheduled pay: personal leave removes the whole shift's pay, sick leave half, and annual and official leave are paid. Half days are split at the break or the middle of the shift.
- **First month**: scheduled pay already only counts shifts from your start date, so it isn't pro-rated again; insurance and pension are still pro-rated by days employed.
- `paytick breakdown` lists this month's shift days, hours, public holidays, deductions and take-home hourly rate.

### Overtime, rest days and public holidays

| Situation | Multiplier (Labour Standards Act; 1.34/1.67 is the usual payroll rounding) |
| --- | --- |
| Normal shift day | first 8 hours ×1, hours 9–10 ×1.34, after that ×1.67 |
| Working your rest day (`rest_day`) | first 2 hours ×1.34, hours 3–8 ×1.67, after that ×2.67 |
| Working a public holiday | first 8 hours ×2, then normal overtime |
| Public holiday off (on a shift day) | scheduled hours ×1, paid (no overtime premium, since you didn't work) |

When you reach overtime mid-shift, "earned per second" speeds up and shows "⏫ 加班 ×1.34" (overtime ×1.34). A day longer than 12 hours shows a warning (the legal maximum).

```toml
[shifts]
sat = "08:00-19:00"     # 11 hours: the last 3 are overtime
rest_day = "sun"        # your rest day: working it counts as rest-day overtime
```

### Shifts on specific dates (overtime, swaps, covering)

```bash
paytick shift                                     # the next 14 days: hours, pay before deductions, holidays, overtime
paytick shift set 2026-12-24 17:00-22:00          # a shift on a specific date (even if you're not normally on)
paytick shift set 2026-12-27 09:00-12:00 13:00-19:00   # two stretches with a break in between
paytick shift off 2026-12-28                      # not working that day
paytick shift clear 2026-12-24                    # back to the weekly pattern
```

These are saved under `[shift_dates]` in the config file, which you can also edit. A shift you schedule on a public holiday is worked at double pay.

### Night shifts

If the end time is earlier than the start time, it's a night shift: `fri = "22:00-06:00"` runs from Friday night to Saturday morning.
A shift belongs to **the day it starts**: after midnight, today's earnings, progress and the clock-off countdown carry on from that shift and only switch to the new day once it ends, even if you open PayTick in the early hours. The status shows 上班中・夜班 (on night shift).

### Insurance brackets

- **Labour insurance**: hourly pay automatically uses the part-time brackets (11,100, 12,540, 13,500 … 28,590, as published by the Bureau of Labor Insurance); pay above 28,590 but below the minimum wage uses the first full bracket.
- **Health insurance**: there are no part-time brackets; the lowest is the minimum wage (29,500 in 2026). If you're covered as a family dependant, set `nhi = -1`.
- **Pension**: the table already starts at 1,500 and follows your actual pay.
- If your employer declared different amounts, enter them under `[brackets]` as before.

## Treat milestones

Turns what you've earned today into things you could buy, so the day becomes a series of small goals that are always close:

```
今日戰利品 💆 按摩 ×1           已解鎖 6/8
下一個     ████████▊░░░ 🎮 遊戲片  再 29分01秒
```

- **今日戰利品 (today's treat)**: the most expensive treat today's pay covers, and how many of it.
- **下一個 (next)**: the cheapest treat you can't afford yet, a progress bar, and how long until you can. Once everything is unlocked, the target becomes "one more" of the most expensive treat.
- If you can't reach the next treat before the end of the day, it says 今天到不了 ("not today") rather than leaving you waiting.
- Each unlock shows a 3-second 🎉 banner on the marquee line.

Customise the list under `[treats]` (any order, sorted by price automatically; `enabled = false` turns it off):

```toml
[treats]
enabled = true
items = [
  { name = "珍奶", price = 65, icon = "🧋" },
  { name = "日本機票", price = 12000, icon = "🛫" },
]
```

## Work blocks, lunch and status

```
狀態：上班中・上午
工作區塊   ██▃░┊░░░░░           第 3/9 段  剩 45:00
午休       1:15:00 後           12:00–13:00 休 60 分鐘
```

- **Status** changes through the day: before work → working (morning) → break → working (afternoon) → finished. While on leave it shows the leave type. Without a lunch break, the day is split into morning and afternoon at its midpoint.
- **Work blocks**: the morning and afternoon are each cut into `[blocks] minutes`-minute chunks (default 60, 0 = off). █ done, ▁▂…▇ in progress (taller = closer to done), ░ not started, ┊ is lunch. A leftover of at least half a block becomes its own block; anything shorter joins the previous one. On a half day only the half you work is split.
- **Lunch**: counts down to lunch, then to the end of lunch, then shows ✓ 已休息 ("done"). Days with afternoon leave have no lunch break (you finish at noon).
- **Banners**: starting work, finishing each block, lunch, the afternoon start and clocking off each show a 3-second message on the marquee line (e.g. "✅ 完成第 2/9 段！站起來動一動、喝口水" — block 2/9 done, stand up and have some water).
- Pay only accrues while working, and milliseconds and animations only show then; during breaks the per-second rate is 0.

## Movement reminders

Every 50 minutes of continuous work, PayTick reminds you to get up:

```
久坐提醒   再 10:00             已坐 40 分 · 空白鍵 = 動過了
```

- When the time comes, a stretch suggestion appears on the marquee line (walk around, roll your neck, look 20 seconds into the distance… they take turns), and the row turns orange with 🧍 該起來動了！ ("time to get up!").
- Once you've moved, press **Space** to restart the timer. If you don't, the alert clears after 2 minutes and reminders keep their usual rhythm.
- Lunch, the end of the day and leave reset the timer; it starts again when the afternoon starts.
- If you open PayTick part-way through a session, it counts from when the morning or afternoon started, so you don't get a reminder straight away. If the computer was asleep, only one missed reminder is shown.
- The timer keeps running while the week, year, goals or leave screens are open.

```toml
[move]
enabled = true
minutes = 50     # remind after this many minutes of sitting (10–180)
bell = false     # true: the terminal beeps with each reminder
```

## Savings goals

Put part of each day's take-home pay towards a goal and see how long until you get there:

```bash
paytick goals add 日本旅行 50000 --percent 20 --icon ✈️
```

This puts 20% of each day's take-home pay towards 日本旅行 (Japan trip), starting today. You can also write goals in the config file:

```toml
[goals]
enabled = true
items = [
  { name = "日本旅行", amount = 50000, percent = 20, since = "2026-11-01", saved = 0, icon = "✈️" },
  { name = "新筆電", amount = 42000, percent = 10, since = "2026-01-01", saved = 15000, icon = "💻" },
]
```

| Field | Meaning |
| --- | --- |
| `amount` | Target amount |
| `percent` | Share of each day's take-home pay put towards this goal (1–100, decimals allowed) |
| `since` | Date to start counting from; defaults to your start date |
| `saved` | Amount already saved before `since` (optional) |

- **Saved** = `saved` + `percent`% × take-home pay earned since `since`. Past workdays count as full days (less on leave days), and today counts live.
- **Estimated finish date**: adds up upcoming workdays one at a time, looking at most 5 years ahead.
- Goals are independent; their percentages don't need to add up to 100%.
- The dashboard shows the first goal in the list you haven't reached; press `g` to see them all, with the amount left and how many hours of work that is.
- A banner appears each time a goal passes another 10% and when it's reached.
- This is an estimate of "what if I saved this much every day". It isn't connected to your bank; adjust `saved` to match your real savings.
- `[goals] enabled = false` hides goals from the dashboard (`g` still shows them).

## Days off and long weekends

```
放假倒數      0 天 03:00:00.000 11/28（六）起放 2 天
下個連假                  28 天 行憲紀念日連假 12/25 起 3 天
```

- **放假倒數 (days off in)**: time until you clock off on the last workday before your next days off (usually Friday evening). After that it shows 🎉 開始放假！ ("time off!"); during days off it shows how many are left and when you're back.
- **下個連假 (next long weekend)**: days until the next run of 3 or more days off, named after the public holiday (e.g. Lunar New Year, 228, National Day).
- Weekends, public holidays, company holidays and your full days of leave all count as days off, so taking Friday off turns the weekend into a long weekend.
- With afternoon leave on the last workday, the countdown ends at noon.
- It looks about a year ahead; years without calendar data only count weekends.

## Start date

With `[employment] start_date` set:
- In your first month, salary, labour insurance, employment insurance and voluntary pension are pro-rated by calendar days employed ÷ 30; health insurance is charged for the full month if you're insured at month end.
- In your first month, the daily rate and "earned this month" only use workdays from your start date.
- Workdays from your start date up to yesterday count as check-in days automatically.

## Week and year views

Press `w` or `y` on the dashboard (or run `paytick week` / `paytick year` to print them once).

```
╭─────────────────────────── 週檢視 ───────────────────────────╮
│ 2026 年第 48 週　11/23 – 11/29                               │
│                                                              │
│   11/23 一 上班               NT$ 1,827 ████████████████     │
│   11/24 二 上班               NT$ 1,827 ████████████████     │
│   11/25 三 上班               NT$ 1,827 ████████████████     │
│   11/26 四 上班               NT$ 1,827 ████████████████     │
│ ▶ 11/27 五 上班              NT$ 399.75 ███▌░░░░░░░░░░░░     │
│   11/28 六 假日                       —                      │
│   11/29 日 假日                       —                      │
│                                                              │
│ 本週已賺 NT$ 7,709.46　預期 NT$ 9,137                        │
│ 本週進度 █████████████████████████▎░░░░  84.4%　上班 4/5 天  │
╰─ ←→ 換週 · Home 回到現在 · y 年檢視 · g 存錢目標 · Esc 返回 ─╯
```

- **Week view**: Monday to Sunday, with each day's status (work, holiday name, leave type, not yet employed) and amount. Past workdays show what you actually earned, today (▶) updates every second, and future workdays are estimates (grey).
- **Year view**: workdays, days of leave and take-home pay for each month. Past months use the full month's expected pay, this month uses earnings so far, and future months are estimates (grey); months before you started show 未到職 ("not yet employed").
- Keys: `←` `→` (or `[` `]`) for the previous/next week or year; `Home` returns to now; `w`, `y` and `g` switch views; `Esc`, `q` or the same key again goes back to the dashboard.
- The year view only counts your regular monthly salary, not bonuses or overtime.

## Mini mode

```
╭─ 💰 PayTick ─────────────────────────────────────────────────╮
│ 狀態：上班中・上午              2026-11-27 (五) 10:45:00.000 │
│ 今日 NT$ 399.7499                                +NT$ 0.0635 │
│ $  ·  ¢  ·  $  ·  ¢  ·  $  ·  ¢  ·  $  ·  ¢  ·  $  ·  ¢  ·   │
│ 工作 █▇░┊░░░░░      第 2/8 段  剩 15:00         下班 7:15:00 │
╰───────────────── m 完整 · s 跑馬燈 · q 離開 ─────────────────╯
```

Just 6 lines, handy in the corner of a split terminal. The bottom-right corner shows one thing depending on the time:
the rest of lunch during lunch, the countdown to clocking off on workdays, otherwise days until payday. Banners still appear on the marquee line.

Start with `paytick --mini` (or `--full`); otherwise `[display] mini` in the config file decides.

## Marquee styles

| Name | Style | Looks like |
| --- | --- | --- |
| `coin` | 💰 coins (default) | `$  ·  ¢  ·  $  ·  ¢` |
| `fish` | 🐟 fish | `><(((*>      ><>    ~` swimming right |
| `spiral` | 🌀 spiral | `|/-\|/-\` every cell spinning |
| `rainbow` | 🌈 rainbow | `━━━━━━` colours flowing right |
| `wave` | 🌊 wave | `▁▂▃▄▅▆▇█▇▆▅▄▃▂` |
| `ecg` | 💓 heartbeat | `────╱╲╱╲──╲╱────` |
| `stars` | ✨ stars | `· + * +` twinkling in place |
| `text` | 💬 your own text | scrolls `[display] marquee_text` (Chinese is fine) |

Press `s` on the dashboard to cycle through them, or start with `paytick --marquee fish`. The marquee only moves while you're working; otherwise it stands still in grey.

```toml
[display]
mini = false
marquee = "text"
marquee_text = "Almost the weekend"
```

## Random easter eggs

Now and then a 5-second surprise appears on the marquee line while you work:

| Type | When | Example |
| --- | --- | --- |
| Special moments | 11:11:11, 12:34:56, 13:14, 15:00 (TGIF on Fridays) | 💍 13:14 一生一世，跟這份工作嗎？ (13:14 sounds like "forever" in Chinese) |
| Lucky numbers | Today's earnings pass 520, 666, 888, 1314, 1688 or the current year | 🍀 今日累積 888 元，發發發！ |
| Monthly milestones | This month's earnings pass each NT$ 10,000 | 🎊 本月累積突破 NT$ 30,000！ |
| Random lines | About a 30% chance every 10 minutes while working, using your current pay rate | 🚽 帶薪上廁所 5 分鐘 = NT$ 29.55 (a paid 5-minute bathroom break) |
| Lucky coin | A rare kind of random line | ✨ 幸運金幣出現！ |
| Secret code | Type `↑ ↑ ↓ ↓ ← → ← → b a` on the dashboard | Unlocks a hidden 🦄 unicorn marquee |

- The randomness comes from the date and time slot, so the same slot always gives the same egg; restarting won't draw a new one.
- Other banners (block finished, lunch, treat unlocked) take priority.
- Eggs you missed while PayTick was closed or the computer was asleep aren't shown late.
- The hidden marquee isn't saved; press `s` to go back to a normal style.
- Turn them off with `[display] easter_eggs = false`.

## Animations

While you're working: a spinning indicator, a pulsing per-second figure and border, the marquee, a shine across the progress bar,
a 🔔 叮！ ("ding!") each time you earn another NT$ 1, and a flashing message on payday. `paytick --no-anim` turns them off.

## Offline use

PayTick **never connects to the internet**: insurance rates, public holidays and time-zone data are bundled with it
(`paytick/data/` and `tzdata`). A test blocks the network entirely and runs every command to make sure it stays that way.

The double-click apps (option A) bundle Python and everything else, so they need nothing at all. Only a pip install needs the dependencies, which is what the offline packages are for (option B in the quick start). To build the double-click app for the system you're on (PyInstaller can't cross-compile; the release workflow builds each system on its own runner):

```bash
pip install . pyinstaller
pyinstaller --noconfirm --distpath dist/app --workpath build/app scripts/app/paytick.spec
scripts/app/make_mac_app.sh arm64      # macOS only: wrap it as PayTick.app and zip it (x86_64 on Intel)
```

On Windows this gives `dist/app/PayTick.exe`. To build the offline packages yourself:

```bash
scripts/offline/pack.sh                  # for this computer's system
scripts/offline/pack.sh windows-amd64    # for Windows (works from a Mac or Linux machine too)
scripts/offline/pack.sh all              # Windows, macOS (Apple silicon and Intel) and Linux
```

The zips are written to `dist/offline/paytick-<system>.zip`, and each one supports Python 3.11–3.14.

- Building a package needs internet access (to download the dependencies); the zip then installs offline on any computer with the same system.
- For years beyond the bundled data, PayTick uses the most recent year's rates, treats Monday to Friday as workdays, and shows a warning.
  When new official data comes out, put `rates_<year>.json` and `calendar_<year>.json` in a `data/` folder next to your config file; there's no need to reinstall.

## How the numbers are defined

- **每秒賺 (per second)**: your per-second rate during paid time; +0 before work, on breaks, after work and on days off.
- **今日累積 (today)**: paid seconds worked so far today × per-second rate, capped at the daily rate.
- **目前累積 (this month)**: completed workdays this month × daily rate + today's earnings; resets on the 1st. If you're paid the following month, this isn't your next payment.
- **累計簽到日 (check-in days)**: `initial_days` + (check-in history ∪ workdays from your start date up to yesterday). Opening the dashboard on a workday checks you in automatically.
- **距離發薪日 (days to payday)**: calendar days until the next actual payday.
- **發薪日倒數 (payday countdown)**: days, hours, minutes and seconds until 00:00 on payday.

## About the data

- Rates and brackets change by year (`paytick/data/`). The 2026 and 2027 labour-insurance (including part-time) and pension tables have been checked against the Bureau of Labor Insurance PDFs; the 2027 health-insurance table and the 2027 calendar are **estimates**, and the dashboard shows a warning.
- Rates, brackets and public holidays haven't all been checked against the official documents yet; please verify them before relying on them.
- For full-time employees only. The first month is pro-rated on a 30-day basis; your company's payroll rules take precedence. Income tax, overtime, bonuses and the supplementary health-insurance premium aren't included.
- The per-second rate is for display only and must not be used to calculate overtime pay or employment entitlements.

---

## How the web app works

The web app (`site/app.html`) isn't a second implementation in JavaScript; it runs the same Python in your browser:

- `paytick/web.py` is the browser-facing interface (`WebApp`): it takes the settings, leave and check-ins as text and returns a JSON blob per frame for the page to draw. It doesn't depend on typer and never touches files.
- `site/webapp.js` only draws the page; the Python runs under [Pyodide](https://pyodide.org/) (Python on WebAssembly).
- Pyodide and the paytick wheel aren't committed: `scripts/site/fetch_pyodide.sh` downloads them into `site/py/`, and `pages.yml` runs it on deploy. To preview locally:

```bash
scripts/site/fetch_pyodide.sh .venv/bin/python   # creates site/py/ (about 14 MB, git-ignored)
python3 -m http.server 8765 --directory site     # then open http://localhost:8765/app.html
```

- Add `?at=2026-11-27T14:30:00+08:00` to the URL to pretend it's that time (for demos and tests); the clock keeps running from there.

## Development

### Project layout

```
paytick/              the application (each file starts with an explanation in Chinese)
  cli.py              commands and the live screen loop
  earnings.py         pay calculations: PayModel (per month), DayPlan (per day), Snapshot (per frame)
  insurance.py        labour, employment and health insurance and pension brackets and deductions
  workcal.py          workdays, public holidays, payday
  breaks.py           countdown to days off and long weekends
  leave.py / editor.py  leave data and the leave calendar
  ui.py               dashboard, mini mode, pay breakdown
  views.py            week, year and savings-goal views
  treats.py / goals.py / move.py / eggs.py / marquee.py  treats, savings goals, movement reminders, easter eggs, marquee
  keys.py             cross-platform non-blocking key input (macOS/Linux/Windows)
  data/               bundled rates and calendars (rates_<year>.json, calendar_<year>.json)
tests/                pytest tests, one file per feature; shared fixtures in conftest.py
scripts/offline/      offline packages: pack.sh builds them; install.sh / install.ps1 / install.bat install them
site/                 project website (plain static HTML/CSS/JS, no external resources)
scripts/site/         screenshots.py: renders real terminal output to SVG for the website
.github/workflows/    CI (tests on three systems), Release (pack, offline install test on real machines, publish), Pages (deploy the website)
config.example.toml   example config file
```

### Tests

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```

### Performance

- **Layered calculations**: `PayModel` is computed once a month and `DayPlan` once a day; each frame only calls `DayPlan.at(now)`, which is a few additions and multiplications.
- **Reused layout**: `Dashboard` lays out the panel once and then updates its `Text` objects in place instead of rebuilding every frame.
- **No redraw without changes**: each frame compares the strings to display and skips output if nothing changed. Outside working hours it only shows whole seconds and sleeps until the next second.
- **Fewer colour codes**: progress bars and the marquee merge runs of the same colour, cutting output per frame by about 40%.
- `paytick --stats` prints redraw counts and peak memory on exit. CPython uses less memory than PyPy here (about 27 MB vs 90 MB).

### Project website

`site/` is a plain static website: the introduction page (Chinese/English toggle, a live ticking demo, real screenshots, download buttons) and the config builder (`config.html`).
It's responsive from phones to desktops, installable and usable offline as a PWA, and uses semantic HTML with SEO metadata (structured data, Open Graph, a sitemap).
Reading, checking and writing config files lives in `site/paytick-config.js`, which follows the same rules as `paytick/config.py`; `tests/test_site_config.py` runs it with Node to make sure both give the same result. To preview locally:

```bash
.venv/bin/python scripts/site/screenshots.py        # regenerate site/img/*.svg after changing the screens
python3 -m http.server 8765 --directory site         # then open http://localhost:8765 (the service worker only runs over https)
```

The site lives at **https://paytick.shyetech.com/** (GitHub Pages with a custom domain). One-time setup:

1. In the GitHub repository, choose **Settings → Pages → Source → GitHub Actions**.
2. On the same page, set **Custom domain** to `paytick.shyetech.com`, then tick **Enforce HTTPS** once DNS has taken effect.
   (When deploying with GitHub Actions, the domain is set here; no `CNAME` file is needed.)
3. In the DNS for `shyetech.com`, add a **CNAME** record: `paytick` → `roycecole.github.io`.

After that, every change on main regenerates the screenshots and redeploys. The download buttons and GitHub links come from `<meta name="repo">` in `site/*.html`
and point to `paytick-<system>.zip` in the latest release; if the address changes, also update both pages' canonical and Open Graph URLs, `site/sitemap.xml` and `site/robots.txt`.

### Releasing a new version

1. Update the version in `pyproject.toml` and `paytick/__init__.py`, and add an entry to [CHANGELOG.md](CHANGELOG.md).
2. Push a version tag: `git tag v0.1.0 && git push --tags`.
3. GitHub Actions builds the offline packages for all four systems, installs and runs each one offline on real Windows, macOS and Linux machines, and only then creates the Release with the zips attached.

---

## License

[MIT](LICENSE): free to use, modify and distribute, including commercially, as long as the copyright and licence notice are kept. The software comes with no warranty; the pay figures are for reference only, and your actual payslip is what counts.
