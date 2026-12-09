import django.db.models.deletion
import core.models
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0054_cochera_cantidades_decimales'),
    ]

    operations = [
        migrations.CreateModel(
            name='IncidenciaVehicular',
            fields=[
                ('id', core.models.UnsignedBigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('descripcion', models.TextField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('registrado_por', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='incidencias_vehiculares_registradas', to=settings.AUTH_USER_MODEL)),
                ('vehiculo', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='incidencias_vehiculares', to='core.vehiculo')),
            ],
            options={
                'db_table': 'incidencias_vehiculares',
                'ordering': ('-created_at', '-id'),
            },
        ),
        migrations.CreateModel(
            name='IncidenciaVehicularFoto',
            fields=[
                ('id', core.models.UnsignedBigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('archivo', models.ImageField(upload_to='incidencias/%Y/%m/')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('incidencia', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='fotos', to='core.incidenciavehicular')),
            ],
            options={
                'db_table': 'incidencias_vehiculares_fotos',
                'ordering': ['id'],
            },
        ),
    ]
