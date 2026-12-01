"""Verificador offline de UI: no abre DB ni carga modelos entrenados."""
from pathlib import Path
from app.database import Base
from app import models  # noqa: F401
from app.ml_service import EXPECTED_RAW, DISPLAY_NAMES
from .manifest_cu_fase7p import CASES


def main():
    root=Path(__file__).resolve().parents[1]
    html=(root/'templates/index.html').read_text('utf8')
    js=(root/'static/app.js').read_text('utf8')
    shap=(root/'static/shap_simple.js').read_text('utf8')
    assert len(CASES)==9 and len(Base.metadata.tables)==17
    assert len(EXPECTED_RAW)==15 and len(DISPLAY_NAMES)==23
    assert html.index('shap_waterfall.js')<html.index('shap_simple.js')<html.index('app.js')
    for section in ('resumen','pedidos','clientes','pagos','modelo','olap','usuarios'):
        assert f'data-tab="{section}"' in html
    assert "root.LLWaterfall.build(result)" in shap
    assert 'window.LLWaterfall.render(result)' in js
    assert "pendingMutations.has(mutationKey)" in js
    assert 'id="app-sidebar"' in html
    assert 'id="mobile-nav-toggle"' in html
    print('FASE 8C1: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('7 áreas comerciales, 9 CU, 17 tablas, 15 variables y 23 SHAP preservados.')
    print('Sin migración ni cambios del backend; la base funcional sigue siendo 7R.')

if __name__=='__main__':main()
