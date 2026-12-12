from decouple import config
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.tickets import respaldos

def opciones_por_defecto():
    return {
        "destino": config("BACKUP_DIR", default="") or str(settings.BASE_DIR / "respaldos"),
        "copia": config("BACKUP_COPIA_DIR", default=""),
        "pg_bin": config("PG_BIN", default=""),
        "diarios": config("BACKUP_DIARIOS", default=7, cast=int),
        "semanales": config("BACKUP_SEMANALES", default=4, cast=int),
        "mensuales": config("BACKUP_MENSUALES", default=3, cast=int),
        "manuales": config("BACKUP_MANUALES", default=10, cast=int),
        "seguridad": config("BACKUP_SEGURIDAD", default=3, cast=int),
        "dias_servidor": config("BACKUP_DIAS_SERVIDOR", default=180, cast=int),
        "dias_copia": config("BACKUP_DIAS_COPIA", default=60, cast=int),
    }

def ejecutar(destino, copia, pg_bin, diarios, semanales, mensuales, manuales=10, seguridad=3,
             dias_servidor=180, dias_copia=60,
             incluir_env=False, origen="manual", tipo="manuales", extras=(), log=print):
    env_path = settings.BASE_DIR / ".env" if incluir_env else None
    archivo = respaldos.crear_respaldo(
        settings.DATABASES["default"], settings.MEDIA_ROOT, destino,
        pg_bin=pg_bin, env_path=env_path, log=log, origen=origen, tipo=tipo,
    )
    for extra in extras:
        respaldos.duplicar(archivo, destino, extra)
    respaldos.rotar_por_edad(destino, dias_servidor, log=log)

    avisos = []
    if copia:
        try:
            for destino_tipo in (tipo, *extras):
                respaldos.copiar_a_carpeta(archivo, copia, destino_tipo, log=log)
            respaldos.sincronizar_copia(destino, copia, dias_copia, log=log)
            respaldos.rotar_por_edad(copia, dias_copia, log=log)
        except Exception as error:
            avisos.append(f"No se pudo copiar a {copia}: {error}")
    return archivo, avisos

class Command(BaseCommand):
    help = "Respalda la base de datos y los archivos (manuales, fotos, adjuntos) en un .zip."

    def add_arguments(self, parser):
        d = opciones_por_defecto()
        parser.add_argument("--destino", default=d["destino"])
        parser.add_argument("--copia", default=d["copia"])
        parser.add_argument("--pg-bin", default=d["pg_bin"])
        parser.add_argument("--diarios", type=int, default=d["diarios"])
        parser.add_argument("--semanales", type=int, default=d["semanales"])
        parser.add_argument("--mensuales", type=int, default=d["mensuales"])
        parser.add_argument("--incluir-env", action="store_true")

    def handle(self, *args, **o):
        d = opciones_por_defecto()
        try:
            archivo, avisos = ejecutar(
                o["destino"], o["copia"], o["pg_bin"],
                o["diarios"], o["semanales"], o["mensuales"],
                manuales=d["manuales"], seguridad=d["seguridad"],
                dias_servidor=d["dias_servidor"], dias_copia=d["dias_copia"],
                incluir_env=o["incluir_env"], log=self.stdout.write,
            )
        except respaldos.ErrorRespaldo as error:
            raise CommandError(str(error))
        for aviso in avisos:
            self.stderr.write(self.style.WARNING(aviso))
        if avisos:
            raise CommandError("El respaldo local quedó bien, pero falló una copia externa.")