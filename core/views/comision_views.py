from collections import defaultdict
from decimal import Decimal
from uuid import uuid4

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.core.validators import MinValueValidator
from django.db import transaction
from django.db.models import Prefetch
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.http import content_disposition_header
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from ..models import (
    ComisionViaje, ComprobanteViaje, GastoComprobacion, OperacionVehicular, PagoComision,
)
from ..services.comision_pdf import comision_pdf
from ..services.fuel_capture import CargaCombustibleForm, MENSAJE_DUPLICADA
from ..services.pdf_layout import seleccionar_membrete


PERMISO = 'COMPROBACION_VIAJES'
PAGOS_CARGA = (
    (PagoComision.EFECTIVO, 'Efectivo'),
    (PagoComision.FERCHE, 'Tarjeta Ferche'),
)
PAGOS_GASTO = (
    (PagoComision.EFECTIVO, 'Efectivo'),
    (PagoComision.TAG, 'TAG/PASE'),
    (PagoComision.DIRECTO, 'Transferencia bancaria'),
)
ETIQUETAS_PAGO = dict((*PAGOS_CARGA, *PAGOS_GASTO))
HOSPEDAJE_TRANSFERENCIA = 'HOSPEDAJE_TRANSFERENCIA'
GRUPOS = {
    PagoComision.EFECTIVO: 'Gastos generales en efectivo',
    PagoComision.FERCHE: 'Gasolina con tarjeta Ferche',
    HOSPEDAJE_TRANSFERENCIA: 'Hospedaje con transferencia bancaria',
    PagoComision.TAG: 'Casetas con TAG/PASE',
    PagoComision.FONDOS: 'Pagos por transferencia del formato anterior',
    PagoComision.DIRECTO: 'Otras transferencias del formato anterior',
    '': 'Cargas pendientes de clasificar',
}


class ViajeField(forms.ModelChoiceField):
    def label_from_instance(self, viaje):
        fecha = timezone.localtime(viaje.hora_salida).strftime('%d/%m/%Y %H:%M') if viaje.hora_salida else 'Sin fecha'
        return f'{viaje.vehiculo.placas} · {viaje.conductor_nombre} · {viaje.destino} · {fecha}'


class IniciarComisionForm(forms.Form):
    viaje = ViajeField(
        label='Viaje', empty_label='Selecciona un viaje',
        help_text='Identifica el viaje por placa, conductor, destino y hora de salida.',
        queryset=OperacionVehicular.objects.filter(estado__in=['ABIERTA', 'CERRADA'])
        .select_related('vehiculo').order_by('-hora_salida', '-id'),
    )


class DatosComisionForm(forms.ModelForm):
    class Meta:
        model = ComisionViaje
        fields = ('personal_externo', 'numero_ferche', 'efectivo', 'transferencia', 'entrega', 'recibe', 'comprueba')
        labels = {
            'personal_externo': 'Personal externo', 'numero_ferche': 'Número de vehículo en Ferche',
            'efectivo': 'Viáticos asignados en efectivo (MXN)', 'transferencia': 'Viáticos adicionales por transferencia (MXN)',
            'entrega': 'Entrega viáticos', 'recibe': 'Recibe viáticos', 'comprueba': 'Realiza comprobación',
        }
        help_texts = {
            'personal_externo': 'Escribe los nombres de quienes participaron y no pertenecen a la empresa.',
            'numero_ferche': 'Captura el número con el que Ferche identifica la unidad.',
            'efectivo': 'Indica cuánto se entregó en efectivo antes o durante el viaje. Captura 0 si no se entregó.',
            'transferencia': 'Indica cuánto se transfirió al personal para cubrir gastos del viaje.',
            'entrega': 'Nombre de quien entregó el dinero, la tarjeta Ferche o el TAG.',
            'recibe': 'Nombre de quien recibió el dinero, la tarjeta Ferche o el TAG.',
            'comprueba': 'Nombre de quien presentará y firmará la comprobación de gastos.',
        }

    def clean(self):
        datos = super().clean()
        for campo in ('efectivo', 'transferencia'):
            if datos.get(campo) is not None and datos[campo] < 0:
                self.add_error(campo, 'Captura un importe igual o mayor a cero.')
        return datos


