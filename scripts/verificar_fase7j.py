"""Verificador estructural Fase 7J, sin abrir bases ni deserializar modelos."""
from __future__ import annotations

from datetime import date
from pathlib import Path
import ast

from app.database import Base
from app import models  # noqa: F401; solo registra metadata
from app.due_date_audit import review_due_date
from app.oe1_contract import RAW_COLUMNS, TRANSFORMED_COLUMNS, check_contract


def main():
    root = Path(__file__).resolve().parents[1]
    assert len(Base.metadata.tables) == 17, 'Se alteró el contrato de 17 tablas.'
    assert len(RAW_COLUMNS) == 15 and len(TRANSFORMED_COLUMNS) == 23
    check_contract()  # No carga artefactos joblib
    for file in ('app/main.py', 'app/due_date_audit.py', 'static/app.js',
                 'templates/index.html', 'tests/test_fase7j_vencimientos.py'):
        path = root / file
        assert path.is_file(), f'Falta {file}.'
        if path.suffix == '.py':
            ast.parse(path.read_text(encoding='utf8'), filename=file)
    main_py = (root / 'app/main.py').read_text(encoding='utf8')
    frontend = (root / 'static/app.js').read_text(encoding='utf8')
    html = (root / 'templates/index.html').read_text(encoding='utf8')
    assert 'version="0.7J"' in main_py
    assert '@app.get("/api/clientes/{id_cliente}/revision-vencimientos")' in main_py
    assert 'audit_client_due_dates' in main_py
    assert 'profile-due-review' in html and 'profile-due-review-info' in html
    assert '/revision-vencimientos' in frontend and 'NO es mora contractual' in frontend
    demo_date = date(2026,11,25)
    assert review_due_date(demo_date,demo_date,'Diario_Yape')['estado'] == 'COINCIDE_CON_HIPOTESIS'
    assert review_due_date(demo_date,demo_date,'Mensual_Boleta')['fecha_orientativa'] is None
    print('FASE 7J: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('17 tablas conservadas; 15 variables OE1 y 23 contribuciones SHAP sin cambios.')
    print('Revisión informativa de fechas diarias/semanales; mensual sin fecha inventada.')
    print('No se accede a SQLite ni se cargan modelos. No requiere migración.')


if __name__ == '__main__':
    main()
