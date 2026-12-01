"""Verificador estructural sin acceso a SQLite o deserialización de modelos .joblib."""
from pathlib import Path

from app.database import Base
from app import models as _models  # noqa: F401: registra metadata sin abrir DB

root = Path(__file__).resolve().parents[1]
assert len(Base.metadata.tables) == 17, 'La estructura relacional de 17 tablas cambió.'
main = (root / 'app' / 'main.py').read_text(encoding='utf-8')
js = (root / 'static' / 'app.js').read_text(encoding='utf-8')
metrics = (root / 'app' / 'evaluation_metrics.py').read_text(encoding='utf-8')
assert '"fase": "6D"' in main, 'La Fase 6D no se instaló sobre el código correcto.'
assert '"latencia_ms": result["latencia_ms"]' in main, 'No se persiste la latencia nueva.'
assert 'saved_latency(db, id_evaluacion' in main, 'Falta recuperación de tiempos ya guardados.'
assert 'COOKIE_SECURE=1' in main and 'X-Frame-Options' in main, 'Faltan controles de seguridad.'
assert 'auditoria_redondeada' in metrics and 'sin_medicion' in metrics
assert 'recuperado de auditoría, redondeado' in js
assert 'Tiempo de inferencia + SHAP:' in js
assert (root/'tests'/'test_fase6d_estabilizacion.py').is_file()
print('FASE 6D: VERIFICACIÓN ESTRUCTURAL CORRECTA.')
print('17 tablas conservadas; latencias nuevas y antiguas, controles de seguridad presentes.')
print('No se abrió ni modificó ninguna SQLite ni se cargaron archivos joblib.')
print('Pruebas lógicas: .\\.venv\\Scripts\\python.exe -m pytest -q')
