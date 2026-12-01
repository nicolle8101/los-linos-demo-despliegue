"""Fase 7K: declaraciones internas de acuerdos de cobro, sin acreditación externa.

Se usa el historial_cambios JSON preexistente de cada pedido: no migración,
no reemplaza el comprobante, no altera fechas, pagos, saldos, características OE1
ni convierte un atraso calendario en mora contractual.
"""
from __future__ import annotations

from datetime import date

from .services import now_lima

EVENT = 'ACUERDO_COBRO_DECLARADO'


def agreement_snapshot(order) -> dict:
    """Última declaración interna, con advertencia de vigencia de la fecha."""
    history = order.historial_cambios or []
    entries = [(i, row) for i, row in enumerate(history)
               if isinstance(row, dict) and row.get('accion') == EVENT
               and isinstance(row.get('despues'), dict)]
    if not entries:
        return {
            'estado': 'SIN_DECLARACION', 'modalidad_acordada': None,
            'fuente_acuerdo': None, 'referencia_acuerdo': None,
            'fecha_vencimiento_declarada': None, 'fecha_hora_registro': None,
            'id_usuario_registro': None, 'momento_declaracion': None,
            'declaraciones_registradas': 0,
            'acreditado_externamente': False,
            'mensaje': 'No existe declaración interna de acuerdo para este pedido.',
        }
    index, last = entries[-1]
    data = last['despues']
    date_value = data.get('fecha_vencimiento_declarada')
    # Una modificación de vencimiento posterior invalida la declaración, incluso
    # si después se edita de nuevo para devolver la fecha a su valor original.
    # No se revalida por coincidencia accidental: requiere confirmación expresa.
    due_was_edited = any(
        isinstance(event, dict)
        and event.get('accion') == 'PEDIDO_EDITADO'
        and isinstance(event.get('antes'), dict)
        and isinstance(event.get('despues'), dict)
        and event['antes'].get('fecha_vencimiento') != event['despues'].get('fecha_vencimiento')
        for event in history[index+1:]
    )
    valid = date_value == order.fecha_vencimiento.isoformat() and not due_was_edited
    return {
        'estado': 'DECLARADO_INTERNAMENTE' if valid else 'REQUIERE_RECONFIRMACION',
        'modalidad_acordada': data.get('modalidad_acordada'),
        'fuente_acuerdo': data.get('fuente_acuerdo'),
        'referencia_acuerdo': data.get('referencia_acuerdo'),
        'fecha_vencimiento_declarada': date_value,
        'fecha_hora_registro': last.get('fecha_hora'),
        'id_usuario_registro': last.get('id_usuario'),
        'momento_declaracion': data.get('momento_declaracion'),
        'declaraciones_registradas': len(entries),
        'acreditado_externamente': False,
        'mensaje': ('Declaración administrativa; no se adjuntó ni validó un comprobante externo.'
                    if valid else
                    'La fecha de vencimiento cambió desde la declaración: requiere nueva revisión.'),
    }


def register_agreement(order, user, *, modalidad: str, fuente: str,
                       referencia: str, momento: str, date_time=None) -> dict:
    """Agrega evento; jamás modifica un evento anterior ni el vencimiento del pedido."""
    if momento not in ('AL_REGISTRAR', 'DOCUMENTADO_POSTERIORMENTE'):
        raise ValueError('Momento de documentación no reconocido.')
    existing = agreement_snapshot(order)
    previous = {k: existing.get(k) for k in (
        'modalidad_acordada', 'fuente_acuerdo', 'referencia_acuerdo',
        'fecha_vencimiento_declarada', 'momento_declaracion')}
    after = {
        'modalidad_acordada': modalidad,
        'fuente_acuerdo': fuente,
        'referencia_acuerdo': referencia,
        'fecha_vencimiento_declarada': order.fecha_vencimiento.isoformat(),
        'momento_declaracion': momento,
        'acreditado_externamente': False,
    }
    if existing['estado'] == 'DECLARADO_INTERNAMENTE' and all(
            previous.get(k) == after.get(k) for k in (
                'modalidad_acordada', 'fuente_acuerdo', 'referencia_acuerdo',
                'fecha_vencimiento_declarada')):
        raise ValueError('Este acuerdo ya tiene una declaración idéntica para la fecha vigente.')
    history = list(order.historial_cambios or [])
    history.append({
        'accion': EVENT,
        'fecha_hora': (date_time or now_lima()).isoformat(timespec='seconds'),
        'id_usuario': user.id_usuario,
        'motivo': referencia,
        'antes': previous,
        'despues': after,
    })
    order.historial_cambios = history
    return agreement_snapshot(order)


def evaluation_modality(order, current_client_modality: str) -> dict:
    """Modalidad operativa para la inferencia; no acredita contratos externos.

    No interpreta una documentación posterior como prueba existente al crear el
    pedido. Si el acuerdo está desactualizado, aplica la ficha actual únicamente
    como hipótesis explícita, nunca como un acuerdo retrospectivo verificado.
    """
    snapshot = agreement_snapshot(order)
    declared = snapshot['estado'] == 'DECLARADO_INTERNAMENTE'
    return {
        'modalidad_cobro_usada': (snapshot['modalidad_acordada'] if declared
                                else current_client_modality),
        'modalidad_actual_cliente': current_client_modality,
        'origen': ('DECLARACION_INTERNA_POR_PEDIDO' if declared
                   else 'MODALIDAD_ACTUAL_CLIENTE_HIPOTESIS'),
        'estado_acuerdo': snapshot['estado'],
        'momento_declaracion': snapshot['momento_declaracion'],
        'fecha_hora_declaracion': snapshot['fecha_hora_registro'],
        # Identidad de la declaración actual: evita colisiones de dos registros
        # dentro del mismo segundo y permite detectar nueva evidencia sin
        # cambiar la modalidad categórica que recibe OE1.
        'numero_declaracion': snapshot['declaraciones_registradas'],
        'fuente_acuerdo': snapshot['fuente_acuerdo'],
        'referencia_acuerdo': snapshot['referencia_acuerdo'],
        'fecha_vencimiento_declarada': snapshot['fecha_vencimiento_declarada'],
        'verificacion_externa': 'NO_ACREDITADA',
        'acreditado_externamente': False,
        'advertencia': (
            'La modalidad se toma de una declaración administrativa vigente de este pedido. '
            'La fecha de su registro no se retrotrae a la fecha del pedido y no acredita un contrato externo.'
            if declared else
            'No hay acuerdo vigente por pedido. Se usa la modalidad ACTUAL del cliente '
            'como hipótesis operativa; no acredita las condiciones pactadas en el pasado.'
        ),
    }
