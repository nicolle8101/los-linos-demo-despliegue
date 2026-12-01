"""Revisión humana de riesgo alto (CU-05/CU-09).

No recalcula ni reentrena el modelo. Antes de una autorización excepcional,
compara el perfil de inferencia con el registrado en la evaluación y comprueba
que el pedido siga pendiente de despacho/crédito dentro del límite.
"""
from __future__ import annotations

from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (Auditoria, Usuario, PedidoCredito, EvaluacionCrediticia,
                     PrediccionStacking, ExplicacionShap)
from .credit_features import diagnosticar_evaluacion
from .evaluation_versions import latest_for_order
from .temporal_evidence import compare_context
from .services import balance, soles

PENDING = 'BLOQUEADA_PROPIETARIO'
PREFIXES = ('DECISION_AUTORIZAR|', 'DECISION_RECHAZAR|')


def decision_audit(db: Session, evaluation_id: int) -> list[dict]:
    """Extrae únicamente decisiones del propietario; no devuelve claves de sesión."""
    entity = f'evaluacion_crediticia:{evaluation_id}'
    rows = db.execute(select(Auditoria, Usuario.nombre_completo)
        .join(Usuario, Usuario.id_usuario == Auditoria.id_usuario)
        .where(Auditoria.entidad_afectada == entity)
        .order_by(Auditoria.id_auditoria)).all()
    result = []
    for row, actor in rows:
        action = row.accion_ejecutada
        if not action.startswith(PREFIXES):
            continue
        decision, reason = action.split('|', 1)
        result.append({
            'id_auditoria': row.id_auditoria,
            'fecha_hora': row.fecha_hora.isoformat(),
            'usuario': actor,
            'id_usuario': row.id_usuario,
            'decision': decision.removeprefix('DECISION_'),
            'justificacion': reason,
        })
    return result


def owner_review(db: Session, evaluation: EvaluacionCrediticia) -> dict:
    """Consulta sin escrituras: bloquea autorizar si cambió el perfil o la deuda.

    Rechazar una evaluación bloqueada sigue permitido aunque esté obsoleta.
    Esto no autoriza físicamente el despacho del pedido.
    """
    blocks: list[str] = []
    order_id = None
    snapshot = None
    fresh = None
    pred = db.scalar(select(PrediccionStacking)
        .where(PrediccionStacking.id_evaluacion == evaluation.id_evaluacion))
    exp = (db.scalar(select(ExplicacionShap)
        .where(ExplicacionShap.id_prediccion == pred.id_prediccion)) if pred else None)
    if not pred or not exp:
        blocks.append('La evaluación no tiene predicción y explicación vinculadas.')
    else:
        if pred.categoria_riesgo != 'Alto':
            blocks.append('La revisión excepcional corresponde únicamente al riesgo alto.')
        payload = exp.aporte_variables if isinstance(exp.aporte_variables, dict) else {}
        order_id = payload.get('id_pedido')
        snapshot = payload.get('variables_crudas')
        if not isinstance(order_id, int) or isinstance(order_id, bool):
            blocks.append('Falta el identificador de pedido verificable en la evaluación.')
        if not isinstance(snapshot, dict) or len(snapshot) != 15:
            blocks.append('Falta una instantánea completa de las variables utilizadas.')

    if evaluation.estado_evaluacion != PENDING:
        blocks.append('La evaluación ya no está pendiente de decisión del propietario.')
    if isinstance(order_id, int) and type(order_id) is int:
        current = latest_for_order(db, evaluation.id_cliente, order_id)
        if current and current['id_evaluacion'] != evaluation.id_evaluacion:
            blocks.append('La evaluación fue sustituida por una versión más reciente; no admite nuevas decisiones.')

    order = db.get(PedidoCredito, order_id) if isinstance(order_id, int) else None
    if not order:
        blocks.append('No se encuentra el pedido asociado a la evaluación.')
    elif order.id_cliente != evaluation.id_cliente:
        blocks.append('El pedido no pertenece al cliente de esta evaluación.')
    else:
        if balance(db, order) != soles(Decimal(order.monto_total_soles)):
            blocks.append('El pedido ya tiene pagos registrados; no puede autorizarse como solicitud pendiente.')
        report = diagnosticar_evaluacion(db, order)
        if not report['evaluable']:
            blocks.extend(report['bloqueos'])
        else:
            fresh = report['variables_crudas']
            if snapshot != fresh:
                blocks.append('El perfil crediticio cambió desde la predicción. No se autoriza con datos desactualizados.')
            coherence = compare_context(payload, report.get('contexto_modalidad_cobro'))
            if coherence['requiere_reevaluacion']:
                blocks.append('La procedencia del acuerdo cambió desde la predicción. Reevaluar antes de autorizar.')

    return {
        'id_evaluacion': evaluation.id_evaluacion,
        'id_pedido': order_id,
        'estado_evaluacion': evaluation.estado_evaluacion,
        'puede_autorizar': not blocks,
        'puede_rechazar': evaluation.estado_evaluacion == PENDING and
            not any('sustituida por una versión' in b for b in blocks),
        'bloqueos': list(dict.fromkeys(blocks)),
        'mensaje': ('Revisión coherente: el propietario puede autorizar excepcionalmente, '
                    'dejando justificación. No equivale a confirmar el despacho.' if not blocks else
                    'La autorización está bloqueada. Puede rechazar si la evaluación sigue pendiente.'),
    }
