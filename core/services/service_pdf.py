from io import BytesIO

from PIL import Image as PillowImage, ImageOps
from reportlab.platypus import Image, PageBreak, Paragraph, Table

from .pdf_layout import HEADING, pdf_response, money, section


def _foto_pdf(archivo):
    if not archivo:
        return None
    try:
        with archivo.storage.open(archivo.name, 'rb') as origen, PillowImage.open(origen) as foto:
            imagen = ImageOps.exif_transpose(foto).convert('RGB')
            imagen.thumbnail((1000, 800))
            salida = BytesIO()
            imagen.save(salida, format='JPEG', quality=88)
    except (OSError, ValueError, PillowImage.DecompressionBombError):
        return None
    salida.seek(0)
    return Image(salida, width=240, height=185, kind='proportional')


def _agregar_evidencias(story, servicio):
    etapas = (
        ('Antes', (servicio.foto_antes, servicio.foto_antes_2)),
        ('Después', (servicio.foto_despues, servicio.foto_despues_2)),
    )
    grupos = []
    for etapa, archivos in etapas:
        fotos = [foto for archivo in archivos if (foto := _foto_pdf(archivo)) is not None]
        if fotos:
            grupos.append((etapa, fotos))
    if not grupos:
        return
    story.extend([PageBreak(), Paragraph('Evidencia fotográfica del servicio', HEADING)])
    for etapa, fotos in grupos:
        story.append(Paragraph(etapa, HEADING))
        story.append(Table([fotos], colWidths=[252] * len(fotos), hAlign='LEFT',
                           style=[('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                                  ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))

def service_pdf_response(s, *, membrete='gds'):
    story = []
    section(story, '01  Identificación del vehículo', [
        ('Vehículo', s.vehiculo.nombre_vehiculo), ('Placas', s.vehiculo.placas),
        ('Marca', s.vehiculo.marca), ('Registro de servicio', s.pk)])
    section(story, '02  Datos generales del servicio', [
        ('Fecha de inspección', s.fecha_inspeccion), ('Día', s.dia),
        ('Personal que reporta', s.personal_reporta_falla), ('Kilometraje', s.kilometraje),
        ('Fecha de realización', s.fecha_servicio_realizado), ('Categoría', s.get_categoria_display()),
        ('Proveedor', s.proveedor)])
    section(story, '03  Trabajo realizado', [
        ('Servicio mecánico', s.servicio_mecanico), ('Trabajo reportado', s.servicio_realizado_reportado)])
    section(story, '04  Comprobantes y costo', [
        ('Folio', s.folio), ('Folio fiscal', s.folio_fiscal), ('Costo con IVA', money(s.costo_con_iva))])
    section(story, '05  Próximo servicio', [
        ('Kilometraje programado', s.proximo_servicio_km), ('Atiende kilometraje', s.atiende_kilometraje),
        ('Fecha programada', s.proximo_servicio_fecha), ('Atiende tiempo', s.atiende_tiempo),
        ('Notas de programación', s.proximo_servicio_tiempo_notas)])
    section(story, '06  Observaciones', [('Pendientes', s.observaciones_pendientes)])
    _agregar_evidencias(story, s)
    return pdf_response('Servicio vehicular', f'Registro #{s.pk}  |  Placas: {s.vehiculo.placas}', f'servicio_{s.pk}.pdf', story, membrete=membrete)
