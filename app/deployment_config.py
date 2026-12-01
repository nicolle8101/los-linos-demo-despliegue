"""Contratos de configuración para despliegue. No abre conexiones ni imprime secretos."""
from __future__ import annotations
from datetime import date
from urllib.parse import urlsplit
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

class DeploymentConfigurationError(RuntimeError):
    """Error de configuración seguro, sin reproducir cadenas confidenciales."""


def check_production(url: str, secret: str | None, environment: dict) -> list[str]:
    """Validación offline y sin mutaciones de las precondiciones de servicio online."""
    if not secret:
        raise DeploymentConfigurationError('SESSION_SECRET requerido en producción (mínimo 32 caracteres).')
    if len(secret) < 32:
        raise ValueError('SESSION_SECRET debe tener al menos 32 caracteres.')
    if environment.get('COOKIE_SECURE') != '1':
        raise DeploymentConfigurationError('COOKIE_SECURE=1 requerido: HTTPS obligatorio.')
    # Python psycopg3: no usar postgresql:// sin driver explícito.
    if not url.startswith('postgresql+psycopg://'):
        raise DeploymentConfigurationError('DATABASE_URL de producción debe usar PostgreSQL con psycopg3; no SQLite.')
    try:
        parsed = make_url(url)
    except (ArgumentError, ValueError) as exc:
        raise DeploymentConfigurationError('DATABASE_URL no tiene formato PostgreSQL válido.') from exc
    if not parsed.host or not parsed.database or not parsed.username or not parsed.password:
        raise DeploymentConfigurationError('DATABASE_URL debe incluir servidor, base, usuario y contraseña.')
    if parsed.query.get('sslmode') not in ('require', 'verify-ca', 'verify-full'):
        raise DeploymentConfigurationError('DATABASE_URL requiere sslmode=require o validación superior de TLS.')
    # 5432 es modo sesión / conexión directa. Evita incompatibilidades de pooling de transacción.
    if parsed.port == 6543:
        raise DeploymentConfigurationError('Usa pooler en modo SESSION (puerto 5432); no modo transacción 6543.')
    raw_hosts = environment.get('ALLOWED_HOSTS','')
    hosts = [s.strip().lower() for s in raw_hosts.split(',') if s.strip()]
    if not hosts or any(s in ('*','localhost','127.0.0.1') or
                        s.startswith('*.') or '://' in s or '/' in s or ':' in s or ' ' in s
                        for s in hosts):
        raise DeploymentConfigurationError('ALLOWED_HOSTS debe listar dominios HTTPS concretos, sin comodines.')
    stamp=environment.get('MODEL_TRAIN_DATE')
    try:
        if not stamp or date.fromisoformat(stamp).isoformat()!=stamp:
            raise ValueError('fecha ausente')
    except ValueError as exc:
        raise DeploymentConfigurationError('MODEL_TRAIN_DATE debe indicar fecha confirmada AAAA-MM-DD.') from exc
    return hosts
