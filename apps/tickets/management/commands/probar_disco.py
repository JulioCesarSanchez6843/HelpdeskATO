import os
import shutil
import tempfile
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from datetime import time as hora_del_dia
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.tickets import automatizacion, respaldos
from apps.tickets.management.commands import respaldar
from apps.tickets.models import ConfiguracionSistema

DIAS_SERVIDOR_DEMO = 7


class Command(BaseCommand):
    help = (
        "Prueba el disco de respaldos. Sin opciones corre una simulación completa en carpetas "
        "temporales (no toca tus respaldos ni tu disco). Con --vigilar muestra en vivo cuándo "
        "el disco real se conecta o se desconecta."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--vigilar",
            action="store_true",
            help="Vigila el disco real y avisa cada vez que se conecta o desconecta.",
        )
        parser.add_argument(
            "--copiar",
            action="store_true",
            help="Solo con --vigilar: al conectarse el disco, pasa los respaldos pendientes (pase real).",
        )
        parser.add_argument(
            "--cada",
            type=float,
            default=2.0,
            help="Solo con --vigilar: segundos entre revisiones (por defecto 2).",
        )
        parser.add_argument(
            "--pausa",
            type=float,
            default=1.0,
            help="Segundos de pausa entre pasos de la simulación (por defecto 1).",
        )
        parser.add_argument(
            "--rapido",
            action="store_true",
            help="Simulación sin pausas.",
        )
        parser.add_argument(
            "--paso-a-paso",
            action="store_true",
            help="La simulación espera Enter entre pasos, para que revises las carpetas temporales.",
        )
        parser.add_argument(
            "--conservar",
            action="store_true",
            help="No borra las carpetas temporales de la simulación al terminar.",
        )

    def handle(self, *args, **opciones):
        self.opciones = opciones
        if opciones["vigilar"]:
            return self.vigilar(opciones)
        return self.simular(opciones)

    # ------------------------------------------------------------------ salida

    def _hora(self):
        return f"[{datetime.now():%H:%M:%S}]"

    def _linea(self, texto="", estilo=None):
        self.stdout.write(estilo(texto) if estilo else texto)

    def _titulo(self, texto):
        self._linea("")
        self._linea(f"=== {texto} ===", self.style.MIGRATE_HEADING)

    def _info(self, texto):
        self._linea(f"  {texto}")

    def _alerta(self, texto):
        self._linea(f"  [!!] {texto}", self.style.WARNING)

    def _log(self, texto):
        self._linea(f"        {texto}")

    def _verificar(self, descripcion, condicion):
        self.resultados.append((descripcion, bool(condicion)))
        if condicion:
            self._linea(f"  [OK]    {descripcion}", self.style.SUCCESS)
        else:
            self._linea(f"  [FALLO] {descripcion}", self.style.ERROR)

    def _esperar(self):
        if self.opciones["paso_a_paso"]:
            input("  -- Enter para continuar -- ")
        elif not self.opciones["rapido"]:
            time.sleep(self.opciones["pausa"])

    # ------------------------------------------------------------- utilidades

    def _fecha(self, dias, hora=2, minuto=0):
        return datetime.combine(date.today() + timedelta(days=dias), hora_del_dia(hora, minuto))

    def _crear(self, servidor, fecha, tipos):
        nombre = f"{respaldos.PREFIJO}_{fecha:%Y%m%d_%H%M%S}.zip"
        principal = servidor / tipos[0]
        principal.mkdir(parents=True, exist_ok=True)
        archivo = principal / nombre
        archivo.write_bytes(os.urandom(4096))
        for extra in tipos[1:]:
            respaldos.duplicar(archivo, servidor, extra)
        for tipo in tipos:
            self.historia.add((tipo, nombre))
        return archivo

    def _arbol(self, carpeta, titulo):
        self._info(titulo)
        for tipo in respaldos.TIPOS:
            fechas = [f"{f:%m-%d}" for f, _ in sorted(respaldos.listar(Path(carpeta) / tipo))]
            self._info(f"  {tipo:<10} ({len(fechas)}): {', '.join(fechas) or '-'}")

    def _ubicaciones(self, servidor):
        return {(tipo, ruta.name) for tipo, _, ruta in respaldos.listar_todos(servidor)}

    @contextmanager
    def _disco_se_cae(self):
        """La segunda copia falla a medias y el disco deja de responder."""
        sha_original = respaldos._sha256
        responde_original = respaldos._responde
        contador = {"parciales": 0}

        def sha_inestable(ruta):
            if str(ruta).endswith(".parcial"):
                contador["parciales"] += 1
                if contador["parciales"] >= 2:
                    raise OSError("Error de E/S: el disco dejó de responder")
            return sha_original(ruta)

        respaldos._sha256 = sha_inestable
        respaldos._responde = lambda carpeta: False
        try:
            yield
        finally:
            respaldos._sha256 = sha_original
            respaldos._responde = responde_original

    @contextmanager
    def _copia_corrupta(self):
        """La copia en el disco no coincide con el original."""
        sha_original = respaldos._sha256

        def sha_corrupto(ruta):
            if str(ruta).endswith(".parcial"):
                return "corrupto"
            return sha_original(ruta)

        respaldos._sha256 = sha_corrupto
        try:
            yield
        finally:
            respaldos._sha256 = sha_original

    # ------------------------------------------------------------- simulación

    def simular(self, opciones):
        self.resultados = []
        self.historia = set()
        base = Path(tempfile.mkdtemp(prefix="sim_disco_"))
        servidor = base / "SERVIDOR"
        disco = base / "DISCO_D"
        servidor.mkdir()
        disco.mkdir()
        self._linea("Simulación del disco de respaldos (todo en carpetas temporales).")
        self._linea(f"Servidor falso: {servidor}")
        self._linea(f"Disco falso:    {disco}")
        self._linea(f"El disco se 'desconecta' quitándole el marcador {respaldos.MARCADOR}.")
        self._linea(f"Plazo en el servidor para la simulación: {DIAS_SERVIDOR_DEMO} días.")
        try:
            self._escenarios(servidor, disco, base)
        finally:
            if opciones["conservar"]:
                self._linea("")
                self._linea(f"Carpetas conservadas en: {base}")
            else:
                shutil.rmtree(base, ignore_errors=True)

        fallos = [d for d, ok in self.resultados if not ok]
        self._titulo("Resumen")
        for descripcion, ok in self.resultados:
            etiqueta = "[OK]   " if ok else "[FALLO]"
            estilo = self.style.SUCCESS if ok else self.style.ERROR
            self._linea(f"  {etiqueta} {descripcion}", estilo)
        self._linea("")
        if fallos:
            raise CommandError(f"Fallaron {len(fallos)} de {len(self.resultados)} verificaciones.")
        self._linea(
            f"Todo correcto: {len(self.resultados)} verificaciones.", self.style.SUCCESS
        )

    def _escenarios(self, servidor, disco, base):
        hoy0 = self._fecha(0)
        dias = DIAS_SERVIDOR_DEMO
        raices = [disco]
        marcador_ruta = disco / respaldos.MARCADOR
        marcador_off = disco / (respaldos.MARCADOR + ".off")

        # 1 ---------------------------------------------------------------
        self._titulo("1. Disco nuevo: se prepara y se registra")
        datos = respaldos.crear_marcador(disco)
        disco_id = datos["id"]
        self._info(f"Marcador creado. Id registrado: {disco_id[:8]}")
        carpeta = respaldos.carpeta_en_disco("", raices, disco_id)
        self._verificar(
            "el sistema detecta el disco por su marcador",
            carpeta == disco / respaldos.CARPETA_EN_DISCO,
        )
        self._esperar()

        # 2 ---------------------------------------------------------------
        self._titulo("2. Disco conectado: primer pase (copia, verifica y borra lo vencido)")
        viejos = [
            self._crear(servidor, self._fecha(-45), ["mensuales"]),
            self._crear(servidor, self._fecha(-20), ["semanales"]),
            self._crear(servidor, self._fecha(-9), ["diarios"]),
        ]
        self._crear(servidor, self._fecha(-3), ["diarios"])
        self._crear(servidor, self._fecha(-1, 15, 10), ["manuales"])
        self._crear(servidor, self._fecha(0), ["diarios", "semanales", "mensuales"])
        self._arbol(servidor, "Servidor antes del pase:")
        resultado = respaldos.pasar_a_disco(servidor, carpeta, dias, log=self._log, ahora=hoy0)
        self._arbol(servidor, "Servidor después del pase:")
        self._arbol(carpeta, "Disco después del pase:")
        self._verificar("el pase terminó completo", resultado["completo"])
        self._verificar(
            f"se copiaron las 8 ubicaciones (copiados: {resultado['copiados']})",
            resultado["copiados"] == 8,
        )
        self._verificar(
            f"se borraron del servidor los 3 vencidos (borrados: {resultado['borrados']})",
            resultado["borrados"] == 3,
        )
        self._verificar(
            "los vencidos ya no están en el servidor pero sí en el disco",
            all(not v.exists() for v in viejos)
            and all((carpeta / v.parent.name / v.name).is_file() for v in viejos),
        )
        self._verificar(
            "ya no queda nada pendiente",
            respaldos.pendientes_a_disco(servidor, carpeta) == [],
        )
        self._esperar()

        # 3 ---------------------------------------------------------------
        self._titulo("3. DISCO DESCONECTADO: pasan 10 días y los respaldos se acumulan")
        marcador_ruta.rename(marcador_off)
        self._alerta("Disco desconectado")
        carpeta_off = respaldos.carpeta_en_disco("", raices, disco_id)
        self._verificar("el sistema ya no encuentra el disco", carpeta_off is None)
        resultado = respaldos.pasar_a_disco(servidor, carpeta_off, dias, log=self._log, ahora=hoy0)
        self._info(f"Intento de pase: {resultado['errores'][0]}")
        self._verificar(
            "sin disco el pase falla y no copia ni borra nada",
            not resultado["completo"] and resultado["copiados"] == 0 and resultado["borrados"] == 0,
        )
        antes = self._ubicaciones(servidor)
        disco_visto = hoy0
        creados = []
        avisado = False
        for n in range(1, 11):
            ahora = hoy0 + timedelta(days=n)
            tipos = respaldos.tipos_pendientes(servidor, ahora)
            if tipos:
                creados.append(self._crear(servidor, ahora, tipos))
            estado = respaldos.estado_disco(servidor, "", ahora, raices, disco_id)
            dias_sin = (ahora - disco_visto).days
            self._info(
                f"Día +{n:<2} {ahora:%d/%m}  respaldo: {', '.join(tipos) or '-':<30} "
                f"disco: desconectado | sin pasar: {estado['cantidad']:<2} | sin verlo: {dias_sin} d"
            )
            if dias_sin > automatizacion.DIAS_AVISO_DISCO and not avisado:
                avisado = True
                self._alerta(
                    f"AVISO: el sistema mandaría un correo a los Super administradores: "
                    f"'el disco lleva {dias_sin} días sin conectarse'."
                )
            if not self.opciones["rapido"] and not self.opciones["paso_a_paso"]:
                time.sleep(min(self.opciones["pausa"], 0.4))
        self._verificar(
            "el aviso por correo se dispara al pasar de "
            f"{automatizacion.DIAS_AVISO_DISCO} días sin disco",
            avisado,
        )
        self._verificar(
            "durante los 10 días sin disco no se borró nada del servidor",
            antes <= self._ubicaciones(servidor),
        )
        self._esperar()

        # 4 ---------------------------------------------------------------
        self._titulo("4. DISCO RECONECTADO: pasa lo acumulado y se limpia el servidor")
        marcador_off.rename(marcador_ruta)
        self._info("Disco reconectado")
        carpeta = respaldos.carpeta_en_disco("", raices, disco_id)
        self._verificar("el sistema vuelve a detectar el disco", carpeta is not None)
        ahora = hoy0 + timedelta(days=10, hours=3)
        pendientes = len(respaldos.pendientes_a_disco(servidor, carpeta))
        self._info(f"Respaldos pendientes de copiar: {pendientes}")
        antes = self._ubicaciones(servidor)
        resultado = respaldos.pasar_a_disco(servidor, carpeta, dias, log=self._log, ahora=ahora)
        self._arbol(servidor, "Servidor después del pase:")
        self._arbol(carpeta, "Disco después del pase:")
        self._verificar("el pase terminó completo", resultado["completo"])
        self._verificar(
            f"se copió lo acumulado (copiados: {resultado['copiados']})",
            resultado["copiados"] >= len(creados),
        )
        self._verificar(
            f"se borró del servidor lo vencido (borrados: {resultado['borrados']})",
            resultado["borrados"] > 0,
        )
        self._verificar(
            "todo lo que salió del servidor sigue en el disco",
            all((carpeta / tipo / nombre).is_file() for tipo, nombre in antes),
        )
        self._verificar(
            "ya no queda nada pendiente",
            respaldos.pendientes_a_disco(servidor, carpeta) == [],
        )
        self._esperar()

        # 5 ---------------------------------------------------------------
        self._titulo("5. El disco se desconecta A MEDIA copia")
        ahora = hoy0 + timedelta(days=30)
        for i in range(3):
            self._crear(servidor, ahora + timedelta(minutes=5 * i), ["manuales"])
        todos = respaldos.listar_todos(servidor)
        mas_nuevo = max(todos, key=lambda x: x[1])[2].name
        limite = (ahora - timedelta(days=dias)).date()
        vencidos = {
            (tipo, ruta.name)
            for tipo, fecha, ruta in todos
            if ruta.name != mas_nuevo and fecha.date() < limite
        }
        self._info(f"3 respaldos nuevos por copiar y {len(vencidos)} vencidos esperando borrarse.")
        with self._disco_se_cae():
            resultado = respaldos.pasar_a_disco(servidor, carpeta, dias, log=self._log, ahora=ahora)
        for error in resultado["errores"]:
            self._alerta(error)
        self._verificar(
            f"se copió solo el primero antes de la falla (copiados: {resultado['copiados']})",
            resultado["copiados"] == 1,
        )
        self._verificar(
            "el sistema detectó que el disco dejó de responder",
            "El disco dejó de responder." in resultado["errores"],
        )
        self._verificar("el pase se marca incompleto", not resultado["completo"])
        self._verificar(
            "con el pase incompleto NO se borró nada del servidor",
            resultado["borrados"] == 0 and vencidos <= self._ubicaciones(servidor),
        )
        self._verificar(
            "no quedaron archivos .parcial a medias en el disco",
            list(Path(carpeta).rglob("*.parcial")) == [],
        )
        self._info("Se reconecta el disco y se reintenta:")
        resultado = respaldos.pasar_a_disco(servidor, carpeta, dias, log=self._log, ahora=ahora)
        self._verificar(
            f"el reintento completa lo que faltaba (copiados: {resultado['copiados']})",
            resultado["completo"] and resultado["copiados"] == 2,
        )
        self._verificar(
            f"ahora sí se borran los vencidos (borrados: {resultado['borrados']})",
            resultado["borrados"] == len(vencidos)
            and not (vencidos & self._ubicaciones(servidor)),
        )
        self._esperar()

        # 6 ---------------------------------------------------------------
        self._titulo("6. La copia llega dañada (no coincide con el original)")
        ahora = hoy0 + timedelta(days=31)
        dañado = self._crear(servidor, ahora, ["diarios"])
        with self._copia_corrupta():
            resultado = respaldos.pasar_a_disco(servidor, carpeta, dias, log=self._log, ahora=ahora)
        for error in resultado["errores"]:
            self._alerta(error)
        self._verificar(
            "la copia dañada se detecta con SHA-256",
            any("no coincide" in e for e in resultado["errores"]),
        )
        self._verificar(
            "la copia dañada no queda en el disco y no sobra ningún .parcial",
            not (carpeta / "diarios" / dañado.name).exists()
            and list(Path(carpeta).rglob("*.parcial")) == [],
        )
        self._verificar("el original sigue intacto en el servidor", dañado.exists())
        resultado = respaldos.pasar_a_disco(servidor, carpeta, dias, log=self._log, ahora=ahora)
        self._verificar(
            "al reintentar sin falla, la copia queda bien",
            resultado["completo"] and (carpeta / "diarios" / dañado.name).is_file(),
        )
        self._verificar(
            "todos los respaldos que existieron están en el disco",
            all((carpeta / tipo / nombre).is_file() for tipo, nombre in self.historia),
        )
        self._esperar()

        # 7 ---------------------------------------------------------------
        self._titulo("7. Se conecta OTRO disco (con otro marcador o sin marcador)")
        otro = base / "DISCO_E_OTRO"
        otro.mkdir()
        respaldos.crear_marcador(otro)
        sin_marcador = base / "DISCO_F_SIN_MARCADOR"
        sin_marcador.mkdir()
        self._verificar(
            "un disco con otro marcador se ignora si ya hay uno registrado",
            respaldos.buscar_disco([otro], id_esperado=disco_id) is None,
        )
        self._verificar(
            "sin disco registrado se aceptaría cualquier disco con marcador (por eso hay que registrarlo)",
            respaldos.buscar_disco([otro]) == otro,
        )
        self._verificar(
            "un disco sin marcador nunca se usa",
            respaldos.buscar_disco([sin_marcador]) is None,
        )
        self._verificar(
            "con varios discos conectados se elige el registrado",
            respaldos.buscar_disco([otro, sin_marcador, disco], id_esperado=disco_id) == disco,
        )

    # ---------------------------------------------------------------- vigilar

    def _copiar_real(self):
        self._linea(f"{self._hora()} Pasando los respaldos pendientes al disco...")
        resultado = automatizacion.ciclo_disco(log=self._log, forzar=True)
        if resultado is None:
            self._linea(
                f"{self._hora()} No se pasó nada: el pase al disco está desactivado en el panel "
                "o el disco no respondió.",
                self.style.WARNING,
            )
            return
        resumen = f"copiados: {resultado['copiados']} | borrados del servidor: {resultado['borrados']}"
        if resultado["completo"]:
            self._linea(f"{self._hora()} Pase terminado ({resumen}).", self.style.SUCCESS)
        else:
            self._linea(
                f"{self._hora()} Pase INCOMPLETO ({resumen}): " + " | ".join(resultado["errores"]),
                self.style.ERROR,
            )

    def vigilar(self, opciones):
        o = respaldar.opciones_por_defecto()
        destino, copia = o["destino"], o["copia"]
        configuracion = ConfiguracionSistema.actual()
        self._linea("Vigilando el disco de respaldos. Ctrl + C para salir.")
        self._linea(f"  Carpeta del servidor: {destino}")
        if copia:
            self._linea(f"  Modo: ruta fija ({copia}). No se usa el marcador.", self.style.WARNING)
        else:
            registrado = configuracion.disco_id[:8] if configuracion.disco_id else "ninguno"
            self._linea(f"  Modo: detección por marcador. Disco registrado: {registrado}")
        self._linea(
            "  Pase real al conectarse: "
            + ("SÍ (--copiar)" if opciones["copiar"] else "no (solo observa)")
        )
        self._linea("")
        situacion_anterior = None
        pendientes_anterior = None
        ultimo_latido = time.monotonic()
        try:
            while True:
                id_esperado = ConfiguracionSistema.actual().disco_id
                estado = respaldos.estado_disco(destino, copia, datetime.now(), None, id_esperado)
                pendientes = estado["cantidad"]
                if estado["conectado"]:
                    situacion = "conectado"
                elif not copia and id_esperado and respaldos.buscar_disco() is not None:
                    situacion = "otro"
                else:
                    situacion = "desconectado"

                cambio = situacion != situacion_anterior
                if cambio:
                    if situacion == "conectado":
                        detalle = respaldos.detalle_disco(estado["carpeta"]) or {}
                        libre = detalle.get("libre")
                        libre_texto = f" | libre: {libre / 1024 ** 3:.1f} GB" if libre else ""
                        self._linea(
                            f"{self._hora()} DISCO CONECTADO en {estado['carpeta']} | "
                            f"pendientes de pasar: {pendientes}{libre_texto}",
                            self.style.SUCCESS,
                        )
                    elif situacion == "otro":
                        self._linea(
                            f"{self._hora()} Hay un disco con marcador, pero NO es el registrado: se ignora.",
                            self.style.WARNING,
                        )
                    else:
                        self._linea(
                            f"{self._hora()} DISCO DESCONECTADO | los respaldos esperan en el servidor "
                            f"({pendientes} sin copia verificable)",
                            self.style.ERROR,
                        )
                elif situacion == "conectado" and pendientes != pendientes_anterior:
                    self._linea(
                        f"{self._hora()} Pendientes de pasar: {pendientes_anterior} -> {pendientes}"
                    )

                if situacion == "conectado" and opciones["copiar"]:
                    if cambio or (pendientes_anterior is not None and pendientes > pendientes_anterior):
                        self._copiar_real()
                        pendientes = respaldos.estado_disco(
                            destino, copia, datetime.now(), None, id_esperado
                        )["cantidad"]
                        ultimo_latido = time.monotonic()

                if not cambio and time.monotonic() - ultimo_latido >= 20:
                    self._linea(f"{self._hora()} ... sigue {situacion} | pendientes: {pendientes}")
                    ultimo_latido = time.monotonic()
                elif cambio:
                    ultimo_latido = time.monotonic()

                situacion_anterior = situacion
                pendientes_anterior = pendientes
                time.sleep(max(opciones["cada"], 0.5))
        except KeyboardInterrupt:
            self._linea("")
            self._linea("Vigilancia detenida.")