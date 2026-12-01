"""Configuración interactiva segura: propietario y horas REALES de las tres vueltas."""
from getpass import getpass
from datetime import datetime
from sqlalchemy import select
from app.database import Base, create_db_engine, get_database_url, get_session_factory
from app.models import Usuario, VueltaReparto
from app.security import hash_password
from app.user_accounts import normalized_login, strong_password

VUELTAS = ("1ra_Vuelta", "2da_Vuelta", "3ra_Vuelta")

def main():
    engine = create_db_engine(get_database_url())
    Base.metadata.create_all(engine)
    factory = get_session_factory(engine)
    with factory() as db:
        print("Configuración inicial del Sistema Los Linos")
        existing = db.scalar(select(Usuario).where(Usuario.rol_acceso == "PROPIETARIO"))
        if not existing:
            name = normalized_login(input("Usuario propietario (nombre de acceso): "))
            pwd = strong_password(getpass("Contraseña (mínimo 12 caracteres): "))
            repeat = getpass("Repite la contraseña: ")
            if pwd != repeat:
                raise ValueError("Las contraseñas no coinciden.")
            if not name:
                raise ValueError("Nombre de usuario obligatorio.")
            db.add(Usuario(nombre_completo=name, rol_acceso="PROPIETARIO",
                credencial_hash=hash_password(pwd), estado_activo=True))
            db.commit()
        else:
            print("Ya hay un propietario. No se cambiará su clave automáticamente.")
        for route in VUELTAS:
            if db.scalar(select(VueltaReparto).where(VueltaReparto.nombre_vuelta == route)):
                continue
            print(f"\nVuelta: {route} (ingresa información confirmada del negocio)")
            hhmm = input("Hora real de salida (HH:MM): ").strip()
            real_time = datetime.strptime(hhmm, "%H:%M").time()
            envase = input("Tipo de envase: ").strip()
            color = input("Color distintivo: ").strip()
            if not envase or not color:
                raise ValueError("Envase y color son obligatorios; no se inventan valores.")
            db.add(VueltaReparto(nombre_vuelta=route, horario_salida=real_time,
                tipo_envase=envase, color_distintivo=color))
            db.commit()
    print("\nConfiguración guardada. Ejecuta: uvicorn app.main:app --reload")

if __name__ == "__main__":
    main()
