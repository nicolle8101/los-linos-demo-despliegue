"""Verificación sin escrituras sobre las bases ni deserialización del modelo."""
from pathlib import Path
import ast
from app.models import Base
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
FILES = ('app/credit_decisions.py', 'app/main.py', 'app/schemas.py',
         'static/app.js', 'static/styles.css', 'templates/index.html',
         'tests/test_fase4c_decisiones.py')


def main():
    for name in FILES:
        p = ROOT / name
        if not p.is_file():
            raise SystemExit(f'Falta archivo de Fase 4C: {name}')
        if p.suffix == '.py':
            ast.parse(p.read_text(encoding='utf-8'), filename=str(p))
    app = create_app('sqlite:///:memory:', session_secret='verificacion-fase4c-sin-datos-00000000')
    paths = {getattr(r, 'path', None) for r in app.routes}
    needed = {'/api/evaluaciones/{id_evaluacion}/revision',
              '/api/evaluaciones/{id_evaluacion}/auditoria',
              '/api/evaluaciones/{id_evaluacion}/autorizar',
              '/api/evaluaciones/predecir'}
    if not needed <= paths:
        raise SystemExit(f'Faltan endpoints: {sorted(needed - paths)}')
    if len(Base.metadata.tables) != 17:
        raise SystemExit('Se alteró la definición de las 17 tablas.')
    js = (ROOT / 'static/app.js').read_text(encoding='utf-8')
    if not all(x in js for x in ('loadOwnerReview', 'decision-audit-panel', '/autorizar')):
        raise SystemExit('La interfaz no contiene la revisión del propietario.')
    print('FASE 4C: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('17 tablas conservadas; endpoints y controles de decisión presentes.')
    print('No se modificaron las bases SQLite ni los artefactos joblib.')
    print('Pruebas lógicas: python -m pytest -q tests/test_fase4c_decisiones.py')


if __name__ == '__main__':
    main()
