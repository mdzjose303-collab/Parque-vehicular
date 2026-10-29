from django.db import migrations


GROUPS = {
    '5': ('Enero - Febrero', 'Julio - Agosto'),
    '6': ('Enero - Febrero', 'Julio - Agosto'),
    '7': ('Febrero - Marzo', 'Agosto - Septiembre'),
    '8': ('Febrero - Marzo', 'Agosto - Septiembre'),
    '3': ('Marzo - Abril', 'Septiembre - Octubre'),
    '4': ('Marzo - Abril', 'Septiembre - Octubre'),
    '1': ('Abril - Mayo', 'Octubre - Noviembre'),
    '2': ('Abril - Mayo', 'Octubre - Noviembre'),
    '9': ('Mayo - Junio', 'Noviembre - Diciembre'),
    '0': ('Mayo - Junio', 'Noviembre - Diciembre'),
}


def reset_verification_calendar(apps, schema_editor):
    Verification = apps.get_model('core', 'VerificacionVehicular')
    History = apps.get_model('core', 'VerificacionPeriodoHistorial')
    LegacyPeriod = apps.get_model('core', 'VerificacionPeriodo')

    History.objects.all().delete()
    LegacyPeriod.objects.all().delete()

    for verification in Verification.objects.select_related('vehiculo').all():
        ending = next(
            (character for character in reversed(str(verification.vehiculo.placas or '')) if character.isdigit()),
            None,
        )
        if ending not in GROUPS:
            continue
        first_range, second_range = GROUPS[ending]
        verification.fechas_1er_periodo = first_range
        verification.fechas_2do_periodo = second_range
        verification.fecha_verificacion = (
            verification.realizado_1er_periodo_at.date()
            if verification.realizado_1er_periodo_at else None
        )
        verification.fecha_verificacion_2do_periodo = (
            verification.realizado_2do_periodo_at.date()
            if verification.realizado_2do_periodo_at else None
        )
        verification.estado = (
            'VERIFICADO'
            if verification.realizado_1er_periodo_at and verification.realizado_2do_periodo_at
            else 'PENDIENTE'
        )
        verification.save(update_fields=[
            'fechas_1er_periodo', 'fechas_2do_periodo',
            'fecha_verificacion', 'fecha_verificacion_2do_periodo', 'estado',
        ])


def allow_empty_completion_dates(apps, schema_editor):
    if schema_editor.connection.vendor == 'mysql':
        schema_editor.execute(
            'ALTER TABLE verificaciones_vehiculares '
            'MODIFY fecha_verificacion DATE NULL, '
            'MODIFY fecha_verificacion_2do_periodo DATE NULL'
        )


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ('core', '0016_user_privilegios'),
    ]

    operations = [
        migrations.RunPython(allow_empty_completion_dates, migrations.RunPython.noop),
        migrations.RunPython(reset_verification_calendar, migrations.RunPython.noop),
    ]
