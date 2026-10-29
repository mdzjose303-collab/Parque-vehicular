import calendar
import datetime

from django.db import migrations


MONTHS = {
    '5': ((1, 2), (7, 8)), '6': ((1, 2), (7, 8)),
    '7': ((2, 3), (8, 9)), '8': ((2, 3), (8, 9)),
    '3': ((3, 4), (9, 10)), '4': ((3, 4), (9, 10)),
    '1': ((4, 5), (10, 11)), '2': ((4, 5), (10, 11)),
    '9': ((5, 6), (11, 12)), '0': ((5, 6), (11, 12)),
}


def discard_incompatible_completions(apps, schema_editor):
    Verification = apps.get_model('core', 'VerificacionVehicular')
    for verification in Verification.objects.select_related('vehiculo').all():
        ending = next(
            (character for character in reversed(str(verification.vehiculo.placas or '')) if character.isdigit()),
            None,
        )
        if ending not in MONTHS:
            continue

        changed = []
        for number, (start_month, end_month) in enumerate(MONTHS[ending], 1):
            marker_field = f'realizado_{number}er_periodo_at' if number == 1 else 'realizado_2do_periodo_at'
            date_field = 'fecha_verificacion' if number == 1 else 'fecha_verificacion_2do_periodo'
            marker = getattr(verification, marker_field)
            actual_date = getattr(verification, date_field)
            start = datetime.date(verification.anio, start_month, 1)
            limit = datetime.date(
                verification.anio, end_month,
                calendar.monthrange(verification.anio, end_month)[1],
            )
            if marker and (not actual_date or actual_date < start):
                setattr(verification, marker_field, None)
                setattr(verification, date_field, None)
                changed.extend([marker_field, date_field])

        verification.estado = (
            'VERIFICADO'
            if verification.realizado_1er_periodo_at and verification.realizado_2do_periodo_at
            else 'PENDIENTE'
        )
        changed.append('estado')
        verification.save(update_fields=list(dict.fromkeys(changed)))


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0017_reiniciar_calendario_verificaciones'),
    ]

    operations = [
        migrations.RunPython(discard_incompatible_completions, migrations.RunPython.noop),
    ]
