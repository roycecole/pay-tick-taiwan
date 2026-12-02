# 更新紀錄 / Changelog

## 0.1.3 — 2026-12-02

- 新增：網頁版 https://paytick.shyetech.com/app.html ，不用下載直接在瀏覽器使用。在瀏覽器裡執行跟程式版同一份 Python（Pyodide），數字完全一樣；有即時薪水與倒數、戰利品、存錢目標、久坐提醒、請假、扣除明細、薪資單對帳。設定只存在你的瀏覽器，第一次載入後離線也能用。設定檔產生器多了「開始使用網頁版」。網站內容一併更新 / New: a web app at https://paytick.shyetech.com/app.html, nothing to download. It runs the same Python as the app in your browser (Pyodide), so numbers are identical; live pay and countdowns, treats, savings goals, move reminders, leave, breakdown and payslip check. Settings stay in your browser and it works offline after the first load. The config builder gets a "Start using the web app" button, and the website content is updated

## 0.1.2 — 2026-12-02

- 新增：雙擊版，不用裝 Python、不需要網路。Windows 的 `PayTick.exe`、Mac 的 `PayTick.app`（Apple 晶片與 Intel）；第一次執行會問問題建立設定，之後按兩下就是儀表板，出錯時視窗會停住讓你看訊息。原本的離線安裝包保留，給想用 pip 或改程式的人 / New: double-click apps with no Python and no internet needed — `PayTick.exe` for Windows and `PayTick.app` for Mac (Apple silicon and Intel). The first run asks questions to create your settings, after that a double-click opens the dashboard, and errors keep the window open so you can read them. The offline packages stay for people who want pip or to modify the code
- 新增：`paytick verify 金額` 薪資單對帳。跟工具算的實領比對，相符顯示 ✓；對不上時列出可能的原因（公司沒扣某一項、級距或眷屬人數不同、請假沒扣薪、差整天日薪或整小時）/ New: `paytick verify AMOUNT` checks a payslip against the tool's take-home figure and, when they differ, lists likely causes (a skipped deduction, a different bracket or number of dependents, leave not deducted, a gap of whole days or hours)

## 0.1.1 — 2026-12-01

- 新增：儀表板多一行「上月實領」，列出用同一份設定算出的上個月實領金額（含上月請假），可以跟薪資單對照；上個月還沒到職就不顯示 / New: a "last month" row on the dashboard shows last month's take-home pay from the same settings, including leave, to check against your payslip; hidden if you hadn't started yet
- 修正：月底「目前累積」可能比「本月預期」多出一點點（日薪除不盡的誤差），時薪制的本月預期有零頭時畫面也會看起來被超過。現在本月最後一個上班日會補上剛好的餘數，目前累積不會超過本月預期；時薪制的本月預期顯示到分 / Fix: "earned this month" could end slightly above "expected this month" (a division remainder), and hourly expected pay with cents could look exceeded on screen. The last paid day now takes exactly the remainder, the month total is capped at the expected amount, and hourly expected pay is shown to the cent

## 0.1.0 — 2026-11-27

第一個公開版本 / First public release.

**薪資計算 / Pay**
- 即時薪資儀表板：每秒賺、今日累積、本月累積、本月預期實領 / Live pay dashboard: per second, today, this month, expected take-home pay
- 2026／2027 勞保（含部分工時級距）、就保、健保、勞退級距（依勞保局與健保署公告）與國定假日 / Taiwan labour (including part-time), employment, health insurance and pension brackets from the official 2026/2027 tables, plus public holidays
- 請假（全天、半天）與扣薪 / Full- and half-day leave with deductions
- 時薪制：每週班表、指定日期班表（`paytick shift`）、跨午夜夜班、加班（1.34／1.67）、休息日加班（1.34／1.67／2.67）、國定假日照給或 ×2；級距可填 -1 表示不在這份工作投保 / Hourly pay: weekly and date-specific shifts (`paytick shift`), overnight shifts, overtime, rest-day and holiday rates; brackets accept -1 for "not insured through this job"

**儀表板 / Dashboard**
- 工作區塊、午休、放假倒數、下個連假、發薪日倒數 / Work blocks, lunch, countdowns to days off, long weekends and payday
- 戰利品里程碑、存錢目標、週檢視、年檢視 / Treat milestones, savings goals, week and year views
- 久坐提醒 / Movement reminders
- 迷你模式、8 種跑馬燈、隨機彩蛋 / Mini mode, 8 marquee styles, easter eggs

**安裝與網站 / Install and website**
- 完全離線執行；Windows／macOS／Linux 離線安裝包，支援 Python 3.11–3.14 / Runs fully offline; offline packages for Windows, macOS and Linux supporting Python 3.11–3.14
- 網站 https://paytick.shyetech.com/ ：介紹頁與網頁版設定檔產生器（填表、開啟現有設定檔、下載 config.toml，全部在瀏覽器裡處理），支援 PWA 與離線使用 / Website with an introduction and an online config builder (all in the browser), installable as a PWA and usable offline
