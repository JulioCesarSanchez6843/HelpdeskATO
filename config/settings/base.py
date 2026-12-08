import sys
from pathlib import Path
from decouple import config, Csv
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = config("SECRET_KEY", default="").strip()
if len(SECRET_KEY) < 32:
    raise ImproperlyConfigured("Define SECRET_KEY en el .env con al menos 32 caracteres")
DEBUG = config("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost,127.0.0.1", cast=Csv())
if not DEBUG and "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("ALLOWED_HOSTS no puede contener * con DEBUG apagado")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "apps.catalog",
    "apps.accounts",
    "apps.tickets",
    "apps.dashboard",
    "apps.actividad",
    "apps.manuales",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.accounts.middleware.CambioPasswordObligatorioMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.tickets.context_processors.notificaciones",
                "apps.catalog.context_processors.tema_sucursal",
                "apps.accounts.context_processors.preferencias",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config("DB_NAME", default="helpdesk_db"),
        "USER": config("DB_USER", default="postgres"),
        "PASSWORD": config("DB_PASSWORD", default=""),
        "HOST": config("DB_HOST", default="localhost"),
        "PORT": config("DB_PORT", default="5432"),
        "OPTIONS": {"connect_timeout": 10},
    }
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "cache_tabla",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

AUTH_USER_MODEL = "accounts.Usuario"

LANGUAGE_CODE = "es-mx"
TIME_ZONE = "America/Mexico_City"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"] if (BASE_DIR / "static").exists() else []
STATIC_ROOT = BASE_DIR / "staticfiles"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

MEDIA_URL = "media/"
MEDIA_ROOT = config("MEDIA_ROOT", default="") or str(BASE_DIR / "media")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "inicio"
COOKIES_SEGURAS = config("COOKIES_SEGURAS", default=False, cast=bool)
FORZAR_HTTPS = config("FORZAR_HTTPS", default=False, cast=bool)
if FORZAR_HTTPS and not COOKIES_SEGURAS:
    raise ImproperlyConfigured("FORZAR_HTTPS requiere COOKIES_SEGURAS=True")

SESSION_COOKIE_SECURE = COOKIES_SEGURAS
CSRF_COOKIE_SECURE = COOKIES_SEGURAS
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * config("SESION_HORAS", default=12, cast=int)

SECURE_SSL_REDIRECT = FORZAR_HTTPS
SECURE_HSTS_SECONDS = config("HSTS_SEGUNDOS", default=2592000 if FORZAR_HTTPS else 0, cast=int)
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
CSRF_TRUSTED_ORIGINS = config("CSRF_TRUSTED_ORIGINS", default="", cast=Csv())

EMAIL_HOST = config("EMAIL_HOST", default="smtp.gmail.com")
EMAIL_PORT = config("EMAIL_PORT", default=587, cast=int)
EMAIL_USE_TLS = config("EMAIL_USE_TLS", default=True, cast=bool)
EMAIL_USE_SSL = config("EMAIL_USE_SSL", default=False, cast=bool)
EMAIL_HOST_USER = config("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD", default="")
EMAIL_TIMEOUT = config("EMAIL_TIMEOUT", default=30, cast=int)

if EMAIL_HOST_USER and EMAIL_HOST_PASSWORD:
    _backend_por_defecto = "django.core.mail.backends.smtp.EmailBackend"
else:
    _backend_por_defecto = "django.core.mail.backends.console.EmailBackend"

EMAIL_BACKEND = config("EMAIL_BACKEND", default=_backend_por_defecto)

DEFAULT_FROM_EMAIL = config(
    "DEFAULT_FROM_EMAIL", default=EMAIL_HOST_USER or "Helpdesk <helpdesk@localhost>"
)

SITE_URL = config("SITE_URL", default="http://localhost:8000").rstrip("/")

CIERRE_TOKEN_MAX_AGE = 60 * 60 * 24 * config("CIERRE_TOKEN_DIAS", default=7, cast=int)
REABRIR_TICKET_DIAS = config("REABRIR_TICKET_DIAS", default=7, cast=int)
SLA_HORAS = {"CRITICA": 4, "ALTA": 8, "MEDIA": 24, "BAJA": 72}
SLA_AVISO_PORCENTAJE = config("SLA_AVISO_PORCENTAJE", default=75, cast=int)
ACCESO_TOKEN_HORAS = config("ACCESO_TOKEN_HORAS", default=24, cast=int)
ACCESO_TOKEN_HORAS_ADMIN = config("ACCESO_TOKEN_HORAS_ADMIN", default=12, cast=int)
ACCESO_TOKEN_MAX_AGE = 60 * 60 * ACCESO_TOKEN_HORAS

CLAVE_PASSWORDS = config("CLAVE_PASSWORDS", default="")

LOG_DIR = Path(config("LOG_DIR", default="") or BASE_DIR / "logs")
LOG_DIR.mkdir(parents=True, exist_ok=True)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {"format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
        "archivo": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(LOG_DIR / "helpdesk.log"),
            "maxBytes": 5 * 1024 * 1024,
            "backupCount": 5,
            "encoding": "utf-8",
            "formatter": "simple",
        },
        "seguridad": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(LOG_DIR / "seguridad.log"),
            "maxBytes": 5 * 1024 * 1024,
            "backupCount": 5,
            "encoding": "utf-8",
            "formatter": "simple",
        },
    },
    "loggers": {
        "apps": {
            "handlers": ["console", "archivo"],
            "level": config("LOG_NIVEL", default="INFO"),
        },
        "django": {"handlers": ["console", "archivo"], "level": "WARNING"},
        "django.security": {
            "handlers": ["console", "seguridad"],
            "level": "WARNING",
            "propagate": False,
        },
    },
}

ADJUNTOS_MAX_ARCHIVOS = 5
ADJUNTOS_MAX_MB = 10
CORREOS_EN_SEGUNDO_PLANO = config("CORREOS_EN_SEGUNDO_PLANO", default=True, cast=bool)
if "test" in sys.argv:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    CORREOS_EN_SEGUNDO_PLANO = False