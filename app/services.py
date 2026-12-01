"""Reglas transaccionales de cobro, sin inferir fechas reales de pago no registradas."""
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo
from sqlalchemy import select, func
from .models import PedidoCredito, PagoLiquidacion

CENT = Decimal("0.01")

def now_lima():
    return datetime.now(ZoneInfo("America/Lima")).replace(tzinfo=None)

def soles(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)

def balance(session, pedido):
    if getattr(pedido, "estado_operativo", "SIN_VERIFICAR") == "CANCELADO":
        return Decimal("0.00")  # Sólo se puede cancelar si nunca hubo pagos.
    paid = session.scalar(select(func.coalesce(func.sum(PagoLiquidacion.monto_pagado_soles), 0)).where(PagoLiquidacion.id_pedido == pedido.id_pedido,
        PagoLiquidacion.estado_registro == "VIGENTE"))
    return soles(pedido.monto_total_soles) - soles(paid)

def actual_state(session, pedido, today=None):
    today = today or now_lima().date()
    if getattr(pedido, "estado_operativo", "SIN_VERIFICAR") == "CANCELADO":
        return "CANCELADO"
    remainder = balance(session, pedido)
    if remainder <= 0:
        return "PAGADO"
    if today > pedido.fecha_vencimiento:
        return "MOROSO"
    if remainder < soles(pedido.monto_total_soles):
        return "PARCIAL"
    return "PENDIENTE"

def serialize_client(c):
    return {"id_cliente": c.id_cliente, "nombre_comercial": c.nombre_comercial,
        "segmento_b2b": c.segmento_b2b, "modalidad_cobro": c.modalidad_cobro,
        "tarifa_unitaria": float(c.tarifa_unitaria), "linea_credito_max": float(c.linea_credito_max),
        "antiguedad_meses": c.antiguedad_meses, "estado_activo": bool(c.estado_activo), "codigo_referencia": c.codigo_referencia}

def serialize_order(session, p):
    from .payment_agreements import agreement_snapshot
    return {"id_pedido": p.id_pedido, "id_cliente": p.id_cliente, "id_vuelta": p.id_vuelta,
        "fecha_despacho": p.fecha_despacho.isoformat(), "fecha_vencimiento": p.fecha_vencimiento.isoformat(),
        "cantidad_panes": p.cantidad_panes, "monto_total_soles": float(p.monto_total_soles),
        "saldo_pendiente_soles": float(balance(session, p)), "estado_pago": actual_state(session, p),
        "estado_operativo": p.estado_operativo,
        "fecha_hora_confirmacion": p.fecha_hora_confirmacion.isoformat() if p.fecha_hora_confirmacion else None,
        "fecha_hora_cancelacion": p.fecha_hora_cancelacion.isoformat() if p.fecha_hora_cancelacion else None,
        "motivo_cancelacion": p.motivo_cancelacion,
        "motivo_confirmacion": p.motivo_confirmacion,
        "acuerdo_cobro": agreement_snapshot(p)}
