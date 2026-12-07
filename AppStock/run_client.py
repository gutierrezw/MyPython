import sys
import pathlib
from pprint import pprint

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "AppOO"))

from Class_ApiIBrks import IB

# Create a new session of the IB Web API.
ib_client = IB()

print("autenticado -- en session")
print(ib_client.is_authenticated(False))

#  grab account portfolios
pprint("account_positions")
account_positions = ib_client.portfolio_account_positions(account_id=ib_client.account, page_id=0)
pprint(account_positions)
