import shutil
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

from django.core.management.base import BaseCommand

from apps.tickets import respaldos
from apps.tickets.management.commands import respaldar

DIAS_SEMANA = ("lun", "mar", "mie", "jue", "vie", "sab", "dom")


class FechaFalsa(date):
    hoy = None

    @classmethod
    def today(cls):
        return cls.hoy


class Command(BaseCommand):
    help = "Simula el paso de los días en una carpeta temporal para probar las rotaciones. No toca los respaldos reales."

    def add_arguments(self, parser):
        parser.add_argument("--dias", type=int, default=75)

    def handle(self, *args, **o):
        opciones = respaldar.opciones_por_defecto()
        rotacion = {
            k: opciones[k]
            for k in ("diarios", "semanales", "mensuales", "manuales", "seguridad")
        }
        self.stdout.write(
            f"Retención: diarios={rotacion['diarios']} días, semanales={rotacion['semanales']} semanas, "
            f"mensuales={rotacion['mensuales']} meses."
        )
        carpeta = Path(tempfile.mkdtemp(prefix="sim_respaldos_"))
        original = respaldos.date
        inicio = date.today()
        try:
            for n in range(o["dias"]):
                dia = inicio + timedelta(days=n)
                FechaFalsa.hoy = dia
                respaldos.date = FechaFalsa
                ahora = datetime.combine(dia, datetime.min.time()).replace(hour=2)
                tipos = respaldos.tipos_pendientes(carpeta, ahora)
                if tipos:
                    nombre = f"{respaldos.PREFIJO}_{ahora:%Y%m%d_%H%M%S}.zip"
                    principal = carpeta / tipos[0]
                    principal.mkdir(parents=True, exist_ok=True)
                    archivo = principal / nombre
                    archivo.write_bytes(b"x")
                    for extra in tipos[1:]:
                        respaldos.duplicar(archivo, carpeta, extra)
                borrados = respaldos.rotar_por_edad(carpeta, opciones["dias_servidor"], log=lambda m: None)
                if tipos or borrados:
                    self.stdout.write(
                        f"{dia:%Y-%m-%d} {DIAS_SEMANA[dia.weekday()]}  "
                        f"crea: {', '.join(tipos) or '-'}  |  borra: {len(borrados)}"
                    )
            self.stdout.write("")
            self.stdout.write(f"Estado final al {dia:%Y-%m-%d}:")
            for tipo in ("mensuales", "semanales", "diarios"):
                fechas = [f"{f:%m-%d}" for f, _ in sorted(respaldos.listar(carpeta / tipo))]
                self.stdout.write(f"  {tipo} ({len(fechas)}): {', '.join(fechas)}")
        finally:
            respaldos.date = original
            shutil.rmtree(carpeta, ignore_errors=True)