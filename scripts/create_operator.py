"""Añade un usuario OPERADOR desde la consola local (no expone alta de usuarios por HTTP)."""
from getpass import getpass
from sqlalchemy import select
from app.database import Base, create_db_engine, get_database_url, get_session_factory
from app.models import Usuario
from app.security import hash_password

def main():
    engine = create_db_engine(get_database_url())
    Base.metadata.create_all(engine)
    with get_session_factory(engine)() as db:
        if not db.scalar(select(Usuario).where(Usuario.rol_acceso == 'PROPIETARIO')):
            raise RuntimeError('Primero crea al propietario con python -m scripts.setup')
        name = input('Nombre de acceso del operador: ').strip()
        if not name:
            raise ValueError('Nombre vacío.')
        if db.scalar(select(Usuario).where(Usuario.nombre_completo == name)):
            raise ValueError('El nombre ya existe.')
        pwd = getpass('Contraseña segura (mínimo 10 caracteres): ')
        if pwd != getpass('Confirma contraseña: '):
            raise ValueError('Las contraseñas no coinciden.')
        db.add(Usuario(nombre_completo=name, rol_acceso='OPERADOR',
                       credencial_hash=hash_password(pwd), estado_activo=True))
        db.commit()
    print('Operador creado correctamente.')

if __name__ == '__main__':
    main()
