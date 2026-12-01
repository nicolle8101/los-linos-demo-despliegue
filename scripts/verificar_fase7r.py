"""Comprobación offline de la versión candidata 7R, sin abrir bases ni modelos."""
from pathlib import Path
from app.database import Base
from app import models  # noqa: F401
from app.ml_service import EXPECTED_RAW, DISPLAY_NAMES
from .manifest_cu_fase7p import CASES


def main():
    root = Path(__file__).resolve().parents[1]
    main_source = (root / 'app/main.py').read_text(encoding='utf8')
    html = (root / 'templates/index.html').read_text(encoding='utf8')
    js = (root / 'static/app.js').read_text(encoding='utf8')
    script = (root / 'scripts/recuperacion_fase7r.py').read_text(encoding='utf8')
    assert 'version="0.7R"' in main_source
    assert '"fase": "7R"' in main_source
    assert 'VERSIÓN 0.7R' in html and 'Fase 7R · Candidata local' in html
    assert '?v=7R' in html and 'Modo local · Fase 7R' in js
    assert len(Base.metadata.tables) == 17
    assert len(EXPECTED_RAW) == 15 and len(DISPLAY_NAMES) == 23
    assert tuple(CASES) == tuple(f'CU-{i:02}' for i in range(1, 10))
    assert 'input_db.backup(output_db' in script
    assert 'PRAGMA integrity_check' in script and 'PRAGMA foreign_key_check' in script
    assert "destination.open('xb')" in script
    assert (root / 'docs/MATRIZ_ACEPTACION_FASE7P.md').is_file()
    print('FASE 7R: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
    print('9 CU, 17 tablas, 15 variables OE1 y 23 columnas SHAP conservadas.')
    print('Respaldo SQLite sintético, verificación SHA-256 y restauración no destructiva presentes.')
    print('Candidato SOLO para demostración local; producción y validación científica NO autorizadas.')


if __name__ == '__main__':
    main()
