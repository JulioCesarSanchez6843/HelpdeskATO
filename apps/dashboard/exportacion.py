from typing import Callable, NamedTuple

from django.utils import timezone

from apps.tickets.models import Ticket


class Campo(NamedTuple):
    clave: str
    etiqueta: str
    grupo: str
    descripcion: str
    ancho: int
    tipo: str
    valor: Callable


class HojaExtra(NamedTuple):
    clave: str
    etiqueta: str
    descripcion: str
    solo_superadmin: bool = False


def _local(fecha):
    return timezone.localtime(fecha).replace(tzinfo=None) if fecha else None


def _horas(inicio, fin):
    if not inicio or not fin:
        return None
    return round((fin - inicio).total_seconds() / 3600, 1)


def _nombre(objeto, vacio=""):
    return objeto.nombre if objeto else vacio


def _dias_abierto(t, ahora):
    fin = t.resuelto_en or ahora
    return round((fin - t.creado_en).total_seconds() / 86400, 1)


def _retraso_sla(t, ahora):
    if not t.sla_vence_en:
        return None
    return max(_horas(t.sla_vence_en, t.resuelto_en or ahora), 0)


def _forma_cierre(t, ahora):
    if t.estado != Ticket.Estado.CERRADO:
        return ""
    if t.justificacion_cierre:
        return "Cerrado por el administrador"
    return "Confirmado por el usuario"


def _encuesta(t, atributo):
    encuesta = getattr(t, "encuesta", None)
    return getattr(encuesta, atributo, None) if encuesta else None


GRUPO_IDENTIFICACION = "Identificación del ticket"
GRUPO_CLASIFICACION = "Clasificación"
GRUPO_PERSONAS = "Personas"
GRUPO_FECHAS = "Fechas"
GRUPO_TIEMPOS = "Tiempos"
GRUPO_SLA = "SLA (tiempo de respuesta comprometido)"
GRUPO_CIERRE = "Resolución, cierre y seguimiento"

GRUPOS_CAMPOS = [
    GRUPO_IDENTIFICACION,
    GRUPO_CLASIFICACION,
    GRUPO_PERSONAS,
    GRUPO_FECHAS,
    GRUPO_TIEMPOS,
    GRUPO_SLA,
    GRUPO_CIERRE,
]

