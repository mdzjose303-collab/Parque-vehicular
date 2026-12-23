import datetime
import calendar
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.contrib.auth.models import AbstractUser
from django.core.validators import FileExtensionValidator

# ---------------------------------------------------------
# Campo de Clave Primaria BigInt Unsigned compatible con Laravel
# ---------------------------------------------------------
class UnsignedBigAutoField(models.BigAutoField):
    def db_type(self, connection):
        if connection.vendor == 'mysql':
            return 'bigint UNSIGNED AUTO_INCREMENT'
        return super().db_type(connection)

    def rel_db_type(self, connection):
        if connection.vendor == 'mysql':
            return 'bigint UNSIGNED'
        return super().rel_db_type(connection)


# ---------------------------------------------------------
# Modelo de Usuario personalizado
# ---------------------------------------------------------
class User(AbstractUser):
    ROL_ADMIN = 'ADMIN'
    # Valores heredados: los conductores y técnicos operan mediante Mobile/Tablet
    # y no son cuentas de acceso al panel.
    ROL_CONDUCTOR = 'CONDUCTOR'
    ROL_INSTALADOR = 'INSTALADOR'
    ROL_CONDUCTOR_MOBILE = 'CONDUCTOR_MOBILE'
    ROL_TECNICO_MOBILE = 'TECNICO_MOBILE'
    ROLES_OPERATIVOS_MOBILE = (ROL_CONDUCTOR_MOBILE, ROL_TECNICO_MOBILE)
    ROL_SERVICIOS = 'ADMIN_SERVICIOS'
    ROL_CAPTURA_SERVICIOS = 'CAPTURA_SERVICIOS'
    ROL_NORMATIVO = 'NORMATIVO'
    ROL_ADMIN_RUTAS = 'ADMIN_RUTAS'
    ROL_ADMIN_TAGS_TARJETAS = 'ADMIN_TAGS_TARJETAS'
    ROLES = (
        (ROL_ADMIN, 'Administrador'),
        (ROL_SERVICIOS, 'Administrador de servicios'),
        (ROL_CAPTURA_SERVICIOS, 'Capturista de servicios de taller y casetas'),
        (ROL_NORMATIVO, 'Normativo'),
        (ROL_ADMIN_RUTAS, 'Administrador de rutas'),
        (ROL_ADMIN_TAGS_TARJETAS, 'Administrador de TAGs y tarjetas'),
        (ROL_CONDUCTOR_MOBILE, 'Conductor'),
        (ROL_TECNICO_MOBILE, 'Técnico'),
    )
    MODULOS = (
        ('DASHBOARD', 'Dashboard'),
        ('EMPRESAS', 'Empresas'),
        ('VEHICULOS', 'Gestión de vehículos'),
        ('CONDUCTORES', 'Conductores'),
        ('SERVICIOS', 'Ver y registrar servicios'),
        ('COTIZACIONES_SERVICIO', 'Cotizaciones de servicios'),
        ('BAJA_AUTOPARTES', 'Baja de autopartes'),
        ('ANALISIS_SERVICIOS', 'Análisis de gastos de servicios'),
        ('VERIFICACIONES', 'Verificación vehicular'),
        ('DERECHO_VEHICULAR', 'Derecho vehicular'),
        ('POLIZAS_SEGURO', 'Pólizas de seguro'),
        ('INCIDENCIAS', 'Incidencias'),
        ('COMPROBACION_VIAJES', 'Comprobación de viajes'),
        ('RECURSOS_VIAJE', 'TAGs y tarjetas de gasolina'),
        ('ANALISIS_COMBUSTIBLE', 'Análisis de combustible'),
        ('JAULA_COCHERA', 'Jaula cochera'),
        ('MOBILE', 'Mobile'),
        ('TABLET', 'Tablet'),
        ('USUARIOS', 'Administración de usuarios'),
    )
    MODULOS_SERVICIOS = ('SERVICIOS', 'COTIZACIONES_SERVICIO', 'BAJA_AUTOPARTES', 'ANALISIS_SERVICIOS')
    MODULOS_VEHICULOS = (
        'VEHICULOS', 'VERIFICACIONES', 'DERECHO_VEHICULAR', 'POLIZAS_SEGURO', 'COMPROBACION_VIAJES',
        'RECURSOS_VIAJE', 'ANALISIS_COMBUSTIBLE', 'INCIDENCIAS', 'JAULA_COCHERA',
    )
    MODULOS_POR_ROL = {
        ROL_ADMIN: tuple(code for code, _label in MODULOS),
        ROL_SERVICIOS: ('VEHICULOS', 'INCIDENCIAS', *MODULOS_SERVICIOS),
        ROL_CAPTURA_SERVICIOS: ('SERVICIOS',),
        ROL_NORMATIVO: ('VEHICULOS', 'INCIDENCIAS', 'CONDUCTORES'),
        ROL_ADMIN_RUTAS: ('DASHBOARD', 'TABLET'),
        ROL_ADMIN_TAGS_TARJETAS: ('DASHBOARD', 'RECURSOS_VIAJE', 'ANALISIS_COMBUSTIBLE'),
        ROL_CONDUCTOR_MOBILE: ('MOBILE', 'RECURSOS_VIAJE', 'JAULA_COCHERA', 'INCIDENCIAS'),
        ROL_TECNICO_MOBILE: ('MOBILE', 'RECURSOS_VIAJE', 'JAULA_COCHERA', 'INCIDENCIAS'),
    }
    @classmethod
    def grupos_privilegios(cls):
        modulos = dict(cls.MODULOS)
        vehiculos = tuple((codigo, modulos[codigo]) for codigo in cls.MODULOS_VEHICULOS)
        servicios = tuple((codigo, modulos[codigo]) for codigo in cls.MODULOS_SERVICIOS)
        generales = tuple(
            (codigo, etiqueta) for codigo, etiqueta in cls.MODULOS
            if codigo not in cls.MODULOS_VEHICULOS and codigo not in cls.MODULOS_SERVICIOS
        )
        return (('Generales', generales), ('Vehículos', vehiculos), ('Servicios vehiculares', servicios))

    @property
    def ve_menu_vehiculos(self):
        return any(codigo in self.modulos_asignados for codigo in (*self.MODULOS_VEHICULOS, *self.MODULOS_SERVICIOS))

    @property
    def ve_menu_servicios(self):
        return any(codigo in self.modulos_asignados for codigo in self.MODULOS_SERVICIOS)

    @classmethod
    def reglas_privilegios_por_rol(cls):
        reglas = {
            cls.ROL_ADMIN: {'fijos': list(dict(cls.MODULOS))},
            cls.ROL_CAPTURA_SERVICIOS: {'fijos': ['SERVICIOS']},
        }
        for rol in cls.ROLES_OPERATIVOS_MOBILE:
            reglas[rol] = {'fijos': ['MOBILE']}
        return reglas

    @property
    def tiene_acceso_panel(self):
        return self.is_superuser or self.rol in dict(self.ROLES)

    # Campo heredado de la tabla de usuarios original de Laravel.
    name = models.CharField(max_length=255, default='')
    empresa = models.ForeignKey('Empresa', on_delete=models.SET_NULL, null=True, blank=True, related_name='users')
    rol = models.CharField(max_length=24, choices=ROLES, default=ROL_ADMIN)
    privilegios = models.JSONField(null=True, blank=True, default=None)
    conductor = models.OneToOneField('Conductor', null=True, blank=True, on_delete=models.SET_NULL, related_name='cuenta_usuario')
    
    class Meta:
        db_table = 'users'

    def __str__(self):
        return self.username

    def viajes_como_conductor(self):
        if not self.conductor_id:
            return OperacionVehicular.objects.none()
        return OperacionVehicular.objects.filter(conductor_externo_id=str(self.conductor_id))

    @property
    def modulos_asignados(self):
        validos = dict(self.MODULOS)
        if self.is_superuser or self.rol == self.ROL_ADMIN:
            return tuple(validos)
        seleccion = self.privilegios
        if seleccion is None:
            seleccion = self.MODULOS_POR_ROL.get(self.rol, ())
        seleccion = self.completar_privilegios(self.rol, seleccion)
        return tuple(codigo for codigo in seleccion if codigo in validos)

    @property
    def es_perfil_operativo_mobile(self):
        return self.rol in self.ROLES_OPERATIVOS_MOBILE and not self.is_superuser

    @property
    def puede_gestionar_incidencias(self):
        return self.tiene_modulo('INCIDENCIAS')

    @classmethod
    def completar_privilegios(cls, rol, seleccion):
        if rol in cls.ROLES_OPERATIVOS_MOBILE and 'MOBILE' not in seleccion:
            return ['MOBILE', *seleccion]
        if rol == cls.ROL_CAPTURA_SERVICIOS and 'SERVICIOS' not in seleccion:
            return ['SERVICIOS', *seleccion]
        return list(seleccion)

    @property
    def funciones_asignadas(self):
        etiquetas = dict(self.MODULOS)
        return tuple(etiquetas[codigo] for codigo in self.modulos_asignados)

    def tiene_modulo(self, codigo):
        return self.is_superuser or codigo in self.modulos_asignados

    @property
    def puede_agregar_puntos_mobile(self):
        return self.is_superuser or self.rol == self.ROL_ADMIN

    @property
    def puede_administrar_usuarios(self):
        return self.tiene_modulo('USUARIOS')

    def destinos_autorizados(self):
        destinos = (
            ('DASHBOARD', 'dashboard'),
            ('EMPRESAS', 'app_admin:empresas_list'),
            ('VEHICULOS', 'app_admin:vehiculos_list'),
            ('CONDUCTORES', 'app_admin:conductores_list'),
            ('SERVICIOS', 'app_admin:servicios_list'),
            ('COTIZACIONES_SERVICIO', 'app_admin:servicio_cotizaciones'),
            ('BAJA_AUTOPARTES', 'app_admin:servicio_bajas_autopartes'),
            ('ANALISIS_SERVICIOS', 'app_admin:servicio_analisis'),
            ('DERECHO_VEHICULAR', 'app_admin:derecho_vehicular_list'),
            ('POLIZAS_SEGURO', 'app_admin:polizas_seguro_list'),
            ('COMPROBACION_VIAJES', 'app_admin:comision_list'),
            ('ANALISIS_COMBUSTIBLE', 'app_admin:vehiculo_analisis_combustible'),
            ('INCIDENCIAS', 'app_admin:incidencias_list'),
            ('VERIFICACIONES', 'app_admin:verificaciones_list'),
            ('RECURSOS_VIAJE', 'app_admin:recursos_viaje'),
            ('JAULA_COCHERA', 'app_admin:cochera'),
            ('MOBILE', 'mobile:codigo'),
            ('TABLET', 'tablet:vehiculos'),
            ('USUARIOS', 'usuarios_list'),
        )
        return {modulo: url for modulo, url in destinos if self.tiene_modulo(modulo)}

    def pagina_inicial(self):
        if self.rol in self.ROLES_OPERATIVOS_MOBILE or self.rol == self.ROL_CONDUCTOR:
            return 'panel_operativo'
        return next(iter(self.destinos_autorizados().values()), 'profile')


