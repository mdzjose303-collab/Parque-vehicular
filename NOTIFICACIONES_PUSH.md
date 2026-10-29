# Notificaciones de advertencias

Se implementó Web Push con claves VAPID propias. La página administrativa Notificaciones del dispositivo permite registrar o desactivar cada teléfono, tablet o navegador. Se accede desde el menú del usuario. Se requiere una dirección HTTPS accesible desde el dispositivo (localhost solo sirve en el mismo equipo).

## Advertencias

- Motor/Afinación: kilometraje y tiempo por separado, usando los umbrales existentes del modelo (10,000 km y seis meses antes). Solo se evalúa la referencia vigente de afinación.
- Verificaciones: mismas advertencias prioritarias del calendario del sistema.
- Licencias: 30 días antes y vencidas.
- Pólizas: 60 días antes y vencidas.
- Una entrega por advertencia y dispositivo. Al pasar de próxima a vencida se genera otra. Renovar la fecha o registrar otro servicio genera una referencia nueva. Activar un dispositivo también le permite recibir las advertencias ya activas.
- Se revisan privilegios y estado de usuario al enviar; no se limita al subconjunto visible del resumen del dashboard. Las condiciones por km dependen del kilometraje registrado en el sistema, no de telemetría automática.

## Preparación de servidor

1. Instalar requirements.txt en el entorno Python.
2. Ejecutar `python manage.py migrate`.
3. Ejecutar `python manage.py configurar_push` una sola vez. La clave queda en private/webpush-private.pem; conservarla privada y respaldarla junto con la base. Nunca regenerarla al reiniciar.
4. Configurar WEBPUSH_SUBJECT en .env con un contacto técnico mailto válido; el valor inicial es mailto:facturas@gdsmx.com. No se envía correo a ese contacto.
5. Publicar con HTTPS estable y ejecutar collectstatic.
6. Mantener `python manage.py enviar_notificaciones --watch --interval 60` como servicio, O ejecutar `python manage.py enviar_notificaciones` cada minuto con el programador de tareas. No usar ambos modos a la vez.

En Windows, iniciar-notificaciones.ps1 mantiene el proceso en una consola. instalar-tarea-notificaciones.ps1 registra revisiones cada minuto en el Programador de tareas para la cuenta del servidor. La instalación automática desde Codex encontró restricciones de Windows, por lo que la tarea no quedó registrada. Se dejó un proceso local activo usando el runtime disponible; no reemplaza un servicio permanente y debe configurarse al reiniciar el equipo o desplegarlo.

La última revisión exitosa queda en private/push-status.json. La pantalla muestra si hay una revisión reciente. Los registros no contienen endpoints ni contenido de mensajes. Las claves, suscripciones y logs de private no deben publicarse como archivos estáticos.

## Dispositivos

Android: abrir HTTPS, iniciar sesión, menú del usuario → Notificaciones del dispositivo → Activar en este dispositivo y permitir notificaciones.

iPhone/iPad: iOS/iPadOS 16.4 o posterior, añadir el sistema a la pantalla de inicio, abrirlo desde su icono, iniciar sesión y activar. El manifiesto también se ofrece en el login. Se incluyen iconos PNG.

Cerrar la página no desactiva la suscripción. Cerrar sesión explícitamente desactiva la suscripción asociada a esa sesión. También se puede desactivar desde la pantalla. La entrega depende de permisos, conectividad y restricciones del sistema operativo; detener a la fuerza el navegador o bloquearlo puede impedirla. El servidor entrega al proveedor con una vigencia de 24 horas; no puede garantizar la hora exacta en un dispositivo sin conexión.

Suscripciones que devuelven 404/410 se desactivan. Fallos temporales se reintentan hasta cinco veces con espera creciente. Entregas confirmadas no se reenvían. Como en cualquier entrega externa, una interrupción justo después de la aceptación del proveedor y antes de guardar el resultado puede provocar una repetición; el identificador de notificación ayuda a agruparla.

## Validación realizada

Pruebas aisladas para inicio de advertencia por km/tiempo, exclusión de otras categorías, deduplicación, reintentos, bajas de suscripciones, permisos, cierre de sesión, CSRF, páginas/manifest/worker y cifrado/firma reales con transporte simulado. La migración 0048 se aplicó a MySQL local y la primera revisión detectó 17 advertencias, sin dispositivos suscritos. La recepción física en Android/iPhone queda pendiente de la autorización del navegador en cada dispositivo.

Resultado final: 19 pruebas aprobadas incluyendo las de login existentes, JavaScript validado con Node, sin migraciones pendientes de generar y pantalla /notificaciones/ con respuesta 200 usando la base real y una sesión de prueba eliminada al terminar. El proceso local confirmó varias revisiones consecutivas sin errores.

## Archivos creados o modificados

- requirements.txt, .gitignore y config/settings.py.
- core/models.py y core/push_models.py.
- core/migrations/0048_web_push_notifications.py.
- core/services/webpush.py y core/views/push_views.py.
- core/views/auth_views.py y core/urls.py.
- core/templates/layouts/app.html y navigation.html.
- core/templates/auth/login.html.
- core/templates/notifications/preferences.html y service-worker.js.
- static/images/push-192.png y push-512.png, con sus copias publicadas en staticfiles.
- core/management/commands/configurar_push.py y enviar_notificaciones.py.
- core/test_webpush.py.
- iniciar-notificaciones.ps1, instalar-tarea-notificaciones.ps1 y este documento.
- Archivos locales privados: clave VAPID, estado, logs, PID y bootstrap del proceso. No se incluyen en el repositorio ni se entregan como documentos públicos.
