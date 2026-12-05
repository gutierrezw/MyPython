import sys
import os
import logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
logging.basicConfig(level=logging.WARNING, format="%(message)s")

from Mysql_13F import Fondos13F

fondos = Fondos13F()
n = fondos.cleanup_fund_holdings_nulls()
print(f"eliminadas={n} filas NULL de fund_holdings")
