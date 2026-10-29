from django.db import migrations, models


def remove_duplicate_annual_records(apps, schema_editor):
    Verification = apps.get_model('core', 'VerificacionVehicular')
    duplicates = (
        Verification.objects.values('vehiculo_id', 'anio')
        .annotate(total=models.Count('id'))
        .filter(total__gt=1)
    )
    for duplicate in duplicates:
        records = list(
            Verification.objects.filter(
                vehiculo_id=duplicate['vehiculo_id'],
                anio=duplicate['anio'],
            ).order_by('-id')
        )
        records.sort(
            key=lambda item: (
                int(bool(item.realizado_1er_periodo_at))
                + int(bool(item.realizado_2do_periodo_at)),
                item.id,
            ),
            reverse=True,
        )
        Verification.objects.filter(id__in=[item.id for item in records[1:]]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0019_importes_verificacion_opcionales'),
    ]

    operations = [
        migrations.RunPython(remove_duplicate_annual_records, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='verificacionvehicular',
            constraint=models.UniqueConstraint(
                fields=('vehiculo', 'anio'),
                name='unique_vehicle_verification_year',
            ),
        ),
    ]
