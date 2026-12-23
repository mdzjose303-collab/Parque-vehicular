import calendar
import datetime


VERIFICATION_GROUPS = {
    '5': ('AMARILLO', 'Amarillo', 1, 2, 7, 8),
    '6': ('AMARILLO', 'Amarillo', 1, 2, 7, 8),
    '7': ('ROSA', 'Rosa', 2, 3, 8, 9),
    '8': ('ROSA', 'Rosa', 2, 3, 8, 9),
    '3': ('ROJO', 'Rojo', 3, 4, 9, 10),
    '4': ('ROJO', 'Rojo', 3, 4, 9, 10),
    '1': ('VERDE', 'Verde', 4, 5, 10, 11),
    '2': ('VERDE', 'Verde', 4, 5, 10, 11),
    '9': ('AZUL', 'Azul', 5, 6, 11, 12),
    '0': ('AZUL', 'Azul', 5, 6, 11, 12),
}

MONTH_NAMES = (
    '', 'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
    'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
)


def plate_ending(plates):
    return next((character for character in reversed(str(plates or '')) if character.isdigit()), None)


def verification_schedule(plates, year):
    ending = plate_ending(plates)
    if ending not in VERIFICATION_GROUPS:
        raise ValueError('La placa debe contener una terminación numérica del 0 al 9.')

    color_code, color_name, first_start, first_end, second_start, second_end = VERIFICATION_GROUPS[ending]

    def period(number, start_month, end_month):
        start = datetime.date(int(year), start_month, 1)
        end = datetime.date(int(year), end_month, calendar.monthrange(int(year), end_month)[1])
        return {
            'periodo_numero': number,
            'periodo_nombre': 'Primer periodo' if number == 1 else 'Segundo periodo',
            'rango_fechas': f'{MONTH_NAMES[start_month]} - {MONTH_NAMES[end_month]}',
            'fecha_inicio': start,
            'fecha_limite': end,
        }

    return {
        'terminacion': ending,
        'color_codigo': color_code,
        'color_nombre': color_name,
        'periodos': (
            period(1, first_start, first_end),
            period(2, second_start, second_end),
        ),
    }


def ensure_vehicle_annual_verification(vehicle, year=None):
    """Creates the annual verification for one active vehicle."""
    from django.utils import timezone
    from core.models import VerificacionVehicular

    year = int(year or timezone.localdate().year)
    if vehicle.estado == 'BAJA':
        return None, False
    schedule = verification_schedule(vehicle.placas, year)
    return VerificacionVehicular.objects.get_or_create(
        vehiculo=vehicle,
        anio=year,
        defaults={
            'fechas_1er_periodo': schedule['periodos'][0]['rango_fechas'],
            'fechas_2do_periodo': schedule['periodos'][1]['rango_fechas'],
            'estado': 'PENDIENTE',
        },
    )


def ensure_annual_verifications(year=None):
    """Creates one current annual record per active vehicle and never duplicates it."""
    from django.utils import timezone
    from core.models import Vehiculo

    year = int(year or timezone.localdate().year)
    created = 0
    vehicles = Vehiculo.objects.exclude(estado='BAJA').exclude(
        verificaciones_vehiculares__anio=year,
    ).order_by('id')
    for vehicle in vehicles:
        try:
            _verification, was_created = ensure_vehicle_annual_verification(vehicle, year)
        except ValueError:
            continue
        created += int(was_created)
    return created
