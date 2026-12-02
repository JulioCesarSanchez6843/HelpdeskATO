"""Configuración para desarrollo local (tu máquina)."""
import sys

from decouple import config

from .base import *

DEBUG = config("DEBUG", default=True, cast=bool)

INSTALLED_APPS += [
    "django.contrib.admindocs",
]

AUTH_PASSWORD_VALIDATORS = []

if "test" in sys.argv:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    CORREOS_EN_SEGUNDO_PLANO = False