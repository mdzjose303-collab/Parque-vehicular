"""Exports the filtered service-spend analysis without changing system data."""
from io import BytesIO
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from .pdf_layout import dibujar_membrete


BLUE = colors.HexColor('#163A63')
LIGHT_BLUE = colors.HexColor('#EDF3F9')
TEXT = colors.HexColor('#263648')
PDF_BODY = ParagraphStyle('AnalysisBody', fontName='Helvetica', fontSize=7, leading=9, textColor=TEXT, alignment=TA_LEFT)
PDF_HEADER = ParagraphStyle('AnalysisHeader', parent=PDF_BODY, fontName='Helvetica-Bold', textColor=BLUE)
PDF_SECTION = ParagraphStyle('AnalysisSection', parent=PDF_HEADER, fontSize=12, leading=15, spaceBefore=10, spaceAfter=7)


def _paragraph(value, header=False):
    if value is None or value == '':
        value = '-'
    return Paragraph(escape(str(value)).replace('\n', '<br/>'), PDF_HEADER if header else PDF_BODY)


def _money(value):
    return f'${value or 0:,.2f}'


def _date(value):
    return value.strftime('%d/%m/%Y') if value else '-'


def _table(headers, rows, widths=None, font_size=7):
    data = [[_paragraph(value, True) for value in headers]]
    data.extend([[_paragraph(value) for value in row] for row in rows])
    table = Table(data, colWidths=widths, repeatRows=1, hAlign='LEFT', splitByRow=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), LIGHT_BLUE),
        ('GRID', (0, 0), (-1, -1), .35, colors.HexColor('#CBD5E1')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('FONTSIZE', (0, 0), (-1, -1), font_size),
    ]))
    return table


def bajas_autopartes_pdf_response(bajas, fecha=None, *, membrete='gds'):
    output = BytesIO()
    periodo = fecha.strftime('%d/%m/%Y') if fecha else 'Todas las fechas'
    rows = [
        (
            _date(baja.fecha),
            f'{baja.vehiculo.nombre_vehiculo or baja.vehiculo.marca} · {baja.vehiculo.placas}',
            baja.autoparte,
            baja.motivo,
            (baja.registrada_por.get_full_name() or baja.registrada_por.username) if baja.registrada_por else '-',
        )
        for baja in bajas
    ]
    story = [
        _table(('Fecha', 'Vehículo', 'Autoparte', 'Motivo', 'Registró'), rows, [62, 145, 108, 248, 133], 8)
        if rows else Paragraph('No hay bajas registradas para este periodo.', PDF_SECTION)
    ]

    def page(canvas, doc):
        canvas.saveState()
        dibujar_membrete(canvas, membrete, (42, 527, 112, 62), (634, 559, 102, 24))
        canvas.setFillColor(BLUE)
        canvas.setFont('Helvetica-Bold', 16)
        canvas.drawString(42, 523, 'Baja de autopartes')
        canvas.setFont('Helvetica', 9)
        canvas.drawString(42, 507, f'{periodo} · {len(rows)} registro(s)')
        canvas.drawRightString(750, 24, f'Página {doc.page}')
        canvas.restoreState()

    document = SimpleDocTemplate(
        output, pagesize=landscape(letter), leftMargin=42, rightMargin=42,
        topMargin=120, bottomMargin=45, title='Baja de autopartes',
    )
    document.build(story, onFirstPage=page, onLaterPages=page)
    response = HttpResponse(output.getvalue(), content_type='application/pdf')
    sufijo = fecha.isoformat() if fecha else 'todas'
    response['Content-Disposition'] = f'attachment; filename="bajas-autopartes-{sufijo}.pdf"'
    response['Cache-Control'] = 'private, no-store'
    return response


