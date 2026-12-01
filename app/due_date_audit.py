"""CU-04, Fase 7J: revisión informativa y no destructiva de vencimientos.

Las modalidades en la ficha son las ACTUALES y no certifican acuerdos
históricos. Las fechas propuestas son hipótesis, NO vencimientos legales ni
órdenes de modificar pedidos, pagos o etiquetas del modelo OE1.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import ClienteComercial, PedidoCredito, PagoLiquidacion
from .payment_agreements import agreement_snapshot
from .services import now_lima, soles

ZERO = Decimal('0.00')
DAILY = frozenset(('Diario_Yape', 'Diario_10am_Efectivo'))
WEEKLY = 'Semanal_Sabado_Yape'
MONTHLY = 'Mensual_Boleta'


def review_due_date(dispatch: date, due: date, modality: str) -> dict:
    """Compara con una hipótesis, sin afirmar que el contrato la impone."""
    if due < dispatch:
        return {
            'estado': 'FECHAS_INCONSISTENTES', 'fecha_orientativa': None,
            'criterio': 'El vencimiento precede al despacho programado.',
            'requiere_revision': True,
        }
    if modality in DAILY:
        candidate = dispatch
        criterion = ('Hipótesis diaria: pago en la fecha programada del pedido; '
                     'la hora y las excepciones del acuerdo no están verificadas.')
    elif modality == WEEKLY:
        candidate = dispatch + timedelta(days=(5-dispatch.weekday()) % 7)
        criterion = ('Hipótesis semanal: sábado inmediato igual o posterior a la fecha programada. '
                     'No consta el ciclo de facturación ni si se permite otro sábado.')
    elif modality == MONTHLY:
        return {
            'estado': 'SIN_REGLA_MENSUAL_CONFIRMADA', 'fecha_orientativa': None,
            'criterio': ('La modalidad mensual no indica día de corte, día de pago, '
                        'plazo de gracia ni ajustes por feriado. No se calcula una fecha ficticia.'),
            'requiere_revision': True,
        }
    else:
        return {
            'estado': 'MODALIDAD_NO_RECONOCIDA', 'fecha_orientativa': None,
            'criterio': 'No hay hipótesis registrada para esta modalidad.',
            'requiere_revision': True,
        }
    agrees = due == candidate
    return {
        'estado': 'COINCIDE_CON_HIPOTESIS' if agrees else 'DIFIERE_DE_HIPOTESIS',
        'fecha_orientativa': candidate.isoformat(),
        'criterio': criterion,
        # Incluso cuando coincide, siempre falta verificación contractual.
        'requiere_revision': not agrees,
    }


def audit_client_due_dates(db: Session, client: ClienteComercial, *, limit: int = 100,
                           today: date | None = None) -> dict:
    """Consulta exclusivamente OLTP; no escribe, no predice, no usa Excel histórico."""
    if not (1 <= limit <= 200):
        raise ValueError('El límite debe estar entre 1 y 200.')
    cut = today or now_lima().date()
    total = db.scalar(select(func.count()).select_from(PedidoCredito).where(
        PedidoCredito.id_cliente == client.id_cliente)) or 0
    orders = db.scalars(select(PedidoCredito).where(
        PedidoCredito.id_cliente == client.id_cliente
    ).order_by(PedidoCredito.id_pedido.desc()).limit(limit)).all()

    active_paid = defaultdict(lambda: ZERO)
    cancelled_count = defaultdict(int)
    if orders:
        ids = [p.id_pedido for p in orders]
        # No usar 'estado_pago' como fuente monetaria: solo los abonos vigentes.
        for pay in db.scalars(select(PagoLiquidacion).where(
            PagoLiquidacion.id_pedido.in_(ids))):
            if pay.estado_registro == 'ANULADO':
                cancelled_count[pay.id_pedido] += 1
            else:
                active_paid[pay.id_pedido] += Decimal(pay.monto_pagado_soles)

    counts = {k: 0 for k in (
        'COINCIDE_CON_HIPOTESIS', 'DIFIERE_DE_HIPOTESIS',
        'SIN_REGLA_MENSUAL_CONFIRMADA', 'FECHAS_INCONSISTENTES',
        'MODALIDAD_NO_RECONOCIDA',
    )}
    items = []
    agreements_count = 0
    for order in orders:
        agreement = agreement_snapshot(order)
        agreement_current = agreement['estado'] == 'DECLARADO_INTERNAMENTE'
        if agreement['estado'] != 'SIN_DECLARACION':
            agreements_count += 1
        # Solo usar modalidad por pedido si existe declaración vigente. La modalidad
        # de la ficha actual no se convierte en acuerdo histórico por comparación.
        modality_used = agreement['modalidad_acordada'] if agreement_current else client.modalidad_cobro
        comparison = review_due_date(order.fecha_despacho, order.fecha_vencimiento,
                                     modality_used)
        counts[comparison['estado']] += 1
        amount = soles(Decimal(order.monto_total_soles))
        paid = soles(active_paid[order.id_pedido])
        remaining = max(ZERO, soles(amount - paid))
        cancelled = order.estado_operativo == 'CANCELADO'
        # Atraso solo calendario y solo si no está cancelado. No es mora contractual.
        delay = (max(0, (cut - order.fecha_vencimiento).days)
                 if not cancelled and remaining > ZERO else 0)
        items.append({
            'id_pedido': order.id_pedido,
            'fecha_despacho_programada': order.fecha_despacho.isoformat(),
            'fecha_vencimiento_registrada': order.fecha_vencimiento.isoformat(),
            'modalidad_actual_cliente': client.modalidad_cobro,
            'modalidad_criterio_revision': modality_used,
            'origen_modalidad_revision': ('DECLARACION_INTERNA_POR_PEDIDO' if agreement_current
                                         else 'MODALIDAD_ACTUAL_CLIENTE_HIPOTESIS'),
            'acuerdo_cobro': agreement,
            **comparison,
            'estado_operativo': order.estado_operativo,
            'monto_original_soles': float(amount),
            'abonos_vigentes_soles': float(paid),
            'pagos_anulados_registrados': cancelled_count[order.id_pedido],
            'saldo_contable_soles': float(ZERO if cancelled else remaining),
            'dias_atraso_calendario_orientativo': delay,
            'es_mora_contractual_acreditada': False,
            'acuerdo_de_vencimiento_verificado': False,
            'entrega_fisica_verificada': False,
        })
    return {
        'version': '7J',
        'id_cliente': client.id_cliente,
        'nombre_comercial': client.nombre_comercial,
        'modalidad_actual_cliente': client.modalidad_cobro,
        'fecha_corte': cut.isoformat(),
        'pedidos_totales': total,
        'pedidos_mostrados': len(items),
        'paginacion_limitada': total > len(items),
        'resumen_estados': counts,
        'acuerdos_pactados_verificados': False,
        'version_declaraciones': '7K',
        'pedidos_con_declaracion_interna': agreements_count,
        'politica': ('REVISIÓN ORIENTATIVA. Si hay declaración interna por pedido vigente se usa '
                     'su modalidad, pero no equivale a un contrato comprobado. Si falta o está '
                     'desactualizada, se usa la modalidad ACTUAL del cliente como hipótesis, '
                     'no como acuerdo histórico. Coincidir NO acredita un plazo contractual.'),
        'advertencia': ('Las fechas, pagos y entregas no se han conciliado contra contratos, '
                        'comprobantes bancarios ni constancias físicas. El atraso calculado '
                        'no es mora contractual. Esta consulta no cambia el modelo, los saldos '
                        'del perfil ni las decisiones crediticias.'),
        'pedidos': items,
    }
