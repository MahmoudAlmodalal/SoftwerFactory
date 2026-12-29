// Cache only the empty exam form. No answers or POST responses enter the cache.
const cacheName = "exam-v2";
self.addEventListener("install", event => {
  event.waitUntil(caches.open(cacheName).then(cache => cache.add("/")));
});
self.addEventListener("activate", event => event.waitUntil(
  caches.delete("exam-v1").then(() => self.clients.claim())
));
self.addEventListener("fetch", event => {
  if (event.request.method === "GET" && event.request.url === self.location.origin + "/") {
    event.respondWith(fetch(event.request).catch(() => caches.open(cacheName).then(c => c.match("/"))));
  }
});
