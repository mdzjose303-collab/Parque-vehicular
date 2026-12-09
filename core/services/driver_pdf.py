from .pdf_layout import section, pdf_response
from django.utils import timezone


def driver_pdf_response(c, *, membrete='gds'):
    story = []
    section(story, '01  Datos generales', [
        ('Registro', c.pk), ('Nombre completo', c.nombre), ('Empresa', c.empresa.nombre)])
    estado = ('Sin fecha de vencimiento' if not c.licencia_vencimiento else
              'Vencida' if c.licencia_vencida() else
              'Próxima a vencer' if c.licencia_prox_a_vencer() else 'Vigente')
    section(story, '02  Licencia de conducir', [
        ('Tipo de licencia', c.tipo_licencia), ('Número de licencia', c.licencia_numero),
        ('Fecha de emisión', c.licencia_emision), ('Fecha de vencimiento', c.licencia_vencimiento),
        ('Vigencia al exportar', estado)])
    section(story, '03  Información complementaria', [
        ('Tipo de sangre', c.tipo_sangre), ('Restricciones', c.restricciones)])
    def stamp(raw):
        return timezone.localtime(raw).strftime('%d/%m/%Y %H:%M') if raw else None
    section(story, '04  Control del registro', [
        ('Fecha de alta', stamp(c.created_at)), ('Última actualización', stamp(c.updated_at))])
    return pdf_response('Ficha del conductor', f'Registro #{c.pk}', f'conductor_{c.pk}.pdf', story, membrete=membrete)
