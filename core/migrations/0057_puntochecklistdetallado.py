import core.models
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0056_cargacombustible')]

    operations = [
        migrations.CreateModel(
            name='PuntoChecklistDetallado',
            fields=[
                ('id', core.models.UnsignedBigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('descripcion', models.CharField(max_length=160, unique=True)),
            ],
        ),
    ]
