from django.db import migrations, models
import django.db.models.deletion
import core.models


class Migration(migrations.Migration):
    dependencies = [('core', '0055_incidencias_vehiculares')]

    operations = [
        migrations.CreateModel(
            name='CargaCombustible',
            fields=[
                ('id', core.models.UnsignedBigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('monto', models.DecimalField(decimal_places=2, max_digits=10)),
                ('registrada_en', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('referencia', models.UUIDField(editable=False, unique=True)),
                ('operacion', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                    related_name='cargas_combustible', to='core.operacionvehicular')),
            ],
            options={
                'constraints': [
                    models.CheckConstraint(check=models.Q(monto__gt=0), name='carga_combustible_monto_positivo'),
                ],
            },
        ),
    ]
