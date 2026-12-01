"""Fase 6B: recorrido HTTP sobre SQLite NUEVA y datos SINTÉTICOS.

Jamás lee o escribe DATABASE_URL; usa una ruta fija y separada. En modo
'evaluar' invoca exclusivamente el RealMLService auténtico de la aplicación.
No sustituir la fecha del entrenamiento por una fecha supuesta.
"""
from __future__ import annotations

import argparse
from datetime import date, time, timedelta
from getpass import getpass
import json
import os
from pathlib import Path
import re
import secrets

from fastapi.testclient import TestClient
from sqlalchemy import select, func

from app.main import create_app
from app.models import Usuario, VueltaReparto, ClienteComercial, PedidoCredito, EvaluacionCrediticia
from app.security import hash_password
from app.services import now_lima

ROOT = Path(__file__).resolve().parent.parent
DEMO_DB = ROOT / 'los_linos_PRUEBA_SINTETICA_fase6b.db'
OWNER = 'DEMO_6B_PROPIETARIO'
OPERATOR = 'DEMO_6B_OPERADOR'
SYNTHETIC_CLIENT = 'DEMO-6B-SINTETICO-NO-REAL'
ROUTES = ('1ra_Vuelta', '2da_Vuelta', '3ra_Vuelta')


def _require(response, expected: int, step: str):
    if response.status_code != expected:
        raise RuntimeError(f'{step}: HTTP {response.status_code}: {response.text[:900]}')
    return response.json()


def _csrf_login(client: TestClient, user: str, password: str) -> dict:
    page = client.get('/')
    if page.status_code != 200:
        raise RuntimeError(f'No se pudo abrir la interfaz: HTTP {page.status_code}')
    match = re.search(r'name="csrf-token" content="([^"]+)"', page.text)
    if not match:
        raise RuntimeError('No se encontró el token CSRF en la interfaz.')
    data = _require(client.post('/api/auth/login',
        headers={'X-CSRF-Token': match.group(1)},
        json={'nombre_completo': user, 'password': password}), 200, 'Iniciar sesión')
    return {'X-CSRF-Token': data['csrf_token']}


def _make_order(client, headers, client_id, route_id, dispatched, due, amount):
    return _require(client.post('/api/pedidos', headers=headers, json={
        'id_cliente': client_id, 'id_vuelta': route_id,
        'fecha_despacho': dispatched.isoformat(),
        'fecha_vencimiento': due.isoformat(), 'cantidad_panes': amount,
    }), 201, 'Crear pedido')


