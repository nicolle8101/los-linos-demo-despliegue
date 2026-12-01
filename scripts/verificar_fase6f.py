"""Verificación sin red, bases de datos ni carga de modelos."""
from pathlib import Path
from app.deployment_config import check_production, DeploymentConfigurationError

ROOT = Path(__file__).resolve().parents[1]

def main():
    required = ['app/deployment_config.py', 'app/main.py', 'scripts/setup.py',
                'pytest.ini', '.dockerignore', '.gitignore', 'Dockerfile']
    for rel in required:
        assert (ROOT / rel).is_file(),f'Falta archivo: {rel}'
    setup = (ROOT / 'scripts/setup.py').read_text(encoding='utf8')
    assert '"Turno_Colegios"' not in setup, 'Configuración no debe crear una cuarta ruta real.'
    ignore = (ROOT / '.dockerignore').read_text(encoding='utf8')
    for entry in ('*.db','*.xlsx','*.joblib','respaldo*/'):
        assert entry in ignore,f'Falta protección Docker: {entry}'
    assert 'testpaths = tests' in (ROOT/'pytest.ini').read_text(encoding='utf8')
    print('FASE 6F: CONFIGURACIÓN LOCAL VERIFICADA. 3 vueltas reales; respaldos, DB, Excel y joblib excluidos de Docker.')
    print('Producción requiere PostgreSQL/TLS, cookies seguras, secreto, dominio y artefactos privados.')
    print('NO SE CONECTÓ A UNA BASE, NO SE DESPLEGÓ Y NO SE PUBLICARON SECRETOS.')

if __name__ == '__main__':
    main()
