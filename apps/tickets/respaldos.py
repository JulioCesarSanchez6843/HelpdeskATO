import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

PREFIJO = "helpdesk"
PATRON = re.compile(rf"^{PREFIJO}_(\d{{4}})(\d{{2}})(\d{{2}})_(\d{{6}})\.zip$")
TIPOS = {
    "diarios": "Diario",
    "semanales": "Semanal",
    "mensuales": "Mensual",
    "manuales": "Manual",
}

MARCADOR = ".helpdesk_respaldos"
CARPETA_EN_DISCO = "respaldos"
ESPERA_DISCO = 3.0


class ErrorRespaldo(Exception):
    pass


def _ejecutable(nombre, ruta_config):
    if ruta_config:
        ruta = Path(ruta_config)
        if ruta.is_dir():
            for candidato in (nombre, nombre + ".exe"):
                if (ruta / candidato).exists():
                    return str(ruta / candidato)
        elif ruta.exists():
            return str(ruta)
    encontrado = shutil.which(nombre)
    if not encontrado:
        raise ErrorRespaldo(
            f"No encuentro '{nombre}'. Agrega la carpeta bin de PostgreSQL al PATH "
            "o pon PG_BIN en el .env."
        )
    return encontrado


def _sha256(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


def _entorno_pg(bd):
    entorno = os.environ.copy()
    entorno["PGPASSWORD"] = str(bd.get("PASSWORD") or "")
    return entorno


def _args_conexion(bd):
    return [
        "-h", str(bd.get("HOST") or "localhost"),
        "-p", str(bd.get("PORT") or "5432"),
        "-U", str(bd.get("USER") or "postgres"),
    ]


def _correr(comando, entorno):
    resultado = subprocess.run(comando, env=entorno, capture_output=True, text=True)
    if resultado.returncode != 0:
        raise ErrorRespaldo(
            f"Falló {Path(comando[0]).name} (código {resultado.returncode}): "
            f"{(resultado.stderr or resultado.stdout).strip()}"
        )
    return resultado


def crear_respaldo(bd, media_root, destino, pg_bin="", env_path=None, log=print, origen="manual", tipo="manuales"):
    destino = Path(destino) / tipo
    destino.mkdir(parents=True, exist_ok=True)
    media_root = Path(media_root)
    sello = datetime.now().strftime("%Y%m%d_%H%M%S")
    final = destino / f"{PREFIJO}_{sello}.zip"
    parcial = destino / f"{final.name}.parcial"

    pg_dump = _ejecutable("pg_dump", pg_bin)
    pg_restore = _ejecutable("pg_restore", pg_bin)
    entorno = _entorno_pg(bd)

    with tempfile.TemporaryDirectory(prefix="respaldo_") as tmp:
        dump = Path(tmp) / "base_de_datos.dump"
        log("Respaldando la base de datos...")
        _correr(
            [pg_dump, *_args_conexion(bd), "-Fc", "--no-owner", "-f", str(dump), bd["NAME"]],
            entorno,
        )
        _correr([pg_restore, "--list", str(dump)], entorno)

        manifiesto = {
            "creado": datetime.now().isoformat(timespec="seconds"),
            "base_de_datos": bd["NAME"],
            "origen": origen,
            "tipo": tipo,
            "dump_bytes": dump.stat().st_size,
            "dump_sha256": _sha256(dump),
            "archivos_media": 0,
            "media_bytes": 0,
        }

        log("Empaquetando archivos...")
        try:
            with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                z.write(dump, "base_de_datos.dump")
                if media_root.is_dir():
                    for archivo in sorted(media_root.rglob("*")):
                        if archivo.is_file():
                            z.write(archivo, "media/" + archivo.relative_to(media_root).as_posix())
                            manifiesto["archivos_media"] += 1
                            manifiesto["media_bytes"] += archivo.stat().st_size
                if env_path and Path(env_path).is_file():
                    z.write(env_path, "env_respaldo.txt")
                    manifiesto["incluye_env"] = True
                z.writestr("manifiesto.json", json.dumps(manifiesto, indent=2, ensure_ascii=False))

            with zipfile.ZipFile(parcial) as z:
                malo = z.testzip()
                if malo:
                    raise ErrorRespaldo(f"El zip quedó dañado en: {malo}")
            parcial.replace(final)
        finally:
            if parcial.exists():
                parcial.unlink()

    log(
        f"Respaldo listo: {final.name} ({final.stat().st_size / 1024 / 1024:.1f} MB, "
        f"{manifiesto['archivos_media']} archivos de media)"
    )
    return final


def listar(carpeta):
    carpeta = Path(carpeta)
    if not carpeta.is_dir():
        return []
    salida = []
    for archivo in carpeta.iterdir():
        m = PATRON.match(archivo.name)
        if m and archivo.is_file():
            fecha = datetime.strptime("".join(m.groups()), "%Y%m%d%H%M%S")
            salida.append((fecha, archivo))
    return sorted(salida, reverse=True)


def mover_legados(destino):
    destino = Path(destino)
    for _, ruta in listar(destino):
        origen = leer_origen(ruta)
        tipo = {"automatico": "diarios"}.get(origen, "manuales")
        carpeta = destino / tipo
        carpeta.mkdir(parents=True, exist_ok=True)
        nuevo = carpeta / ruta.name
        if not nuevo.exists():
            try:
                shutil.move(str(ruta), str(nuevo))
            except OSError:
                pass


def listar_todos(destino):
    destino = Path(destino)
    mover_legados(destino)
    salida = []
    for tipo in TIPOS:
        for fecha, ruta in listar(destino / tipo):
            salida.append((tipo, fecha, ruta))
    return sorted(salida, key=lambda x: x[1], reverse=True)


def tipo_pendiente(destino, ahora=None):
    ahora = ahora or datetime.now()
    hoy = ahora.date()
    destino = Path(destino)
    mover_legados(destino)
    mensuales = [f.date() for f, _ in listar(destino / "mensuales")]
    semanales = [f.date() for f, _ in listar(destino / "semanales")]
    diarios = [f.date() for f, _ in listar(destino / "diarios")]
    if any(d == hoy for d in mensuales + semanales + diarios):
        return None
    if not any((d.year, d.month) == (hoy.year, hoy.month) for d in mensuales):
        return "mensuales"
    lunes = hoy - timedelta(days=hoy.weekday())
    if not any(d >= lunes for d in mensuales + semanales):
        return "semanales"
    return "diarios"

def tipos_pendientes(destino, ahora=None):
    ahora = ahora or datetime.now()
    hoy = ahora.date()
    destino = Path(destino)
    mover_legados(destino)
    mensuales = [f.date() for f, _ in listar(destino / "mensuales")]
    semanales = [f.date() for f, _ in listar(destino / "semanales")]
    diarios = [f.date() for f, _ in listar(destino / "diarios")]
    pendientes = []
    if not any((d.year, d.month) == (hoy.year, hoy.month) for d in mensuales):
        pendientes.append("mensuales")
    lunes = hoy - timedelta(days=hoy.weekday())
    if not any(d >= lunes for d in semanales):
        pendientes.append("semanales")
    if not any(d == hoy for d in diarios):
        pendientes.append("diarios")
    return pendientes


def duplicar(archivo, destino, tipo):
    carpeta = Path(destino) / tipo
    carpeta.mkdir(parents=True, exist_ok=True)
    nuevo = carpeta / archivo.name
    if not nuevo.exists():
        temporal = carpeta / (archivo.name + ".parcial")
        shutil.copy2(archivo, temporal)
        temporal.replace(nuevo)
    return nuevo

def _restar_meses(fecha, meses):
    total = fecha.year * 12 + fecha.month - 1 - meses
    anio, mes = divmod(total, 12)
    return date(anio, mes + 1, min(fecha.day, 28))


def rotar(destino, diarios=7, semanales=4, mensuales=3, manuales=10, seguridad=3, log=print):
    destino = Path(destino)
    hoy = date.today()
    reglas = (
        ("diarios", hoy - timedelta(days=diarios)),
        ("semanales", hoy - timedelta(weeks=semanales)),
        ("mensuales", _restar_meses(hoy, mensuales)),
    )
    borrados = []
    for tipo, limite in reglas:
        carpeta = destino / tipo
        archivos = listar(carpeta)
        for fecha, ruta in archivos[1:]:
            if fecha.date() <= limite:
                ruta.unlink()
                borrados.append(ruta)
                log(f"Respaldo viejo eliminado: {tipo}/{ruta.name}")
    for tipo, maximo in (("manuales", manuales), ("seguridad", seguridad)):
        for _, ruta in listar(destino / tipo)[max(maximo, 1):]:
            ruta.unlink()
            borrados.append(ruta)
            log(f"Respaldo viejo eliminado: {tipo}/{ruta.name}")
    return borrados

def rotar_por_edad(destino, dias, log=print):
    destino = Path(destino)
    limite = date.today() - timedelta(days=dias)
    candidatos = []
    for tipo in (*TIPOS, "seguridad"):
        candidatos.extend(listar(destino / tipo))
    if not candidatos:
        return []
    conservar = max(candidatos, key=lambda c: c[0])[1].name
    borrados = []
    for fecha, ruta in candidatos:
        if ruta.name != conservar and fecha.date() < limite:
            ruta.unlink()
            borrados.append(ruta)
            log(f"Respaldo viejo eliminado: {ruta.parent.name}/{ruta.name}")
    return borrados

def leer_origen(ruta):
    try:
        with zipfile.ZipFile(ruta) as z:
            manifiesto = json.loads(z.read("manifiesto.json").decode("utf-8"))
        return manifiesto.get("origen", "desconocido")
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):
        return "desconocido"

