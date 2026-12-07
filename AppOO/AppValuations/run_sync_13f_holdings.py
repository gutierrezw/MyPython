import sys
import os
import logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

logging.basicConfig(level=logging.WARNING, format="%(message)s")

from Modulos_Mysql import BDsystem
from edgar_13f import sync_13f_holdings

ACCOUNT = BDsystem.get_sesion_by_vehiculo("Stock")["idcuenta"]

print("=" * 70)
print(f"sync_13f_holdings — parsea XMLs 13F y pobla fund_holdings — cuenta: {ACCOUNT}")
print("=" * 70)

result = sync_13f_holdings(account=ACCOUNT)

print("=" * 70)
print(f"  archivos XML       : {result['xml_files']}")
print(f"  holdings insertados: {result['inserted_holdings']}  (acciones directas)")
print(f"  opciones insertadas: {result['inserted_options']}  (CALL/PUT)")
print("Listo.")
