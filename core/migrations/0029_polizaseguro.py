from django.db import migrations, models
import core.models
import django.core.validators
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('core', '0028_actividadchofer')]

    operations = [
        migrations.CreateModel(
            name='PolizaSeguro',
            fields=[
                ('id', core.models.UnsignedBigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('aseguradora', models.CharField(max_length=150)),
                ('numero_poliza', models.CharField(max_length=100)),
                ('fecha_inicio', models.DateField()),
                ('fecha_fin', models.DateField()),
                ('archivo', models.FileField(upload_to='polizas_seguro/%Y/%m/', validators=[django.core.validators.FileExtensionValidator(allowed_extensions=['pdf'])])),
                ('observaciones', models.TextField(blank=True, default='')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('empresa', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='polizas_seguro', to='core.empresa')),
            ],
            options={'db_table': 'polizas_seguro', 'ordering': ('fecha_fin', 'empresa__nombre')},
        ),
    ]
