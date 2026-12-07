/* S.E.V.E.R.I.N.O. Mobile Companion — cache da casca, rede para dados. */
var CACHE = 'severino-mobile-v1';
var CORE = [
  '/',
  '/index.html',
  '/manifest.json',
  '/mobile-assets/icon-192.png',
  '/mobile-assets/icon-512.png'
];

self.addEventListener('install', function(event){
  event.waitUntil(caches.open(CACHE).then(function(cache){
    return cache.addAll(CORE).catch(function(){});
  }).then(function(){ return self.skipWaiting(); }));
});

self.addEventListener('activate', function(event){
  event.waitUntil(caches.keys().then(function(keys){
    return Promise.all(keys.filter(function(key){ return key !== CACHE; })
      .map(function(key){ return caches.delete(key); }));
  }).then(function(){ return self.clients.claim(); }));
});

self.addEventListener('fetch', function(event){
  var request = event.request;
  if (request.method !== 'GET') return;
  var url = new URL(request.url);
  if (url.origin !== location.origin) return;

  if (url.pathname.indexOf('/api/') === 0 || url.pathname === '/ws' || url.pathname === '/ca.pem'){
    event.respondWith(fetch(request));
    return;
  }

  event.respondWith(
    caches.match(request).then(function(cached){
      var network = fetch(request).then(function(response){
        if (response && response.status === 200 && response.type === 'basic'){
          var copy = response.clone();
          caches.open(CACHE).then(function(cache){ cache.put(request, copy); });
        }
        return response;
      }).catch(function(){ return cached; });
      return cached || network;
    })
  );
});