def restaurar(archivo_zip, bd, media_root, pg_bin="", solo_bd=False, solo_media=False, log=print):
    pg_restore = _ejecutable("pg_restore", pg_bin)
    entorno = _entorno_pg(bd)
    with tempfile.TemporaryDirectory(prefix="restaurar_") as tmp:
        with zipfile.ZipFile(archivo_zip) as z:
            if z.testzip():
                raise ErrorRespaldo("El zip está dañado, prueba con otro respaldo.")
            z.extractall(tmp)
        tmp = Path(tmp)
        if not solo_media:
            log("Restaurando la base de datos...")
            _correr(
                [pg_restore, *_args_conexion(bd), "--clean", "--if-exists", "--no-owner",
                 "-d", bd["NAME"], str(tmp / "base_de_datos.dump")],
                entorno,
            )
        if not solo_bd and (tmp / "media").is_dir():
            log(f"Restaurando archivos en {media_root}...")
            shutil.copytree(tmp / "media", media_root, dirs_exist_ok=True)
    log("Restauración terminada.")

def validar_zip(ruta):
    try:
        with zipfile.ZipFile(ruta) as z:
            nombres = z.namelist()
            for nombre in nombres:
                partes = Path(nombre.replace("\\", "/")).parts
                if nombre.startswith(("/", "\\")) or ".." in partes or re.match(r"^[A-Za-z]:", nombre):
                    raise ErrorRespaldo("El zip contiene rutas no permitidas.")
            if "base_de_datos.dump" not in nombres or "manifiesto.json" not in nombres:
                raise ErrorRespaldo(
                    "No parece un respaldo de Helpdesk: faltan base_de_datos.dump o manifiesto.json."
                )
            if z.testzip():
                raise ErrorRespaldo("El zip está dañado, prueba con otro respaldo.")
            manifiesto = json.loads(z.read("manifiesto.json").decode("utf-8"))
            h = hashlib.sha256()
            with z.open("base_de_datos.dump") as f:
                for bloque in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(bloque)
    except zipfile.BadZipFile:
        raise ErrorRespaldo("El archivo no es un .zip válido.")
    except (ValueError, UnicodeDecodeError):
        raise ErrorRespaldo("El manifiesto del respaldo no se puede leer.")

    if h.hexdigest() != manifiesto.get("dump_sha256"):
        raise ErrorRespaldo(
            "La base de datos del respaldo no coincide con su huella: el archivo está alterado o dañado."
        )
    try:
        fecha = datetime.fromisoformat(manifiesto["creado"])
    except (KeyError, ValueError, TypeError):
        raise ErrorRespaldo("El manifiesto no trae una fecha de creación válida.")
    return manifiesto, fecha


