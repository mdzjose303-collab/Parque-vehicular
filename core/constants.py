from collections import OrderedDict


FUNCIONES_VEHICULARES = OrderedDict([
    ('INSTALACION_VEHICULO_PEQUENO', 'Instalaciones donde se requiere vehiculos pequeños'),
    ('INSTALACION_VEHICULO_GRANDE', 'Instalaciones donde se requiere un vehiculo mas grande'),
    ('LEVANTAMIENTO_ENTREGA_PROYECTO', 'Para levantamientos o entrega de proyectos'),
    ('DOCUMENTACION_LICITACION', 'Para entrega de documentacion o equipos de licitación'),
    ('DILIGENCIAS_OFICINA', 'Para diligencias de oficina'),
])


FUNCIONES_VEHICULARES_LEGACY = {
    'CARGA': 'Carga',
    'PASAJEROS': 'Pasajeros',
    'SERVICIO': 'Servicio',
    'ESPECIAL': 'Especial',
}


def etiqueta_funcion_vehicular(clave):
    return (
        FUNCIONES_VEHICULARES.get(clave)
        or FUNCIONES_VEHICULARES_LEGACY.get(clave)
        or (clave or '').replace('_', ' ').title()
    )
NIVELES_COMBUSTIBLE = [
    {'valor': 100, 'etiqueta': '1'},
    {'valor': 88, 'etiqueta': '7/8'},
    {'valor': 75, 'etiqueta': '3/4'},
    {'valor': 63, 'etiqueta': '5/8'},
    {'valor': 50, 'etiqueta': '1/2'},
    {'valor': 38, 'etiqueta': '3/8'},
    {'valor': 25, 'etiqueta': '1/4'},
    {'valor': 13, 'etiqueta': '1/8'},
]

