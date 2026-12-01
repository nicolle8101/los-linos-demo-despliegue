"""CU-01: reglas de administración de cuentas sin alterar las 17 tablas.

El campo legado `nombre_completo` se usa como identificador de acceso.
Las contraseñas temporales solo se devuelven una vez; no se auditan ni persisten en claro.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Usuario

Role = Literal['PROPIETARIO', 'OPERADOR']


def normalized_login(raw: str) -> str:
    if not isinstance(raw, str):
        raise ValueError('Nombre de usuario inválido.')
    if any(ord(c) < 32 or ord(c) == 127 for c in raw):
        raise ValueError('El nombre de usuario no admite caracteres de control.')
    clean = re.sub(r'\s+', ' ', raw.strip())
    if len(clean) < 3 or len(clean) > 80:
        raise ValueError('Nombre de usuario: 3 a 80 caracteres, sin caracteres de control.')
    return clean


def strong_password(pwd: str) -> str:
    if not (12 <= len(pwd) <= 128):
        raise ValueError('La contraseña nueva debe tener entre 12 y 128 caracteres.')
    if pwd.lower() in ('password1234','contrasena123','123456789012','passwordseguro'):
        raise ValueError('Elige una contraseña menos predecible.')
    return pwd


class UserCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    nombre_completo: str = Field(min_length=3, max_length=160)
    rol_acceso: Role

    @field_validator('nombre_completo')
    @classmethod
    def normalize(cls, v: str) -> str:
        return normalized_login(v)


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    nombre_completo: str | None = Field(default=None, min_length=3, max_length=160)
    rol_acceso: Role | None = None
    estado_activo: bool | None = None

    @field_validator('nombre_completo')
    @classmethod
    def normalize(cls, v: str | None) -> str | None:
        return normalized_login(v) if v is not None else None

    @model_validator(mode='after')
    def non_empty(self):
        if not self.model_fields_set or all(getattr(self, k) is None for k in self.model_fields_set):
            raise ValueError('Indica al menos un campo para actualizar.')
        return self


class OwnPasswordChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    contrasena_actual: str = Field(min_length=1, max_length=256)
    contrasena_nueva: str = Field(min_length=12, max_length=128)

    @field_validator('contrasena_nueva')
    @classmethod
    def validate_new(cls, v: str) -> str:
        return strong_password(v)


class OwnLoginChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    contrasena_actual: str = Field(min_length=1, max_length=256)
    nombre_completo: str = Field(min_length=3, max_length=160)

    @field_validator('nombre_completo')
    @classmethod
    def validate_name(cls, v: str) -> str:
        return normalized_login(v)


def public_user(u: Usuario) -> dict:
    return {'id_usuario': u.id_usuario, 'nombre_completo': u.nombre_completo,
            'rol_acceso': u.rol_acceso, 'estado_activo': bool(u.estado_activo)}


def username_available(db: Session, name: str, *, exclude_id: int | None = None) -> None:
    q = select(Usuario.id_usuario).where(func.lower(Usuario.nombre_completo) == name.lower())
    if exclude_id is not None:
        q = q.where(Usuario.id_usuario != exclude_id)
    if db.scalar(q.limit(1)) is not None:
        raise HTTPException(409, 'El nombre de usuario ya está registrado.')


def require_owner_remains(db: Session, target: Usuario, *, new_role: str, new_active: bool) -> None:
    """Protege la última cuenta propietaria activa (bloqueo de filas en PostgreSQL)."""
    if target.rol_acceso != 'PROPIETARIO' or not target.estado_activo:
        return
    if new_role == 'PROPIETARIO' and new_active:
        return
    owners = db.scalars(select(Usuario).where(
        Usuario.rol_acceso == 'PROPIETARIO', Usuario.estado_activo.is_(True)
    ).order_by(Usuario.id_usuario).with_for_update()).all()
    if len(owners) < 2:
        raise HTTPException(409, 'No se puede desactivar o cambiar el rol del último propietario activo.')


def new_temporary_password() -> str:
    return secrets.token_urlsafe(24)


def cookie_signature(secret: str, u: Usuario) -> str:
    """Firma vinculada a las credenciales y permisos; expira sesiones anteriores.

    SessionMiddleware mantiene una cookie firmada, no una sesión almacenada en BD.
    La firma se invalida al cambiar hash de contraseña, rol o nombre de acceso.
    """
    message = f'account-v1|{u.id_usuario}|{u.nombre_completo}|{u.rol_acceso}|{int(u.estado_activo)}|{u.credencial_hash}'
    return hmac.new(secret.encode('utf-8'), message.encode('utf-8'), hashlib.sha256).hexdigest()
