"""Consulta sin escrituras para recuperar la latencia de evaluaciones guardadas.

Las evaluaciones antiguas registran solo `EVALUACION_COMPLETADA|seg=1.38` en
Auditoria. Su redondeo impide recuperar milisegundos exactos. No inferimos
latencias para otros eventos ni repetimos la inferencia del modelo.
"""
from __future__ import annotations

import math
from sqlalchemy import select
from sqlalchemy.orm import Session

from .audit_report import LATENCY_PATTERN
from .models import Auditoria


def saved_latency(db: Session, evaluation_id: int, details: dict | None) -> dict:
    """Devuelve latencia y fuente; None expresa ausencia real de medición."""
    details = details if isinstance(details, dict) else {}
    stored = details.get("latencia_ms")
    if isinstance(stored, (float, int)) and not isinstance(stored, bool):
        if math.isfinite(float(stored)) and stored >= 0:
            return {"latencia_ms": float(stored), "latencia_fuente": "prediccion_guardada",
                    "latencia_aproximada": False}
    action = db.scalar(select(Auditoria.accion_ejecutada)
        .where(Auditoria.entidad_afectada == f"evaluacion_crediticia:{evaluation_id}",
               Auditoria.accion_ejecutada.like("EVALUACION_COMPLETADA|seg=%"))
        .order_by(Auditoria.id_auditoria.desc()).limit(1))
    matched = LATENCY_PATTERN.fullmatch(action or "")
    if matched:
        ms = float(matched.group(1)) * 1000
        if math.isfinite(ms) and ms >= 0:
            return {"latencia_ms": round(ms, 1), "latencia_fuente": "auditoria_redondeada",
                    "latencia_aproximada": True}
    return {"latencia_ms": None, "latencia_fuente": "sin_medicion",
            "latencia_aproximada": False}
