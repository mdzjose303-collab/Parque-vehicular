import tempfile
import struct
from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings


class MediaCacheTests(SimpleTestCase):
    def test_glb_uses_long_browser_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / 'modelo-versionado.glb'
            model.write_bytes(b'glTF-test')
            with override_settings(MEDIA_ROOT=directory):
                response = self.client.get('/media/modelo-versionado.glb')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response['Cache-Control'], 'public, max-age=31536000, immutable')
                self.assertEqual(response['Accept-Ranges'], 'bytes')
                response.close()

    def test_tablet_model_is_a_valid_smaller_glb(self):
        project_root = Path(__file__).resolve().parent.parent
        model_directory = project_root / 'media/vehiculos/modelos_3d'
        pairs = [
            (original, original.with_name(f'{original.stem}.tablet.glb'))
            for original in model_directory.glob('*.glb')
            if '.tablet' not in original.stem
            and original.with_name(f'{original.stem}.tablet.glb').exists()
        ]
        self.assertTrue(pairs, 'Debe existir al menos un modelo con copia optimizada para tablet.')
        original, optimized = pairs[0]
        self.assertTrue(original.exists())
        self.assertTrue(optimized.exists())
        self.assertLess(optimized.stat().st_size, original.stat().st_size)
        with optimized.open('rb') as model_file:
            magic, version, declared_length = struct.unpack('<4sII', model_file.read(12))
        self.assertEqual(magic, b'glTF')
        self.assertEqual(version, 2)
        self.assertEqual(declared_length, optimized.stat().st_size)

    def test_new_glb_saves_original_and_optimized_tablet_copy(self):
        from core.services.model_3d import save_vehicle_model

        original_data = struct.pack('<4sII', b'glTF', 2, 64) + (b'x' * 52)
        optimized_data = struct.pack('<4sII', b'glTF', 2, 24) + (b'y' * 12)

        def fake_optimizer(original_path, optimized_path):
            optimized_path.write_bytes(optimized_data)
            return True, ''

        with tempfile.TemporaryDirectory() as directory:
            uploaded = SimpleUploadedFile('nuevo.glb', original_data, content_type='model/gltf-binary')
            with override_settings(MEDIA_ROOT=directory), patch(
                'core.services.model_3d.optimize_glb', side_effect=fake_optimizer
            ):
                original_relative, optimized_relative, warning = save_vehicle_model(uploaded)
            self.assertFalse(warning)
            self.assertTrue((Path(directory) / original_relative).exists())
            self.assertTrue((Path(directory) / optimized_relative).exists())
            self.assertTrue(optimized_relative.endswith('.tablet.glb'))
