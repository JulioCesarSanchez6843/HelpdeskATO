from django.core.management.base import BaseCommand, CommandError

from apps.tickets import automatizacion


class Command(BaseCommand):
    help = "Copia al disco los respaldos pendientes, los verifica y borra del servidor los que ya pasaron el plazo."

    def handle(self, *args, **opciones):
        resultado = automatizacion.ciclo_disco(log=self.stdout.write, forzar=True)
        if resultado is None:
            raise CommandError("El pase al disco está desactivado o el disco no está conectado.")
        self.stdout.write(
            f"Copiados: {resultado['copiados']}. Borrados del servidor: {resultado['borrados']}."
        )
        if not resultado["completo"]:
            raise CommandError("El pase no terminó: " + " | ".join(resultado["errores"]))