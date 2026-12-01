"""Fase 7N: coherencia de evidencia declarada entre versiones (CU-04/05).

No certifica contratos, fechas reales de cobro ni legitimidad de la deuda.
No muta tablas o evaluaciones guardadas. El contexto comparado proviene
únicamente del JSON SHAP original y del diagnóstico OLTP vigente.
"""
from __future__ import annotations

# Estos campos ya existían en el JSON de evaluaciones Fase 7L/7M.
# No comparar el cliente actual cuando el acuerdo por pedido es vigente:
# esa ficha puede cambiar sin afectar el acuerdo utilizado por el modelo.
_KEYS = (
    'modalidad_cobro_usada', 'origen', 'estado_acuerdo',
    'momento_declaracion', 'fecha_hora_declaracion',
    'verificacion_externa', 'numero_declaracion',
    'fuente_acuerdo', 'referencia_acuerdo', 'fecha_vencimiento_declarada',
)


def snapshot_context(saved_payload: object) -> dict | None:
    if not isinstance(saved_payload, dict):
        return None
    provenance = saved_payload.get('trazabilidad')
    if not isinstance(provenance, dict):
        return None
    context = provenance.get('contexto_modalidad_cobro')
    return context if isinstance(context, dict) else None


def compare_context(saved_payload: object, current_context: object) -> dict:
    """Señala cambios relevantes, incluso con las 15 variables idénticas.

    Ausencia de instantánea anterior = no verificable, NUNCA coincidencia.
    Usa únicamente claves que ya existían en la versión guardada, para
    mantener compatibilidad con evaluaciones de fases anteriores.
    """
    before = snapshot_context(saved_payload)
    if not isinstance(current_context, dict):
        return {
            'estado': 'SIN_CONTEXTO_ACTUAL', 'requiere_reevaluacion': True,
            'campos_modificados': [],
            'advertencia': 'No se dispone del contexto operativo actual para comprobar esta evaluación.',
        }
    if not before or not all(k in before for k in ('origen', 'modalidad_cobro_usada')):
        return {
            'estado': 'SIN_INSTANTANEA_HISTORICA', 'requiere_reevaluacion': True,
            'campos_modificados': [],
            'advertencia': ('La evaluación histórica no conserva una instantánea comparable '
                            'del acuerdo; requiere nueva revisión, sin alterar la versión antigua.'),
        }
    changed = [key for key in _KEYS if key in before and before.get(key) != current_context.get(key)]
    if before.get('origen') != 'DECLARACION_INTERNA_POR_PEDIDO' and \
            current_context.get('origen') != 'DECLARACION_INTERNA_POR_PEDIDO':
        # Si ambos escenarios siguen usando la ficha como hipótesis, el único
        # factor material es la modalidad usada o el origen, no la evidencia
        # contractual inexistente.
        changed = [key for key in changed if key in ('origen', 'modalidad_cobro_usada', 'estado_acuerdo')]
    return {
        'estado': 'CAMBIO_CONTEXTO' if changed else 'COHERENTE',
        'requiere_reevaluacion': bool(changed), 'campos_modificados': changed,
        'advertencia': (
            'La evidencia operativa cambió después de guardar esta predicción. '
            'No retrotraer una declaración posterior: volver a evaluar antes de autorizar o despachar.'
            if changed else
            'La procedencia operativa sigue coincidiendo con la instantánea registrada; '
            'esto NO acredita externamente el acuerdo ni los cobros.'
        ),
    }
