import core.models
from django.db import migrations, models


ACTIVITIES = (
    'Por las mañanas sacar los vehículos y acomodarlos en los lugares disponibles ya acordados.',
    'Realizar el checklist de todos los vehículos los lunes, miércoles y sábados a través de Teams.',
    'Checar niveles: aceite, anticongelante, líquido de frenos y llantas.',
    'Reportar incidencias y estados de los vehículos en el grupo de WhatsApp.',
    'Reportar cualquier falla mecánica inmediatamente.',
    'Reportar cualquier rayón o golpe inmediatamente.',
    'Cargar gasolina a los vehículos cuando lo reporten en el grupo de WhatsApp o cuando se observe directamente en el checklist.',
    'Los días 30 de cada mes, checar con Dirección si hay saldo en la tarjeta que se tenga que agotar.',
    'Al salir a alguna encomienda, preguntar a Fabiola qué coche se puede llevar y comentar la actividad asignada.',
    'En la noche, al guardar los vehículos, validar si alguno está pendiente de llegar para reservar su espacio en las cocheras.',
    'De lunes a viernes, preguntar antes de guardar los vehículos si alguno se queda afuera porque se lo vayan a llevar.',
    'Los sábados, después de guardar los vehículos, validar si falta alguno por llegar para dejar su espacio asignado.',
    'No estacionarse frente a las cocheras ni por un minuto.',
    'Poner la cubeta en el cajón de estacionamiento frente a la puerta, en el límite de la raya amarilla.',
    'Barrer el estacionamiento del frente de Pípila y el trasero de Emilio Leyzegui.',
    'Aspirar los vehículos entre semana, de acuerdo con la necesidad y disponibilidad de los mismos.',
    'Sacudir los vehículos en tiempo libre.',
    'Validar los viernes en la noche, cuando se guarden los coches, cuáles se llevarán a lavar el sábado para hacerlo temprano.',
    'Verificar que dentro del vehículo no se quede nada: herramienta, basura o cosas personales.',
    'Permanecer en el lugar asignado cuando no se tengan actividades: la silla de metal que se encuentra en el local.',
    'Usar adecuadamente el celular de oficina asignado y mantenerlo cargado y con sonido.',
    'Cuando se salga a algún encargo, no desviarse de la ruta.',
    'No utilizar gorra.',
)


def seed_driver_activities(apps, schema_editor):
    Activity = apps.get_model('core', 'ActividadChofer')
    Activity.objects.bulk_create([
        Activity(orden=index, descripcion=description, activa=True)
        for index, description in enumerate(ACTIVITIES, start=1)
    ])


class Migration(migrations.Migration):
    dependencies = [('core', '0027_actualizar_categorias_servicios')]
    operations = [
        migrations.CreateModel(
            name='ActividadChofer',
            fields=[
                ('id', core.models.UnsignedBigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('orden', models.PositiveSmallIntegerField(default=1)),
                ('descripcion', models.TextField()),
                ('activa', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={'db_table': 'actividades_chofer', 'ordering': ['orden', 'id']},
        ),
        migrations.RunPython(seed_driver_activities, migrations.RunPython.noop),
    ]
