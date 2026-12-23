from django.urls import include, path, re_path
from django.views.generic import RedirectView
from django.contrib.auth import views as django_auth_views
from .views import main_views, admin_views, tablet_views, mobile_views, auth_views
from .views import checklist_detallado
from .views import push_views
from .views import destination_views, cochera_views, comision_views

urlpatterns = [
    # ---------------------------------------------------------
    # Rutas Generales y Autenticación (Django Auth)
    # ---------------------------------------------------------
    path('', main_views.welcome, name='welcome'),
    re_path(r'^admin/rutas-casetas(?:/.*)?$', RedirectView.as_view(pattern_name='welcome')),
    path('api/v1/comprobaciones-viaje/', comision_views.comprobaciones_api, name='comprobaciones_api'),
    path('dashboard/', main_views.dashboard, name='dashboard'),
    path('panel-operativo/', main_views.panel_operativo, name='panel_operativo'),
    path('dashboard/operaciones/<int:id>/liberar/', main_views.operacion_liberar, name='operacion_liberar'),
    path('dashboard/operaciones/<int:id>/observaciones/', main_views.operacion_observaciones_update, name='operacion_observaciones_update'),

    path('login/', auth_views.login_view, name='login'),
    path('login/csrf/', auth_views.login_csrf_token, name='login_csrf_token'),
    path('logout/', auth_views.logout_view, name='logout'),
    path('profile/', main_views.profile_view, name='profile'),
    path('destinos/guardar/', destination_views.guardar_destino, name='guardar_destino'),
    path('notificaciones/', push_views.preferences, name='push_preferences'),
    path('notificaciones/suscripcion/', push_views.subscription, name='push_subscription'),
    path('push-worker.js', push_views.service_worker, name='push_worker'),
    path('manifest.webmanifest', push_views.manifest, name='push_manifest'),
    path('tablet/manifest.webmanifest', push_views.manifest, {'tablet': True}, name='tablet_manifest'),
    path('usuarios/', main_views.usuario_list, name='usuarios_list'),
    path('usuarios/agregar/', main_views.usuario_create, name='usuario_create'),
    path('usuarios/<int:id>/editar/', main_views.usuario_edit, name='usuario_edit'),
    path('usuarios/<int:id>/eliminar/', main_views.usuario_delete, name='usuario_delete'),
    path('usuarios/<int:id>/privilegios/', main_views.usuario_privilegios_edit, name='usuario_privilegios_edit'),
    path('usuarios/<int:id>/', main_views.usuario_detail, name='usuario_detail'),
    path('registro-conductor/<str:token>/', admin_views.conductor_public_register, name='conductor_public_register'),

    # ---------------------------------------------------------
    # Módulo Tablet / Operación Local
    # ---------------------------------------------------------
    path('tablet/', include(([
        path('', tablet_views.index, name='vehiculos'),
        path('funciones/<str:funcion>/vehiculos/', tablet_views.vehiculos_por_funcion, name='vehiculos_funcion'),
        path('vehiculos/<int:vehiculo_id>/identificar/', tablet_views.identificar, name='identificar'),
        path('vehiculos/<int:vehiculo_id>/validar-rostro/', tablet_views.validar_rostro_local, name='validar_rostro'),
        path('vehiculos/<int:vehiculo_id>/identidad-confirmada/', tablet_views.identidad_confirmada, name='identidad_confirmada'),
        path('vehiculos/<int:vehiculo_id>/movimiento/', tablet_views.movimiento, name='movimiento'),
        path('vehiculos/<int:vehiculo_id>/servicio/', tablet_views.seleccionar_servicio, name='servicio_seleccionar'),
        path('vehiculos/<int:vehiculo_id>/movimiento-manual/', tablet_views.guardar_movimiento_manual, name='movimiento_manual_guardar'),
        path('vehiculos/<int:vehiculo_id>/resumen/', tablet_views.resumen, name='resumen'),
        path('operacion/cambiar-vehiculo/', tablet_views.cambiar_vehiculo, name='cambiar_vehiculo'),
        path('operacion/cambiar-vehiculo/<int:vehiculo_id>/seleccionar/', tablet_views.seleccionar_cambio_vehiculo, name='seleccionar_cambio_vehiculo'),
        path('vehiculos/<int:vehiculo_id>/checklist/', tablet_views.checklist_salida, name='checklist'),
        path('vehiculos/<int:vehiculo_id>/salida/', tablet_views.registrar_salida, name='salida_registrar'),
        path('vehiculos/<int:vehiculo_id>/finalizar-uso/', tablet_views.finalizar_uso, name='finalizar_uso'),
        path('operaciones/<int:operacion_id>/regreso/', tablet_views.regreso, name='regreso'),
        path('operaciones/<int:operacion_id>/entrada/', tablet_views.registrar_entrada, name='entrada_registrar'),
        path('operaciones/<int:operacion_id>/confirmacion/', tablet_views.confirmacion, name='confirmacion'),
        path('operaciones/<int:operacion_id>/entrada-confirmacion/', tablet_views.entrada_confirmacion, name='entrada_confirmacion'),
        path('incidencias/<int:evidencia_id>/atender/', tablet_views.atender_incidencia_mobile, name='incidencia_atender'),
        path('operaciones/<int:operacion_id>/cancelar-salida/', tablet_views.cancelar_salida, name='salida_cancelar'),
        path('cancelar/', tablet_views.cancelar, name='cancelar'),
    ], 'tablet'))),

    # ---------------------------------------------------------
    # Módulo Móvil (Checklist con token/código)
    # ---------------------------------------------------------
    path('mobile/', include(([
        path('', mobile_views.codigo, name='codigo'),
        path('codigo/', mobile_views.abrir_por_codigo, name='codigo_abrir'),
        path('actividades/', mobile_views.actividades_chofer, name='actividades'),
        path('checklist-detallado/', checklist_detallado.inspeccion, name='checklist_detallado'),
        path('actividades/agregar/', mobile_views.actividad_chofer_create, name='actividad_create'),
        path('actividades/eliminar/', mobile_views.actividad_chofer_eliminar, name='actividad_eliminar'),
        path('checklist/<str:token>/', mobile_views.checklist_token, name='checklist'),
        path('checklist/<str:token>/guardar/', mobile_views.guardar_checklist, name='checklist_guardar'),
        path('checklist/<str:token>/completado/', mobile_views.completado, name='completado'),
        path('regreso/<str:token>/', mobile_views.regreso, name='regreso'),
        path('viaje/<str:token>/combustible/', mobile_views.cargas_combustible, name='cargas_combustible'),
        path('regreso/<str:token>/guardar/', mobile_views.guardar_regreso, name='regreso_guardar'),
        path('regreso/<str:token>/completado/', mobile_views.regreso_completado, name='regreso_completado'),
    ], 'mobile'))),

    # ---------------------------------------------------------
    # Panel de Administración Local (Vistas CRUD personalizadas)
    # ---------------------------------------------------------
    path('admin/', include(([
        # CRUD Empresas
        path('empresas/', admin_views.empresa_list, name='empresas_list'),
        path('empresas/create/', admin_views.empresa_create, name='empresa_create'),
        path('empresas/<int:id>/', admin_views.empresa_detail, name='empresa_detail'),
        path('empresas/<int:id>/edit/', admin_views.empresa_edit, name='empresa_edit'),
        path('empresas/<int:id>/delete/', admin_views.empresa_delete, name='empresa_delete'),
        
        # CRUD Conductores
        path('conductores/', admin_views.conductor_list, name='conductores_list'),
        path('conductores/otros-usuarios/create/', admin_views.otro_usuario_create, name='otro_usuario_create'),
        path('conductores/otros-usuarios/<int:id>/toggle/', admin_views.otro_usuario_toggle, name='otro_usuario_toggle'),
        path('conductores/otros-usuarios/<int:id>/destroy/', admin_views.otro_usuario_destroy, name='otro_usuario_destroy'),
        path('conductores/create/', admin_views.conductor_create, name='conductor_create'),
        path('conductores/registro-link/generar/', admin_views.conductor_registration_link_create, name='conductor_registration_link_create'),
        path('conductores/registro-link/<int:id>/estado/', admin_views.conductor_registration_link_status, name='conductor_registration_link_status'),
        path('conductores/<int:id>/pdf/', admin_views.conductor_pdf, name='conductor_pdf'),
        path('conductores/<int:id>/', admin_views.conductor_detail, name='conductor_detail'),
        path('conductores/<int:id>/edit/', admin_views.conductor_edit, name='conductor_edit'),
        path('conductores/<int:id>/delete/', admin_views.conductor_delete, name='conductor_delete'),
        path('conductores/<int:id>/destroy/', admin_views.conductor_destroy, name='conductor_destroy'),
        path('conductores/<int:id>/rostro/', admin_views.foto_rostro, name='conductores_rostro'),
        path('conductores/<int:id>/unlock/', admin_views.unlock, name='conductores_unlock'),
        
        # CRUD Vehiculos
        path('vehiculos/', admin_views.vehiculo_list, name='vehiculos_list'),
        path('jaula-cochera/', cochera_views.inventario, name='cochera'),
        path('comprobacion-viajes/', comision_views.comisiones, name='comision_list'),
        path('comprobacion-viajes/<int:id>/', comision_views.comision_detail, name='comision_detail'),
        path('comprobacion-viajes/<int:id>/eliminar/', comision_views.comision_delete, name='comision_delete'),
        path('comprobacion-viajes/<int:id>/pdf/', comision_views.comision_detail, {'pdf': True}, name='comision_pdf'),
        path('comprobacion-viajes/comprobantes/<int:id>/', comision_views.descargar_comprobante, name='comision_comprobante'),
        path('recursos-viaje/', admin_views.recursos_viaje, name='recursos_viaje'),
        path('recursos-viaje/tags/', admin_views.tags_vehiculares, name='tags_vehiculares'),
        path('analisis-combustible/', main_views.analisis_combustible, name='vehiculo_analisis_combustible'),
        path('analisis-combustible/pdf/', main_views.analisis_combustible, {'formato': 'pdf'}, name='vehiculo_analisis_combustible_pdf'),
        path('analisis-combustible/excel/', main_views.analisis_combustible, {'formato': 'xlsx'}, name='vehiculo_analisis_combustible_excel'),
        path('recursos-viaje/tags/<int:id>/eliminar/', admin_views.tag_delete, name='tag_delete'),
        path('recursos-viaje/tarjetas/<int:id>/eliminar/', admin_views.tarjeta_gasolina_delete, name='tarjeta_gasolina_delete'),
        path('recursos-viaje/tarjetas/<int:id>/devolver/', admin_views.tarjeta_gasolina_devolver, name='tarjeta_gasolina_devolver'),
        path('incidencias/', admin_views.incidencia_list, name='incidencias_list'),
        path('incidencias/<int:vehiculo_id>/registrar/', admin_views.incidencia_create, name='incidencia_create'),
        path('incidencias/<int:vehiculo_id>/editar/', admin_views.incidencia_edit, name='incidencia_edit'),
        path('incidencias/fotos/<int:foto_id>/', admin_views.incidencia_foto, name='incidencia_foto'),
        path('incidencias/<int:vehiculo_id>/eliminar/<int:incidencia_id>/', admin_views.incidencia_delete, name='incidencia_delete'),
        path('incidencias/<int:vehiculo_id>/detalles/', admin_views.incidencia_detail, name='incidencia_detail'),
        path('incidencias/<int:vehiculo_id>/pdf/', admin_views.incidencia_pdf, name='incidencia_pdf'),
        path('vehiculos/tarjetas-gasolina/', admin_views.tarjetas_gasolina, name='tarjetas_gasolina'),
        path('vehiculos/create/', admin_views.vehiculo_create, name='vehiculo_create'),
        path('vehiculos/fotos/<int:foto_id>/', admin_views.vehiculo_foto, name='vehiculo_foto'),
        path('vehiculos/<int:id>/', admin_views.vehiculo_detail, name='vehiculo_detail'),
        path('vehiculos/<int:id>/pdf/', admin_views.vehiculo_pdf, name='vehiculo_pdf'),
        path('vehiculos/<int:id>/edit/', admin_views.vehiculo_edit, name='vehiculo_edit'),
        path('vehiculos/<int:id>/delete/', admin_views.vehiculo_delete, name='vehiculo_delete'),
        path('vehiculos/<int:id>/destroy/', admin_views.vehiculo_destroy, name='vehiculo_destroy'),
        
        # CRUD Servicios Vehiculares
        path('servicios-vehiculares/', admin_views.servicio_list, name='servicios_list'),
        path('servicios-vehiculares/cotizaciones/', admin_views.servicio_cotizaciones, name='servicio_cotizaciones'),
        path('servicios-vehiculares/cotizaciones/create/', admin_views.servicio_cotizaciones, {'crear': True}, name='servicio_cotizacion_create'),
        path('servicios-vehiculares/cotizaciones/<int:cotizacion_id>/pdf/', admin_views.servicio_cotizaciones, name='servicio_cotizacion_pdf'),
        path('servicios-vehiculares/cotizaciones/<int:cotizacion_id>/ver-pdf/', admin_views.servicio_cotizaciones, {'descargar': False}, name='servicio_cotizacion_ver_pdf'),
        path('servicios-vehiculares/baja-autopartes/', admin_views.servicio_bajas_autopartes, name='servicio_bajas_autopartes'),
        path('servicios-vehiculares/baja-autopartes/create/', admin_views.servicio_bajas_autopartes, {'crear': True}, name='servicio_baja_autoparte_create'),
        path('servicios-vehiculares/baja-autopartes/pdf/', admin_views.servicio_bajas_autopartes, {'exportar': True}, name='servicio_bajas_autopartes_pdf'),
        path('servicios-vehiculares/analisis/', admin_views.servicio_analisis, name='servicio_analisis'),
        path('servicios-vehiculares/analisis/pdf/', admin_views.servicio_analisis_pdf, name='servicio_analisis_pdf'),
        path('servicios-vehiculares/analisis/excel/', admin_views.servicio_analisis_excel, name='servicio_analisis_excel'),
        path('servicios-vehiculares/create/', admin_views.servicio_create, name='servicio_create'),
        path('servicios-vehiculares/<int:id>/', admin_views.servicio_detail, name='servicio_detail'),
        path('servicios-vehiculares/<int:id>/edit/', admin_views.servicio_edit, name='servicio_edit'),
        path('servicios-vehiculares/<int:id>/delete/', admin_views.servicio_delete, name='servicio_delete'),
        path('servicios-vehiculares/<int:id>/siguiente-historial/', admin_views.servicio_siguiente_historial, name='servicio_siguiente_historial'),
        path('servicios-vehiculares/<int:servicio_id>/siguiente/', admin_views.create_desde_servicio, name='servicios_create_desde_servicio'),
        
        path('servicios-vehiculares/vehiculo/<int:vehiculo_id>/historial/', admin_views.servicio_historial, name='servicio_historial'),
        path('servicios-vehiculares/<int:id>/pdf/', admin_views.servicio_pdf, name='servicio_pdf'),

        # Rutas y costos de casetas

        # CRUD Verificaciones
        path('verificaciones-vehiculares/', admin_views.verificacion_list, name='verificaciones_list'),
        path('derecho-vehicular/', admin_views.derecho_vehicular, name='derecho_vehicular_list'),
        path('derecho-vehicular/create/', admin_views.derecho_vehicular, {'crear': True}, name='derecho_vehicular_create'),
        path('derecho-vehicular/<int:documento_id>/pdf/', admin_views.derecho_vehicular, name='derecho_vehicular_pdf'),
        path('derecho-vehicular/<int:documento_id>/ver-pdf/', admin_views.derecho_vehicular, {'descargar': False}, name='derecho_vehicular_ver_pdf'),
        path('verificaciones-vehiculares/create/', admin_views.verificacion_create, name='verificacion_create'),
        path('verificaciones-vehiculares/<int:id>/historial/', admin_views.verificacion_historial, name='verificacion_historial'),
        path('verificaciones-vehiculares/<int:id>/historial/pdf/', admin_views.verificacion_historial_completo_pdf, name='verificacion_historial_completo_pdf'),
        path('verificaciones-vehiculares/<int:id>/', admin_views.verificacion_detail, name='verificacion_detail'),
        path('verificaciones-vehiculares/<int:id>/edit/', admin_views.verificacion_edit, name='verificacion_edit'),
        path('verificaciones-vehiculares/<int:id>/historial-pdf/', admin_views.verificacion_historial_pdf, name='verificacion_historial_pdf'),
        path('verificaciones-vehiculares/<int:id>/periodo/<int:periodo>/realizado/', admin_views.verificacion_periodo_realizado, name='verificacion_periodo_realizado'),
        path('verificaciones-vehiculares/<int:id>/delete/', admin_views.verificacion_delete, name='verificacion_delete'),
        path('polizas-seguro/', admin_views.poliza_seguro_list, name='polizas_seguro_list'),
        path('polizas-seguro/create/', admin_views.poliza_seguro_create, name='poliza_seguro_create'),
        path('polizas-seguro/<int:id>/', admin_views.poliza_seguro_detail, name='poliza_seguro_detail'),
        path('polizas-seguro/<int:id>/edit/', admin_views.poliza_seguro_edit, name='poliza_seguro_edit'),
        path('polizas-seguro/<int:id>/pdf/', admin_views.poliza_seguro_pdf, name='poliza_seguro_pdf'),
        path('polizas-seguro/<int:id>/endoso/', admin_views.poliza_seguro_endoso_pdf, name='poliza_seguro_endoso_pdf'),
        path('polizas-seguro/historial/<int:id>/<str:tipo>/', admin_views.poliza_seguro_historial_pdf, name='poliza_seguro_historial_pdf'),
        path('polizas-seguro/<int:id>/delete/', admin_views.poliza_seguro_delete, name='poliza_seguro_delete'),
    ], 'app_admin'))),
]


