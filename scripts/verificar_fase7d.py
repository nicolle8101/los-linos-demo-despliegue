"""Revisión estructural Fase 7D: no modifica datos ni carga artefactos ML."""
from __future__ import annotations
from pathlib import Path
import argparse
from app.models import Base, PagoLiquidacion
from scripts.migrar_fase7d import NEW_COLS, inspect_db

ROOT = Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base', type=Path)
    args=p.parse_args()
    assert len(Base.metadata.tables) == 17
    assert set(NEW_COLS) <= set(PagoLiquidacion.__table__.columns.keys())
    for file in ('app/models.py','app/main.py','app/credit_profile.py','app/services.py',
                 'app/schemas.py','scripts/migrar_fase7d.py',
                 'tests/test_fase7d_cobranzas.py','templates/index.html','static/app.js'):
        assert (ROOT/file).is_file(), f'Falta {file}'
    code=(ROOT/'app/main.py').read_text(encoding='utf8')
    for x in ('/api/pagos/{id_pago}/anular', '/api/pagos/{id_pago}/rectificar',
              "'PAGO_ANULADO'", "'PAGO_RECTIFICADO'"):
        assert x in code, x
    assert 'payment-adjust-form' in (ROOT/'templates/index.html').read_text(encoding='utf8')
    print('FASE 7D: 17 tablas conservadas; 5 columnas nuevas en pagos; anulación/rectificación con auditoría presentes.')
    if args.base:
        x=inspect_db(args.base)
        print('BASE:',x['archivo'],'pagos:',x['pagos'],'faltantes:',x['faltantes'])
    print('No se alteró ninguna SQLite ni se cargaron modelos joblib.')

if __name__=='__main__':main()
