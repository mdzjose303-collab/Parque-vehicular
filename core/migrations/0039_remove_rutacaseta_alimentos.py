from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0038_rutacaseta_viaticos_alimentos'),
    ]

    operations = [
        migrations.RemoveField(model_name='rutacaseta', name='desayuno'),
        migrations.RemoveField(model_name='rutacaseta', name='almuerzo'),
        migrations.RemoveField(model_name='rutacaseta', name='cena'),
    ]
