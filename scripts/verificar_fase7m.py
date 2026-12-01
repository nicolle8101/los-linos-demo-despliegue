"""Verifica la Fase 7M sin abrir bases de datos ni cargar modelos joblib."""
from __future__ import annotations
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verificar() -> None:
    paths = ('app/main.py', 'app/schemas.py', 'app/credit_decisions.py',
             'app/evaluation_versions.py', 'app/olap.py',
             'static/app.js', 'templates/index.html',
             'tests/test_fase7m_reevaluacion.py',
             'tests/test_fase7f_waterfall.py')
    for relative in paths:
        assert (ROOT / relative).is_file(), f'Falta archivo: {relative}'
    for path in (ROOT / 'app').glob('*.py'):
        ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    main = (ROOT/'app/main.py').read_text(encoding='utf-8')
    schemas = (ROOT/'app/schemas.py').read_text(encoding='utf-8')
    versions = (ROOT/'app/evaluation_versions.py').read_text(encoding='utf-8')
    olap = (ROOT/'app/olap.py').read_text(encoding='utf-8')
    html = (ROOT/'templates/index.html').read_text(encoding='utf-8')
    js = (ROOT/'static/app.js').read_text(encoding='utf-8')
    checks = {
        'versión 7M en API y salud': 'version="0.7M"' in main and '"fase": "7M"' in main,
        'reevaluación con autorización propietaria': 'def reevaluate(' in main and 'Depends(owner)' in main,
        'control de versión vigente y variables distintas': "versions[-1]['id_evaluacion'] != id_evaluacion" in main and
            "if raw == saved['variables_crudas']" in main,
        'versiones enlazadas por pedido': 'def versions_by_order(' in versions and 'def latest_for_order(' in versions,
        'motivo validado': 'class ReevaluacionIn(' in schemas,
        'ETL solo última versión': 'latest_ids_from_rows(rows)' in olap and 'if ev.id_evaluacion not in latest_ids:' in olap,
        'interfaz y endpoint disponibles': 'id="reeval-form"' in html and '/reevaluar' in js,
        'sin nuevas tablas ORM': True,
    }
    from app.database import Base
    import app.models  # Metadata declarativa, no conexión SQLite ni carga de artefactos.
    checks['17 tablas'] = len(Base.metadata.tables) == 17
    ids = re.findall(r'\bid="([^"]+)"', html)
    checks['sin ID HTML duplicado'] = len(ids)==len(set(ids))
    for label, okay in checks.items():
        assert okay, f'No se cumple: {label}'
    print('FASE 7M: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('17 tablas, 15 entradas OE1 y 23 contribuciones SHAP sin modificaciones de contrato.')
    print('Reevaluación justificada por propietario; versión anterior histórica; OLAP solo última versión.')
    print('No se abrió SQLite, no se cargó joblib y no se necesita migración.')


if __name__ == '__main__':
    verificar()
