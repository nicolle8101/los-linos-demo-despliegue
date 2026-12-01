"""15 variables de inferencia a partir de OLTP comprobable, sin usar el Excel como pagos.

Se usa el mismo perfil temporal que muestra la interfaz para evitar discrepancias.
"""
from __future__ import annotations
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy.orm import Session
from .models import PedidoCredito, ClienteComercial, VueltaReparto
from .services import soles, now_lima
from .credit_profile import credit_profile
from .credit_quality import feature_quality
from .payment_agreements import evaluation_modality
from .oe1_contract import validate_categories

FERIADOS_FIJOS = {(1,1),(5,1),(6,7),(6,29),(7,23),(7,28),(7,29),
                  (8,6),(8,30),(10,8),(11,1),(12,8),(12,9),(12,25)}

def pascua(anio: int) -> date:
    a=anio%19;b=anio//100;c=anio%100;d=b//4;e=b%4;f=(b+8)//25
    g=(b-f+1)//3;h=(19*a+b-d-g+15)%30;i=c//4;k=c%4
    l=(32+2*e+2*i-h-k)%7;m=(a+11*h+22*l)//451
    mes=(h+l-7*m+114)//31;dia=(h+l-7*m+114)%31+1
    return date(anio,mes,dia)

def calendar_values(day: date):
    holy = pascua(day.year)
    holiday = (day.month,day.day) in FERIADOS_FIJOS or day in {holy-timedelta(days=3),holy-timedelta(days=2)}
    weekend_or_holiday = int(day.weekday()>=5 or holiday)
    school = int(not weekend_or_holiday and day.month not in (1,2) and
                 not(day.month==3 and day.day<10) and not(day.month==12 and day.day>20) and
                 not(day.month==7 and day.day>=22) and not(day.month==8 and day.day<=4))
    season={1:'Verano',2:'Verano',3:'Verano',4:'Otono',5:'Otono',6:'Otono',
            7:'Invierno',8:'Invierno',9:'Invierno',10:'Primavera',11:'Primavera',12:'Primavera'}[day.month]
    return weekend_or_holiday,school,season

class InsufficientHistory(ValueError):
    """La evaluación no es segura o no tiene información suficiente."""


