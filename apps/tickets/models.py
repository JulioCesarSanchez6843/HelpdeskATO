import uuid
from datetime import time as _hora, timedelta
from pathlib import Path

from decouple import config as leer_env
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class Ticket(models.Model):
    class Estado(models.TextChoices):
        ABIERTO = "ABIERTO", "Abierto"
        EN_PROCESO = "EN_PROCESO", "En proceso"
        EN_ESPERA = "EN_ESPERA", "En espera de materiales"
        POR_CONFIRMAR = "POR_CONFIRMAR", "Por confirmar"
        CERRADO = "CERRADO", "Cerrado"

    class Prioridad(models.TextChoices):
        CRITICA = "CRITICA", "Crítica"
        ALTA = "ALTA", "Alta"
        MEDIA = "MEDIA", "Media"
        BAJA = "BAJA", "Baja"

    titulo = models.CharField(max_length=150)
    descripcion = models.TextField()

    numero_serie = models.CharField(
        "Número de serie / Service Tag", max_length=50, blank=True
    )

    area = models.ForeignKey(
        "catalog.Area",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="tickets",
    )

    sucursal = models.ForeignKey(
        "catalog.Sucursal",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="tickets",
    )

    asignado_a = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tickets_asignados",
    )

    resuelto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tickets_resueltos",
    )

    categoria = models.ForeignKey(
        "catalog.Categoria",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tickets",
    )

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.ABIERTO,
    )

    nota_resolucion = models.TextField(blank=True)
    justificacion_cierre = models.TextField(blank=True)

    motivo_escalada = models.TextField(blank=True)
    escalado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tickets_escalados",
    )
    escalado_en = models.DateTimeField(null=True, blank=True)

    prioridad = models.CharField(
        max_length=10, choices=Prioridad.choices, blank=True
    )
    prioridad_en = models.DateTimeField(null=True, blank=True)
    sla_vence_en = models.DateTimeField(null=True, blank=True)
    sla_aviso_en = models.DateTimeField(null=True, blank=True)
    sla_vencido_aviso_en = models.DateTimeField(null=True, blank=True) 

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="tickets_creados",
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    primera_respuesta_en = models.DateTimeField(null=True, blank=True)
    resuelto_en = models.DateTimeField(null=True, blank=True)
    cerrado_en = models.DateTimeField(null=True, blank=True)
    recordatorio_cierre_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creado_en"]
        indexes = [
            models.Index(fields=["estado", "sucursal"]),
            models.Index(fields=["creado_en"]),
            models.Index(fields=["sucursal", "-creado_en"], name="tickets_suc_creado_idx"),
            models.Index(
                fields=["sla_vence_en"],
                condition=models.Q(sla_vence_en__isnull=False),
                name="tickets_sla_vence_idx",
            ),
        ]

    @property
    def folio(self):
        return f"TK-{self.pk:05d}"

    def __str__(self):
        return f"Ticket {self.folio} - {self.titulo}"

    def recalcular_sla(self):
        self.sla_aviso_en = None
        self.sla_vencido_aviso_en = None
        if not self.prioridad:
            self.prioridad_en = None
            self.sla_vence_en = None
            return
        self.prioridad_en = timezone.now()
        horas = settings.SLA_HORAS[self.prioridad]
        self.sla_vence_en = self.prioridad_en + timedelta(hours=horas)

    @property
    def sla_vencido(self):
        if self.sla_vence_en is None:
            return False
        return (self.resuelto_en or timezone.now()) > self.sla_vence_en

    @property
    def sla_aviso_desde(self):
        if self.sla_vence_en is None or self.prioridad_en is None:
            return None
        total = self.sla_vence_en - self.prioridad_en
        return self.prioridad_en + total * settings.SLA_AVISO_PORCENTAJE / 100

    @property
    def estado_sla(self):
        if self.sla_vence_en is None:
            return "Sin prioridad"
        if self.resuelto_en is not None:
            return "Cumplido" if self.resuelto_en <= self.sla_vence_en else "Incumplido"
        ahora = timezone.now()
        if ahora > self.sla_vence_en:
            return "Vencido"
        desde = self.sla_aviso_desde
        if desde is not None and ahora >= desde:
            return "Por vencer"
        return "En tiempo"

    @property
    def esperando_confirmacion(self):
        return self.estado == self.Estado.POR_CONFIRMAR

    @property
    def reabrible_hasta(self):
        if self.estado != self.Estado.CERRADO or self.cerrado_en is None:
            return None
        return self.cerrado_en + timedelta(days=settings.REABRIR_TICKET_DIAS)

    @property
    def dentro_de_plazo_reapertura(self):
        limite = self.reabrible_hasta
        return limite is not None and timezone.now() <= limite

