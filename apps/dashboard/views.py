from datetime import timedelta
from io import BytesIO

from django.contrib import messages
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q
from django.db.models.functions import TruncDate, TruncMonth
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import dateformat, timezone
from django.utils.dateparse import parse_date
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.chart import BarChart, PieChart, Reference
from openpyxl.chart.label import DataLabel, DataLabelList
from openpyxl.chart.series import DataPoint
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from apps.accounts.decorators import admin_required
from apps.accounts.models import Usuario
from apps.accounts.utilidades import entero_positivo
from apps.catalog.models import Area, Categoria, Sucursal
from apps.tickets.models import EncuestaSatisfaccion, Ticket
from .exportacion import (
    CAMPOS,
    CAMPOS_POR_CLAVE,
    CAMPOS_PREDETERMINADOS,
    ETIQUETAS_FECHA,
    GRUPOS_CAMPOS,
    HOJAS_EXTRA,
    OPCIONES_ESTADO,
    OPCIONES_FECHA,
)

DURACION_RESOLUCION = ExpressionWrapper(
    F("resuelto_en") - F("creado_en"), output_field=DurationField()
)
DURACION_PRIMERA_RESPUESTA = ExpressionWrapper(
    F("primera_respuesta_en") - F("creado_en"), output_field=DurationField()
)
FILTRO_CON_RESOLUCION = Q(resuelto_en__isnull=False)
FILTRO_CON_PRIMERA_RESPUESTA = Q(primera_respuesta_en__isnull=False)
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _horas(duracion):
    return round(duracion.total_seconds() / 3600, 1) if duracion else None


def _fecha_get(request, nombre):
    """Lee una fecha YYYY-MM-DD de la URL; si viene mal escrita, la ignora."""
    try:
        return parse_date(request.GET.get(nombre, "").strip())
    except ValueError:
        return None


def _sucursal_filtro(request):
    if not request.user.es_superadmin:
        return None
    return entero_positivo(request.GET.get("sucursal", ""))


def _tickets_alcance(request):
    tickets = Ticket.objects.all()
    if request.user.es_superadmin:
        sucursal_id = _sucursal_filtro(request)
        if sucursal_id is not None:
            return tickets.filter(sucursal_id=sucursal_id)
        return tickets
    return tickets.filter(sucursal_id=request.user.sucursal_id)


def _alcance_base(request):
    tickets = Ticket.objects.all()
    if request.user.es_superadmin:
        return tickets
    return tickets.filter(sucursal_id=request.user.sucursal_id)


def _params(request, prefijo):
    sucursal = None
    if request.user.es_superadmin:
        sucursal = entero_positivo(request.GET.get(f"{prefijo}_sucursal", ""))
    return (
        _fecha_get(request, f"{prefijo}_desde"),
        _fecha_get(request, f"{prefijo}_hasta"),
        sucursal,
    )


def _recortar(tickets, desde, hasta, sucursal_id):
    if desde:
        tickets = tickets.filter(creado_en__date__gte=desde)
    if hasta:
        tickets = tickets.filter(creado_en__date__lte=hasta)
    if sucursal_id is not None:
        tickets = tickets.filter(sucursal_id=sucursal_id)
    return tickets


def _eco(desde, hasta, sucursal_id, **extra):
    datos = {
        "desde": desde.isoformat() if desde else "",
        "hasta": hasta.isoformat() if hasta else "",
        "sucursal": sucursal_id if sucursal_id is not None else "",
        **extra,
    }
    datos["activos"] = sum(1 for valor in datos.values() if valor != "")
    return datos


def _opcion(request, nombre, validas):
    valor = request.GET.get(nombre, "").strip()
    return valor if valor in validas else ""


def _entero_get(request, nombre):
    valor = entero_positivo(request.GET.get(nombre, ""))
    return valor if valor is not None else ""


def _resumen_por(tickets, campo, sin_valor):
    """Agrupa los tickets por `campo` (ej. 'area__nombre') y calcula, por grupo:
    total, pendientes, cerrados, % cerrados y tiempo promedio de cierre."""
    filas = (
        tickets.order_by()
        .values(campo)
        .annotate(
            total=Count("id"),
            cerrados=Count("id", filter=Q(estado=Ticket.Estado.CERRADO)),
            promedio=Avg(DURACION_RESOLUCION, filter=FILTRO_CON_RESOLUCION),
            promedio_respuesta=Avg(
                DURACION_PRIMERA_RESPUESTA, filter=FILTRO_CON_PRIMERA_RESPUESTA
            ),
        )
        .order_by("-total", campo)
    )
    resultado = []
    for fila in filas:
        total, cerrados = fila["total"], fila["cerrados"]
        resultado.append({
            "nombre": fila[campo] or sin_valor,
            "total": total,
            "pendientes": total - cerrados,
            "cerrados": cerrados,
            "porcentaje": round(cerrados / total * 100) if total else 0,
            "horas": _horas(fila["promedio"]),
            "horas_respuesta": _horas(fila["promedio_respuesta"]),
        })
    return resultado


def _grafica_barras(filas):
    return {
        "labels": [f["nombre"] for f in filas],
        "pendientes": [f["pendientes"] for f in filas],
        "cerrados": [f["cerrados"] for f in filas],
    }


