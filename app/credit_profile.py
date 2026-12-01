"""Perfil crediticio desde hechos OLTP verificables, con corte temporal.

NO confundir los indicadores del Excel de referencia con pagos individuales.
Un saldo es comprobable únicamente respecto a los pedidos/pagos registrados aquí.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from sqlalchemy import select, or_
from sqlalchemy.orm import Session

from .models import ClienteComercial, PedidoCredito, PagoLiquidacion
from .services import now_lima, soles
from .credit_quality import profile_quality

ZERO = Decimal("0.00")


def credit_profile(db: Session, client: ClienteComercial, *, as_of: datetime | None = None,
                   target: PedidoCredito | None = None,
                   strict_before_dispatch: bool = False) -> dict:
    """Saldos y cobros anteriores a ``as_of``; target queda fuera del perfil.

    Se considera un pedido ya despachado cuando fecha_despacho <= fecha_corte.
    Para evaluar un pedido nuevo, se excluye él mismo y cualquier pedido
    posterior según fecha de despacho; para igual fecha, se usa el ID previo
    solo como orden de registro, no como constancia de despacho.
    """
    at = as_of or now_lima()
    if at.tzinfo is not None:
        raise ValueError("as_of debe ser fecha local sin zona horaria, como los datos OLTP")
    all_orders = db.scalars(select(PedidoCredito).where(
        PedidoCredito.id_cliente == client.id_cliente
    ).order_by(PedidoCredito.fecha_despacho, PedidoCredito.id_pedido)).all()
    active = []
    future = 0
    same_day_excluded = 0
    for p in all_orders:
        # Para una consulta con corte anterior a la cancelación, la solicitud
        # todavía estaba registrada. Sin fecha de creación, esto NO equivale
        # a una reconstrucción forense completa de todos los estados anteriores.
        if p.estado_operativo == "CANCELADO" and (
            p.fecha_hora_cancelacion is None or p.fecha_hora_cancelacion <= at
        ):
            continue
        if target and p.id_pedido == target.id_pedido:
            continue
        if p.fecha_despacho > at.date():
            future += 1
            continue
        if target and strict_before_dispatch and p.fecha_despacho == target.fecha_despacho:
            # El esquema guarda FECHA, no HORA de despacho; ID < target no demuestra
            # que otra entrega del mismo día ocurrió antes del pedido evaluado.
            same_day_excluded += 1
            continue
        if target and (p.fecha_despacho > target.fecha_despacho or
                       (p.fecha_despacho == target.fecha_despacho and p.id_pedido >= target.id_pedido)):
            continue
        active.append(p)

    payments = defaultdict(list)
    if active:
        ids = [p.id_pedido for p in active]
        for pay in db.scalars(select(PagoLiquidacion).where(
            PagoLiquidacion.id_pedido.in_(ids),
            PagoLiquidacion.fecha_hora_pago <= at,
            # Conserva la fotografía temporal: un pago anulado DESPUÉS del corte
            # todavía existía al momento histórico de evaluar ese pedido.
            or_(PagoLiquidacion.fecha_hora_anulacion.is_(None),
                PagoLiquidacion.fecha_hora_anulacion > at),
        ).order_by(PagoLiquidacion.fecha_hora_pago, PagoLiquidacion.id_pago)).all():
            payments[pay.id_pedido].append(pay)

    # CU-04: distinguir deuda con despacho CONFIRMADO de exposición por solicitudes
    # y registros antiguos sin constancia. NO cambia el cálculo conservador que
    # recibe la evaluación existente; evita etiquetarlo como cobranza comprobada.
    exposure_by_dispatch = {
        "DESPACHADO": ZERO,
        "REGISTRADO": ZERO,
        "SIN_VERIFICAR": ZERO,
    }
    counts_by_dispatch = {key: 0 for key in exposure_by_dispatch}
    completed_confirmed = 0
    outstanding = ZERO
    overdue_balance = ZERO
    overdue_orders = 0
    completed = 0
    max_delay = 0
    partial_last_90 = 0
    evidence = []
    for order in active:
        paid_rows = payments[order.id_pedido]
        paid = soles(sum((Decimal(p.monto_pagado_soles) for p in paid_rows), ZERO))
        amount = soles(Decimal(order.monto_total_soles))
        remaining = max(ZERO, soles(amount - paid))
        outstanding += remaining
        state = order.estado_operativo
        # En un corte anterior a la confirmación, no se podía considerar
        # despachado. Una cancelación posterior al corte también era solicitud.
        if state == "CANCELADO":
            state = "REGISTRADO"
        if state == "DESPACHADO" and (
            order.fecha_hora_confirmacion is None or order.fecha_hora_confirmacion > at
        ):
            state = "REGISTRADO" if order.fecha_hora_confirmacion else "SIN_VERIFICAR"
        if state not in exposure_by_dispatch:
            state = "SIN_VERIFICAR"
        exposure_by_dispatch[state] += remaining
        counts_by_dispatch[state] += 1
        complete = remaining == ZERO
        if complete and state == "DESPACHADO":
            completed_confirmed += 1
        if complete:
            completed += 1
        if complete and paid_rows:
            last_payment = paid_rows[-1].fecha_hora_pago
            delay = max((last_payment.date() - order.fecha_vencimiento).days, 0)
        else:
            last_payment = paid_rows[-1].fecha_hora_pago if paid_rows else None
            delay = max((at.date() - order.fecha_vencimiento).days, 0)
        max_delay = max(max_delay, delay)
        overdue = remaining > ZERO and order.fecha_vencimiento < at.date()
        if overdue:
            overdue_orders += 1
            overdue_balance += remaining
        if (paid > ZERO and remaining > ZERO and
                at.date()-timedelta(days=90) <= order.fecha_vencimiento <= at.date()):
            partial_last_90 += 1
        status = ("PAGADO" if complete else "MOROSO" if overdue else
                  "PARCIAL" if paid > ZERO else "PENDIENTE")
        evidence.append({
            "id_pedido": order.id_pedido, "fecha_despacho": order.fecha_despacho.isoformat(),
            "estado_operativo_al_corte": state,
            "despacho_confirmado_al_corte": state == "DESPACHADO",
            "fecha_vencimiento": order.fecha_vencimiento.isoformat(),
            "monto_soles": float(amount), "abonado_soles": float(paid),
            "saldo_pendiente_soles": float(remaining), "estado_al_corte": status,
            "dias_atraso_calculados": delay,
            "ultimo_pago_registrado": last_payment.isoformat() if last_payment else None,
            "pagos_registrados": len(paid_rows),
        })

    credit_limit = Decimal(client.linea_credito_max)
    if credit_limit <= ZERO:
        raise ValueError("Línea de crédito no positiva")
    assert soles(sum(exposure_by_dispatch.values(), ZERO)) == soles(outstanding)
    free = max(ZERO, soles(credit_limit - outstanding))
    over = max(ZERO, soles(outstanding - credit_limit))
    reason = None if completed > 0 else (
        "No se registra al menos un pedido previo totalmente pagado en la aplicación. "
        "El Excel histórico es solo referencia y no acredita pagos individuales."
    )
    result = {
        "id_cliente": client.id_cliente,
        "nombre_comercial": client.nombre_comercial,
        "fecha_hora_corte": at.isoformat(timespec="seconds"),
        "pedidos_registrados": len(active),
        "pedidos_futuros_no_incluidos": future,
        "pedidos_mismo_dia_excluidos": same_day_excluded,
        "pedidos_liquidados": completed,
        "pedidos_vencidos": overdue_orders,
        "saldo_pendiente_soles": float(soles(outstanding)),
        "saldo_despacho_confirmado_soles": float(soles(exposure_by_dispatch["DESPACHADO"])),
        "saldo_solicitudes_sin_despacho_soles": float(soles(exposure_by_dispatch["REGISTRADO"])),
        "saldo_despacho_no_verificado_soles": float(soles(exposure_by_dispatch["SIN_VERIFICAR"])),
        "pedidos_despacho_confirmado": counts_by_dispatch["DESPACHADO"],
        "pedidos_sin_despacho": counts_by_dispatch["REGISTRADO"],
        "pedidos_despacho_no_verificado": counts_by_dispatch["SIN_VERIFICAR"],
        "pedidos_liquidados_con_despacho_confirmado": completed_confirmed,
        "antecedentes_despacho_verificados_para_uso_comercial": completed_confirmed > 0,
        "saldo_vencido_soles": float(soles(overdue_balance)),
        "linea_credito_soles": float(credit_limit),
        "credito_disponible_soles": float(free),
        "exceso_sobre_linea_soles": float(over),
        "dias_atraso_previos": max_delay,
        "pagos_incompletos_3m": partial_last_90,
        "ratio_linea_usada": round(float(outstanding / credit_limit), 4),
        "historial_suficiente_para_modelo": completed > 0,
        "razon_no_evaluable": reason,
        "pedidos_evidencia": list(reversed(evidence))[:50],
        "fuente": "Exclusivamente pedidos, estados operativos y pagos registrados en la base operativa; no incluye el Excel histórico.",
        "criterio_exposicion": (
            "El saldo total es EXPOSICIÓN CONSERVADORA: incluye solicitudes REGISTRADAS, "
            "despachos confirmados y registros SIN_VERIFICAR. Solo el desglose DESPACHADO "
            "tiene confirmación administrativa de despacho, que tampoco acredita entrega física."
        ),
        "precaucion": (
            "Los pagos incompletos de 90 días se aproximan mediante pedidos con abonos parciales "
            "sin liquidar cuyo vencimiento cae en la ventana; esta definición debe validarse frente a OE1. "
            "Los indicadores de atraso pueden incluir solicitudes sin entrega verificada; "
            "no presentarlos como mora contractual comprobada. Las fechas de creación "
            "de pedidos anteriores no permiten reconstruir íntegramente cortes antiguos. "
            "El Excel histórico no acredita pagos individuales."
        ),
    }
    result["calidad_indicadores"] = profile_quality(result)
    return result
