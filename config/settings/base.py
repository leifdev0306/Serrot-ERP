"""
Configuración base de SERROT ERP.

Todas las configuraciones específicas (dev/prod) heredan de este módulo.
"""
from datetime import date
import os
from pathlib import Path
from decimal import Decimal

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / '.env')

# ----------------------------------------------------------------------------
# Seguridad
# ----------------------------------------------------------------------------
SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-insecure-key-change-me')
DEBUG = False
ALLOWED_HOSTS = [
    h.strip() for h in os.environ.get('ALLOWED_HOSTS', '').split(',') if h.strip()
]

# ----------------------------------------------------------------------------
# Aplicaciones
# ----------------------------------------------------------------------------
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',

    # Terceros
    'widget_tweaks',

    # Propias
    'core',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'core.middleware.LoginRequiredMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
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
                'core.context_processors.navbar_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

# ----------------------------------------------------------------------------
# Base de datos — default SQLite (dev). prod.py sobreescribe a PostgreSQL.
# ----------------------------------------------------------------------------
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# ----------------------------------------------------------------------------
# Password validation
# ----------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# ----------------------------------------------------------------------------
# Internacionalización
# ----------------------------------------------------------------------------
LANGUAGE_CODE = 'es-cu'
TIME_ZONE = 'America/Havana'
USE_I18N = True
USE_TZ = True

# ----------------------------------------------------------------------------
# Archivos estáticos y media
# ----------------------------------------------------------------------------
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ----------------------------------------------------------------------------
# Autenticación
# ----------------------------------------------------------------------------
LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/login/'

# ----------------------------------------------------------------------------
# Configuración de negocio (SERROT)
# ----------------------------------------------------------------------------
COMISION_SERVICIO_EUR = Decimal(os.environ.get('COMISION_SERVICIO_EUR', '250'))
DIAS_ANTES_ETA_VENCIMIENTO = int(os.environ.get('DIAS_ANTES_ETA_VENCIMIENTO', '3'))
ETA_MINIMA_CONTENEDORES = date(2026, 12, 14)

# ----------------------------------------------------------------------------
# Tracking y notificaciones
# ----------------------------------------------------------------------------
TRACKING = {
    'TERMINAL49_TOKEN': os.environ.get('TERMINAL49_API_TOKEN', '').strip(),
    'TERMINAL49_WEBHOOK_SECRET': os.environ.get('TERMINAL49_WEBHOOK_SECRET', '').strip(),
}
NOTIFICACION_ARRIBO_EMAILS = [
    email.strip()
    for email in os.environ.get('NOTIFICACION_ARRIBO_EMAILS', '').split(',')
    if email.strip()
]

EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = os.environ.get('EMAIL_HOST', '')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'True').strip().lower() in {
    '1', 'true', 'yes', 'on',
}
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'webmaster@localhost')

# Estados del contenedor (referencia, ver modelo)
ESTADOS_CONTENEDOR = [
    ('TRANSITO', 'En tránsito'),
    ('ARRIBADO', 'Arribado'),
    ('MANIFESTADO', 'Manifestado'),
    ('NACIONALIZADO', 'Nacionalizado'),
    ('CERRADO', 'Cerrado'),
    ('DETENIDO', 'Detenido'),
]

# Mensajes
from django.contrib.messages import constants as msg_constants  # noqa: E402
MESSAGE_TAGS = {
    msg_constants.DEBUG: 'secondary',
    msg_constants.INFO: 'info',
    msg_constants.SUCCESS: 'success',
    msg_constants.WARNING: 'warning',
    msg_constants.ERROR: 'danger',
}
