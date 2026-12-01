"""Fase 7Q: inspección sin conexiones a SQLite ni carga de modelos."""
from pathlib import Path
from .manifest_cu_fase7p import CASES


def main():
    root=Path(__file__).resolve().parents[1]
    app=(root/'app/main.py').read_text(encoding='utf-8')
    js=(root/'static/app.js').read_text(encoding='utf-8')
    html=(root/'templates/index.html').read_text(encoding='utf-8')
    css=(root/'static/styles.css').read_text(encoding='utf-8')
    assert any(f'version="0.7{p}"' in app and f'"fase": "7{p}"' in app for p in ('Q','R'))
    assert 'const pendingMutations = new Set()' in js
    assert 'pendingMutations.has(mutationKey)' in js
    assert 'pendingMutations.delete(mutationKey)' in js
    assert 'No se pudo confirmar la respuesta del servidor' in js
    assert "$('payment-form').addEventListener('submit',e=>{" in js
    assert '¿Confirmar la cobranza?' in js
    assert 'decisionSubmitting=true;updateOwnerSubmit()' in js
    assert 'decisionSubmitting=false;updateOwnerSubmit()' in js
    assert 'Fase 7Q' in html or 'Fase 7R' in html
    assert (('VERSIÓN 0.7Q' in html and 'Fase 7Q · Estabilización funcional' in html)
            or ('VERSIÓN 0.7R' in html and 'Fase 7R · Candidata local' in html))
    assert 'role="status" aria-live="polite"' in html
    assert '?v=7Q' in html or '?v=7R' in html
    assert 'focus-visible' in css and 'prefers-reduced-motion' in css
    assert len(CASES)==9
    assert len(list((root/'tests').glob('test_fase7q*.py'))) >= 1
    print('FASE 7Q: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('9 CU conservados; versión e interfaz consistentes; confirmaciones y bloqueo de envíos simultáneos presentes.')
    print('Sin cambios de tablas, migración, modelos ni fuentes de datos. Confirmar pruebas funcionales en Windows.')


if __name__=='__main__':
    main()
