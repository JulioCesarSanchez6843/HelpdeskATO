import hmac
import logging
import shutil
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path

from decouple import config
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import connections
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.timesince import timesince
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.decorators import maestro_required, superadmin_required
from apps.actividad.models import Evento
from apps.actividad.registro import registrar as registrar_evento

from . import respaldos
from .forms import ConfiguracionRespaldosForm
from .management.commands import respaldar
from .models import ConfiguracionSistema

logger = logging.getLogger(__name__)

TIPOS = respaldos.TIPOS
NOMBRES = {
    "diarios": "Diarios",
    "semanales": "Semanales",
    "mensuales": "Mensuales",
    "manuales": "Manuales",
}
COLORES = {
    "diarios": "bg-success",
    "semanales": "bg-info text-dark",
    "mensuales": "bg-primary",
    "manuales": "bg-secondary",
}


def _tamano(cantidad):
    if cantidad >= 1024 ** 3:
        return f"{cantidad / 1024 ** 3:.2f} GB"
    return f"{cantidad / 1024 ** 2:.1f} MB"


def _volver(request):
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"url": reverse("lista_respaldos")})
    return redirect("lista_respaldos")


def _carpeta():
    return respaldar.opciones_por_defecto()["destino"]


def _buscar(nombre):
    for _, _, ruta in respaldos.listar_todos(_carpeta()):
        if ruta.name == nombre:
            return ruta
    raise Http404