def _resumen_satisfaccion(tickets, es_superadmin, persona=None, estrellas=None):
    encuestas = EncuestaSatisfaccion.objects.filter(ticket__in=tickets)
    if persona is not None:
        encuestas = encuestas.filter(atendido_por_id=persona)
    generales = encuestas.aggregate(total=Count("id"), promedio=Avg("calificacion"))
    total = generales["total"]
    promedio = (
        round(float(generales["promedio"]), 1)
        if generales["promedio"] is not None
        else None
    )
    cerrados_qs = tickets.filter(estado=Ticket.Estado.CERRADO)
    if persona is not None:
        cerrados_qs = cerrados_qs.filter(resuelto_por_id=persona)
    cerrados = cerrados_qs.count()

    conteo = dict(
        encuestas.order_by().values_list("calificacion").annotate(n=Count("id"))
    )
    distribucion = [
        {
            "estrellas": valor,
            "cantidad": conteo.get(valor, 0),
            "porcentaje": round(conteo.get(valor, 0) / total * 100) if total else 0,
        }
        for valor in range(5, 0, -1)
    ]

    resueltas = encuestas.filter(atendido_por__isnull=False)
    if not es_superadmin:
        resueltas = resueltas.exclude(atendido_por__rol=Usuario.Rol.SUPERADMIN)

    por_persona = list(
        resueltas.order_by()
        .values(
            "atendido_por__nombre",
            "atendido_por__rol",
            "atendido_por__sucursal__nombre",
        )
        .annotate(total=Count("id"), promedio=Avg("calificacion"))
        .order_by("atendido_por__sucursal__nombre", "-promedio", "-total")
    )
    for fila in por_persona:
        fila["promedio"] = round(float(fila["promedio"]), 1)
        fila["estrellas"] = int(fila["promedio"] + 0.5)
        fila["rol"] = Usuario.Rol(fila["atendido_por__rol"]).label

    por_sucursal = []
    if es_superadmin:
        por_sucursal = list(
            encuestas.order_by()
            .values("ticket__sucursal__nombre")
            .annotate(total=Count("id"), promedio=Avg("calificacion"))
            .order_by("-promedio", "-total")
        )
        for fila in por_sucursal:
            fila["promedio"] = round(float(fila["promedio"]), 1)
            fila["estrellas"] = int(fila["promedio"] + 0.5)

    comentarios_qs = encuestas.exclude(comentario="")
    if estrellas:
        comentarios_qs = comentarios_qs.filter(calificacion=estrellas)
    comentarios = list(
        comentarios_qs.select_related("ticket__creado_por", "ticket__sucursal")
        .order_by("-creada_en")[:10]
    )

    return {
        "total": total,
        "promedio": promedio,
        "estrellas_llenas": int(promedio + 0.5) if promedio else 0,
        "cerrados": cerrados,
        "tasa_respuesta": round(total / cerrados * 100) if cerrados else 0,
        "distribucion": distribucion,
        "por_persona": por_persona,
        "por_sucursal": por_sucursal,
        "comentarios": comentarios,
    }


