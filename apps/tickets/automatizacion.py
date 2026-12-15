from datetime import timedelta

from decouple import config
from django.utils import timezone

from apps.accounts.models import Usuario

from . import emails, respaldos
from .management.commands import respaldar
from .models import ConfiguracionSistema

DIAS_AVISO_DISCO = 7
ESPERA_REINTENTO = timedelta(hours=1)

def _local(ahora=None):
    return ahora or timezone.localtime()


def _naive(ahora):
    return ahora.replace(tzinfo=None)


def _actualizar(**campos):
    ConfiguracionSistema.actual()
    ConfiguracionSistema.objects.filter(pk=1).update(**campos)


def _superadmins():
    return list(
        Usuario.objects.filter(
            activo=True,
            rol=Usuario.Rol.SUPERADMIN,
            is_superuser=False,
        )
    )


def _enviar_aviso(asunto, plantilla, contexto):
    mensajes = emails.construir(
        _superadmins(),
        asunto,
        plantilla,
        contexto,
        contexto_usuario=lambda destinatario: {"destinatario": destinatario},
    )
    emails.enviar_tras_commit(mensajes)
    return len(mensajes)


def avisar_error(detalle, ahora=None):
    ahora = _local(ahora)
    configuracion = ConfiguracionSistema.actual()
    if configuracion.aviso_error_enviado_en == ahora.date():
        return False
    enviados = _enviar_aviso(
        "Helpdesk: falló el respaldo automático",
        "respaldo_error",
        {"detalle": detalle, "fecha": ahora},
    )
    if enviados:
        _actualizar(aviso_error_enviado_en=ahora.date())
    return bool(enviados)


def registrar_error(detalle, avisar=False, ahora=None):
    ahora = _local(ahora)
    _actualizar(ultimo_error=detalle[:1000], ultimo_error_en=ahora)
    if avisar:
        avisar_error(detalle, ahora)


def ciclo_respaldo(log=print, ahora=None):
    configuracion = ConfiguracionSistema.actual()
    if not configuracion.respaldo_automatico_activo:
        return None
    ahora = _local(ahora)
    if ahora.time() < configuracion.hora_respaldo:
        return None
    fallo = configuracion.ultimo_fallo_respaldo_en
    if fallo and timedelta(0) <= ahora - fallo < ESPERA_REINTENTO:
        return None
    opciones = respaldar.opciones_por_defecto()
    tipos = respaldos.tipos_pendientes(opciones["destino"], _naive(ahora))
    if not tipos:
        return None
    try:
        archivo, _ = respaldar.ejecutar(
            **opciones,
            incluir_env=config("BACKUP_INCLUIR_ENV", default=False, cast=bool),
            origen="automatico",
            tipo=tipos[0],
            extras=tuple(tipos[1:]),
            log=log,
        )
    except Exception as error:
        detalle = f"Falló el respaldo automático: {error}"
        log(detalle)
        _actualizar(ultimo_fallo_respaldo_en=ahora)
        registrar_error(detalle, avisar=True, ahora=ahora)
        return None
    _actualizar(ultimo_respaldo_en=ahora)
    return archivo


def _pase_hecho_hoy(configuracion, ahora):
    hecho = configuracion.ultimo_pase_a_disco_en
    return bool(hecho) and timezone.localtime(hecho).date() == ahora.date()


def ciclo_disco(log=print, ahora=None, raices=None, forzar=False):
    configuracion = ConfiguracionSistema.actual()
    if not configuracion.pasar_a_disco_activo:
        return None
    ahora = _local(ahora)
    if not forzar and _pase_hecho_hoy(configuracion, ahora):
        return None
    opciones = respaldar.opciones_por_defecto()
    carpeta = respaldos.carpeta_en_disco(opciones["copia"], raices, configuracion.disco_id)
    if carpeta is None:
        return None
    _actualizar(disco_visto_en=ahora)
    resultado = respaldos.pasar_a_disco(
        opciones["destino"],
        carpeta,
        configuracion.dias_servidor,
        log=log,
        ahora=_naive(ahora),
    )
    if resultado["completo"]:
        _actualizar(ultimo_pase_a_disco_en=ahora)
    else:
        detalle = "Pase al disco incompleto: " + " | ".join(resultado["errores"][:3])
        log(detalle)
        registrar_error(detalle, ahora=ahora)
    return resultado


def ciclo_avisos(log=print, ahora=None, raices=None):
    configuracion = ConfiguracionSistema.actual()
    if not configuracion.pasar_a_disco_activo:
        return False
    ahora = _local(ahora)
    if configuracion.aviso_disco_enviado_en == ahora.date():
        return False
    opciones = respaldar.opciones_por_defecto()
    estado = respaldos.estado_disco(
        opciones["destino"], opciones["copia"], _naive(ahora), raices, configuracion.disco_id
    )
    if estado["conectado"] or not estado["cantidad"]:
        return False
    if configuracion.disco_visto_en:
        referencia = timezone.localtime(configuracion.disco_visto_en)
    else:
        referencia = timezone.make_aware(estado["mas_viejo"])
    dias = (ahora - referencia).days
    if dias <= DIAS_AVISO_DISCO:
        return False
    enviados = _enviar_aviso(
        f"Helpdesk: el disco de respaldos lleva {dias} días sin conectarse",
        "disco_pendiente",
        {
            "dias": dias,
            "cantidad": estado["cantidad"],
            "dias_mas_viejo": estado["dias_mas_viejo"],
        },
    )
    if enviados:
        _actualizar(aviso_disco_enviado_en=ahora.date())
        log(f"Aviso de disco desconectado enviado a {enviados} super admin(s).")
    return bool(enviados)