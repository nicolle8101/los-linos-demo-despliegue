"""Verificador estático de Fase 7H. No abre SQLite ni carga modelos."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    core = (ROOT / 'app/main.py').read_text(encoding='utf-8')
    lifecycle = (ROOT / 'app/lifecycle_metrics.py').read_text(encoding='utf-8')
    js = (ROOT / 'static/app.js').read_text(encoding='utf-8')
    html = (ROOT / 'templates/index.html').read_text(encoding='utf-8')
    tests = (ROOT / 'tests/test_fase7h_ciclos.py').read_text(encoding='utf-8')
    assert all(x in core for x in (
        '/api/auditoria/ciclos', '/api/auditoria/ciclos/{id_evaluacion}',
        'evaluation_cycle(db, item)', 'list_cycles(db, limite=limite, desplazamiento=desplazamiento)',
        'Depends(owner)', 'version="0.7H"',
    ))
    assert all(x in lifecycle for x in (
        'PEDIDO_CREADO', 'EVALUACION_COMPLETADA', 'DECISION_AUTORIZAR|',
        'DECISION_RECHAZAR|', 'PENDIENTE_PROPIETARIO',
        'duracion_registro_a_decision_ms', 'duracion_evaluacion_a_decision_ms',
        'No existe ID de pedido verificable', 'NO desde abrir el formulario',
    ))
    assert all(x in js for x in ('loadAuditCycles', 'data-audit-cycle', 'No verificable'))
    assert all(x in html for x in ('audit-cycle-body', 'audit-cycle-detail', 'audit-cycle-next'))
    assert 'test_missing_order_creation_does_not_assume_dispatch_date' in tests
    from app.models import Base
    assert len(Base.metadata.tables) == 17
    print('FASE 7H: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('17 tablas conservadas; tiempos auditados de registro, evaluación y decisión.')
    print('Consulta de solo lectura para PROPIETARIO; no se infiere inicio de formulario ni despacho físico.')
    print('No se abre SQLite, no se carga joblib y no se necesita migración.')


if __name__ == '__main__':
    main()
