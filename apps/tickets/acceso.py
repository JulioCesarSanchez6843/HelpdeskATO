import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from .models import TokenAcceso

ACCESO = TokenAcceso.Tipo.ACCESO
EN_PROCESO = TokenAcceso.Tipo.EN_PROCESO


def _huella(token):
    return hashlib.sha256(token.encode()).hexdigest()


def crear_token(usuario, ticket, tipo):
    horas = (
        settings.ACCESO_TOKEN_HORAS_ADMIN
        if usuario.es_admin
        else settings.ACCESO_TOKEN_HORAS
    )
    token = secrets.token_urlsafe(32)
    TokenAcceso.objects.create(
        huella=_huella(token),
        tipo=tipo,
        usuario=usuario,
        ticket=ticket,
        vence_en=timezone.now() + timedelta(hours=horas),
    )
    return token


def consultar(token, tipo):
    return (
        TokenAcceso.objects.select_related("usuario", "ticket")
        .filter(
            huella=_huella(token),
            tipo=tipo,
            usado_en__isnull=True,
            vence_en__gt=timezone.now(),
            usuario__activo=True,
        )
        .first()
    )


def consumir(token, tipo):
    ahora = timezone.now()
    return (
        TokenAcceso.objects.filter(
            huella=_huella(token),
            tipo=tipo,
            usado_en__isnull=True,
            vence_en__gt=ahora,
        ).update(usado_en=ahora)
        == 1
    )

def limpiar():
    limite = timezone.now() - timedelta(days=7)
    return TokenAcceso.objects.filter(vence_en__lt=limite).delete()[0]

def url_con_acceso(usuario, ticket):
    token = crear_token(usuario, ticket, ACCESO)
    return settings.SITE_URL + reverse("acceso_directo", args=[token])
