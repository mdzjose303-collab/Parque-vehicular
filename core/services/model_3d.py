import os
import shutil
import struct
import subprocess
from pathlib import Path

from django.conf import settings


ALLOWED_3D_MODEL_EXTENSIONS = {'.glb', '.gltf'}
OPTIMIZER_TIMEOUT_SECONDS = 180


def _is_valid_glb(path):
    try:
        file_size = path.stat().st_size
        with path.open('rb') as model_file:
            magic, version, declared_size = struct.unpack('<4sII', model_file.read(12))
        return magic == b'glTF' and version == 2 and declared_size == file_size
    except (OSError, struct.error):
        return False


def _optimizer_command():
    cli_script = Path(settings.BASE_DIR) / 'node_modules' / '@gltf-transform' / 'cli' / 'bin' / 'cli.js'
    node = shutil.which('node')
    if node and cli_script.exists():
        return [node, str(cli_script)]

    executable = shutil.which('gltf-transform')
    return [executable] if executable else None


def optimize_glb(original_path, optimized_path):
    command = _optimizer_command()
    if not command:
        return False, 'No está instalada la herramienta glTF Transform.'

    completed = subprocess.run(
        command + [
            'optimize', str(original_path), str(optimized_path),
            '--compress', 'meshopt',
            '--meshopt-level', 'high',
            '--simplify', 'true',
            '--simplify-ratio', '0.65',
            '--simplify-error', '0.001',
            '--texture-compress', 'webp',
            '--texture-size', '1024',
            '--flatten', 'false',
            '--join', 'false',
            '--palette', 'false',
            '--instance', 'false',
        ],
        capture_output=True,
        text=True,
        timeout=OPTIMIZER_TIMEOUT_SECONDS,
        check=False,
    )
    if completed.returncode != 0:
        return False, (completed.stderr or completed.stdout or 'Falló la optimización.').strip()
    if not optimized_path.exists() or not _is_valid_glb(optimized_path):
        return False, 'La copia optimizada no es un GLB válido.'
    if optimized_path.stat().st_size >= original_path.stat().st_size:
        return False, 'La copia optimizada no redujo el tamaño del archivo.'
    return True, ''


def _delete_model(relative_path):
    if not relative_path:
        return
    media_root = Path(settings.MEDIA_ROOT).resolve()
    target = (media_root / str(relative_path)).resolve()
    try:
        target.relative_to(media_root)
    except ValueError:
        return
    try:
        target.unlink(missing_ok=True)
    except OSError:
        pass


def save_vehicle_model(uploaded_file, vehicle=None):
    ext = Path(uploaded_file.name).suffix.lower()
    if ext not in ALLOWED_3D_MODEL_EXTENSIONS:
        raise ValueError('El modelo 3D debe ser un archivo .glb o .gltf.')

    token = os.urandom(16).hex()
    relative_original = Path('vehiculos/modelos_3d') / f'{token}{ext}'
    absolute_original = Path(settings.MEDIA_ROOT) / relative_original
    absolute_original.parent.mkdir(parents=True, exist_ok=True)
    with absolute_original.open('wb+') as destination:
        for chunk in uploaded_file.chunks():
            destination.write(chunk)

    relative_optimized = None
    warning = ''
    if ext == '.glb' and _is_valid_glb(absolute_original):
        candidate_relative = Path('vehiculos/modelos_3d') / f'{token}.tablet.glb'
        candidate_absolute = Path(settings.MEDIA_ROOT) / candidate_relative
        try:
            optimized, warning = optimize_glb(absolute_original, candidate_absolute)
        except (OSError, subprocess.SubprocessError) as exc:
            optimized, warning = False, str(exc)
        if optimized:
            relative_optimized = candidate_relative.as_posix()
        else:
            _delete_model(candidate_relative.as_posix())
    elif ext == '.glb':
        warning = 'El original se guardó, pero no tiene una estructura GLB válida para optimizarse.'
    else:
        warning = 'Los archivos .gltf se guardan sin optimización automática; utiliza .glb para Tablet.'

    if vehicle:
        _delete_model(vehicle.modelo_3d)
        _delete_model(getattr(vehicle, 'modelo_3d_tablet', None))

    return relative_original.as_posix(), relative_optimized, warning
