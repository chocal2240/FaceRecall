import { demo6Paths, DEMO6_CACHE, DEMO6_ENTRY, offlinePaths, OFFLINE_CACHE, SITE_ROOT } from "./offline-assets.mjs";

export function cacheOfflinePage(standalone, demo6 = false) {
  const paths = new Set(demo6 ? demo6Paths() : offlinePaths(standalone));
  const cacheName = demo6 ? DEMO6_CACHE : OFFLINE_CACHE;
  const index = new URL("index.html", SITE_ROOT).href;
  const camera = new URL(DEMO6_ENTRY, SITE_ROOT).href;
  const cleanCamera = camera.replace(/\.html$/, "");
  const earlierCamera = new URL("camera.html", SITE_ROOT).href;
  self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));
  self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));
  if (demo6) {
    self.addEventListener("message", event => {
      if (event.data === "activate-camera") event.waitUntil(self.skipWaiting());
    });
  }

  self.addEventListener("fetch", event => {
    if (event.request.method !== "GET" || event.request.cache === "reload") return;
    const url = new URL(event.request.url);
    url.search = "";
    let key = url.href;
    if (demo6 && (key === SITE_ROOT.href || key === index || key === cleanCamera ||
        key === earlierCamera || key === earlierCamera.replace(/\.html$/, ""))) key = camera;
    else if (standalone && key === index) key = SITE_ROOT.href;
    if (!paths.has(key)) return;
    event.respondWith(caches.open(cacheName).then(cache => cache.match(key)).catch(() => undefined)
      .then(response => response || fetch(event.request)));
  });
}