def prepare_demo(db_path: Path, *, owner_password: str, operator_password: str) -> dict:
    """Solo acepta ruta nueva; no reescribe una base existente (nunca la operativa)."""
    db_path = Path(db_path)
    if db_path.exists() or db_path.is_symlink():
        raise FileExistsError(f'La base de demostración ya existe: {db_path}. NO se reemplazará.')
    if db_path.suffix.lower() != '.db' or not db_path.parent.is_dir():
        raise ValueError('El destino debe ser una base SQLite .db en una carpeta existente.')
    # Exclusión O_EXCL para que una carrera de procesos no reemplace otro archivo.
    with db_path.open('xb'):
        pass
    app = create_app(f'sqlite:///{db_path}', session_secret=secrets.token_urlsafe(48),
                     history_db_path=db_path.parent / '__no_hay_historial_referencia_en_demo__.db')
    with TestClient(app) as client:
        with app.state.session_factory() as db:
            db.add_all([
                Usuario(nombre_completo=OWNER, rol_acceso='PROPIETARIO',
                        credencial_hash=hash_password(owner_password), estado_activo=True),
                Usuario(nombre_completo=OPERATOR, rol_acceso='OPERADOR',
                        credencial_hash=hash_password(operator_password), estado_activo=True),
            ])
            for idx, name in enumerate(ROUTES, start=1):
                db.add(VueltaReparto(nombre_vuelta=name, horario_salida=time(6+idx, 0),
                                    tipo_envase='SINTETICO', color_distintivo='SINTETICO'))
            db.commit()
        headers = _csrf_login(client, OWNER, owner_password)
        customer = _require(client.post('/api/clientes', headers=headers, json={
            'nombre_comercial': SYNTHETIC_CLIENT, 'segmento_b2b': 'Bodega',
            'modalidad_cobro': 'Diario_Yape', 'tarifa_unitaria': '0.25',
            'linea_credito_max': '300.00', 'antiguedad_meses': 12,
        }), 201, 'Crear cliente sintético')
        cid = customer['id_cliente']
        with app.state.session_factory() as db:
            route_id = db.scalar(select(VueltaReparto.id_vuelta)
                                 .where(VueltaReparto.nombre_vuelta == '1ra_Vuelta'))
        today = now_lima().date()
        paid_order = _make_order(client, headers, cid, route_id,
                                 today-timedelta(days=12), today-timedelta(days=10), 60)
        _require(client.post('/api/pagos', headers=headers, json={
            'id_pedido': paid_order['id_pedido'], 'monto_pagado_soles': '15.00',
            'medio_pago': 'Yape'}), 201, 'Pago completo sintético')
        partial_order = _make_order(client, headers, cid, route_id,
                                    today-timedelta(days=7), today-timedelta(days=3), 40)
        _require(client.post('/api/pagos', headers=headers, json={
            'id_pedido': partial_order['id_pedido'], 'monto_pagado_soles': '4.00',
            'medio_pago': 'Yape'}), 201, 'Pago parcial sintético')
        target = _make_order(client, headers, cid, route_id,
                             today+timedelta(days=1), today+timedelta(days=2), 80)
        info = _require(client.get(f'/api/evaluaciones/diagnostico/{target["id_pedido"]}'),
                        200, 'Diagnóstico del pedido')
        if not info['evaluable'] or len(info['variables_crudas'] or {}) != 15:
            raise RuntimeError(f'El escenario sintético no resulta evaluable: {info["bloqueos"]}')
        with app.state.session_factory() as db:
            assert db.scalar(select(func.count()).select_from(ClienteComercial)) == 1
            assert db.scalar(select(func.count()).select_from(PedidoCredito)) == 3
            assert db.scalar(select(func.count()).select_from(EvaluacionCrediticia)) == 0
        return {
            'base': str(db_path), 'cliente': SYNTHETIC_CLIENT, 'id_cliente': cid,
            'id_pedido_objetivo': target['id_pedido'], 'pedidos_creados': 3,
            'pagos_creados': 2, 'tres_vueltas_reales': True, 'evaluable': True,
            'variables': len(info['variables_crudas']),
            'aviso': 'SOLO DATOS SINTETICOS AISLADOS. No hay operaciones ni pagos reales.'
        }


def verify_demo_identity(app):
    """Aborta ANTES de cualquier POST si no es la demo aislada de Fase 6B."""
    with app.state.session_factory() as db:
        if db.scalar(select(func.count()).select_from(Usuario)) != 2:
            raise RuntimeError('La base no tiene exactamente los 2 usuarios de demostración.')
        if set(db.scalars(select(Usuario.nombre_completo)).all()) != {OWNER, OPERATOR}:
            raise RuntimeError('Usuarios de demo ausentes; se rechaza cualquier escritura.')
        if set(db.scalars(select(VueltaReparto.nombre_vuelta)).all()) != set(ROUTES):
            raise RuntimeError('Las vueltas no coinciden con las 3 vueltas sintéticas.')
        if set(db.scalars(select(ClienteComercial.nombre_comercial)).all()) != {SYNTHETIC_CLIENT}:
            raise RuntimeError('Cliente sintético ausente: no es la base de demostración.')
        if db.scalar(select(func.count()).select_from(PedidoCredito)) != 3:
            raise RuntimeError('La demo debe tener exactamente 3 pedidos sintéticos.')


