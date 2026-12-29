from decimal import Decimal
import json

import oci
from datetime import datetime, timedelta, timezone

# Cargar credenciales
config = oci.config.from_file()

# Crear el cliente de Usage API
client = oci.usage_api.UsageapiClient(config)


# Construir la peticion
def consultar_costos(fecha_inicio, fecha_fin):

    # Convertir fechas a objetos datetime
    f_inicio = datetime.fromisoformat(fecha_inicio).replace(tzinfo=timezone.utc)
    f_fin = datetime.fromisoformat(fecha_fin).replace(tzinfo=timezone.utc) + timedelta(
        days=1
    )

    # Construir la peticion
    request = oci.usage_api.models.RequestSummarizedUsagesDetails(
        tenant_id=config["tenancy"],
        time_usage_started=f_inicio,
        time_usage_ended=f_fin,
        granularity="DAILY",
        query_type="COST",
        group_by=["service"],
    )

    # Consumir API Oracle
    response = client.request_summarized_usages(request)
    registros = list(response.data.items)

    while response.headers.get("opc-next-page"):
        response = client.request_summarized_usages(
            request, page=response.headers["opc-next-page"]
        )

        registros.extend(response.data.items)

    # return response.data
    # print(f"Registros: {registros}")
    return registros



def procesar_costos(registros, fecha_inicio, fecha_fin):

    cero = Decimal("0")
    costo_total = cero

    costo_por_servicio = {}
    costo_por_dia = {}
    costo_por_mes = {}
    costo_por_anio = {}
    costo_diario_por_servicio = {}
    costo_mensual_por_servicio = {}
    costo_anual_por_servicio = {}

    # Validar moneda
    monedas = {registro.currency for registro in registros}

    if len(monedas) > 1:
        raise ValueError("No se pueden sumar monedas diferentes")

    moneda = next(iter(monedas), None)

    # Procesar todos los registros
    for registro in registros:

        servicio = registro.service
        costo = Decimal(str(registro.computed_amount))

        fecha = registro.time_usage_started.date().isoformat()
        mes = fecha[:7]
        anio = fecha[:4]

        costo_total += costo

        clave_diaria = (fecha, servicio)
        clave_mensual = (mes, servicio)
        clave_anual = (anio, servicio)

        costo_por_servicio[servicio] = (
            costo_por_servicio.get(servicio, cero) + costo
        )

        costo_por_dia[fecha] = (
            costo_por_dia.get(fecha, cero) + costo
        )

        costo_por_mes[mes] = (
            costo_por_mes.get(mes, cero) + costo
        )

        costo_por_anio[anio] = (
            costo_por_anio.get(anio, cero) + costo
        )

        costo_diario_por_servicio[clave_diaria] = (
            costo_diario_por_servicio.get(
                clave_diaria, cero
            ) + costo
        )

        costo_mensual_por_servicio[clave_mensual] = (
            costo_mensual_por_servicio.get(
                clave_mensual, cero
            ) + costo
        )

        costo_anual_por_servicio[clave_anual] = (
            costo_anual_por_servicio.get(
                clave_anual, cero
            ) + costo
        )

    # Construir servicios ordenados por costo
    servicios = []

    for nombre, costo in sorted(
        costo_por_servicio.items(),
        key=lambda item: item[1],
        reverse=True
    ):

        porcentaje = (
            costo / costo_total * 100 if costo_total else cero
        )

        servicios.append({
            "nombre": nombre,
            "costo": float(round(costo, 2)),
            "porcentaje": float(round(porcentaje, 2))
        })

    
    # Construir la respuesta final
    return {
        "fechaInicio": fecha_inicio,
        "fechaFin": fecha_fin,
        "moneda": moneda,
        "costoTotal": float(round(costo_total, 2)) if registros else None,
        "totalServicios": len(servicios),
        "servicios": servicios,

        "costosPorDia": [
            {
                "fecha": fecha,
                "costo": float(round(costo, 2))
            }
            for fecha, costo in sorted(costo_por_dia.items())
        ],

        "costoDiarioPorServicio": [
            {
                "fecha": fecha,
                "servicio": servicio,
                "costo": float(round(costo, 2))
            }
            for (fecha, servicio), costo in sorted(
                costo_diario_por_servicio.items()
            )
        ],

        "costosPorMes": [
            {
                "mes": mes,
                "costo": float(round(costo, 2))
            }
            for mes, costo in sorted(costo_por_mes.items())
        ],

        "costoMensualPorServicio": [
            {
                "mes": mes,
                "servicio": servicio,
                "costo": float(round(costo, 2))
            }
            for (mes, servicio), costo in sorted(
                costo_mensual_por_servicio.items()
            )
        ],

        "costosPorAnio": [
            {
                "anio": anio,
                "costo": float(round(costo, 2))
            }
            for anio, costo in sorted(costo_por_anio.items())
        ],

        "costoAnualPorServicio": [
            {
                "anio": anio,
                "servicio": servicio,
                "costo": float(round(costo, 2))
            }
            for (anio, servicio), costo in sorted(
                costo_anual_por_servicio.items()
            )
        ]
    }


# Prueba local
fecha_inicio = "2025-12-01"
fecha_fin = "2026-12-01"

registros = consultar_costos(fecha_inicio, fecha_fin)

resultado = procesar_costos(
    registros,
    fecha_inicio,
    fecha_fin
)

# Exportar respuesta
with open("costos_oci.json", "w", encoding="utf-8") as archivo:
    json.dump(resultado, archivo, indent=4, ensure_ascii=False)

print("Archivo generado correctamente: costos_oci.json")