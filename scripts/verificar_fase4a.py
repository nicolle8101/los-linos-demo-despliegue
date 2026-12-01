"""Verificación rápida sin pytest y sin alterar los datos de Los Linos."""
from pathlib import Path
import ast

from app.main import app

root=Path(__file__).resolve().parents[1]
files=[root/'app/credit_profile.py', root/'app/credit_features.py',
       root/'app/main.py',root/'templates/index.html',root/'static/app.js']
for path in files:
    if not path.is_file():
        raise SystemExit(f"FALTA: {path.relative_to(root)}")
    if path.suffix=='.py':
        ast.parse(path.read_text(encoding='utf-8'),filename=str(path))
paths={(m,path) for route in app.routes for path in [getattr(route,'path','')]
       for m in getattr(route,'methods',set())}
expected={('GET','/api/clientes/{id_cliente}/historial-crediticio'),
          ('GET','/api/evaluaciones'),('GET','/api/evaluaciones/{id_evaluacion}'),
          ('POST','/api/evaluaciones/predecir'),('POST','/api/evaluaciones/{id_evaluacion}/autorizar')}
missing=expected-paths
if missing:
    raise SystemExit(f"FALTAN RUTAS: {sorted(missing)}")
html=(root/'templates/index.html').read_text(encoding='utf-8')
js=(root/'static/app.js').read_text(encoding='utf-8')
for marker in ('profile-client','profile-info','profile-orders-body','evaluations-body'):
    if f'id="{marker}"' not in html or marker not in js:
        raise SystemExit(f"FALTA COMPONENTE: {marker}")
print('FASE 4A: ARCHIVOS Y ENDPOINTS CORRECTOS.')
print('Sin modificaciones a bases SQLite, datos históricos ni modelos joblib.')
print('Validación funcional completa: ejecutar las pruebas de la carpeta tests si pytest está instalado.')