# ---------------------------------------------------------
# Modelo: Empresa
# ---------------------------------------------------------
class Empresa(models.Model):
    nombre = models.CharField(max_length=255)
    activo = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        db_table = 'empresas'

    def __str__(self):
        return self.nombre


class PolizaSeguro(models.Model):
    empresa = models.ForeignKey(Empresa, on_delete=models.CASCADE, related_name='polizas_seguro')
    aseguradora = models.CharField(max_length=150)
    numero_poliza = models.CharField(max_length=100)
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    archivo = models.FileField(
        upload_to='polizas_seguro/%Y/%m/',
        validators=[FileExtensionValidator(allowed_extensions=['pdf'])],
    )
    archivo_endoso = models.FileField(
        upload_to='polizas_seguro/endosos/%Y/%m/',
        validators=[FileExtensionValidator(allowed_extensions=['pdf'])],
        null=True,
        blank=True,
    )
    observaciones = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'polizas_seguro'
        ordering = ('fecha_fin', 'empresa__nombre')

    def __str__(self):
        return f'{self.empresa} - {self.numero_poliza}'

    @property
    def estado_vigencia(self):
        hoy = timezone.localdate()
        if self.fecha_fin < hoy:
            return 'vencida'
        if self.fecha_fin <= hoy + datetime.timedelta(days=60):
            return 'proxima'
        return 'vigente'