@admin_required
def reportes(request):
    es_super = request.user.es_superadmin
    base = _alcance_base(request)
    hoy = timezone.localdate()

    d, h, s = _params(request, "res")
    f_res = _eco(d, h, s)
    tickets = _recortar(base, d, h, s)

    total = tickets.count()
    por_estado = dict(tickets.order_by().values_list("estado").annotate(n=Count("id")))
    abiertos = por_estado.get(Ticket.Estado.ABIERTO, 0)
    en_proceso = por_estado.get(Ticket.Estado.EN_PROCESO, 0)
    en_espera = por_estado.get(Ticket.Estado.EN_ESPERA, 0)
    por_confirmar = por_estado.get(Ticket.Estado.POR_CONFIRMAR, 0)
    cerrados = por_estado.get(Ticket.Estado.CERRADO, 0)

    tiempos = tickets.aggregate(
        resolucion=Avg(DURACION_RESOLUCION, filter=FILTRO_CON_RESOLUCION),
        respuesta=Avg(
            DURACION_PRIMERA_RESPUESTA, filter=FILTRO_CON_PRIMERA_RESPUESTA
        ),
    )
    tiempo_promedio_horas = _horas(tiempos["resolucion"])
    tiempo_respuesta_horas = _horas(tiempos["respuesta"])
    porcentaje_resueltos = round((cerrados / total) * 100) if total else 0

    base_res = _recortar(base, None, None, s)
    dias = [hoy - timedelta(days=i) for i in range(6, -1, -1)]
    por_dia = dict(
        base_res.filter(creado_en__date__gte=dias[0])
        .annotate(dia=TruncDate("creado_en"))
        .order_by()
        .values_list("dia")
        .annotate(total=Count("id"))
    )

    d, h, s = _params(request, "ten")
    meses_elegidos = _opcion(request, "ten_meses", {"3", "6", "12"})
    f_ten = _eco(None, None, s, meses=meses_elegidos)
    n_meses = int(meses_elegidos) if meses_elegidos else 6
    base_ten = _recortar(base, None, None, s)

    primer_mes = hoy.replace(day=1)
    meses = []
    for _ in range(n_meses):
        meses.append(primer_mes)
        primer_mes = (primer_mes - timedelta(days=1)).replace(day=1)
    meses.reverse()

    def _por_mes(campo):
        datos = (
            base_ten.filter(**{f"{campo}__date__gte": meses[0]})
            .annotate(mes=TruncMonth(campo))
            .order_by()
            .values_list("mes")
            .annotate(total=Count("id"))
        )
        return {m.date() if hasattr(m, "date") else m: n for m, n in datos}

    creados_mes = _por_mes("creado_en")
    cerrados_mes = _por_mes("cerrado_en")

    d, h, s = _params(request, "cat")
    area_id = _entero_get(request, "cat_area")
    f_cat = _eco(d, h, s, area=area_id)
    tickets_cat = _recortar(base, d, h, s)
    if area_id != "":
        tickets_cat = tickets_cat.filter(area_id=area_id)
    por_categoria = _resumen_por(tickets_cat, "categoria__nombre", "Sin categoría")

    d, h, s = _params(request, "are")
    categoria_id = _entero_get(request, "are_categoria")
    f_are = _eco(d, h, s, categoria=categoria_id)
    tickets_are = _recortar(base, d, h, s)
    if categoria_id != "":
        tickets_are = tickets_are.filter(categoria_id=categoria_id)
    por_area = _resumen_por(tickets_are, "area__nombre", "Sin área")

    d, h, s = _params(request, "suc")
    f_suc = _eco(d, h, None)
    por_sucursal = []
    if es_super:
        por_sucursal = _resumen_por(
            _recortar(base, d, h, None), "sucursal__nombre", "Sin sucursal"
        )

    d, h, s = _params(request, "per")
    rol_elegido = _opcion(request, "per_rol", {"ENCARGADO", "BECARIO"})
    f_per = _eco(d, h, s, rol=rol_elegido)
    tickets_per = _recortar(base, d, h, s)
    resueltos_qs = tickets_per.filter(
        resuelto_por__isnull=False,
        estado__in=[Ticket.Estado.POR_CONFIRMAR, Ticket.Estado.CERRADO],
    )
    if rol_elegido:
        resueltos_qs = resueltos_qs.filter(resuelto_por__rol=rol_elegido)
    resueltos_por_persona = list(
        resueltos_qs.order_by()
        .values("resuelto_por__nombre", "resuelto_por__rol")
        .annotate(
            resueltos=Count("id"),
            cerrados=Count("id", filter=Q(estado=Ticket.Estado.CERRADO)),
        )
        .order_by("-resueltos", "resuelto_por__nombre")
    )
    for fila in resueltos_por_persona:
        fila["rol"] = Usuario.Rol(fila["resuelto_por__rol"]).label

    top_solicitantes = list(
        tickets_per.order_by()
        .values("creado_por__nombre", "creado_por__area__nombre")
        .annotate(total=Count("id"))
        .order_by("-total", "creado_por__nombre")[:5]
    )

    d, h, s = _params(request, "sat")
    persona_id = _entero_get(request, "sat_persona")
    estrellas = _opcion(request, "sat_estrellas", {"1", "2", "3", "4", "5"})
    f_sat = _eco(d, h, s, persona=persona_id, estrellas=estrellas)
    satisfaccion = _resumen_satisfaccion(
        _recortar(base, d, h, s),
        es_super,
        persona_id if persona_id != "" else None,
        int(estrellas) if estrellas else None,
    )
    personas_sat = Usuario.objects.filter(
        pk__in=EncuestaSatisfaccion.objects.filter(ticket__in=base).values("atendido_por_id")
    ).order_by("nombre")
    if not es_super:
        personas_sat = personas_sat.exclude(rol=Usuario.Rol.SUPERADMIN)

    graficas = {
        "actividad": {
            "labels": [dateformat.format(x, "d-b") for x in dias],
            "data": [por_dia.get(x, 0) for x in dias],
        },
        "distribucion": {
            "labels": ["Abiertos", "En proceso", "Por confirmar", "Cerrados", "En espera"],
            "data": [abiertos, en_proceso, por_confirmar, cerrados, en_espera],
        },
        "categorias": _grafica_barras(por_categoria),
        "areas": _grafica_barras(por_area),
        "mensual": {
            "labels": [f"{MESES[m.month - 1]} {m.year}" for m in meses],
            "creados": [creados_mes.get(m, 0) for m in meses],
            "cerrados": [cerrados_mes.get(m, 0) for m in meses],
        },
    }

    return render(request, "dashboard/reportes.html", {
        "f": {
            "res": f_res,
            "ten": f_ten,
            "cat": f_cat,
            "are": f_are,
            "suc": f_suc,
            "per": f_per,
            "sat": f_sat,
        },
        "sucursales": Sucursal.objects.all() if es_super else None,
        "areas": Area.objects.visibles_para(request.user),
        "categorias": Categoria.objects.visibles_para(request.user),
        "personas_sat": personas_sat,
        "total": total,
        "abiertos": abiertos,
        "en_proceso": en_proceso,
        "en_espera": en_espera,
        "por_confirmar": por_confirmar,
        "cerrados": cerrados,
        "tiempo_promedio_horas": tiempo_promedio_horas,
        "tiempo_respuesta_horas": tiempo_respuesta_horas,
        "porcentaje_resueltos": porcentaje_resueltos,
        "graficas": graficas,
        "por_categoria": por_categoria,
        "por_area": por_area,
        "por_sucursal": por_sucursal,
        "resueltos_por_persona": resueltos_por_persona,
        "top_solicitantes": top_solicitantes,
        "satisfaccion": satisfaccion,
    })


def _local(fecha):
    """Excel no admite fechas con zona horaria: se pasa a hora local sin tzinfo."""
    return timezone.localtime(fecha).replace(tzinfo=None) if fecha else None


def _celda_segura(valor):
    """Quita caracteres que Excel no acepta."""
    if isinstance(valor, str):
        return ILLEGAL_CHARACTERS_RE.sub("", valor)
    return valor


def _escribir(hoja, fila, columna, valor, formato=None):
    celda = hoja.cell(row=fila, column=columna, value=_celda_segura(valor))
    if isinstance(valor, str):
        celda.data_type = "s"
        if valor[:1] in ("=", "+", "-", "@"):
            celda.quotePrefix = True
    if formato:
        celda.number_format = formato
    return celda


