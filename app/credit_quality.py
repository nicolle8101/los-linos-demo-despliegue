"""CU-04 Fase 7I: procedencia y límites de los indicadores crediticios.

Solo datos y reglas explicativas; NO entrena, modifica, certifica ni escribe.
Un registro OLTP no equivale a evidencia documental externa ni a entrega física.
"""
from __future__ import annotations

from datetime import date

from .oe1_contract import RAW_COLUMNS

# Categorías de procedencia, no escalas artificiales de precisión estadística.
FIELD_RULES = {
    'antiguedad_meses': ('MAESTRO_CLIENTE', 'Antigüedad consignada en la ficha del cliente; no se validó contra fecha de alta documentada.'),
    'linea_credito_max_soles': ('MAESTRO_CLIENTE', 'Línea de crédito vigente en la ficha; no acredita el límite vigente en cortes históricos.'),
    'cantidad_panes_ciclo': ('PEDIDO_OLTP', 'Cantidad del pedido registrado; no certifica entrega física.'),
    'monto_credito_soles': ('PEDIDO_OLTP', 'Importe del pedido calculado y guardado; no certifica factura ni entrega.'),
    'saldo_pendiente_previo_soles': ('DERIVADO_OLTP', 'Suma de importes menos pagos vigentes anteriores al corte; exposición conservadora, no deuda exigible verificada.'),
    'dias_atraso_previos': ('DERIVADO_OLTP', 'Máximo atraso calendario derivado de vencimientos y pagos registrados; incluye solicitudes sin entrega confirmada.'),
    'ratio_linea_utilizada': ('DERIVADO_OLTP', 'Cociente del saldo proyectado entre línea de crédito; truncado al máximo técnico del modelo (1.35).'),
    'pagos_incompletos_ult3m': ('DERIVADO_OLTP', 'Número de pedidos con pago parcial y saldo sin liquidar, vencidos en la ventana de 90 días; NO cuenta eventos de pago parcial.'),
    'tarifa_unitaria_soles': ('MAESTRO_CLIENTE', 'Tarifa actual del cliente; puede diferir de tarifas pactadas en pedidos anteriores.'),
    'es_temporada_escolar': ('REGLA_CALENDARIO', 'Regla aproximada por fecha y vacaciones de OE1; no procede de calendario escolar oficial actualizado.'),
    'es_fin_semana_o_feriado': ('REGLA_CALENDARIO', 'Día de semana y lista de feriados definida en código; fuera de 2024–2025 no equivale a verificación legal.'),
    'estacion_anio': ('REGLA_CALENDARIO', 'Estación asignada por reglas de OE1; clasificación técnica, no dato observado.'),
    'segmento_b2b': ('MAESTRO_CLIENTE', 'Segmento actual de la ficha del cliente; no constata el segmento en el momento histórico.'),
    'vuelta_reparto': ('PEDIDO_OLTP', 'Vuelta asociada al pedido; no acredita ejecución ni hora de entrega.'),
    'modalidad_cobro': ('MAESTRO_CLIENTE', 'Modalidad actual de la ficha; falta contrastar condiciones pactadas de cada pedido.'),
}
assert tuple(FIELD_RULES) == tuple(RAW_COLUMNS), 'Procedencia debe cubrir las 15 variables OE1 en orden.'


def profile_quality(profile: dict) -> dict:
    """Matriz explicativa para agregados del perfil. No altera sus cifras."""
    rows = [
        ('saldo_pendiente_soles', 'DERIVADO_OLTP',
         'Saldo conservador de pedidos registrados menos cobros vigentes; mezcla despachos confirmados, solicitudes y operaciones antiguas sin verificación.'),
        ('saldo_vencido_soles', 'DERIVADO_OLTP',
         'Saldo de pedidos con vencimiento anterior al corte; NO equivale a mora contractual acreditada sin constancia de entrega y pacto.'),
        ('dias_atraso_previos', 'DERIVADO_OLTP',
         'Máximo atraso estimado desde fechas de vencimiento y pagos registrados, incluso si el despacho no está verificado.'),
        ('pagos_incompletos_3m', 'DERIVADO_OLTP',
         'Conteo de pedidos con abonos parciales sin liquidar y vencimiento en los últimos 90 días; sujeto a equivalencia con OE1.'),
        ('ratio_linea_usada', 'DERIVADO_OLTP',
         'Exposición conservadora dividida por línea de crédito actualmente registrada.'),
        ('pedidos_liquidados', 'DERIVADO_OLTP',
         'Pedidos cuyo importe aparece cubierto por cobros vigentes dentro de la aplicación; no conciliación bancaria externa.'),
    ]
    unverified = profile['pedidos_sin_despacho'] + profile['pedidos_despacho_no_verificado']
    return {
        'version': '7I',
        'fuente_operativa': 'OLTP de Los Linos; no se mezcla el Excel histórico con pagos reales.',
        'revision_comercial': 'PENDIENTE_DE_CONCILIACION',
        'pagos_conciliados_con_comprobantes_externos': None,
        'entrega_fisica_verificada_por_sistema': False,
        'antecedentes_sin_despacho_confirmado': unverified,
        'matriz': [
            {'campo': key, 'valor': profile[key], 'procedencia': origin,
             'verificacion_externa': 'NO_ACREDITADA', 'interpretacion': explanation}
            for key, origin, explanation in rows
        ],
        'alertas': (
            ([f'{unverified} pedido(s) sin despacho confirmado influyen en la exposición y pueden afectar los indicadores de atraso.']
             if unverified else [])
            + ['Los pagos registrados no se han conciliado aquí con comprobantes externos.',
               'La equivalencia de los indicadores de atraso y abonos parciales con el Cuaderno OE1 está pendiente.']
        ),
    }


