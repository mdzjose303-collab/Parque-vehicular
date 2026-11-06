from django.core.validators import FileExtensionValidator
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0052_jaula_cochera'),
    ]

    operations = [
        migrations.AddField(
            model_name='usocochera',
            name='imagen_salida',
            field=models.FileField(
                blank=True,
                null=True,
                upload_to='cochera/salidas/%Y/%m/',
                validators=[FileExtensionValidator(allowed_extensions=['jpg', 'jpeg', 'png', 'webp', 'heic'])],
            ),
        ),
        migrations.AddField(
            model_name='usocochera',
            name='imagen_entrada',
            field=models.FileField(
                blank=True,
                null=True,
                upload_to='cochera/entradas/%Y/%m/',
                validators=[FileExtensionValidator(allowed_extensions=['jpg', 'jpeg', 'png', 'webp', 'heic'])],
            ),
        ),
    ]