def _estilizar_encabezado(hoja, fila, columnas):
    relleno = PatternFill("solid", fgColor="1F4E78")
    for col in range(1, columnas + 1):
        celda = hoja.cell(row=fila, column=col)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = relleno
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


FORMATO_FECHA = "dd/mm/yyyy hh:mm"
ESTADOS_PENDIENTES = (
    Ticket.Estado.ABIERTO,
    Ticket.Estado.EN_PROCESO,
    Ticket.Estado.EN_ESPERA,
)


def _horas_entre(inicio, fin):
    if not inicio or not fin:
        return None
    return round((fin - inicio).total_seconds() / 3600, 1)


PALETA = ["2E75B6", "ED7D31", "70AD47", "FFC000", "7F7F7F", "9DC3E6", "C55A11", "A9D18E"]
FILAS_GRAFICO = 17


def _filas_de_grafico(alto):
    return int(alto / 0.5) + 2


def _reservar_espacio(hoja, fila_titulo, filas=FILAS_GRAFICO):
    faltan = fila_titulo + filas - hoja.max_row
    for _ in range(max(faltan, 0)):
        hoja.append([])


def _estilo_grafico(grafico, titulo, ancho, alto):
    grafico.title = titulo
    grafico.title.overlay = False
    grafico.width = ancho
    grafico.height = alto
    grafico.style = 2
    if grafico.legend is not None:
        grafico.legend.position = "b"


def _etiquetas(grafico, valor=True, porcentaje=False):
    grafico.dataLabels = DataLabelList()
    grafico.dataLabels.showVal = valor
    grafico.dataLabels.showPercent = porcentaje
    grafico.dataLabels.showCatName = False
    grafico.dataLabels.showSerName = False
    grafico.dataLabels.showLegendKey = False
    grafico.dataLabels.numFmt = "0%;;" if porcentaje else "0;;"


def _grafico_barras(hoja, titulo, fila_ini, fila_fin, columnas, ancla,
                    apilado=False, horizontal=True, limite=15):
    fila_fin = min(fila_fin, fila_ini + limite - 1)
    grafico = BarChart()
    grafico.type = "bar" if horizontal else "col"
    grafico.gapWidth = 60
    if apilado:
        grafico.grouping = "stacked"
        grafico.overlap = 100
    for col in columnas:
        grafico.add_data(
            Reference(hoja, min_col=col, min_row=fila_ini - 1, max_row=fila_fin),
            titles_from_data=True,
        )
    grafico.set_categories(Reference(hoja, min_col=1, min_row=fila_ini, max_row=fila_fin))
    for i, serie in enumerate(grafico.series):
        color = PALETA[i % len(PALETA)]
        serie.graphicalProperties.solidFill = color
        serie.graphicalProperties.line.solidFill = color
    if not apilado:
        _etiquetas(grafico)
        grafico.y_axis.majorGridlines = None
    grafico.x_axis.delete = False
    grafico.y_axis.delete = False
    grafico.y_axis.number_format = "0"
    if horizontal:
        grafico.x_axis.scaling.orientation = "maxMin"
        grafico.y_axis.crosses = "max"
    if len(columnas) == 1:
        grafico.legend = None
    cantidad = fila_fin - fila_ini + 1
    alto = max(7.5, min(26, 3 + cantidad * 0.9)) if horizontal else 8
    _estilo_grafico(grafico, titulo, 18, alto)
    hoja.add_chart(grafico, ancla)
    return _filas_de_grafico(alto)


def _grafico_pastel(hoja, titulo, fila_ini, fila_fin, ancla):
    grafico = PieChart()
    grafico.add_data(
        Reference(hoja, min_col=2, min_row=fila_ini - 1, max_row=fila_fin),
        titles_from_data=True,
    )
    grafico.set_categories(Reference(hoja, min_col=1, min_row=fila_ini, max_row=fila_fin))
    for i in range(fila_fin - fila_ini + 1):
        punto = DataPoint(idx=i)
        punto.graphicalProperties.solidFill = PALETA[i % len(PALETA)]
        grafico.series[0].dPt.append(punto)
    _etiquetas(grafico, valor=False, porcentaje=True)
    for i in range(fila_fin - fila_ini + 1):
        if not hoja.cell(row=fila_ini + i, column=2).value:
            grafico.dataLabels.dLbl.append(DataLabel(
                idx=i, showVal=False, showPercent=False, showCatName=False,
                showSerName=False, showLegendKey=False,
            ))
    _estilo_grafico(grafico, titulo, 14, 8)
    grafico.legend.position = "r"
    hoja.add_chart(grafico, ancla)
    return _filas_de_grafico(8)


def _hoja_tabla(wb, titulo, encabezados, filas, anchos, fechas=(), envolver=(), grafica=None):
    hoja = wb.create_sheet(titulo)
    hoja.append(encabezados)
    _estilizar_encabezado(hoja, 1, len(encabezados))
    for numero, valores in enumerate(filas, start=2):
        for col, valor in enumerate(valores, start=1):
            celda = _escribir(
                hoja, numero, col, valor, FORMATO_FECHA if col in fechas else None
            )
            celda.alignment = Alignment(vertical="top", wrap_text=col in envolver)
    for i, ancho in enumerate(anchos, start=1):
        hoja.column_dimensions[get_column_letter(i)].width = ancho
    hoja.row_dimensions[1].height = 32
    hoja.freeze_panes = "A2"
    if hoja.max_row > 1:
        hoja.auto_filter.ref = hoja.dimensions
    if grafica and hoja.max_row > 1:
        titulo_grafica, columnas, apilado = grafica
        _grafico_barras(
            hoja, titulo_grafica, 2, hoja.max_row, columnas,
            f"{get_column_letter(len(encabezados) + 2)}2", apilado=apilado,
        )
    return hoja


