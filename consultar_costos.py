from decimal import Decimal
import json

import oci
from datetime import datetime, timedelta, timezone

# Cargar credenciales
config = oci.config.from_file()

# Crear el cliente de Usage API
client = oci.usage_api.UsageapiClient(config)


# Consultar costos de Oracle
def consultar_costos(fecha_inicio, fecha_fin, granularidad="DAILY"):

    # Validar granularidad soportada
    if granularidad not in ("DAILY", "MONTHLY"):
        raise ValueError("Granularidad no soportada")

    # Convertir fechas a objetos datetime en UTC
    f_inicio = datetime.strptime(fecha_inicio, "%Y-%m-%d").replace(tzinfo=timezone.utc)

    f_fin = datetime.strptime(fecha_fin, "%Y-%m-%d").replace(
        tzinfo=timezone.utc
    ) + timedelta(days=1)

    # Validar intervalo de fechas
    if f_inicio >= f_fin:
        raise ValueError("El intervalo de fechas no es válido")

    # Validar restricciones de la granularidad diaria
    if granularidad == "DAILY":
        if (f_fin - f_inicio).days > 90:
            raise ValueError("La granularidad DAILY permite un máximo de 90 días")

    # Validar restricciones de la granularidad mensual
    if granularidad == "MONTHLY":
        # Validar que se consulten meses completos
        if f_inicio.day != 1 or f_fin.day != 1:
            raise ValueError("La granularidad MONTHLY requiere meses completos")

        # Validar un periodo máximo de 12 meses
        if f_fin > f_inicio.replace(year=f_inicio.year + 1):
            raise ValueError("La granularidad MONTHLY permite un máximo de 12 meses")

    # Construir la petición
    request = oci.usage_api.models.RequestSummarizedUsagesDetails(
        tenant_id=config["tenancy"],
        time_usage_started=f_inicio,
        time_usage_ended=f_fin,
        granularity=granularidad,
        query_type="COST",
        group_by=["service"],
    )

    # Consumir API Oracle y recuperar la primera página
    response = client.request_summarized_usages(request)

    # Almacenar los registros de la primera página
    registros = list(response.data.items)

    # Recuperar páginas adicionales
    while response.headers.get("opc-next-page"):

        response = client.request_summarized_usages(
            request, page=response.headers["opc-next-page"]
        )

        # Agregar los nuevos registros
        registros.extend(response.data.items)

    # Retornar todos los registros recuperados
    return registros


