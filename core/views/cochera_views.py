from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Sum
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from decimal import Decimal, InvalidOperation
from core.models import ArticuloCochera, UsoCochera, Vehiculo
from .admin_views import modal_saved_or_redirect


class ArticuloForm(forms.ModelForm):
    class Meta:
        model = ArticuloCochera
        fields = ['nombre', 'tipo', 'unidad', 'existencias', 'descripcion']
        labels = {'existencias': 'Existencias totales', 'descripcion': 'Descripción'}
        widgets = {
            'descripcion': forms.Textarea(attrs={'rows': 2}),
            'existencias': forms.NumberInput(attrs={'min': '0', 'step': '0.01'}),
            'unidad': forms.TextInput(attrs={
                'list': 'unidades-cochera',
                'placeholder': 'Ej. litros o ml',
            }),
        }
        help_texts = {
            'unidad': 'Indica cómo se mide el artículo, por ejemplo, piezas, litros o mililitros.',
            'existencias': 'Captura la cantidad total en esa unidad. Las herramientas se registran en piezas completas.',
        }

    def clean_nombre(self):
        value = ' '.join(self.cleaned_data['nombre'].split())
        if not value:
            raise forms.ValidationError('Escribe el nombre del artículo.')
        return value

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('tipo') == 'HERRAMIENTA':
            stock = cleaned.get('existencias')
            if stock is not None and stock != stock.to_integral_value():
                self.add_error('existencias', 'Las herramientas deben registrarse en piezas completas.')
        return cleaned


def _imagen_movimiento(request, campo, etiqueta):
    imagen = request.FILES.get(campo)
    if not imagen:
        raise ValueError(f'Agrega la imagen de {etiqueta}.')
    if imagen.size > 10 * 1024 * 1024:
        raise ValueError(f'La imagen de {etiqueta} no puede superar 10 MB.')
    if not (imagen.content_type or '').lower().startswith('image/'):
        raise ValueError(f'El archivo de {etiqueta} debe ser una imagen.')
    return imagen


def _cantidad_decimal(raw_value):
    """Acepta decimales, fracciones (1/2) y fracciones mixtas (1 1/2)."""
    value = (raw_value or '').strip().replace(',', '.')
    if not value:
        raise ValueError('Captura una cantidad válida.')
    try:
        if '/' not in value:
            return Decimal(value)
        parts = value.split()
        if len(parts) > 2:
            raise InvalidOperation
        whole = Decimal(parts[0]) if len(parts) == 2 else Decimal('0')
        fraction = parts[-1]
        if fraction.count('/') != 1:
            raise InvalidOperation
        numerator, denominator = fraction.split('/')
        denominator_value = Decimal(denominator)
        if denominator_value == 0:
            raise InvalidOperation
        return whole + (Decimal(numerator) / denominator_value)
    except (InvalidOperation, ValueError, ZeroDivisionError):
        raise ValueError('Usa una cantidad válida, por ejemplo 0.5, 1/2 o 1 1/2.')


def _opciones_cantidad_consumible(disponibles):
    fracciones = ('1/4', '1/2', '3/4', '1', '1 1/4', '1 1/2', '1 3/4', '2')
    opciones = [valor for valor in fracciones if _cantidad_decimal(valor) <= disponibles]
    if disponibles > 0 and not any(_cantidad_decimal(valor) == disponibles for valor in opciones):
        opciones.append(format(disponibles, 'f'))
    return opciones


def _factor_mililitros(articulo):
    if articulo.tipo != 'CONSUMIBLE':
        return None
    unidad = articulo.unidad_mostrada.strip().lower()
    if unidad in ('ml', 'mililitro', 'mililitros'):
        return 1
    if unidad in ('l', 'lt', 'lts', 'litro', 'litros') or unidad.startswith('l '):
        return 1000
    return None


def _cantidad_movimiento(post, articulo, campo):
    factor = _factor_mililitros(articulo)
    if not factor or 'cantidad_ml' not in post:
        return _cantidad_decimal(post.get(campo))
    cantidad = _cantidad_decimal(post.get('cantidad_ml')) / factor
    if not cantidad.is_finite() or cantidad.adjusted() > 7 or cantidad != cantidad.quantize(Decimal('0.01')):
        raise ValueError('Selecciona una cantidad válida en la barra.')
    return cantidad


def _volumen_visible(mililitros):
    valor, unidad = (mililitros / 1000, 'L') if mililitros >= 1000 else (mililitros, 'ml')
    return f'{valor.normalize():f} {unidad}'


