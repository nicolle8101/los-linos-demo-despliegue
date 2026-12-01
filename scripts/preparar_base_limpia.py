"""Limpieza NO destructiva de los registros de ensayo concretos de Los Linos.

Por defecto sólo informa. Con --crear-copia crea otra base SQLite; nunca
modifica ni sobrescribe los archivos existentes. Aplicable únicamente al estado
comprobado con el propietario: cliente 1 erróneo, pedidos 1 y 2, pago S/ 200.

Ejecutar desde la raíz del proyecto, con Uvicorn detenido:
    python -m scripts.preparar_base_limpia
    python -m scripts.preparar_base_limpia --crear-copia
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
from datetime import datetime
from contextlib import closing
from decimal import Decimal
from pathlib import Path


class DatosNoCoinciden(RuntimeError):
    """No operar: la base no coincide exactamente con el caso de ensayo."""


def abrir_lectura(path: Path) -> sqlite3.Connection:
    if not path.is_file() or path.stat().st_size < 100:
        raise DatosNoCoinciden(f"No existe una base SQLite válida: {path}")
    with path.open("rb") as f:
        if f.read(16) != b"SQLite format 3\x00":
            raise DatosNoCoinciden(f"El archivo no es SQLite: {path}")
    uri = path.resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only=ON")
    return con


def decimal_igual(value, expected: str) -> bool:
    return value is not None and Decimal(str(value)) == Decimal(expected)


def inspeccionar(con: sqlite3.Connection) -> dict:
    """Validaciones estrictas. Si falla una, no se crea ni modifica nada."""
    required = {
        "cliente_comercial", "pedido_credito", "pago_liquidacion", "auditoria",
        "evaluacion_crediticia", "prediccion_stacking", "explicacion_shap",
        "hechos_evaluacion_credito", "dim_cliente_b2b",
    }
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not required <= tables:
        raise DatosNoCoinciden("Faltan tablas del sistema. No se puede limpiar esta base.")

    clientes = {r["id_cliente"]: dict(r) for r in con.execute(
        "SELECT id_cliente,nombre_comercial,tarifa_unitaria,linea_credito_max "
        "FROM cliente_comercial WHERE id_cliente IN (1,2)")}
    if set(clientes) != {1, 2}:
        raise DatosNoCoinciden("No existen exactamente los clientes con ID 1 y 2.")
    c1, c2 = clientes[1], clientes[2]
    if not (c1["nombre_comercial"].upper() == "CLI-0023" and
            c2["nombre_comercial"].upper() == "CLI-0023" and
            decimal_igual(c1["tarifa_unitaria"], "200") and
            decimal_igual(c1["linea_credito_max"], "0.25") and
            decimal_igual(c2["tarifa_unitaria"], "0.25") and
            decimal_igual(c2["linea_credito_max"], "200")):
        raise DatosNoCoinciden("Los clientes 1 y 2 no tienen los valores de las capturas; operación cancelada.")

    orders = {r["id_pedido"]: dict(r) for r in con.execute(
        "SELECT id_pedido,id_cliente,monto_total_soles,cantidad_panes "
        "FROM pedido_credito WHERE id_pedido IN (1,2,3)")}
    if set(orders) != {1, 2, 3}:
        raise DatosNoCoinciden("No se encontraron los pedidos 1, 2 y 3 esperados.")
    for i in (1, 2):
        if orders[i]["id_cliente"] != 1 or not decimal_igual(orders[i]["monto_total_soles"], "10000"):
            raise DatosNoCoinciden(f"El pedido {i} no es el ensayo erróneo esperado.")
    if (orders[3]["id_cliente"] != 2 or
            not decimal_igual(orders[3]["monto_total_soles"], "12.50")):
        raise DatosNoCoinciden("El pedido #3 no coincide con el registro correcto de S/ 12.50.")

    other = [int(r[0]) for r in con.execute(
        "SELECT id_pedido FROM pedido_credito WHERE id_cliente=1 AND id_pedido NOT IN (1,2)")]
    if other:
        raise DatosNoCoinciden(f"El cliente 1 tiene más pedidos {other}; se requiere revisión manual.")

    payments = [dict(r) for r in con.execute(
        "SELECT id_pago,id_pedido,monto_pagado_soles FROM pago_liquidacion "
        "WHERE id_pedido IN (1,2) ORDER BY id_pago")]
    if not (len(payments) == 1 and payments[0]["id_pedido"] == 2 and
            decimal_igual(payments[0]["monto_pagado_soles"], "200")):
        raise DatosNoCoinciden("Los pagos de los pedidos #1 y #2 no coinciden con la prueba registrada.")

    if con.execute("SELECT COUNT(*) FROM evaluacion_crediticia WHERE id_cliente=1").fetchone()[0]:
        raise DatosNoCoinciden("El cliente 1 ya tiene evaluaciones ML: no limpiar automáticamente.")
    if con.execute("SELECT COUNT(*) FROM hechos_evaluacion_credito").fetchone()[0]:
        raise DatosNoCoinciden("El datamart OLAP ya tiene hechos: no limpiar automáticamente.")
    if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise DatosNoCoinciden("La integridad de SQLite no es correcta. Se detuvo la operación.")
    if list(con.execute("PRAGMA foreign_key_check")):
        raise DatosNoCoinciden("Existen referencias de clave foránea inconsistentes.")
    return {"cliente_incorrecto": 1, "cliente_a_conservar": 2,
            "pedidos_a_quitar": [1, 2], "pedido_a_conservar": 3,
            "pago_a_quitar": payments[0]["id_pago"],
            "pedido_correcto_soles": float(orders[3]["monto_total_soles"])}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def crear_copia_limpia(source: Path, target: Path) -> dict:
    """SQLite backup -> limpieza de COPY -> validación -> rename atómico."""
    source = source.resolve(); target = target.resolve()
    if source == target or target.exists():
        raise DatosNoCoinciden("La salida ya existe o coincide con la fuente. Nunca se sobrescribe.")
    if not target.parent.is_dir():
        raise DatosNoCoinciden("La carpeta de salida no existe.")
    with closing(abrir_lectura(source)) as input_con:
        plan = inspeccionar(input_con)
        old_hash = sha256(source)
        temporary = target.with_name(target.name + ".temporal")
        if temporary.exists():
            raise DatosNoCoinciden("Existe un temporal previo. Revisarlo antes de continuar.")
        try:
            output_con = sqlite3.connect(str(temporary))
            try:
                input_con.backup(output_con)
                output_con.execute("PRAGMA foreign_keys=ON")
                # Retirar de la copia las entradas de auditoría DE LOS ENSAYOS descartados.
                affected = ["cliente_comercial:1", "pedido_credito:1", "pedido_credito:2",
                            f"pago_liquidacion:{plan['pago_a_quitar']}"]
                output_con.executemany(
                    "DELETE FROM auditoria WHERE entidad_afectada=?",
                    [(s,) for s in affected])
                output_con.execute("DELETE FROM pago_liquidacion WHERE id_pago=?", (plan["pago_a_quitar"],))
                output_con.execute("DELETE FROM pedido_credito WHERE id_pedido IN (1,2)")
                output_con.execute("DELETE FROM cliente_comercial WHERE id_cliente=1")
                if output_con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise DatosNoCoinciden("La copia no pasó integrity_check.")
                if list(output_con.execute("PRAGMA foreign_key_check")):
                    raise DatosNoCoinciden("La copia no pasó foreign_key_check.")
                if output_con.execute("SELECT COUNT(*) FROM pedido_credito WHERE id_pedido=3 AND id_cliente=2 AND monto_total_soles=12.5").fetchone()[0] != 1:
                    raise DatosNoCoinciden("El pedido correcto #3 no se conservó correctamente.")
                if output_con.execute("SELECT COUNT(*) FROM usuario").fetchone()[0] != input_con.execute("SELECT COUNT(*) FROM usuario").fetchone()[0]:
                    raise DatosNoCoinciden("La copia no conservó todos los usuarios.")
                output_con.commit()
            finally:
                output_con.close()
            if sha256(source) != old_hash:
                raise DatosNoCoinciden("La base origen cambió mientras se creaba la copia. Detenga el servidor y reintente.")
            os.replace(temporary, target)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
    return {**plan, "origen": str(source), "salida": str(target),
            "sha256_origen": old_hash, "sha256_copia": sha256(target)}


def main(argv=None):
    p = argparse.ArgumentParser(description="Preview o copia limpia, sin alterar la base original")
    p.add_argument("--origen", type=Path, default=Path("los_linos_local.db"))
    p.add_argument("--salida", type=Path, default=Path("los_linos_demo_limpia.db"))
    p.add_argument("--crear-copia", action="store_true", help="Crea una copia limpia; NUNCA reemplaza la original")
    args = p.parse_args(argv)
    try:
        with closing(abrir_lectura(args.origen)) as con:
            plan = inspeccionar(con)
        print("VALIDACIÓN DE DATOS DE ENSAYO: COINCIDE")
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        if not args.crear_copia:
            print("SOLO VISTA PREVIA. No se ha modificado ningún archivo.")
            print("Para crear otra base: python -m scripts.preparar_base_limpia --crear-copia")
            return 0
        result = crear_copia_limpia(args.origen, args.salida)
        manifest = args.salida.with_name(args.salida.stem + "_informe.json")
        # Solo crea informe si no existe (nunca sobrescribe).
        with manifest.open("x", encoding="utf-8") as f:
            json.dump({**result, "fecha_reporte": datetime.now().isoformat(timespec="seconds")},
                      f, indent=2, ensure_ascii=False)
        print("COPIA LIMPIA GENERADA; ORIGINAL INTACTO:", args.salida)
        print("Informe:", manifest)
        print("No se ha activado la copia. Revísala antes de cambiar de base de datos.")
        return 0
    except (DatosNoCoinciden, sqlite3.Error, FileExistsError) as exc:
        print("DETENIDO POR SEGURIDAD:", str(exc))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
