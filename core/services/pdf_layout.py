"""Shared printable tables for administrative exports, generated in memory."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from django.http import HttpResponse
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer

BLUE = colors.HexColor('#163A63')
LIGHT = colors.HexColor('#EDF3F9')
BODY = ParagraphStyle('Body', fontName='Helvetica', fontSize=9, leading=13, textColor=colors.HexColor('#263648'), alignment=TA_LEFT)
LABEL = ParagraphStyle('Label', parent=BODY, fontName='Helvetica-Bold', textColor=BLUE)
HEADING = ParagraphStyle('Section', parent=LABEL, fontSize=11, leading=15, spaceBefore=12, spaceAfter=7, keepWithNext=True)

def display(raw):
    if raw is None or raw == '':
        return 'Sin registro'
    if isinstance(raw, bool):
        return 'Sí' if raw else 'No'
    if hasattr(raw, 'strftime'):
        return raw.strftime('%d/%m/%Y')
    return str(raw)

def money(raw):
    return f'${raw:,.2f}' if raw is not None else 'Sin registro'

def para(raw, style=BODY):
    return Paragraph(escape(display(raw)).replace('\n', '<br/>'), style)

def section(story, title, rows, headers=None):
    story.append(Paragraph(escape(title), HEADING))
    count = len(rows[0]) if rows else 2
    widths = [152, 364] if count == 2 else ([35, 241, 120, 120] if count == 4 else [116, 200, 200])
    data = [[para(cell, LABEL if i == 0 else BODY) for i, cell in enumerate(row)] for row in rows]
    if headers:
        data.insert(0, [para(cell, LABEL) for cell in headers])
    table = Table(data, colWidths=widths, repeatRows=1 if headers else 0, hAlign='LEFT', splitByRow=1, splitInRow=1)
    table.setStyle(TableStyle([
        ('VALIGN',(0,0),(-1,-1),'TOP'), ('GRID',(0,0),(-1,-1),.45,colors.HexColor('#CCD8E4')),
        ('BACKGROUND',(0,0),(0,-1),LIGHT), ('LEFTPADDING',(0,0),(-1,-1),10),
        ('RIGHTPADDING',(0,0),(-1,-1),10), ('TOPPADDING',(0,0),(-1,-1),8),
        ('BOTTOMPADDING',(0,0),(-1,-1),8),
    ]))
    if headers:
        table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),LIGHT)]))
    story.extend([table, Spacer(1, 5)])

def seleccionar_membrete(request, empresa=None):
    elegido = (request.POST if request.method == 'POST' else request.GET).get('membrete')
    if elegido in ('gds', 'osfra'):
        return elegido
    return 'osfra' if empresa and empresa.nombre.strip().casefold() == 'osfra' else 'gds'


def dibujar_membrete(canvas, membrete, izquierda, derecha):
    logos = Path(__file__).parent / 'logos'
    def dibujar(archivo, caja):
        x, y, ancho, alto = caja
        canvas.drawImage(str(logos / archivo), x, y, width=ancho, height=alto,
                         preserveAspectRatio=True, mask='auto')
    dibujar('osfra.png' if membrete == 'osfra' else 'gds.jpg', izquierda)
    if membrete != 'osfra':
        dibujar('institucional.jpg', derecha)


def pdf_response(title, reference, filename, story, *, membrete='gds'):
    output = BytesIO()
    generated = timezone.localtime().strftime('%d/%m/%Y %H:%M')
    def page(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(BLUE)

        dibujar_membrete(canvas, membrete, (48, 690, 150, 82.78), (444, 724, 120, 27.53))
        canvas.setFont('Helvetica-Bold', 17)
        canvas.drawString(48, 688, title)
        canvas.setFont('Helvetica', 9)
        canvas.drawString(48, 669, reference)
        canvas.setStrokeColor(colors.HexColor('#CCD8E4'))
        canvas.line(48, 655, 564, 655)
        canvas.line(48, 44, 564, 44)
        canvas.setFont('Helvetica', 8)
        canvas.drawString(48, 30, f'Exportado: {generated}')
        canvas.drawRightString(564, 30, f'Página {doc.page}')
        canvas.restoreState()
    doc = SimpleDocTemplate(output, pagesize=letter, rightMargin=48, leftMargin=48, topMargin=148, bottomMargin=62, title=title, author='Sistema de gestión vehicular')
    doc.build(story, onFirstPage=page, onLaterPages=page)
    response = HttpResponse(output.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['Cache-Control'] = 'private, no-store'
    return response
