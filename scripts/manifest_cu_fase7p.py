"""Matriz cerrada de pruebas de integración Fase 7P.

La existencia de un test NO equivale por sí misma a certificación de un módulo,
ni a la validación científica o contractual de datos de crédito.
"""

CASES = {
    'CU-01': {
        'nombre': 'Gestión de usuarios y accesos',
        'test': 'test_cu01_rol_y_sesion_en_operacion_completa',
        'rutas': ('/api/auth/login', '/api/usuarios', '/api/auth/me'),
        'observacion': 'Control de permisos con propietario y operador en DB temporal.',
    },
    'CU-02': {
        'nombre': 'Gestión de clientes comerciales',
        'test': 'test_cu02_desactivacion_no_borra_cobranzas_previas',
        'rutas': ('/api/clientes', '/api/clientes/{id_cliente}/estado'),
        'observacion': 'Desactivación bloquea nuevas solicitudes y conserva cobros anteriores.',
    },
    'CU-03': {
        'nombre': 'Pedidos y cobranzas',
        'test': 'test_cu03_rectificacion_y_saldo_sin_borrado',
        'rutas': ('/api/pedidos', '/api/pagos/{id_pago}/rectificar'),
        'observacion': 'Rectificación enlazada sin eliminar el original ni alterar saldos injustificadamente.',
    },
    'CU-04': {
        'nombre': 'Perfil y condiciones crediticias',
        'test': 'test_cu04_perfil_evidencia_y_acuerdo_no_son_comprobante',
        'rutas': ('/api/clientes/{id_cliente}/historial-crediticio',
                  '/api/clientes/{id_cliente}/revision-vencimientos'),
        'observacion': 'Procedencia y acuerdo declarado no se confunden con documento externo.',
    },
    'CU-05': {
        'nombre': 'Evaluación predictiva Stacking',
        'test': 'test_cu05_inferencia_con_procedencia_y_bloqueo_de_duplicados',
        'rutas': ('/api/evaluaciones/predecir', '/api/evaluaciones/diagnostico/{id_pedido}'),
        'observacion': 'Stub dentro de pytest; NO es evidencia de desempeño real del modelo.',
    },
    'CU-06': {
        'nombre': 'Explicabilidad SHAP',
        'test': 'test_cu06_explicacion_guardada_se_recupera_sin_nueva_inferencia',
        'rutas': ('/api/evaluaciones/{id_evaluacion}',),
        'observacion': 'Persistencia y lectura sin escrituras de 23 aportes sintéticos.',
    },
    'CU-07': {
        'nombre': 'Dashboard OLAP',
        'test': 'test_cu07_dashboard_no_duplica_versiones_historicas',
        'rutas': ('/api/olap/estado',),
        'observacion': 'Dos versiones del mismo pedido producen un hecho OLAP vigente.',
    },
    'CU-08': {
        'nombre': 'Proceso ETL',
        'test': 'test_cu08_etl_automatico_y_manual_sin_duplicados',
        'rutas': ('/api/olap/etl/sincronizar',),
        'observacion': 'Sincronización automática y manual, sin hechos duplicados.',
    },
    'CU-09': {
        'nombre': 'Auditoría y ciclos de decisión',
        'test': 'test_cu09_auditoria_ciclo_y_consulta_sin_escrituras',
        'rutas': ('/api/auditoria/ciclos', '/api/auditoria/registros',
                  '/api/auditoria/excepciones-comerciales'),
        'observacion': 'Consulta por propietario, sin modificar evaluaciones o cobros.',
    },
}

TEST_FILE = 'tests/test_fase7p_integracion.py'
