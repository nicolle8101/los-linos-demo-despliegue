"""Verificación estructural Fase 7I SIN abrir bases ni cargar modelos joblib."""
from __future__ import annotations

from pathlib import Path
import ast

from app.database import Base
from app import models  # noqa: F401; carga metadata, NO conecta a BD.
from app.credit_quality import FIELD_RULES, historical_quality, feature_quality
from app.oe1_contract import RAW_COLUMNS, TRANSFORMED_COLUMNS, check_contract


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    assert len(Base.metadata.tables) == 17, 'Se alteró el contrato de 17 tablas.'
    assert tuple(FIELD_RULES) == RAW_COLUMNS and len(RAW_COLUMNS) == 15
    assert len(TRANSFORMED_COLUMNS) == 23
    check_contract()  # Compara constantes; no deserializa modelos.
    required = [
        'app/credit_profile.py', 'app/credit_features.py', 'app/historical_reference.py',
        'app/credit_quality.py', 'static/app.js', 'templates/index.html'
    ]
    for file in required:
        item = root / file
        assert item.is_file(), f'Falta {file}'
        if file.endswith('.py'):
            ast.parse(item.read_text(encoding='utf-8'), filename=file)
    quality = (root / 'app/credit_quality.py').read_text(encoding='utf-8')
    assert 'NO_ACREDITADA' in quality and 'PENDIENTE_DE_CONCILIACION' in quality
    js = (root / 'static/app.js').read_text(encoding='utf-8')
    assert all(x in js for x in ('renderQualityMatrix', 'calidad_indicadores',
                                'calidad_datos', 'calidad_historica'))
    assert 'version="0.7I"' in (root / 'app/main.py').read_text(encoding='utf-8')
    assert 'CU-04 · EXPOSICIÓN Y PROCEDENCIA DE INDICADORES' in (root / 'templates/index.html').read_text(encoding='utf-8')
    print('FASE 7I: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('17 tablas; 15 variables OE1 y 23 columnas SHAP sin cambios.')
    print('Matriz de procedencia OLTP, diagnóstico y referencia histórica disponibles.')
    print('Sin conexiones SQLite ni carga de joblib. No requiere migración.')


if __name__ == '__main__':
    main()
