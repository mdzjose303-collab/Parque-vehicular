from django.core.validators import FileExtensionValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0034_conductor_licencia_imagen'),
    ]

    operations = [
        migrations.AddField(
            model_name='polizaseguro',
            name='archivo_endoso',
            field=models.FileField(
                blank=True,
                null=True,
                upload_to='polizas_seguro/endosos/%Y/%m/',
                validators=[FileExtensionValidator(allowed_extensions=['pdf'])],
            ),
        ),
    ]