class PolizaSeguroHistorial(models.Model):
    poliza = models.ForeignKey(PolizaSeguro, on_delete=models.CASCADE, related_name='historial_documentos')
    aseguradora = models.CharField(max_length=150)
    numero_poliza = models.CharField(max_length=100)
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    archivo = models.FileField(upload_to='polizas_seguro/historial/%Y/%m/')
    archivo_endoso = models.FileField(upload_to='polizas_seguro/historial/endosos/%Y/%m/', null=True, blank=True)
    observaciones = models.TextField(blank=True, default='')
    reemplazado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'polizas_seguro_historial'
        ordering = ('-reemplazado_en', '-id')


# ---------------------------------------------------------
# Modelo: Conductor
# ---------------------------------------------------------
class Conductor(models.Model):
    empresa = models.ForeignKey(Empresa, on_delete=models.CASCADE, related_name='conductores')
    nombre = models.CharField(max_length=120)
    numero_identificacion = models.CharField(max_length=50, null=True, blank=True)
    tipo_licencia = models.CharField(max_length=50, null=True, blank=True)
    licencia_numero = models.CharField(max_length=50, null=True, blank=True)
    licencia_emision = models.DateField(null=True, blank=True)
    licencia_vencimiento = models.DateField(null=True, blank=True)
    licencia_imagen = models.CharField(max_length=255, null=True, blank=True)
    tipo_sangre = models.CharField(max_length=20, null=True, blank=True)
    restricciones = models.TextField(null=True, blank=True)
    
    # Reconocimiento facial
    foto_rostro = models.CharField(max_length=255, null=True, blank=True)
    rostro_hash = models.CharField(max_length=255, null=True, blank=True)
    rostro_embedding = models.JSONField(null=True, blank=True)
    rostro_modelo = models.CharField(max_length=100, null=True, blank=True)
    rostro_registrado_en = models.DateTimeField(null=True, blank=True)
    rostro_activo = models.BooleanField(default=False)
    
    # Estado y seguridad
    activo = models.BooleanField(default=True)
    pin_hash = models.CharField(max_length=255)
    pin_plain = models.CharField(max_length=10, null=True, blank=True)
    intentos_fallidos = models.IntegerField(default=0)
    bloqueado_hasta = models.DateTimeField(null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        db_table = 'conductores'

    def __str__(self):
        return self.nombre

    def is_bloqueado(self):
        return self.bloqueado_hasta and timezone.now() < self.bloqueado_hasta

    def licencia_vencida(self):
        return self.licencia_vencimiento and timezone.localdate() > self.licencia_vencimiento

    def licencia_prox_a_vencer(self):
        if not self.licencia_vencimiento:
            return False
        vencida = self.licencia_vencida()
        un_mes_despues = timezone.localdate() + datetime.timedelta(days=30)
        return not vencida and self.licencia_vencimiento <= un_mes_despues


class ConductorRegistroLink(models.Model):
    token = models.CharField(max_length=64, unique=True, db_index=True)
    empresa = models.ForeignKey(Empresa, on_delete=models.CASCADE, related_name='links_registro_conductor')
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='links_registro_conductor_creados',
    )
    conductor = models.OneToOneField(
        Conductor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='link_registro',
    )
    vence_en = models.DateTimeField()
    utilizado_en = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'conductor_registro_links'
        ordering = ('-creado_en',)

    @property
    def vigente(self):
        return self.utilizado_en is None and self.vence_en > timezone.now()


# ---------------------------------------------------------
# Modelo: Vehiculo
# ---------------------------------------------------------
class Vehiculo(models.Model):
    anio = models.PositiveSmallIntegerField(null=True, blank=True)
    numero_cilindros = models.PositiveSmallIntegerField(null=True, blank=True)
    TIPOS_COMBUSTIBLE = [("MAGNA", "Magna"), ("PREMIUM", "Premium"), ("DIESEL", "Diésel")]
    tipo_combustible = models.CharField(max_length=10, choices=TIPOS_COMBUSTIBLE, null=True, blank=True)
    ESTADOS = [
        ('DISPONIBLE', 'Disponible'),
        ('EN_USO', 'En Uso'),
        ('EN_MANTENIMIENTO', 'En Mantenimiento'),
        ('NO_DISPONIBLE', 'Vehículo no disponible'),
        ('BAJA', 'Baja'),
    ]

    empresa_propietaria = models.ForeignKey(Empresa, on_delete=models.CASCADE, related_name='vehiculos', db_column='empresa_propietaria_id')
    placas = models.CharField(max_length=15)
    marca = models.CharField(max_length=100, null=True, blank=True)
    nombre_vehiculo = models.CharField(max_length=150, null=True, blank=True)
    tipo_vehiculo = models.CharField(max_length=100, null=True, blank=True)
    funcion_vehicular = models.CharField(max_length=100, null=True, blank=True)
    funciones_vehiculares = models.JSONField(default=list, blank=True)
    color = models.CharField(max_length=50, null=True, blank=True)
    numero_serie = models.CharField(max_length=100, null=True, blank=True)
    derecho_vehicular_anual = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    kilometraje_actual = models.IntegerField(default=0)
    combustible_actual = models.IntegerField(default=100) # Porcentaje de 0 a 100
    capacidad_tanque_litros = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    descripcion = models.TextField(null=True, blank=True)
    
    # Caja
    tiene_caja = models.BooleanField(default=False)
    caja_largo = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    caja_ancho = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    caja_alto = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    
    estado = models.CharField(max_length=20, choices=ESTADOS, default='DISPONIBLE')
    motivo_no_disponible = models.CharField(max_length=500, blank=True, default='')
    modelo_3d = models.CharField(max_length=255, null=True, blank=True)
    modelo_3d_tablet = models.CharField(max_length=255, null=True, blank=True)
    credito_modelo_3d_url = models.URLField(max_length=500, null=True, blank=True)
    credito_autor_3d_url = models.URLField(max_length=500, null=True, blank=True)
    credito_plataforma_3d_url = models.URLField(max_length=500, null=True, blank=True)
    credito_licencia_3d = models.CharField(max_length=150, null=True, blank=True)
    credito_modificaciones_3d = models.TextField(null=True, blank=True)
    
    def funciones_asignadas(self):
        if isinstance(self.funciones_vehiculares, list) and self.funciones_vehiculares:
            return [funcion for funcion in self.funciones_vehiculares if funcion]
        return [self.funcion_vehicular] if self.funcion_vehicular else []

    def tiene_funcion(self, clave):
        return clave in self.funciones_asignadas()

    def funciones_vehiculares_texto(self):
        from .constants import etiqueta_funcion_vehicular
        funciones = self.funciones_asignadas()
        if not funciones:
            return 'Sin funcion registrada'
        return ', '.join(etiqueta_funcion_vehicular(funcion) for funcion in funciones)

    
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        db_table = 'vehiculos'
        unique_together = ('empresa_propietaria', 'placas')

    def save(self, *args, **kwargs):
        if self.placas:
            self.placas = self.placas.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.nombre_vehiculo or 'Vehiculo'} ({self.placas})"

    @property
    def operacion_abierta(self):
        # Las listas precargan solo operaciones abiertas para evitar consultas por tarjeta.
        if hasattr(self, '_operaciones_abiertas'):
            return self._operaciones_abiertas[0] if self._operaciones_abiertas else None
        return self.operaciones_vehiculares.filter(estado='ABIERTA').order_by('-id').first()

    @property
    def servicio_actual(self):
        return self.servicios_vehiculares.order_by('-fecha_servicio_realizado', '-id').first()

    @property
    def verificacion_actual(self):
        return self.verificaciones_vehiculares.order_by('-anio', '-id').first()


