// Service Worker for Recipe Finder App
const CACHE_NAME = 'recipe-finder-cache-v1';
const urlsToCache = [
  '/',
  '/static/stylesheets/main.css',
  '/static/images/favicon.png',
  '/static/images/logo.png'
];

// Install service worker and cache static assets
self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => {
        return cache.addAll(urlsToCache);
      })
  );
});

// Fetch assets from cache if available, otherwise fetch from network
self.addEventListener('fetch', event => {
  event.respondWith(
    caches.match(event.request)
      .then(response => {
        // Return cached version if found
        if (response) {
          return response;
        }
        // Otherwise fetch from network
        return fetch(event.request);
      })
  );
}); 