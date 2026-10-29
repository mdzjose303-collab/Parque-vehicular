from django.db import migrations, models
import django.db.models.deletion
import core.models


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0035_polizaseguro_archivo_endoso'),
    ]

    operations = [
        migrations.CreateModel(
            name='PolizaSeguroHistorial',
            fields=[
                ('id', core.models.UnsignedBigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('aseguradora', models.CharField(max_length=150)),
                ('numero_poliza', models.CharField(max_length=100)),
                ('fecha_inicio', models.DateField()),
                ('fecha_fin', models.DateField()),
                ('archivo', models.FileField(upload_to='polizas_seguro/historial/%Y/%m/')),
                ('archivo_endoso', models.FileField(blank=True, null=True, upload_to='polizas_seguro/historial/endosos/%Y/%m/')),
                ('observaciones', models.TextField(blank=True, default='')),
                ('reemplazado_en', models.DateTimeField(auto_now_add=True)),
                ('poliza', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='historial_documentos', to='core.polizaseguro')),
            ],
            options={
                'db_table': 'polizas_seguro_historial',
                'ordering': ('-reemplazado_en', '-id'),
            },
        ),
    ]
