import { DEMO6_CACHE, DEMO6_ENTRY, demo6Paths, SITE_ROOT } from "./offline-assets.mjs";
import { runLocalInference } from "./offline-engine.mjs";

export function enableOfflinePreparation() {
  const button = document.querySelector("#prepare-offline");
  const status = document.querySelector("#offline-status");
  const worker = new URL("sw-camera-v2.js", SITE_ROOT).href;
  const entry = new URL(DEMO6_ENTRY, SITE_ROOT).href;
  let ready;

  function prepare() {
    ready ??= (async () => {
      if (!navigator.serviceWorker || !window.caches) {
        throw new Error("请在手机浏览器中打开可信的 HTTPS 地址。");
      }
      button.disabled = true;
      status.textContent = "正在准备离线资源…";
      const registration = await navigator.serviceWorker.register(worker, { type: "module", updateViaCache: "none" });
      const cache = await caches.open(DEMO6_CACHE);
      for (const path of demo6Paths()) {
        if (await cache.match(path)) continue;
        const response = await fetch(path === entry ? SITE_ROOT.href : path, { cache: "reload" });
        if (!response.ok) throw new Error(`资源下载失败（${response.status}）。`);
        try {
          await cache.put(path, response);
        } catch (error) {
          const resource = new URL(path).pathname.split("/").pop();
          throw new Error(`浏览器无法保存 ${resource}。`, { cause: error });
        }
      }
      if (navigator.serviceWorker.controller?.scriptURL !== worker) {
        await new Promise((resolve, reject) => {
          function activate() {
            if (registration.waiting?.scriptURL === worker) registration.waiting.postMessage("activate-camera");
          }
          const installing = registration.installing;
          function cleanup() {
            clearTimeout(timeout);
            navigator.serviceWorker.removeEventListener("controllerchange", onControllerChange);
            installing?.removeEventListener("statechange", activate);
          }
          function onControllerChange() {
            if (navigator.serviceWorker.controller?.scriptURL !== worker) return;
            cleanup();
            resolve();
          }
          const timeout = setTimeout(() => {
            cleanup();
            reject(new Error("离线页面尚未更新，请联网刷新后重试。"));
          }, 20000);
          navigator.serviceWorker.addEventListener("controllerchange", onControllerChange);
          installing?.addEventListener("statechange", activate);
          activate();
        });
      }
      status.textContent = "离线资源已就绪，可断网重新打开本页。";
    })().catch(error => {
      ready = undefined;
      status.textContent = `离线资源未能保存。${error.message}保持网页服务运行时仍可尝试识别。`;
      throw error;
    }).finally(() => { button.disabled = false; });
    return ready;
  }

  button.addEventListener("click", async () => {
    try {
      await prepare();
    } catch {
      return;
    }
    await runLocalInference().catch(error => { status.textContent = error.message; });
  });
  if (window.caches && navigator.serviceWorker?.controller?.scriptURL === worker) {
    caches.open(DEMO6_CACHE).then(cache => Promise.all(demo6Paths().map(path => cache.match(path))))
      .then(resources => {
        if (!ready && resources.every(Boolean)) {
          ready = Promise.resolve();
          status.textContent = "离线资源已就绪，可断网重新打开本页。";
        }
      }).catch(() => {});
  }
  return () => prepare().catch(() => {});
}