def _fecha(texto):
    try:
        return datetime.strptime(texto, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None

def _token_valido(request):
    esperado = config("BACKUP_TOKEN", default="")
    if not esperado:
        return False
    enviado = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    return hmac.compare_digest(enviado, esperado)

def solo_equipo_local(vista):
    @wraps(vista)
    def envuelta(request, *args, **kwargs):
        if not respaldos.es_peticion_local(request):
            raise PermissionDenied
        return vista(request, *args, **kwargs)

    return envuelta

def _estado_automatico(configuracion, ahora=None):
    ahora = ahora or timezone.now()
    ultimo = configuracion.ultimo_respaldo_en
    fallo = configuracion.ultimo_fallo_respaldo_en
    hora = configuracion.hora_respaldo.strftime("%H:%M")

    if not configuracion.respaldo_automatico_activo:
        return {
            "variante": "inactivo",
            "punto": "inactivo",
            "icono": "bi-pause-circle-fill",
            "titulo": "Respaldo automático desactivado",
            "detalle": "No se están creando respaldos solos. Actívalo en la configuración para que se creen cada día.",
        }
    if fallo and (not ultimo or fallo > ultimo):
        return {
            "variante": "error",
            "punto": "mal",
            "icono": "bi-x-octagon-fill",
            "titulo": "Falló el último respaldo automático",
            "detalle": "El sistema lo reintenta cada hora. Revisa el detalle del error en esta misma pestaña.",
        }
    if not ultimo:
        return {
            "variante": "atencion",
            "punto": "aviso",
            "icono": "bi-hourglass-split",
            "titulo": "Activado, esperando el primer respaldo",
            "detalle": f"Se creará a partir de las {hora}. Si esa hora ya pasó, revisa que ejecutar_tareas esté corriendo en el servidor.",
        }
    if ahora - ultimo > timedelta(hours=26):
        return {
            "variante": "atencion",
            "punto": "aviso",
            "icono": "bi-exclamation-triangle-fill",
            "titulo": "Activado, pero no se está ejecutando",
            "detalle": f"El último respaldo automático fue hace {timesince(ultimo, ahora)}. Revisa que ejecutar_tareas esté corriendo en el servidor.",
        }
    return {
        "variante": "ok",
        "punto": "ok",
        "icono": "bi-check-lg",
        "titulo": "Funcionando",
        "detalle": f"Se crea cada día a partir de las {hora}. El último respaldo automático fue hace {timesince(ultimo, ahora)}.",
    }

@superadmin_required
def lista_respaldos(request):
    opciones = respaldar.opciones_por_defecto()
    configuracion = ConfiguracionSistema.actual()
    Path(opciones["destino"]).mkdir(parents=True, exist_ok=True)
    disco = respaldos.estado_disco(
        opciones["destino"], opciones["copia"], id_esperado=configuracion.disco_id
    )

    detalle_disco = None
    if disco["conectado"]:
        detalle_disco = respaldos.detalle_disco(disco["carpeta"])
        if detalle_disco:
            for clave in ("total", "usado", "libre", "bytes_respaldos"):
                detalle_disco[clave] = _tamano(detalle_disco[clave])
    puede_preparar = request.user.es_maestro and respaldos.es_peticion_local(request)
    unidades_preparables = respaldos.unidades_preparables() if puede_preparar else []
    for unidad in unidades_preparables:
        unidad["total"] = _tamano(unidad["total"])
        unidad["libre"] = _tamano(unidad["libre"])
    q = request.GET.get("q", "").strip()
    desde = _fecha(request.GET.get("desde"))
    hasta = _fecha(request.GET.get("hasta"))
    if not desde:
        hasta = None
    if desde and hasta and desde > hasta:
        desde, hasta = hasta, desde
    fin = hasta or desde

    tipo_sel = request.GET.get("tipo", "")
    if tipo_sel not in TIPOS:
        tipo_sel = ""

    ordenes = {
        "nuevos": (lambda i: i["fecha"], True),
        "antiguos": (lambda i: i["fecha"], False),
        "grandes": (lambda i: i["bytes"], True),
        "chicos": (lambda i: i["bytes"], False),
    }
    orden = request.GET.get("orden", "nuevos")
    if orden not in ordenes:
        orden = "nuevos"

    todos = respaldos.listar_todos(opciones["destino"])
    distintos = {ruta.name for _, _, ruta in todos}

    resumen = {tipo: {"cantidad": 0, "bytes": 0} for tipo in TIPOS}
    agrupados = {}
    for tipo, fecha, ruta in todos:
        tamano = ruta.stat().st_size
        resumen[tipo]["cantidad"] += 1
        resumen[tipo]["bytes"] += tamano
        if tipo_sel and tipo != tipo_sel:
            continue
        if desde and not (desde <= fecha.date() <= fin):
            continue
        if q and q.lower() not in ruta.name.lower():
            continue
        item = agrupados.get(ruta.name)
        if item is None:
            item = agrupados[ruta.name] = {
                "nombre": ruta.name,
                "fecha": fecha,
                "bytes": tamano,
                "tamano": _tamano(tamano),
                "tipos": [],
            }
        item["tipos"].append({"texto": TIPOS[tipo], "color": COLORES[tipo]})
    items = list(agrupados.values())

    clave, inverso = ordenes[orden]
    items.sort(key=clave, reverse=inverso)

    total_bytes = sum(r["bytes"] for r in resumen.values())
    pestanas = [{"clave": "", "texto": "Todos", "cantidad": len(distintos), "tamano": _tamano(total_bytes)}]
    for tipo in TIPOS:
        pestanas.append({
            "clave": tipo,
            "texto": NOMBRES[tipo],
            "cantidad": resumen[tipo]["cantidad"],
            "tamano": _tamano(resumen[tipo]["bytes"]),
        })

    ultimo = todos[0][1] if todos else None
    ultimo_ts = int(ultimo.timestamp() * 1000) if ultimo else 0
    ahora_ts = int(datetime.now().timestamp() * 1000)
    retencion = f"se elimina a los {opciones['dias_servidor']} días"
    retenciones = {tipo: retencion for tipo in TIPOS}
    tarjetas = [
        {
            "clave": tipo,
            "texto": NOMBRES[tipo],
            "cantidad": resumen[tipo]["cantidad"],
            "tamano": _tamano(resumen[tipo]["bytes"]),
            "color": COLORES[tipo],
            "retencion": retenciones[tipo],
        }
        for tipo in ("diarios", "semanales", "mensuales", "manuales")
    ]

    try:
        libre = _tamano(shutil.disk_usage(opciones["destino"]).free)
    except OSError:
        libre = "no disponible"

    subido = request.session.pop("respaldo_subido", "")
    subido_restaurar_url = reverse("restaurar_respaldo", args=[subido]) if subido else ""

    descarga = request.session.pop("descargar_respaldo", "")
    descarga_url = reverse("descargar_respaldo", args=[descarga]) if descarga else ""

    panel_activo = bool(desde or orden != "nuevos")
    return render(request, "tickets/respaldos.html", {
        "respaldos": items,
        "total": len(distintos),
        "carpeta": opciones["destino"],
        "copia": opciones["copia"],
        "diarios": opciones["diarios"],
        "semanales": opciones["semanales"],
        "mensuales": opciones["mensuales"],
        "manuales": opciones["manuales"],
        "dias_servidor": opciones["dias_servidor"],
        "dias_copia": opciones["dias_copia"],
        "ultimo": ultimo,
        "ultimo_ts": ultimo_ts,
        "ahora_ts": ahora_ts,
        "tarjetas": tarjetas,
        "hora": configuracion.hora_respaldo.strftime("%H:%M"),
        "automatico": configuracion.respaldo_automatico_activo,
        "configuracion": configuracion,
        "estado_auto": _estado_automatico(configuracion),
        "form_automatizacion": ConfiguracionRespaldosForm(instance=configuracion),
        "disco": disco,
        "detalle_disco": detalle_disco,
        "puede_preparar": puede_preparar,
        "unidades_preparables": unidades_preparables,
        "q": q,
        "desde": desde.isoformat() if desde else "",
        "hasta": hasta.isoformat() if hasta else "",
        "orden": orden,
        "tipo_sel": tipo_sel,
        "pestanas": pestanas,
        "espacio_total": _tamano(total_bytes),
        "espacio_libre": libre,
        "subido": subido,
        "subido_restaurar_url": subido_restaurar_url,
        "panel_activo": panel_activo,
        "hay_filtros": bool(q or panel_activo or tipo_sel),
    })

def _detalle_automatizacion(configuracion):
    automatico = "activado" if configuracion.respaldo_automatico_activo else "desactivado"
    disco = "activado" if configuracion.pasar_a_disco_activo else "desactivado"
    return (
        f"Respaldo automático {automatico} a las {configuracion.hora_respaldo:%H:%M}, "
        f"{configuracion.dias_servidor} días en el servidor. Pasar al disco {disco}."
    )


@superadmin_required
@require_POST
def guardar_automatizacion(request):
    form = ConfiguracionRespaldosForm(
        request.POST, instance=ConfiguracionSistema.actual()
    )
    if not form.is_valid():
        for errores in form.errors.values():
            for error in errores:
                messages.error(request, error)
        return redirect("lista_respaldos")
    if not form.has_changed():
        messages.info(request, "No hubo cambios en la automatización.")
        return redirect("lista_respaldos")
    guardada = form.save(commit=False)
    guardada.actualizado_en = timezone.now()
    guardada.actualizado_por = request.user
    guardada.save(update_fields=[
        "respaldo_automatico_activo", "hora_respaldo", "dias_servidor",
        "pasar_a_disco_activo", "actualizado_en", "actualizado_por",
    ])
    registrar_evento(
        Evento.Tipo.CONFIG_CAMBIADA,
        request.user,
        detalle=_detalle_automatizacion(guardada),
    )
    messages.success(request, "Automatización de respaldos guardada.")
    return redirect("lista_respaldos")

@maestro_required
@solo_equipo_local
@require_POST
def preparar_disco(request):
    raiz = request.POST.get("unidad", "")
    unidades = {u["raiz"]: u for u in respaldos.unidades_preparables()}
    unidad = unidades.get(raiz)
    if unidad is None:
        messages.error(request, "Elige una unidad de la lista.")
        return redirect("lista_respaldos")
    try:
        if unidad["marcado"]:
            identificador = unidad["id"]
            accion = "registrado"
        else:
            identificador = respaldos.crear_marcador(Path(raiz))["id"]
            accion = "preparado y registrado"
    except (respaldos.ErrorRespaldo, OSError) as error:
        messages.error(request, f"No se pudo preparar el disco: {error}")
        return redirect("lista_respaldos")
    ConfiguracionSistema.actual()
    ConfiguracionSistema.objects.filter(pk=1).update(disco_id=identificador)
    registrar_evento(
        Evento.Tipo.CONFIG_CAMBIADA,
        request.user,
        detalle=(
            f"Disco de respaldos {accion}: unidad {raiz}, "
            f"volumen '{unidad['volumen']}', id {identificador[:8]}."
        ),
    )
    messages.success(request, f"Disco {raiz} {accion} como disco de respaldos.")
    return redirect("lista_respaldos")

@superadmin_required
@require_POST
def crear_respaldo(request):
    try:
        archivo, avisos = respaldar.ejecutar(
            **respaldar.opciones_por_defecto(), tipo="manuales", log=lambda mensaje: None
        )
    except (respaldos.ErrorRespaldo, OSError) as error:
        messages.error(request, f"No se pudo crear el respaldo: {error}")
        return redirect("lista_respaldos")
    if request.POST.get("accion") == "descargar":
        request.session["descargar_respaldo"] = archivo.name
        messages.success(request, f"Respaldo {archivo.name} creado. La descarga empieza en unos segundos.")
    else:
        messages.success(request, f"Respaldo {archivo.name} creado y guardado en el servidor (Manuales).")
    for aviso in avisos:
        messages.warning(request, aviso)
    return redirect("lista_respaldos")

@superadmin_required
@require_POST
def subir_respaldo(request):
    archivo = request.FILES.get("archivo")
    if not archivo:
        messages.error(request, "Elige un archivo .zip de respaldo.")
        return _volver(request)
    limite_mb = config("BACKUP_MAX_SUBIDA_MB", default=10240, cast=int)
    try:
        final, manifiesto = respaldos.guardar_subido(
            archivo, _carpeta(), max_bytes=limite_mb * 1024 * 1024
        )
    except (respaldos.ErrorRespaldo, OSError) as error:
        messages.error(request, f"No se pudo subir el respaldo: {error}")
        return _volver(request)
    messages.success(request, f"Respaldo {final.name} subido y verificado (Manuales).")
    request.session["respaldo_subido"] = final.name
    return _volver(request)

@superadmin_required
@require_POST
def restaurar_respaldo(request, nombre):
    if request.POST.get("confirmacion", "").strip() != "RESTAURAR":
        messages.error(request, "Para restaurar tienes que escribir RESTAURAR en la confirmación.")
        return redirect("lista_respaldos")

    ruta = _buscar(nombre)
    opciones = respaldar.opciones_por_defecto()
    bd = settings.DATABASES["default"]
    actor_nombre = request.user.nombre

    try:
        respaldos.validar_zip(ruta)
        with respaldos.bloqueo_restauracion(opciones["destino"]):
            respaldos.restaurar(
                ruta, bd, settings.MEDIA_ROOT,
                pg_bin=opciones["pg_bin"], log=lambda mensaje: None,
            )
    except respaldos.ErrorRespaldo as error:
        messages.error(request, f"No se pudo restaurar: {error}")
        return redirect("lista_respaldos")

    connections.close_all()
    avisos = []
    try:
        call_command("migrate", interactive=False, verbosity=0)
    except Exception as error:
        avisos.append(
            f"La base se restauró, pero no se pudieron aplicar migraciones pendientes: {error}. "
            "Corre 'python manage.py migrate' en el servidor."
        )
    try:
        Evento.objects.create(
            tipo=Evento.Tipo.CONFIG_CAMBIADA,
            actor=None,
            actor_nombre=actor_nombre,
            detalle=f"Se restauró el respaldo {ruta.name}.",
        )
    except Exception:
        logger.exception("No se pudo registrar el evento de restauración.")

    messages.success(
        request,
        f"Respaldo {ruta.name} restaurado. Inicia sesión de nuevo con un usuario de ese respaldo.",
    )
    for aviso in avisos:
        messages.warning(request, aviso)
    return redirect("login")

@superadmin_required
def descargar_respaldo(request, nombre):
    ruta = _buscar(nombre)
    return FileResponse(open(ruta, "rb"), as_attachment=True, filename=ruta.name)


@require_GET
def api_lista(request):
    if not _token_valido(request):
        raise Http404
    items = [
        {"nombre": ruta.name, "tipo": tipo, "bytes": ruta.stat().st_size, "fecha": fecha.isoformat()}
        for tipo, fecha, ruta in respaldos.listar_todos(_carpeta())
    ]
    return JsonResponse({"respaldos": items})


@require_GET
def api_descargar(request, nombre):
    if not _token_valido(request):
        raise Http404
    ruta = _buscar(nombre)
    return FileResponse(open(ruta, "rb"), as_attachment=True, filename=ruta.name)