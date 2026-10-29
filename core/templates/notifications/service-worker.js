// Solo notificaciones. No interceptar ni almacenar páginas o sesiones del panel.
self.addEventListener('push', (event) => {
    let data = {};
    try { data = event.data ? event.data.json() : {}; } catch (_) {}
    event.waitUntil(self.registration.showNotification(data.title || 'Parque Vehicular', {
        body: data.body || 'Hay una nueva advertencia en el sistema.',
        icon: '/static/images/push-192.png',
        tag: data.tag || 'parque-vehicular',
        data: {url: data.url || '/notificaciones/'},
    }));
});
self.addEventListener('notificationclick', (event) => {
    event.notification.close();
    const url = new URL(event.notification.data?.url || '/notificaciones/', self.location.origin);
    if (url.origin !== self.location.origin) return;
    event.waitUntil(clients.openWindow(url.href));
});
self.addEventListener('activate', (event) => event.waitUntil(clients.claim()));
