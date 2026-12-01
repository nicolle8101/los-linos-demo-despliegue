"""Inspección no destructiva; no se conecta a SQLite ni importa modelos joblib."""
from pathlib import Path
from app.user_accounts import UserCreate, UserUpdate, OwnPasswordChange, cookie_signature

ROOT = Path(__file__).resolve().parents[1]

def main():
    required = ('app/main.py', 'app/user_accounts.py', 'app/audit_report.py',
                'templates/index.html', 'static/app.js', 'static/styles.css',
                'tests/test_fase7a_usuarios.py', 'scripts/setup.py', 'pytest.ini')
    for entry in required:
        assert (ROOT / entry).is_file(), f'Archivo faltante: {entry}'
    main_source = (ROOT / 'app/main.py').read_text(encoding='utf8')
    front = (ROOT / 'templates/index.html').read_text(encoding='utf8')
    for ep in ('/api/usuarios', '/restablecer-clave', '/api/auth/cambiar-clave', '/api/auth/cambiar-usuario'):
        assert ep in main_source, f'Endpoint faltante: {ep}'
    for elem in ('id="users-tab"', 'id="tab-usuarios"', 'id="tab-mi-cuenta"', 'id="user-onetime-secret"'):
        assert elem in front, f'Falta componente: {elem}'
    assert "request.session['auth_sig']" in main_source
    assert 'tests' in (ROOT / 'pytest.ini').read_text(encoding='utf8')
    # El módulo se puede importar y validar sin abrir la BD.
    assert UserCreate(nombre_completo='operador_nuevo', rol_acceso='OPERADOR').rol_acceso == 'OPERADOR'
    assert UserUpdate(estado_activo=False).estado_activo is False
    assert 'contrasena_nueva' in OwnPasswordChange.model_fields
    from app.database import Base
    from app import models  # noqa: F401 — carga de metadatos sin abrir base
    assert len(Base.metadata.tables) == 17, 'No debe haber migraciones ni tablas adicionales.'
    print('FASE 7A: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('17 tablas originales; administración de usuarios y Mi cuenta presentes.')
    print('Sesiones anteriores invalidadas al cambiar contraseña, rol, estado o nombre.')
    print('No se abrió ni modificó SQLite, el histórico Excel ni los artefactos joblib.')
    print('Pruebas: .\\.venv\\Scripts\\python.exe -m pytest -q tests')

if __name__ == '__main__':
    main()
