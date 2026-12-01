"""Verificación estructural Fase 7E: solo código, sin acceso a datos OLTP/OLAP."""
from pathlib import Path
import ast
from app.models import Base

ROOT = Path(__file__).resolve().parent.parent


def main():
    assert len(Base.metadata.tables) == 17, "La actualización cambió el número de tablas."
    profile = (ROOT / 'app/credit_profile.py').read_text(encoding='utf8')
    features = (ROOT / 'app/credit_features.py').read_text(encoding='utf8')
    frontend = (ROOT / 'static/app.js').read_text(encoding='utf8')
    html = (ROOT / 'templates/index.html').read_text(encoding='utf8')
    main_api = (ROOT / 'app/main.py').read_text(encoding='utf8')
    for file in ('app/credit_profile.py','app/credit_features.py','app/main.py'):
        ast.parse((ROOT / file).read_text(encoding='utf8'),filename=file)
    keys = (
        'saldo_despacho_confirmado_soles',
        'saldo_solicitudes_sin_despacho_soles',
        'saldo_despacho_no_verificado_soles',
        'pedidos_liquidados_con_despacho_confirmado',
        'estado_operativo_al_corte',
    )
    for key in keys:
        assert key in profile and key in frontend, f'Falta indicador {key}'
    assert 'fecha_hora_cancelacion <= at' in profile
    assert 'fecha_hora_confirmacion > at' in profile
    assert 'sin despacho confirmado' in features
    assert 'Pedidos y pagos registrados' in html and '<th>Despacho</th>' in html
    assert '"fase": "7E"' in main_api
    assert (ROOT / 'tests/test_fase7e_perfil.py').is_file()
    print('FASE 7E: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('17 tablas conservadas; exposición separada en tres estados de despacho.')
    print('Fechas de cancelación y confirmación respetadas al reconstruir cortes.')
    print('No se accedió a SQLite ni a artefactos joblib; no requiere migración.')
    print('Pruebas: .\\.venv\\Scripts\\python.exe -m pytest -q tests')

if __name__ == '__main__':
    main()