def _escala_liquido(articulo, capacidad, cantidad=0):
    factor = _factor_mililitros(articulo)
    if not factor or capacidad <= 0:
        return None
    maximo = capacidad * factor
    paso = Decimal('0.01') * factor
    objetivo = max(maximo / 6, paso)
    magnitud = Decimal(10) ** objetivo.adjusted()
    intervalo = next(magnitud * multiplo for multiplo in (1, 2, 5, 10) if magnitud * multiplo >= objetivo)
    marcas = []
    division = max(intervalo / 5, paso)
    for indice in range(1, int(maximo / division) + 1):
        marca = division * indice
        if marca >= maximo:
            break
        principal = marca % intervalo == 0
        etiqueta = _volumen_visible(marca) if principal and maximo - marca >= intervalo * Decimal('0.65') else ''
        marcas.append((float(marca * 100 / maximo), etiqueta, principal))
    return {
        'maximo': maximo, 'paso': paso,
        'maximo_visible': _volumen_visible(maximo),
        'cantidad_visible': _volumen_visible(Decimal(cantidad) * factor),
        'porcentaje': cantidad * 100 / capacidad,
        'marcas': marcas,
    }


@login_required
@require_http_methods(['GET', 'POST'])
def inventario(request):
    if not request.user.is_active or not request.user.tiene_modulo('JAULA_COCHERA'):
        return HttpResponseForbidden('No tienes acceso a Jaula cochera.')
    edit_id = request.GET.get('editar', '')
    editing = get_object_or_404(ArticuloCochera, pk=edit_id) if edit_id.isdigit() else None
    if editing and editing.tipo == 'CONSUMIBLE' and editing.existencias == 0:
        messages.error(request, 'No se puede editar un consumible sin existencias.')
        return redirect('app_admin:cochera')
    form = ArticuloForm(instance=editing)
    if request.method == 'POST':
        action = request.POST.get('accion')
        with transaction.atomic():
            raw_id = request.POST.get('articulo_id', '')
            article = get_object_or_404(ArticuloCochera.objects.select_for_update(), pk=int(raw_id)) if raw_id.isdigit() else None
            try:
                if action == 'guardar':
                    if article and article.tipo == 'CONSUMIBLE' and article.existencias == 0:
                        raise ValueError('No se puede editar un consumible sin existencias.')
                    editing = article
                    form = ArticuloForm(request.POST, instance=article)
                    if not form.is_valid():
                        raise ValueError('Revisa los datos del artículo.')
                    if article and article.usos.exists() and form.cleaned_data['tipo'] != ArticuloCochera.objects.get(pk=article.pk).tipo:
                        raise ValueError('No puedes cambiar el tipo de un artículo con historial de uso.')
                    occupied = article.usos.filter(devuelto_en__isnull=True).aggregate(total=Sum('cantidad'))['total'] or 0 if article else 0
                    if form.cleaned_data['tipo'] == 'HERRAMIENTA' and form.cleaned_data['existencias'] < occupied:
                        raise ValueError('Las existencias no pueden ser menores a las unidades ocupadas.')
                    form.save()
                    messages.success(request, 'Artículo guardado.')
                    return modal_saved_or_redirect(request, 'app_admin:cochera')
                elif action == 'eliminar' and article:
                    if article.tipo == 'HERRAMIENTA' and article.usos.filter(devuelto_en__isnull=True).exists():
                        raise ValueError('Registra la devolución antes de eliminar el artículo ocupado.')
                    article.usos.update(
                        articulo_nombre=article.nombre,
                        articulo_tipo=article.tipo,
                        articulo_unidad=article.unidad_mostrada,
                    )
                    article.delete()
                    messages.success(request, 'Artículo eliminado.')
                elif action in ('baja', 'activar') and article:
                    if article.tipo == 'HERRAMIENTA' and article.usos.filter(devuelto_en__isnull=True).exists():
                        raise ValueError('Registra la devolución antes de dar de baja el artículo.')
                    article.activo = action == 'activar'
                    article.save(update_fields=['activo'])
                elif action == 'usar' and article:
                    vehicle_id = request.POST.get('vehiculo', '')
                    try:
                        quantity = _cantidad_movimiento(request.POST, article, 'cantidad')
                    except ValueError:
                        quantity = Decimal('0')
                    if not vehicle_id.isdigit() or quantity <= 0:
                        raise ValueError('Selecciona un vehículo y una cantidad válida.')
                    if article.tipo == 'HERRAMIENTA' and quantity != quantity.to_integral_value():
                        raise ValueError('Las herramientas solo pueden salir en cantidades completas, por ejemplo 1 o 2 piezas.')
                    vehicle = Vehiculo.objects.filter(pk=int(vehicle_id)).exclude(estado='BAJA').first()
                    if not vehicle or not article.activo:
                        raise ValueError('El vehículo o el artículo no están disponibles.')
                    occupied = article.usos.filter(devuelto_en__isnull=True).aggregate(total=Sum('cantidad'))['total'] or 0
                    available = article.existencias - occupied if article.tipo == 'HERRAMIENTA' else article.existencias
                    if quantity > available:
                        raise ValueError('No hay suficientes unidades disponibles.')
                    imagen_salida = _imagen_movimiento(request, 'imagen_salida', 'salida')
                    UsoCochera.objects.create(
                        articulo=article, vehiculo=vehicle, cantidad=quantity,
                        usuario=request.user, imagen_salida=imagen_salida,
                    )
                    if article.tipo == 'CONSUMIBLE':
                        article.existencias -= quantity
                        article.save(update_fields=['existencias'])
                    messages.success(request, 'Uso registrado para el vehículo seleccionado.')
                elif action == 'devolver_consumible' and article:
                    use_id = request.POST.get('uso_id', '')
                    returned = _cantidad_movimiento(request.POST, article, 'cantidad_devuelta')
                    if not use_id.isdigit() or article.tipo != 'CONSUMIBLE':
                        raise ValueError('Selecciona un consumo válido.')
                    use = get_object_or_404(
                        UsoCochera.objects.select_for_update(), pk=int(use_id), articulo=article,
                    )
                    if use.cantidad_devuelta is not None:
                        raise ValueError('El sobrante de este consumo ya fue registrado.')
                    if returned < 0 or returned > use.cantidad:
                        raise ValueError('La cantidad devuelta debe estar entre cero y la cantidad de salida.')
                    imagen_entrada = _imagen_movimiento(request, 'imagen_entrada', 'entrada')
                    use.cantidad_devuelta = returned
                    use.devuelto_en = timezone.now()
                    use.imagen_entrada = imagen_entrada
                    use.save(update_fields=['cantidad_devuelta', 'devuelto_en', 'imagen_entrada'])
                    article.existencias += returned
                    article.save(update_fields=['existencias'])
                    messages.success(request, 'Sobrante registrado y reincorporado al inventario.')
                elif action == 'devolver' and article:
                    use_id = request.POST.get('uso_id', '')
                    if not use_id.isdigit() or article.tipo != 'HERRAMIENTA':
                        raise ValueError('Selecciona un préstamo válido.')
                    use = get_object_or_404(UsoCochera.objects.select_for_update(), pk=int(use_id), articulo=article)
                    if use.devuelto_en is None:
                        imagen_entrada = _imagen_movimiento(request, 'imagen_entrada', 'entrada')
                        use.devuelto_en = timezone.now()
                        use.imagen_entrada = imagen_entrada
                        use.save(update_fields=['devuelto_en', 'imagen_entrada'])
                        messages.success(request, 'Devolución registrada.')
                else:
                    raise ValueError('Acción no válida.')
                return redirect('app_admin:cochera')
            except ValueError as error:
                messages.error(request, str(error))
    if request.GET.get('crear') == '1' or editing or (request.method == 'POST' and request.POST.get('accion') == 'guardar'):
        return render(request, 'admin/cochera/form.html', {'form': form, 'editando': editing, 'is_detail': False})
    articles = list(ArticuloCochera.objects.filter(activo=True).prefetch_related('usos__vehiculo'))
    for article in articles:
        article.prestamos = [use for use in article.usos.all() if use.devuelto_en is None] if article.tipo == 'HERRAMIENTA' else []
        article.ocupadas = sum(use.cantidad for use in article.prestamos)
        article.disponibles = article.existencias - article.ocupadas
        if article.tipo == 'CONSUMIBLE':
            article.opciones_cantidad = _opciones_cantidad_consumible(article.disponibles)
            article.escala_liquido = _escala_liquido(article, article.existencias, article.disponibles)
    historial = list(UsoCochera.objects.select_related('articulo', 'vehiculo', 'usuario').order_by('-id')[:15])
    for uso in historial:
        if uso.articulo_id and uso.articulo.tipo == 'CONSUMIBLE' and uso.devuelto_en is None:
            uso.opciones_sobrante = ['0', *_opciones_cantidad_consumible(uso.cantidad)]
            uso.escala_liquido = _escala_liquido(uso.articulo, uso.cantidad)
    return render(request, 'admin/cochera/index.html', {'articulos': articles, 'form': form,
        'editando': editing, 'vehiculos': Vehiculo.objects.exclude(estado='BAJA').order_by('placas'),
        'historial': historial})
