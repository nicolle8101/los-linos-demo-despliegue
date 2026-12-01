"""Chequeo de Fase 6C sin abrir ni escribir una base SQLite ni deserializar joblib."""
from pathlib import Path

from app.database import Base
from app import models as _models  # registra las 17 tablas en metadata sin conectar SQLite
from app.ml_service import EXPECTED_RAW, DISPLAY_NAMES, feature_origin

root = Path(__file__).resolve().parents[1]
assert len(Base.metadata.tables) == 17, 'Se alteró la definición de las 17 tablas.'
assert len(EXPECTED_RAW) == 15, 'Cambió el contrato de entrada del modelo.'
assert len(DISPLAY_NAMES) == 23, 'Cambió el esquema transformado SHAP.'
for transformed in DISPLAY_NAMES:
    origin, categorical = feature_origin(transformed)
    assert origin in EXPECTED_RAW, transformed
    assert not categorical or transformed.startswith(origin + '_'), transformed

html = (root/'templates'/'index.html').read_text(encoding='utf-8')
js = (root/'static'/'app.js').read_text(encoding='utf-8')
main = (root/'app'/'main.py').read_text(encoding='utf-8')
for element in ('pred-context', 'pred-input-info', 'pred-result', 'saved-evaluation-result', 'environment-banner'):
    assert f'id="{element}"' in html, f'Falta elemento de interfaz: {element}'
assert 'EVALUACIÓN GUARDADA EN OLTP' in js
assert 'DIAGNÓSTICO DEL PEDIDO #' in js
assert 'entorno_sintetico' in main
assert (root/'tests'/'test_fase6c_aceptacion.py').is_file()
print('FASE 6C: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
print('17 tablas conservadas; 15 variables crudas y 23 columnas SHAP verificadas.')
print('El diagnóstico y las evaluaciones guardadas tienen contenedores distintos.')
print('Este comando no crea ni modifica bases SQLite o archivos joblib.')