def _filas_resumen(grupos):
    return [
        [g["nombre"], g["total"], g["pendientes"], g["cerrados"],
         g["porcentaje"], g["horas"], g["horas_respuesta"]]
        for g in grupos
    ]


ENCABEZADOS_RESUMEN = [
    "Nombre", "Total", "Pendientes", "Cerrados", "% cerrados",
    "Horas promedio de resolución", "Horas promedio de primera respuesta",
]
ANCHOS_RESUMEN = [30, 10, 12, 10, 12, 20, 22]


def _hoja_agrupada(wb, base, titulo, campo, sin_valor):
    _hoja_tabla(
        wb, titulo, ENCABEZADOS_RESUMEN,
        _filas_resumen(_resumen_por(base, campo, sin_valor)),
        ANCHOS_RESUMEN,
        grafica=(f"Tickets {titulo.lower()}", (3, 4), True),
    )


def _hoja_por_persona(wb, base):
    personas = {}
    resueltos = (
        base.filter(
            resuelto_por__isnull=False,
            estado__in=[Ticket.Estado.POR_CONFIRMAR, Ticket.Estado.CERRADO],
        )
        .order_by()
        .values("resuelto_por", "resuelto_por__nombre")
        .annotate(
            resueltos=Count("id"),
            cerrados=Count("id", filter=Q(estado=Ticket.Estado.CERRADO)),
            promedio=Avg(DURACION_RESOLUCION, filter=FILTRO_CON_RESOLUCION),
        )
    )
    for fila in resueltos:
        personas[fila["resuelto_por"]] = {
            "nombre": fila["resuelto_por__nombre"],
            "resueltos": fila["resueltos"],
            "cerrados": fila["cerrados"],
            "horas": _horas(fila["promedio"]),
            "pendientes": 0,
        }
    pendientes = (
        base.filter(estado__in=ESTADOS_PENDIENTES, asignado_a__isnull=False)
        .order_by()
        .values("asignado_a", "asignado_a__nombre")
        .annotate(total=Count("id"))
    )
    for fila in pendientes:
        dato = personas.setdefault(
            fila["asignado_a"],
            {"nombre": fila["asignado_a__nombre"], "resueltos": 0,
             "cerrados": 0, "horas": None, "pendientes": 0},
        )
        dato["pendientes"] = fila["total"]
    ordenadas = sorted(
        personas.values(),
        key=lambda d: (-d["resueltos"], -d["pendientes"], d["nombre"]),
    )
    _hoja_tabla(
        wb, "Por persona",
        ["Persona", "Tickets resueltos", "De ellos, cerrados",
         "Pendientes asignados", "Horas promedio de resolución"],
        [[d["nombre"], d["resueltos"], d["cerrados"], d["pendientes"], d["horas"]]
         for d in ordenadas],
        [30, 16, 18, 20, 22],
        grafica=("Resueltos y pendientes por persona", (2, 4), False),
    )


def _hoja_resumen_general(wb, base, desde, hasta, con_sla, etiqueta="Creados"):
    ahora = timezone.now()
    por_estado = dict(
        base.order_by().values_list("estado").annotate(total=Count("id"))
    )
    tiempos = base.aggregate(
        resolucion=Avg(DURACION_RESOLUCION, filter=FILTRO_CON_RESOLUCION),
        respuesta=Avg(
            DURACION_PRIMERA_RESPUESTA, filter=FILTRO_CON_PRIMERA_RESPUESTA
        ),
    )
    estados_sla = [t.estado_sla for t in con_sla]
    cumplidos = estados_sla.count("Cumplido")
    incumplidos = estados_sla.count("Incumplido")
    resumen = wb.create_sheet("Resumen general")
    resumen.append(["Resumen general de tickets"])
    resumen["A1"].font = Font(bold=True, size=14)
    resumen.append(["Generado", _local(ahora)])
    resumen.cell(row=2, column=2).number_format = FORMATO_FECHA
    resumen.append([f"{etiqueta} desde", desde.isoformat() if desde else "Sin límite"])
    resumen.append([f"{etiqueta} hasta", hasta.isoformat() if hasta else "Sin límite"])
    resumen.append(["Total de tickets", sum(por_estado.values())])
    resumen.append([])
    resumen.append(["Tiempos", "Horas"])
    _estilizar_encabezado(resumen, resumen.max_row, 2)
    resumen.append(["Promedio de primera respuesta", _horas(tiempos["respuesta"]) or "—"])
    resumen.append(["Promedio de resolución", _horas(tiempos["resolucion"]) or "—"])
    resumen.append([])
    resumen.append(["Por estado", "Tickets"])
    _estilizar_encabezado(resumen, resumen.max_row, 2)
    fila_estado = resumen.max_row
    ini_estado = fila_estado + 1
    for valor, etiqueta_estado in Ticket.Estado.choices:
        resumen.append([etiqueta_estado, por_estado.get(valor, 0)])
    fin_estado = resumen.max_row
    if sum(por_estado.values()):
        filas_grafico = _grafico_pastel(
            resumen, "Tickets por estado", ini_estado, fin_estado, f"D{fila_estado}",
        )
        _reservar_espacio(resumen, fila_estado, filas_grafico)
    resumen.append([])
    resumen.append(["SLA", "Tickets"])
    _estilizar_encabezado(resumen, resumen.max_row, 2)
    fila_sla = resumen.max_row
    ini_sla = fila_sla + 1
    etiquetas_sla = ("En tiempo", "Por vencer", "Vencido", "Cumplido", "Incumplido")
    for etiqueta_sla in etiquetas_sla:
        resumen.append([etiqueta_sla, estados_sla.count(etiqueta_sla)])
    fin_sla = resumen.max_row
    resumen.append([
        "Cumplimiento (resueltos a tiempo)",
        f"{round(cumplidos / (cumplidos + incumplidos) * 100)} %"
        if (cumplidos + incumplidos) else "—",
    ])
    if sum(estados_sla.count(e) for e in etiquetas_sla):
        filas_grafico = _grafico_barras(
            resumen, "Estado del SLA", ini_sla, fin_sla, (2,), f"D{fila_sla}",
            horizontal=False,
        )
        _reservar_espacio(resumen, fila_sla, filas_grafico)
    meses = list(
        base.order_by()
        .annotate(mes=TruncMonth("creado_en"))
        .values("mes")
        .annotate(total=Count("id"))
        .order_by("mes")
    )[-12:]
    if meses:
        resumen.append([])
        resumen.append(["Tickets creados por mes", "Tickets"])
        _estilizar_encabezado(resumen, resumen.max_row, 2)
        fila_mes = resumen.max_row
        ini_mes = fila_mes + 1
        for fila in meses:
            mes = timezone.localtime(fila["mes"])
            resumen.append([f"{MESES[mes.month - 1]} {mes.year}", fila["total"]])
        fin_mes = resumen.max_row
        _grafico_barras(
            resumen, "Tickets creados por mes", ini_mes, fin_mes, (2,), f"D{fila_mes}",
            horizontal=False, limite=12,
        )
    resumen.column_dimensions["A"].width = 38
    resumen.column_dimensions["B"].width = 22
    resumen.column_dimensions["C"].width = 4
    wb.move_sheet(resumen, offset=-(len(wb.sheetnames) - 1))


