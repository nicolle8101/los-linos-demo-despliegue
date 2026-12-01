"""Fase 7G: verificación estructural sin abrir SQLite ni cargar joblib."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    main_code = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')
    olap_code = (ROOT / 'app' / 'olap.py').read_text(encoding='utf-8')
    js = (ROOT / 'static' / 'app.js').read_text(encoding='utf-8')
    html = (ROOT / 'templates' / 'index.html').read_text(encoding='utf-8')
    env = (ROOT / '.env.example').read_text(encoding='utf-8')
    expected = (
        'auto_etl_after_commit(', 'def auto_etl_enabled()',
        "'PAGO_REGISTRADO'", "'PAGO_ANULADO'", "'PAGO_RECTIFICADO'",
        "'EVALUACION_COMPLETADA'", "'DECISION_AUTORIZAR'", "'DECISION_RECHAZAR'",
        "app.state.etl_lock", "'ETL_OLAP_FALLIDO|modo=AUTO|origen=",
        "'auto_etl_habilitado'", 'with app.state.etl_lock:',
    )
    assert all(x in main_code for x in expected), 'Falta control de ETL automático'
    assert 'trigger: str | None = None' in olap_code
    assert '|modo=MANUAL' in olap_code and '|modo=AUTO|origen=' in olap_code
    assert 'Modo ETL:' in js
    assert 'AUTO_ETL_ENABLED=1' in html
    assert 'AUTO_ETL_ENABLED=0' in env
    assert 'test_failure_does_not_undo_payment' in (ROOT / 'tests' / 'test_fase7g_auto_etl.py').read_text(encoding='utf-8')
    from app.models import Base
    assert len(Base.metadata.tables) == 17, 'La Fase 7G no añade tablas'
    print('FASE 7G: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('17 tablas conservadas; ETL manual y automático opcional presentes.')
    print('Automático posterior al commit: pagos, ajustes, evaluaciones y decisiones.')
    print('Sin conexiones SQLite ni cargas de modelos. No requiere migración.')


if __name__ == '__main__':
    main()
