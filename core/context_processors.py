from .services.alerts import empty_global_alert_summary, global_alert_summary


def ui_flags(request):
    """Banderas globales para renderizar vistas dentro de ventanas emergentes."""
    path = request.path.rstrip("/")
    is_modal = request.GET.get("modal") == "1"
    is_detail = is_modal and not path.endswith("/create") and not path.endswith("/edit")

    alertas = empty_global_alert_summary()

    if request.user.is_authenticated and not is_modal and not path.startswith(("/tablet", "/mobile")):
        alertas = global_alert_summary(
            licencias=request.user.tiene_modulo('CONDUCTORES'),
            servicios=request.user.tiene_modulo('SERVICIOS'),
            verificaciones=request.user.tiene_modulo('VERIFICACIONES'),
            polizas=request.user.tiene_modulo('POLIZAS_SEGURO'),
            recursos=request.user.tiene_modulo('RECURSOS_VIAJE'),
            completo=getattr(request.resolver_match, 'url_name', None) == 'push_preferences',
        )

    return {
        "is_modal": is_modal,
        "is_detail": is_detail,
        "alertas_globales": alertas,
    }
