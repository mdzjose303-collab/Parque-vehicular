from pathlib import Path

from django.conf import settings
from django.utils import timezone
from reportlab.lib import colors
from reportlab.platypus import Image, Paragraph, Spacer, Table, TableStyle

from .pdf_layout import HEADING, section, pdf_response, money


def vehicle_photos(story, photos):
    images = []
    for photo in photos[:4]:
        path = Path(settings.MEDIA_ROOT) / photo.archivo.name
        if not path.is_file():
            continue
        try:
            image = Image(str(path))
            image._restrictSize(245, 160)
            images.append(image)
        except Exception:
            continue
    if not images:
        return
    story.append(Paragraph('05  Fotografías del vehículo', HEADING))
    rows = [images[index:index + 2] for index in range(0, len(images), 2)]
    if len(rows[-1]) == 1:
        rows[-1].append('')
    table = Table(rows, colWidths=[258, 258], hAlign='LEFT')
    table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('BOX', (0, 0), (-1, -1), .45, colors.HexColor('#CCD8E4')),
        ('INNERGRID', (0, 0), (-1, -1), .45, colors.HexColor('#CCD8E4')),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.extend([table, Spacer(1, 5)])


def vehicle_pdf_response(v, *, membrete='gds'):
    story = []
    section(story, '01  Identificación', [
        ('Registro', v.pk), ('Nombre del vehículo', v.nombre_vehiculo),
        ('Placas', v.placas), ('Empresa propietaria', v.empresa_propietaria.nombre),
        ('Marca', v.marca), ('Año', v.anio), ('Tipo de vehículo', v.tipo_vehiculo),
        ('Número de serie', v.numero_serie), ('Color', v.color)])
    section(story, '02  Operación y características', [
        ('Funciones asignadas', v.funciones_vehiculares_texto()),
        ('Número de cilindros', v.numero_cilindros),
        ('Tipo de combustible', v.get_tipo_combustible_display()),
        ('Capacidad del tanque', f'{v.capacidad_tanque_litros:.2f} L' if v.capacidad_tanque_litros is not None else 'Sin especificar'),
        ('Kilometraje actual', f'{v.kilometraje_actual:,} km'),
        ('Derecho vehicular anual', money(v.derecho_vehicular_anual))])
    section(story, '03  Caja', [
        ('Tiene caja', v.tiene_caja), ('Largo', v.caja_largo),
        ('Ancho', v.caja_ancho), ('Alto', v.caja_alto)])
    section(story, '04  Descripción', [('Descripción del vehículo', v.descripcion)])
    def stamp(raw):
        return timezone.localtime(raw).strftime('%d/%m/%Y %H:%M') if raw else None
    vehicle_photos(story, list(v.fotos.all()))
    section(story, '06  Control del registro', [
        ('Fecha de alta', stamp(v.created_at)), ('Última actualización', stamp(v.updated_at))])
    return pdf_response('Ficha del vehículo', f'Registro #{v.pk}  |  Placas: {v.placas}', f'vehiculo_{v.pk}.pdf', story, membrete=membrete)