def ruta_adjunto(instancia, nombre):
    return f"adjuntos/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{Path(nombre).suffix.lower()}"

class AdjuntoTicket(models.Model):
    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="adjuntos",
    )
    comentario = models.ForeignKey(
        "tickets.Comentario",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="adjuntos",
    )
    nombre = models.CharField(max_length=150)
    tipo_contenido = models.CharField(max_length=50)
    archivo = models.FileField(upload_to=ruta_adjunto, null=True, blank=True)
    tamano = models.PositiveIntegerField(default=0)
    subido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )

    subido_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "Adjunto"
        verbose_name_plural = "Adjuntos"

    def __str__(self):
        return f"{self.nombre} (ticket #{self.ticket_id})"


class Historial(models.Model):
    class Tipo(models.TextChoices):
        CREACION = "CREACION", "Creación"
        CAMBIO_ESTADO = "CAMBIO_ESTADO", "Cambio de estado"
        CATEGORIA = "CATEGORIA", "Cambio de categoría"
        ASIGNACION = "ASIGNACION", "Asignación"
        PRIORIDAD = "PRIORIDAD", "Cambio de prioridad"
        ESCALADO = "ESCALADO", "Escalado"

    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="historial",
    )

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
    )

    tipo = models.CharField(
        max_length=15,
        choices=Tipo.choices,
        default=Tipo.CAMBIO_ESTADO,
    )

    contenido = models.TextField()

    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["fecha", "id"]
        verbose_name_plural = "Historial"

    def __str__(self):
        return (
            f"{self.get_tipo_display()} "
            f"en Ticket #{self.ticket_id} "
            f"por {self.usuario}"
        )


class Notificacion(models.Model):
    class Tipo(models.TextChoices):
        NUEVO_TICKET = "NUEVO_TICKET", "Nuevo ticket"
        CAMBIO_ESTADO = "CAMBIO_ESTADO", "Cambio de estado"
        POR_CONFIRMAR = "POR_CONFIRMAR", "Cierre por confirmar"
        TICKET_CERRADO = "TICKET_CERRADO", "Ticket cerrado"
        CIERRE_RECHAZADO = "CIERRE_RECHAZADO", "Cierre rechazado"
        TICKET_ASIGNADO = "TICKET_ASIGNADO", "Ticket asignado"
        SOLICITUD_PASSWORD = "SOLICITUD_PASSWORD", "Solicitud de contraseña"
        COMENTARIO = "COMENTARIO", "Nuevo comentario"
        ESPERA_MATERIALES = "ESPERA_MATERIALES", "En espera de materiales"
        TICKET_ESCALADO = "TICKET_ESCALADO", "Ticket escalado"
        SLA_POR_VENCER = "SLA_POR_VENCER", "SLA por vencer"
        SLA_VENCIDO = "SLA_VENCIDO", "SLA vencido"

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notificaciones",
    )

    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )

    tipo = models.CharField(
        max_length=20,
        choices=Tipo.choices,
    )

    mensaje = models.TextField()

    leida = models.BooleanField(default=False)

    creada_en = models.DateTimeField(auto_now_add=True)

    leida_en = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-creada_en", "-id"]
        verbose_name_plural = "Notificaciones"

    def __str__(self):
        return f"{self.get_tipo_display()} para {self.usuario}"

    def marcar_leida(self):
        if not self.leida:
            self.leida = True
            self.leida_en = timezone.now()
            self.save(update_fields=["leida", "leida_en"])

