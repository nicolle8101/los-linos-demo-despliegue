"""Comprobación estructural; no abre SQLite, ni carga los .joblib."""
from pathlib import Path
from app.ml_service import EXPECTED_RAW, DISPLAY_NAMES
from app.models import Base

ROOT=Path(__file__).resolve().parents[1]


def main():
    assert len(EXPECTED_RAW)==15
    assert len(DISPLAY_NAMES)==23
    assert len(Base.metadata.tables)==17
    html=(ROOT/'templates/index.html').read_text(encoding='utf-8')
    js=(ROOT/'static/app.js').read_text(encoding='utf-8')
    graphic=(ROOT/'static/shap_waterfall.js').read_text(encoding='utf-8')
    assert html.index('/static/shap_waterfall.js') < html.index('/static/app.js')
    assert 'window.LLWaterfall.render(result)' in js
    assert 'contribuciones:r.todos_aportes' in js
    assert 'contribuciones' in graphic and 'Waterfall SHAP' in graphic
    assert all(f"'{x}'" in graphic for x in DISPLAY_NAMES)
    assert '136' not in graphic # no resultados inventados
    print('FASE 7F: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('17 tablas, 15 variables OE1, 23 aportes SHAP y Waterfall completo.')
    print('Sin carga de modelos, consultas SQLite ni ejecución de predicciones.')


if __name__=='__main__':
    main()