class NivelesForm(forms.ModelForm):
    class Meta:
        model = ComisionViaje
        fields = ('nivel_inicio', 'nivel_entrega')
        labels = {'nivel_inicio': 'Al recibir la unidad', 'nivel_entrega': 'Al entregar la unidad'}
        help_texts = {
            'nivel_inicio': 'Nivel del tanque al recibir el vehículo. Déjalo vacío si no se registró.',
            'nivel_entrega': 'Nivel del tanque al devolver el vehículo. Déjalo vacío si no se registró.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.min_value = 0
            campo.max_value = 100


class DatosRecargaForm(CargaCombustibleForm):
    confirmar_distinta = None
    estacion = forms.CharField(label='Estación de servicio', max_length=120, required=False,
                              help_text='Escribe el nombre o la sucursal que aparece en el ticket.')
    folio_ticket = forms.CharField(label='Folio del ticket', max_length=80, required=False,
                                 help_text='Captura el número del ticket, si lo tienes, para identificar esa recarga.')
    registrada_en = forms.DateTimeField(
        label='Fecha y hora',
        help_text='Usa la fecha y la hora impresas en el ticket de la recarga.',
        widget=forms.DateTimeInput(format='%Y-%m-%dT%H:%M', attrs={'type': 'datetime-local'}),
    )
    pago = forms.ChoiceField(
        label='Forma de pago', choices=[('', 'Selecciona una forma de pago'), *PAGOS_CARGA],
        help_text='Selecciona cómo se pagó la recarga.',
    )
    nivel_recarga = forms.IntegerField(
        label='Nivel del tanque después de cargar', min_value=0, max_value=100, required=False,
        help_text='Marca cuánto quedó en el tanque. Por ejemplo, 50 indica medio tanque.',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['monto'].help_text = 'Captura el total pagado que aparece en el ticket.'

    field_order = ('registrada_en', 'monto', 'pago', 'nivel_recarga', 'estacion', 'folio_ticket')

    def clean_estacion(self):
        return ' '.join(self.cleaned_data['estacion'].split())

    def clean_folio_ticket(self):
        return ' '.join(self.cleaned_data['folio_ticket'].split())

    def clean(self):
        datos = super().clean()
        if datos.get('folio_ticket') and not datos.get('estacion'):
            self.add_error('estacion', 'Indica la estación que emitió el ticket.')
        return datos


class ArchivosComprobante(forms.ClearableFileInput):
    allow_multiple_selected = True


class CampoComprobantes(forms.FileField):
    widget = ArchivosComprobante(attrs={'accept': '.pdf,.jpg,.jpeg,.png'})

    def clean(self, data, initial=None):
        archivos = []
        if len(data or []) > 3:
            raise forms.ValidationError('Adjunta hasta tres comprobantes por registro.')
        for archivo in data or []:
            super().clean(archivo, initial)
            if archivo.size > 5 * 1024 * 1024:
                raise forms.ValidationError('Cada comprobante admite hasta 5 MB.')
            inicio = archivo.read(8)
            archivo.seek(0)
            if inicio.startswith(b'%PDF-'):
                tipo = 'application/pdf'
            elif inicio.startswith(bytes.fromhex('ffd8ff')):
                tipo = 'image/jpeg'
            elif inicio == bytes.fromhex('89504e470d0a1a0a'):
                tipo = 'image/png'
            else:
                raise forms.ValidationError('Adjunta archivos PDF, JPG o PNG.')
            archivos.append((archivo, tipo))
        return archivos


class RecargaForm(DatosRecargaForm):
    comprobantes = CampoComprobantes(
        label='Tickets de la recarga', required=False,
        help_text='Hasta tres archivos PDF, JPG o PNG de 5 MB cada uno.',
    )
    field_order = (*DatosRecargaForm.field_order, 'comprobantes')


class GastoForm(forms.ModelForm):
    comprobantes = CampoComprobantes(label='Comprobantes', required=False, help_text='Hasta tres archivos PDF, JPG o PNG de 5 MB cada uno.')
    referencia_envio = forms.UUIDField(widget=forms.HiddenInput)

    class Meta:
        model = GastoComprobacion
        fields = ('fecha', 'categoria', 'concepto', 'pago', 'monto')
        labels = {'pago': 'Forma de pago', 'monto': 'Monto (MXN)'}
        widgets = {'fecha': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'})}
        help_texts = {
            'fecha': 'Usa la fecha del ticket, factura o cargo.',
            'categoria': 'Clasifica el gasto como caseta, hospedaje, alimentos u otro.',
            'concepto': 'Escribe qué se pagó. Por ejemplo, caseta Plan del Río.',
            'pago': 'Selecciona cómo se pagó el gasto. TAG/PASE aplica a casetas y la transferencia a hospedaje.',
            'monto': 'Captura el total pagado en pesos mexicanos.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        campo = self.fields['categoria']
        campo.choices = [
            ('', 'Selecciona una categoría'),
            *((codigo, nombre) for codigo, nombre in GastoComprobacion.Categoria.choices
              if codigo != GastoComprobacion.Categoria.GASOLINA),
        ]
        self.fields['pago'].choices = [('', 'Selecciona una forma de pago'), *PAGOS_GASTO]

    def clean_monto(self):
        monto = self.cleaned_data['monto']
        MinValueValidator(Decimal('0.01'))(monto)
        return monto

    def clean(self):
        datos = super().clean()
        pago = datos.get('pago')
        categoria = datos.get('categoria')
        categoria_requerida = {
            PagoComision.TAG: GastoComprobacion.Categoria.CASETA,
            PagoComision.DIRECTO: GastoComprobacion.Categoria.HOSPEDAJE,
        }.get(pago)
        if categoria and categoria_requerida and categoria != categoria_requerida:
            self.add_error('pago', 'Elige una forma de pago compatible con la categoría.')
        return datos


def resumen_comision(comision):
    op = comision.operacion
    comprobantes = ComprobanteViaje.objects.defer('contenido')
    cargas = list(op.cargas_combustible.order_by('registrada_en', 'id').prefetch_related(
        Prefetch('comprobantes', queryset=comprobantes),
    ))
    gastos_registrados = list(comision.gastos.prefetch_related(
        Prefetch('comprobantes', queryset=comprobantes),
    ))
    for carga in cargas:
        carga.etiqueta_pago = ETIQUETAS_PAGO.get(carga.pago, carga.get_pago_display())
        carga.pago_anterior = bool(carga.pago and carga.pago not in dict(PAGOS_CARGA))
    for gasto in gastos_registrados:
        gasto.etiqueta_pago = ETIQUETAS_PAGO.get(gasto.pago, gasto.get_pago_display())
    cruces = list(comision.cruces.all())
    viaticos = list(comision.viaticos.all())
    gastos = [
        (timezone.localtime(c.registrada_en).strftime('%d/%m/%Y %H:%M'), 'Gasolina · Carga del viaje', c.pago, c.monto)
        for c in cargas
    ] + [
        (f'{g.fecha:%d/%m/%Y}', f'{g.get_categoria_display()} · {g.concepto}', g.pago, g.monto)
        for g in gastos_registrados
    ] + [
        (f'{c.fecha:%d/%m/%Y}', f'Caseta · {c.caseta}', c.pago, c.monto)
        for c in cruces
    ] + [
        (f'{v.fecha:%d/%m/%Y}', f'{v.get_categoria_display() or "Viático"} · {v.concepto}', v.pago, v.monto)
        for v in viaticos
    ]
    grupos = defaultdict(list)
    for gasto in gastos:
        codigo = gasto[2]
        if codigo == PagoComision.DIRECTO and gasto[1].startswith('Hospedaje · '):
            codigo = HOSPEDAJE_TRANSFERENCIA
        grupos[codigo].append(gasto)
    cero = Decimal('0.00')
    total = sum((gasto[3] for gasto in gastos), cero)
    gastos_personal = sum((g[3] for g in gastos if g[2] in (PagoComision.EFECTIVO, PagoComision.FONDOS)), cero)
    saldo = None
    if (comision.efectivo is not None or comision.transferencia is not None) and '' not in grupos:
        saldo = (comision.efectivo or cero) + (comision.transferencia or cero) - gastos_personal
    niveles = tuple(
        (etiqueta, guardado if guardado is not None else original)
        for etiqueta, guardado, original in (
            ('Al recibir la unidad', comision.nivel_inicio, op.combustible_inicial),
            ('Al entregar la unidad', comision.nivel_entrega, op.combustible_final),
        )
    )
    return {
        'cargas': cargas, 'gastos_registrados': gastos_registrados, 'total': total, 'saldo': saldo, 'niveles': niveles,
        'cruces': cruces, 'viaticos': viaticos,
        'gasolina_previa': any(g.categoria == GastoComprobacion.Categoria.GASOLINA for g in gastos_registrados),
        'grupos': [(nombre, grupos[codigo], sum((g[3] for g in grupos[codigo]), cero)) for codigo, nombre in GRUPOS.items()],
    }


def _comprobacion_json(comision):
    resumen = resumen_comision(comision)
    op = comision.operacion
    gastos = [
        {
            'id': item.pk, 'origen': 'recarga', 'categoria': 'GASOLINA',
            'fecha': timezone.localdate(item.registrada_en),
            'fecha_hora': timezone.localtime(item.registrada_en).isoformat(timespec='seconds'),
            'concepto': 'Carga de combustible', 'forma_pago': item.pago or None, 'monto': item.monto,
        }
        for item in resumen['cargas']
    ] + [
        {
            'id': item.pk, 'origen': 'gasto', 'categoria': item.categoria,
            'fecha': item.fecha, 'concepto': item.concepto,
            'forma_pago': item.pago or None, 'monto': item.monto,
        }
        for item in resumen['gastos_registrados']
    ] + [
        {
            'id': item.pk, 'origen': 'caseta_anterior', 'categoria': 'CASETA',
            'fecha': item.fecha, 'hora': item.hora, 'concepto': item.caseta,
            'forma_pago': item.pago or None, 'monto': item.monto,
        }
        for item in resumen['cruces']
    ] + [
        {
            'id': item.pk, 'origen': 'viatico_anterior', 'categoria': item.categoria,
            'fecha': item.fecha, 'concepto': item.concepto,
            'forma_pago': item.pago or None, 'monto': item.monto,
        }
        for item in resumen['viaticos']
    ]
    gastos.sort(key=lambda gasto: (gasto['fecha'], gasto.get('fecha_hora', ''), gasto['origen'], gasto['id']))
    return {
        'id': comision.pk,
        'viaje_id': op.pk,
        'estado_viaje': op.estado,
        'fecha_salida': timezone.localtime(op.hora_salida).isoformat(timespec='seconds') if op.hora_salida else None,
        'vehiculo_id': op.vehiculo_id,
        'placas': op.vehiculo.placas,
        'fondos_entregados': {'efectivo': comision.efectivo, 'transferencia': comision.transferencia},
        'gasto_total': resumen['total'],
        'saldo': resumen['saldo'],
        'gasolina_del_formato_anterior': resumen['gasolina_previa'],
        'subtotales': [
            {'apartado': nombre, 'monto': total}
            for nombre, filas, total in resumen['grupos'] if filas
        ],
        'gastos': gastos,
    }


@never_cache
@require_GET
def comprobaciones_api(request):
    token = settings.COMPROBACIONES_API_TOKEN
    if not token:
        return JsonResponse({'error': 'Integración no disponible.'}, status=503)
    if not constant_time_compare(request.headers.get('Authorization', ''), f'Bearer {token}'):
        response = JsonResponse({'error': 'Se requiere una clave de integración válida.'}, status=401)
        response['WWW-Authenticate'] = 'Bearer'
        return response

    cursor = forms.IntegerField(min_value=0, max_value=2**63 - 1)
    limite = forms.IntegerField(min_value=1, max_value=50)
    try:
        desde_id = cursor.clean(request.GET.get('despues_de', '0'))
        cantidad = limite.clean(request.GET.get('limite', '20'))
    except forms.ValidationError:
        return JsonResponse({'error': 'despues_de debe ser un ID válido y limite un entero de 1 a 50.'}, status=400)

    registros = list(ComisionViaje.objects.filter(pk__gt=desde_id).select_related(
        'operacion__vehiculo',
    ).order_by('pk')[:cantidad + 1])
    pagina = registros[:cantidad]
    return JsonResponse({
        'moneda': 'MXN',
        'siguiente_despues_de': pagina[-1].pk if len(registros) > cantidad else None,
        'comprobaciones': [_comprobacion_json(comision) for comision in pagina],
    })


@login_required
@require_http_methods(['GET', 'POST'])
def comisiones(request):
    if not request.user.tiene_modulo(PERMISO):
        return HttpResponseForbidden()
    form = IniciarComisionForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        comision, _ = ComisionViaje.objects.get_or_create(operacion=form.cleaned_data['viaje'])
        return redirect('app_admin:comision_detail', id=comision.pk)
    historial = ComisionViaje.objects.select_related('operacion__vehiculo').order_by('-creada_en', '-id')
    return render(request, 'admin/rutas_casetas/comisiones.html', {
        'form': form, 'historial': Paginator(historial, 25).get_page(request.GET.get('page')),
    })


@login_required
@require_POST
@transaction.atomic
def comision_delete(request, id):
    if not request.user.tiene_modulo(PERMISO):
        return HttpResponseForbidden()

    comision = get_object_or_404(ComisionViaje.objects.select_for_update(), pk=id)
    comision.cruces.all().delete()
    comision.gastos.all().delete()
    comision.viaticos.update(comision=None)
    comision.delete()
    messages.success(request, 'Comprobación eliminada correctamente.')
    return redirect('app_admin:comision_list')


@login_required
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def comision_detail(request, id, pdf=False):
    if not request.user.tiene_modulo(PERMISO) or (pdf and request.method != 'GET'):
        return HttpResponseForbidden()
    registros = ComisionViaje.objects.all()
    if request.method == 'POST':
        registros = registros.select_for_update()
    comision = get_object_or_404(registros, pk=id)
    resumen = resumen_comision(comision)
    if pdf:
        return comision_pdf(comision, resumen, seleccionar_membrete(request, comision.operacion.vehiculo.empresa_propietaria))
    accion = request.POST.get('accion')
    datos = DatosComisionForm(request.POST if accion == 'datos' else None, instance=comision)
    niveles = NivelesForm(
        request.POST if accion == 'niveles' else None, instance=comision,
        initial=dict(zip(('nivel_inicio', 'nivel_entrega'), (valor for _, valor in resumen['niveles']))),
    )
    gasto = GastoForm(
        request.POST if accion == 'gasto' else None, request.FILES if accion == 'gasto' else None,
        initial={'fecha': timezone.localdate(), 'referencia_envio': uuid4()},
    )
    recarga = RecargaForm(
        request.POST if accion == 'recarga' else None, request.FILES if accion == 'recarga' else None,
        initial={'referencia': uuid4(), 'registrada_en': timezone.localtime()},
        prefix='recarga',
    )
    guardado = False
    if accion == 'datos' and datos.is_valid():
        datos.save()
        guardado = True
    elif accion == 'niveles' and niveles.is_valid():
        niveles.save()
        guardado = True
    elif accion == 'gasto' and gasto.is_valid():
        nuevo = gasto.save(commit=False)
        registro, creado = GastoComprobacion.objects.get_or_create(
            referencia=gasto.cleaned_data['referencia_envio'],
            defaults={
                'comision': comision, 'fecha': nuevo.fecha, 'categoria': nuevo.categoria,
                'concepto': nuevo.concepto, 'pago': nuevo.pago, 'monto': nuevo.monto,
            },
        )
        if not creado:
            messages.info(request, 'Este formulario ya fue enviado.')
            return redirect(reverse('app_admin:comision_detail', args=[id]) + '#gastos')
        for archivo, tipo in gasto.cleaned_data['comprobantes']:
            ComprobanteViaje.objects.create(gasto=registro, nombre=archivo.name, tipo=tipo, contenido=archivo.read())
        guardado = True
    elif accion == 'recarga' and recarga.is_valid():
        estado = recarga.registrar(
            OperacionVehicular.objects.filter(pk=comision.operacion_id),
            datos_recarga={
                campo: recarga.cleaned_data[campo]
                for campo in ('registrada_en', 'pago', 'nivel_recarga', 'estacion', 'folio_ticket')
            },
        )
        if estado == 'repetida':
            messages.info(request, MENSAJE_DUPLICADA)
            return redirect(reverse('app_admin:comision_detail', args=[id]) + '#recargas')
        guardado = estado == 'registrada'
        if guardado and recarga.cleaned_data['comprobantes']:
            carga = comision.operacion.cargas_combustible.get(referencia=recarga.cleaned_data['referencia'])
            for archivo, tipo in recarga.cleaned_data['comprobantes']:
                ComprobanteViaje.objects.create(carga=carga, nombre=archivo.name, tipo=tipo, contenido=archivo.read())
    elif accion == 'clasificar':
        carga_id = forms.IntegerField(min_value=1, max_value=2**63 - 1)
        nivel = forms.IntegerField(min_value=0, max_value=100, required=False)
        try:
            pk = carga_id.clean(request.POST.get('carga'))
            carga = get_object_or_404(comision.operacion.cargas_combustible, pk=pk)
            opciones = list(PAGOS_CARGA)
            if carga.pago and carga.pago not in dict(PAGOS_CARGA):
                opciones.append((carga.pago, carga.get_pago_display()))
            forma_pago = forms.ChoiceField(choices=opciones, required=False).clean(request.POST.get('pago'))
            nivel_recarga = nivel.clean(request.POST.get('nivel_recarga'))
            archivos = CampoComprobantes(required=False).clean(request.FILES.getlist('comprobantes'))
        except forms.ValidationError as error:
            messages.error(request, ' '.join(error.messages))
        else:
            if len(archivos) + carga.comprobantes.count() > 3:
                messages.error(request, 'La recarga admite hasta tres comprobantes en total.')
                return redirect(reverse('app_admin:comision_detail', args=[id]) + '#recargas')
            for archivo, tipo in archivos:
                ComprobanteViaje.objects.create(carga=carga, nombre=archivo.name, tipo=tipo, contenido=archivo.read())
            carga.pago = forma_pago
            carga.nivel_recarga = nivel_recarga
            carga.save(update_fields=['pago', 'nivel_recarga'])
            guardado = True
    if guardado:
        messages.success(request, 'Comprobación actualizada.')
        if accion in ('recarga', 'clasificar'):
            return redirect(reverse('app_admin:comision_detail', args=[id]) + '#recargas')
        return redirect('app_admin:comision_detail', id=id)
    return render(request, 'admin/rutas_casetas/comision_detail.html', {
        'comision': comision, 'viaje': comision.operacion, 'datos': datos, 'form_niveles': niveles,
        'gasto': gasto, 'recarga': recarga, 'pagos_carga': PAGOS_CARGA, **resumen,
    })


@login_required
@require_GET
def descargar_comprobante(request, id):
    if not request.user.tiene_modulo(PERMISO):
        return HttpResponseForbidden()
    comprobante = get_object_or_404(ComprobanteViaje, pk=id)
    response = HttpResponse(bytes(comprobante.contenido), content_type=comprobante.tipo)
    response['Content-Disposition'] = content_disposition_header(True, comprobante.nombre)
    response['X-Content-Type-Options'] = 'nosniff'
    return response