class Comentario(models.Model):
    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="comentarios",
    )
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    contenido = models.TextField()
    interno = models.BooleanField(default=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en", "id"]
        verbose_name_plural = "Comentarios"

    def __str__(self):
        return f"Comentario de {self.autor} en ticket #{self.ticket_id}"

def valores_iniciales_respaldo():
    try:
        hora = _hora.fromisoformat(leer_env("BACKUP_HORA", default="02:00"))
    except ValueError:
        hora = _hora(2, 0)
    return {
        "respaldo_automatico_activo": leer_env("BACKUP_ACTIVO", default=True, cast=bool),
        "hora_respaldo": hora,
        "dias_servidor": leer_env("BACKUP_DIAS_SERVIDOR", default=90, cast=int),
    }

class ConfiguracionSistema(models.Model):
    cierre_automatico_activo = models.BooleanField(default=False)
    cierre_automatico_dias = models.PositiveSmallIntegerField(default=7)
    recordatorio_activo = models.BooleanField(default=True)
    recordatorio_dias_antes = models.PositiveSmallIntegerField(default=2)
    ultima_ejecucion = models.DateTimeField(null=True, blank=True)
    ultima_ejecucion_cerrados = models.PositiveIntegerField(default=0)
    ultima_ejecucion_recordatorios = models.PositiveIntegerField(default=0)
    ultima_ejecucion_errores = models.PositiveIntegerField(default=0)
    actualizado_en = models.DateTimeField(null=True, blank=True)
    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    respaldo_automatico_activo = models.BooleanField(default=True)
    hora_respaldo = models.TimeField(default=_hora(2, 0))
    dias_servidor = models.PositiveSmallIntegerField(default=90)
    pasar_a_disco_activo = models.BooleanField(default=True)
    ultimo_respaldo_en = models.DateTimeField(null=True, blank=True)
    ultimo_pase_a_disco_en = models.DateTimeField(null=True, blank=True)
    ultimo_error = models.TextField(blank=True)
    ultimo_error_en = models.DateTimeField(null=True, blank=True)
    disco_visto_en = models.DateTimeField(null=True, blank=True)
    aviso_disco_enviado_en = models.DateField(null=True, blank=True)
    aviso_error_enviado_en = models.DateField(null=True, blank=True)
    disco_id = models.CharField(max_length=36, blank=True)
    ultimo_fallo_respaldo_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Configuración del sistema"
        verbose_name_plural = "Configuración del sistema"

    def __str__(self):
        return "Configuración del sistema"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def actual(cls):
        configuracion, _ = cls.objects.get_or_create(
            pk=1, defaults=valores_iniciales_respaldo()
        )
        return configuracion

class CorreoPendiente(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        ENVIADO = "ENVIADO", "Enviado"
        ERROR = "ERROR", "Error"

    destinatarios = models.CharField(max_length=500)
    asunto = models.CharField(max_length=250)
    cuerpo_texto = models.TextField(blank=True)
    cuerpo_html = models.TextField(blank=True)
    imagenes = models.JSONField(default=list, blank=True)
    con_firma = models.BooleanField(default=False)
    estado = models.CharField(
        max_length=10, choices=Estado.choices, default=Estado.PENDIENTE
    )
    intentos = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=500, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    proximo_intento = models.DateTimeField(default=timezone.now)
    enviado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "Correo pendiente"
        verbose_name_plural = "Cola de correos"
        indexes = [models.Index(fields=["estado", "proximo_intento"])]

    def __str__(self):
        return f"{self.asunto} → {self.destinatarios} ({self.get_estado_display()})"

class EncuestaSatisfaccion(models.Model):
    ticket = models.OneToOneField(
        Ticket,
        on_delete=models.CASCADE,
        related_name="encuesta",
    )
    calificacion = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comentario = models.TextField(blank=True)
    atendido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creada_en"]
        verbose_name = "Encuesta de satisfacción"
        verbose_name_plural = "Encuestas de satisfacción"

    def __str__(self):
        return f"Ticket #{self.ticket_id}: {self.calificacion}/5"

class TokenAcceso(models.Model):
    class Tipo(models.TextChoices):
        ACCESO = "ACCESO", "Acceso directo"
        EN_PROCESO = "EN_PROCESO", "Pasar a en proceso"

    huella = models.CharField(max_length=64, unique=True)
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="+",
    )
    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="+",
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    vence_en = models.DateTimeField()
    usado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["vence_en"])]