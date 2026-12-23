import datetime

from django.db.models import OuterRef, Q, Subquery, prefetch_related_objects
from django.urls import reverse
from django.utils import timezone

from ..models import Conductor, OperacionVehicular, PolizaSeguro, ServicioVehicular, VerificacionVehicular
from .verification_calendar import ensure_annual_verifications, verification_schedule


def license_alerts(days=30):
    limit_date = timezone.localdate() + datetime.timedelta(days=days)
    return (
        Conductor.objects.filter(
            activo=True,
            licencia_vencimiento__isnull=False,
            licencia_vencimiento__lte=limit_date,
        )
        .select_related("empresa")
        .order_by("licencia_vencimiento")
    )


def latest_services_by_vehicle():
    ultimo_id = ServicioVehicular.objects.filter(vehiculo_id=OuterRef("vehiculo_id")).order_by(
        "-fecha_servicio_realizado", "-id"
    ).values("id")[:1]
    servicios_qs = ServicioVehicular.objects.filter(pk=Subquery(ultimo_id)).select_related("vehiculo").order_by(
        "-fecha_servicio_realizado", "-id"
    )
    latest = {}
    for servicio in servicios_qs:
        if servicio.vehiculo_id not in latest:
            latest[servicio.vehiculo_id] = servicio
    return latest


def latest_maintenance_services_by_vehicle():
    ultimo_id = ServicioVehicular.objects.filter(
        vehiculo_id=OuterRef("vehiculo_id"),
        categoria=ServicioVehicular.CATEGORIA_MOTOR_AFINACION,
    ).order_by("-fecha_servicio_realizado", "-id").values("id")[:1]
    services = ServicioVehicular.objects.filter(
        pk=Subquery(ultimo_id),
        categoria=ServicioVehicular.CATEGORIA_MOTOR_AFINACION,
    ).select_related("vehiculo").order_by("-fecha_servicio_realizado", "-id")
    return {service.vehiculo_id: service for service in services}


def service_alerts(latest_services=None):
    if latest_services is None:
        latest_services = latest_maintenance_services_by_vehicle()
    return [
        servicio for servicio in latest_services.values()
        if servicio.requiereAtencion()
    ]


def _verification_period_state(fecha_inicio, fecha_limite, realizado_at=None, fecha_realizada=None):
    hoy = timezone.localdate()
    if realizado_at:
        fecha_realizada = fecha_realizada or timezone.localtime(realizado_at).date()
        return {
            "estado_visual": "vigente",
            "etiqueta": "Realizada",
            "detalle_alerta": f"Realizada el {fecha_realizada:%d/%m/%Y}",
            "nivel": "success",
            "requiere_atencion": False,
            "realizada": True,
            "fecha_realizada": fecha_realizada,
        }
    if hoy < fecha_inicio:
        dias = (fecha_inicio - hoy).days
        return {
            "estado_visual": "programada",
            "etiqueta": "Programada",
            "detalle_alerta": f"Inicia el {fecha_inicio:%d/%m/%Y} (faltan {dias} días)",
            "nivel": "info",
            "requiere_atencion": False,
            "realizada": False,
            "fecha_realizada": None,
        }
    if hoy > fecha_limite:
        dias = (hoy - fecha_limite).days
        return {
            "estado_visual": "vencida",
            "etiqueta": "Vencida",
            "detalle_alerta": f"Venció el {fecha_limite:%d/%m/%Y} ({dias} días de atraso)",
            "nivel": "danger",
            "requiere_atencion": True,
            "realizada": False,
            "fecha_realizada": None,
        }
    dias = (fecha_limite - hoy).days
    return {
        "estado_visual": "atencion",
        "etiqueta": "Pendiente",
        "detalle_alerta": f"Quedan {dias} días; vence el {fecha_limite:%d/%m/%Y}",
        "nivel": "warning",
        "requiere_atencion": True,
        "realizada": False,
        "fecha_realizada": None,
    }


