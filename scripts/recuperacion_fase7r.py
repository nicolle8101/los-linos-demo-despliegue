r"""Fase 7R: respaldo SQLite consistente y restauración NO destructiva.

SOLO base sintética local; jamás sobrescribe la DB de origen. No aplica a
PostgreSQL ni sustituye una estrategia de respaldo cifrado y externo.

  python -m scripts.recuperacion_fase7r --base .\los_linos_PRUEBA_SINTETICA_fase6b.db --verificar
  python -m scripts.recuperacion_fase7r --base .\los_linos_PRUEBA_SINTETICA_fase6b.db --respaldar
  python -m scripts.recuperacion_fase7r --base .\los_linos_PRUEBA_SINTETICA_fase6b.db --respaldo .\respaldos_7r\ARCHIVO.db --ensayar-restauracion
  python -m scripts.recuperacion_fase7r --base .\los_linos_PRUEBA_SINTETICA_fase6b.db --respaldo .\respaldos_7r\ARCHIVO.db --restaurar --destino .\los_linos_PRUEBA_SINTETICA_RECUPERADA_7R.db
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

DEMO_DB = 'los_linos_PRUEBA_SINTETICA_fase6b.db'
MANIFEST_EXTENSION = '.manifest.json'


class RecuperacionError(RuntimeError):
    """Condición no segura: nunca sobrescribir el origen ni continuar a ciegas."""


def _demo_path(source: Path) -> Path:
    src = source.resolve()
    if src.name.casefold() != DEMO_DB.casefold():
        raise RecuperacionError('Solo se admite la base PRUEBA_SINTETICA_fase6b; no utilizar datos comerciales.')
    return src


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as file:
        for block in iter(lambda: file.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _open_ro(path: Path):
    if not path.is_file() or path.stat().st_size < 100:
        raise RecuperacionError('No se encontró un archivo de base SQLite válido.')
    with path.open('rb') as file:
        if file.read(16) != b'SQLite format 3\x00':
            raise RecuperacionError('La cabecera del archivo no corresponde a SQLite.')
    try:
        db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)
        db.execute('PRAGMA query_only=ON')
        return db
    except sqlite3.DatabaseError as exc:
        raise RecuperacionError('No se pudo abrir la base en modo solo lectura.') from exc


def _expected_tables() -> set[str]:
    # Solo metadatos ORM; no abre conexión SQLite ni lee artefactos del modelo.
    from app.database import Base
    from app import models  # noqa: F401 — registra las 17 tablas en Base.metadata
    return set(Base.metadata.tables)


def verificar_integridad(path: Path) -> dict:
    """Validación de SQLite + FK + 17 tablas; no modifica ninguna fila."""
    with closing(_open_ro(path)) as db:
        try:
            result = db.execute('PRAGMA integrity_check').fetchone()
            if not result or result[0] != 'ok':
                raise RecuperacionError('PRAGMA integrity_check falló: base inconsistente.')
            if db.execute('PRAGMA foreign_key_check').fetchone() is not None:
                raise RecuperacionError('PRAGMA foreign_key_check encontró referencias inválidas.')
            tables = {name for (name,) in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
            expected = _expected_tables()
            if tables != expected:
                raise RecuperacionError('El esquema no coincide exactamente con las 17 tablas de Los Linos.')
            counts = {table: db.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
                      for table in sorted(expected)}
            return {'integridad': 'OK', 'tablas': len(tables), 'conteos': counts}
        except sqlite3.DatabaseError as exc:
            raise RecuperacionError('Error al verificar integridad o esquema SQLite.') from exc


def _manifest_path(backup: Path) -> Path:
    return Path(str(backup) + MANIFEST_EXTENSION)


def _create_exclusive_copy(source: Path, destination: Path) -> None:
    """Crea un destino nuevo. O_EXCL evita sobrescrituras incluso con carreras."""
    with source.open('rb') as reader:
        # Si otro proceso creó el destino primero, open('xb') falla SIN tocarlo.
        with destination.open('xb') as writer:
            try:
                shutil.copyfileobj(reader, writer, length=1024 * 1024)
                writer.flush()
                os.fsync(writer.fileno())
            except Exception:
                # Este fichero fue creado por nuestro 'xb': limpiar SOLO el propio.
                writer.close()
                destination.unlink(missing_ok=True)
                raise
    try:
        os.chmod(destination, 0o600)
    except OSError:
        pass  # En Windows, los permisos se administran con ACL del directorio.


def crear_respaldo(source: Path, folder: Path) -> tuple[Path, dict]:
    src = _demo_path(source)
    verificar_integridad(src)
    folder = folder.resolve()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    destination = folder / f'los_linos_PRUEBA_SINTETICA_respaldo_7R_{stamp}.db'
    manifest_file = _manifest_path(destination)
    if destination.exists() or manifest_file.exists():
        raise RecuperacionError('El respaldo ya existe; jamás se sobrescribe.')
    # backup API captura una instantánea transaccional, incluso si SQLite usa WAL.
    handle, temporal_name = tempfile.mkstemp(prefix='.snapshot_7r_', suffix='.db', dir=folder)
    os.close(handle)
    temporal = Path(temporal_name)
    try:
        with closing(_open_ro(src)) as input_db:
            with closing(sqlite3.connect(temporal)) as output_db:
                input_db.backup(output_db, pages=64, sleep=0.02)
        metadata = verificar_integridad(temporal)
        manifest = {
            'formato': 'LOS_LINOS_7R_RESPALDO_V1',
            'entorno': 'PRUEBA_SINTETICA',
            'fecha_utc': datetime.now(timezone.utc).isoformat(),
            'archivo': destination.name,
            'sha256': _sha256(temporal),
            'tablas': metadata['tablas'],
            'conteos': metadata['conteos'],
            'datos_personales': 'EL ARCHIVO SQLITE PUEDE CONTENER DATOS SENSIBLES; NO PUBLICAR',
        }
        _create_exclusive_copy(temporal, destination)
        try:
            with manifest_file.open('x', encoding='utf-8') as output:
                json.dump(manifest, output, indent=2, ensure_ascii=False)
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        return destination, manifest
    finally:
        temporal.unlink(missing_ok=True)


def verificar_respaldo(path: Path) -> dict:
    backup = path.resolve()
    manifest_file = _manifest_path(backup)
    if not manifest_file.is_file():
        raise RecuperacionError('Falta el manifiesto del respaldo. No restaurar sin trazabilidad.')
    try:
        manifest = json.loads(manifest_file.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise RecuperacionError('Manifiesto ilegible o inválido.') from exc
    if (manifest.get('formato') != 'LOS_LINOS_7R_RESPALDO_V1'
            or manifest.get('entorno') != 'PRUEBA_SINTETICA'
            or manifest.get('archivo') != backup.name):
        raise RecuperacionError('Manifiesto no pertenece a este respaldo sintético.')
    if not backup.is_file() or _sha256(backup) != manifest.get('sha256'):
        raise RecuperacionError('El respaldo fue alterado o está incompleto (SHA-256 no coincide).')
    metadata = verificar_integridad(backup)
    if metadata['tablas'] != manifest.get('tablas') or metadata['conteos'] != manifest.get('conteos'):
        raise RecuperacionError('Los conteos del respaldo no coinciden con el manifiesto.')
    return manifest


def restaurar_como_copia(backup: Path, destination: Path, original: Path) -> dict:
    """Restauración en fichero NUEVO, jamás inplace. El servidor debe estar detenido."""
    src = _demo_path(original)  # No necesita existir para recuperar desde respaldo.
    saved = backup.resolve()
    target = destination.resolve()
    if target.suffix.lower() != '.db' or 'RECUPERADA_7R' not in target.name.upper():
        raise RecuperacionError('El destino debe ser un archivo .db nuevo que incluya RECUPERADA_7R.')
    if target in (src, saved) or target.exists():
        raise RecuperacionError('Destino existente o coincidente con origen/respaldo: no sobrescribir.')
    if not target.parent.is_dir():
        raise RecuperacionError('Cree antes la carpeta de destino de la restauración.')
    manifest = verificar_respaldo(saved)
    created_here = False
    try:
        _create_exclusive_copy(saved, target)
        created_here = True
        metadata = verificar_integridad(target)
        if _sha256(target) != manifest['sha256'] or metadata['conteos'] != manifest['conteos']:
            raise RecuperacionError('La restauración no reprodujo el contenido del respaldo.')
        return {'destino': str(target), 'sha256': manifest['sha256'], 'integridad': 'OK',
                'tablas': metadata['tablas']}
    except Exception:
        if created_here:  # Nunca borrar un destino que apareció por una carrera externa.
            target.unlink(missing_ok=True)
        raise


def ensayar_restauracion(backup: Path, original: Path) -> dict:
    """Restauración de prueba en carpeta temporal que se elimina al finalizar."""
    _demo_path(original)
    with tempfile.TemporaryDirectory(prefix='los_linos_recuperacion_7r_') as directory:
        target = Path(directory) / 'PRUEBA_SINTETICA_RECUPERADA_7R.db'
        return restaurar_como_copia(backup, target, original)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Respaldo/recuperación 7R SOLO de SQLite sintética; nunca modifica origen')
    parser.add_argument('--base', type=Path, default=Path(DEMO_DB))
    choices = parser.add_mutually_exclusive_group(required=True)
    choices.add_argument('--verificar', action='store_true')
    choices.add_argument('--respaldar', action='store_true')
    choices.add_argument('--verificar-respaldo', action='store_true')
    choices.add_argument('--ensayar-restauracion', action='store_true')
    choices.add_argument('--restaurar', action='store_true')
    parser.add_argument('--directorio', type=Path, default=Path('respaldos_7r'))
    parser.add_argument('--respaldo', type=Path)
    parser.add_argument('--destino', type=Path)
    options = parser.parse_args(argv)
    try:
        _demo_path(options.base)
        if options.verificar:
            result = verificar_integridad(options.base)
            print(f'FASE 7R: INTEGRIDAD OK — {result["tablas"]} tablas (solo lectura).')
        elif options.respaldar:
            path, manifest = crear_respaldo(options.base, options.directorio)
            print(f'FASE 7R: RESPALDO CONSISTENTE CREADO: {path}')
            print(f'Manifiesto SHA-256: {_manifest_path(path)}')
        else:
            if options.respaldo is None:
                raise RecuperacionError('Debe indicar --respaldo para verificar o recuperar una instantánea.')
            if options.verificar_respaldo:
                verificar_respaldo(options.respaldo)
                print('FASE 7R: RESPALDO VERIFICADO — SHA-256, tablas, integridad y FK OK.')
            elif options.ensayar_restauracion:
                ensayar_restauracion(options.respaldo, options.base)
                print('FASE 7R: ENSAYO DE RESTAURACIÓN CORRECTO — copia temporal eliminada.')
            else:
                if options.destino is None:
                    raise RecuperacionError('Debe indicar --destino para restaurar en una copia nueva.')
                result = restaurar_como_copia(options.respaldo, options.destino, options.base)
                print(f'FASE 7R: RESTAURACIÓN DE COPIA CORRECTA: {result["destino"]}')
        return 0
    except (RecuperacionError, OSError, sqlite3.DatabaseError) as exc:
        print(f'FASE 7R: OPERACIÓN DETENIDA — {exc}')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
