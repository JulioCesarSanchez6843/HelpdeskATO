import hmac
import shutil
from datetime import datetime
from pathlib import Path
from datetime import datetime

from decouple import config
from django.conf import settings
from django.contrib import messages
from django.core.management import call_command
from django.db import connections
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.decorators import superadmin_required
from apps.actividad.models import Evento

from . import respaldos
from .management.commands import respaldar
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

@superadmin_required
def lista_respaldos(request):
    opciones = respaldar.opciones_por_defecto()
    Path(opciones["destino"]).mkdir(parents=True, exist_ok=True)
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
            item = {
                "nombre": ruta.name,
                "fecha": fecha,
                "bytes": tamano,
                "tamano": _tamano(tamano),
                "tipos": [],
            }
            agrupados[ruta.name] = item
        item["tipos"].append({"texto": TIPOS[tipo], "color": COLORES[tipo]})
    items = list(agrupados.values())

    resumen = {tipo: {"cantidad": 0, "bytes": 0} for tipo in TIPOS}
    items = []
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
        items.append({
            "nombre": ruta.name,
            "fecha": fecha,
            "bytes": tamano,
            "tamano": _tamano(tamano),
            "tipo": tipo,
            "tipo_texto": TIPOS[tipo],
            "color": COLORES[tipo],
        })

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
    retenciones = {
        "diarios": f"conserva {opciones['diarios']} días",
        "semanales": f"conserva {opciones['semanales']} semanas",
        "mensuales": f"conserva {opciones['mensuales']} meses",
        "manuales": f"conserva los últimos {opciones['manuales']}",
    }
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
        "pestanas": pestanas,
        "ultimo": ultimo,
        "ultimo_ts": ultimo_ts,
        "ahora_ts": ahora_ts,
        "tarjetas": tarjetas,
        "hora": config("BACKUP_HORA", default="02:00"),
        "automatico": config("BACKUP_ACTIVO", default=True, cast=bool),
        "q": q,
        "desde": desde.isoformat() if desde else "",
        "hasta": hasta.isoformat() if hasta else "",
        "orden": orden,
        "tipo_sel": tipo_sel,
        "pestanas": pestanas,
        "espacio_total": _tamano(total_bytes),
        "espacio_libre": libre,
        "descarga_url": descarga_url,
        "panel_activo": panel_activo,
        "hay_filtros": bool(q or panel_activo or tipo_sel),
    })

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
    messages.success(
        request,
        f"Respaldo {final.name} subido y verificado (Manuales). Ya puedes restaurarlo desde la lista.",
    )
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
        pass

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