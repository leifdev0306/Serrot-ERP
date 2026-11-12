"""Configuración de desarrollo — SQLite, DEBUG=True."""
from .base import *  # noqa

DEBUG = True
ALLOWED_HOSTS = ['*']

# Base de datos SQLite (ya viene de base.py)

# Email a consola
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# Logging básico
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'root': {'handlers': ['console'], 'level': 'INFO'},
}