def verification_period_items(verificaciones_qs=None):
    if verificaciones_qs is None:
        verificaciones_qs = VerificacionVehicular.objects.filter(eliminada=False).select_related("vehiculo").order_by(
            "-anio",
            "vehiculo__placas",
            "id",
        )
    registros = list(verificaciones_qs)
    prefetch_related_objects(registros, 'intentos_no_aprobados')
    periodos = []

    for verificacion in registros:
        try:
            schedule = verification_schedule(verificacion.vehiculo.placas, verificacion.anio)
        except (ValueError, TypeError):
            continue
        period_data = (
            {
                "periodo_numero": 1,
                "periodo_nombre": "Primer periodo",
                **schedule['periodos'][0],
                "importe": verificacion.importe_1er_periodo,
                "comision": verificacion.comision_1er_periodo,
                "realizado_at": verificacion.realizado_1er_periodo_at,
                "fecha_registrada": verificacion.fecha_verificacion,
            },
            {
                "periodo_numero": 2,
                "periodo_nombre": "Segundo periodo",
                **schedule['periodos'][1],
                "importe": verificacion.importe_2do_periodo,
                "comision": verificacion.comision_2do_periodo,
                "realizado_at": verificacion.realizado_2do_periodo_at,
                "fecha_registrada": verificacion.fecha_verificacion_2do_periodo,
            },
        )

        for period in period_data:
            intentos = [intento for intento in verificacion.intentos_no_aprobados.all() if intento.periodo == period['periodo_numero']]
            state = _verification_period_state(
                period['fecha_inicio'], period['fecha_limite'],
                period['realizado_at'], period['fecha_registrada'],
            )
            periodos.append({
                "key": f"{verificacion.id}-{period['periodo_numero']}",
                "verificacion": verificacion,
                "vehiculo": verificacion.vehiculo,
                "anio": verificacion.anio,
                "estado_general": verificacion.estado,
                "observaciones": verificacion.observaciones,
                "terminacion": schedule['terminacion'],
                "color_codigo": schedule['color_codigo'],
                "color_nombre": schedule['color_nombre'],
                **period,
                "fecha_verificacion": state['fecha_realizada'],
                "intentos_no_aprobados": intentos,
                "ultimo_intento_no_aprobado": intentos[0] if intentos else None,
                **state,
            })

    return sorted(
        periodos,
        key=lambda item: (
            item["fecha_inicio"],
            -item["anio"],
            item["vehiculo"].placas if item["vehiculo"] else "",
            item["periodo_numero"],
        ),
    )


def primary_verification_alerts(periods):
    """Returns only the most urgent active period for each vehicle."""
    selected = {}
    priority = {'vencida': 0, 'atencion': 1}
    for period in periods:
        if not period['requiere_atencion'] or not period.get('vehiculo'):
            continue
        vehicle_id = period['vehiculo'].id
        candidate_key = (
            priority.get(period['estado_visual'], 2),
            period['fecha_limite'],
            period['periodo_numero'],
        )
        current = selected.get(vehicle_id)
        if current is None or candidate_key < current[0]:
            selected[vehicle_id] = (candidate_key, period)
    return [item[1] for item in sorted(selected.values(), key=lambda item: item[0])]


def verification_alerts():
    current_year = timezone.localdate().year
    ensure_annual_verifications(current_year)
    periods = verification_period_items(
        VerificacionVehicular.objects.select_related('vehiculo').filter(anio=current_year, eliminada=False)
    )
    return primary_verification_alerts(periods)


