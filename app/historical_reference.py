"""Consulta histórica 2024-2025 en SQLite de SOLO LECTURA.

Los registros son *referencias de un dataset*, no movimientos contables:
NO se crean pedidos, cobros, vencimientos, saldos operativos ni decisiones.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
import re
import sqlite3

from .credit_features import calendar_values
from .credit_quality import historical_quality

CLIENT_CODE = re.compile(r"^CLI-\d{3}$")
OP_CODE = re.compile(r"^OP-\d{8}$")
EXPECTED_COLUMNS = {
    "codigo_registro", "fecha_evaluacion", "id_cliente", "nombre_cliente",
    "segmento_normalizado", "vuelta_historica_normalizada", "cobro_normalizado",
    "tarifa_unitaria_soles", "antiguedad_meses", "linea_credito_max_soles",
    "cantidad_panes_ciclo", "saldo_pendiente_previo_soles", "dias_atraso_previos",
    "pagos_incompletos_ult3m", "estado_morosidad",
}
VALID_SEGMENTS = {"Bodega", "Colegio", "Fabrica", "Jugueria"}
VALID_ROUTES = {"1ra_Vuelta", "2da_Vuelta", "3ra_Vuelta", "Turno_Colegios"}
VALID_METHODS = {"Diario_10am_Efectivo", "Diario_Yape", "Mensual_Boleta", "Semanal_Sabado_Yape"}
HISTORICAL_NOTE = (
    "Referencias históricas de 2024–2025; no son pedidos, cobranzas ni saldos "
    "actuales registrados en la aplicación. La etiqueta de morosidad es la del "
    "conjunto de datos, no evidencia individual de pagos."
)
REPLAY_NOTE = (
    "Reproducción técnica retrospectiva con el modelo real. Una operación de este "
    "mismo conjunto histórico pudo participar en el entrenamiento: no es validación "
    "independiente ni predicción prospectiva, y no autoriza decisiones crediticias. "
    "El resultado NO se registra en las tablas operativas."
)


class HistoryUnavailable(RuntimeError):
    pass


class HistoryRecordNotFound(LookupError):
    pass


class UnusableHistory(ValueError):
    def __init__(self, reasons: list[str]):
        self.reasons = reasons
        super().__init__("La operación histórica no tiene datos suficientes o válidos: " + ", ".join(reasons))


class HistoricalReference:
    def __init__(self, path: Path):
        self.path = Path(path)

    @contextmanager
    def _db(self):
        if not self.path.is_file():
            raise HistoryUnavailable("No se encuentra los_linos_historial_referencia.db. Ejecute primero la Fase 3B.")
        uri = f"file:{self.path.resolve().as_posix()}?mode=ro"
        try:
            with closing(sqlite3.connect(uri, uri=True, timeout=4)) as conn:
                conn.row_factory = sqlite3.Row
                cols = {r[1] for r in conn.execute("PRAGMA table_info('operaciones_historicas')")}
                if not EXPECTED_COLUMNS <= cols:
                    raise HistoryUnavailable("La base de referencia no tiene las columnas esperadas de la Fase 3B.")
                yield conn
        except sqlite3.DatabaseError as exc:
            raise HistoryUnavailable("No se pudo consultar la base histórica en modo lectura.") from exc

    def status(self):
        try:
            with self._db() as conn:
                row = conn.execute("""SELECT COUNT(*) AS n, MIN(fecha_evaluacion) AS inicio,
                    MAX(fecha_evaluacion) AS fin, COUNT(DISTINCT nombre_cliente) AS clientes
                    FROM operaciones_historicas""").fetchone()
            return {"disponible": True, "operaciones": row["n"], "clientes_con_historial":row["clientes"],
                    "fecha_inicio":row["inicio"], "fecha_fin":row["fin"],
                    "fuente": "los_linos_historial_referencia.db (Fase 3B)", "advertencia": HISTORICAL_NOTE}
        except HistoryUnavailable as exc:
            return {"disponible": False, "operaciones":0, "clientes_con_historial":0,
                    "fecha_inicio":None, "fecha_fin":None, "advertencia":str(exc)}

    def client_history(self, client_code: str, *, limit: int=20, offset: int=0):
        if not CLIENT_CODE.fullmatch(client_code):
            raise HistoryRecordNotFound("El cliente no tiene un código histórico CLI-001...CLI-022.")
        if not (1 <= limit <= 50) or not (0 <= offset <= 100000):
            raise ValueError("Límite y desplazamiento fuera del rango permitido.")
        with self._db() as conn:
            totals = conn.execute("""SELECT COUNT(*) AS n, MIN(fecha_evaluacion) AS inicio,
                MAX(fecha_evaluacion) AS fin,
                SUM(CASE WHEN cantidad_panes_ciclo IS NULL THEN 1 ELSE 0 END) AS sin_cantidad,
                SUM(CASE WHEN saldo_pendiente_previo_soles IS NULL THEN 1 ELSE 0 END) AS sin_saldo,
                SUM(CASE WHEN dias_atraso_previos IS NULL THEN 1 ELSE 0 END) AS sin_atraso
                FROM operaciones_historicas WHERE nombre_cliente=?""", (client_code,)).fetchone()
            records = conn.execute("""SELECT codigo_registro,fecha_evaluacion,nombre_cliente,
                segmento_normalizado,vuelta_historica_normalizada,
                cantidad_panes_ciclo,tarifa_unitaria_soles,saldo_pendiente_previo_soles,
                dias_atraso_previos,pagos_incompletos_ult3m,estado_morosidad
                FROM operaciones_historicas WHERE nombre_cliente=?
                ORDER BY fecha_evaluacion DESC,codigo_registro DESC LIMIT ? OFFSET ?""",
                (client_code, limit, offset)).fetchall()
        return {"cliente": client_code, "total": totals["n"], "fecha_inicio":totals["inicio"],
                "fecha_fin":totals["fin"], "faltantes": {"cantidad_panes_ciclo":totals["sin_cantidad"] or 0,
                    "saldo_pendiente_previo_soles":totals["sin_saldo"] or 0,
                    "dias_atraso_previos":totals["sin_atraso"] or 0},
                "limite":limit, "desplazamiento":offset,
                "operaciones": [dict(r) for r in records], "advertencia": HISTORICAL_NOTE}

    def operation(self, code: str):
        if not OP_CODE.fullmatch(code):
            raise HistoryRecordNotFound("Código de operación histórica inválido.")
        with self._db() as conn:
            row = conn.execute("SELECT * FROM operaciones_historicas WHERE codigo_registro=?", (code,)).fetchone()
        if row is None:
            raise HistoryRecordNotFound("Operación histórica no encontrada.")
        # No se transportan datos de pagos inexistentes al modelo OLTP.
        return {"codigo_registro":code, "datos":dict(row), "advertencia": HISTORICAL_NOTE}

    @staticmethod
    def _decimal(value, field, missing, *, integer=False, positive=False):
        if value is None or str(value).strip()=="":
            missing.append(field + " (ausente)")
            return None
        try:
            n = Decimal(str(value))
            if not n.is_finite() or n < 0 or (positive and n <= 0):
                raise ValueError
            if integer and n != n.to_integral_value():
                raise ValueError
            return int(n) if integer else n
        except (ValueError, InvalidOperation):
            missing.append(field + " (inválido)")
            return None

    def prepare(self, code: str):
        item = self.operation(code)
        d = item["datos"]
        missing = []
        qty = self._decimal(d["cantidad_panes_ciclo"], "cantidad_panes_ciclo", missing, integer=True, positive=True)
        price = self._decimal(d["tarifa_unitaria_soles"], "tarifa_unitaria_soles", missing, positive=True)
        line = self._decimal(d["linea_credito_max_soles"], "linea_credito_max_soles", missing, positive=True)
        prior = self._decimal(d["saldo_pendiente_previo_soles"], "saldo_pendiente_previo_soles", missing)
        age = self._decimal(d["antiguedad_meses"], "antiguedad_meses", missing, integer=True)
        late = self._decimal(d["dias_atraso_previos"], "dias_atraso_previos", missing, integer=True)
        incomplete = self._decimal(d["pagos_incompletos_ult3m"], "pagos_incompletos_ult3m", missing, integer=True)
        for field, permitted in [("segmento_normalizado",VALID_SEGMENTS),
                                 ("vuelta_historica_normalizada",VALID_ROUTES),
                                 ("cobro_normalizado",VALID_METHODS)]:
            if d.get(field) not in permitted:
                missing.append(field + " (categoría desconocida)")
        try:
            when=date.fromisoformat(d["fecha_evaluacion"])
            if not (date(2024,1,1) <= when <= date(2025,12,31)):
                raise ValueError
        except (ValueError, TypeError):
            missing.append("fecha_evaluacion (inválida)")
            when=None
        base = {"codigo_registro":code, "cliente":d["nombre_cliente"],
                "fecha_operacion_historica":d["fecha_evaluacion"],
                "preparado":not missing, "campos_con_problemas":missing,
                "advertencia":REPLAY_NOTE, "variables_crudas":None,
                "fuentes": {"observadas":"Valores CONSIGNADOS en el dataset histórico; no equivalen a observación bancaria ni a comprobantes de pago.",
                            "calculadas":"monto_credito_soles, ratio_linea_utilizada y calendario 2024–2025 derivados para OE1."}}
        if missing:
            return base
        amount = (Decimal(qty)*price).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)
        ratio = round(min(float((prior+amount)/line), 1.35),4)
        weekend,school,season = calendar_values(when)
        base["variables_crudas"]={
            "antiguedad_meses":age,
            "linea_credito_max_soles":float(line),
            "cantidad_panes_ciclo":qty,
            "monto_credito_soles":float(amount),
            "saldo_pendiente_previo_soles":float(prior),
            "dias_atraso_previos":late,
            "ratio_linea_utilizada":ratio,
            "pagos_incompletos_ult3m":incomplete,
            "tarifa_unitaria_soles":float(price),
            "es_temporada_escolar":school,
            "es_fin_semana_o_feriado":weekend,
            "estacion_anio":season,
            "segmento_b2b":d["segmento_normalizado"],
            "vuelta_reparto":d["vuelta_historica_normalizada"],
            "modalidad_cobro":d["cobro_normalizado"],
        }
        base["calidad_historica"] = historical_quality(base["variables_crudas"])
        base["nota_ruta"]=("Turno_Colegios es una categoría del modelo entrenado, "
                           "NO una cuarta vuelta real.") if d["vuelta_historica_normalizada"]=="Turno_Colegios" else None
        return base