def diagnosticar_evaluacion(db: Session, order: PedidoCredito, today: date | None = None) -> dict:
    """Verificación de elegibilidad sin invocar ML ni escribir en la base de datos.

    La fecha OLTP del pedido NO almacena hora. En modo predictivo no se usan
    pedidos con la misma fecha de despacho del pedido evaluado porque su orden
    temporal real no es comprobable.
    """
    now = now_lima()
    day = today or now.date()
    blocks: list[str] = []
    warnings: list[str] = []
    client = db.get(ClienteComercial, order.id_cliente)
    route = db.get(VueltaReparto, order.id_vuelta)
    result = {
        "id_pedido": order.id_pedido,
        "id_cliente": order.id_cliente,
        "fecha_corte": now.isoformat(timespec="seconds"),
        "fecha_despacho": order.fecha_despacho.isoformat(),
        "evaluable": False,
        "bloqueos": blocks,
        "advertencias": warnings,
        "resumen_credito": None,
        "variables_crudas": None,
        "trazabilidad": None,
        "calidad_datos": None,
        "contexto_modalidad_cobro": None,
    }
    if not client:
        blocks.append("El cliente registrado en el pedido no existe.")
    if not route:
        blocks.append("La vuelta de reparto registrada no existe.")
    if blocks:
        return result
    modality_context = evaluation_modality(order, client.modalidad_cobro)
    selected_modality = modality_context['modalidad_cobro_usada']
    result['contexto_modalidad_cobro'] = modality_context
    warnings.append(modality_context['advertencia'])

    if not client.estado_activo:
        blocks.append("Cliente inactivo: no se permiten nuevas evaluaciones hasta su reactivación.")

    if order.estado_operativo == "CANCELADO":
        blocks.append("Pedido cancelado: no puede generar evaluaciones nuevas.")
    elif order.estado_operativo == "DESPACHADO":
        blocks.append("Pedido ya confirmado como despachado: no corresponde una nueva predicción previa al despacho.")
    elif order.estado_operativo == "SIN_VERIFICAR":
        blocks.append("Pedido anterior a Fase 7C: no existe verificación de despacho. No modificar ni evaluar sin evidencia.")
    if order.fecha_despacho < day:
        blocks.append("El pedido tiene fecha de despacho anterior al corte actual. Use la consulta histórica para reproducciones retrospectivas.")
    if order.fecha_vencimiento < order.fecha_despacho:
        blocks.append("La fecha de vencimiento no puede ser anterior al despacho.")
    if order.cantidad_panes <= 0:
        blocks.append("La cantidad de panes debe ser positiva.")

    amount = soles(Decimal(order.monto_total_soles))
    expected = soles(Decimal(order.cantidad_panes) * Decimal(client.tarifa_unitaria))
    if amount != expected:
        blocks.append("El importe guardado del pedido no coincide con la tarifa actual del cliente. No se reconstruirá una tarifa pasada inexistente.")
    if amount <= 0:
        blocks.append("El importe del pedido debe ser positivo.")

    # OneHotEncoder usa handle_unknown="ignore": si un valor no existe en OE1,
    # transform() NO lanza un error. Por eso validamos explicitamente antes de ML.
    blocks.extend(validate_categories({
        'estacion_anio': calendar_values(order.fecha_despacho)[2],
        'segmento_b2b': client.segmento_b2b,
        'vuelta_reparto': route.nombre_vuelta,
        'modalidad_cobro': selected_modality,
    }, operational=True))
    if client.antiguedad_meses is None or client.antiguedad_meses < 0:
        blocks.append("La antigüedad del cliente debe ser un número de meses no negativo.")
    if client.segmento_b2b == "Colegio" and route.nombre_vuelta != "Turno_Colegios":
        warnings.append("Los colegios figuran con Turno_Colegios en parte del conjunto de entrenamiento; la operación actual usa una de las tres vueltas reales. No se ha validado esta diferencia de distribución.")
    if client.nombre_comercial.startswith("CLI-"):
        warnings.append("Si la tarifa o antigüedad se importó del consolidado 2024–2025, confirme que sigue vigente antes de emplearla operativamente.")

    try:
        profile = credit_profile(db, client, as_of=now, target=order, strict_before_dispatch=True)
    except ValueError as exc:
        blocks.append(str(exc))
        return result

    result["calidad_datos"] = {"perfil": profile["calidad_indicadores"], "variables": None}
    available = soles(Decimal(str(profile["credito_disponible_soles"])))
    outstanding = soles(Decimal(str(profile["saldo_pendiente_soles"])))
    limit = soles(Decimal(client.linea_credito_max))
    result["resumen_credito"] = {
        "linea_credito_soles": float(limit),
        "saldo_anterior_soles": float(outstanding),
        "credito_disponible_soles": float(available),
        "importe_pedido_soles": float(amount),
        "saldo_proyectado_soles": float(outstanding + amount),
        "pedidos_previos_comprobables": profile["pedidos_registrados"],
        "pedidos_liquidados": profile["pedidos_liquidados"],
        "pedidos_mismo_dia_excluidos": profile["pedidos_mismo_dia_excluidos"],
        "pagos_incompletos_3m": profile["pagos_incompletos_3m"],
        "dias_atraso_previos": profile["dias_atraso_previos"],
    }
    if not profile["historial_suficiente_para_modelo"]:
        blocks.append(profile["razon_no_evaluable"] or "No hay historial operativo suficiente.")
    if amount > available:
        blocks.append(f"El pedido de S/ {amount:.2f} supera el crédito disponible S/ {available:.2f}. Requiere regularizar o revisar la línea antes de predecir; no se autoriza automáticamente.")
    without_confirmed = (profile["pedidos_sin_despacho"] +
                         profile["pedidos_despacho_no_verificado"])
    if without_confirmed:
        warnings.append(
            f"Hay {without_confirmed} antecedente(s) sin despacho confirmado. "
            "Sus saldos y atrasos son exposición operativa, NO mora de entregas comprobadas. "
            "Esta evaluación es técnica y no debe utilizarse para crédito comercial "
            "sin verificar las entregas y las definiciones de OE1."
        )
    if profile["pedidos_mismo_dia_excluidos"]:
        warnings.append(f"Se excluyeron {profile['pedidos_mismo_dia_excluidos']} pedido(s) con la misma fecha de despacho: no hay hora para demostrar que ocurrieron antes.")
    warnings.append("Días de atraso y pagos incompletos proceden de reglas OLTP; contraste su definición con OE1 antes de usar el sistema comercialmente.")

    if blocks:
        return result

    weekend, school, season = calendar_values(order.fecha_despacho)
    ratio = round(min(float((outstanding + amount) / limit), 1.35), 4)
    raw = {
        "antiguedad_meses": int(client.antiguedad_meses),
        "linea_credito_max_soles": float(limit),
        "cantidad_panes_ciclo": int(order.cantidad_panes),
        "monto_credito_soles": float(amount),
        "saldo_pendiente_previo_soles": float(outstanding),
        "dias_atraso_previos": profile["dias_atraso_previos"],
        "ratio_linea_utilizada": ratio,
        "pagos_incompletos_ult3m": profile["pagos_incompletos_3m"],
        "tarifa_unitaria_soles": float(client.tarifa_unitaria),
        "es_temporada_escolar": school,
        "es_fin_semana_o_feriado": weekend,
        "estacion_anio": season,
        "segmento_b2b": client.segmento_b2b,
        "vuelta_reparto": route.nombre_vuelta,
        "modalidad_cobro": selected_modality,
    }
    provenance = {
        "id_pedido_evaluado": order.id_pedido,
        "pedido_fecha_despacho": order.fecha_despacho.isoformat(),
        "fecha_hora_corte": profile["fecha_hora_corte"],
        "operaciones_previas": profile["pedidos_registrados"],
        "pedidos_mismo_dia_excluidos": profile["pedidos_mismo_dia_excluidos"],
        "fuente": "Pedidos y pagos OLTP con despacho anterior al del pedido evaluado; no se usan Excel ni pagos futuros",
        "detalle_antecedentes": profile["pedidos_evidencia"],
        "advertencia": "Indicadores OLTP sujetos a validación metodológica con OE1. Evaluación orientativa con revisión humana.",
        "advertencias_adicionales": warnings,
        "resumen_credito": result["resumen_credito"],
        "contexto_modalidad_cobro": modality_context,
    }
    result["calidad_datos"]["variables"] = feature_quality(
        raw, profile, order.fecha_despacho, modality_context=modality_context)
    result["variables_crudas"] = raw
    result["trazabilidad"] = provenance
    result["evaluable"] = True
    return result


def build_features(db: Session, order: PedidoCredito, today: date | None = None) -> tuple[dict, dict]:
    """Contrato anterior: devuelve las 15 entradas solo si el pedido es elegible."""
    report = diagnosticar_evaluacion(db, order, today=today)
    if not report["evaluable"]:
        raise InsufficientHistory(" ".join(report["bloqueos"]))
    return report["variables_crudas"], report["trazabilidad"]
