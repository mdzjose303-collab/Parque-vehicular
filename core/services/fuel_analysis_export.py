from io import BytesIO

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from reportlab.lib.pagesizes import landscape, letter
from reportlab.platypus import Paragraph, SimpleDocTemplate
from .pdf_layout import dibujar_membrete

from .service_analysis_export import PDF_SECTION, _money, _style_sheet, _table


def _fuel_sections(context, charges):
    summary = context['resumen']
    yield 'Resumen', ('Cargas registradas', 'Gasto total (MXN)'), [(summary['cantidad'], summary['total'])], (32, 26), ('B',)
    yield 'Por vehículo', ('Placas', 'Vehículo', 'Gasto (MXN)'), [
        (row['operacion__vehiculo__placas'], row['operacion__vehiculo__nombre_vehiculo'], row['total'])
        for row in context['por_vehiculo']
    ], (20, 40, 22), ('C',)
    yield 'Por mes', ('Mes', 'Gasto (MXN)'), [
        (row['mes'].strftime('%m/%Y'), row['total']) for row in context['por_mes']
    ], (18, 22), ('B',)
    yield 'Detalle de cargas', ('Fecha y hora', 'Placas', 'Vehículo', 'Conductor', 'Viaje', 'Monto (MXN)'), (
        (timezone.localtime(charge.registrada_en).strftime('%d/%m/%Y %H:%M'),
         charge.operacion.vehiculo.placas, charge.operacion.vehiculo.nombre_vehiculo,
         charge.operacion.conductor_nombre, charge.operacion_id, charge.monto)
        for charge in charges.iterator()
    ), (24, 18, 32, 35, 12, 22), ('F',)


def export_fuel_analysis(file_format, context, charges, *, membrete='gds'):
    output = BytesIO()
    title = 'Análisis de gastos de combustible'
    sections = _fuel_sections(context, charges)
    if file_format == 'pdf':
        document = SimpleDocTemplate(output, pagesize=landscape(letter), title=title, topMargin=100)
        story = [Paragraph(title, PDF_SECTION)]
        for name, headers, rows, widths, currency_columns in sections:
            currency_indexes = [ord(column) - ord('A') for column in currency_columns]
            formatted = [
                [_money(value) if index in currency_indexes else value for index, value in enumerate(row)]
                for row in rows
            ]
            story.extend([
                Paragraph(name, PDF_SECTION),
                _table(headers, formatted or [('Sin registros',)], [width * 4.4 for width in widths]),
            ])
        def encabezado(canvas, doc):
            dibujar_membrete(canvas, membrete, (72, 525, 130, 64), (618, 550, 102, 24))

        document.build(story, onFirstPage=encabezado, onLaterPages=encabezado)
        content_type = 'application/pdf'
    else:
        workbook = Workbook()
        workbook.remove(workbook.active)
        for name, headers, rows, widths, currency_columns in sections:
            sheet = workbook.create_sheet(name)
            sheet.append(headers)
            for row in rows:
                sheet.append(row)
                for cell in sheet[sheet.max_row]:
                    if isinstance(cell.value, str):
                        cell.data_type = 's'
            _style_sheet(sheet, widths, currency_columns=currency_columns)
        workbook.save(output)
        content_type = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    response = HttpResponse(output.getvalue(), content_type=content_type)
    response['Content-Disposition'] = f'attachment; filename="analisis_combustible.{file_format}"'
    response['Cache-Control'] = 'private, no-store'
    return response
