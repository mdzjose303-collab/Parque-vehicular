from django.db import migrations


def uppercase_vehicle_plates(apps, schema_editor):
    Vehicle = apps.get_model('core', 'Vehiculo')
    for vehicle in Vehicle.objects.all().only('id', 'placas'):
        normalized = (vehicle.placas or '').strip().upper()
        if vehicle.placas != normalized:
            Vehicle.objects.filter(pk=vehicle.pk).update(placas=normalized)


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0021_verificacionvehicular_eliminada'),
    ]

    operations = [
        migrations.RunPython(uppercase_vehicle_plates, migrations.RunPython.noop),
    ]
