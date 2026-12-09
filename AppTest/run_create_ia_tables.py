"""Crea la tabla ia_trace en bdinv. Ejecutar una sola vez."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "AppOO"))

import Modulos_python  # noqa: F401
from Modulos_Mysql import BDsystem

_profile = os.path.join(os.path.dirname(__file__), "..", "AppOO", "profiles", "main.json")
with open(_profile, encoding="utf-8") as _f:
    BDsystem.configure(json.load(_f).get("db", {}))

SQL = """
    CREATE TABLE IF NOT EXISTS ia_trace (
        id          INT AUTO_INCREMENT PRIMARY KEY,
        timestamp   DATETIME         DEFAULT CURRENT_TIMESTAMP,
        vehiculo    VARCHAR(20)      NOT NULL,
        simbolo     VARCHAR(20),
        decision    ENUM('BUY','SELL','HOLD','ALERTA') NOT NULL,
        monto       DECIMAL(12,2)    DEFAULT 0,
        motivo      TEXT,
        gates_ok    JSON,
        estado      ENUM('PENDIENTE','APROBADO','IGNORADO','EJECUTADO','FALLIDO') DEFAULT 'PENDIENTE',
        telegram_id VARCHAR(50),
        INDEX idx_timestamp (timestamp),
        INDEX idx_vehiculo_decision (vehiculo, decision),
        INDEX idx_estado (estado)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

conn = BDsystem.connect_dbase("create_ia_tables", False)
cursor = conn.cursor()
cursor.execute(SQL.strip())
print("OK — tabla ia_trace creada (o ya existía)")
conn.commit()
cursor.close()
conn.close()
print("\nListo. Ahora ejecutá: python AppTest/run_setup_agente_ia.py")