def feature_quality(raw: dict, profile: dict, order_day: date, *,
                    modality_context: dict | None = None) -> dict:
    """Anota cada entrada del modelo con fuente y límites, SIN cambiar sus valores."""
    if tuple(raw) != tuple(RAW_COLUMNS):
        raise ValueError('La matriz de procedencia exige las mismas 15 variables y orden de OE1.')
    unverified = profile['pedidos_sin_despacho'] + profile['pedidos_despacho_no_verificado']
    matrix = []
    for key in RAW_COLUMNS:
        source, interpretation = FIELD_RULES[key]
        warnings = []
        if key == 'modalidad_cobro' and modality_context:
            if modality_context['origen'] == 'DECLARACION_INTERNA_POR_PEDIDO':
                source = 'DECLARACION_INTERNA_POR_PEDIDO'
                interpretation = ('Modalidad declarada específicamente para este pedido, '
                                  'con fecha de registro administrativa. No es un contrato externo verificado.')
                if modality_context['momento_declaracion'] == 'DOCUMENTADO_POSTERIORMENTE':
                    warnings.append('La declaración fue documentada después del registro del pedido; no se retrodata.')
            else:
                source = 'MODALIDAD_ACTUAL_CLIENTE_HIPOTESIS'
                interpretation = ('Se utiliza la modalidad actual de la ficha como hipótesis '
                                  'por no existir una declaración vigente del pedido.')
                if modality_context['estado_acuerdo'] == 'REQUIERE_RECONFIRMACION':
                    warnings.append('El acuerdo anterior perdió vigencia tras cambios de vencimiento.')
        if key in {'saldo_pendiente_previo_soles', 'dias_atraso_previos', 'pagos_incompletos_ult3m',
                   'ratio_linea_utilizada'} and unverified:
            warnings.append('Incluye antecedentes sin confirmación administrativa de despacho.')
        if key in {'es_temporada_escolar', 'es_fin_semana_o_feriado', 'estacion_anio'} and order_day.year not in (2024, 2025):
            warnings.append('Regla extendida fuera de los años 2024–2025 contrastados con OE1.')
        matrix.append({
            'variable': key, 'valor': raw[key], 'procedencia': source,
            'verificacion_externa': 'NO_ACREDITADA', 'definicion_operativa': interpretation,
            'advertencias': warnings,
        })
    return {
        'version': '7I',
        'contrato': '15 variables crudas de OE1; mismo orden y valores suministrados al modelo.',
        'columnas': len(matrix),
        'matriz': matrix,
        'variables_criticas_pendientes_de_equivalencia': [
            'saldo_pendiente_previo_soles', 'dias_atraso_previos', 'pagos_incompletos_ult3m'
        ],
        'uso_tecnico': 'La elegibilidad técnica se rige por los bloqueos existentes; esta matriz no reemplaza esas reglas.',
        'uso_crediticio_comercial_validado': False,
        'motivo_revision': (
            'No existe en estos registros conciliación documental independiente de entregas, '
            'fechas efectivas de pago ni equivalencia de definiciones con el dataset OE1.'
        ),
        'antecedentes_sin_despacho_confirmado': unverified,
    }

# La referencia histórica contiene indicadores consignados en un Excel reorganizado.
# Consignado != medido en comprobantes; algunos pueden haber sido reconstruidos
# en el propio dataset y NO disponemos de su trazabilidad fila por fila.
_HISTORICAL_DERIVED = frozenset({
    'monto_credito_soles', 'ratio_linea_utilizada', 'es_temporada_escolar',
    'es_fin_semana_o_feriado', 'estacion_anio',
})


def historical_quality(raw: dict) -> dict:
    """Procedencia de reproducción técnica sin atribuir pagos probados al Excel."""
    if tuple(raw) != tuple(RAW_COLUMNS):
        raise ValueError('Las 15 entradas históricas deben seguir el contrato OE1.')
    return {
        'version': '7I', 'columnas': len(raw),
        'revision_documental': 'PENDIENTE',
        'operaciones_contables_verificadas': False,
        'advertencia': (
            'Los valores del dataset son referencias, no asientos de cobranza. '
            'Los campos de atraso, saldo y pagos incompletos pueden haber sido reconstruidos '
            'antes de importarse; no se acreditan comprobantes individuales.'
        ),
        'matriz': [{
            'variable': name, 'valor': raw[name],
            'procedencia': ('CALCULADO_REPRODUCCION' if name in _HISTORICAL_DERIVED else 'CONSIGNADO_EN_DATASET'),
            'verificacion_externa': 'NO_ACREDITADA',
            'definicion_operativa': (
                'Valor recalculado a partir del registro histórico o del calendario de OE1.'
                if name in _HISTORICAL_DERIVED else
                'Valor consignado en el dataset; no existe evidencia de su derivación original a nivel de comprobante.'
            ),
        } for name in RAW_COLUMNS],
    }
