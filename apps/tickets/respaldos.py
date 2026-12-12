import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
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

def sincronizar_copia(destino, copia, dias, log=print):
    destino = Path(destino)
    copia = Path(copia)
    limite = date.today() - timedelta(days=dias)
    for tipo in ("diarios", "semanales", "mensuales"):
        for fecha, ruta in listar(destino / tipo):
            if fecha.date() < limite:
                continue
            carpeta = copia / tipo
            carpeta.mkdir(parents=True, exist_ok=True)
            nuevo = carpeta / ruta.name
            if nuevo.exists():
                continue
            temporal = carpeta / (ruta.name + ".parcial")
            shutil.copy2(ruta, temporal)
            temporal.replace(nuevo)
            log(f"Copia pendiente guardada: {tipo}/{ruta.name}")

def leer_origen(ruta):
    try:
        with zipfile.ZipFile(ruta) as z:
            manifiesto = json.loads(z.read("manifiesto.json").decode("utf-8"))
        return manifiesto.get("origen", "desconocido")
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):
        return "desconocido"

def copiar_a_carpeta(archivo, carpeta, tipo, log=print):
    carpeta = Path(carpeta)
    sub = carpeta / tipo
    sub.mkdir(parents=True, exist_ok=True)
    temporal = sub / (archivo.name + ".parcial")
    shutil.copy2(archivo, temporal)
    temporal.replace(sub / archivo.name)
    log(f"Copia guardada en {sub}")
    rotar(carpeta, log=log, **rotacion)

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