def global_alert_summary(*, licencias=True, servicios=True, verificaciones=True, polizas=False, recursos=False, completo=False):
    limite = None if completo else 5
    hoy = timezone.localdate()
    polizas_qs = PolizaSeguro.objects.filter(fecha_fin__lte=hoy + datetime.timedelta(days=60)) if polizas else PolizaSeguro.objects.none()
    licencias_qs = license_alerts() if licencias else Conductor.objects.none()
    licencias_total = licencias_qs.count()
    servicios_alerta = service_alerts() if servicios else []
    verificaciones_alerta = verification_alerts() if verificaciones else []

    alertas = {
        "total": licencias_total + len(servicios_alerta) + len(verificaciones_alerta) + polizas_qs.count(),
        "licencias": licencias_total,
        "servicios": len(servicios_alerta),
        "verificaciones": len(verificaciones_alerta),
        "items": [],
    }

    for conductor in licencias_qs[:limite]:
        alertas["items"].append({
            "tipo": "Licencia",
            "titulo": conductor.nombre,
            "detalle": "Vencida" if conductor.licencia_vencida() else f"Vence {conductor.licencia_vencimiento:%d/%m/%Y}",
            "url": reverse("app_admin:conductor_detail", args=[conductor.id]),
            "nivel": "danger" if conductor.licencia_vencida() else "warning",
        })

    for servicio in servicios_alerta[:limite]:
        alertas["items"].append({
            "tipo": "Servicio",
            "titulo": servicio.vehiculo.placas if servicio.vehiculo_id else "Vehiculo",
            "detalle": servicio.motivoAlertaServicio() or "Requiere atencion",
            "url": f"{reverse('app_admin:servicio_create')}?from_service={servicio.id}",
            "nivel": "warning",
        })

    for periodo in verificaciones_alerta[:limite]:
        vehicle = periodo["vehiculo"]
        vehicle_name = vehicle.nombre_vehiculo or vehicle.marca or "Vehículo sin nombre"
        alertas["items"].append({
            "tipo": "Verificacion",
            "titulo": f"{vehicle.placas} · {vehicle_name}",
            "detalle": f"{periodo['periodo_nombre']}: {periodo['detalle_alerta']}",
            "url": reverse("app_admin:verificacion_edit", args=[periodo["verificacion"].id]),
            "nivel": periodo["nivel"],
        })

    for poliza in polizas_qs[:limite]:
        vencida = poliza.fecha_fin < hoy
        alertas["items"].append({
            "tipo": "Póliza",
            "titulo": poliza.numero_poliza,
            "detalle": f"{'Venció' if vencida else 'Vence'} el {poliza.fecha_fin:%d/%m/%Y}",
            "url": reverse("app_admin:polizas_seguro_list"),
            "nivel": "danger" if vencida else "warning",
        })
    if recursos:
        tag_pendiente = Q(tag_llevado=True, tag__estado="EN_USO") & ~Q(tag_devuelto=True)
        tarjeta_pendiente = (
            Q(tarjeta_gasolina_llevada=True, tarjeta_gasolina__estado="EN_USO")
            & ~Q(tarjeta_gasolina_devuelta=True)
        )
        entregas = (
            OperacionVehicular.objects.filter(
                tag_pendiente | tarjeta_pendiente, estado__in=("ABIERTA", "CERRADA")
            )
            .annotate(tag_pendiente=tag_pendiente, tarjeta_pendiente=tarjeta_pendiente)
            .select_related("vehiculo", "tag", "tarjeta_gasolina")
            .order_by("-hora_salida", "-pk")
        )
        alertas["total"] += entregas.count()
        avisos = []
        for entrega in entregas[:limite]:
            pendientes = []
            if entrega.tag_pendiente:
                pendientes.append(f"TAG: {entrega.tag.nombre}")
            if entrega.tarjeta_pendiente:
                pendientes.append(f"Tarjeta: {entrega.tarjeta_gasolina.nombre}")
            avisos.append({
                "tipo": "Recursos de viaje",
                "titulo": f"Recursos de viaje: {entrega.vehiculo.placas}",
                "detalle": f"{entrega.conductor_nombre} · Pendiente de devolución: {' y '.join(pendientes)}.",
                "url": reverse("app_admin:recursos_viaje"),
                "nivel": "info",
            })
        alertas["items"][:0] = avisos
    if not completo:
        alertas["items"] = alertas["items"][:8]
    return alertas


def empty_global_alert_summary():
    return {
        "total": 0,
        "licencias": 0,
        "servicios": 0,
        "verificaciones": 0,
        "items": [],
    }



