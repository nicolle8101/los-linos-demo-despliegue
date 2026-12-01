"""Ejecuta y reporta la matriz CU-01..CU-09 sin datos comerciales.

Ejemplos:
  python -m scripts.aceptacion_fase7p --ejecutar
  python -m scripts.aceptacion_fase7p --ejecutar --suite-completa

Las pruebas crean SQLite temporales mediante pytest tmp_path. El proceso hijo
fuerza AUTO_ETL_ENABLED=0 y un DATABASE_URL temporal, sin alterar el shell.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from .manifest_cu_fase7p import CASES, TEST_FILE

ROOT = Path(__file__).resolve().parents[1]


def read_results(path: Path) -> tuple[dict, dict]:
    outcomes = {}
    summary = {'passed': 0, 'failed': 0, 'skipped': 0}
    if not path.is_file():
        return outcomes, summary
    for testcase in ET.parse(path).iter('testcase'):
        name = testcase.attrib.get('name', '')
        if testcase.find('failure') is not None or testcase.find('error') is not None:
            state = 'FALLIDA'
            summary['failed'] += 1
        elif testcase.find('skipped') is not None:
            state = 'OMITIDA'
            summary['skipped'] += 1
        else:
            state = 'APROBADA'
            summary['passed'] += 1
        outcomes[name] = state
    return outcomes, summary


def build_report(outcomes: dict, summary: dict, *, exit_code: int,
                 suite_completa: bool) -> dict:
    result = {
        'fecha_utc': datetime.now(timezone.utc).isoformat(),
        'fase': '7P', 'datos': 'PYTEST_SQLITE_TEMPORAL',
        'modelo': 'STUB_SOLO_DENTRO_DE_PRUEBAS',
        'suite_completa_ejecutada': suite_completa,
        'codigo_salida_pytest': exit_code,
        'resumen_pruebas': summary,
        'casos_uso': {},
        'limitaciones': [
            'Ninguna prueba de integración demuestra precisión predictiva científica.',
            'La evidencia de mora, pagos y entrega física del negocio requiere validación externa.',
            'La concurrencia con varios procesos, despliegue y recuperación ante fallos están pendientes.',
            'La matriz no sustituye pruebas de aceptación del propietario ni validación institucional.',
        ],
    }
    for code, case in CASES.items():
        state = outcomes.get(case['test'], 'NO_EJECUTADA')
        result['casos_uso'][code] = {
            'nombre': case['nombre'], 'prueba': case['test'],
            'resultado_integracion_sintetica': state,
            'limite': case['observacion'],
        }
    approved = all(c['resultado_integracion_sintetica'] == 'APROBADA'
                   for c in result['casos_uso'].values())
    result['cierre_integracion_sintetica'] = (
        'APROBADO' if approved and exit_code == 0 else 'NO_APROBADO')
    result['uso_crediticio_real_autorizado'] = False
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description='Informe de integración de los nueve casos de uso')
    parser.add_argument('--ejecutar', action='store_true',
                        help='Ejecutar pytest en bases sintéticas temporales y producir informe')
    parser.add_argument('--suite-completa', action='store_true',
                        help='Con --ejecutar, correr además toda la regresión en un único proceso')
    args = parser.parse_args()
    if not args.ejecutar:
        print('Matriz Fase 7P — catálogo de CU (no son resultados de pruebas):')
        for code, c in CASES.items():
            print(f'  {code} {c["nombre"]}: {c["test"]}')
        print('Ejecute --ejecutar para comprobar y generar un JSON de resultados.')
        return 0

    from .verificar_fase7p import main as verify
    verify()
    with TemporaryDirectory(prefix='los_linos_7p_pytest_') as temp:
        temp_dir = Path(temp)
        env = os.environ.copy()
        env['AUTO_ETL_ENABLED'] = '0'
        env['DATABASE_URL'] = f'sqlite:///{temp_dir / "test_modulo.db"}'
        env.pop('APP_ENV', None)
        report_xml = temp_dir / 'junit.xml'
        selection = ['tests'] if args.suite_completa else [TEST_FILE]
        command = [sys.executable, '-m', 'pytest', '-q', *selection,
                   f'--junitxml={report_xml}']
        print('Ejecutando pruebas: sin ETL automático y con DB temporal para la aplicación.', flush=True)
        response = subprocess.run(command, cwd=ROOT, env=env, check=False)
        outcomes, summary = read_results(report_xml)
        report = build_report(outcomes, summary,
                              exit_code=response.returncode, suite_completa=args.suite_completa)
    # El usuario puede conservar informes previos; nunca se sobrescriben.
    reports_dir = ROOT / 'reportes'
    reports_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    out = reports_dir / f'aceptacion_fase7p_{timestamp}.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('\nMATRIZ FASE 7P — RESULTADOS MEDIDOS')
    for code, c in report['casos_uso'].items():
        print(f'{code}: {c["resultado_integracion_sintetica"]} — {c["nombre"]}')
    print(f'CIERRE SINTÉTICO: {report["cierre_integracion_sintetica"]}')
    print(f'Informe guardado: {out}')
    print('ADVERTENCIA: no equivale a validar riesgo crediticio real ni el despliegue.')
    return 0 if report['cierre_integracion_sintetica'] == 'APROBADO' else 1


if __name__ == '__main__':
    raise SystemExit(main())
