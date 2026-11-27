// PayTick 網站的 service worker：讓網站與設定檔產生器離線也能打開（PWA）。
//
// 策略：先用快取立刻顯示（快），同時在背景向網路要新版本，下次打開就是最新的（stale-while-revalidate）。
// BUILD 在部署時換成 commit 編號（.github/workflows/pages.yml），新版本上線後舊快取會被清掉。
const BUILD = "__BUILD__";
const CACHE = `paytick-${BUILD}`;
const CORE = [
  "./", "index.html", "config.html", "style.css", "common.js", "app.js", "config.js", "paytick-config.js",
  "manifest.webmanifest", "config.example.toml", "og.png", "robots.txt", "sitemap.xml",
  "icons/icon.svg", "icons/icon-192.png", "icons/icon-512.png", "icons/maskable-512.png", "icons/apple-touch-icon.png",
  "img/dashboard.svg", "img/mini.svg", "img/week.svg", "img/goals.svg", "img/hourly.svg", "img/shift.svg",
];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(CORE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k.startsWith("paytick-") && k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET" || new URL(req.url).origin !== location.origin) return; // 只處理自己網站的檔案
  e.respondWith(caches.open(CACHE).then(async (cache) => {
    const cached = await cache.match(req, { ignoreSearch: req.mode === "navigate" });
    const fresh = fetch(req).then((res) => {
      if (res.ok) cache.put(req, res.clone());
      return res;
    }).catch(() => cached);
    return cached || fresh;
  }));
});
