"""Fase 7M: linaje de evaluaciones de un pedido, sin modificar el esquema.

El vínculo con pedido está en el JSON SHAP de las 17 tablas existentes.
La versión vigente es la evaluación persistida con ID mayor para ese pedido;
las anteriores permanecen intactas y consultables como evidencia.
"""
from __future__ import annotations
from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import EvaluacionCrediticia, PrediccionStacking, ExplicacionShap


def _order_id(data: object) -> int | None:
    if not isinstance(data, dict):
        return None
    value = data.get('id_pedido')
    return value if type(value) is int and value > 0 else None


def versions_by_order(db: Session, client_id: int, order_id: int) -> list[dict]:
    """Solo lectura. No mezcla evaluaciones de pedidos de un mismo cliente."""
    rows = db.execute(select(EvaluacionCrediticia, PrediccionStacking, ExplicacionShap)
        .join(PrediccionStacking, PrediccionStacking.id_evaluacion == EvaluacionCrediticia.id_evaluacion)
        .join(ExplicacionShap, ExplicacionShap.id_prediccion == PrediccionStacking.id_prediccion)
        .where(EvaluacionCrediticia.id_cliente == client_id)
        .order_by(EvaluacionCrediticia.id_evaluacion)).all()
    matched = []
    for ev, pred, exp in rows:
        data = exp.aporte_variables
        if _order_id(data) == order_id:
            matched.append({'evaluacion': ev, 'prediccion': pred, 'explicacion': exp,
                            'datos': data, 'id_evaluacion': ev.id_evaluacion})
    return matched


def latest_for_order(db: Session, client_id: int, order_id: int) -> dict | None:
    rows = versions_by_order(db, client_id, order_id)
    return rows[-1] if rows else None


def version_metadata(db: Session, client_id: int, order_id: int, evaluation_id: int) -> dict:
    rows = versions_by_order(db, client_id, order_id)
    ids = [r['id_evaluacion'] for r in rows]
    if evaluation_id not in ids:
        return {'version_pedido': None, 'es_vigente': False, 'id_evaluacion_vigente': None,
                'id_evaluacion_anterior': None, 'total_versiones': len(ids)}
    position = ids.index(evaluation_id)
    return {'version_pedido': position + 1, 'es_vigente': position == len(ids)-1,
            'id_evaluacion_vigente': ids[-1],
            'id_evaluacion_anterior': ids[position-1] if position else None,
            'total_versiones': len(ids)}


def latest_ids_from_rows(rows: list) -> tuple[set[int], list[dict]]:
    """Para el datamart: solo la última versión de cada pedido.

    Las evaluaciones sin vínculo legible permanecen en plan de validación,
    para que la falta de SHAP no quede oculta.
    """
    latest: dict[int, int] = {}
    for ev, pred, exp in rows:
        oid = _order_id(exp.aporte_variables) if exp else None
        if oid is not None:
            latest[oid] = max(latest.get(oid, 0), ev.id_evaluacion)
    histories = []
    valid_ids = set()
    for ev, pred, exp in rows:
        oid = _order_id(exp.aporte_variables) if exp else None
        if oid is not None and latest[oid] != ev.id_evaluacion:
            histories.append({'id_evaluacion': ev.id_evaluacion, 'id_pedido': oid,
                              'id_evaluacion_vigente': latest[oid]})
        else:
            valid_ids.add(ev.id_evaluacion)
    return valid_ids, histories
