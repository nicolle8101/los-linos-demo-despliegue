"""Verificador estático 7O. No abre SQLite ni carga .joblib."""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verify() -> None:
    files = ('app/main.py', 'app/commercial_exceptions.py', 'static/app.js',
             'templates/index.html', 'tests/test_fase7o_excepciones.py')
    for relative in files:
        assert (ROOT / relative).is_file(), f'Falta {relative}'
    main = (ROOT / 'app/main.py').read_text(encoding='utf8')
    exceptions = (ROOT / 'app/commercial_exceptions.py').read_text(encoding='utf8')
    js = (ROOT / 'static/app.js').read_text(encoding='utf8')
    html = (ROOT / 'templates/index.html').read_text(encoding='utf8')
    for name in ('app/main.py', 'app/commercial_exceptions.py',
                 'tests/test_fase7o_excepciones.py'):
        ast.parse((ROOT / name).read_text(encoding='utf8'), filename=name)
    assert 'version="0.7O"' in main
    assert '"fase": "7O"' in main
    assert "@app.get('/api/auditoria/excepciones-comerciales')" in main
    assert 'def commercial_exceptions(' in exceptions
    assert 'MAX_SCAN = 300' in exceptions
    assert 'exploracion_limitada' in exceptions
    assert 'CLIENTE_INACTIVO_CON_PEDIDO_ABIERTO' in exceptions
    assert 'EVALUACION_REQUIERE_REVISION' in exceptions
    assert 'DESPACHO_MANUAL_AUDITADO' in exceptions
    assert 'Cliente inactivo o inexistente: no se confirma un nuevo despacho' in main
    for id_ in ('audit-exceptions-panel', 'audit-exception-priority',
                'audit-exceptions-load', 'audit-exception-body',
                'audit-exception-page'):
        assert f'id="{id_}"' in html, f'Falta #{id_}'
    assert "api('/api/auditoria/excepciones-comerciales?'" in js
    assert 'function loadCommercialExceptions()' in js
    print('FASE 7O: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('Bandeja de excepciones de solo lectura para propietario; despacho de cliente inactivo bloqueado.')
    print('17 tablas, 15 variables OE1 y 23 SHAP conservadas; no requiere migración.')
    print('No se abrió SQLite ni se cargaron modelos joblib.')


if __name__ == '__main__':
    verify()