def _agregar_hojas(wb, request, desde, hasta):
    ahora = timezone.now()
    base = _tickets_alcance(request)
    if desde:
        base = base.filter(creado_en__date__gte=desde)
    if hasta:
        base = base.filter(creado_en__date__lte=hasta)
    detalle = base.select_related(
        "area", "categoria", "sucursal", "creado_por", "asignado_a", "resuelto_por"
    )

    sin_resolver = detalle.filter(estado__in=ESTADOS_PENDIENTES).order_by(
        "sla_vence_en", "creado_en"
    )
    filas = [
        [
            t.pk, t.titulo, t.get_estado_display(),
            t.get_prioridad_display() or "Sin definir",
            t.categoria.nombre if t.categoria else "Sin categoría",
            t.area.nombre if t.area else "Sin área",
            t.sucursal.nombre if t.sucursal else "Sin sucursal",
            t.creado_por.nombre,
            t.asignado_a.nombre if t.asignado_a else "Sin asignar",
            _local(t.creado_en),
            round((ahora - t.creado_en).total_seconds() / 86400, 1),
            _local(t.sla_vence_en), t.estado_sla,
            "Sí" if t.escalado_en else "No",
        ]
        for t in sin_resolver
    ]
    _hoja_tabla(
        wb, "Sin resolver",
        ["ID", "Título", "Estado", "Prioridad", "Categoría", "Área", "Sucursal",
         "Solicitante", "Asignado a", "Fecha de creación", "Días abierto",
         "SLA vence", "Estado del SLA", "Escalado"],
        filas, [8, 34, 20, 12, 18, 20, 18, 24, 24, 18, 12, 18, 14, 10],
        fechas=(10, 12), envolver=(2,),
    )

    por_confirmar = detalle.filter(estado=Ticket.Estado.POR_CONFIRMAR).order_by(
        "resuelto_en"
    )
    filas = [
        [
            t.pk, t.titulo, t.creado_por.nombre, t.creado_por.correo,
            t.resuelto_por.nombre if t.resuelto_por else "",
            _local(t.resuelto_en),
            round((ahora - t.resuelto_en).total_seconds() / 86400, 1)
            if t.resuelto_en else None,
            "Sí" if t.recordatorio_cierre_en else "No",
            t.nota_resolucion,
        ]
        for t in por_confirmar
    ]
    _hoja_tabla(
        wb, "Por confirmar",
        ["ID", "Título", "Solicitante", "Correo del solicitante", "Resuelto por",
         "Fecha de resolución", "Días esperando confirmación",
         "Recordatorio enviado", "Nota de resolución"],
        filas, [8, 34, 24, 28, 22, 18, 16, 14, 50],
        fechas=(6,), envolver=(2, 9),
    )

    con_sla = list(detalle.filter(sla_vence_en__isnull=False).order_by("sla_vence_en"))
    filas = []
    for t in con_sla:
        fin = t.resuelto_en or ahora
        retraso = _horas_entre(t.sla_vence_en, fin)
        filas.append([
            t.pk, t.titulo, t.get_prioridad_display(), t.get_estado_display(),
            t.asignado_a.nombre if t.asignado_a else "Sin asignar",
            _local(t.prioridad_en), _local(t.sla_vence_en), _local(t.resuelto_en),
            t.estado_sla, max(retraso, 0) if retraso is not None else 0,
        ])
    _hoja_tabla(
        wb, "SLA",
        ["ID", "Título", "Prioridad", "Estado", "Asignado a",
         "Prioridad definida el", "SLA vence", "Fecha de resolución",
         "Estado del SLA", "Horas de retraso"],
        filas, [8, 34, 12, 20, 24, 18, 18, 18, 14, 14],
        fechas=(6, 7, 8), envolver=(2,),
    )


