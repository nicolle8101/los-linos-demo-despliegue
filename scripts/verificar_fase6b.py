"""Chequeo estructural sin abrir ni modificar bases de datos operativas."""
from pathlib import Path
from app.database import Base
from scripts.demo_fase6b import DEMO_DB, ROOT, ROUTES, OWNER, SYNTHETIC_CLIENT

assert len(Base.metadata.tables) == 17
assert len(ROUTES) == 3
assert DEMO_DB.name == 'los_linos_PRUEBA_SINTETICA_fase6b.db'
assert 'DEMO_6B_' in OWNER and 'SINTETICO' in SYNTHETIC_CLIENT
assert (ROOT/'scripts/demo_fase6b.py').is_file()
assert (ROOT/'tests/test_fase6b_integral.py').is_file()
print('FASE 6B: VERIFICACION ESTRUCTURAL CORRECTA.')
print('17 tablas conservadas. Demo separada, sin usar DATABASE_URL de la base operativa.')
print('Este comando no abre, crea ni altera archivos .db o .joblib.')
