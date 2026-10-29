from pathlib import Path

from django.conf import settings
from django.http import Http404
from django.views.static import serve


def cached_media(request, path):
    """Sirve media local con caché duradera para archivos de nombre versionado."""
    media_root = Path(settings.MEDIA_ROOT).resolve()
    requested_file = (media_root / path).resolve()
    try:
        requested_file.relative_to(media_root)
    except ValueError as exc:
        raise Http404 from exc

    response = serve(request, path, document_root=media_root)
    if requested_file.suffix.lower() == '.glb':
        response['Cache-Control'] = 'public, max-age=31536000, immutable'
        response['Accept-Ranges'] = 'bytes'
    else:
        response['Cache-Control'] = 'public, max-age=3600'
    return response
