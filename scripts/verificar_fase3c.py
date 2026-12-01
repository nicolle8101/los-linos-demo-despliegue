"""Verificación no destructiva de la base histórica separada de Fase 3C."""
from pathlib import Path
from app.historical_reference import HistoricalReference

ROOT=Path(__file__).resolve().parents[1]

def main():
    ref=HistoricalReference(ROOT/'los_linos_historial_referencia.db')
    estado=ref.status()
    print('ESTADO DE HISTORIAL DE REFERENCIA (SOLO LECTURA)')
    for key,val in estado.items():
        print(f'  {key}: {val}')
    if not estado['disponible']:
        raise SystemExit('No se encontró la base de historial de Fase 3B; no se ha creado nada.')
    if estado['operaciones'] != 3200 or estado['clientes_con_historial'] != 22:
        raise SystemExit('El total del historial no coincide con la importación validada. No se modificó nada.')
    sample=ref.client_history('CLI-003',limit=1)
    if not sample['operaciones']:
        raise SystemExit('No hay antecedentes de referencia para CLI-003.')
    codigo=sample['operaciones'][0]['codigo_registro']
    prepared=ref.prepare(codigo)
    print('EJEMPLO CLI-003:', codigo, '| preparado:',prepared['preparado'])
    print('Variables:',len(prepared['variables_crudas'] or {}))
    print('Comprobación de lectura terminada. No se modificó ninguna base ni se ejecutó SHAP.')

if __name__=='__main__':main()
