from io import BytesIO
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from .pdf_layout import dibujar_membrete


BLUE = colors.HexColor('#163A63')
GREEN = colors.HexColor('#D1FAE5')
GRID = colors.HexColor('#94A3B8')
TEXT = colors.HexColor('#172033')
CELL = ParagraphStyle('IncidentCell', fontName='Helvetica', fontSize=7, leading=9, textColor=TEXT)
HEADER = ParagraphStyle('IncidentHeader', parent=CELL, fontName='Helvetica-Bold', textColor=BLUE)
TITLE = ParagraphStyle('IncidentTitle', parent=HEADER, fontSize=14, leading=18, spaceAfter=10)


def _paragraph(value, header=False):
    text = 'Sin registro' if value in (None, '') else str(value)
    return Paragraph(escape(text).replace('\n', '<br/>'), HEADER if header else CELL)


def _styled_table(data, widths, repeat_rows=1):
    table = Table(data, colWidths=widths, repeatRows=repeat_rows, hAlign='LEFT', splitByRow=1)
    table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), .45, GRID),
        ('BACKGROUND', (0, 0), (-1, 0), GREEN),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    return table


def _photo_cell(incident):
    images = []
    for photo in incident.fotos.all()[:3]:
        try:
            image = Image(photo.archivo.path)
            image._restrictSize(68, 52)
            images.append(image)
        except Exception:
            continue
    if not images:
        return _paragraph('Sin imágenes')
    table = Table([images], colWidths=[72] * len(images), hAlign='LEFT')
    table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('LEFTPADDING', (0, 0), (-1, -1), 1),
        ('RIGHTPADDING', (0, 0), (-1, -1), 1),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
    ]))
    return table


def incident_pdf_response(vehicle, incidents, *, membrete='gds'):
    incidents = list(incidents)
    output = BytesIO()
    generated = timezone.localtime().strftime('%d/%m/%Y %H:%M')
    doc = SimpleDocTemplate(
        output, pagesize=landscape(letter), leftMargin=34, rightMargin=34,
        topMargin=100, bottomMargin=42, title='Incidencias vehiculares',
        author='Sistema de gestión vehicular',
    )
    story = [
        Paragraph('Incidencias vehiculares', TITLE),
        Paragraph(f'Unidad: {escape(vehicle.nombre_vehiculo or vehicle.placas)} · Matrícula: {escape(vehicle.placas)}', HEADER),
        Spacer(1, 10),
    ]
    vehicle_headers = ['Nombre', 'Matrícula', 'Número de serie', 'Kilometraje', 'Marca', 'Tipo', 'Año', 'Caja']
    vehicle_values = [
        vehicle.nombre_vehiculo or 'Sin nombre', vehicle.placas, vehicle.numero_serie,
        f'{vehicle.kilometraje_actual:,} km', vehicle.marca, vehicle.tipo_vehiculo,
        vehicle.anio, 'Sí' if vehicle.tiene_caja else 'No',
    ]
    story.extend([
        _styled_table(
            [[_paragraph(value, True) for value in vehicle_headers], [_paragraph(value) for value in vehicle_values]],
            [91, 76, 112, 76, 82, 92, 48, 48],
        ),
        Spacer(1, 14),
        Paragraph('Historial de incidencias', TITLE),
    ])
    incident_rows = [[
        _paragraph('Folio', True), _paragraph('Fecha', True),
        _paragraph('Descripción', True), _paragraph('Imágenes', True),
    ]]
    for incident in incidents:
        incident_rows.append([
            _paragraph(incident.pk),
            _paragraph(timezone.localtime(incident.created_at).strftime('%d/%m/%Y %H:%M')),
            _paragraph(incident.descripcion),
            _photo_cell(incident),
        ])
    if len(incident_rows) == 1:
        incident_rows.append([
            _paragraph('—'), _paragraph('—'),
            _paragraph('Sin incidencias registradas'), _paragraph('Sin imágenes'),
        ])
    story.extend([_styled_table(incident_rows, [55, 105, 330, 235]), Spacer(1, 12)])

    def footer(canvas, document):
        canvas.saveState()
        dibujar_membrete(canvas, membrete, (34, 525, 130, 64), (656, 550, 102, 24))
        canvas.setStrokeColor(GRID)
        canvas.line(34, 30, 758, 30)
        canvas.setFillColor(BLUE)
        canvas.setFont('Helvetica', 8)
        canvas.drawString(34, 18, f'Exportado: {generated}')
        canvas.drawRightString(758, 18, f'Página {document.page}')
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    response = HttpResponse(output.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="incidencias_{vehicle.placas}.pdf"'
    response['Cache-Control'] = 'private, no-store'
    return response
