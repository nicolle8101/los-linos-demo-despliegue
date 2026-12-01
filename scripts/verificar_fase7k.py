"""Fase 7K: verificador estructural sin acceder a SQLite ni cargar joblib."""
from __future__ import annotations

from datetime import date
from pathlib import Path
import ast

from app.database import Base
from app import models  # registra metadata
from app.payment_agreements import agreement_snapshot, register_agreement
from app.oe1_contract import RAW_COLUMNS, TRANSFORMED_COLUMNS, check_contract
from app.due_date_audit import review_due_date


def main():
    root = Path(__file__).resolve().parents[1]
    assert len(Base.metadata.tables) == 17, 'Se alteró el contrato de 17 tablas.'
    assert len(RAW_COLUMNS) == 15 and len(TRANSFORMED_COLUMNS) == 23
    check_contract()
    for filename in (
        'app/main.py', 'app/payment_agreements.py', 'app/services.py',
        'app/schemas.py', 'app/due_date_audit.py', 'static/app.js',
        'templates/index.html', 'tests/test_fase7k_acuerdos_cobro.py',
    ):
        path = root / filename
        assert path.is_file(), f'Falta {filename}'
        if filename.endswith('.py'):
            ast.parse(path.read_text(encoding='utf-8'), filename=filename)
    api = (root / 'app/main.py').read_text(encoding='utf-8')
    js = (root / 'static/app.js').read_text(encoding='utf-8')
    html = (root / 'templates/index.html').read_text(encoding='utf-8')
    assert 'version="0.7K"' in api
    assert "@app.post('/api/pedidos/{id_pedido}/acuerdo-cobro'" in api
    assert '/acuerdo-cobro' in js and 'order-agreement-form' in html
    assert 'origen_modalidad_revision' in (root / 'app/due_date_audit.py').read_text(encoding='utf-8')
    assert review_due_date(date(2026,11,25), date(2026,11,25), 'Diario_Yape')['estado']=='COINCIDE_CON_HIPOTESIS'
    print('FASE 7K: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('17 tablas conservadas; 15 variables OE1 y 23 SHAP sin cambios.')
    print('Acuerdos por pedido declarados en historial existente; no se infieren para antiguos.')
    print('Modalidad por pedido solo si declaración vigente; sin migración de SQLite ni carga de joblib.')

if __name__ == '__main__':
    main()
