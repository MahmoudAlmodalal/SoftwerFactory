// Cache only the empty exam form. No answers or POST responses enter the cache.
self.addEventListener("install", event => {
  event.waitUntil(caches.open("exam-v1").then(cache => cache.add("/")));
});
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", event => {
  if (event.request.method === "GET" && event.request.url === self.location.origin + "/") {
    event.respondWith(fetch(event.request).catch(() => caches.match("/")));
  }
});
