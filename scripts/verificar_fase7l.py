"""Fase 7L: validación sin tocar SQLite ni deserializar artefactos privados."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace
import ast

from app.database import Base
from app import models
from app.oe1_contract import RAW_COLUMNS, TRANSFORMED_COLUMNS, check_contract
from app.payment_agreements import agreement_snapshot, evaluation_modality
from app.credit_quality import feature_quality


def main():
    root=Path(__file__).resolve().parents[1]
    assert len(Base.metadata.tables)==17, 'El esquema de 17 tablas cambió.'
    assert len(RAW_COLUMNS)==15 and len(TRANSFORMED_COLUMNS)==23
    check_contract()
    for name in ['app/credit_features.py','app/credit_quality.py','app/payment_agreements.py',
                 'app/main.py','tests/test_fase7l_modalidad_prediccion.py']:
        source=(root/name).read_text(encoding='utf-8')
        ast.parse(source, filename=name)
    main_src=(root/'app/main.py').read_text(encoding='utf-8')
    frontend=(root/'static/app.js').read_text(encoding='utf-8')
    raw=(root/'app/credit_features.py').read_text(encoding='utf-8')
    assert 'version="0.7L"' in main_src and '"fase": "7L"' in main_src
    assert '"modalidad_cobro": selected_modality' in raw
    assert 'contexto_modalidad_cobro' in frontend
    example=SimpleNamespace(historial_cambios=[],fecha_vencimiento=date(2026,11,25))
    ctx=evaluation_modality(example,'Diario_Yape')
    assert ctx['origen']=='MODALIDAD_ACTUAL_CLIENTE_HIPOTESIS'
    assert ctx['acreditado_externamente'] is False
    print('FASE 7L: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('17 tablas; 15 variables OE1 y 23 columnas SHAP conservadas.')
    print('La modalidad de inferencia usa el acuerdo vigente por pedido o una hipótesis explícita.')
    print('Sin migración de SQLite, sin lectura de datos históricos ni carga de joblib.')


if __name__=='__main__':
    main()
