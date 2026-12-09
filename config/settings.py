import os
import dotenv
import pymysql
from pathlib import Path

# Configurar PyMySQL como driver para MySQL
pymysql.install_as_MySQLdb()

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Cargar variables de entorno del archivo .env de Laravel en la carpeta padre
dotenv.load_dotenv(BASE_DIR / '.env')

# Configuración principal del sistema.

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.environ['DJANGO_SECRET_KEY']

# El modo de depuración permanece desactivado salvo configuración explícita.
DEBUG = os.getenv('APP_DEBUG', 'false').lower() == 'true'

ALLOWED_HOSTS = [
    host.strip() for host in os.getenv('ALLOWED_HOSTS', '127.0.0.1,localhost').split(',')
    if host.strip()
]

HTTPS_ENABLED = os.getenv('APP_HTTPS', 'false').lower() == 'true'
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = HTTPS_ENABLED
SESSION_COOKIE_SECURE = HTTPS_ENABLED
CSRF_COOKIE_SECURE = HTTPS_ENABLED
SECURE_HSTS_SECONDS = 31536000 if HTTPS_ENABLED else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = HTTPS_ENABLED

# Los mapas externos necesitan identificar el sitio; no compartir la ruta interna.
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'

# Orígenes HTTPS autorizados; admite una lista separada por comas.
CSRF_TRUSTED_ORIGINS = [
    origin.strip() for origin in os.getenv(
        'CSRF_TRUSTED_ORIGINS', 'https://cheer-starship-federal.ngrok-free.dev'
    ).split(',') if origin.strip()
]


# Application definition

INSTALLED_APPS = [
    'whitenoise.runserver_nostatic',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    
    # Apps de terceros
    'corsheaders',
    
    # App local
    'core.apps.CoreConfig',
]

MIDDLEWARE = [
    'core.middlewares.SessionInterruptedMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.middleware.gzip.GZipMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware', # Habilitar CORS
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'core.middlewares.RoleAccessMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    
    # Middlewares locales del nuevo flujo
    'core.middlewares.PreventBackHistoryMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.ui_flags',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database
# https://docs.djangoproject.com/en/6.0/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': os.getenv('DB_DATABASE', 'parque_vehicular'),
        'USER': os.getenv('DB_USERNAME', 'root'),
        'PASSWORD': os.getenv('DB_PASSWORD', ''),
        'HOST': os.getenv('DB_HOST', '127.0.0.1'),
        'PORT': os.getenv('DB_PORT', '3306'),
        'OPTIONS': {
            'charset': 'utf8mb4',
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
        }
    }
}


# Password validation
# https://docs.djangoproject.com/en/6.0/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.0/topics/i18n/

LANGUAGE_CODE = 'es-mx'

TIME_ZONE = os.getenv('APP_TIMEZONE', 'America/Mexico_City')

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.0/howto/static-files/

STATIC_URL = '/static/'

STATICFILES_DIRS = [
    BASE_DIR / 'static',
]

# Configuración de archivos media (ej. fotos de conductores, ZIP 360)
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Configuración adicional para la comunicación con la API facial
FACIAL_RECOGNITION_ENABLED = os.getenv('FACIAL_RECOGNITION_ENABLED', 'true').lower() == 'true'
FACIAL_RECOGNITION_URL = os.getenv('FACIAL_RECOGNITION_URL', 'http://127.0.0.1:9000')
FACIAL_RECOGNITION_TIMEOUT = int(os.getenv('FACIAL_RECOGNITION_TIMEOUT', '20'))
FACIAL_MODELS_DIR = Path(os.getenv('FACIAL_MODELS_DIR', BASE_DIR / 'core' / 'models' / 'facial'))
FACIAL_SCORE_THRESHOLD = float(os.getenv('FACIAL_SCORE_THRESHOLD', '0.82'))
FACIAL_RECOGNITION_THRESHOLD = float(os.getenv('FACIAL_RECOGNITION_THRESHOLD', '0.42'))
FACIAL_RECOGNITION_SECOND_MARGIN = float(os.getenv('FACIAL_RECOGNITION_SECOND_MARGIN', '0.06'))

# En local se deja vacío y los enlaces usan el host actual. En producción define,
# por ejemplo: PUBLIC_BASE_URL=https://vehiculos.empresa.com
PUBLIC_BASE_URL = os.getenv('PUBLIC_BASE_URL', '').strip().rstrip('/')
DRIVER_REGISTRATION_LINK_HOURS = int(os.getenv('DRIVER_REGISTRATION_LINK_HOURS', '48'))

# API externa del sistema de reporte/servicios para sugerir ubicaciones en tablet.
REPORTE_SERVICIOS_ENABLED = os.getenv('REPORTE_SERVICIOS_ENABLED', 'false').lower() == 'true'
REPORTE_SERVICIOS_URL = os.getenv('REPORTE_SERVICIOS_URL', '')
REPORTE_SERVICIOS_TOKEN = os.getenv('REPORTE_SERVICIOS_TOKEN', '')
REPORTE_SERVICIOS_API_KEY = os.getenv('REPORTE_SERVICIOS_API_KEY', '')
REPORTE_SERVICIOS_API_KEY_HEADER = os.getenv('REPORTE_SERVICIOS_API_KEY_HEADER', 'X-GDS-API-KEY')
COMPROBACIONES_API_TOKEN = os.getenv('COMPROBACIONES_API_TOKEN', '').strip()
REPORTE_SERVICIOS_SKIP_NGROK_WARNING = os.getenv('REPORTE_SERVICIOS_SKIP_NGROK_WARNING', 'true').lower() == 'true'
REPORTE_SERVICIOS_TIMEOUT = int(os.getenv('REPORTE_SERVICIOS_TIMEOUT', '10'))

DEFAULT_AUTO_FIELD = 'core.models.UnsignedBigAutoField'

# Modelo de autenticación personalizado
AUTH_USER_MODEL = 'core.User'

# Rutas de autenticación del panel
LOGIN_URL = 'login'
CSRF_FAILURE_VIEW = 'core.views.auth_views.csrf_failure'
LOGIN_REDIRECT_URL = 'dashboard'
LOGOUT_REDIRECT_URL = 'login'

# Los formularios CRUD se abren dentro de la ventana emergente global usando iframe.
# Django bloquea iframes por defecto con DENY; SAMEORIGIN permite solo páginas del mismo sistema.
X_FRAME_OPTIONS = 'SAMEORIGIN'

# Seguridad de sesión del panel administrativo.
# Las sesiones nuevas no quedan persistentes: al cerrar el navegador se solicita login otra vez.
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_AGE = 60 * 60 * 8
SESSION_SAVE_EVERY_REQUEST = True

# Clave estable por instalación; nunca regenerarla mientras existan suscripciones.
WEBPUSH_PRIVATE_KEY_PATH = BASE_DIR / 'private' / 'webpush-private.pem'
WEBPUSH_SUBJECT = os.getenv('WEBPUSH_SUBJECT', 'mailto:facturas@gdsmx.com')



# Public static assets only. Run collectstatic after changing CSS, JS or images.
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}
WHITENOISE_USE_FINDERS = False
WHITENOISE_AUTOREFRESH = DEBUG
WHITENOISE_MAX_AGE = 300
