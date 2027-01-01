// Slotwise service worker.
// Caches the app shell (styles, scripts, icons) so the layout still loads offline.
// Pages and data are always fetched live, so meeting times are never stale.

const CACHE = "slotwise-shell-v3";
const SHELL = [
  "/static/css/style.css",
  "/static/js/main.js",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/manifest.webmanifest"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Only serve cached copies for static files. Everything else goes to the network.
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(req).then((cached) => cached || fetch(req).then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((cache) => cache.put(req, copy));
        }
        return res;
      }))
    );
    return;
  }

  // Pages: try the network, and show a simple offline message if it's unavailable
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