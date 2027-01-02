// Slotwise service worker.
// Caches the app shell (styles, scripts, icons) so the layout still loads offline.
// Styles and scripts are fetched from the network first, so updates show up right away.
// Pages and data are always fetched live, so meeting times are never stale.

const CACHE = "slotwise-shell-v4";
const SHELL = [
  "/static/css/style.css",
  "/static/js/main.js",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/manifest.webmanifest"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Static files: try the network first so the newest CSS and JS always load.
  // Use the saved copy only when the phone is offline.
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok) {
            const copy = res.clone();
            caches.open(CACHE).then((cache) => cache.put(req, copy));
          }
          return res;
        })
        .catch(() => caches.match(req))
    );
    return;
  }

  // Pages: always go to the network. Show a simple offline message if unavailable.
  event.respondWith(
    fetch(req).catch(() => new Response(
      "<!doctype html><meta charset='utf-8'><title>Offline</title>" +
      "<body style='font-family:system-ui;padding:40px;text-align:center'>" +
      "<h1>You're offline</h1><p>Slotwise needs a connection to show live meeting times. " +
      "Try again when you're back online.</p></body>",
      { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } }
    ))
  );
});