class VehiculoFoto(models.Model):
    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.CASCADE, related_name='fotos')
    archivo = models.FileField(upload_to='vehiculos/fotos/%Y/%m/')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'vehiculo_fotos'
        ordering = ['id']


class IncidenciaVehicular(models.Model):
    vehiculo = models.ForeignKey(
        Vehiculo, on_delete=models.CASCADE, related_name='incidencias_vehiculares',
    )
    descripcion = models.TextField()
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='incidencias_vehiculares_registradas',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'incidencias_vehiculares'
        ordering = ('-created_at', '-id')


class EnvioIncidencias(models.Model):
    clave = models.UUIDField(primary_key=True, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.CASCADE)
    creado_en = models.DateTimeField(auto_now_add=True)


class IncidenciaVehicularFoto(models.Model):
    incidencia = models.ForeignKey(
        IncidenciaVehicular, on_delete=models.CASCADE, related_name='fotos',
    )
    archivo = models.ImageField(upload_to='incidencias/%Y/%m/')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'incidencias_vehiculares_fotos'
        ordering = ['id']


# ---------------------------------------------------------
# Modelo: Checklist
# ---------------------------------------------------------
class Checklist(models.Model):
    tipo = models.CharField(max_length=50) # ej. SALIDA, REGRESO
    nombre = models.CharField(max_length=150)
    version = models.CharField(max_length=20)
    activo = models.BooleanField(default=True)
    items_json = models.JSONField()

    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        db_table = 'checklists'

    def __str__(self):
        return f"{self.nombre} (v{self.version})"


class ActividadChofer(models.Model):
    orden = models.PositiveSmallIntegerField(default=1)
    descripcion = models.TextField()
    activa = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'actividades_chofer'
        ordering = ['orden', 'id']


# ---------------------------------------------------------
# Modelo: TAG vehicular
# ---------------------------------------------------------
class DestinoGuardado(models.Model):
    nombre = models.CharField(max_length=150, unique=True)
    direccion = models.CharField(max_length=500, blank=True)
    latitud = models.DecimalField(max_digits=9, decimal_places=6)
    longitud = models.DecimalField(max_digits=9, decimal_places=6)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nombre']


class TagVehicular(models.Model):
    ESTADOS = [
        ('DISPONIBLE', 'Disponible'),
        ('EN_USO', 'En uso'),
    ]

    nombre = models.CharField(max_length=50, unique=True)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='DISPONIBLE')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'tags_vehiculares'
        ordering = ['id']

    def __str__(self):
        return self.nombre


# ---------------------------------------------------------
# Modelo: Tarjeta de gasolina
# ---------------------------------------------------------
class TarjetaGasolina(models.Model):
    ESTADOS = [
        ('DISPONIBLE', 'Disponible'),
        ('EN_USO', 'En uso'),
    ]

    nombre = models.CharField(max_length=80, unique=True)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='DISPONIBLE')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'tarjetas_gasolina'
        ordering = ['id']

    def __str__(self):
        return self.nombre


# ---------------------------------------------------------
# Modelo: OperacionVehicular (Operaciones activas)
# ---------------------------------------------------------
class AcompananteExterno(models.Model):
    nombre = models.CharField(max_length=180)
    empresa_nombre = models.CharField(max_length=150, blank=True, default='')
    activo = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'acompanantes_externos'
        ordering = ['nombre', 'id']

    def __str__(self):
        return self.nombre


