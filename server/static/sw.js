/* Dogear service worker.
 *
 * The app shell is cached so the page opens instantly and still renders
 * offline. API responses are always fetched from the network — a stale
 * bookmark list would be worse than an honest error.
 */

const SHELL_CACHE = "dogear-shell-v4";
const MEDIA_CACHE = "dogear-media-v1";

const SHELL = [
  "/",
  "/static/app.css",
  "/static/app.js",
  "/static/icon.svg",
  "/manifest.webmanifest",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => ![SHELL_CACHE, MEDIA_CACHE].includes(key))
            .map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;

  if (request.method !== "GET") return;

  const url = new URL(request.url);

  if (url.origin !== location.origin) return;

  // Never serve a cached API response.
  if (url.pathname.startsWith("/api/")) return;

  // Cached previews and favicons, refreshed opportunistically.
  if (url.pathname.startsWith("/media/")) {
    event.respondWith(
      caches.open(MEDIA_CACHE).then(async (cache) => {
        const hit = await cache.match(request);

        if (hit) return hit;

        try {
          const response = await fetch(request);

          if (response.ok) cache.put(request, response.clone());

          return response;
        } catch (error) {
          return new Response("", { status: 504 });
        }
      })
    );
    return;
  }

  // App shell: network first so updates land, cache as the fallback.
  // `cache: "reload"` bypasses the browser's own HTTP cache — otherwise a
  // heuristically-fresh app.js can keep being served straight from disk,
  // "network first" or not, and an update like this one never arrives.
  event.respondWith(
    fetch(request, { cache: "reload" })
      .then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(SHELL_CACHE).then((cache) => cache.put(request, copy));
        }

        return response;
      })
      .catch(async () => {
        const hit = await caches.match(request);

        return hit || caches.match("/");
      })
  );
});
