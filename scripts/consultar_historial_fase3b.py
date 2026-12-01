"""Consulta local de la base histórica de referencia (NO son pedidos/pagos reales)."""
from __future__ import annotations
import argparse
from contextlib import closing
import json
import sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def main(argv=None):
    p=argparse.ArgumentParser(description="Consultar historial de REFERENCIA de Los Linos")
    p.add_argument("--cliente",default=None,help="Ejemplo: CLI-001")
    p.add_argument("--limite",type=int,default=5)
    a=p.parse_args(argv)
    path=ROOT / "los_linos_historial_referencia.db"
    if not path.is_file():
        raise SystemExit("No existe la base de historial. Primero ejecuta importar_fase3b --crear-copia")
    if not (0<a.limite<=50):
        raise SystemExit("El límite debe estar entre 1 y 50")
    with closing(sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        tot=db.execute("SELECT COUNT(*) AS n FROM operaciones_historicas").fetchone()["n"]
        if a.cliente:
            if len(a.cliente)!=7 or not a.cliente.startswith("CLI-") or not a.cliente[4:].isdigit():
                raise SystemExit("Cliente inválido, formato CLI-001")
            amount=db.execute("SELECT COUNT(*) FROM operaciones_historicas WHERE nombre_cliente=?",(a.cliente,)).fetchone()[0]
            rows=db.execute("SELECT codigo_registro,fecha_evaluacion,nombre_cliente,segmento_normalizado,vuelta_historica_normalizada,cantidad_panes_ciclo,saldo_pendiente_previo_soles,dias_atraso_previos,estado_morosidad FROM operaciones_historicas WHERE nombre_cliente=? ORDER BY fecha_evaluacion DESC,codigo_registro DESC LIMIT ?",(a.cliente,a.limite)).fetchall()
            print(json.dumps({"total_historico":tot,"cliente":a.cliente,"operaciones_del_cliente":amount,"muestra": [dict(x) for x in rows]},indent=2,ensure_ascii=False))
        else:
            segments=[dict(x) for x in db.execute("SELECT segmento_normalizado AS segmento,COUNT(*) AS operaciones FROM operaciones_historicas GROUP BY segmento_normalizado ORDER BY segmento_normalizado")]
            print(json.dumps({"total_historico":tot,"operaciones_por_segmento":segments,"nota":"Historial de referencia; no se importó como pedidos/pagos"},indent=2,ensure_ascii=False))
if __name__=="__main__": main()
