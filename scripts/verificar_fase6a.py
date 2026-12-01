"""Verifica estructura sin escribir bases SQLite ni ejecutar predicciones o ETL."""
from pathlib import Path
from app.database import Base
from app.main import create_app

root=Path(__file__).resolve().parent.parent
for rel in ('app/audit_report.py','app/main.py','static/app.js','static/styles.css',
            'templates/index.html','tests/test_fase6a_auditoria.py'):
    assert (root / rel).is_file(), f'Archivo ausente: {rel}'
assert len(Base.metadata.tables)==17, 'El esquema de 17 tablas cambió.'
app=create_app('sqlite:///:memory:',session_secret=__import__("secrets").token_urlsafe(48))
routes={(path.path,method) for path in app.routes for method in (getattr(path,'methods',None) or [])}
for path in ('acciones','registros','resumen','exportar'):
    assert (f'/api/auditoria/{path}','GET') in routes
html=(root/'templates/index.html').read_text(encoding='utf-8')
js=(root/'static/app.js').read_text(encoding='utf-8')
assert 'id="tab-auditoria"' in html and 'id="audit-csv"' in html
assert '/api/auditoria/exportar' in js and '/api/auditoria/registros' in js
print('FASE 6A: VERIFICACION ESTRUCTURAL CORRECTA.')
print('17 tablas conservadas; auditoria, paginacion, metricas y exportaciones presentes.')
print('No se hicieron consultas ni escrituras sobre tus bases de datos.')
print('Pruebas completas: .\\.venv\\Scripts\\python.exe -m pytest -q')
