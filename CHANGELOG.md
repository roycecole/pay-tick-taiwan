# 更新紀錄 / Changelog

## 未發布 / Unreleased

- 時薪制（計時人員）第一階段：每週班表、國定假日照給或加倍、依班表計算請假扣薪、扣除額攤到每一秒；級距可填 -1 表示不在這份工作投保 / Hourly pay, phase 1: weekly shifts, paid or double-paid public holidays, leave based on the shift, deductions spread per second; brackets accept -1 for "not insured through this job"
- 時薪制第二階段：加班（1.34／1.67）、休息日加班（1.34／1.67／2.67）、國定假日上班 ×2、指定日期班表與 `paytick shift` 指令、跨午夜夜班、勞保部分工時級距與勞退低級距（依勞保局 115／116 年公告）/ Hourly pay, phase 2: overtime, rest-day and holiday rates, date-specific shifts and `paytick shift`, overnight shifts, part-time labour-insurance and low pension brackets from the official 2026/2027 tables
- 2027 年勞退分級表改為已公告 / 2027 pension table marked as official
- 介紹網站（`site/`，GitHub Pages 自動部署）；離線安裝包檔名不再含版本，方便固定連到最新版 / Project website (`site/`, deployed to GitHub Pages); offline package names no longer include the version
- 網頁版設定檔產生器（填表、開啟現有設定檔、下載 config.toml，全部在瀏覽器裡處理）；網站支援 PWA 與 SEO / Online config builder (fill in, open an existing config, download config.toml, all in the browser); the site is a PWA with SEO metadata
- README 補上解除安裝步驟 / README: uninstall steps
- 修正：`paytick config` 重新設定時會遺失久坐提醒設定 / Fix: `paytick config` no longer drops the movement-reminder settings

## 0.1.0

第一個公開版本 / First public release.

- 即時薪資儀表板：每秒賺、今日累積、本月累積、本月預期實領 / Live pay dashboard
- 2026／2027 勞保、就保、健保、勞退級距與國定假日 / Taiwan insurance brackets and public holidays for 2026–2027
- 請假（全天、半天）與扣薪 / Full- and half-day leave with deductions
- 工作區塊、午休、放假倒數、下個連假、發薪日倒數 / Work blocks, lunch, countdowns to days off, long weekends and payday
- 戰利品里程碑、存錢目標 / Treat milestones and savings goals
- 週檢視、年檢視 / Week and year views
- 久坐提醒 / Movement reminders
- 迷你模式、8 種跑馬燈、隨機彩蛋 / Mini mode, 8 marquee styles, easter eggs
- 完全離線執行；Windows／macOS／Linux 離線安裝包 / Runs fully offline; offline install packages for Windows, macOS and Linux
