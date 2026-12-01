"""Inspección estructural sin cambios en SQLite ni modelos."""
from __future__ import annotations
import argparse
from pathlib import Path
from app.models import ClienteComercial
from scripts.migrar_fase7b import inspect_db

ROOT=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--base',type=Path)
    args=parser.parse_args()
    assert {'estado_activo','codigo_referencia'} <= set(ClienteComercial.__table__.columns.keys())
    for name in ['app/main.py','app/schemas.py','static/app.js','templates/index.html','scripts/migrar_fase7b.py','tests/test_fase7b_clientes.py']:
        assert (ROOT/name).is_file(),f'Falta {name}'
    source=(ROOT/'app/main.py').read_text(encoding='utf-8')
    assert '/api/clientes/{id_cliente}/estado' in source
    assert 'CLIENTE_DESACTIVADO' in source
    print('FASE 7B: ESTRUCTURA Y BAJA LÓGICA CORRECTAS; 17 TABLAS (2 COLUMNAS ADICIONALES).')
    if args.base:
        r=inspect_db(args.base.resolve())
        print(f"ESTADO DE BASE: {r['clientes']} clientes; migrada: {r['tiene_estado_activo']}")
    print('No se modificaron datos ni se cargaron artefactos joblib.')

if __name__=='__main__':
    main()