class OperacionVehicular(models.Model):
    MOVIMIENTOS = [
        ('SERVICIO_EXTERNO', 'Servicio Externo'),
        ('MANUAL', 'Manual'),
    ]
    ESTADOS = [
        ('BORRADOR', 'Borrador'),
        ('ABIERTA', 'Abierta'),
        ('CERRADA', 'Cerrada'),
        ('CANCELADA', 'Cancelada'),
    ]

    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.PROTECT, related_name='operaciones_vehiculares')
    tag = models.ForeignKey(TagVehicular, on_delete=models.PROTECT, null=True, blank=True, related_name='operaciones')
    tag_llevado = models.BooleanField(null=True, blank=True)
    tag_devuelto = models.BooleanField(null=True, blank=True)
    tag_devuelto_en = models.DateTimeField(null=True, blank=True)
    tarjeta_gasolina = models.ForeignKey(TarjetaGasolina, on_delete=models.PROTECT, null=True, blank=True, related_name='operaciones')
    tarjeta_gasolina_llevada = models.BooleanField(null=True, blank=True)
    tarjeta_gasolina_devuelta = models.BooleanField(null=True, blank=True)
    tarjeta_gasolina_devuelta_en = models.DateTimeField(null=True, blank=True)
    acompanantes = models.ManyToManyField(Conductor, blank=True, related_name='operaciones_como_acompanante')
    acompanantes_externos = models.ManyToManyField(AcompananteExterno, blank=True, related_name='operaciones_vehiculares')
    tipo_movimiento = models.CharField(max_length=50, choices=MOVIMIENTOS)
    estado = models.CharField(max_length=50, choices=ESTADOS, default='BORRADOR')
    
    conductor_externo_id = models.CharField(max_length=120)
    conductor_numero = models.CharField(max_length=80, null=True, blank=True)
    conductor_nombre = models.CharField(max_length=180)
    empresa_externa_id = models.CharField(max_length=120, null=True, blank=True)
    empresa_nombre = models.CharField(max_length=180, null=True, blank=True)
    conductor_snapshot = models.JSONField(null=True, blank=True)
    
    servicio_externo_id = models.CharField(max_length=120, null=True, blank=True)
    servicio_folio = models.CharField(max_length=120, null=True, blank=True)
    servicio_snapshot = models.JSONField(null=True, blank=True)
    
    motivo = models.CharField(max_length=255)
    destino = models.CharField(max_length=255)
    descripcion = models.TextField(null=True, blank=True)
    
    hora_salida = models.DateTimeField(null=True, blank=True)
    hora_entrada = models.DateTimeField(null=True, blank=True)
    km_inicial = models.IntegerField(null=True, blank=True)
    km_final = models.IntegerField(null=True, blank=True)
    combustible_inicial = models.IntegerField(null=True, blank=True)
    combustible_final = models.IntegerField(null=True, blank=True)
    
    checklist_salida = models.ForeignKey(Checklist, on_delete=models.SET_NULL, null=True, blank=True, related_name='operaciones_salida', db_column='checklist_salida_id')
    checklist_salida_respuestas = models.JSONField(null=True, blank=True)
    
    checklist_regreso = models.ForeignKey(Checklist, on_delete=models.SET_NULL, null=True, blank=True, related_name='operaciones_regreso', db_column='checklist_regreso_id')
    checklist_regreso_respuestas = models.JSONField(null=True, blank=True)
    
    observaciones_salida = models.TextField(null=True, blank=True)
    observaciones_regreso = models.TextField(null=True, blank=True)
    observaciones_operacion = models.TextField(null=True, blank=True)
    
    # Checklist mobile
    mobile_checklist_token = models.CharField(max_length=255, null=True, blank=True)
    mobile_checklist_code = models.CharField(max_length=20, null=True, blank=True)
    mobile_checklist_expires_at = models.DateTimeField(null=True, blank=True)
    mobile_checklist_completed_at = models.DateTimeField(null=True, blank=True)
    mobile_regreso_token = models.CharField(max_length=255, null=True, blank=True)
    mobile_regreso_code = models.CharField(max_length=20, null=True, blank=True)
    mobile_regreso_expires_at = models.DateTimeField(null=True, blank=True)
    mobile_regreso_completed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        db_table = 'operaciones_vehiculares'

    def __str__(self):
        return f"Operacion {self.id} - {self.vehiculo.placas}"


# ---------------------------------------------------------
# Modelo: OperacionEvidencia
# ---------------------------------------------------------
class PuntoChecklistDetallado(models.Model):
    descripcion = models.CharField(max_length=160, unique=True)


class PuntoBaseChecklistRetirado(models.Model):
    clave = models.CharField(max_length=32, unique=True)


class PagoComision(models.TextChoices):
    EFECTIVO = 'EFECTIVO', 'Efectivo del personal'
    FONDOS = 'FONDOS', 'Transferencia pagada por el personal'
    FERCHE = 'FERCHE', 'Tarjeta de gasolina'
    TAG = 'TAG', 'TAG/PASE'
    DIRECTO = 'DIRECTO', 'Transferencia directa de la empresa'


class ComisionViaje(models.Model):
    personal_externo = models.CharField(max_length=255, blank=True)
    numero_ferche = models.CharField(max_length=80, blank=True)
    nivel_inicio = models.PositiveSmallIntegerField(null=True, blank=True)
    nivel_recarga = models.PositiveSmallIntegerField(null=True, blank=True)
    nivel_entrega = models.PositiveSmallIntegerField(null=True, blank=True)
    operacion = models.OneToOneField(OperacionVehicular, on_delete=models.PROTECT, related_name='comision')
    efectivo = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    transferencia = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    entrega = models.CharField(max_length=180, blank=True)
    recibe = models.CharField(max_length=180, blank=True)
    comprueba = models.CharField(max_length=180, blank=True)
    creada_en = models.DateTimeField(auto_now_add=True)


class CruceCasetaComision(models.Model):
    comision = models.ForeignKey(ComisionViaje, on_delete=models.PROTECT, related_name='cruces')
    caseta = models.CharField(max_length=150)
    fecha = models.DateField()
    hora = models.TimeField(null=True, blank=True)
    monto = models.DecimalField(max_digits=10, decimal_places=2)
    pago = models.CharField(max_length=10, choices=PagoComision.choices)
    referencia = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ['fecha', 'hora', 'id']
        constraints = [models.CheckConstraint(check=models.Q(monto__gt=0), name='cruce_comision_monto_positivo')]


class GastoComprobacion(models.Model):
    referencia = models.UUIDField(unique=True, null=True, editable=False)

    class Categoria(models.TextChoices):
        GASOLINA = 'GASOLINA', 'Gasolina'
        CASETA = 'CASETA', 'Caseta'
        HOSPEDAJE = 'HOSPEDAJE', 'Hospedaje'
        ALIMENTOS = 'ALIMENTOS', 'Alimentos'
        OTRO = 'OTRO', 'Otro'

    comision = models.ForeignKey(ComisionViaje, on_delete=models.PROTECT, related_name='gastos')
    fecha = models.DateField()
    categoria = models.CharField(max_length=12, choices=Categoria.choices)
    concepto = models.CharField(max_length=255)
    pago = models.CharField(max_length=10, choices=PagoComision.choices)
    monto = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ['fecha', 'pk']
        constraints = [models.CheckConstraint(check=models.Q(monto__gt=0), name='gasto_comprobacion_monto_positivo')]


class ComprobanteViaje(models.Model):
    gasto = models.ForeignKey(GastoComprobacion, on_delete=models.CASCADE, related_name='comprobantes', null=True, blank=True)
    carga = models.ForeignKey('CargaCombustible', on_delete=models.CASCADE, related_name='comprobantes', null=True, blank=True)
    nombre = models.CharField(max_length=255)
    tipo = models.CharField(max_length=20)
    contenido = models.BinaryField()


    class Meta:
        constraints = [
            models.CheckConstraint(
                check=models.Q(gasto__isnull=False, carga__isnull=True) | models.Q(gasto__isnull=True, carga__isnull=False),
                name='comprobante_viaje_un_origen',
            ),
        ]


class CargaCombustible(models.Model):
    estacion = models.CharField(max_length=120, blank=True)
    folio_ticket = models.CharField(max_length=80, blank=True)
    operacion = models.ForeignKey(OperacionVehicular, on_delete=models.PROTECT, related_name='cargas_combustible')
    monto = models.DecimalField(max_digits=10, decimal_places=2)
    registrada_en = models.DateTimeField(default=timezone.now, db_index=True)
    referencia = models.UUIDField(unique=True, editable=False)
    pago = models.CharField(max_length=10, choices=PagoComision.choices, blank=True)
    nivel_recarga = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(check=models.Q(monto__gt=0), name='carga_combustible_monto_positivo'),
        ]


