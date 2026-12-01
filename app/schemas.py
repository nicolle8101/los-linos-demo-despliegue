"""Validaciones de entrada estrictas: no hay montos negativos ni campos ocultos."""
from datetime import date
from decimal import Decimal
from pydantic import BaseModel, Field, ConfigDict, model_validator, field_validator
from typing import Literal

Segmento = Literal["Fabrica", "Colegio", "Jugueria", "Bodega"]
Modalidad = Literal["Mensual_Boleta", "Semanal_Sabado_Yape", "Diario_Yape", "Diario_10am_Efectivo"]
Medio = Literal["Yape", "Efectivo", "Boleta fisica"]
FuenteAcuerdo = Literal["ACUERDO_VERBAL", "DOCUMENTO_REFERIDO", "INSTRUCCION_INTERNA"]

class ClienteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nombre_comercial: str = Field(min_length=2, max_length=160)
    segmento_b2b: Segmento
    modalidad_cobro: Modalidad
    tarifa_unitaria: Decimal = Field(gt=0, max_digits=5, decimal_places=2)
    linea_credito_max: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    antiguedad_meses: int = Field(ge=0, le=1200)

    @field_validator("nombre_comercial")
    @classmethod
    def normalizar_nombre(cls, value: str) -> str:
        name = value.strip()
        if len(name) < 2 or any(ord(ch) < 32 for ch in name):
            raise ValueError("Nombre comercial no válido; usa al menos dos caracteres y una sola línea.")
        return name

    @model_validator(mode="after")
    def validar_tarifa_y_linea(self):
        # No fijar tarifas arbitrarias; detectar solamente el intercambio evidente.
        if self.tarifa_unitaria > self.linea_credito_max:
            raise ValueError(
                "La tarifa por pan es mayor que la línea de crédito. "
                "Revisa si intercambiaste los campos tarifa y línea de crédito."
            )
        return self

class ClienteEstadoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    estado_activo: bool
    motivo: str = Field(min_length=10, max_length=80)

    @field_validator("motivo")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 10 or any(ord(c) < 32 for c in value):
            raise ValueError("El motivo debe contener 10 a 80 caracteres en una sola línea.")
        return value

class PedidoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id_cliente: int = Field(gt=0)
    id_vuelta: int = Field(gt=0)
    fecha_despacho: date
    fecha_vencimiento: date
    cantidad_panes: int = Field(gt=0, le=1000000)
    # Opt-in: si falta el acuerdo, no inferirlo de la modalidad ACTUAL del cliente.
    modalidad_acordada: Modalidad | None = None
    fuente_acuerdo: FuenteAcuerdo | None = None
    referencia_acuerdo: str | None = Field(default=None, min_length=10, max_length=160)

    @model_validator(mode="after")
    def validar_declaracion_opcional(self):
        fields = (self.modalidad_acordada, self.fuente_acuerdo, self.referencia_acuerdo)
        if any(value is not None for value in fields) and not all(value is not None for value in fields):
            raise ValueError("Para declarar un acuerdo, informa modalidad, fuente y referencia; o deja los tres vacíos.")
        if self.referencia_acuerdo is not None:
            self.referencia_acuerdo = limpiar_referencia(self.referencia_acuerdo)
        return self


def limpiar_referencia(value: str) -> str:
    clean = value.strip()
    if not 10 <= len(clean) <= 160 or any(ord(ch) < 32 for ch in clean):
        raise ValueError("La referencia debe tener de 10 a 160 caracteres en una sola línea.")
    return clean


class AcuerdoCobroIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    modalidad_acordada: Modalidad
    fuente_acuerdo: FuenteAcuerdo
    referencia_acuerdo: str = Field(min_length=10, max_length=160)

    @field_validator("referencia_acuerdo")
    @classmethod
    def validar_referencia(cls, value: str) -> str:
        return limpiar_referencia(value)


class PedidoEditarIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id_vuelta: int = Field(gt=0)
    fecha_despacho: date
    fecha_vencimiento: date
    cantidad_panes: int = Field(gt=0, le=1000000)
    motivo: str = Field(min_length=10, max_length=100)

    @field_validator("motivo")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        clean = value.strip()
        if len(clean) < 10 or any(ord(ch) < 32 for ch in clean):
            raise ValueError("El motivo debe tener entre 10 y 100 caracteres en una línea.")
        return clean

class PedidoEstadoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accion: Literal["CANCELAR", "CONFIRMAR_DESPACHO"]
    motivo: str = Field(min_length=10, max_length=100)
    sin_evaluacion_confirmada: bool = False

    @field_validator("motivo")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        clean = value.strip()
        if len(clean) < 10 or any(ord(ch) < 32 for ch in clean):
            raise ValueError("El motivo debe tener entre 10 y 100 caracteres en una línea.")
        return clean

class PagoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id_pedido: int = Field(gt=0)
    monto_pagado_soles: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    medio_pago: Medio

class PagoAnularIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    motivo: str = Field(min_length=10, max_length=160)

    @field_validator("motivo")
    @classmethod
    def validar_motivo(cls, value: str):
        clean = value.strip()
        if len(clean) < 10 or any(ord(ch) < 32 for ch in clean):
            raise ValueError("El motivo debe tener entre 10 y 160 caracteres y una sola línea.")
        return clean

class PagoRectificarIn(PagoAnularIn):
    monto_pagado_soles: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    medio_pago: Medio

class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nombre_completo: str = Field(min_length=1, max_length=160)
    password: str = Field(min_length=1, max_length=256)

class EvaluacionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id_pedido: int = Field(gt=0)

class ReevaluacionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    motivo: str = Field(min_length=10, max_length=80)

    @field_validator("motivo")
    @classmethod
    def validar_motivo(cls, value: str) -> str:
        clean = value.strip()
        if len(clean) < 10 or any(ord(c) < 32 for c in clean):
            raise ValueError("La reevaluación requiere un motivo de 10 a 80 caracteres en una línea.")
        return clean


class DecisionPropietarioIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["AUTORIZAR", "RECHAZAR"]
    justificacion: str = Field(min_length=10, max_length=65)

    @field_validator("justificacion")
    @classmethod
    def validar_justificacion(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 10 or any(ord(c) < 32 for c in value):
            raise ValueError("La justificación debe tener al menos 10 caracteres y una sola línea.")
        return value