@admin_required
def exportar_resueltos(request):
    """Descarga en Excel los tickets resueltos (cerrados) con todos sus datos.
    Se puede acotar por fecha de cierre con ?desde=AAAA-MM-DD&hasta=AAAA-MM-DD."""
    desde = _fecha_get(request, "desde")
    hasta = _fecha_get(request, "hasta")

    tickets = (
        _tickets_alcance(request).filter(estado=Ticket.Estado.CERRADO)
        .select_related(
            "area", "categoria", "creado_por", "creado_por__area",
            "creado_por__puesto", "resuelto_por",
        )
        .annotate(num_adjuntos=Count("adjuntos"))
        .order_by("-cerrado_en", "-id")
    )
    if desde:
        tickets = tickets.filter(cerrado_en__date__gte=desde)
    if hasta:
        tickets = tickets.filter(cerrado_en__date__lte=hasta)

    wb = Workbook()
    hoja = wb.active
    hoja.title = "Tickets resueltos"

    encabezados = [
        "ID", "Título", "Descripción", "Nº de serie / Service Tag",
        "Área (departamento)", "Categoría", "Estado",
        "Solicitante", "Correo del solicitante", "Área del solicitante", "Puesto del solicitante",
        "Fecha de creación", "Fecha de resolución", "Fecha de cierre",
        "Horas hasta resolver", "Horas hasta el cierre",
        "Resuelto por", "Forma de cierre", "Nota de resolución", "Adjuntos",
    ]
    hoja.append(encabezados)
    _estilizar_encabezado(hoja, 1, len(encabezados))

    formato_fecha = "dd/mm/yyyy hh:mm"
    resumen_area, resumen_categoria = {}, {}
    suma_horas, con_horas = 0.0, 0

    for fila, t in enumerate(tickets, start=2):
        horas_resolver = (
            round((t.resuelto_en - t.creado_en).total_seconds() / 3600, 1)
            if t.resuelto_en else None
        )
        horas_cierre = (
            round((t.cerrado_en - t.creado_en).total_seconds() / 3600, 1)
            if t.cerrado_en else None
        )
        if horas_resolver is not None:
            suma_horas += horas_resolver
            con_horas += 1

        if t.justificacion_cierre:
            forma_cierre = "Cerrado por el administrador"
        else:
            forma_cierre = "Confirmado por el usuario"

        solicitante = t.creado_por
        valores = [
            t.pk, t.titulo, t.descripcion, t.numero_serie,
            t.area.nombre if t.area else "Sin área",
            t.categoria.nombre if t.categoria else "Sin categoría",
            t.get_estado_display(),
            solicitante.nombre, solicitante.correo,
            solicitante.area.nombre if solicitante.area else "",
            solicitante.puesto.nombre if solicitante.puesto else "",
            _local(t.creado_en), _local(t.resuelto_en), _local(t.cerrado_en),
            horas_resolver, horas_cierre,
            t.resuelto_por.nombre if t.resuelto_por else "", forma_cierre,
            t.nota_resolucion, t.num_adjuntos,
        ]

        for col, valor in enumerate(valores, start=1):
            formato = formato_fecha if col in (12, 13, 14) else None
            celda = _escribir(hoja, fila, col, valor, formato)
            if col in (2, 3, 19):
                celda.alignment = Alignment(wrap_text=True, vertical="top")
            else:
                celda.alignment = Alignment(vertical="top")

        resumen_area[valores[4]] = resumen_area.get(valores[4], 0) + 1
        resumen_categoria[valores[5]] = resumen_categoria.get(valores[5], 0) + 1

    anchos = [8, 32, 50, 22, 20, 18, 12, 24, 28, 20, 20, 18, 18, 18, 12, 12, 22, 28, 50, 10]
    for i, ancho in enumerate(anchos, start=1):
        hoja.column_dimensions[get_column_letter(i)].width = ancho
    hoja.row_dimensions[1].height = 32
    hoja.freeze_panes = "C2"
    hoja.auto_filter.ref = hoja.dimensions

    _agregar_hojas(wb, request, desde, hasta)

    resumen = wb.create_sheet("Resumen resueltos")
    total = sum(resumen_area.values())
    resumen.append(["Resumen de tickets resueltos"])
    resumen["A1"].font = Font(bold=True, size=14)
    resumen.append(["Generado", _local(timezone.now())])
    resumen.cell(row=2, column=2).number_format = formato_fecha
    resumen.append(["Cierre desde", desde.isoformat() if desde else "Sin límite"])
    resumen.append(["Cierre hasta", hasta.isoformat() if hasta else "Sin límite"])
    resumen.append(["Total de tickets", total])
    resumen.append([
        "Horas promedio hasta resolver",
        round(suma_horas / con_horas, 1) if con_horas else "—",
    ])
    for titulo, datos in (
        ("Por área (departamento)", resumen_area),
        ("Por categoría", resumen_categoria),
    ):
        resumen.append([])
        resumen.append([titulo, "Tickets"])
        _estilizar_encabezado(resumen, resumen.max_row, 2)
        fila_titulo = resumen.max_row
        inicio_datos = fila_titulo + 1
        for nombre, cantidad in sorted(datos.items(), key=lambda x: (-x[1], x[0])):
            resumen.append([_celda_segura(nombre), cantidad])
        if resumen.max_row >= inicio_datos:
            filas_grafico = _grafico_barras(
                resumen, f"Tickets resueltos {titulo.lower()}", inicio_datos,
                resumen.max_row, (2,), f"D{fila_titulo}",
            )
            _reservar_espacio(resumen, fila_titulo, filas_grafico)
    resumen.column_dimensions["A"].width = 34
    resumen.column_dimensions["B"].width = 22
    resumen.column_dimensions["C"].width = 4

    salida = BytesIO()
    wb.save(salida)

    nombre = f"reporte_tickets_{timezone.localdate().isoformat()}.xlsx"
    respuesta = HttpResponse(
        salida.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}"'
    return respuesta