class OperacionEvidencia(models.Model):
    ESTADO_PENDIENTE = 'PENDIENTE'
    ESTADO_ATENDIDA = 'ATENDIDA'
    ESTADOS_INCIDENCIA = [
        (ESTADO_PENDIENTE, 'Pendiente'),
        (ESTADO_ATENDIDA, 'Atendida'),
    ]

    operacion_vehicular = models.ForeignKey(OperacionVehicular, on_delete=models.CASCADE, related_name='evidencias')
    etapa = models.CharField(max_length=50) # ej. SALIDA, ENTRADA
    tipo = models.CharField(max_length=50) # ej. FOTO, FIRMA
    storage = models.CharField(max_length=50, default='local')
    path = models.CharField(max_length=255)
    mime = models.CharField(max_length=100, null=True, blank=True)
    size_bytes = models.IntegerField(null=True, blank=True)
    descripcion = models.CharField(max_length=255, null=True, blank=True)
    capturada_en = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(max_length=20, choices=ESTADOS_INCIDENCIA, default=ESTADO_PENDIENTE)
    atendida_en = models.DateTimeField(null=True, blank=True)
    atendida_por = models.CharField(max_length=150, null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        db_table = 'operacion_evidencias'


# ---------------------------------------------------------
# Modelo: ServicioVehicular
# ---------------------------------------------------------
class BajaAutoparte(models.Model):
    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.PROTECT, related_name='bajas_autopartes')
    autoparte = models.CharField(max_length=150)
    fecha = models.DateField(default=timezone.localdate)
    motivo = models.TextField(max_length=1000)
    registrada_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ['-fecha', '-id']


class CotizacionServicio(models.Model):
    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.PROTECT, related_name='cotizaciones_servicio')
    concepto = models.CharField(max_length=150)
    fecha = models.DateField(default=timezone.localdate)
    nombre_archivo = models.CharField(max_length=255)
    contenido_pdf = models.BinaryField()
    registrada_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ['-fecha', '-id']


class DerechoVehicularDocumento(models.Model):
    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.PROTECT, related_name='documentos_derecho_vehicular')
    fecha = models.DateField(default=timezone.localdate)
    nombre_archivo = models.CharField(max_length=255)
    contenido_pdf = models.BinaryField()

    class Meta:
        ordering = ['-fecha', '-id']


