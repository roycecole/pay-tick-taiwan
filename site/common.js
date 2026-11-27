// 兩個頁面共用：中英切換、專案網址、離線快取（PWA）。不依賴任何外部函式庫。
(() => {
  "use strict";
  const html = document.documentElement;
  const listeners = [];
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch { /* 私密模式等：不記住也沒關係 */ } },
  };

  // ---------- 中英切換（記住選擇；第一次依瀏覽器語言）----------
  const guess = (navigator.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
  let lang = store.get("paytick-lang") || guess;
  const apply = () => {
    html.dataset.lang = lang;
    html.lang = lang === "zh" ? "zh-Hant" : "en";
    listeners.forEach((fn) => fn(lang));
  };

  // ---------- 專案網址：<meta name="repo">，或部署在 <帳號>.github.io/<專案>/ 時自動推算 ----------
  const repo = (() => {
    const meta = document.querySelector('meta[name="repo"]')?.content.trim();
    if (meta) return meta.replace(/\/$/, "");
    const host = location.hostname;
    if (!host.endsWith(".github.io")) return null;
    const owner = host.split(".")[0];
    const first = location.pathname.split("/").filter(Boolean)[0];
    return `https://github.com/${owner}/${first && !first.endsWith(".html") ? first : `${owner}.github.io`}`;
  })();

  window.PayTick = {
    get lang() { return lang; },
    onLang(fn) { listeners.push(fn); fn(lang); },
    repo,
  };

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelector(".lang")?.addEventListener("click", () => {
      lang = lang === "zh" ? "en" : "zh";
      store.set("paytick-lang", lang);
      apply();
    });
    document.querySelectorAll("[data-repo-link]").forEach((a) => {
      if (repo) { a.href = repo + (a.dataset.path || ""); a.target = "_blank"; a.rel = "noopener"; }
      else a.href = a.dataset.fallback || "#download";
    });
    document.querySelectorAll("[data-repo-text]").forEach((el) => { el.textContent = repo ? `${repo}.git` : "<repo>"; });
    apply();
  });

  // ---------- PWA：註冊 service worker，之後離線也能打開網站與設定檔產生器 ----------
  if ("serviceWorker" in navigator && location.protocol === "https:") {
    addEventListener("load", () => navigator.serviceWorker.register("sw.js").catch(() => { /* 不支援就算了 */ }));
  }
})();
