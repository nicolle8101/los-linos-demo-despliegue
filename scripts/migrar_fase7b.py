"""Migración controlada CU-02: agrega estado_activo y código histórico estable.

Por defecto solo inspecciona. --aplicar crea copia SQLite primero.
Nunca abre ni modifica el SQLite de historial de referencia.
"""
from __future__ import annotations

import argparse
import re
from datetime import datetime
from pathlib import Path
import sqlite3

EXPECTED = {'cliente_comercial', 'pedido_credito', 'pago_liquidacion', 'usuario', 'auditoria'}


def inspect_db(target: Path) -> dict:
    if not target.is_file() or target.is_symlink():
        raise ValueError('La base no existe o es un enlace simbólico. Indica un SQLite operativo válido.')
    with sqlite3.connect(f'file:{target.resolve().as_posix()}?mode=ro', uri=True) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('SQLite no supera integrity_check; se canceló.')
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not EXPECTED <= tables:
            raise ValueError('La base no tiene el esquema operativo esperado. No se modificará.')
        columns={r[1] for r in db.execute('PRAGMA table_info(cliente_comercial)')}
        count=db.execute('SELECT COUNT(*) FROM cliente_comercial').fetchone()[0]
        return {'archivo':str(target.resolve()),'clientes':count,'tiene_estado_activo':'estado_activo' in columns,
                'tiene_codigo_referencia':'codigo_referencia' in columns,
                'tablas':len(tables), 'columnas':columns}


def migrate(target: Path) -> dict:
    info=inspect_db(target)
    if info['tiene_estado_activo'] and info['tiene_codigo_referencia']:
        return {'estado':'YA MIGRADA','clientes':info['clientes'],'respaldo':None}
    # Reserva un nombre único y crea una copia consistente ANTES del ALTER TABLE.
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S')
    backup=target.with_name(f'{target.stem}_respaldo_antes_7B_{stamp}{target.suffix}')
    if backup.exists():
        raise FileExistsError(f'Ya existe el respaldo {backup}; no se sobrescribirá.')
    with sqlite3.connect(f'file:{target.resolve().as_posix()}?mode=ro', uri=True) as original:
        with sqlite3.connect(backup) as copy:
            original.backup(copy)
            if copy.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('No pudo verificarse el respaldo; no se modificó la base.')
    try:
        with sqlite3.connect(target, timeout=2) as db:
            db.execute('BEGIN IMMEDIATE')
            cols={r[1] for r in db.execute('PRAGMA table_info(cliente_comercial)')}
            if 'estado_activo' not in cols:
                db.execute('ALTER TABLE cliente_comercial ADD COLUMN estado_activo BOOLEAN NOT NULL DEFAULT 1')
            if 'codigo_referencia' not in cols:
                db.execute('ALTER TABLE cliente_comercial ADD COLUMN codigo_referencia TEXT')
            # Los 22 códigos del catálogo histórico son un vínculo, no un nombre visible.
            rows = db.execute('SELECT id_cliente,nombre_comercial,codigo_referencia FROM cliente_comercial').fetchall()
            for cid, name, old_code in rows:
                if old_code is None and isinstance(name,str) and re.fullmatch(r'CLI-0(?:0[1-9]|1[0-9]|2[0-2])',name):
                    db.execute('UPDATE cliente_comercial SET codigo_referencia=? WHERE id_cliente=?',(name,cid))
            db.execute('CREATE UNIQUE INDEX IF NOT EXISTS ix_cliente_codigo_referencia ON cliente_comercial(codigo_referencia)')
            after=db.execute('SELECT COUNT(*) FROM cliente_comercial').fetchone()[0]
            active=db.execute('SELECT COUNT(*) FROM cliente_comercial WHERE estado_activo=1').fetchone()[0]
            if after!=info['clientes'] or (not info['tiene_estado_activo'] and active!=after):
                raise RuntimeError('Validación de migración fallida: se revertirá el cambio.')
            db.commit()
    except Exception:
        # El respaldo se deja intacto para una recuperación manual segura.
        raise
    return {'estado':'MIGRADA','clientes':after,'respaldo':str(backup)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True, help='Ruta a SQLite OPERATIVO, no historial')
    parser.add_argument('--aplicar', action='store_true', help='Autoriza migración; antes crea respaldo')
    args=parser.parse_args()
    target=args.base.expanduser().resolve()
    info=inspect_db(target)
    print(f"BASE: {info['archivo']}; clientes: {info['clientes']}; estado_activo: {info['tiene_estado_activo']}; codigo_referencia: {info['tiene_codigo_referencia']}")
    if not args.aplicar:
        print('SOLO DIAGNÓSTICO: no se modificó la base. Para migrar: añade --aplicar (con Uvicorn detenido).')
    else:
        result=migrate(target)
        print(f"FASE 7B: {result['estado']}. Clientes preservados: {result['clientes']}.")
        if result['respaldo']:
            print('RESPALDO RESTAURABLE:',result['respaldo'])


if __name__=='__main__':
    main()
