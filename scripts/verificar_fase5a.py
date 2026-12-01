"""Verificación estructural 5A: no escribe en ninguna base ni ejecuta ETL."""
from pathlib import Path
from app.database import Base
from app.main import create_app

root = Path(__file__).resolve().parent.parent
files = [
    'app/olap.py', 'app/main.py', 'static/app.js', 'static/styles.css',
    'templates/index.html', 'tests/test_fase5a_olap.py'
]
for file in files:
    assert (root / file).is_file(), f'No existe {file}'
assert len(Base.metadata.tables) == 17, f'Tablas inesperadas: {len(Base.metadata.tables)}'
assert sum(t.startswith('dim_') for t in Base.metadata.tables) == 6
assert 'hechos_evaluacion_credito' in Base.metadata.tables
app = create_app('sqlite:///:memory:', session_secret='local-check-structural-test-not-production')
routes = {(path.path, method) for path in app.routes for method in (getattr(path, "methods", None) or [])}
for endpoint, method in [
    ('/api/olap/estado', 'GET'),
    ('/api/olap/etl/diagnostico', 'GET'),
    ('/api/olap/etl/sincronizar', 'POST'),
]:
    assert (endpoint, method) in routes, f'Ruta ausente: {method} {endpoint}'
html = (root / 'templates/index.html').read_text(encoding='utf-8')
js = (root / 'static/app.js').read_text(encoding='utf-8')
assert 'id="tab-olap"' in html and 'id="olap-sync"' in html
assert "'/api/olap/estado'" in js and "'/api/olap/etl/sincronizar'" in js
print('FASE 5A: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
print('17 tablas conservadas (10 OLTP + 7 OLAP).')
print('Endpoints ETL y dashboard presentes, sin escribir en bases SQLite ni archivos joblib.')
print('Pruebas lógicas: .\\.venv\\Scripts\\python.exe -m pytest -q')
