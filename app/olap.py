"""CU-08/07 — Datamart de evaluaciones OPERATIVAS confirmadas en OLTP.

La reconstrucción es manual o disparada automáticamente, atómica e idempotente: no hace predicciones, no
importe el archivo histórico de referencia y nunca crea hechos de demostración.
El esquema de 7 tablas OLAP preexistente no tiene campo id_evaluacion_oltp;
por ello se reconstruye todo el mart, no se promete actualización incremental.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .models import (
    Auditoria, ClienteComercial, PedidoCredito, VueltaReparto,
    EvaluacionCrediticia, PrediccionStacking, ExplicacionShap, VersionModelo,
    DimTiempo, DimClienteB2B, DimRutaVuelta, DimModalidadCobro,
    DimVersionModelo, DimPerfilRiesgoShap, HechosEvaluacionCredito,
)
from .services import now_lima
from .evaluation_versions import latest_ids_from_rows

MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
         'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre')
DIAS = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')
OLAP_TABLES = (DimTiempo, DimClienteB2B, DimRutaVuelta, DimModalidadCobro,
               DimVersionModelo, DimPerfilRiesgoShap)


def _decimal(value, *, label: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (TypeError, InvalidOperation, ValueError) as exc:
        raise ValueError(f'{label}: valor numérico no disponible') from exc
    if not result.is_finite():
        raise ValueError(f'{label}: valor numérico no finito')
    return result


def _parse_row(db: Session, ev, pred, shap):
    if shap is None or not isinstance(shap.aporte_variables, dict):
        raise ValueError('Falta explicación SHAP persistida')
    data = shap.aporte_variables
    if data.get('modelo_real') is not True:
        raise ValueError('No tiene marca de modelo real operativo')
    try:
        pedido_id = int(data['id_pedido'])
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError('Falta vínculo fiable con el pedido') from exc
    order = db.get(PedidoCredito, pedido_id)
    if order is None or order.id_cliente != ev.id_cliente:
        raise ValueError('Pedido inexistente o no corresponde al cliente evaluado')
    client = db.get(ClienteComercial, ev.id_cliente)
    route = db.get(VueltaReparto, order.id_vuelta)
    model = db.get(VersionModelo, pred.id_version_modelo)
    if not client or not route or not model:
        raise ValueError('Falta cliente, vuelta o versión de modelo')
    raw = data.get('variables_crudas')
    if not isinstance(raw, dict) or len(raw) != 15:
        raise ValueError('Faltan las 15 variables guardadas al predecir')
    amount = _decimal(raw.get('monto_credito_soles'), label='monto crédito')
    previous_debt = _decimal(raw.get('saldo_pendiente_previo_soles'), label='saldo previo')
    price = _decimal(raw.get('tarifa_unitaria_soles'), label='tarifa')
    if amount != _decimal(order.monto_total_soles, label='monto del pedido'):
        raise ValueError('El importe de las variables no coincide con el pedido')
    if int(raw.get('cantidad_panes_ciclo', -1)) != order.cantidad_panes:
        raise ValueError('La cantidad de las variables no coincide con el pedido')
    if raw.get('vuelta_reparto') != route.nombre_vuelta:
        raise ValueError('La vuelta guardada difiere de la vuelta del pedido')
    contributions = data.get('contribuciones')
    if not isinstance(contributions, dict) or not contributions:
        raise ValueError('Aportes SHAP no disponibles')
    abs_max = max(abs(_decimal(v, label='aporte SHAP')) for v in contributions.values())
    top = data.get('factores_principales')
    if not isinstance(top, list) or not top or not isinstance(top[0], dict):
        raise ValueError('Factores SHAP principales ausentes')
    first = top[0]
    if not first.get('feature'):
        raise ValueError('Falta nombre del primer factor SHAP')
    top_contribution = _decimal(first.get('shap_contribution'), label='factor principal')
    direction = 'ELEVACION' if top_contribution > 0 else ('REDUCCION' if top_contribution < 0 else 'NEUTRO')
    return {
        'ev': ev, 'pred': pred, 'shap': shap, 'client': client,
        'order': order, 'route': route, 'model': model, 'raw': raw,
        'amount': amount, 'previous_debt': previous_debt, 'price': price,
        'max_impact': abs_max, 'first': first['feature'],
        'second': top[1].get('feature', 'NO_DISPONIBLE') if len(top) > 1 and isinstance(top[1], dict) else 'NO_DISPONIBLE',
        'direction': direction,
    }


def plan_etl(db: Session):
    """Solo lectura: todas las exclusiones se explican y no se inventan filas."""
    total = db.scalar(select(func.count()).select_from(EvaluacionCrediticia)) or 0
    result = []
    skipped = []
    rows = db.execute(select(EvaluacionCrediticia, PrediccionStacking, ExplicacionShap)
        .join(PrediccionStacking, PrediccionStacking.id_evaluacion == EvaluacionCrediticia.id_evaluacion)
        .outerjoin(ExplicacionShap, ExplicacionShap.id_prediccion == PrediccionStacking.id_prediccion)
        .order_by(EvaluacionCrediticia.id_evaluacion)).all()
    latest_ids, historicas = latest_ids_from_rows(rows)
    existing = {ev.id_evaluacion for ev, _, _ in rows}
    if len(existing) != total:
        missing = db.scalars(select(EvaluacionCrediticia.id_evaluacion)).all()
        for eid in missing:
            if eid not in existing:
                skipped.append({'id_evaluacion': eid, 'motivo': 'Falta predicción persistida'})
    for ev, pred, exp in rows:
        if ev.id_evaluacion not in latest_ids:
            continue  # Se conserva en OLTP: NO duplica importe del pedido en OLAP.
        try:
            result.append(_parse_row(db, ev, pred, exp))
        except (ValueError, TypeError, OverflowError) as exc:
            skipped.append({'id_evaluacion': ev.id_evaluacion, 'motivo': str(exc)})
    return {'total_evaluaciones': total, 'evaluaciones_vigentes': total-len(historicas),
            'historicas': historicas, 'aptas': result, 'omitidas': skipped}


def _add_cached(db: Session, cache: dict, key, builder):
    if key not in cache:
        row = builder()
        db.add(row)
        db.flush()
        cache[key] = row
    return cache[key]


def rebuild_olap(db: Session, user, *, trigger: str | None = None):
    """Recalcula 7 tablas en la transacción actual; commit o rollback a cargo del endpoint."""
    plan = plan_etl(db)
    # No tocar las 10 tablas OLTP salvo por una entrada de auditoría de ejecución.
    db.execute(delete(HechosEvaluacionCredito))
    for cls in OLAP_TABLES:
        db.execute(delete(cls))
    db.flush()
    dates, clients, routes, payments, models, risks = ({}, {}, {}, {}, {}, {})
    for r in plan['aptas']:
        ev, pred, client, route, order = r['ev'], r['pred'], r['client'], r['route'], r['order']
        raw, model = r['raw'], r['model']
        date_value = ev.fecha_evaluacion.date()
        tiempo = _add_cached(db, dates, date_value, lambda: DimTiempo(
            fecha_corte=date_value, dia_semana=DIAS[date_value.weekday()],
            semana_mes=(date_value.day - 1)//7 + 1, nombre_mes=MESES[date_value.month - 1],
            trimestre=(date_value.month-1)//3 + 1, anio=date_value.year,
            temporada_escolar=bool(raw['es_temporada_escolar'])))
        # La única información de cliente al corte guardada es la de las variables
        # crudas; el nombre comercial se consulta del catálogo ACTUAL (no histórico).
        client_key = (client.id_cliente, str(raw['segmento_b2b']), int(raw['antiguedad_meses']))
        dim_cliente = _add_cached(db, clients, client_key, lambda: DimClienteB2B(
            id_cliente_oltp=client.id_cliente, nombre_comercial=client.nombre_comercial,
            segmento_b2b=str(raw['segmento_b2b']), zona_reparto='NO_REGISTRADA',
            antiguedad_meses=int(raw['antiguedad_meses']), estado_cartera='NO_DETERMINADO'))
        route_key = route.id_vuelta
        dim_ruta = _add_cached(db, routes, route_key, lambda: DimRutaVuelta(
            nombre_vuelta=route.nombre_vuelta, rango_horario=route.horario_salida.strftime('%H:%M') + ' salida',
            tipo_envase=route.tipo_envase, color_distintivo=route.color_distintivo,
            variedad_principal='NO_REGISTRADA'))
        modal_key = (str(raw['modalidad_cobro']), r['price'])
        dim_modal = _add_cached(db, payments, modal_key, lambda: DimModalidadCobro(
            frecuencia_pago=str(raw['modalidad_cobro']), medio_pago='NO_REGISTRADO',
            tarifa_pan_soles=r['price'], plazo_gracia_dias=-1,
            tipo_comprobante='NO_REGISTRADO'))
        version_key = (model.id_version_modelo, pred.umbral_aplicado)
        dim_version = _add_cached(db, models, version_key, lambda: DimVersionModelo(
            codigo_version=model.codigo_version, modelos_nivel_0='NO_REGISTRADO',
            meta_modelo_nivel_1='NO_REGISTRADO', tecnica_balanceo='NO_VERIFICADA',
            umbral_corte=pred.umbral_aplicado))
        risk_key = (pred.categoria_riesgo, r['first'], r['second'], r['direction'], ev.estado_evaluacion)
        dim_risk = _add_cached(db, risks, risk_key, lambda: DimPerfilRiesgoShap(
            categoria_riesgo=pred.categoria_riesgo, factor_shap_principal=r['first'],
            factor_shap_secundario=r['second'] or 'NO_DISPONIBLE',
            direccion_impacto=r['direction'], accion_operativa=ev.estado_evaluacion))
        db.add(HechosEvaluacionCredito(
            sk_tiempo=tiempo.sk_tiempo, sk_cliente_b2b=dim_cliente.sk_cliente_b2b,
            sk_ruta_vuelta=dim_ruta.sk_ruta_vuelta, sk_modalidad_cobro=dim_modal.sk_modalidad_cobro,
            sk_version_modelo=dim_version.sk_version_modelo, sk_perfil_shap=dim_risk.sk_perfil_shap,
            cantidad_panes_ciclo=order.cantidad_panes, monto_credito_soles=r['amount'],
            saldo_pendiente_soles=r['previous_debt'], dias_atraso_previos=ev.dias_atraso_previos,
            ratio_linea_usada=ev.ratio_linea_usada, probabilidad_riesgo=pred.probabilidad_riesgo,
            impacto_shap_max=r['max_impact']))
    db.flush()
    audit_action = f"ETL_OLAP_COMPLETADO|hechos={len(plan['aptas'])}|omitidas={len(plan['omitidas'])}"
    audit_action += (f'|modo=AUTO|origen={trigger}' if trigger else '|modo=MANUAL')
    db.add(Auditoria(id_usuario=user.id_usuario, fecha_hora=now_lima(),
        accion_ejecutada=audit_action,
        entidad_afectada='hechos_evaluacion_credito'))
    return {'evaluaciones_oltp': plan['total_evaluaciones'],
            'evaluaciones_vigentes': plan['evaluaciones_vigentes'],
            'versiones_historicas': len(plan['historicas']),
            'hechos_cargados': len(plan['aptas']), 'omitidas': plan['omitidas'],
            'dimensiones': {
                'tiempo': len(dates), 'cliente': len(clients), 'ruta': len(routes),
                'modalidad': len(payments), 'modelo': len(models), 'perfil_riesgo': len(risks)},
            'mensaje': 'Datamart reconstruido con evaluaciones operativas persistidas, no con el historial 2024–2025.'}


def dashboard_olap(db: Session):
    """Indicadores leídos de las 7 tablas OLAP, nunca recalculados del Excel."""
    plan = plan_etl(db)
    eval_count = plan['total_evaluaciones']
    latest_count = plan['evaluaciones_vigentes']
    fact_count = db.scalar(select(func.count()).select_from(HechosEvaluacionCredito)) or 0
    last = db.scalar(select(Auditoria).where(
        Auditoria.accion_ejecutada.like('ETL_OLAP_COMPLETADO%'))
        .order_by(Auditoria.id_auditoria.desc()).limit(1))
    # Un cambio operativo registrado después de la última reconstrucción obliga
    # a volver a sincronizar, aunque el total de evaluaciones permanezca igual.
    later_audit = 0
    if last is not None:
        later_audit = db.scalar(select(func.count()).select_from(Auditoria).where(
            Auditoria.id_auditoria > last.id_auditoria,
            ~Auditoria.accion_ejecutada.like('ETL_OLAP_COMPLETADO%'))) or 0
    facts = db.execute(select(HechosEvaluacionCredito, DimTiempo, DimClienteB2B,
        DimRutaVuelta, DimPerfilRiesgoShap)
        .join(DimTiempo, HechosEvaluacionCredito.sk_tiempo == DimTiempo.sk_tiempo)
        .join(DimClienteB2B, HechosEvaluacionCredito.sk_cliente_b2b == DimClienteB2B.sk_cliente_b2b)
        .join(DimRutaVuelta, HechosEvaluacionCredito.sk_ruta_vuelta == DimRutaVuelta.sk_ruta_vuelta)
        .join(DimPerfilRiesgoShap, HechosEvaluacionCredito.sk_perfil_shap == DimPerfilRiesgoShap.sk_perfil_shap)).all()
    risks, segs, routes, month = Counter(), Counter(), Counter(), Counter()
    total_amount = Decimal('0.00')
    total_previous = Decimal('0.00')
    total_prob = Decimal('0')
    for f, d, c, r, risk in facts:
        risks[risk.categoria_riesgo] += 1
        segs[c.segmento_b2b] += 1
        routes[r.nombre_vuelta] += 1
        month[f'{d.anio}-{d.fecha_corte.month:02d}'] += 1
        total_amount += Decimal(f.monto_credito_soles)
        total_previous += Decimal(f.saldo_pendiente_soles)
        total_prob += Decimal(f.probabilidad_riesgo)
    return {
        'fuente': 'Datamart OLAP: última versión por pedido con predicción y SHAP persistidos',
        'evaluaciones_oltp': eval_count, 'evaluaciones_vigentes': latest_count,
        'versiones_historicas': len(plan['historicas']), 'hechos_olap': fact_count,
        'ultima_ejecucion_etl': last.fecha_hora.isoformat() if last else None,
        'sincro_pendiente': last is None or latest_count != fact_count or later_audit > 0,
        'advertencia_frescura': 'Se detectan cambios OLTP auditados después del último ETL; cambios externos no auditados podrían pasar inadvertidos. Sincronice manualmente para refrescar.',
        'monto_total_evaluado_soles': float(total_amount),
        'saldo_previo_al_evaluar_soles': float(total_previous),
        'probabilidad_media': float(total_prob / fact_count) if fact_count else None,
        'por_riesgo': [{'categoria': k, 'cantidad': v} for k, v in sorted(risks.items())],
        'por_segmento': [{'segmento': k, 'cantidad': v} for k, v in sorted(segs.items())],
        'por_vuelta': [{'vuelta': k, 'cantidad': v} for k, v in sorted(routes.items())],
        'por_mes': [{'mes': k, 'cantidad': v} for k, v in sorted(month.items())],
        'nota': ('Sin hechos OLAP: es esperado si no se han guardado predicciones operativas. '
                 'Los 3,200 registros históricos NO se cargan en este mart.'),
    }
