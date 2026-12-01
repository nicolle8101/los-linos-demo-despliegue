"""Verificador local estructural de Fase 7N; no toca bases ni carga modelos."""
from __future__ import annotations
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verificar() -> None:
    files = (
        'app/main.py', 'app/credit_decisions.py', 'app/payment_agreements.py',
        'app/temporal_evidence.py', 'static/app.js', 'templates/index.html',
        'tests/test_fase7n_integridad_temporal.py',
        'tests/test_fase7c_pedidos.py',
        'tests/test_fase6c_aceptacion.py',
        'tests/test_fase6f_despliegue.py',
        'tests/test_fase7f_waterfall.py',
    )
    for path in files:
        assert (ROOT / path).is_file(), f'Archivo ausente: {path}'
    for path in list((ROOT / 'app').glob('*.py')) + list((ROOT / 'scripts').glob('*.py')):
        ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    main = (ROOT / 'app/main.py').read_text(encoding='utf-8')
    decisions = (ROOT / 'app/credit_decisions.py').read_text(encoding='utf-8')
    context = (ROOT / 'app/temporal_evidence.py').read_text(encoding='utf-8')
    client = (ROOT / 'static/app.js').read_text(encoding='utf-8')
    html = (ROOT / 'templates/index.html').read_text(encoding='utf-8')
    assert 'version="0.7N"' in main and '"fase": "7N"' in main
    assert "@app.get('/api/evaluaciones/{id_evaluacion}/integridad-contexto')" in main
    assert 'def compare_context(' in context and 'SIN_INSTANTANEA_HISTORICA' in context
    assert main.count("compare_context(") >= 2 and 'compare_context(' in decisions
    assert 'with request.app.state.evaluation_lock:' in main
    assert '/integridad-contexto' in client
    assert len(re.findall(r'\bid="([^"]+)"', html)) == len(set(re.findall(r'\bid="([^"]+)"', html)))
    from app.database import Base
    import app.models  # ORM sin conexión a SQLite
    from app.oe1_contract import RAW_COLUMNS, TRANSFORMED_COLUMNS
    assert len(Base.metadata.tables) == 17
    assert len(RAW_COLUMNS) == 15 and len(TRANSFORMED_COLUMNS) == 23
    print('FASE 7N: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('17 tablas, 15 variables OE1 y 23 columnas SHAP conservadas.')
    print('Comparación de contexto y re-evaluación por evidencia; despachos y autorizaciones protegidos.')
    print('No se abrió SQLite, no se cargó joblib y no se necesita migración.')


if __name__ == '__main__':
    verificar()
