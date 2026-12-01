"""Fase 7C: migración controlada de pedidos; por defecto sólo inspecciona.

NO aplica a historial-referencia. Antes de alterar una base operativa SQLite
crea respaldo consistente; los pedidos existentes quedan SIN_VERIFICAR, pues
la fecha programada NO constituye evidencia de entrega física.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import sqlite3

EXPECTED = {
    'cliente_comercial', 'pedido_credito', 'pago_liquidacion',
    'usuario', 'auditoria', 'evaluacion_crediticia', 'hechos_evaluacion_credito',
}
NEW_COLS = {
    'estado_operativo': "TEXT NOT NULL DEFAULT 'SIN_VERIFICAR'",
    'fecha_hora_confirmacion': 'DATETIME',
    'motivo_confirmacion': 'VARCHAR(160)',
    'fecha_hora_cancelacion': 'DATETIME',
    'motivo_cancelacion': 'VARCHAR(160)',
    'historial_cambios': "TEXT NOT NULL DEFAULT '[]'",
}


def inspect_db(path: Path) -> dict:
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.suffix.lower() != '.db':
        raise ValueError('Indica una base .db operativa existente, no un enlace ni un archivo nuevo.')
    with sqlite3.connect(f'file:{path.resolve().as_posix()}?mode=ro', uri=True) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('La base no supera integrity_check.')
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not EXPECTED.issubset(tables):
            raise ValueError('No es una base OLTP/OLAP de Los Linos. Operación rechazada.')
        client_cols = {r[1] for r in db.execute('PRAGMA table_info(cliente_comercial)')}
        if not {'estado_activo', 'codigo_referencia'} <= client_cols:
            raise ValueError('Primero debe estar instalada y migrada la Fase 7B de clientes.')
        columns = {r[1] for r in db.execute('PRAGMA table_info(pedido_credito)')}
        count = db.execute('SELECT COUNT(*) FROM pedido_credito').fetchone()[0]
        return {'archivo': str(path.resolve()), 'pedidos': count,
                'presentes': sorted(set(NEW_COLS) & columns),
                'faltantes': sorted(set(NEW_COLS) - columns), 'tablas': len(tables)}


def migrate(path: Path) -> dict:
    path = Path(path).resolve()
    old = inspect_db(path)
    if not old['faltantes']:
        return {'estado': 'YA MIGRADA', 'pedidos': old['pedidos'], 'respaldo': None}
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup = path.with_name(f'{path.stem}_respaldo_antes_7C_{stamp}{path.suffix}')
    if backup.exists():
        raise FileExistsError(f'El respaldo ya existe: {backup}. No se sobrescribirá.')
    # backup SQLite API incluye cambios confirmados de WAL y mantiene integridad.
    with sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True) as src:
        with sqlite3.connect(backup) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('El respaldo resultó inválido: no se modificó la base.')
    with sqlite3.connect(path, timeout=2) as db:
        db.execute('BEGIN IMMEDIATE')
        colnames = {r[1] for r in db.execute('PRAGMA table_info(pedido_credito)')}
        for name, ddl in NEW_COLS.items():
            if name not in colnames:
                db.execute(f'ALTER TABLE pedido_credito ADD COLUMN {name} {ddl}')
        count = db.execute('SELECT COUNT(*) FROM pedido_credito').fetchone()[0]
        legacy = db.execute("SELECT COUNT(*) FROM pedido_credito WHERE estado_operativo = 'SIN_VERIFICAR'").fetchone()[0]
        hist = db.execute("SELECT COUNT(*) FROM pedido_credito WHERE historial_cambios = '[]'").fetchone()[0]
        if count != old['pedidos'] or legacy != count or hist != count:
            raise RuntimeError('No se preservaron pedidos/estados originales; cambios revertidos.')
        if db.execute('PRAGMA foreign_key_check').fetchall():
            raise RuntimeError('Existen referencias ajenas inválidas; migración revertida.')
        db.commit()
    return {'estado': 'MIGRADA', 'pedidos': old['pedidos'], 'respaldo': str(backup)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True)
    parser.add_argument('--aplicar', action='store_true')
    args = parser.parse_args()
    info = inspect_db(args.base.expanduser().resolve())
    print('BASE:', info['archivo'])
    print('Pedidos:', info['pedidos'], '| Columnas presentes:', len(info['presentes']),
          '| Faltantes:', info['faltantes'])
    if not args.aplicar:
        print('SOLO DIAGNÓSTICO: no se alteró ninguna tabla. Para migrar, detener Uvicorn y usar --aplicar.')
        return
    result = migrate(args.base.expanduser().resolve())
    print('FASE 7C:', result['estado'], 'Pedidos conservados:', result['pedidos'])
    print('Registros antiguos: SIN_VERIFICAR, NO se presume despacho físico.')
    if result['respaldo']:
        print('RESPALDO RESTAURABLE:', result['respaldo'])


if __name__ == '__main__':
    main()
