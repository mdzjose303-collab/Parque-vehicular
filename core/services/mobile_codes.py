import secrets
from ..models import OperacionVehicular


def generate_mobile_code():
    """Cuatro dígitos, sin repetir códigos de salida o regreso aún abiertos."""
    occupied = {
        str(code)
        for pair in OperacionVehicular.objects.filter(estado='ABIERTA').values_list(
            'mobile_checklist_code', 'mobile_regreso_code',
        )
        for code in pair if code
    }
    available = [str(number) for number in range(1000, 10000) if str(number) not in occupied]
    if not available:
        raise ValueError('No hay códigos disponibles. Cierra las operaciones pendientes antes de generar otro.')
    return secrets.choice(available)
