from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0022_normalizar_placas_mayusculas'),
    ]

    operations = [
        migrations.CreateModel(
            name='VehiculoFoto',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('archivo', models.FileField(upload_to='vehiculos/fotos/%Y/%m/')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('vehiculo', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='fotos', to='core.vehiculo')),
            ],
            options={
                'db_table': 'vehiculo_fotos',
                'ordering': ['id'],
            },
        ),
    ]
