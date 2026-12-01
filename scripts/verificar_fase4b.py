"""Comprobar el parche Fase 4B sin consultar ni modificar las bases del usuario."""
from pathlib import Path
import ast

from app.models import Base
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
FILES = [
    'app/credit_profile.py',
    'app/credit_features.py',
    'app/main.py',
    'static/app.js',
    'templates/index.html',
    'tests/test_fase4b_diagnostico.py',
]


def main():
    for name in FILES:
        path = ROOT / name
        if not path.is_file():
            raise SystemExit(f'Falta archivo de la Fase 4B: {name}')
        if path.suffix == '.py':
            ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    app = create_app('sqlite:///:memory:', session_secret='verificacion-fase4b-sin-datos-00000000')
    pathset = {getattr(r, 'path', None) for r in app.routes}
    needed = {
        '/api/evaluaciones/diagnostico/{id_pedido}',
        '/api/evaluaciones/preparar/{id_pedido}',
        '/api/evaluaciones/predecir',
        '/api/clientes/{id_cliente}/historial-crediticio',
    }
    if not needed <= pathset:
        raise SystemExit(f'Faltan endpoints: {sorted(needed-pathset)}')
    if len(Base.metadata.tables) != 17:
        raise SystemExit('Cantidad de tablas inesperada; se esperaban 17 sin migraciones.')
    js = (ROOT / 'static/app.js').read_text(encoding='utf-8')
    if '/api/evaluaciones/diagnostico/' not in js:
        raise SystemExit('La interfaz no usa el endpoint de diagnóstico.')
    print('FASE 4B: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('17 tablas sin cambios; endpoints y archivos de interfaz presentes.')
    print('Esta comprobación NO modifica SQLite ni usa los archivos .joblib.')
    print('Para pruebas de lógica: .\\.venv\\Scripts\\python.exe -m pytest -q tests/test_fase4b_diagnostico.py')


if __name__ == '__main__':
    main()
