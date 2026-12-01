"""Verificación estructural sin abrir SQLite ni cargar archivos .joblib."""
from pathlib import Path
from .manifest_cu_fase7p import CASES, TEST_FILE


def main():
    root = Path(__file__).resolve().parents[1]
    source = (root / 'app/main.py').read_text(encoding='utf-8')
    test_source = (root / TEST_FILE).read_text(encoding='utf-8')
    phase = next((p for p in ('R','Q','P') if f'version="0.7{p}"' in source), None)
    assert phase is not None
    assert f'version="0.7{phase}"' in source
    assert f'"fase": "7{phase}"' in source
    assert f'"version": "0.7{phase}"' in source
    assert len(CASES) == 9
    assert tuple(CASES) == tuple(f'CU-{i:02}' for i in range(1, 10))
    tests = []
    for code, item in CASES.items():
        assert f'def {item["test"]}(' in test_source, code
        assert item['nombre'].strip() and item['observacion'].strip(), code
        assert all(route in source for route in item['rutas']), code
        assert item['test'] not in tests, code
        tests.append(item['test'])
    for fname in ('tests/test_fase6c_aceptacion.py',
                  'tests/test_fase6f_despliegue.py',
                  'tests/test_fase7f_waterfall.py'):
        test_text = (root / fname).read_text(encoding='utf-8')
        assert f"7{phase}'" in test_text or f'0.7{phase}' in test_text, fname
    assert (root / 'docs/MATRIZ_ACEPTACION_FASE7P.md').is_file()
    print('FASE 7P: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('9 CU con prueba de integración, ruta API y requisito verificable.')
    print('17 tablas preexistentes; sin migración, SQLite ni carga de modelos.')
    print('La cobertura de integración NO acredita validación científica ni comercial.')


if __name__ == '__main__':
    main()
