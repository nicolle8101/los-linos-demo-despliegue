"""Contrato de inferencia del Cuaderno 1 (OE1), sin efectos de escritura.

Origen contrastado: notebook/01_Preprocesamiento_y_SMOTE_HE2_COMPATIBLE_VALIDADO.ipynb,
Celdas 2, 4 y 5 del repositorio Los-Linos (rama main, noviembre de 2026).
El mismo contrato se reafirma en Cuaderno 2, celdas 2 y 10.

No afirma que los indicadores historicos de mora se hayan derivado de pagos
individuales verificables. Esa conciliacion sigue pendiente.
"""
from __future__ import annotations
from datetime import date

RAW_NUMERIC = (
    'antiguedad_meses', 'linea_credito_max_soles', 'cantidad_panes_ciclo',
    'monto_credito_soles', 'saldo_pendiente_previo_soles', 'dias_atraso_previos',
    'ratio_linea_utilizada', 'pagos_incompletos_ult3m', 'tarifa_unitaria_soles',
    'es_temporada_escolar', 'es_fin_semana_o_feriado',
)
CATEGORIAS_OE1 = {
    'estacion_anio': ('Invierno', 'Otono', 'Primavera', 'Verano'),
    'segmento_b2b': ('Bodega', 'Colegio', 'Fabrica', 'Jugueria'),
    'vuelta_reparto': ('1ra_Vuelta', '2da_Vuelta', '3ra_Vuelta', 'Turno_Colegios'),
    'modalidad_cobro': ('Diario_10am_Efectivo', 'Diario_Yape',
                       'Mensual_Boleta', 'Semanal_Sabado_Yape'),
}
RUTAS_REALES = ('1ra_Vuelta', '2da_Vuelta', '3ra_Vuelta')
RAW_COLUMNS = RAW_NUMERIC + tuple(CATEGORIAS_OE1)
TRANSFORMED_COLUMNS = RAW_NUMERIC + (
    'estacion_anio_Otono', 'estacion_anio_Primavera', 'estacion_anio_Verano',
    'segmento_b2b_Colegio', 'segmento_b2b_Fabrica', 'segmento_b2b_Jugueria',
    'vuelta_reparto_2da_Vuelta', 'vuelta_reparto_3ra_Vuelta',
    'vuelta_reparto_Turno_Colegios', 'modalidad_cobro_Diario_Yape',
    'modalidad_cobro_Mensual_Boleta', 'modalidad_cobro_Semanal_Sabado_Yape',
)
# La lista procede literalmente de la celda de calendario de OE1 (2024–2025).
FERIADOS_OE1 = frozenset(date.fromisoformat(s) for s in (
    '2024-01-01','2024-03-28','2024-03-29','2024-05-01',
    '2024-06-07','2024-06-29','2024-07-23','2024-07-28',
    '2024-07-29','2024-08-06','2024-08-30','2024-10-08',
    '2024-11-01','2024-12-08','2024-12-09','2024-12-25',
    '2025-01-01','2025-04-17','2025-04-18','2025-05-01',
    '2025-06-07','2025-06-29','2025-07-23','2025-07-28',
    '2025-07-29','2025-08-06','2025-08-30','2025-10-08',
    '2025-11-01','2025-12-08','2025-12-09','2025-12-25',
))


def calendar_oe1_reference(day: date) -> tuple[int, int, str]:
    """Reproduccion independiente de las expresiones de la celda 4 de OE1.

    Intencionalmente limitado a 2024-2025, los anios documentados en el
    cuaderno: no se presenta como calendario legal verificado de 2026+.
    """
    if day.year not in (2024, 2025):
        raise ValueError('La referencia literal OE1 solo cubre 2024 y 2025.')
    month = day.month
    season = ('Verano' if month in (1,2,3) else 'Otono' if month in (4,5,6)
              else 'Invierno' if month in (7,8,9) else 'Primavera')
    day_off = int(day.weekday() >= 5 or day in FERIADOS_OE1)
    school = int(
        not day_off and month not in (1,2)
        and not (month == 3 and day.day < 10)
        and not (month == 12 and day.day > 20)
        and not (month == 7 and day.day >= 22)
        and not (month == 8 and day.day <= 4)
    )
    return day_off, school, season


def validate_categories(raw: dict, *, operational: bool = True) -> list[str]:
    """Rechaza OHE handle_unknown=ignore silencioso antes de la inferencia.

    Turno_Colegios permanece permitido en REPRODUCCIONES HISTORICAS; no es una
    cuarta ruta real y se impide usarlo para una solicitud operativa nueva.
    """
    errors = []
    for field, accepted in CATEGORIAS_OE1.items():
        if raw.get(field) not in accepted:
            errors.append(f'{field}: valor no reconocido por el preprocesador OE1.')
    if operational and raw.get('vuelta_reparto') == 'Turno_Colegios':
        errors.append('Turno_Colegios es categoria historica del modelo, no una de las tres vueltas reales.')
    return errors


def check_contract() -> None:
    """Aserciones sin deserializar ni modificar artefactos."""
    from .ml_service import EXPECTED_RAW, DISPLAY_NAMES
    assert tuple(EXPECTED_RAW) == RAW_COLUMNS, 'Orden de 15 variables distinto al contrato OE1.'
    assert len(RAW_COLUMNS) == 15 and len(TRANSFORMED_COLUMNS) == 23
    assert set(TRANSFORMED_COLUMNS) == set(DISPLAY_NAMES), '23 columnas SHAP distintas a OE1.'