def service_analysis_pdf_response(context, *, membrete='gds'):
    services = list(context['servicios_exportacion'])
    output = BytesIO()
    story = [
        Paragraph('Resumen general', PDF_SECTION),
        _table(
            ('Periodo', 'Categoría', 'Servicios', 'Gasto total'),
            [(context['periodo_nombre'], dict(context['categorias']).get(context['categoria'], 'Todas'), context['total_servicios'], _money(context['total_gasto']))],
            [170, 170, 120, 150],
        ),
        Spacer(1, 8),
        Paragraph('Gasto por categoría', PDF_SECTION),
        _table(
            ('Categoría', 'Servicios', 'Gasto'),
            [(item['nombre'], item['servicios'], _money(item['total'])) for item in context['por_categoria']],
            [260, 130, 220],
        ),
        Spacer(1, 8),
        Paragraph('Gasto por vehículo', PDF_SECTION),
        _table(
            ('Vehículo', 'Placas', 'Servicios', 'Gasto'),
            [(item['nombre'], item['vehiculo__placas'], item['servicios'], _money(item['total'])) for item in context['por_vehiculo']],
            [230, 120, 110, 150],
        ),
        PageBreak(),
        Paragraph('Detalle de servicios incluidos', PDF_SECTION),
        _table(
            ('Fecha', 'Vehículo', 'Placas', 'Categoría', 'Proveedor', 'Folio', 'Kilometraje', 'Costo con IVA'),
            [(
                _date(service.fecha_servicio_realizado),
                service.vehiculo.nombre_vehiculo or service.vehiculo.placas,
                service.vehiculo.placas,
                service.get_categoria_display(),
                service.proveedor or '-',
                service.folio or '-',
                service.kilometraje if service.kilometraje is not None else '-',
                _money(service.costo_con_iva),
            ) for service in services],
            [62, 115, 70, 92, 105, 75, 72, 84],
            6,
        ),
    ]

    generated = timezone.localtime().strftime('%d/%m/%Y %H:%M')

    def page(canvas, doc):
        canvas.saveState()
        dibujar_membrete(canvas, membrete, (42, 527, 112, 62), (634, 559, 102, 24))
        canvas.setFillColor(BLUE)
        canvas.setFont('Helvetica-Bold', 16)
        canvas.drawString(42, 523, 'Análisis de gastos vehiculares')
        canvas.setFont('Helvetica', 8)
        canvas.drawString(42, 507, f"Periodo: {context['periodo_nombre']}")
        canvas.setStrokeColor(colors.HexColor('#CBD5E1'))
        canvas.line(42, 496, 750, 496)
        canvas.line(42, 32, 750, 32)
        canvas.drawString(42, 20, f'Exportado: {generated}')
        canvas.drawRightString(750, 20, f'Página {doc.page}')
        canvas.restoreState()

    document = SimpleDocTemplate(
        output, pagesize=landscape(letter), leftMargin=42, rightMargin=42,
        topMargin=120, bottomMargin=45, title='Análisis de gastos vehiculares',
        author='Sistema de gestión vehicular',
    )
    document.build(story, onFirstPage=page, onLaterPages=page)
    response = HttpResponse(output.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="analisis_gastos.pdf"'
    response['Cache-Control'] = 'private, no-store'
    return response


def _style_sheet(sheet, widths=None, freeze='A2', currency_columns=()):
    sheet.freeze_panes = freeze
    sheet.auto_filter.ref = sheet.dimensions
    fill = PatternFill('solid', fgColor='DCEBFA')
    for cell in sheet[1]:
        cell.font = Font(bold=True, color='163A63')
        cell.fill = fill
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    sheet.row_dimensions[1].height = 30
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical='top', wrap_text=True)
    if widths:
        for index, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(index)].width = width
    for column in currency_columns:
        for cell in sheet[column][1:]:
            cell.number_format = '$#,##0.00'


def service_analysis_xlsx_response(context):
    services = list(context['servicios_exportacion'])
    workbook = Workbook()
    summary = workbook.active
    summary.title = 'Resumen'
    summary.append(['Concepto', 'Valor'])
    summary.append(['Periodo', context['periodo_nombre']])
    summary.append(['Categoría aplicada', dict(context['categorias']).get(context['categoria'], 'Todas')])
    summary.append(['Servicios incluidos', context['total_servicios']])
    summary.append(['Gasto total', float(context['total_gasto'] or 0)])
    summary['B5'].number_format = '$#,##0.00'
    _style_sheet(summary, [28, 28], freeze='A2')

    detail = workbook.create_sheet('Detalle de servicios')
    detail.append([
        'ID', 'Fecha realizada', 'Fecha inspección', 'Vehículo', 'Placas', 'Empresa',
        'Categoría', 'Proveedor', 'Personal que reporta', 'Kilometraje', 'Servicio mecánico',
        'Trabajo realizado', 'Folio', 'Folio fiscal', 'Costo con IVA', 'Próximo servicio km',
        'Próxima fecha', 'Observaciones',
    ])
    for service in services:
        detail.append([
            service.pk, service.fecha_servicio_realizado, service.fecha_inspeccion,
            service.vehiculo.nombre_vehiculo or service.vehiculo.placas, service.vehiculo.placas,
            getattr(service.vehiculo.empresa_propietaria, 'nombre', '') if service.vehiculo.empresa_propietaria_id else '',
            service.get_categoria_display(), service.proveedor or '', service.personal_reporta_falla or '',
            service.kilometraje, service.servicio_mecanico or '', service.servicio_realizado_reportado or '',
            service.folio or '', service.folio_fiscal or '', float(service.costo_con_iva or 0),
            service.proximo_servicio_km, service.proximo_servicio_fecha, service.observaciones_pendientes or '',
        ])
    _style_sheet(detail, [10, 15, 15, 24, 14, 22, 20, 22, 24, 15, 35, 35, 18, 22, 16, 20, 16, 35], currency_columns=('O',))
    for row in detail.iter_rows(min_row=2):
        for index in (2, 3, 17):
            row[index - 1].number_format = 'dd/mm/yyyy'

    by_category = workbook.create_sheet('Por categoría')
    by_category.append(['Categoría', 'Servicios', 'Gasto'])
    for item in context['por_categoria']:
        by_category.append([item['nombre'], item['servicios'], float(item['total'] or 0)])
    _style_sheet(by_category, [28, 15, 18], currency_columns=('C',))

    by_vehicle = workbook.create_sheet('Por vehículo')
    by_vehicle.append(['Vehículo', 'Placas', 'Servicios', 'Gasto'])
    for item in context['por_vehiculo']:
        by_vehicle.append([item['nombre'], item['vehiculo__placas'], item['servicios'], float(item['total'] or 0)])
    _style_sheet(by_vehicle, [28, 16, 15, 18], currency_columns=('D',))

    leaders = workbook.create_sheet('Líderes por categoría')
    leaders.append(['Categoría', 'Vehículo', 'Placas', 'Gasto'])
    for item in context['lideres']:
        leaders.append([item['categoria'], item['vehiculo'], item['placas'], float(item['total'] or 0)])
    _style_sheet(leaders, [25, 28, 16, 18], currency_columns=('D',))

    output = BytesIO()
    workbook.save(output)
    response = HttpResponse(
        output.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = 'attachment; filename="analisis_gastos.xlsx"'
    response['Cache-Control'] = 'private, no-store'
    return response
