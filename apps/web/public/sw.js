/* KAI app-shell service worker: caches static shell assets only.
 * /api and /ws requests are never intercepted or cached. */
const CACHE_NAME = "kai-shell-v1";
const SHELL_FILES = [
  "/",
  "/index.html",
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/maskable-512.png",
  "/brand/kai-avatar.png",
  "/brand/kai-icon-64.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    await cache.addAll(SHELL_FILES);
    try {
      // Precache the hashed JS/CSS shell referenced by index.html (never API/WS).
      const response = await fetch("/index.html", { cache: "no-cache" });
      if (response.ok) {
        const html = await response.text();
        const assets = [...html.matchAll(/(?:src|href)="(\/assets\/[^"]+)"/g)]
          .map((match) => match[1])
          .filter((path) => !path.startsWith("/api/") && !path.startsWith("/ws/"));
        if (assets.length > 0) await cache.addAll([...new Set(assets)]);
      }
    } catch { /* shell still works online if precache fails */ }
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

function isNeverCached(url) {
  return url.pathname === "/api" || url.pathname.startsWith("/api/") || url.pathname === "/ws" || url.pathname.startsWith("/ws/");
}

function isShellStatic(url) {
  return url.pathname.startsWith("/assets/")
    || url.pathname.startsWith("/brand/")
    || url.pathname.startsWith("/icons/")
    || url.pathname === "/manifest.webmanifest";
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  let url;
  try {
    url = new URL(request.url);
  } catch {
    return;
  }
  if (url.origin !== self.location.origin) return;
  if (isNeverCached(url)) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response && response.ok) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put("/index.html", copy)).catch(() => {});
          }
          return response;
        })
        .catch(() => caches.match("/index.html").then((cached) => cached || caches.match("/"))),
    );
    return;
  }

  if (isShellStatic(url)) {
    event.respondWith(
      caches.match(request).then((cached) => {
        if (cached) return cached;
        return fetch(request).then((response) => {
          if (response && response.ok && response.type === "basic") {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy)).catch(() => {});
          }
          return response;
        });
      }),
    );
  }
});