class ServicioVehicular(models.Model):
    UMBRAL_KM_ATENCION = 10000
    MESES_ATENCION = 6
    CATEGORIA_MOTOR_AFINACION = 'MOTOR_AFINACION'
    CATEGORIA_CARROCERIA = 'CARROCERIA'
    CATEGORIA_LLANTAS = 'LLANTAS'
    CATEGORIA_SUSPENSION = 'SUSPENSION'
    CATEGORIA_FRENOS = 'FRENOS'
    CATEGORIA_ELECTRICO = 'ELECTRICO'
    CATEGORIA_ACCESORIOS = 'ACCESORIOS'
    CATEGORIAS = (
        (CATEGORIA_MOTOR_AFINACION, 'Motor/Afinación'),
        (CATEGORIA_CARROCERIA, 'Carrocería'),
        (CATEGORIA_LLANTAS, 'Llantas'),
        (CATEGORIA_SUSPENSION, 'Suspensión'),
        (CATEGORIA_FRENOS, 'Frenos'),
        (CATEGORIA_ELECTRICO, 'Eléctrico'),
        (CATEGORIA_ACCESORIOS, 'Accesorios'),
    )

    fecha_inspeccion = models.DateField(null=True, blank=True)
    dia = models.CharField(max_length=20, null=True, blank=True)
    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.CASCADE, related_name='servicios_vehiculares')
    categoria = models.CharField(max_length=30, choices=CATEGORIAS, default=CATEGORIA_ACCESORIOS)
    foto_antes = models.ImageField(upload_to='servicios/fotos/%Y/%m/', blank=True)
    foto_antes_2 = models.ImageField(upload_to='servicios/fotos/%Y/%m/', blank=True)
    foto_despues = models.ImageField(upload_to='servicios/fotos/%Y/%m/', blank=True)
    foto_despues_2 = models.ImageField(upload_to='servicios/fotos/%Y/%m/', blank=True)
    personal_reporta_falla = models.CharField(max_length=150, null=True, blank=True)
    kilometraje = models.IntegerField(null=True, blank=True)
    proximo_servicio_km = models.IntegerField(null=True, blank=True)
    atiende_kilometraje = models.BooleanField(default=False)
    servicio_mecanico = models.TextField(null=True, blank=True)
    folio = models.CharField(max_length=100, null=True, blank=True)
    folio_fiscal = models.CharField(max_length=100, null=True, blank=True)
    servicio_realizado_reportado = models.TextField(null=True, blank=True)
    observaciones_pendientes = models.TextField(null=True, blank=True)
    costo_con_iva = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    fecha_servicio_realizado = models.DateField(null=True, blank=True)
    fecha_entrega_taller = models.DateField(null=True, blank=True)
    combustible_entrega_taller = models.PositiveSmallIntegerField(null=True, blank=True)
    proximo_servicio_fecha = models.DateField(null=True, blank=True)
    proximo_servicio_tiempo_notas = models.TextField(null=True, blank=True)
    atiende_tiempo = models.BooleanField(default=False)
    proveedor = models.CharField(max_length=150, null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        db_table = 'servicios_vehiculares'

    def esAfinacion(self):
        return self.categoria == self.CATEGORIA_MOTOR_AFINACION

    @property
    def prueba_taller(self):
        if not self.fecha_entrega_taller:
            return None
        vencimiento = self.fecha_entrega_taller
        for _ in range(3):
            vencimiento += datetime.timedelta(days=1)
            if vencimiento.weekday() == calendar.SUNDAY:
                vencimiento += datetime.timedelta(days=1)

        hoy = timezone.localdate()
        if hoy > vencimiento:
            estado, etiqueta = 'apagado', 'Prueba finalizada'
        elif hoy == vencimiento:
            estado, etiqueta = 'rojo', 'Vence hoy'
        elif hoy < self.fecha_entrega_taller:
            estado, etiqueta = 'apagado', 'Prueba programada'
        else:
            faltan = sum(
                (hoy + datetime.timedelta(days=dia)).weekday() != calendar.SUNDAY
                for dia in range(1, (vencimiento - hoy).days + 1)
            )
            estado = 'amarillo' if faltan == 1 else 'verde'
            etiqueta = 'Queda 1 día de prueba' if faltan == 1 else f'Quedan {faltan} días de prueba'
        return {'estado': estado, 'etiqueta': etiqueta, 'vencimiento': vencimiento}

    def kilometrajeActualServicio(self):
        """Usa el kilometraje más reciente conocido entre vehículo y servicio."""
        kilometraje_vehiculo = int(getattr(self.vehiculo, 'kilometraje_actual', 0) or 0) if self.vehiculo else 0
        kilometraje_servicio = int(self.kilometraje or 0)
        return max(kilometraje_vehiculo, kilometraje_servicio)

    def vencidoPorKilometraje(self):
        return (self.esAfinacion()
                and self.proximo_servicio_km is not None
                and self.vehiculo 
                and self.kilometrajeActualServicio() >= int(self.proximo_servicio_km))

    def proximoPorKilometraje(self):
        if not self.esAfinacion() or self.proximo_servicio_km is None or not self.vehiculo or self.vencidoPorKilometraje():
            return False
        km_restantes = int(self.proximo_servicio_km) - self.kilometrajeActualServicio()
        return km_restantes <= self.UMBRAL_KM_ATENCION

    def vencidoPorTiempo(self):
        return (self.esAfinacion()
                and self.proximo_servicio_fecha
                and timezone.localdate() >= self.proximo_servicio_fecha)

    def proximoPorTiempo(self):
        if not self.esAfinacion() or not self.proximo_servicio_fecha or self.vencidoPorTiempo():
            return False
        hoy = timezone.localdate()
        mes_base = self.proximo_servicio_fecha.month - 1 - self.MESES_ATENCION
        anio_alerta = self.proximo_servicio_fecha.year + mes_base // 12
        mes_alerta = mes_base % 12 + 1
        dia_alerta = min(
            self.proximo_servicio_fecha.day,
            calendar.monthrange(anio_alerta, mes_alerta)[1],
        )
        fecha_inicio_alerta = datetime.date(anio_alerta, mes_alerta, dia_alerta)
        return fecha_inicio_alerta <= hoy < self.proximo_servicio_fecha

    def requiereAtencion(self):
        return (self.esAfinacion()
                and (self.vencidoPorKilometraje()
                or self.proximoPorKilometraje() 
                or self.vencidoPorTiempo() 
                or self.proximoPorTiempo()))

    def kmRestantesServicio(self):
        if not self.esAfinacion() or self.proximo_servicio_km is None or not self.vehiculo:
            return None
        return int(self.proximo_servicio_km) - self.kilometrajeActualServicio()

    def diasRestantesServicio(self):
        if not self.esAfinacion() or not self.proximo_servicio_fecha:
            return None
        return (self.proximo_servicio_fecha - timezone.localdate()).days

    def motivoAlertaServicio(self):
        motivos = []
        km_restantes = self.kmRestantesServicio()
        dias_restantes = self.diasRestantesServicio()

        if self.vencidoPorKilometraje():
            if km_restantes == 0:
                motivos.append("Kilometraje de servicio alcanzado")
            else:
                motivos.append(f"Vencido por kilometraje ({abs(km_restantes or 0)} km pasados)")
        elif self.proximoPorKilometraje():
            motivos.append(f"Se acerca por kilometraje: faltan {km_restantes} km")

        if self.vencidoPorTiempo():
            motivos.append(f"Vencido por tiempo ({abs(dias_restantes or 0)} dias pasados)")
        elif self.proximoPorTiempo():
            motivos.append(f"Se acerca por tiempo: faltan {dias_restantes} dias")

        return " / ".join(motivos)

    def esReferenciaActiva(self):
        if not self.vehiculo_id or not self.pk:
            return False
        ultimo = ServicioVehicular.objects.filter(vehiculo_id=self.vehiculo_id).order_by('-fecha_servicio_realizado', '-id').first()
        return ultimo and ultimo.id == self.id


class RutaCaseta(models.Model):
    nombre = models.CharField(max_length=150)
    origen = models.CharField(max_length=150)
    destino = models.CharField(max_length=150)
    tipo_vehiculo = models.CharField(max_length=100, default='Automóvil')
    fecha_actualizacion = models.DateField(default=timezone.localdate)
    viaticos = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    observaciones = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'rutas_casetas'
        ordering = ['destino', 'nombre']

    @property
    def total_ida(self):
        return sum((caseta.costo_ida for caseta in self.casetas.all()), Decimal('0.00'))

    @property
    def total_regreso(self):
        return sum((caseta.costo_regreso for caseta in self.casetas.all()), Decimal('0.00'))

    @property
    def total_redondo(self):
        return self.total_ida + self.total_regreso

    @property
    def total_viaje_estimado(self):
        return self.total_redondo + self.viaticos


class ViaticoRuta(models.Model):
    class Categoria(models.TextChoices):
        COMIDA = 'COMIDA', 'Comida'
        HOSPEDAJE = 'HOSPEDAJE', 'Hospedaje'
        OTRO = 'OTRO', 'Otro'

    ruta = models.ForeignKey(RutaCaseta, on_delete=models.PROTECT, related_name='registros_viaticos')
    comision = models.ForeignKey(ComisionViaje, on_delete=models.PROTECT, null=True, blank=True, related_name='viaticos')
    pago = models.CharField(max_length=10, choices=PagoComision.choices, blank=True)
    fecha = models.DateField(default=timezone.localdate)
    categoria = models.CharField(max_length=10, choices=Categoria.choices, null=True)
    concepto = models.CharField(max_length=150)
    monto = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ['-fecha', '-id']
        constraints = [
            models.CheckConstraint(check=models.Q(monto__gt=0), name='viatico_ruta_monto_positivo'),
        ]


class CasetaRuta(models.Model):
    ruta = models.ForeignKey(RutaCaseta, on_delete=models.CASCADE, related_name='casetas')
    nombre = models.CharField(max_length=150)
    costo_ida = models.DecimalField(max_digits=10, decimal_places=2)
    costo_regreso = models.DecimalField(max_digits=10, decimal_places=2)
    url_facturacion = models.URLField(max_length=500, null=True, blank=True)
    orden = models.PositiveSmallIntegerField(default=1)

    class Meta:
        db_table = 'casetas_ruta'
        ordering = ['orden', 'id']


# ---------------------------------------------------------
# Modelo: VerificacionVehicular
# ---------------------------------------------------------
class VerificacionVehicular(models.Model):
    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.CASCADE, related_name='verificaciones_vehiculares')
    anio = models.IntegerField()
    fechas_1er_periodo = models.CharField(max_length=150, null=True, blank=True)
    importe_1er_periodo = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    comision_1er_periodo = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    fechas_2do_periodo = models.CharField(max_length=150, null=True, blank=True)
    importe_2do_periodo = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    comision_2do_periodo = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    fecha_verificacion_2do_periodo = models.DateField(null=True, blank=True)
    fecha_verificacion = models.DateField(null=True, blank=True)
    estado = models.CharField(max_length=50, default='PENDIENTE')
    observaciones = models.TextField(null=True, blank=True)
    realizado_1er_periodo_at = models.DateTimeField(null=True, blank=True)
    realizado_2do_periodo_at = models.DateTimeField(null=True, blank=True)
    eliminada = models.BooleanField(default=False)
    
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        db_table = 'verificaciones_vehiculares'
        constraints = [
            models.UniqueConstraint(fields=['vehiculo', 'anio'], name='unique_vehicle_verification_year'),
        ]

    def estaVigente(self):
        return self.estado == 'VERIFICADO' and self.fecha_verificacion and self.fecha_verificacion > timezone.localdate()

    def vencida(self):
        return self.fecha_verificacion and timezone.localdate() > self.fecha_verificacion

    def proximaARequerirAtencion(self):
        if not self.fecha_verificacion or self.vencida():
            return False
        hoy = timezone.localdate()
        un_mes_despues = hoy + datetime.timedelta(days=30)
        return hoy <= self.fecha_verificacion <= un_mes_despues

    def requiereAtencion(self):
        return (self.estado != 'VERIFICADO' 
                or self.vencida() 
                or self.proximaARequerirAtencion())


