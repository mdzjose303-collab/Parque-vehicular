from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from core.models import Vehiculo
from core.services.model_3d import _is_valid_glb, optimize_glb


class Command(BaseCommand):
    help = 'Genera las copias GLB optimizadas que utiliza el modulo Tablet.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--force',
            action='store_true',
            help='Vuelve a generar incluso las copias que ya existen.',
        )

    def handle(self, *args, **options):
        media_root = Path(settings.MEDIA_ROOT)
        vehicles = (
            Vehiculo.objects.exclude(modelo_3d__isnull=True)
            .exclude(modelo_3d='')
            .order_by('id')
        )
        optimized_count = 0
        skipped_count = 0
        failed_count = 0

        for vehicle in vehicles:
            original_relative = Path(vehicle.modelo_3d)
            original_path = media_root / original_relative
            label = f'{vehicle.nombre_vehiculo} ({vehicle.placas})'

            if original_relative.suffix.lower() != '.glb':
                self.stdout.write(self.style.WARNING(f'OMITIDO {label}: no es GLB.'))
                skipped_count += 1
                continue
            if not original_path.exists() or not _is_valid_glb(original_path):
                self.stdout.write(self.style.ERROR(f'ERROR {label}: el original falta o no es valido.'))
                failed_count += 1
                continue

            current_relative = Path(vehicle.modelo_3d_tablet) if vehicle.modelo_3d_tablet else None
            current_path = media_root / current_relative if current_relative else None
            if not options['force'] and current_path and current_path.exists() and _is_valid_glb(current_path):
                self.stdout.write(f'LISTO {label}: {current_relative.as_posix()}')
                skipped_count += 1
                continue

            optimized_relative = original_relative.with_name(f'{original_relative.stem}.tablet.glb')
            optimized_path = media_root / optimized_relative
            temporary_path = optimized_path.with_suffix('.tmp.glb')
            temporary_path.unlink(missing_ok=True)

            self.stdout.write(f'OPTIMIZANDO {label}...')
            success, error = optimize_glb(original_path, temporary_path)
            if not success:
                temporary_path.unlink(missing_ok=True)
                self.stdout.write(self.style.ERROR(f'ERROR {label}: {error}'))
                failed_count += 1
                continue

            optimized_path.unlink(missing_ok=True)
            temporary_path.replace(optimized_path)
            vehicle.modelo_3d_tablet = optimized_relative.as_posix()
            vehicle.save(update_fields=['modelo_3d_tablet', 'updated_at'])
            optimized_count += 1
            original_mb = original_path.stat().st_size / (1024 * 1024)
            optimized_mb = optimized_path.stat().st_size / (1024 * 1024)
            self.stdout.write(
                self.style.SUCCESS(
                    f'OK {label}: {original_mb:.2f} MB -> {optimized_mb:.2f} MB'
                )
            )

        self.stdout.write(
            self.style.SUCCESS(
                f'Resultado: {optimized_count} optimizados, '
                f'{skipped_count} omitidos, {failed_count} errores.'
            )
        )
        if failed_count:
            raise SystemExit(1)
