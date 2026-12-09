from xml.sax.saxutils import escape

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from reportlab.platypus import Paragraph

from ..models import PuntoBaseChecklistRetirado, PuntoChecklistDetallado, Vehiculo
from ..services.service_analysis_export import PDF_BODY, PDF_SECTION, _table
from ..services.pdf_layout import pdf_response, seleccionar_membrete


SECCIONES = (
    ('Niveles y motor', (
        ('aceite', 'Nivel de aceite'),
        ('anticongelante', 'Nivel de anticongelante'),
        ('liquido_frenos', 'Nivel de líquido de frenos'),
        ('limpiaparabrisas', 'Líquido y funcionamiento del limpiaparabrisas'),
        ('fugas', 'Ausencia de fugas visibles'),
    )),
    ('Llantas y seguridad', (
        ('presion', 'Presión de las llantas'),
        ('desgaste', 'Desgaste y daños visibles en las llantas'),
        ('cinturones', 'Cinturones de seguridad'),
        ('espejos', 'Espejos y visibilidad'),
    )),
    ('Luces y exterior', (
        ('faros', 'Faros y luces traseras'),
        ('direccionales', 'Direccionales e intermitentes'),
        ('luces_freno', 'Luces de freno'),
        ('carroceria', 'Carrocería sin golpes o rayones nuevos'),
        ('cristales', 'Parabrisas y cristales'),
    )),
)
RESULTADOS = (('conforme', 'Conforme'), ('atencion', 'Requiere atención'))


class InspeccionForm(forms.Form):
    membrete = forms.ChoiceField(
        required=False, choices=(('', 'Según la empresa del vehículo'), ('gds', 'GDS'), ('osfra', 'OSFRA')),
    )
    vehiculo = forms.ModelChoiceField(
        queryset=Vehiculo.objects.exclude(estado='BAJA').order_by('placas'),
        label='Vehículo',
        empty_label='Selecciona un vehículo',
    )
    observaciones = forms.CharField(
        required=False, max_length=1000,
        widget=forms.Textarea(attrs={'rows': 4, 'placeholder': 'Describe daños, fallas o pendientes.'}),
    )

    def __init__(self, *args, secciones=SECCIONES, **kwargs):
        super().__init__(*args, **kwargs)
        for _, puntos in secciones:
            for nombre, etiqueta in puntos:
                self.fields[nombre] = forms.ChoiceField(
                    label=etiqueta, choices=RESULTADOS, widget=forms.RadioSelect,
                )


def _exportar_pdf(datos, usuario, secciones, membrete):
    titulo = 'Checklist detallado del vehículo'
    vehiculo = datos['vehiculo']
    revisado_por = usuario.get_full_name() or usuario.get_username()
    fecha = timezone.localtime().strftime('%d/%m/%Y %H:%M')
    contenido = [
        Paragraph(escape(f'Revisado por: {revisado_por}'), PDF_BODY),
        Paragraph(f'Fecha y hora: {fecha}', PDF_BODY),
    ]
    resultados = dict(RESULTADOS)
    for seccion, puntos in secciones:
        filas = [(etiqueta, resultados[datos[nombre]]) for nombre, etiqueta in puntos]
        contenido.append(Paragraph(seccion, PDF_SECTION))
        contenido.append(_table(('Punto de revisión', 'Resultado'), filas, [315, 140]))
    contenido.append(Paragraph('Observaciones', PDF_SECTION))
    observaciones = escape(datos['observaciones'] or 'Sin observaciones.').replace('\n', '<br/>')
    contenido.append(Paragraph(observaciones, PDF_BODY))
    return pdf_response(titulo, f'Vehículo: {vehiculo}', 'checklist_detallado.pdf', contenido, membrete=membrete)


@login_required
@require_http_methods(['GET', 'POST'])
def inspeccion(request):
    post = request.POST if request.method == 'POST' else None
    retirados = set(PuntoBaseChecklistRetirado.objects.values_list('clave', flat=True))
    secciones = tuple(
        (titulo, [(clave, etiqueta) for clave, etiqueta in puntos if clave not in retirados])
        for titulo, puntos in SECCIONES
    )
    adicionales = [(f'adicional_{pk}', descripcion) for pk, descripcion in
                   PuntoChecklistDetallado.objects.order_by('pk').values_list('pk', 'descripcion')]
    if adicionales:
        secciones += (('Puntos adicionales', adicionales),)
    secciones = tuple((titulo, puntos) for titulo, puntos in secciones if puntos)
    opciones = [(clave, etiqueta) for _, puntos in secciones for clave, etiqueta in puntos]
    if post is not None and post.get('accion') == 'eliminar':
        if not request.user.puede_agregar_puntos_mobile:
            raise PermissionDenied
        clave = post.get('elemento')
        if clave not in dict(opciones):
            messages.error(request, 'Selecciona un punto disponible.')
        else:
            if clave.startswith('adicional_'):
                PuntoChecklistDetallado.objects.filter(pk=clave.removeprefix('adicional_')).delete()
            else:
                PuntoBaseChecklistRetirado.objects.get_or_create(clave=clave)
            messages.success(request, 'Punto eliminado del checklist.')
        return redirect('mobile:checklist_detallado')
    if post is not None and post.get('accion') == 'agregar':
        if not request.user.puede_agregar_puntos_mobile:
            raise PermissionDenied
        descripcion = ' '.join(post.get('descripcion', '').split())
        if not descripcion or len(descripcion) > 160:
            messages.error(request, 'Escribe un punto de revisión de 1 a 160 caracteres.')
        else:
            _, creado = PuntoChecklistDetallado.objects.get_or_create(descripcion=descripcion)
            if creado:
                messages.success(request, 'Punto agregado al checklist.')
            else:
                messages.info(request, 'Ese punto ya está en el checklist.')
        return redirect('mobile:checklist_detallado')

    form = InspeccionForm(post, secciones=secciones)
    if post is not None and form.is_valid():
        empresa = form.cleaned_data['vehiculo'].empresa_propietaria
        return _exportar_pdf(form.cleaned_data, request.user, secciones, seleccionar_membrete(request, empresa))
    campos = [(titulo, [form[nombre] for nombre, _ in puntos]) for titulo, puntos in secciones]
    return render(request, 'mobile/checklist_detallado.html', {
        'form': form, 'secciones': campos, 'opciones_eliminar': opciones,
    })