# Procesar y agrupar los costos
def procesar_costos(registros, fecha_inicio, fecha_fin, granularidad="DAILY"):

    # Validar granularidad de los registros
    if granularidad not in ("DAILY", "MONTHLY"):
        raise ValueError("Granularidad no soportada")

    # Inicializar el costo total
    cero = Decimal("0")
    costo_total = cero

    # Inicializar agrupación general por servicio
    costo_por_servicio = {}

    # Inicializar agrupaciones diarias
    costo_por_dia = {}
    costo_diario_por_servicio = {}

    # Inicializar agrupaciones mensuales
    costo_por_mes = {}
    costo_mensual_por_servicio = {}

    # Inicializar agrupaciones anuales
    costo_por_anio = {}
    costo_anual_por_servicio = {}

    # Obtener las monedas de los registros
    monedas = {registro.currency for registro in registros}

    # Validar que todos los registros tengan la misma moneda
    if len(monedas) > 1:
        raise ValueError("No se pueden sumar monedas diferentes")

    # Obtener la moneda de la consulta
    moneda = next(iter(monedas), None)

    # Procesar todos los registros
    for registro in registros:

        # Obtener servicio y costo del registro
        servicio = registro.service
        costo = Decimal(str(registro.computed_amount))

        # Obtener fecha, mes y año del registro
        fecha = registro.time_usage_started.date().isoformat()
        mes = fecha[:7]
        anio = fecha[:4]

        # Acumular el costo total
        costo_total += costo

        # Agrupar costo general por servicio
        costo_por_servicio[servicio] = costo_por_servicio.get(servicio, cero) + costo

        # Procesar agrupaciones diarias únicamente con DAILY
        if granularidad == "DAILY":

            # Construir clave compuesta por fecha y servicio
            clave_diaria = (fecha, servicio)

            # Agrupar costo total por día
            costo_por_dia[fecha] = costo_por_dia.get(fecha, cero) + costo

            # Agrupar costo diario por servicio
            costo_diario_por_servicio[clave_diaria] = (
                costo_diario_por_servicio.get(clave_diaria, cero) + costo
            )

        # Construir clave compuesta por mes y servicio
        clave_mensual = (mes, servicio)

        # Agrupar costo total por mes
        costo_por_mes[mes] = costo_por_mes.get(mes, cero) + costo

        # Agrupar costo mensual por servicio
        costo_mensual_por_servicio[clave_mensual] = (
            costo_mensual_por_servicio.get(clave_mensual, cero) + costo
        )

        # Construir clave compuesta por año y servicio
        clave_anual = (anio, servicio)

        # Agrupar costo total por año
        costo_por_anio[anio] = costo_por_anio.get(anio, cero) + costo

        # Agrupar costo anual por servicio
        costo_anual_por_servicio[clave_anual] = (
            costo_anual_por_servicio.get(clave_anual, cero) + costo
        )

    # Construir lista de servicios ordenados de mayor a menor costo
    servicios = []

    for nombre, costo in sorted(
        costo_por_servicio.items(), key=lambda item: item[1], reverse=True
    ):

        # Calcular el porcentaje del servicio respecto al costo total
        porcentaje = costo / costo_total * 100 if costo_total else cero

        # Agregar el servicio a la lista de resultados
        servicios.append(
            {
                "nombre": nombre,
                "costo": float(round(costo, 2)),
                "porcentaje": float(round(porcentaje, 2)),
            }
        )

    # Construir la respuesta final
    return {
        "fechaInicio": fecha_inicio,
        "fechaFin": fecha_fin,
        "granularidad": granularidad,
        "moneda": moneda,
        # Indicadores generales
        "costoTotal": float(round(costo_total, 2)) if registros else None,
        "totalServicios": len(servicios),
        "servicios": servicios,
        # Costos agrupados por día
        "costosPorDia": [
            {"fecha": fecha, "costo": float(round(costo, 2))}
            for fecha, costo in sorted(costo_por_dia.items())
        ],
        # Costos agrupados por día y servicio
        "costoDiarioPorServicio": [
            {"fecha": fecha, "servicio": servicio, "costo": float(round(costo, 2))}
            for (fecha, servicio), costo in sorted(costo_diario_por_servicio.items())
        ],
        # Costos agrupados por mes
        "costosPorMes": [
            {"mes": mes, "costo": float(round(costo, 2))}
            for mes, costo in sorted(costo_por_mes.items())
        ],
        # Costos agrupados por mes y servicio
        "costoMensualPorServicio": [
            {"mes": mes, "servicio": servicio, "costo": float(round(costo, 2))}
            for (mes, servicio), costo in sorted(costo_mensual_por_servicio.items())
        ],
        # Costos agrupados por año
        "costosPorAnio": [
            {"anio": anio, "costo": float(round(costo, 2))}
            for anio, costo in sorted(costo_por_anio.items())
        ],
        # Costos agrupados por año y servicio
        "costoAnualPorServicio": [
            {"anio": anio, "servicio": servicio, "costo": float(round(costo, 2))}
            for (anio, servicio), costo in sorted(costo_anual_por_servicio.items())
        ],
    }


# Prueba local
if __name__ == "__main__":

    # Definir parámetros de consulta
    fecha_inicio = "2026-12-01"
    # fecha_fin = "2026-11-30"
    fecha_fin = "2026-12-26"
    granularidad = "DAILY"

    # Consultar registros de Oracle
    registros = consultar_costos(fecha_inicio, fecha_fin, granularidad)

    # Procesar los registros recuperados
    resultado = procesar_costos(registros, fecha_inicio, fecha_fin, granularidad)

    # Exportar respuesta a un archivo JSON
    with open("costos_oci.json", "w", encoding="utf-8") as archivo:

        json.dump(resultado, archivo, indent=4, ensure_ascii=False)

    # Mostrar resultado de la ejecución
    print(f"Registros recuperados: {len(registros)}")
    print("Archivo generado correctamente: costos_oci.json")
