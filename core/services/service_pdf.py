from .pdf_layout import section, pdf_response, money

def service_pdf_response(s):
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
    return pdf_response('Servicio vehicular', f'Registro #{s.pk}  |  Placas: {s.vehiculo.placas}', f'servicio_{s.pk}.pdf', story)
