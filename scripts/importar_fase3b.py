"""Importación Fase 3B: catálogo a COPIA de SQLite y operaciones a SQLite EXTERNO.

Nunca modifica la base original, jamás genera pagos ni pedidos ficticios.
Modo predeterminado: vista previa sin cambios. Python estándar, sin dependencias nuevas.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sqlite3
import tempfile
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path
from datetime import date

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "importacion_fase3b"
DEFAULT_SOURCE = ROOT / "los_linos_demo_limpia.db"
DEFAULT_TARGET = ROOT / "los_linos_demo_22_clientes.db"
DEFAULT_HISTORY = ROOT / "los_linos_historial_referencia.db"
COLUMNS_CATALOG = (
    "nombre_comercial", "segmento_b2b", "modalidad_cobro", "tarifa_ultima_observada",
    "linea_credito_catalogo", "antiguedad_meses_catalogo", "fecha_ultima_operacion",
    "vuelta_historica_catalogo", "origen",
)
COLUMNS_HISTORY = (
    "codigo_registro", "fecha_evaluacion", "id_cliente", "nombre_cliente",
    "segmento_b2b", "vuelta_reparto", "modalidad_cobro", "tarifa_unitaria_soles",
    "antiguedad_meses", "linea_credito_max_soles", "cantidad_panes_ciclo",
    "saldo_pendiente_previo_soles", "dias_atraso_previos", "pagos_incompletos_ult3m",
    "estado_morosidad", "segmento_normalizado", "vuelta_historica_normalizada",
    "cobro_normalizado",
)
SEGMENTS = {"Bodega", "Colegio", "Fabrica", "Jugueria"}
METHODS = {"Diario_10am_Efectivo", "Diario_Yape", "Mensual_Boleta", "Semanal_Sabado_Yape"}
ROUTES_HIST = {"1ra_Vuelta", "2da_Vuelta", "3ra_Vuelta", "Turno_Colegios"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_csv(path: Path, expected: tuple[str, ...]) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if tuple(reader.fieldnames or ()) != expected:
            raise ValueError(f"Columnas inesperadas en {path.name}")
        return list(reader)


def dec(text: str, field: str, *, allow_null=False):
    if text is None or str(text).strip() == "":
        if allow_null:
            return None
        raise ValueError(f"Valor obligatorio ausente en {field}")
    try:
        value = Decimal(str(text))
    except InvalidOperation as e:
        raise ValueError(f"Número inválido en {field}: {text!r}") from e
    if not value.is_finite():
        raise ValueError(f"Valor numérico no finito en {field}")
    return value


def validate_inputs() -> tuple[list[dict], list[dict], dict]:
    manifest_path = DATA / "manifest.json"
    catalog_path = DATA / "clientes_catalogo_22.csv"
    history_path = DATA / "historial_referencia_3200.csv"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if sha256(catalog_path) != manifest["csv_catalogo_sha256"]:
        raise ValueError("El CSV de clientes no coincide con el manifiesto de origen")
    if sha256(history_path) != manifest["csv_historico_sha256"]:
        raise ValueError("El CSV histórico no coincide con el manifiesto de origen")
    clients = read_csv(catalog_path, COLUMNS_CATALOG)
    operations = read_csv(history_path, COLUMNS_HISTORY)
    if len(clients) != 22 or len(operations) != 3200:
        raise ValueError("Se esperaban 22 clientes y 3200 operaciones únicas")
    names = [c["nombre_comercial"].strip() for c in clients]
    if len(set(n.casefold() for n in names)) != 22 or set(names) != {f"CLI-{i:03d}" for i in range(1, 23)}:
        raise ValueError("Catálogo de clientes incompleto o duplicado")
    for c in clients:
        if c["segmento_b2b"] not in SEGMENTS or c["modalidad_cobro"] not in METHODS:
            raise ValueError(f"Segmento o modalidad inválida: {c['nombre_comercial']}")
        if c["vuelta_historica_catalogo"] not in ROUTES_HIST:
            raise ValueError("Categoría histórica de vuelta no reconocida")
        if dec(c["tarifa_ultima_observada"], "tarifa") <= 0:
            raise ValueError("Tarifa no positiva")
        if dec(c["linea_credito_catalogo"], "línea de crédito") <= 0:
            raise ValueError("Línea de crédito no positiva")
        if dec(c["antiguedad_meses_catalogo"], "antigüedad") < 0:
            raise ValueError("Antigüedad negativa")
        date.fromisoformat(c["fecha_ultima_operacion"])
    codes = set()
    names_hist = set()
    for row in operations:
        code = row["codigo_registro"]
        if code in codes:
            raise ValueError(f"Código histórico duplicado: {code}")
        codes.add(code)
        date.fromisoformat(row["fecha_evaluacion"])
        if row["segmento_normalizado"] not in SEGMENTS or row["cobro_normalizado"] not in METHODS:
            raise ValueError(f"Categoría desconocida en {code}")
        if row["vuelta_historica_normalizada"] not in ROUTES_HIST:
            raise ValueError(f"Vuelta histórica desconocida en {code}")
        if row["estado_morosidad"] not in ("0", "1"):
            raise ValueError(f"Etiqueta inválida en {code}")
        i = int(row["id_cliente"])
        if not 1 <= i <= 22 or row["nombre_cliente"] != f"CLI-{i:03d}":
            raise ValueError(f"Cliente inconsistente en {code}")
        for col in ("cantidad_panes_ciclo", "saldo_pendiente_previo_soles", "dias_atraso_previos"):
            dec(row[col], col, allow_null=True)
        names_hist.add(row["nombre_cliente"])
    if names_hist != set(names):
        raise ValueError("Operaciones no coinciden con los 22 clientes del catálogo")
    return clients, operations, manifest


def validate_source(source: Path, clients: list[dict]) -> dict:
    if not source.is_file():
        raise FileNotFoundError(f"No se encontró la base limpia: {source}")
    uri = f"file:{source.resolve().as_posix()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("La base SQLite de origen no supera integrity_check")
        present = {x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"cliente_comercial", "pedido_credito", "pago_liquidacion", "usuario"} <= present:
            raise ValueError("La base SQLite no tiene el esquema esperado de Los Linos")
        current = db.execute("SELECT id_cliente, nombre_comercial FROM cliente_comercial").fetchall()
        current_names = {str(name).casefold(): ident for ident,name in current}
        duplicates = [c["nombre_comercial"] for c in clients if c["nombre_comercial"].casefold() in current_names]
        if duplicates:
            raise ValueError(f"Hay clientes históricos ya registrados: {duplicates}. Se detuvo para evitar duplicados.")
        orders = db.execute("SELECT COUNT(*) FROM pedido_credito").fetchone()[0]
        users = db.execute("SELECT COUNT(*) FROM usuario").fetchone()[0]
    return {"clientes_existentes": len(current), "pedidos_existentes":orders, "usuarios_existentes":users,
            "clientes_nuevos": len(clients), "nombres_existentes": [name for _,name in current]}


def build_history_db(db_path: Path, operations: list[dict], manifest: dict) -> None:
    with closing(sqlite3.connect(db_path)) as db:
        definitions = []
        for col in COLUMNS_HISTORY:
            if col == "codigo_registro":
                definitions.append('"codigo_registro" TEXT PRIMARY KEY NOT NULL')
            elif col in ("id_cliente", "estado_morosidad"):
                definitions.append(f'"{col}" INTEGER')
            else:
                definitions.append(f'"{col}" TEXT')
        db.execute(f"CREATE TABLE operaciones_historicas ({', '.join(definitions)})")
        db.execute("CREATE INDEX idx_ref_cliente_fecha ON operaciones_historicas(nombre_cliente, fecha_evaluacion)")
        columns = ", ".join('"'+x+'"' for x in COLUMNS_HISTORY)
        slots = ",".join("?" for _ in COLUMNS_HISTORY)
        data = [tuple((int(r[k]) if k in ("id_cliente","estado_morosidad") else r[k] or None) for k in COLUMNS_HISTORY) for r in operations]
        db.executemany(f"INSERT INTO operaciones_historicas ({columns}) VALUES ({slots})", data)
        db.execute("CREATE TABLE manifiesto (clave TEXT PRIMARY KEY, valor TEXT NOT NULL)")
        db.executemany("INSERT INTO manifiesto(clave,valor) VALUES(?,?)",[(k,json.dumps(v,ensure_ascii=False)) for k,v in manifest.items()])
        if db.execute("SELECT COUNT(*) FROM operaciones_historicas").fetchone()[0] != 3200:
            raise ValueError("No se conservaron las 3200 operaciones")
        db.commit()


def create_copies(source: Path, target: Path, history: Path, clients: list[dict], operations: list[dict], manifest: dict):
    if source.resolve() in (target.resolve(), history.resolve()) or target.resolve() == history.resolve():
        raise ValueError("Las rutas de las copias deben ser distintas del original")
    if target.exists() or history.exists():
        raise FileExistsError("Ya existe un archivo de destino. No se sobrescribió nada; elige un nombre distinto.")
    if target.parent.resolve() != ROOT.resolve() or history.parent.resolve() != ROOT.resolve():
        raise ValueError("Por seguridad las copias solo pueden crearse en la carpeta del proyecto")
    with tempfile.NamedTemporaryFile(dir=ROOT, prefix=".fase3b_app_",suffix=".db", delete=False) as ft:
        tmp_app = Path(ft.name)
    with tempfile.NamedTemporaryFile(dir=ROOT, prefix=".fase3b_hist_",suffix=".db", delete=False) as ft:
        tmp_hist = Path(ft.name)
    created=[]
    try:
        with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(tmp_app)) as dst:
            src.backup(dst)
        with closing(sqlite3.connect(tmp_app)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            for c in clients:
                values = (
                    c["nombre_comercial"],c["segmento_b2b"],c["modalidad_cobro"],
                    str(dec(c["tarifa_ultima_observada"],"tarifa")),
                    str(dec(c["linea_credito_catalogo"],"línea")),
                    int(c["antiguedad_meses_catalogo"])
                )
                # Si la base origen ya fue migrada a 7B, mantener la clave
                # histórica inmutable en las copias recién importadas.
                if "codigo_referencia" in {col[1] for col in db.execute("PRAGMA table_info(cliente_comercial)")}:
                    db.execute('''INSERT INTO cliente_comercial
                        (nombre_comercial, segmento_b2b, modalidad_cobro, tarifa_unitaria, linea_credito_max, antiguedad_meses, codigo_referencia)
                        VALUES (?,?,?,?,?,?,?)''', values+(c["nombre_comercial"],))
                else:
                    db.execute('''INSERT INTO cliente_comercial
                        (nombre_comercial, segmento_b2b, modalidad_cobro, tarifa_unitaria, linea_credito_max, antiguedad_meses)
                        VALUES (?,?,?,?,?,?)''', values)
            if db.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("Fallo de integridad referencial")
            db.commit()
            db_count = db.execute("SELECT COUNT(*) FROM cliente_comercial").fetchone()[0]
            if db_count < 22:
                raise ValueError("La base copiada no tiene los clientes esperados")
        build_history_db(tmp_hist, operations, manifest)
        if target.exists() or history.exists():
            raise FileExistsError("Se creó un destino durante el procesamiento; no se reemplazó")
        # Destinos nuevos, sin modificación de archivos previos.
        tmp_app.rename(target);created.append(target)
        tmp_hist.rename(history);created.append(history)
        return {"base_aplicacion":str(target),"base_referencia_historica":str(history),
                "clientes_importados":22,"operaciones_historicas_separadas":3200,
                "se_crearon_pedidos_o_pagos":False}
    except Exception:
        for item in created:
            item.unlink(missing_ok=True)
        raise
    finally:
        tmp_app.unlink(missing_ok=True)
        tmp_hist.unlink(missing_ok=True)


def main(argv=None):
    parser=argparse.ArgumentParser(description="Los Linos: vista previa/importación segura del catálogo histórico (Fase 3B)")
    parser.add_argument("--crear-copia", action="store_true",help="Crear dos bases nuevas SIN modificar el origen")
    parser.add_argument("--origen",type=Path,default=DEFAULT_SOURCE,help="Ruta a la base limpia del sistema")
    parser.add_argument("--destino",type=Path,default=DEFAULT_TARGET,help="Ruta de la copia con los 22 clientes")
    parser.add_argument("--historial-destino",type=Path,default=DEFAULT_HISTORY,help="Nueva base de referencia histórica")
    args=parser.parse_args(argv)
    clients, operations, manifest=validate_inputs()
    state=validate_source(args.origen,clients)
    print("VALIDACIÓN DE FASE 3B: CORRECTA")
    print(json.dumps({**state,"operaciones_historicas":len(operations),"rutas_historicas_colegios":manifest["historico_ruta_colegios"],
                      "faltantes":manifest["ausentes"],"destino":str(args.destino)},indent=2,ensure_ascii=False))
    print("ATENCIÓN: la tarifa y antigüedad importadas son HISTÓRICAS, confírmalas antes de usarlas operativamente.")
    print("NO se crearán pedidos, pagos, vencimientos ni métricas ML a partir del Excel.")
    if args.crear_copia:
        result=create_copies(args.origen,args.destino,args.historial_destino,clients,operations,manifest)
        print("COPIAS NUEVAS CREADAS; ORIGINAL INTACTO")
        print(json.dumps(result,indent=2,ensure_ascii=False))
        print("Activa la copia con: $env:DATABASE_URL = 'sqlite:///./los_linos_demo_22_clientes.db'")
    else:
        print("SOLO VISTA PREVIA; no se ha modificado ningún archivo.")
        print("Para continuar: python -m scripts.importar_fase3b --crear-copia")


if __name__ == "__main__":
    main()