def execute_demo(db_path: Path, *, owner_password: str) -> dict:
    """RealMLService real. No hay stubs ni probabilidades codificadas."""
    if not db_path.is_file() or db_path.is_symlink():
        raise FileNotFoundError('Ejecuta primero el modo preparar; no existe la base demo.')
    train_date = os.environ.get('MODEL_TRAIN_DATE')
    if not train_date:
        raise ValueError('Configura MODEL_TRAIN_DATE con la fecha REAL del Cuaderno 2, no una fecha inventada.')
    try:
        train_day = date.fromisoformat(train_date)
    except ValueError as exc:
        raise ValueError('MODEL_TRAIN_DATE debe tener el formato AAAA-MM-DD.') from exc
    if train_day > now_lima().date():
        raise ValueError('MODEL_TRAIN_DATE no puede estar en el futuro.')
    app = create_app(f'sqlite:///{db_path}', session_secret=secrets.token_urlsafe(48),
                     history_db_path=db_path.parent / '__no_hay_historial_referencia_en_demo__.db')
    with TestClient(app) as client:
        verify_demo_identity(app)
        headers = _csrf_login(client, OWNER, owner_password)
        with app.state.session_factory() as db:
            target = db.scalar(select(PedidoCredito).order_by(PedidoCredito.id_pedido.desc()))
            oid = target.id_pedido
        diagnosis = _require(client.get(f'/api/evaluaciones/diagnostico/{oid}'), 200, 'Diagnóstico')
        if not diagnosis['evaluable'] or len(diagnosis['variables_crudas'] or {}) != 15:
            raise RuntimeError(f'No se puede evaluar el pedido: {diagnosis["bloqueos"]}')
        before = _require(client.get('/api/evaluaciones'), 200, 'Consultar evaluaciones')
        existing = [x for x in before if x.get('id_pedido') == oid]
        if existing:
            eid = existing[0]['id_evaluacion']
            pred = _require(client.get(f'/api/evaluaciones/{eid}'), 200, 'Leer evaluación previa')
            repeated = 'Se reutiliza evaluación ya guardada; no se duplica.'
        else:
            model_status = _require(client.get('/api/modelo/estado'), 200, 'Verificar ML')
            if not model_status['artefactos_presentes'] or not model_status['entorno_compatible']:
                raise RuntimeError(f'Modelo incompatible: {model_status["mensaje"]}')
            result = _require(client.post('/api/evaluaciones/predecir', headers=headers,
                json={'id_pedido': oid}), 200, 'Inferencia REAL Stacking + SHAP')
            eid = result['id_evaluacion']
            pred = _require(client.get(f'/api/evaluaciones/{eid}'), 200, 'Leer evaluación persistida')
            repeated = 'Inferencia real ejecutada ahora y guardada.'
        details = pred['datos_explicacion']
        if not details or details.get('modelo_real') is not True:
            raise RuntimeError('La evaluación no acredita el modelo real.')
        if len(details.get('variables_crudas', {})) != 15:
            raise RuntimeError('No se persistieron las 15 variables.')
        if len(details.get('contribuciones', {})) != 23:
            raise RuntimeError('No se persistieron los 23 aportes SHAP.')
        audit_shap = details.get('auditoria_shap', {})
        if float(audit_shap.get('error_aditividad', 1)) > 0.001:
            raise RuntimeError('Aditividad SHAP no supera el límite de 0.001.')
        # No forzar una categoría Alto: el resultado será el que arroje el modelo.
        if pred['risk_category'] == 'Alto':
            review = _require(client.get(f'/api/evaluaciones/{eid}/revision'), 200, 'Revisión del propietario')
            if review['puede_rechazar']:
                _require(client.post(f'/api/evaluaciones/{eid}/autorizar', headers=headers,
                    json={'decision': 'RECHAZAR',
                          'justificacion': 'RECHAZO SOLO DE DEMOSTRACION CON DATOS 100% SINTETICOS'}),
                    200, 'Decisión del propietario en demo')
        preview = _require(client.get('/api/olap/etl/diagnostico'), 200, 'Diagnóstico ETL')
        if preview['aptas_para_etl'] != 1:
            raise RuntimeError(f'ETL no reconoce evaluación real: {preview}')
        first = _require(client.post('/api/olap/etl/sincronizar', headers=headers), 200, 'Sincronizar OLAP')
        second = _require(client.post('/api/olap/etl/sincronizar', headers=headers), 200, 'Verificar ETL idempotente')
        dashboard = _require(client.get('/api/olap/estado'), 200, 'Leer dashboard OLAP')
        if (first['hechos_cargados'], second['hechos_cargados'], dashboard['hechos_olap']) != (1, 1, 1):
            raise RuntimeError('ETL duplicó hechos o dashboard no muestra una evaluación.')
        audit = _require(client.get('/api/auditoria/registros?limite=100'), 200, 'Leer auditoría')
        actions = {row['tipo_accion'] for row in audit['registros']}
        if not {'CLIENTE_CREADO', 'PEDIDO_CREADO', 'PAGO_REGISTRADO',
                'EVALUACION_COMPLETADA', 'ETL_OLAP_COMPLETADO'} <= actions:
            raise RuntimeError(f'Faltan acciones auditadas: {actions}')
        csv_file = client.get('/api/auditoria/exportar?formato=csv')
        js_file = client.get('/api/auditoria/exportar?formato=json')
        if csv_file.status_code != 200 or js_file.status_code != 200:
            raise RuntimeError('No fue posible exportar ambas evidencias de auditoría.')
        count_after = len(_require(client.get('/api/evaluaciones'), 200, 'Revisar duplicidad'))
        if count_after != 1:
            raise RuntimeError(f'Se esperaban 1 evaluación; se encontraron {count_after}.')
        return {
            'tipo': 'PRUEBA INTEGRAL SINTETICA - NO RESULTADO REAL DEL NEGOCIO',
            'model_mode': 'production_joblib', 'reutilizacion': repeated,
            'id_evaluacion': eid, 'id_pedido': oid,
            'risk_category': pred['risk_category'],
            'risk_probability': pred['risk_probability'],
            'aditividad_shap': audit_shap['error_aditividad'],
            'variables_modelo': 15, 'aportes_shap': 23,
            'evaluaciones_oltp': count_after, 'hechos_olap': dashboard['hechos_olap'],
            'acciones_auditadas': sorted(actions), 'csv_exportado_en_memoria': True,
            'json_exportado_en_memoria': True,
            'mensaje': 'Prueba técnica integral. No valida precisión científica ni resultados comerciales.'
        }