CAMPOS = [
    Campo("folio", "Folio", GRUPO_IDENTIFICACION,
          "Identificador que ven los usuarios, por ejemplo TK-00012.",
          12, "texto", lambda t, a: t.folio),
    Campo("id", "ID", GRUPO_IDENTIFICACION,
          "Número interno del ticket en el sistema.",
          8, "texto", lambda t, a: t.pk),
    Campo("titulo", "Título", GRUPO_IDENTIFICACION,
          "Resumen corto que escribió el solicitante al crear el ticket.",
          34, "largo", lambda t, a: t.titulo),
    Campo("descripcion", "Descripción", GRUPO_IDENTIFICACION,
          "Texto completo del problema tal como lo describió el solicitante.",
          50, "largo", lambda t, a: t.descripcion),
    Campo("numero_serie", "Nº de serie / Service Tag", GRUPO_IDENTIFICACION,
          "Número de serie o Service Tag del equipo con el problema, si lo capturaron.",
          22, "texto", lambda t, a: t.numero_serie),

    Campo("estado", "Estado", GRUPO_CLASIFICACION,
          "Situación actual: Abierto, En proceso, En espera de materiales, Por confirmar o Cerrado.",
          20, "texto", lambda t, a: t.get_estado_display()),
    Campo("prioridad", "Prioridad", GRUPO_CLASIFICACION,
          "Urgencia asignada por soporte: Crítica, Alta, Media o Baja. Define el plazo del SLA.",
          12, "texto", lambda t, a: t.get_prioridad_display() or "Sin definir"),
    Campo("categoria", "Categoría", GRUPO_CLASIFICACION,
          "Tipo de problema, por ejemplo Red, Hardware o Software.",
          18, "texto", lambda t, a: _nombre(t.categoria, "Sin categoría")),
    Campo("area", "Área (departamento)", GRUPO_CLASIFICACION,
          "Departamento al que se canalizó el ticket (por ejemplo Sistemas).",
          20, "texto", lambda t, a: _nombre(t.area, "Sin área")),
    Campo("sucursal", "Sucursal", GRUPO_CLASIFICACION,
          "Sucursal donde se levantó el ticket.",
          18, "texto", lambda t, a: _nombre(t.sucursal, "Sin sucursal")),

    Campo("solicitante", "Solicitante", GRUPO_PERSONAS,
          "Persona que creó el ticket.",
          24, "texto", lambda t, a: t.creado_por.nombre),
    Campo("correo_solicitante", "Correo del solicitante", GRUPO_PERSONAS,
          "Correo electrónico de quien creó el ticket.",
          28, "texto", lambda t, a: t.creado_por.correo),
    Campo("area_solicitante", "Área del solicitante", GRUPO_PERSONAS,
          "Departamento donde trabaja el solicitante (no es el área a la que se canalizó el ticket).",
          20, "texto", lambda t, a: _nombre(t.creado_por.area)),
    Campo("puesto_solicitante", "Puesto del solicitante", GRUPO_PERSONAS,
          "Puesto del solicitante dentro de la empresa.",
          20, "texto", lambda t, a: _nombre(t.creado_por.puesto)),
    Campo("asignado_a", "Asignado a", GRUPO_PERSONAS,
          "Persona de soporte que tiene el ticket a su cargo en este momento.",
          24, "texto", lambda t, a: _nombre(t.asignado_a, "Sin asignar")),
    Campo("resuelto_por", "Resuelto por", GRUPO_PERSONAS,
          "Persona de soporte que marcó el ticket como resuelto.",
          22, "texto", lambda t, a: _nombre(t.resuelto_por)),
    Campo("escalado_por", "Escalado por", GRUPO_PERSONAS,
          "Persona que escaló el ticket a un nivel superior, si se escaló.",
          22, "texto", lambda t, a: _nombre(t.escalado_por)),

    Campo("creado_en", "Fecha de creación", GRUPO_FECHAS,
          "Día y hora en que se levantó el ticket.",
          18, "fecha", lambda t, a: _local(t.creado_en)),
    Campo("primera_respuesta_en", "Fecha de primera respuesta", GRUPO_FECHAS,
          "Día y hora en que soporte respondió por primera vez.",
          18, "fecha", lambda t, a: _local(t.primera_respuesta_en)),
    Campo("resuelto_en", "Fecha de resolución", GRUPO_FECHAS,
          "Día y hora en que soporte marcó el ticket como resuelto.",
          18, "fecha", lambda t, a: _local(t.resuelto_en)),
    Campo("cerrado_en", "Fecha de cierre", GRUPO_FECHAS,
          "Día y hora en que el ticket quedó cerrado definitivamente.",
          18, "fecha", lambda t, a: _local(t.cerrado_en)),
    Campo("escalado_en", "Fecha de escalamiento", GRUPO_FECHAS,
          "Día y hora en que se escaló el ticket, si se escaló.",
          18, "fecha", lambda t, a: _local(t.escalado_en)),

    Campo("horas_primera_respuesta", "Horas hasta la primera respuesta", GRUPO_TIEMPOS,
          "Horas entre la creación y la primera respuesta de soporte.",
          16, "numero", lambda t, a: _horas(t.creado_en, t.primera_respuesta_en)),
    Campo("horas_resolver", "Horas hasta resolver", GRUPO_TIEMPOS,
          "Horas entre la creación y la resolución.",
          14, "numero", lambda t, a: _horas(t.creado_en, t.resuelto_en)),
    Campo("horas_cierre", "Horas hasta el cierre", GRUPO_TIEMPOS,
          "Horas entre la creación y el cierre definitivo.",
          14, "numero", lambda t, a: _horas(t.creado_en, t.cerrado_en)),
    Campo("dias_abierto", "Días abierto", GRUPO_TIEMPOS,
          "Días desde la creación hasta la resolución; si sigue pendiente, hasta hoy.",
          12, "numero", _dias_abierto),

    Campo("sla_vence_en", "SLA vence", GRUPO_SLA,
          "Fecha límite para resolver según la prioridad. Vacío si aún no tiene prioridad.",
          18, "fecha", lambda t, a: _local(t.sla_vence_en)),
    Campo("estado_sla", "Estado del SLA", GRUPO_SLA,
          "En tiempo, Por vencer, Vencido (pendiente y fuera de plazo), Cumplido o Incumplido (ya resuelto).",
          16, "texto", lambda t, a: t.estado_sla),
    Campo("horas_retraso_sla", "Horas de retraso del SLA", GRUPO_SLA,
          "Horas que se pasó del plazo del SLA. 0 si se cumplió a tiempo.",
          14, "numero", _retraso_sla),

    Campo("nota_resolucion", "Nota de resolución", GRUPO_CIERRE,
          "Explicación de soporte sobre cómo se resolvió el problema.",
          50, "largo", lambda t, a: t.nota_resolucion),
    Campo("forma_cierre", "Forma de cierre", GRUPO_CIERRE,
          "Confirmado por el usuario, o Cerrado por el administrador si cerró sin respuesta del usuario.",
          28, "texto", _forma_cierre),
    Campo("justificacion_cierre", "Justificación del cierre forzado", GRUPO_CIERRE,
          "Motivo escrito cuando un administrador cerró el ticket sin confirmación del usuario.",
          40, "largo", lambda t, a: t.justificacion_cierre),
    Campo("escalado", "Escalado", GRUPO_CIERRE,
          "Sí o No: indica si el ticket fue escalado.",
          10, "texto", lambda t, a: "Sí" if t.escalado_en else "No"),
    Campo("motivo_escalada", "Motivo de escalamiento", GRUPO_CIERRE,
          "Razón por la que se escaló el ticket.",
          40, "largo", lambda t, a: t.motivo_escalada),
    Campo("num_adjuntos", "Nº de adjuntos", GRUPO_CIERRE,
          "Cantidad de archivos o imágenes anexados al ticket.",
          12, "numero", lambda t, a: t.num_adjuntos),
    Campo("num_comentarios", "Nº de comentarios", GRUPO_CIERRE,
          "Cantidad de mensajes en la conversación del ticket.",
          12, "numero", lambda t, a: t.num_comentarios),
    Campo("calificacion", "Calificación de la encuesta", GRUPO_CIERRE,
          "Estrellas (1 a 5) que dio el usuario al terminar. Vacío si no contestó.",
          14, "numero", lambda t, a: _encuesta(t, "calificacion")),
    Campo("comentario_encuesta", "Comentario de la encuesta", GRUPO_CIERRE,
          "Comentario que dejó el usuario en la encuesta de satisfacción.",
          40, "largo", lambda t, a: _encuesta(t, "comentario") or ""),
]

