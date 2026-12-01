"""Fase 7D: migración opt-in para pagos auditables en base SQLite local.

Sólo inspecciona por defecto. Requiere detener Uvicorn antes de --aplicar.
Crea respaldo SQLite consistente, añade 5 campos y mantiene todos los pagos.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import sqlite3

EXPECTED = {'cliente_comercial', 'pedido_credito', 'pago_liquidacion',
            'usuario', 'auditoria', 'evaluacion_crediticia', 'hechos_evaluacion_credito'}
NEW_COLS = {
    'estado_registro': "VARCHAR(16) NOT NULL DEFAULT 'VIGENTE'",
    'fecha_hora_anulacion': 'DATETIME',
    'motivo_anulacion': 'VARCHAR(160)',
    'id_usuario_anulacion': 'BIGINT',
    'id_pago_origen': 'BIGINT',
}


def inspect_db(path: Path) -> dict:
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.suffix.lower() != '.db':
        raise ValueError('Use una base .db operativa existente, nunca el historial ni un enlace.')
    with sqlite3.connect(f'file:{path.resolve().as_posix()}?mode=ro', uri=True) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('SQLite no supera integrity_check.')
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not EXPECTED.issubset(tables):
            raise ValueError('No es una base OLTP/OLAP de Los Linos.')
        order_cols = {r[1] for r in db.execute('PRAGMA table_info(pedido_credito)')}
        client_cols = {r[1] for r in db.execute('PRAGMA table_info(cliente_comercial)')}
        if not {'estado_activo', 'codigo_referencia'} <= client_cols or not {
            'estado_operativo', 'historial_cambios'} <= order_cols:
            raise ValueError('Primero aplique las migraciones de las fases 7B y 7C.')
        columns = {r[1] for r in db.execute('PRAGMA table_info(pago_liquidacion)')}
        return {'archivo': str(path.resolve()),
            'pagos': db.execute('SELECT COUNT(*) FROM pago_liquidacion').fetchone()[0],
            'faltantes': sorted(set(NEW_COLS)-columns),
            'presentes': sorted(set(NEW_COLS)&columns), 'tablas': len(tables)}


def migrate(path: Path) -> dict:
    path = Path(path).resolve()
    old = inspect_db(path)
    if not old['faltantes']:
        return {'estado': 'YA MIGRADA', 'pagos': old['pagos'], 'respaldo': None}
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup = path.with_name(f'{path.stem}_respaldo_antes_7D_{stamp}{path.suffix}')
    if backup.exists():
        raise FileExistsError(f'El respaldo ya existe: {backup}')
    with sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True) as src:
        with sqlite3.connect(backup) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('Respaldo inválido: no se ha alterado SQLite.')
    with sqlite3.connect(path, timeout=2) as db:
        db.execute('BEGIN IMMEDIATE')
        existing = {r[1] for r in db.execute('PRAGMA table_info(pago_liquidacion)')}
        for name, ddl in NEW_COLS.items():
            if name not in existing:
                db.execute(f'ALTER TABLE pago_liquidacion ADD COLUMN {name} {ddl}')
        preserved = db.execute('SELECT COUNT(*) FROM pago_liquidacion').fetchone()[0]
        marked = db.execute("SELECT COUNT(*) FROM pago_liquidacion WHERE estado_registro='VIGENTE' AND fecha_hora_anulacion IS NULL AND id_pago_origen IS NULL").fetchone()[0]
        if preserved != old['pagos'] or marked != preserved:
            raise RuntimeError('Los pagos antiguos no quedaron intactos; transacción revertida.')
        if db.execute('PRAGMA foreign_key_check').fetchall():
            raise RuntimeError('Referencias SQLite inválidas; transacción revertida.')
        db.commit()
    return {'estado': 'MIGRADA', 'pagos': old['pagos'], 'respaldo': str(backup)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', required=True, type=Path)
    parser.add_argument('--aplicar', action='store_true')
    args = parser.parse_args()
    file = args.base.expanduser().resolve()
    info = inspect_db(file)
    print('BASE:', info['archivo'], 'Pagos:', info['pagos'])
    print('COLUMNAS FALTANTES:', info['faltantes'])
    if not args.aplicar:
        print('DIAGNÓSTICO: no se modificó SQLite. Detenga Uvicorn antes de usar --aplicar.')
        return
    result = migrate(file)
    print('FASE 7D:', result['estado'], 'pagos conservados:', result['pagos'])
    print('Pagos antiguos: VIGENTE. Ninguna cobranza fue anulada automáticamente.')
    if result['respaldo']:
        print('RESPALDO RESTAURABLE:', result['respaldo'])


if __name__ == '__main__':
    main()
