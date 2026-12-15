from reportlab.platypus import PageBreak

from .pdf_layout import section, pdf_response, money
from .alerts import verification_period_items

def _payment_rows(period):
    rows = [('Importe', money(period['importe']))]
    if period['comision'] is not None:
        rows.append(('Comisión', money(period['comision'])))
    return rows


def verification_pdf_response(v, *, membrete='gds'):
    story = []
    periods = sorted(verification_period_items([v]), key=lambda p: p['periodo_numero'])
    section(story, '01  Identificación del vehículo', [
        ('Vehículo', v.vehiculo.nombre_vehiculo or v.vehiculo.marca), ('Placas', v.vehiculo.placas),
        ('Año del registro', v.anio), ('Terminación', periods[0]['terminacion'] if periods else '-'),
        ('Color', periods[0]['color_nombre'] if periods else '-'), ('Registro de verificación', v.pk)])
    for p in periods:
        section(story, f'0{p["periodo_numero"] + 1}  {p["periodo_nombre"]}', [
            ('Rango de fechas', p['rango_fechas']), ('Fecha de verificación', p['fecha_verificacion']),
            *_payment_rows(p), ('Estado actual', p['etiqueta']),
            ('Inicio de advertencia', p['fecha_inicio']), ('Fecha límite', p['fecha_limite']),
            ('Detalle', p['detalle_alerta']), ('Realización registrada', p['realizado_at'])])
    section(story, '04  Observaciones generales', [('Observaciones', v.observaciones)])
    return pdf_response('Verificación vehicular', f'Registro #{v.pk}  |  Placas: {v.vehiculo.placas}  |  Año: {v.anio}', f'verificacion_{v.pk}_{v.anio}.pdf', story, membrete=membrete)


def verification_history_pdf_response(vehicle, records, *, membrete='gds'):
    records = list(records)
    story = []
    section(story, '01  Identificación del vehículo', [
        ('Vehículo', vehicle.nombre_vehiculo or vehicle.marca),
        ('Placas', vehicle.placas),
        ('Total de años registrados', len(records)),
    ])

    for index, record in enumerate(records):
        if index:
            story.append(PageBreak())
        periods = sorted(
            verification_period_items([record]),
            key=lambda period: period['periodo_numero'],
        )
        section(story, f'Año {record.anio}', [
            ('Registro', record.pk),
            ('Terminación', periods[0]['terminacion'] if periods else '-'),
            ('Color', periods[0]['color_nombre'] if periods else '-'),
            ('Estado general', record.estado),
        ])
        for period in periods:
            section(story, period['periodo_nombre'], [
                ('Rango de fechas', period['rango_fechas']),
                ('Fecha de verificación', period['fecha_verificacion']),
                *_payment_rows(period),
                ('Estado', period['etiqueta']),
                ('Fecha límite', period['fecha_limite']),
                ('Detalle', period['detalle_alerta']),
            ])
        section(story, 'Observaciones', [('Observaciones', record.observaciones)])

    return pdf_response(
        'Historial de verificaciones',
        f'Placas: {vehicle.placas}  |  Todos los años registrados',
        f'historial_verificaciones_{vehicle.placas}.pdf',
        story,
        membrete=membrete,
    )