def main():
    parser = argparse.ArgumentParser(description='Fase 6B: demo sintética aislada con modelo REAL')
    parser.add_argument('modo', choices=('preparar', 'ejecutar', 'estado'))
    args = parser.parse_args()
    print('\nLOS LINOS — FASE 6B | DATOS SINTETICOS | BASE AISLADA')
    print('Archivo independiente:', DEMO_DB)
    print('No utiliza DATABASE_URL ni escribe en la base de los 23 clientes.\n')
    if args.modo == 'preparar':
        if DEMO_DB.exists():
            raise SystemExit('La base sintética ya existe. No se sobreescribirá: ' + str(DEMO_DB))
        owner_pass = secrets.token_urlsafe(18)
        operator_pass = secrets.token_urlsafe(18)
        output = prepare_demo(DEMO_DB, owner_password=owner_pass,
                              operator_password=operator_pass)
        print(json.dumps(output, ensure_ascii=False, indent=2))
        print('\nCREDENCIALES SOLO PARA LA DEMO (anótalas; no se guardan en archivos):')
        print('Propietario:', OWNER, '\nClave:', owner_pass)
        print('Operador:', OPERATOR, '\nClave:', operator_pass)
        print('\nPara ver esta base en el navegador, DETEN el servidor y establece:')
        print('$env:DATABASE_URL = "sqlite:///./los_linos_PRUEBA_SINTETICA_fase6b.db"')
        print('Después inicia uvicorn normalmente. Regresa a la base original al terminar.')
    elif args.modo == 'estado':
        if not DEMO_DB.exists():
            raise SystemExit('No existe la base demo; utiliza preparar.')
        app = create_app(f'sqlite:///{DEMO_DB}', session_secret=secrets.token_urlsafe(48))
        # No TestClient: la inspección no crea tablas ni registra eventos.
        verify_demo_identity(app)
        with app.state.session_factory() as db:
            print(json.dumps({
                'clientes': db.scalar(select(func.count()).select_from(ClienteComercial)),
                'pedidos': db.scalar(select(func.count()).select_from(PedidoCredito)),
                'evaluaciones': db.scalar(select(func.count()).select_from(EvaluacionCrediticia)),
            }, ensure_ascii=False, indent=2))
    else:
        password = getpass('Contraseña del propietario DEMO: ')
        output = execute_demo(DEMO_DB, owner_password=password)
        print(json.dumps(output, ensure_ascii=False, indent=2))
        print('\nPrueba integral de modelo REAL completada en BASE AISLADA.')


if __name__ == '__main__':
    main()
