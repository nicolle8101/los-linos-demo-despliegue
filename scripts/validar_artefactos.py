"""Validación local de compatibilidad, sin modificar joblib ni grabar resultados en BD.

El vector es sintético únicamente para una prueba técnica de integración;
no representa a un cliente ni una evaluación real.
"""
from pathlib import Path
import argparse, hashlib, sys
from app.ml_service import RealMLService, ModelUnavailable, EXPECTED_RAW

DIRECTORY=Path(__file__).resolve().parents[1]/'artifacts'

def main():
    parser=argparse.ArgumentParser(description='Validar artefactos de Los Linos')
    parser.add_argument('--sin-shap',action='store_true',help='Validar preprocesamiento y predict_proba sin SHAP')
    args=parser.parse_args()
    service=RealMLService(DIRECTORY)
    print('Estado:',service.status())
    for name in ('preprocesador_OE1.joblib','modelo_stacking_shap_los_linos_v1.joblib'):
        p=DIRECTORY/name
        if p.is_file():
            print(name,'sha256:',hashlib.sha256(p.read_bytes()).hexdigest())
    if not service.status()['entorno_compatible']:
        print('INCOMPATIBLE: instala pip install -r requirements-ml.txt')
        return 2
    # Datos sintéticos usados solamente como prueba técnica de integración.
    raw = dict(zip(EXPECTED_RAW,[36,500,125,31.25,100,2,.2625,1,.25,0,0,
                                 'Primavera','Bodega','1ra_Vuelta','Diario_Yape']))
    try:
        if args.sin_shap:
            import pandas as pd,numpy as np
            data=service._load()
            x=data['preprocesador'].transform(pd.DataFrame([raw],columns=EXPECTED_RAW))
            assert x.shape==(1,23),x.shape
            prob=data['modelo_stacking'].predict_proba(
                pd.DataFrame(np.asarray(x,dtype=float),columns=data['nombres_columnas']))[:,1][0]
            assert 0<=float(prob)<=1
            print('OK: 15 -> 23 variables; predict_proba devuelve valor finito en [0,1].')
        else:
            r=service.predict(raw)
            print('OK: inferencia técnica y SHAP compatibles. Error aditividad:',r['auditoria_shap']['error_aditividad'])
        print('ATENCIÓN: esta verificación usa datos SINTÉTICOS y no valida la capacidad predictiva del modelo.')
        return 0
    except Exception as exc:
        print('ERROR:',type(exc).__name__,str(exc))
        return 1
if __name__=='__main__':
    sys.exit(main())
