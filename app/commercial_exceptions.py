"""Fase 7O: bandeja de revisión de excepciones operativas, sin escrituras.

Las alertas NO acreditan deuda, entrega, fraude ni incumplimiento contractual.
Solo se inspeccionan las operaciones OLTP; no se modifica Stacking, SHAP u OLAP.
Se limita deliberadamente la exploración para no prometer cobertura completa.
"""
from __future__ import annotations

from decimal import Decimal
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import (Auditoria, ClienteComercial, PedidoCredito, PagoLiquidacion,
                     VueltaReparto)
from .services import balance, now_lima, soles
from .evaluation_versions import latest_for_order
from .credit_features import diagnosticar_evaluacion
from .temporal_evidence import compare_context

MAX_SCAN = 300
LEVEL = {'ALTA': 0, 'REVISION': 1, 'INFORMATIVA': 2}


def commercial_exceptions(db: Session, *, limite: int = 20, desplazamiento: int = 0,
                          prioridad: str = 'TODAS') -> dict:
    """Detecta incidencias verificables en un máximo de MAX_SCAN pedidos recientes.

    La lista es orientativa y no equivale a un dictamen financiero. La paginación
    opera sobre las incidencias encontradas en la ventana inspeccionada.
    """
    if not 1 <= limite <= 100 or not 0 <= desplazamiento <= 10000:
        raise ValueError('Use limite de 1 a 100 y desplazamiento de 0 a 10000.')
    if prioridad not in ('TODAS', *LEVEL):
        raise ValueError('Prioridad desconocida.')
    rows = db.scalars(select(PedidoCredito).order_by(PedidoCredito.id_pedido.desc())
                      .limit(MAX_SCAN + 1)).all()
    limitada = len(rows) > MAX_SCAN
    today = now_lima().date()
    matches = []
    counts = {'ALTA': 0, 'REVISION': 0, 'INFORMATIVA': 0}

    for p in rows[:MAX_SCAN]:
        flags = []
        def add(code: str, level: str, explanation: str):
            flags.append({'codigo': code, 'prioridad': level, 'detalle': explanation})

        c = db.get(ClienteComercial, p.id_cliente)
        route = db.get(VueltaReparto, p.id_vuelta)
        payments = int(db.scalar(select(func.count()).select_from(PagoLiquidacion)
            .where(PagoLiquidacion.id_pedido == p.id_pedido,
                   PagoLiquidacion.estado_registro == 'VIGENTE')) or 0)
        paid = soles(db.scalar(select(func.coalesce(func.sum(PagoLiquidacion.monto_pagado_soles), 0))
            .where(PagoLiquidacion.id_pedido == p.id_pedido,
                   PagoLiquidacion.estado_registro == 'VIGENTE')) or Decimal('0'))
        outstanding = soles(Decimal(p.monto_total_soles) - paid)

        if c is None:
            add('CLIENTE_NO_ENCONTRADO', 'ALTA', 'El pedido no conserva un cliente válido.')
        if route is None:
            add('VUELTA_NO_ENCONTRADA', 'ALTA', 'La vuelta vinculada al pedido no existe.')
        if p.fecha_vencimiento < p.fecha_despacho:
            add('FECHAS_INCONSISTENTES', 'ALTA', 'El vencimiento antecede al despacho programado.')
        if outstanding < 0:
            add('SALDO_NEGATIVO', 'ALTA', 'Los pagos vigentes exceden el importe registrado; revisar sin alterar movimientos.')
        if p.estado_operativo == 'CANCELADO':
            if payments:
                add('CANCELADO_CON_PAGOS', 'ALTA', 'Pedido cancelado con pagos vigentes: requiere conciliación.')
        elif p.estado_operativo == 'SIN_VERIFICAR':
            add('DESPACHO_NO_VERIFICADO', 'INFORMATIVA',
                'El registro anterior a 7C no acredita una entrega física; sus saldos son exposición operativa.')
            if payments:
                add('COBRO_SIN_DESPACHO_VERIFICADO', 'REVISION',
                    'Hay cobros registrados, pero no se ha verificado el despacho del pedido antiguo.')
        elif p.estado_operativo == 'REGISTRADO':
            if c is not None and not c.estado_activo:
                add('CLIENTE_INACTIVO_CON_PEDIDO_ABIERTO', 'ALTA',
                    'Cliente desactivado con pedido todavía registrado: revisar antes de cualquier despacho.')
            if payments:
                add('COBRO_ANTES_DE_DESPACHO', 'REVISION',
                    'Existen cobros antes de confirmar el despacho; podría ser un anticipo, no un error probado.')
            if p.fecha_despacho < today:
                add('DESPACHO_PROGRAMADO_PASADO', 'REVISION',
                    'La fecha programada ya pasó y sigue sin confirmación administrativa de despacho.')
        elif p.estado_operativo == 'DESPACHADO':
            if p.fecha_hora_confirmacion is None:
                add('CONFIRMACION_SIN_FECHA', 'ALTA',
                    'El estado está confirmado, pero no existe fecha de confirmación en el sistema.')

        if p.estado_operativo != 'CANCELADO':
            linked = latest_for_order(db, p.id_cliente, p.id_pedido)
            if linked and p.estado_operativo == 'REGISTRADO':
                ev = linked['evaluacion']
                saved = linked['datos']
                try:
                    diag = diagnosticar_evaluacion(db, p)
                    old_raw = saved.get('variables_crudas') if isinstance(saved, dict) else None
                    new_raw = diag.get('variables_crudas')
                    coherence = compare_context(saved, diag.get('contexto_modalidad_cobro'))
                    if (not diag['evaluable'] or not isinstance(old_raw, dict)
                            or old_raw != new_raw or coherence['requiere_reevaluacion']):
                        add('EVALUACION_REQUIERE_REVISION', 'ALTA',
                            'La versión vigente no coincide con las condiciones actuales, o ya no es evaluable. No usarla para autorizar ni despachar.')
                    elif ev.estado_evaluacion == 'BLOQUEADA_PROPIETARIO':
                        add('DECISION_PROPIETARIO_PENDIENTE', 'REVISION',
                            'Evaluación de riesgo alto pendiente de decisión humana; no autoriza despacho.')
                except (ValueError, ArithmeticError, TypeError, KeyError):
                    add('EVALUACION_NO_COMPROBABLE', 'ALTA',
                        'No se pudo verificar de forma íntegra la coherencia de la evaluación.')
            elif p.estado_operativo == 'DESPACHADO' and linked is None:
                logged = db.scalar(select(Auditoria.id_auditoria).where(
                    Auditoria.entidad_afectada == f'pedido_credito:{p.id_pedido}',
                    Auditoria.accion_ejecutada.like('PEDIDO_DESPACHO_MANUAL%')).limit(1))
                if logged is None:
                    add('DESPACHO_SIN_EVALUACION_NI_AUDITORIA', 'ALTA',
                        'Despacho sin evaluación vinculada y sin evento verificable de confirmación manual.')
                else:
                    add('DESPACHO_MANUAL_AUDITADO', 'INFORMATIVA',
                        'Existe confirmación administrativa manual; no constituye prueba de entrega física.')

        if flags:
            level = min((f['prioridad'] for f in flags), key=lambda x: LEVEL[x])
            counts[level] += 1
            matches.append({
                'id_pedido': p.id_pedido, 'id_cliente': p.id_cliente,
                'nombre_cliente': c.nombre_comercial if c else 'No encontrado',
                'estado_operativo': p.estado_operativo,
                'fecha_despacho': p.fecha_despacho.isoformat(),
                'saldo_operativo_soles': float(balance(db, p)),
                'prioridad': level, 'incidencias': flags,
            })

    filtered = [m for m in matches if prioridad == 'TODAS' or m['prioridad'] == prioridad]
    return {
        'pedidos_inspeccionados': min(len(rows), MAX_SCAN),
        'exploracion_limitada': limitada,
        'total_con_alertas_en_ventana': len(matches),
        'resumen_por_prioridad': counts,
        'total_filtrado': len(filtered),
        'limite': limite, 'desplazamiento': desplazamiento,
        'pedidos': filtered[desplazamiento:desplazamiento+limite],
        'advertencia': ('REVISIÓN PARCIAL: solo se inspeccionaron los 300 pedidos más recientes. '
                        if limitada else 'Se inspeccionaron todos los pedidos disponibles. ')
            + 'Las alertas indican revisión administrativa, no prueban deuda contractual, mora, fraude ni entrega física. Consulta sin escrituras.',
    }
