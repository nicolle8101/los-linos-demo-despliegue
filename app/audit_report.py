"""CU-09. Consulta/exportación de evidencias operativas, sin migraciones.

Los campos de la tabla Auditoria no son inmutables ni contienen huellas
criptográficas: este módulo entrega trazabilidad disponible, no prueba forense.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
from collections import Counter
from datetime import date, datetime, time
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from .models import Auditoria, Usuario

ACTION_TYPES = (
    'CLIENTE_CREADO', 'CLIENTE_EDITADO', 'PEDIDO_CREADO',
    'PAGO_REGISTRADO', 'EVALUACION_COMPLETADA',
    'DECISION_AUTORIZAR', 'DECISION_RECHAZAR', 'ETL_OLAP_COMPLETADO',
    'USUARIO_CREADO', 'USUARIO_EDITADO', 'USUARIO_CLAVE_RESTABLECIDA',
    'USUARIO_CLAVE_CAMBIADA', 'USUARIO_NOMBRE_CAMBIADO',
    'CLIENTE_DESACTIVADO', 'CLIENTE_REACTIVADO',
    'PEDIDO_EDITADO', 'PEDIDO_CANCELADO', 'PEDIDO_DESPACHO_CONFIRMADO',
    'PEDIDO_DESPACHO_MANUAL', 'PAGO_ANULADO', 'PAGO_RECTIFICADO',
)
EXPORT_LIMIT = 2000
LATENCY_PATTERN = re.compile(r'^EVALUACION_COMPLETADA\|seg=(\d+(?:\.\d+)?)$')
CSV_FIELDS = ('id_auditoria', 'fecha_hora', 'id_usuario', 'usuario', 'rol',
              'tipo_accion', 'detalle_accion', 'entidad_afectada')


def validate_filters(desde: date | None, hasta: date | None, accion: str | None, id_usuario: int | None):
    if desde is not None and hasta is not None and desde > hasta:
        raise ValueError('La fecha inicial no puede ser posterior a la fecha final.')
    if accion not in (None, '', *ACTION_TYPES):
        raise ValueError('Seleccione uno de los tipos de acción permitidos.')
    if id_usuario is not None and id_usuario <= 0:
        raise ValueError('El identificador de usuario debe ser positivo.')


def audit_where(desde: date | None = None, hasta: date | None = None,
                accion: str | None = None, id_usuario: int | None = None):
    """Predicados portables para PostgreSQL y SQLite; sin concatenar SQL del usuario."""
    validate_filters(desde, hasta, accion, id_usuario)
    conditions = []
    if desde is not None:
        conditions.append(Auditoria.fecha_hora >= datetime.combine(desde, time.min))
    if hasta is not None:
        conditions.append(Auditoria.fecha_hora <= datetime.combine(hasta, time.max))
    if accion:
        conditions.append(func.substr(Auditoria.accion_ejecutada, 1, len(accion)) == accion)
    if id_usuario is not None:
        conditions.append(Auditoria.id_usuario == id_usuario)
    return conditions


def _serialize(row: Auditoria, actor: Usuario) -> dict:
    kind, _, suffix = row.accion_ejecutada.partition('|')
    return {
        'id_auditoria': row.id_auditoria,
        'fecha_hora': row.fecha_hora.isoformat(timespec='seconds'),
        'id_usuario': row.id_usuario,
        'usuario': actor.nombre_completo,
        'rol': actor.rol_acceso,
        'tipo_accion': kind,
        'detalle_accion': suffix,
        'entidad_afectada': row.entidad_afectada,
    }


def list_audit(db: Session, *, limite: int = 30, desplazamiento: int = 0,
               desde: date | None = None, hasta: date | None = None,
               accion: str | None = None, id_usuario: int | None = None) -> dict:
    if not 1 <= limite <= 100 or not 0 <= desplazamiento <= 10000:
        raise ValueError('Paginación inválida (límite 1–100, desplazamiento 0–10000).')
    conditions = audit_where(desde, hasta, accion, id_usuario)
    total = db.scalar(select(func.count()).select_from(Auditoria).where(*conditions)) or 0
    data = db.execute(select(Auditoria, Usuario)
        .join(Usuario, Usuario.id_usuario == Auditoria.id_usuario)
        .where(*conditions)
        .order_by(Auditoria.id_auditoria.desc())
        .offset(desplazamiento).limit(limite)).all()
    return {'total': total, 'limite': limite, 'desplazamiento': desplazamiento,
            'registros': [_serialize(row, actor) for row, actor in data],
            'fuente': 'Tabla auditoria de la base OLTP, sin historial Excel ni eventos simulados.'}


def audit_summary(db: Session, *, desde: date | None = None, hasta: date | None = None,
                  accion: str | None = None, id_usuario: int | None = None) -> dict:
    conditions = audit_where(desde, hasta, accion, id_usuario)
    # Solo columnas necesarias: no recupera contraseñas ni información crediticia en bruto.
    entries = db.execute(select(Auditoria.accion_ejecutada, Auditoria.id_usuario)
        .where(*conditions)).all()
    counts = Counter()
    users = set()
    latency = []
    for action, uid in entries:
        kind = action.partition('|')[0]
        counts[kind] += 1
        users.add(uid)
        match = LATENCY_PATTERN.fullmatch(action)
        if match:
            seconds = float(match.group(1))
            if math.isfinite(seconds) and seconds >= 0:
                latency.append(seconds * 1000)
    latency.sort()
    count = len(latency)
    return {
        'total_eventos': len(entries), 'usuarios_con_eventos': len(users),
        'por_accion': [{'accion': k, 'cantidad': counts[k]} for k in sorted(counts)],
        'evaluaciones_con_tiempo_registrado': count,
        'latencia_media_ms': round(sum(latency)/count, 1) if count else None,
        'latencia_p95_ms': round(latency[math.ceil(.95 * count)-1], 1) if count else None,
        'evaluaciones_sobre_2000_ms': sum(v > 2000 for v in latency),
        'objetivo_referencia_ms': 2000,
        'nota_latencia': ('Las duraciones proceden de acciones EVALUACION_COMPLETADA y fueron guardadas '
                          'redondeadas a centésimas de segundo; p95 usa rango más cercano. '
                          'No incluye explicaciones retrospectivas que no se guardaron.'),
        'advertencia': ('El registro es una tabla ordinaria modificable: no garantiza integridad '
                        'forense ni detecta modificaciones directas en la base de datos.'),
    }


def export_rows(db: Session, *, desde: date | None = None, hasta: date | None = None,
                accion: str | None = None, id_usuario: int | None = None) -> list[dict]:
    conditions = audit_where(desde, hasta, accion, id_usuario)
    count = db.scalar(select(func.count()).select_from(Auditoria).where(*conditions)) or 0
    if count > EXPORT_LIMIT:
        raise OverflowError(f'Hay {count} registros: para exportar como máximo {EXPORT_LIMIT}, reduzca el intervalo o filtre por acción.')
    rows = db.execute(select(Auditoria, Usuario)
        .join(Usuario, Usuario.id_usuario == Auditoria.id_usuario)
        .where(*conditions).order_by(Auditoria.id_auditoria)).all()
    return [_serialize(row, user) for row, user in rows]


def _csv_guard(value: object) -> object:
    """Neutraliza celdas que Excel/LibreOffice podrían ejecutar como fórmulas."""
    if isinstance(value, str) and value and value.lstrip().startswith(('=', '+', '-', '@')):
        return "'" + value
    if isinstance(value, str) and value and value[0] in '\t\r\n':
        return "'" + value
    return value


def audit_csv(rows: list[dict]) -> bytes:
    output = io.StringIO(newline='')
    writer = csv.writer(output, lineterminator='\r\n')
    writer.writerow(CSV_FIELDS)
    for row in rows:
        writer.writerow([_csv_guard(row[k]) for k in CSV_FIELDS])
    return ('\ufeff' + output.getvalue()).encode('utf-8')


def audit_json(rows: list[dict]) -> bytes:
    return json.dumps({
        'origen': 'Base operativa de Los Linos / tabla auditoria',
        'total': len(rows),
        'advertencia': 'No contiene historial 2024–2025 ni demuestra integridad forense.',
        'registros': rows,
    }, ensure_ascii=False, indent=2).encode('utf-8')
