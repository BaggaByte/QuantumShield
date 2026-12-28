/**
 * QuantumShield Service Worker
 * Handles PWA offline shell caching, zero-knowledge push wake-up notifications,
 * and background client focus.
 */

const CACHE_NAME = 'quantumshield-shell-v2';
const PRECACHE_ASSETS = [
  '/',
  '/index.html',
  '/manifest.json',
  '/favicon.svg',
  '/icon-192.png',
  '/icon-512.png',
];

// --- Lifecycle: Install ------------------------------------------------------
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(PRECACHE_ASSETS).catch((err) => {
        console.warn('[SW] Pre-caching partial failure (assets will be cached dynamically):', err);
      });
    }).then(() => self.skipWaiting())
  );
});

// --- Lifecycle: Activate ----------------------------------------------------
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => {
      return Promise.all(
        keys.filter((key) => key.startsWith('quantumshield-shell-') && key !== CACHE_NAME).map((key) => caches.delete(key))
      );
    }).then(() => self.clients.claim())
  );
});

// --- Fetch: Cache with Network Fallback (Exclude API & WS) -------------------
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);

  // Public shell only. Room URLs, query strings and remote resources stay out.
  if (event.request.method !== 'GET' || url.origin !== self.location.origin ||
      url.search || !(PRECACHE_ASSETS.includes(url.pathname) || url.pathname.startsWith('/assets/'))) {
    return;
  }

  event.respondWith((async () => {
    let response;
    try {
      response = await fetch(event.request);
    } catch {
      const cache = await caches.open(CACHE_NAME);
      const hit = await cache.match(event.request);
      if (hit) return hit;
      if (event.request.mode === 'navigate') {
        const index = await cache.match('/index.html');
        if (index) return index;
      }
      return new Response('Offline', {status: 503});
    }
    if (response.status === 200 && !response.redirected &&
        !/private|no-store/i.test(response.headers.get('Cache-Control') || '')) {
      try {
        const cache = await caches.open(CACHE_NAME);
        await cache.put(event.request, response.clone());
      } catch {
        // Storage limits must not prevent a successful network response.
      }
    }
    return response;
  })());
});

// --- Zero-Knowledge Push Notification Event ----------------------------------
self.addEventListener('push', (event) => {
  // Keep the lock screen generic even when the sender supplies extra fields.
  event.waitUntil(self.registration.showNotification('QuantumShield', {
    body: 'New encrypted signal received',
    icon: '/icon-192.png',
    badge: '/favicon.svg',
    tag: 'qs-signal',
    renotify: true,
    data: { url: '/' },
  }));
});

// --- Notification Click Event -----------------------------------------------
self.addEventListener('notificationclick', (event) => {
  event.notification.close();

  const targetUrl = '/';

  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((clientList) => {
      // Focus already open QuantumShield tab if exists
      for (const client of clientList) {
        if ('focus' in client) {
          return client.focus();
        }
      }
      // Otherwise open a new window
      if (self.clients.openWindow) {
        return self.clients.openWindow(targetUrl);
      }
    })
  );
});
