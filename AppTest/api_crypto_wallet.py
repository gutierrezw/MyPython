import json
import pprint
import asyncio
from binance import Client
from binance import AsyncClient
import binance


api_key = "<secreto>"
api_secret = "<secreto>"
proxies = {
    'http': 'http://192.168.0.23:3128',
    'https': 'http://192.168.0.23:1080'}



def main():
    try:
        client = Client(api_key, api_secret)

        res = client.get_account()
        print(json.dumps(res, indent=2))

    except binance.exceptions as error_binance:
        print("[Error] :", error_binance)

if __name__ == "__main__":
    main()