# ---------------------------------------------------------
# Modelo: VerificacionPeriodo
# ---------------------------------------------------------
class IntentoVerificacionNoAprobado(models.Model):
    verificacion = models.ForeignKey(VerificacionVehicular, on_delete=models.CASCADE, related_name='intentos_no_aprobados')
    periodo = models.PositiveSmallIntegerField(choices=[(1, 'Primer periodo'), (2, 'Segundo periodo')])
    fecha = models.DateField()
    motivo = models.CharField(max_length=500)

    class Meta:
        ordering = ['-fecha', '-id']


class VerificacionPeriodo(models.Model):
    verificacion = models.ForeignKey(VerificacionVehicular, on_delete=models.CASCADE, related_name='periodos', db_column='verificacion_vehicular_id')
    orden = models.IntegerField(default=1)
    nombre = models.CharField(max_length=100) # ej. "1er Periodo", "2do Periodo"
    rango_fechas = models.CharField(max_length=150, null=True, blank=True)
    importe = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    fecha_realizada = models.DateField(null=True, blank=True)
    fecha_limite = models.DateField(null=True, blank=True)
    estado = models.CharField(max_length=50, default='PENDIENTE')
    observaciones = models.TextField(null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        db_table = 'verificacion_periodos'

class VerificacionPeriodoHistorial(models.Model):
    verificacion = models.ForeignKey(VerificacionVehicular, on_delete=models.CASCADE, related_name='historial_periodos')
    periodo_numero = models.IntegerField()
    periodo_nombre = models.CharField(max_length=100)
    rango_fechas_anterior = models.CharField(max_length=150, null=True, blank=True)
    rango_fechas_nuevo = models.CharField(max_length=150, null=True, blank=True)
    importe_anterior = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    importe_nuevo = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    fecha_verificacion_anterior = models.DateField(null=True, blank=True)
    fecha_verificacion_nueva = models.DateField(null=True, blank=True)
    estado_anterior = models.CharField(max_length=50, null=True, blank=True)
    estado_nuevo = models.CharField(max_length=50, null=True, blank=True)
    observaciones_anterior = models.TextField(null=True, blank=True)
    observaciones_nueva = models.TextField(null=True, blank=True)
    cambiado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='historial_verificaciones')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'verificacion_periodo_historial'
        ordering = ['-created_at', '-id']


# Registrar los modelos de notificaciones con el resto de modelos de core.
from .push_models import PushSubscription, PushAlert, PushDelivery  # noqa: E402,F401





class ArticuloCochera(models.Model):
    nombre = models.CharField(max_length=150)
    tipo = models.CharField(max_length=15, choices=[('HERRAMIENTA', 'Herramienta'), ('CONSUMIBLE', 'Consumible')])
    unidad = models.CharField(max_length=30, default='pieza')
    existencias = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    activo = models.BooleanField(default=True)
    descripcion = models.TextField(blank=True)

    class Meta:
        ordering = ['nombre', 'id']

    @property
    def unidad_mostrada(self):
        normalizada = (self.unidad or '').strip().lower()
        if normalizada in ('botella', 'botellas', 'galon', 'galones', 'galón'):
            return f'L {self.unidad}'
        return self.unidad


class UsoCochera(models.Model):
    articulo = models.ForeignKey(ArticuloCochera, on_delete=models.SET_NULL, null=True, blank=True, related_name='usos')
    articulo_nombre = models.CharField(max_length=150, blank=True)
    articulo_tipo = models.CharField(max_length=15, blank=True)
    articulo_unidad = models.CharField(max_length=60, blank=True)
    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.PROTECT, related_name='usos_cochera')
    cantidad = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    cantidad_devuelta = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    usuario = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    usuario_nombre = models.CharField(max_length=150, blank=True)
    iniciado_en = models.DateTimeField(auto_now_add=True)
    devuelto_en = models.DateTimeField(null=True, blank=True)
    imagen_salida = models.FileField(
        upload_to='cochera/salidas/%Y/%m/', null=True, blank=True,
        validators=[FileExtensionValidator(allowed_extensions=['jpg', 'jpeg', 'png', 'webp', 'heic'])],
    )
    imagen_entrada = models.FileField(
        upload_to='cochera/entradas/%Y/%m/', null=True, blank=True,
        validators=[FileExtensionValidator(allowed_extensions=['jpg', 'jpeg', 'png', 'webp', 'heic'])],
    )

    class Meta:
        ordering = ['-id']

    @property
    def cantidad_consumida(self):
        return self.cantidad - (self.cantidad_devuelta or Decimal('0'))
