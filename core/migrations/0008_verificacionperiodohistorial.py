from django.conf import settings
from django.db import migrations, models
import core.models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('core', '0007_remove_old_vehicle_media_fields'),
    ]

    operations = [
        migrations.CreateModel(
            name='VerificacionPeriodoHistorial',
            fields=[
                ('id', core.models.UnsignedBigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('periodo_numero', models.IntegerField()),
                ('periodo_nombre', models.CharField(max_length=100)),
                ('rango_fechas_anterior', models.CharField(blank=True, max_length=150, null=True)),
                ('rango_fechas_nuevo', models.CharField(blank=True, max_length=150, null=True)),
                ('importe_anterior', models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True)),
                ('importe_nuevo', models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True)),
                ('fecha_verificacion_anterior', models.DateField(blank=True, null=True)),
                ('fecha_verificacion_nueva', models.DateField(blank=True, null=True)),
                ('estado_anterior', models.CharField(blank=True, max_length=50, null=True)),
                ('estado_nuevo', models.CharField(blank=True, max_length=50, null=True)),
                ('observaciones_anterior', models.TextField(blank=True, null=True)),
                ('observaciones_nueva', models.TextField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('cambiado_por', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='historial_verificaciones', to=settings.AUTH_USER_MODEL)),
                ('verificacion', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='historial_periodos', to='core.verificacionvehicular')),
            ],
            options={
                'db_table': 'verificacion_periodo_historial',
                'ordering': ['-created_at', '-id'],
            },
        ),
    ]

