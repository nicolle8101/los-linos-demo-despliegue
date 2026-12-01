"""Esquema relacional conservando los nombres del AGENTS.md (10 OLTP + 7 OLAP)."""
from sqlalchemy import (
    Boolean, BigInteger, Integer, String, Text, Numeric, Date, DateTime, Time,
    ForeignKey, JSON, UniqueConstraint, text
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.postgresql import JSONB
from .database import Base

# PostgreSQL: bigint; SQLite: INTEGER PRIMARY KEY para autoincremento.
PK = BigInteger().with_variant(Integer, "sqlite")
JSON_FIELD = JSON().with_variant(JSONB, "postgresql")

class Usuario(Base):
    __tablename__ = "usuario"
    id_usuario: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    nombre_completo: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    rol_acceso: Mapped[str] = mapped_column(String(30), nullable=False)
    credencial_hash: Mapped[str] = mapped_column(Text, nullable=False)
    estado_activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

class Auditoria(Base):
    __tablename__ = "auditoria"
    id_auditoria: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuario.id_usuario"), nullable=False)
    fecha_hora: Mapped[object] = mapped_column(DateTime, nullable=False)
    accion_ejecutada: Mapped[str] = mapped_column(String(120), nullable=False)
    entidad_afectada: Mapped[str] = mapped_column(String(120), nullable=False)

class ClienteComercial(Base):
    __tablename__ = "cliente_comercial"
    id_cliente: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    nombre_comercial: Mapped[str] = mapped_column(String(160), nullable=False)
    segmento_b2b: Mapped[str] = mapped_column(String(30), nullable=False)
    modalidad_cobro: Mapped[str] = mapped_column(String(30), nullable=False)
    tarifa_unitaria: Mapped[object] = mapped_column(Numeric(5, 2), nullable=False)
    linea_credito_max: Mapped[object] = mapped_column(Numeric(12, 2), nullable=False)
    antiguedad_meses: Mapped[int] = mapped_column(Integer, nullable=False)
    # Fase 7B: baja logica. Mantiene ID y relaciones historicas intactas.
    estado_activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    # Código inmutable del catálogo de referencia 2024–2025 (no es alias comercial).
    codigo_referencia: Mapped[str | None] = mapped_column(String(20), nullable=True, unique=True)

class VueltaReparto(Base):
    __tablename__ = "vuelta_reparto"
    id_vuelta: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    nombre_vuelta: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    horario_salida: Mapped[object] = mapped_column(Time, nullable=False)
    tipo_envase: Mapped[str] = mapped_column(String(60), nullable=False)
    color_distintivo: Mapped[str] = mapped_column(String(30), nullable=False)

class PedidoCredito(Base):
    __tablename__ = "pedido_credito"
    id_pedido: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    id_cliente: Mapped[int] = mapped_column(ForeignKey("cliente_comercial.id_cliente"), nullable=False)
    id_vuelta: Mapped[int] = mapped_column(ForeignKey("vuelta_reparto.id_vuelta"), nullable=False)
    fecha_despacho: Mapped[object] = mapped_column(Date, nullable=False)
    fecha_vencimiento: Mapped[object] = mapped_column(Date, nullable=False)
    cantidad_panes: Mapped[int] = mapped_column(Integer, nullable=False)
    monto_total_soles: Mapped[object] = mapped_column(Numeric(12, 2), nullable=False)
    estado_pago: Mapped[str] = mapped_column(String(30), nullable=False)
    # Fase 7C: estado del PEDIDO (independiente del estado de COBRANZA).
    # Para registros antiguos no existe prueba de despacho: se conserva SIN_VERIFICAR.
    estado_operativo: Mapped[str] = mapped_column(String(24), nullable=False,
        default="REGISTRADO", server_default=text("'REGISTRADO'"))
    fecha_hora_confirmacion: Mapped[object | None] = mapped_column(DateTime, nullable=True)
    motivo_confirmacion: Mapped[str | None] = mapped_column(String(160), nullable=True)
    fecha_hora_cancelacion: Mapped[object | None] = mapped_column(DateTime, nullable=True)
    motivo_cancelacion: Mapped[str | None] = mapped_column(String(160), nullable=True)
    historial_cambios: Mapped[list] = mapped_column(JSON_FIELD, nullable=False, default=list, server_default=text("'[]'"))

class PagoLiquidacion(Base):
    __tablename__ = "pago_liquidacion"
    id_pago: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    id_pedido: Mapped[int] = mapped_column(ForeignKey("pedido_credito.id_pedido"), nullable=False)
    fecha_hora_pago: Mapped[object] = mapped_column(DateTime, nullable=False)
    monto_pagado_soles: Mapped[object] = mapped_column(Numeric(12, 2), nullable=False)
    medio_pago: Mapped[str] = mapped_column(String(40), nullable=False)
    dias_mora_calculados: Mapped[int] = mapped_column(Integer, nullable=False)
    # Fase 7D: registro contable original inmutable. ANULADO no es un reintegro bancario.
    estado_registro: Mapped[str] = mapped_column(String(16), nullable=False,
        default="VIGENTE", server_default=text("'VIGENTE'"))
    fecha_hora_anulacion: Mapped[object | None] = mapped_column(DateTime, nullable=True)
    motivo_anulacion: Mapped[str | None] = mapped_column(String(160), nullable=True)
    id_usuario_anulacion: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    id_pago_origen: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

class EvaluacionCrediticia(Base):
    __tablename__ = "evaluacion_crediticia"
    id_evaluacion: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    id_cliente: Mapped[int] = mapped_column(ForeignKey("cliente_comercial.id_cliente"), nullable=False)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuario.id_usuario"), nullable=False)
    fecha_evaluacion: Mapped[object] = mapped_column(DateTime, nullable=False)
    dias_atraso_previos: Mapped[int] = mapped_column(Integer, nullable=False)
    ratio_linea_usada: Mapped[object] = mapped_column(Numeric(6, 3), nullable=False)
    pagos_incompletos_3m: Mapped[int] = mapped_column(Integer, nullable=False)
    estado_evaluacion: Mapped[str] = mapped_column(String(30), nullable=False)

class VersionModelo(Base):
    __tablename__ = "version_modelo"
    id_version_modelo: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    codigo_version: Mapped[str] = mapped_column(String(30), nullable=False)
    fecha_entrenamiento: Mapped[object] = mapped_column(Date, nullable=False)
    metrica_roc_auc: Mapped[object] = mapped_column(Numeric(6, 4), nullable=False)
    metrica_recall: Mapped[object] = mapped_column(Numeric(6, 4), nullable=False)

class PrediccionStacking(Base):
    __tablename__ = "prediccion_stacking"
    id_prediccion: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    id_evaluacion: Mapped[int] = mapped_column(ForeignKey("evaluacion_crediticia.id_evaluacion"), nullable=False, unique=True)
    id_version_modelo: Mapped[int] = mapped_column(ForeignKey("version_modelo.id_version_modelo"), nullable=False)
    probabilidad_riesgo: Mapped[object] = mapped_column(Numeric(6, 4), nullable=False)
    categoria_riesgo: Mapped[str] = mapped_column(String(30), nullable=False)
    umbral_aplicado: Mapped[object] = mapped_column(Numeric(6, 4), nullable=False)

class ExplicacionShap(Base):
    __tablename__ = "explicacion_shap"
    id_explicacion: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    id_prediccion: Mapped[int] = mapped_column(ForeignKey("prediccion_stacking.id_prediccion"), nullable=False, unique=True)
    valor_base_shap: Mapped[object] = mapped_column(Numeric(10, 6), nullable=False)
    factor_principal: Mapped[str] = mapped_column(String(120), nullable=False)
    aporte_variables: Mapped[dict] = mapped_column(JSON_FIELD, nullable=False)

# Datamart dimensional definido en el AGENTS.md; ETL es fase posterior.
class DimTiempo(Base):
    __tablename__ = "dim_tiempo"
    sk_tiempo: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    fecha_corte: Mapped[object] = mapped_column(Date, nullable=False)
    dia_semana: Mapped[str] = mapped_column(String(20), nullable=False)
    semana_mes: Mapped[int] = mapped_column(Integer, nullable=False)
    nombre_mes: Mapped[str] = mapped_column(String(20), nullable=False)
    trimestre: Mapped[int] = mapped_column(Integer, nullable=False)
    anio: Mapped[int] = mapped_column(Integer, nullable=False)
    temporada_escolar: Mapped[bool] = mapped_column(Boolean, nullable=False)

class DimClienteB2B(Base):
    __tablename__ = "dim_cliente_b2b"
    sk_cliente_b2b: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    id_cliente_oltp: Mapped[int] = mapped_column(BigInteger, nullable=False)
    nombre_comercial: Mapped[str] = mapped_column(String(160), nullable=False)
    segmento_b2b: Mapped[str] = mapped_column(String(30), nullable=False)
    zona_reparto: Mapped[str] = mapped_column(String(80), nullable=False)
    antiguedad_meses: Mapped[int] = mapped_column(Integer, nullable=False)
    estado_cartera: Mapped[str] = mapped_column(String(30), nullable=False)

class DimRutaVuelta(Base):
    __tablename__ = "dim_ruta_vuelta"
    sk_ruta_vuelta: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    nombre_vuelta: Mapped[str] = mapped_column(String(30), nullable=False)
    rango_horario: Mapped[str] = mapped_column(String(30), nullable=False)
    tipo_envase: Mapped[str] = mapped_column(String(60), nullable=False)
    color_distintivo: Mapped[str] = mapped_column(String(30), nullable=False)
    variedad_principal: Mapped[str] = mapped_column(String(80), nullable=False)

class DimModalidadCobro(Base):
    __tablename__ = "dim_modalidad_cobro"
    sk_modalidad_cobro: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    frecuencia_pago: Mapped[str] = mapped_column(String(30), nullable=False)
    medio_pago: Mapped[str] = mapped_column(String(40), nullable=False)
    tarifa_pan_soles: Mapped[object] = mapped_column(Numeric(5, 2), nullable=False)
    plazo_gracia_dias: Mapped[int] = mapped_column(Integer, nullable=False)
    tipo_comprobante: Mapped[str] = mapped_column(String(30), nullable=False)

class DimVersionModelo(Base):
    __tablename__ = "dim_version_modelo"
    sk_version_modelo: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    codigo_version: Mapped[str] = mapped_column(String(30), nullable=False)
    modelos_nivel_0: Mapped[str] = mapped_column(String(160), nullable=False)
    meta_modelo_nivel_1: Mapped[str] = mapped_column(String(80), nullable=False)
    tecnica_balanceo: Mapped[str] = mapped_column(String(30), nullable=False)
    umbral_corte: Mapped[object] = mapped_column(Numeric(6, 4), nullable=False)

class DimPerfilRiesgoShap(Base):
    __tablename__ = "dim_perfil_riesgo_shap"
    sk_perfil_shap: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    categoria_riesgo: Mapped[str] = mapped_column(String(30), nullable=False)
    factor_shap_principal: Mapped[str] = mapped_column(String(120), nullable=False)
    factor_shap_secundario: Mapped[str] = mapped_column(String(120), nullable=False)
    direccion_impacto: Mapped[str] = mapped_column(String(20), nullable=False)
    accion_operativa: Mapped[str] = mapped_column(String(160), nullable=False)

class HechosEvaluacionCredito(Base):
    __tablename__ = "hechos_evaluacion_credito"
    id_hecho_evaluacion: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    sk_tiempo: Mapped[int] = mapped_column(ForeignKey("dim_tiempo.sk_tiempo"), nullable=False)
    sk_cliente_b2b: Mapped[int] = mapped_column(ForeignKey("dim_cliente_b2b.sk_cliente_b2b"), nullable=False)
    sk_ruta_vuelta: Mapped[int] = mapped_column(ForeignKey("dim_ruta_vuelta.sk_ruta_vuelta"), nullable=False)
    sk_modalidad_cobro: Mapped[int] = mapped_column(ForeignKey("dim_modalidad_cobro.sk_modalidad_cobro"), nullable=False)
    sk_version_modelo: Mapped[int] = mapped_column(ForeignKey("dim_version_modelo.sk_version_modelo"), nullable=False)
    sk_perfil_shap: Mapped[int] = mapped_column(ForeignKey("dim_perfil_riesgo_shap.sk_perfil_shap"), nullable=False)
    cantidad_panes_ciclo: Mapped[int] = mapped_column(Integer, nullable=False)
    monto_credito_soles: Mapped[object] = mapped_column(Numeric(12, 2), nullable=False)
    saldo_pendiente_soles: Mapped[object] = mapped_column(Numeric(12, 2), nullable=False)
    dias_atraso_previos: Mapped[int] = mapped_column(Integer, nullable=False)
    ratio_linea_usada: Mapped[object] = mapped_column(Numeric(6, 3), nullable=False)
    probabilidad_riesgo: Mapped[object] = mapped_column(Numeric(6, 4), nullable=False)
    impacto_shap_max: Mapped[object] = mapped_column(Numeric(10, 6), nullable=False)
