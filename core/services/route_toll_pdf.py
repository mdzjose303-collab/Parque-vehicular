from .pdf_layout import money, pdf_response, section


def route_toll_pdf_response(route, *, membrete='gds'):
    story = []
    section(story, '01  Ruta', [
        ('Nombre', route.nombre),
        ('Origen', route.origen),
        ('Destino', route.destino),
        ('Tipo de vehículo', route.tipo_vehiculo),
        ('Fecha de actualización', route.fecha_actualizacion),
    ])
    rows = [
        (index, toll.nombre, money(toll.costo_ida), money(toll.costo_regreso))
        for index, toll in enumerate(route.casetas.all(), start=1)
    ]
    section(story, '02  Desglose de casetas', rows, headers=('#', 'Caseta', 'Ida', 'Regreso'))
    section(story, '03  Estimación', [
        ('Total de ida', money(route.total_ida)),
        ('Total de regreso', money(route.total_regreso)),
        ('Viaje redondo', money(route.total_redondo)),
        ('Viáticos', money(route.viaticos)),
        ('Total estimado', money(route.total_viaje_estimado)),
        ('Observaciones', route.observaciones),
    ])
    return pdf_response(
        'Estimación de ruta y casetas',
        f'{route.origen} - {route.destino}  |  {route.tipo_vehiculo}',
        f'ruta_casetas_{route.pk}.pdf',
        story,
        membrete=membrete,
    )
