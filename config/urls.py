from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from core.views.media_views import cached_media

urlpatterns = [
    # Los GLB usan nombres únicos; una caché larga evita descargarlos de nuevo.
    path('media/<path:path>', cached_media, name='cached_media'),
    # Administración nativa de Django (para superusuarios)
    path('django-admin/', admin.site.urls),
    
    # Rutas de la aplicación principal (parque vehicular)
    path('', include('core.urls')),
]

# Servir archivos estáticos y media en desarrollo
if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])