def guardar_subido(archivo_subido, destino, max_bytes=None):
    raiz = Path(destino)
    destino = raiz / "manuales"
    destino.mkdir(parents=True, exist_ok=True)
    if max_bytes and archivo_subido.size > max_bytes:
        raise ErrorRespaldo(f"El archivo pesa más del máximo permitido ({max_bytes // 1024 // 1024} MB).")

    fd, temporal = tempfile.mkstemp(dir=destino, prefix="subida_", suffix=".parcial")
    temporal = Path(temporal)
    try:
        with os.fdopen(fd, "wb") as f:
            for bloque in archivo_subido.chunks():
                f.write(bloque)
        manifiesto, fecha = validar_zip(temporal)
        final = destino / f"{PREFIJO}_{fecha:%Y%m%d_%H%M%S}.zip"
        if any(r.name == final.name for _, _, r in listar_todos(raiz)):
            raise ErrorRespaldo(f"Ya existe en el servidor un respaldo con esa fecha ({final.name}).")
        temporal.replace(final)
        return final, manifiesto
    finally:
        if temporal.exists():
            temporal.unlink()


@contextmanager
def bloqueo_restauracion(destino):
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    candado = destino / ".restaurando"
    if candado.exists() and time.time() - candado.stat().st_mtime > 3600:
        candado.unlink()
    try:
        os.close(os.open(candado, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        raise ErrorRespaldo("Ya hay una restauración en curso. Espera a que termine.")
    try:
        yield
    finally:
        candado.unlink(missing_ok=True)

_en_revision = set()


def unidades_candidatas(tipos=(2, 3, 4)):
    if os.name != "nt":
        return []
    import ctypes

    kernel = ctypes.windll.kernel32
    mascara = kernel.GetLogicalDrives()
    unidades = []
    for posicion in range(26):
        if mascara & (1 << posicion):
            raiz = f"{chr(65 + posicion)}:\\"
            if kernel.GetDriveTypeW(raiz) in tipos:
                unidades.append(Path(raiz))
    return unidades


def _revisar_en_paralelo(raices, funcion, espera=ESPERA_DISCO):
    resultados = {}
    hilos = []

    def correr(raiz):
        try:
            resultados[raiz] = funcion(raiz)
        except Exception:
            pass
        finally:
            _en_revision.discard(raiz)

    for raiz in raices:
        if raiz in _en_revision:
            continue
        _en_revision.add(raiz)
        hilo = threading.Thread(target=correr, args=(raiz,), daemon=True)
        hilo.start()
        hilos.append(hilo)
    limite = time.monotonic() + espera
    for hilo in hilos:
        hilo.join(max(0.0, limite - time.monotonic()))
    return dict(resultados)

def buscar_disco(raices=None, espera=ESPERA_DISCO, id_esperado=""):
    raices = list(raices) if raices is not None else unidades_candidatas()
    resultados = _revisar_en_paralelo(raices, leer_marcador, espera)
    for raiz in raices:
        marcador = resultados.get(raiz)
        if marcador and (not id_esperado or str(marcador["id"]) == id_esperado):
            return Path(raiz)
    return None

def disco_conectado(copia="", raices=None, id_esperado=""):
    if copia:
        ruta = Path(copia)
        resultados = _revisar_en_paralelo([ruta], lambda r: r.is_dir())
        return ruta if resultados.get(ruta) else None
    return buscar_disco(raices, id_esperado=id_esperado)

def carpeta_en_disco(copia="", raices=None, id_esperado=""):
    raiz = disco_conectado(copia, raices, id_esperado)
    if raiz is None:
        return None
    return raiz if copia else raiz / CARPETA_EN_DISCO


def _esta_en_disco(ruta, carpeta, tipo):
    if not carpeta:
        return False
    en_disco = Path(carpeta) / tipo / ruta.name
    try:
        return en_disco.is_file() and en_disco.stat().st_size == ruta.stat().st_size
    except OSError:
        return False


def _faltantes(destino, carpeta):
    destino = Path(destino)
    for tipo in TIPOS:
        for fecha, ruta in listar(destino / tipo):
            if not _esta_en_disco(ruta, carpeta, tipo):
                yield tipo, fecha, ruta


def pendientes_a_disco(destino, carpeta):
    unicos = {}
    for _, fecha, ruta in _faltantes(destino, carpeta):
        unicos.setdefault(ruta.name, (fecha, ruta))
    return sorted(unicos.values(), key=lambda par: par[0])


def estado_disco(destino, copia="", ahora=None, raices=None, id_esperado=""):
    ahora = ahora or datetime.now()
    carpeta = carpeta_en_disco(copia, raices, id_esperado)
    pendientes = pendientes_a_disco(destino, carpeta)
    mas_viejo = pendientes[0][0] if pendientes else None
    return {
        "conectado": carpeta is not None,
        "carpeta": carpeta,
        "cantidad": len(pendientes),
        "mas_viejo": mas_viejo,
        "dias_mas_viejo": (ahora - mas_viejo).days if mas_viejo else 0,
    }

def leer_marcador(raiz):
    try:
        datos = json.loads((Path(raiz) / MARCADOR).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(datos, dict) and datos.get("id"):
        return datos
    return None


def crear_marcador(raiz, sobrescribir=False):
    raiz = Path(raiz)
    if not raiz.is_dir():
        raise ErrorRespaldo(f"No existe la unidad o carpeta {raiz}.")
    existente = leer_marcador(raiz)
    if (raiz / MARCADOR).exists() and not sobrescribir:
        identificador = existente["id"] if existente else "ilegible"
        raise ErrorRespaldo(
            f"{raiz} ya tiene un marcador (id {identificador}). "
            "Usa --sobrescribir si de verdad quieres reemplazarlo."
        )
    datos = {
        "id": str(uuid.uuid4()),
        "preparado_en": datetime.now().isoformat(timespec="seconds"),
    }
    (raiz / MARCADOR).write_text(json.dumps(datos, indent=2), encoding="utf-8")
    for tipo in TIPOS:
        (raiz / CARPETA_EN_DISCO / tipo).mkdir(parents=True, exist_ok=True)
    return datos

def _responde(carpeta):
    try:
        return Path(carpeta).is_dir()
    except OSError:
        return False


def _copiar_verificado(origen, final):
    final.parent.mkdir(parents=True, exist_ok=True)
    parcial = final.with_name(final.name + ".parcial")
    huella = hashlib.sha256()
    try:
        with open(origen, "rb") as entrada, open(parcial, "wb") as salida:
            for bloque in iter(lambda: entrada.read(1024 * 1024), b""):
                huella.update(bloque)
                salida.write(bloque)
            salida.flush()
            os.fsync(salida.fileno())
        if _sha256(parcial) != huella.hexdigest():
            raise ErrorRespaldo(f"La copia de {origen.name} no coincide con el original.")
        parcial.replace(final)
    finally:
        try:
            parcial.unlink(missing_ok=True)
        except OSError:
            pass


def pasar_a_disco(destino, carpeta, dias_servidor, log=print, ahora=None):
    ahora = ahora or datetime.now()
    resultado = {"copiados": 0, "borrados": 0, "errores": [], "completo": False}
    if carpeta is None:
        resultado["errores"].append("El disco no está conectado.")
        return resultado
    destino = Path(destino)
    carpeta = Path(carpeta)

    for tipo, _, ruta in list(_faltantes(destino, carpeta)):
        try:
            _copiar_verificado(ruta, carpeta / tipo / ruta.name)
            resultado["copiados"] += 1
            log(f"Copiado al disco: {tipo}/{ruta.name}")
        except (OSError, ErrorRespaldo) as error:
            resultado["errores"].append(f"{tipo}/{ruta.name}: {error}")
            if not _responde(carpeta):
                resultado["errores"].append("El disco dejó de responder.")
                break
    if resultado["errores"]:
        return resultado

    candidatos = []
    for tipo in TIPOS:
        candidatos.extend((tipo, fecha, ruta) for fecha, ruta in listar(destino / tipo))
    if candidatos:
        conservar = max(candidatos, key=lambda c: c[1])[2].name
        limite = ahora.date() - timedelta(days=dias_servidor)
        for tipo, fecha, ruta in candidatos:
            if ruta.name == conservar or fecha.date() >= limite:
                continue
            en_disco = carpeta / tipo / ruta.name
            try:
                if not en_disco.is_file() or _sha256(en_disco) != _sha256(ruta):
                    resultado["errores"].append(
                        f"{tipo}/{ruta.name}: no se borró del servidor porque la copia del disco no coincide."
                    )
                    continue
                ruta.unlink()
                resultado["borrados"] += 1
                log(f"Borrado del servidor (ya verificado en el disco): {tipo}/{ruta.name}")
            except OSError as error:
                resultado["errores"].append(f"{tipo}/{ruta.name}: {error}")

    resultado["completo"] = not resultado["errores"]
    return resultado

def direcciones_locales():
    direcciones = {"127.0.0.1", "::1"}
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            direcciones.add(str(info[4][0]).split("%")[0])
    except OSError:
        pass
    return direcciones


def es_peticion_local(request):
    origen = request.META.get("REMOTE_ADDR", "").removeprefix("::ffff:")
    return origen in direcciones_locales()


def _nombre_volumen(raiz):
    if os.name != "nt":
        return ""
    import ctypes

    nombre = ctypes.create_unicode_buffer(261)
    correcto = ctypes.windll.kernel32.GetVolumeInformationW(
        str(raiz), nombre, len(nombre), None, None, None, None, 0
    )
    return nombre.value if correcto else ""


def detalle_disco(carpeta):
    carpeta = Path(carpeta)
    raiz = carpeta.anchor or str(carpeta)
    try:
        uso = shutil.disk_usage(raiz)
    except OSError:
        return None
    nombres = set()
    fechas = []
    bytes_respaldos = 0
    for tipo in TIPOS:
        for fecha, ruta in listar(carpeta / tipo):
            nombres.add(ruta.name)
            fechas.append(fecha)
            try:
                bytes_respaldos += ruta.stat().st_size
            except OSError:
                pass
    marcador = leer_marcador(raiz) or {}
    try:
        preparado = datetime.fromisoformat(marcador["preparado_en"])
    except (KeyError, TypeError, ValueError):
        preparado = None
    return {
        "unidad": raiz,
        "volumen": _nombre_volumen(raiz),
        "total": uso.total,
        "usado": uso.used,
        "libre": uso.free,
        "porcentaje": round(uso.used * 100 / uso.total) if uso.total else 0,
        "respaldos": len(nombres),
        "bytes_respaldos": bytes_respaldos,
        "desde": min(fechas) if fechas else None,
        "ultimo": max(fechas) if fechas else None,
        "id": str(marcador.get("id", "")),
        "preparado_en": preparado,
    }


def unidades_preparables():
    sistema = os.environ.get("SystemDrive", "C:").upper().rstrip("\\")
    salida = []
    for raiz in unidades_candidatas(tipos=(2, 3)):
        if str(raiz).upper().rstrip("\\") == sistema:
            continue
        try:
            uso = shutil.disk_usage(raiz)
        except OSError:
            continue
        marcador = leer_marcador(raiz) or {}
        salida.append({
            "raiz": str(raiz),
            "volumen": _nombre_volumen(raiz),
            "total": uso.total,
            "libre": uso.free,
            "marcado": bool(marcador),
            "id": str(marcador.get("id", "")),
        })
    return salida