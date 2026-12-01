"""Comprobación estructural Fase 7C sin escribir datos ni cargar modelos."""
from __future__ import annotations
import argparse
from pathlib import Path
from sqlalchemy import inspect
from app.models import PedidoCredito, Base
from scripts.migrar_fase7c import inspect_db, NEW_COLS

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',type=Path)
    args=parser.parse_args()
    assert len(Base.metadata.tables)==17
    assert set(NEW_COLS) <= set(PedidoCredito.__table__.columns.keys())
    required=['app/main.py','app/schemas.py','app/models.py','app/services.py',
              'app/credit_features.py','app/credit_profile.py','scripts/migrar_fase7c.py',
              'tests/test_fase7c_pedidos.py','static/app.js','templates/index.html']
    for name in required:
        assert (ROOT/name).is_file(), f'Falta: {name}'
    source=(ROOT/'app/main.py').read_text(encoding='utf-8')
    for r in ['/api/pedidos/{id_pedido}/detalle','/api/pedidos/{id_pedido}/estado',
              "'PEDIDO_EDITADO'", "'PEDIDO_CANCELADO'", "'PEDIDO_DESPACHO_CONFIRMADO'"]:
        assert r in source, r
    markup=(ROOT/'templates/index.html').read_text(encoding='utf-8')
    for key in ('order-edit-form','order-status-form','order-detail-panel','clients-body'):
        assert key in markup
    print('FASE 7C: 17 TABLAS, 6 COLUMNAS NUEVAS EN PEDIDOS; API E INTERFAZ VERIFICADAS.')
    if args.base:
        state=inspect_db(args.base.expanduser().resolve())
        print('BASE:',state['archivo'],'pedidos:',state['pedidos'],'columnas faltantes:',state['faltantes'])
    print('Comprobación sin modificaciones de SQLite, Excel o joblib.')


if __name__=='__main__':
    main()
