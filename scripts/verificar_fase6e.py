"""Comparacion de contrato OE1 y Fase 6E; no toca bases SQLite."""
from __future__ import annotations
import argparse
from datetime import date, timedelta
import hashlib
from pathlib import Path
from statistics import median
import sys

from app.credit_features import calendar_values
from app.oe1_contract import (
    CATEGORIAS_OE1, RAW_COLUMNS, TRANSFORMED_COLUMNS,
    calendar_oe1_reference, check_contract, validate_categories
)
from app.ml_service import RealMLService

ARTIFACTS = Path(__file__).resolve().parents[1] / 'artifacts'


def _safe_artifact_comparison():
    """Carga exclusivamente los joblib locales originales del propietario."""
    import numpy as np
    import pandas as pd
    import joblib
    service = RealMLService(ARTIFACTS)
    info = service.status()
    if not info['entorno_compatible']:
        raise RuntimeError('Requiere scikit-learn 1.6.1 para esta prueba; detectado: '
                           + str(info['scikit_learn_instalado']))
    artifact = service._load()
    independent = joblib.load(ARTIFACTS/'preprocesador_OE1.joblib')
    assert tuple(artifact['preprocesador'].feature_names_in_) == RAW_COLUMNS
    assert tuple(independent.feature_names_in_) == RAW_COLUMNS
    assert tuple(artifact['nombres_columnas']) == TRANSFORMED_COLUMNS
    # Comparar categorias y orden de columnas sin reentrenar ni modificar modelos.
    for prep in (independent,artifact['preprocesador']):
        encoder = prep.named_steps['codificador'].named_transformers_['cat']
        for (_, expected), got in zip(CATEGORIAS_OE1.items(),encoder.categories_):
            assert tuple(got)==tuple(expected),(tuple(got),expected)
    raws = [
        [12,300,60,15,0,0,0.05,0,0.25,1,0,'Otono','Bodega','1ra_Vuelta','Diario_Yape'],
        [36,500,125,31.25,100,2,0.2625,1,0.25,0,0,'Primavera','Fabrica','2da_Vuelta','Mensual_Boleta'],
        [24,600,80,20,250,8,0.45,2,0.25,1,0,'Invierno','Colegio','Turno_Colegios','Semanal_Sabado_Yape'],
    ]
    frame=pd.DataFrame(raws,columns=RAW_COLUMNS)
    first=np.asarray(independent.transform(frame),dtype=float)
    second=np.asarray(artifact['preprocesador'].transform(frame),dtype=float)
    assert first.shape==second.shape==(len(raws),23)
    np.testing.assert_allclose(first,second,atol=1e-10,rtol=1e-10)
    assert np.isfinite(second).all()
    for name in ('preprocesador_OE1.joblib','modelo_stacking_shap_los_linos_v1.joblib'):
        f=ARTIFACTS/name
        print('SHA256',name,hashlib.sha256(f.read_bytes()).hexdigest())
    print('ARTEFACTOS: ambos preprocesadores producen matrices equivalentes (3 escenarios SINTETICOS).')


def _bench(muestras: int):
    service=RealMLService(ARTIFACTS)
    raw=dict(zip(RAW_COLUMNS,[24,600,80,20,250,8,0.45,2,0.25,1,0,
                               'Invierno','Bodega','1ra_Vuelta','Diario_Yape']))
    elapsed=[]
    for i in range(muestras):
        r=service.predict(raw)
        elapsed.append(float(r['latencia_ms']))
        assert abs(float(r['auditoria_shap']['error_aditividad']))<1e-5
        print('ENSAYO',i+1,'latencia_ms',elapsed[-1])
    vals=sorted(elapsed)
    rank=max(0,min(len(vals)-1, __import__('math').ceil(0.95*len(vals))-1))
    print('LATENCIA SINTETICA (ms): mediana',round(median(vals),1),
          'p95 observacional (rango cercano)',round(vals[rank],1),
          'muestras',len(vals))
    print('ATENCION: no es un SLA ni valida la capacidad predictiva; muestra pequena.')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--artefactos',action='store_true',help='Comparar ambos joblib en memoria; exige scikit-learn 1.6.1')
    parser.add_argument('--latencia',type=int,default=0,help='N inferencias SHAP sinteticas; sugerido 30 (1 a 100)')
    args=parser.parse_args()
    if not 0<=args.latencia<=100:
        parser.error('--latencia debe ser un entero entre 1 y 100, o se omite.')
    check_contract()
    day=date(2024,1,1)
    count=0
    while day<=date(2025,12,31):
        actual=calendar_values(day)
        expected=calendar_oe1_reference(day)
        if actual!=expected:
            raise AssertionError(f'Calendario distinto de OE1 en {day}: {actual} vs {expected}')
        day+=timedelta(days=1);count+=1
    assert not validate_categories({'estacion_anio':'Verano','segmento_b2b':'Bodega',
                                     'vuelta_reparto':'1ra_Vuelta','modalidad_cobro':'Diario_Yape'})
    assert validate_categories({'estacion_anio':'Verano','segmento_b2b':'Bodega',
                                 'vuelta_reparto':'Turno_Colegios','modalidad_cobro':'Diario_Yape'})
    print('FASE 6E: 15 variables, 23 columnas, 4 categorias y',count,
          'fechas de 2024-2025 contrastadas con el Cuaderno 1.')
    print('RIESGO PENDIENTE: el cuaderno no prueba que atraso/pagos incompletos del Excel procedan de pagos individuales. No declarar equivalencia OLTP metodologica.')
    print('RUTAS: solo tres vueltas reales; Turno_Colegios es una categoria HISTORICA.')
    if args.artefactos or args.latencia:
        _safe_artifact_comparison()
    if args.latencia:
        _bench(args.latencia)
    return 0

if __name__=='__main__':
    try:sys.exit(main())
    except Exception as exc:
        print('FALLO FASE 6E:',type(exc).__name__,str(exc))
        sys.exit(1)
