from decouple import config
from django.core.exceptions import ImproperlyConfigured

from .base import *

if SECRET_KEY == "dev-key-cambia-en-produccion":
    raise ImproperlyConfigured("Define SECRET_KEY en el .env")

DEBUG = False

SESSION_COOKIE_SECURE = config("COOKIES_SEGURAS", default=False, cast=bool)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SECURE_SSL_REDIRECT = config("FORZAR_HTTPS", default=False, cast=bool)
SECURE_CONTENT_TYPE_NOSNIFF = True