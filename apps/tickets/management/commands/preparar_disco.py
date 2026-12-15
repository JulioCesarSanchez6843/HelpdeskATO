import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.tickets import respaldos
from apps.tickets.models import ConfiguracionSistema

def _raiz(texto):
    if re.fullmatch(r"[A-Za-z]:?[\\/]?", texto):
        return Path(f"{texto[0].upper()}:\\")
    return Path(texto)


class Command(BaseCommand):
    help = "Marca un disco como el disco de respaldos del Helpdesk para que se detecte solo."

    def add_arguments(self, parser):
        parser.add_argument("unidad", help="Letra de la unidad, por ejemplo E o E:")
        parser.add_argument(
            "--sobrescribir",
            action="store_true",
            help="Reemplaza el marcador si el disco ya tiene uno.",
        )

    def handle(self, *args, **opciones):
        raiz = _raiz(opciones["unidad"])
        existente = respaldos.leer_marcador(raiz)
        if existente and not opciones["sobrescribir"]:
            ConfiguracionSistema.actual()
            ConfiguracionSistema.objects.filter(pk=1).update(disco_id=str(existente["id"]))
            self.stdout.write(
                self.style.SUCCESS(
                    f"El disco {raiz} ya estaba preparado. Se registró su id: {existente['id']}."
                )
            )
            return
        try:
            datos = respaldos.crear_marcador(raiz, sobrescribir=opciones["sobrescribir"])
        except (respaldos.ErrorRespaldo, OSError) as error:
            raise CommandError(str(error))
        ConfiguracionSistema.actual()
        ConfiguracionSistema.objects.filter(pk=1).update(disco_id=datos["id"])
        self.stdout.write(
            self.style.SUCCESS(
                f"Disco {raiz} preparado. Id: {datos['id']}. "
                f"Los respaldos se guardarán en {raiz / respaldos.CARPETA_EN_DISCO}."
            )
        )