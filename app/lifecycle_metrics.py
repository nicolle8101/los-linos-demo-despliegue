"""CU-09 · Métricas de ciclo verificables a partir de auditoría existente.

Solo lectura. Se mide REGISTRO del pedido -> decisión, NO apertura del
formulario ni entrega física. Una evaluación de riesgo alto PENDIENTE no
se convierte en una decisión por inferencia. Nunca se deducen horas del Excel.
"""
from __future__ import annotations

from datetime import datetime
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from .models import Auditoria, EvaluacionCrediticia, ExplicacionShap, PrediccionStacking
from .evaluation_metrics import saved_latency

FINAL_HUMANO = {
    'AUTORIZADA_PROPIETARIO': 'DECISION_AUTORIZAR|',
    'RECHAZADA': 'DECISION_RECHAZAR|',
}
FINAL_AUTOMATICO = {'APROBADA', 'CONDICIONADA'}


def _first_event(db: Session, *, entity: str, exact: str | None = None,
                 prefix: str | None = None) -> Auditoria | None:
    query = select(Auditoria).where(Auditoria.entidad_afectada == entity)
    if exact is not None:
        query = query.where(Auditoria.accion_ejecutada == exact)
    elif prefix is not None:
        # La barra vertical y el identificador de la entidad forman parte del
        # filtro exacto; no se asocia por coincidencia parcial de IDs.
        query = query.where(Auditoria.accion_ejecutada.startswith(prefix))
    else:
        raise ValueError('Se requiere evento exacto o prefijo')
    return db.scalar(query.order_by(Auditoria.fecha_hora, Auditoria.id_auditoria).limit(1))


def _elapsed_ms(start: datetime | None, end: datetime | None) -> int | None:
    if start is None or end is None or end < start:
        return None
    return round((end - start).total_seconds() * 1000)


def evaluation_cycle(db: Session, evaluation: EvaluacionCrediticia) -> dict:
    """Explica fuentes de timestamps, ausencia de evidencias y decisión final."""
    warnings: list[str] = []
    ev_id = evaluation.id_evaluacion
    entity = f'evaluacion_crediticia:{ev_id}'
    pred = db.scalar(select(PrediccionStacking).where(PrediccionStacking.id_evaluacion == ev_id))
    exp = db.scalar(select(ExplicacionShap).where(ExplicacionShap.id_prediccion == pred.id_prediccion)) if pred else None
    detail = exp.aporte_variables if exp and isinstance(exp.aporte_variables, dict) else {}
    order_id = detail.get('id_pedido')
    if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id <= 0:
        order_id = None
        warnings.append('No existe ID de pedido verificable en la explicación guardada.')
    created = (_first_event(db, entity=f'pedido_credito:{order_id}', exact='PEDIDO_CREADO')
               if order_id is not None else None)
    evaluated = _first_event(db, entity=entity, prefix='EVALUACION_COMPLETADA|seg=')
    if not created:
        warnings.append('No hay evento PEDIDO_CREADO atribuible al pedido; no se estimará su inicio.')
    if not evaluated:
        warnings.append('No hay evento EVALUACION_COMPLETADA atribuible a esta evaluación.')

    state = evaluation.estado_evaluacion
    decision_event = None
    decision_type = 'SIN_DECISION_VERIFICABLE'
    status = 'SIN_EVIDENCIA'
    if state == 'BLOQUEADA_PROPIETARIO':
        status = 'PENDIENTE_PROPIETARIO'
        decision_type = 'PENDIENTE'
    elif state in FINAL_AUTOMATICO:
        status = 'DECISION_AUTOMATICA' if evaluated else 'SIN_EVIDENCIA'
        decision_type = 'REGLA_AUTOMATICA'
        # La condición o aprobación del modelo NO es decisión humana.
        decision_event = evaluated
    elif state in FINAL_HUMANO:
        decision_event = _first_event(db, entity=entity, prefix=FINAL_HUMANO[state])
        status = 'DECISION_PROPIETARIO' if decision_event else 'SIN_EVIDENCIA'
        decision_type = 'PROPIETARIO'
        if not decision_event:
            warnings.append('El estado indica decisión humana, pero no existe evento auditado coincidente.')
    else:
        warnings.append('Estado de evaluación no reconocido para el ciclo de decisiones.')

    created_at = created.fecha_hora if created else None
    eval_at = evaluated.fecha_hora if evaluated else None
    decision_at = decision_event.fecha_hora if decision_event else None
    duration_total = _elapsed_ms(created_at, decision_at)
    duration_review = (_elapsed_ms(eval_at, decision_at) if decision_type == 'PROPIETARIO'
                       else None)
    if (created_at and decision_at and duration_total is None) or (
        decision_type == 'PROPIETARIO' and eval_at and decision_at and duration_review is None
    ):
        warnings.append('Las marcas temporales son inconsistentes; no se calcularon tiempos negativos.')
    if decision_type == 'PROPIETARIO' and decision_at and not eval_at:
        warnings.append('Existe decisión, pero falta el evento de evaluación para medir la espera.')

    latency = saved_latency(db, ev_id, detail) if pred and exp else {
        'latencia_ms': None, 'latencia_fuente': 'sin_medicion', 'latencia_aproximada': False}
    return {
        'id_evaluacion': ev_id,
        'id_pedido': order_id,
        'estado_evaluacion': state,
        'estado_ciclo': status,
        'tipo_decision': decision_type,
        'fecha_registro_pedido': created_at.isoformat(timespec='seconds') if created_at else None,
        'fecha_evaluacion_auditada': eval_at.isoformat(timespec='seconds') if eval_at else None,
        'fecha_decision_auditada': decision_at.isoformat(timespec='seconds') if decision_at else None,
        'duracion_registro_a_decision_ms': duration_total,
        'duracion_evaluacion_a_decision_ms': duration_review,
        'latencia_ia_ms': latency['latencia_ms'],
        'latencia_ia_aproximada': latency['latencia_aproximada'],
        'advertencias': warnings,
        'alcance': 'Desde el registro auditado del pedido hasta la decisión auditada; NO desde abrir el formulario ni hasta entrega física.',
    }


def list_cycles(db: Session, *, limite: int = 20, desplazamiento: int = 0) -> dict:
    if not 1 <= limite <= 100 or not 0 <= desplazamiento <= 10000:
        raise ValueError('Paginación inválida: límite 1–100; desplazamiento 0–10000.')
    total = db.scalar(select(func.count()).select_from(EvaluacionCrediticia)) or 0
    evaluations = db.scalars(select(EvaluacionCrediticia)
        .order_by(EvaluacionCrediticia.id_evaluacion.desc())
        .offset(desplazamiento).limit(limite)).all()
    rows = [evaluation_cycle(db, item) for item in evaluations]
    complete = [x for x in rows if x['duracion_registro_a_decision_ms'] is not None]
    return {
        'total': int(total), 'limite': limite, 'desplazamiento': desplazamiento,
        'ciclos': rows,
        'resumen_pagina': {
            'evaluaciones_mostradas': len(rows),
            'con_decision_y_inicio_auditados': len(complete),
            'pendientes_propietario': sum(x['estado_ciclo'] == 'PENDIENTE_PROPIETARIO' for x in rows),
            'sin_evidencia_completa': sum(x['estado_ciclo'] == 'SIN_EVIDENCIA' or
                (x['estado_ciclo'] != 'PENDIENTE_PROPIETARIO' and x['duracion_registro_a_decision_ms'] is None)
                for x in rows),
        },
        'nota': 'Los indicadores corresponden SOLO a esta página de evaluaciones, no a toda la cartera. No incluyen historiales Excel.'
    }