def _fecha_valor(texto):
    try:
        return parse_date((texto or "").strip())
    except ValueError:
        return None


def _contexto_avanzado(request, seleccion, extras, datos):
    sucursales = Sucursal.objects.order_by("nombre") if request.user.es_superadmin else []
    return {
        "grupos": [
            (grupo, [c for c in CAMPOS if c.grupo == grupo]) for grupo in GRUPOS_CAMPOS
        ],
        "hojas_extra": [
            h for h in HOJAS_EXTRA if request.user.es_superadmin or not h.solo_superadmin
        ],
        "opciones_estado": OPCIONES_ESTADO,
        "opciones_fecha": OPCIONES_FECHA,
        "sucursales": sucursales,
        "seleccion": seleccion,
        "extras_seleccionados": extras,
        "datos": datos,
        "total_campos": len(CAMPOS),
    }


@admin_required
def exportar_avanzado(request):
    if request.method != "POST":
        return render(
            request,
            "dashboard/exportar_avanzado.html",
            _contexto_avanzado(
                request, CAMPOS_PREDETERMINADOS, ["resumen"], {"campos_fecha": ["creado_en"]}
            ),
        )

    datos = {
        "desde": request.POST.get("desde", ""),
        "hasta": request.POST.get("hasta", ""),
        "campos_fecha": request.POST.getlist("campo_fecha"),
        "estado": request.POST.get("estado", ""),
        "sucursal": request.POST.get("sucursal", ""),
    }
    claves = [c.clave for c in CAMPOS if c.clave in set(request.POST.getlist("campos"))]
    extras = [
        h.clave for h in HOJAS_EXTRA
        if h.clave in set(request.POST.getlist("hojas"))
        and (request.user.es_superadmin or not h.solo_superadmin)
    ]
    if not claves:
        messages.error(request, "Selecciona al menos un campo para descargar.")
        return render(
            request,
            "dashboard/exportar_avanzado.html",
            _contexto_avanzado(request, claves, extras, datos),
        )

    campos_fecha = [c for c, _ in OPCIONES_FECHA if c in datos["campos_fecha"]] or ["creado_en"]
    desde = _fecha_valor(datos["desde"])
    hasta = _fecha_valor(datos["hasta"])
    if desde and hasta and desde > hasta:
        desde, hasta = hasta, desde

    base = Ticket.objects.all()
    if request.user.es_superadmin:
        sucursal_id = entero_positivo(datos["sucursal"])
        if sucursal_id is not None:
            base = base.filter(sucursal_id=sucursal_id)
    else:
        base = base.filter(sucursal_id=request.user.sucursal_id)
    if datos["estado"] == "PENDIENTES":
        base = base.filter(estado__in=ESTADOS_PENDIENTES)
    elif datos["estado"] in Ticket.Estado.values:
        base = base.filter(estado=datos["estado"])
    if desde or hasta:
        filtro_fechas = Q()
        for campo in campos_fecha:
            condicion = Q(**{f"{campo}__isnull": False})
            if desde:
                condicion &= Q(**{f"{campo}__date__gte": desde})
            if hasta:
                condicion &= Q(**{f"{campo}__date__lte": hasta})
            filtro_fechas |= condicion
        base = base.filter(filtro_fechas)

    tickets = (
        base.select_related(
            "area", "categoria", "sucursal", "creado_por", "creado_por__area",
            "creado_por__puesto", "asignado_a", "resuelto_por", "escalado_por",
            "encuesta",
        )
        .annotate(
            num_adjuntos=Count("adjuntos", distinct=True),
            num_comentarios=Count("comentarios", distinct=True),
        )
        .order_by("-creado_en", "-id")
    )

    campos = [CAMPOS_POR_CLAVE[clave] for clave in claves]
    ahora = timezone.now()
    filas = [[c.valor(t, ahora) for c in campos] for t in tickets]

    wb = Workbook()
    wb.remove(wb.active)
    _hoja_tabla(
        wb, "Tickets",
        [c.etiqueta for c in campos],
        filas,
        [c.ancho for c in campos],
        fechas=tuple(i for i, c in enumerate(campos, start=1) if c.tipo == "fecha"),
        envolver=tuple(i for i, c in enumerate(campos, start=1) if c.tipo == "largo"),
    )

    if "categoria" in extras:
        _hoja_agrupada(wb, base, "Por categoría", "categoria__nombre", "Sin categoría")
    if "area" in extras:
        _hoja_agrupada(wb, base, "Por área", "area__nombre", "Sin área")
    if "sucursal" in extras:
        _hoja_agrupada(wb, base, "Por sucursal", "sucursal__nombre", "Sin sucursal")
    if "persona" in extras:
        _hoja_por_persona(wb, base)
    if "resumen" in extras:
        con_sla = list(base.filter(sla_vence_en__isnull=False))
        _hoja_resumen_general(
            wb, base, desde, hasta, con_sla,
            " / ".join(ETIQUETAS_FECHA[c] for c in campos_fecha),
        )

    salida = BytesIO()
    wb.save(salida)
    nombre = f"reporte_tickets_personalizado_{timezone.localdate().isoformat()}.xlsx"
    respuesta = HttpResponse(
        salida.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}"'
    return respuesta