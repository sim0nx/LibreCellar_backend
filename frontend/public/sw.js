// Service worker of the installed web app. LibreCellar works online only, so this does one thing:
// when a page cannot be loaded because the server is unreachable, show offline.html instead of the
// browser's error page. Everything else, above all /api, goes straight to the network and no wine
// data is ever stored on the device.

const CACHE = 'librecellar-offline-v1' // bump when offline.html changes
const OFFLINE_PAGE = '/offline.html'

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.add(new Request(OFFLINE_PAGE, { cache: 'reload' })))
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  if (event.request.mode !== 'navigate') return
  event.respondWith(
    fetch(event.request)
      // 502-504: the reverse proxy answers, but the LibreCellar server behind it does not
      .then((response) => ([502, 503, 504].includes(response.status) ? offline(response) : response))
      .catch(() => offline()),
  )
})

async function offline(fallback) {
  return (await caches.match(OFFLINE_PAGE)) ?? fallback ?? Response.error()
}
