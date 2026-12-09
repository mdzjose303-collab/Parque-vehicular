from datetime import timedelta
from decimal import Decimal
from itertools import groupby

from django import forms
from django.forms.models import ModelChoiceIterator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from ..models import CargaCombustible, OperacionVehicular


MENSAJE_DUPLICADA = 'Esta carga ya está registrada.'


class CargaCombustibleForm(forms.Form):
    monto = forms.DecimalField(
        label='Monto pagado (MXN)', min_value=Decimal('0.01'), max_digits=10, decimal_places=2,
        widget=forms.NumberInput(attrs={'inputmode': 'decimal', 'step': '0.01'}),
    )
    referencia = forms.UUIDField(widget=forms.HiddenInput)
    confirmar_distinta = forms.BooleanField(required=False, label='Es otra carga por el mismo importe')

    def _coincidencia(self, cargas, datos_recarga):
        estacion = datos_recarga['estacion']
        folio = datos_recarga['folio_ticket']
        if estacion and folio:
            ticket = cargas.filter(estacion__iexact=estacion, folio_ticket__iexact=folio).first()
            if ticket:
                return ticket

        minuto = datos_recarga['registrada_en'].replace(second=0, microsecond=0)
        candidatas = cargas.filter(
            monto=self.cleaned_data['monto'], registrada_en__gte=minuto,
            registrada_en__lt=minuto + timedelta(minutes=1),
        )
        if estacion and folio:
            candidatas = candidatas.filter(Q(estacion='') | Q(folio_ticket=''))
        return candidatas.order_by('pk').first()

    @transaction.atomic
    def registrar(self, operaciones, *, datos_recarga=None):
        operacion = get_object_or_404(operaciones.select_for_update())
        referencia = self.cleaned_data['referencia']
        monto = self.cleaned_data['monto']
        if CargaCombustible.objects.filter(referencia=referencia).exists():
            return 'repetida'
        if datos_recarga is not None:
            coincidencia = self._coincidencia(operacion.cargas_combustible, datos_recarga)
            if coincidencia:
                fecha = timezone.localtime(coincidencia.registrada_en).strftime('%d/%m/%Y %H:%M')
                detalle = f'{fecha} · ${coincidencia.monto:,.2f}'
                if coincidencia.folio_ticket:
                    detalle += f' · {coincidencia.estacion} · Folio {coincidencia.folio_ticket}'
                self.add_error(None, f'{MENSAJE_DUPLICADA} Recarga existente: {detalle}.')
                return 'coincidencia'
        elif operacion.cargas_combustible.filter(monto=monto).exists() and not self.cleaned_data['confirmar_distinta']:
            self.add_error('monto', MENSAJE_DUPLICADA + ' Ya existe el mismo importe en este viaje.')
            return 'coincidencia'
        _, creada = CargaCombustible.objects.get_or_create(
            referencia=referencia, defaults={'operacion': operacion, 'monto': monto, **(datos_recarga or {})},
        )
        return 'registrada' if creada else 'repetida'


class ViajesPorFechaIterator(ModelChoiceIterator):
    def __iter__(self):
        if self.field.empty_label is not None:
            yield ('', self.field.empty_label)
        viajes = self.queryset.iterator()
        for fecha, grupo in groupby(viajes, lambda viaje: timezone.localdate(viaje.hora_salida)):
            yield (fecha.strftime('%d/%m/%Y'), [self.choice(viaje) for viaje in grupo])


class ViajeCombustibleField(forms.ModelChoiceField):
    iterator = ViajesPorFechaIterator

    def label_from_instance(self, viaje):
        vehiculo = viaje.vehiculo
        nombre = vehiculo.nombre_vehiculo or vehiculo.marca or vehiculo.placas
        salida = timezone.localtime(viaje.hora_salida).strftime('%d/%m/%Y %H:%M')
        return f'{nombre} · {salida} · {viaje.conductor_nombre}'


class CargaCombustiblePanelForm(CargaCombustibleForm):
    viaje = ViajeCombustibleField(
        queryset=OperacionVehicular.objects.filter(
            estado__in=('ABIERTA', 'CERRADA'), hora_salida__isnull=False,
        ).select_related('vehiculo').order_by('-hora_salida', '-pk'),
        empty_label='Selecciona un viaje',
    )