CAMPOS_POR_CLAVE = {c.clave: c for c in CAMPOS}

CAMPOS_PREDETERMINADOS = [
    "folio", "titulo", "estado", "prioridad", "categoria", "area", "sucursal",
    "solicitante", "asignado_a", "creado_en", "resuelto_en", "cerrado_en",
    "horas_resolver", "estado_sla",
]

HOJAS_EXTRA = [
    HojaExtra("resumen", "Resumen general con gráficas",
              "Totales por estado (gráfica de pastel), cumplimiento del SLA, tiempos promedio y tickets por mes."),
    HojaExtra("categoria", "Por categoría",
              "Cuántos tickets hay por categoría, cuántos están pendientes o cerrados y su tiempo promedio. Incluye gráfica."),
    HojaExtra("area", "Por área",
              "Lo mismo que por categoría, pero agrupado por departamento. Incluye gráfica."),
    HojaExtra("sucursal", "Por sucursal",
              "Comparativo entre sucursales. Incluye gráfica.", True),
    HojaExtra("persona", "Por persona",
              "Tickets resueltos y pendientes de cada persona de soporte, con tiempo promedio. Incluye gráfica."),
]

HOJAS_EXTRA_POR_CLAVE = {h.clave: h for h in HOJAS_EXTRA}

OPCIONES_ESTADO = [
    ("", "Todos los estados"),
    ("PENDIENTES", "Solo pendientes (abiertos, en proceso o en espera)"),
] + list(Ticket.Estado.choices)

OPCIONES_FECHA = [
    ("creado_en", "Fecha de creación"),
    ("resuelto_en", "Fecha de resolución"),
    ("cerrado_en", "Fecha de cierre"),
]

ETIQUETAS_FECHA = {
    "creado_en": "Creados",
    "resuelto_en": "Resueltos",
    "cerrado_en": "Cerrados",
}