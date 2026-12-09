from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from django.utils import timezone
from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle

from .pdf_layout import BLUE, LABEL, money, para, pdf_response

TABLA_TEXTO = ParagraphStyle('ComisionTabla', parent=LABEL, fontName='Helvetica', fontSize=8, leading=10)
TABLA_ETIQUETA = ParagraphStyle('ComisionEtiqueta', parent=TABLA_TEXTO, fontName='Helvetica-Bold')
TABLA_TITULO = ParagraphStyle('ComisionTitulo', parent=LABEL, textColor=colors.white, leading=10)


def section(story, title, rows, headers=None, *, label_columns=()):
    widths = {2: [154, 362], 3: [114, 294, 108], 4: [98, 160, 98, 160]}[len(rows[0])]
    if title == 'Niveles de combustible':
        widths = [258, 258]
    elif title == 'Recargas del viaje':
        widths = [120, 226, 170]
    data = [
        [
            cell if isinstance(cell, Drawing) else para(cell, TABLA_ETIQUETA if index in label_columns else TABLA_TEXTO)
            for index, cell in enumerate(row)
        ]
        for row in rows
    ]
    if headers:
        data.insert(0, [para(header, LABEL) for header in headers])
    banner = Table([[Paragraph(title, TABLA_TITULO)]], colWidths=[516])
    banner.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), BLUE)]))
    table = Table(data, colWidths=widths, repeatRows=int(bool(headers)), splitInRow=1)
    table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('GRID', (0, 0), (-1, -1), .35, colors.HexColor('#A9B9CE')),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    banner.keepWithNext = True
    story.extend([banner, table, Spacer(1, 5)])


def barra_combustible(nivel):
    dibujo = Drawing(145, 29)
    dibujo.add(Rect(0, 16, 144, 7, fillColor=colors.HexColor('#DBEAFE'), strokeColor=None))
    if nivel is not None:
        dibujo.add(Rect(0, 16, 144 * nivel / 100, 7, fillColor=BLUE, strokeColor=None))
    for posicion in (0, 36, 72, 108, 144):
        dibujo.add(Line(posicion, 11, posicion, 15, strokeColor=colors.HexColor('#64748B')))
    etiqueta = 'Sin registro' if nivel is None else f'{nivel} %'
    dibujo.add(String(72, 2, etiqueta, textAnchor='middle', fontName='Helvetica', fontSize=8))
    return dibujo


def comision_pdf(comision, resumen, membrete):
    viaje = comision.operacion
    unidad = viaje.vehiculo
    historia = []
    nombre_unidad = unidad.nombre_vehiculo or unidad.marca or unidad.placas
    acompanantes = ', '.join(str(persona) for persona in viaje.acompanantes.all())
    section(historia, 'Datos de la visita', [
        ('Destino', viaje.destino, 'Proyecto o motivo', viaje.motivo),
        ('Conductor asignado', viaje.conductor_nombre, 'Personal acompañante', acompanantes),
        ('Unidad y placas', f'{nombre_unidad} · {unidad.placas}', 'TAG asignado', str(viaje.tag).replace('\n', ' ') if viaje.tag else None),
        ('Tarjeta de gasolina', str(viaje.tarjeta_gasolina) if viaje.tarjeta_gasolina else None, 'Número de vehículo en Ferche', comision.numero_ferche),
        ('Personal externo', comision.personal_externo, 'Fecha de salida', timezone.localtime(viaje.hora_salida).strftime('%d/%m/%Y %H:%M') if viaje.hora_salida else None),
        ('Viáticos asignados en efectivo', money(comision.efectivo), 'Viáticos adicionales por transferencia', money(comision.transferencia)),
    ], label_columns=(0, 2))
    section(
        historia, 'Niveles de combustible',
        [tuple(barra_combustible(nivel) for _, nivel in resumen['niveles'])],
        headers=tuple(etiqueta for etiqueta, _ in resumen['niveles']),
    )
    if comision.nivel_recarga is not None:
        section(historia, 'Nivel general del formato anterior', [('Nivel registrado', f'{comision.nivel_recarga} %')])
    if resumen['cargas']:
        section(historia, 'Recargas del viaje', [
            (
                timezone.localtime(carga.registrada_en).strftime('%d/%m/%Y %H:%M'),
                f'{money(carga.monto)} · {carga.etiqueta_pago or "Pendiente de clasificar"}',
                barra_combustible(carga.nivel_recarga),
            )
            for carga in resumen['cargas']
        ], headers=('Fecha y hora', 'Importe y forma de pago', 'Nivel después de cargar'))
    for etiqueta, gastos, subtotal in resumen['grupos']:
        if gastos:
            section(historia, etiqueta, [
                *((fecha, concepto, money(monto)) for fecha, concepto, _, monto in gastos),
                (' ', 'Subtotal', money(subtotal)),
            ], headers=('Fecha y hora', 'Concepto', 'Monto MXN'))

    saldo = resumen['saldo']
    etiqueta_saldo = 'Reembolso al personal' if saldo is not None and saldo < 0 else 'Devolución de fondos'
    cierre = []
    section(cierre, 'Comprobación de gastos', [
        ('Gasto total del viaje', money(resumen['total'])),
        (etiqueta_saldo, money(abs(saldo)) if saldo is not None else 'Pendiente de calcular'),
    ])

    firmas = Table([
        ['', '', ''],
        ['', '', para('Entrega viático', LABEL)],
        ['', '', para(comision.entrega or ' ')],
        ['', '', ''],
        [para('Recibe viáticos, TAG, tarjeta o efectivo', LABEL), '', para('Realiza comprobación', LABEL)],
        [para(comision.recibe or viaje.conductor_nombre), '', para(comision.comprueba or ' ')],
    ], colWidths=[200, 116, 200], rowHeights=[23, None, None, 23, None, None])
    firmas.setStyle(TableStyle([
        ('LINEBELOW', (2, 0), (2, 0), .6, colors.black),
        ('LINEBELOW', (0, 3), (0, 3), .6, colors.black),
        ('LINEBELOW', (2, 3), (2, 3), .6, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 10),
    ]))
    nota = Table([[para('NOTA  Incluye la comprobación de gastos con facturas, tickets, remisiones u otros comprobantes.')]], colWidths=[516])
    nota.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#FFF2AA'))]))
    cierre.extend([Spacer(1, 6), firmas, Spacer(1, 7), nota])
    historia.append(KeepTogether(cierre))
    fecha = timezone.localtime(viaje.hora_salida).strftime('%d/%m/%Y') if viaje.hora_salida else 'Sin fecha'
    return pdf_response(
        'Comprobación de viaje', f'Viaje {viaje.pk} · {fecha} · {unidad.placas}',
        f'comision-viaje-{viaje.pk}.pdf', historia, membrete=membrete,
    )
