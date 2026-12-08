"""
Class_ServiciosCrypto.py - Servicios auxiliares Crypto (Simple Earn ↔ Spot)

Clases:
- ServiciosCrypto: Operaciones earn/spot (subscribe, redeem, balances combinados)
"""

import json
import logging
import time

from AppValuations.consenso_score import DIAS_HISTORIA_DIVERGENCIA_CRIPTO, divergencia_cripto, senal_cripto
from Class_DataFrame import get_yfinance
from Modulos_Mysql import BDsystem
from Mysql_Inversion import PlanInversion
from Mysql_Market import MarketScreen
from Modulos_python import pd, timedelta, yf


class ServiciosCrypto:
    """Servicios auxiliares Crypto: Simple Earn ↔ Spot."""

    def __init__(self):
        from Class_ApiBinnace import BinanceClient  # import diferido — evita ciclo con Modulos_python chain

        self._client = BinanceClient(vehiculo="Crypto")
        self._spot = self._client.spot
        self._logger = logging.getLogger("BinanceClient")

    def earn_spot_balances(self):
        """Combina saldos Spot libres + posiciones Earn flexible por moneda.

        Retorna lista de dicts:
            asset, spot_free, earn_amount, earn_apr, earn_product_id, can_redeem, total, usdt_value
        Solo incluye monedas con saldo > 0 en al menos una ubicación.
        """
        spot_data = self._spot.account_spot() or {}
        earn_data = self._spot.Myget_flexible_product_position() or {}
        prices_raw = self._spot.ticker_price() or []

        price_map = {p["symbol"]: float(p["price"]) for p in prices_raw if isinstance(p, dict)}

        def _price_usdt(asset):
            if asset == "USDT":
                return 1.0
            return price_map.get(f"{asset}USDT", 0.0)

        spot_balances = {
            b["asset"]: float(b.get("free", 0)) for b in spot_data.get("balances", []) if float(b.get("free", 0)) > 0
        }

        earn_positions = {}
        for row in earn_data.get("rows", []):
            amt = float(row.get("totalAmount", 0))
            if amt > 0:
                earn_positions[row["asset"]] = {
                    "amount": amt,
                    "apr": float(row.get("latestAnnualPercentageRate", 0)),
                    "productId": row.get("productId", ""),
                    "canRedeem": bool(row.get("canRedeem", False)),
                }

        all_assets = sorted(set(earn_positions))
        result = []
        for asset in all_assets:
            earn_info = earn_positions.get(asset, {})
            spot_free = spot_balances.get(asset, 0.0)
            total = spot_free + earn_info.get("amount", 0.0)
            price = _price_usdt(asset)
            earn_amt = earn_info.get("amount", 0.0)
            result.append(
                {
                    "asset": asset,
                    "spot_free": spot_free,
                    "earn_amount": earn_amt,
                    "earn_apr": earn_info.get("apr", 0.0),
                    "earn_product_id": earn_info.get("productId", ""),
                    "can_redeem": earn_info.get("canRedeem", False),
                    "total": total,
                    "usdt_value": total * price,  # spot + earn en USDT (para tabla UI)
                    "earn_usdt": earn_amt * price,  # solo earn en USDT (para LTV)
                }
            )
        return result

    def earn_subscribe(self, productId: str, amount: float):
        """Mueve fondos de Spot → Earn (suscribir). Retorna respuesta API o None."""
        try:
            return self._spot.Mysubscribe_flexible_product(productId=productId, amount=amount)
        except Exception as e:
            self._logger.error(f"earn_subscribe({productId}, {amount}): {e}")
            return None

    def earn_redeem(self, productId: str, amount: float):
        """Mueve fondos de Earn → Spot (canjear). Retorna respuesta API o None."""
        try:
            return self._spot.get_redeem_flexible_product(productId=productId, amount=amount)
        except Exception as e:
            self._logger.error(f"earn_redeem({productId}, {amount}): {e}")
            return None

    def repay_venta(self, importe, symbol=""):
        """Paga deuda flexible con un porcentaje del importe de una venta Crypto.

        Solo paga si hay deuda viva y nunca mas que ella: el monto se acota por la deuda total y
        por el USDT libre en spot. El reparto entre prestamos lo hace loan_repay_distribuir(), el
        mismo que ejecuta el boton Pagar de Analisis Crypto. Se configura en
        sesion.parameters(Crypto).loan.repay_pct_venta; 0 lo desactiva.
        Retorna dict con lo pagado o None si no correspondia.
        """
        lconfig, _ = self._loan_config()
        pct = float(lconfig.get("repay_pct_venta", 0) or 0)
        minimo = float(lconfig.get("delta_minimo", 1.0))
        importe = float(importe or 0)
        if pct <= 0 or importe <= 0:
            return None

        prestamos = self.loan_ongoing()
        if not prestamos:
            self._logger.warning(f"repay_venta({symbol}): venta de ${importe:,.2f} sin deuda viva - sin repago")
            return None

        deuda_total = sum(p["deuda"] for p in prestamos)
        usdt_libre = self._usdt_free()
        monto = min(importe * pct, deuda_total, usdt_libre)
        if monto < minimo:
            self._logger.warning(
                f"repay_venta({symbol}): {pct:.0%} de ${importe:,.2f} = ${importe * pct:,.2f} bajo el minimo "
                f"${minimo:,.2f} | deuda ${deuda_total:,.2f} | USDT libre ${usdt_libre:,.2f} - sin repago"
            )
            return None

        resultado = self.loan_repay_distribuir(monto, prestamos=prestamos)
        if not resultado or resultado["pagado"] <= 0:
            return None

        self._logger.warning(
            f"repay_venta({symbol}): pagados ${resultado['pagado']:,.2f} ({pct:.0%} de ${importe:,.2f}) | "
            f"deuda previa ${deuda_total:,.2f} | {resultado['detalle']}"
        )
        return {"importe": importe, "pct": pct, "deuda_previa": deuda_total, **resultado}

    def repay_venta_alerta(self, symbol, importe):
        """repay_venta() + aviso por Telegram si hubo pago.

        Punto unico de los dos disparadores del repago: el executionReport del websocket y el paso
        a FILLED que detecta sync_orders_from_binance. Bloquea: son tres llamadas REST, el que
        llama decide si lo corre en un hilo.
        """
        from Class_customer import DataHub  # import diferido — evita ciclo: customer→ApiBinnace→ServiciosCrypto

        resultado = self.repay_venta(importe, symbol=symbol)
        if resultado:
            DataHub.add_alert(
                f"💵 {symbol}: repago de deuda ${resultado['pagado']:,.2f} "
                f"({resultado['pct']:.0%} de la venta de ${importe:,.2f})",
                telegram=True, tipo="orden",
            )
        return resultado

    def loan_ongoing(self):
        """Prestamos flexibles vivos, normalizados igual que _get_loan_data() de Analisis Crypto."""
        try:
            resultado = self._spot.get_flexible_loan_ongoing_orders()
            rows = resultado.get("rows", []) if resultado else []
        except Exception as e:
            self._logger.error(f"loan_ongoing(): {e}")
            return []

        prestamos = []
        for r in rows:
            ltv = float(r.get("currentLTV", 0))
            if ltv == 0:
                continue
            loan_usd = float(r.get("loanValueInUSD") or r.get("totalDebt", 0))
            col_usd = float(r.get("collateralValueInUSD", 0)) or (loan_usd / ltv)
            prestamos.append(
                {
                    "activo": r.get("collateralCoin", ""),
                    "loan_coin": r.get("loanCoin", "USDT"),
                    "col_usd": col_usd,
                    "ltv": ltv,
                    "deuda": loan_usd,
                    "col_amount": float(r.get("collateralAmount", 0)),
                }
            )
        return prestamos

    def loan_repay_distribuir(self, monto, prestamos=None):
        """Reparte un pago entre los prestamos vivos nivelando deudas y lo ejecuta en Binance.

        Cada prestamo recibe en proporcion a cuanto excede la deuda media que quedaria tras el
        pago: paga mas donde mas deuda hay. Es el criterio del boton Pagar de Analisis Crypto, que
        ahora entra por aca. Retorna dict con pagado, ok, errores y detalle.
        """
        prestamos = self.loan_ongoing() if prestamos is None else prestamos
        monto = float(monto or 0)
        if monto <= 0 or not prestamos:
            return {"pagado": 0.0, "ok": 0, "errores": [], "detalle": []}

        total_deuda = sum(p["deuda"] for p in prestamos)
        objetivo = (total_deuda - monto) / len(prestamos)
        exceso = [max(0.0, p["deuda"] - objetivo) for p in prestamos]
        cuotas = self._reparte_cuotas(monto, prestamos, exceso)

        errores, ok, pagado, detalle = [], 0, 0.0, []
        for p, cuota in zip(prestamos, cuotas):
            if cuota <= 0:
                continue
            time.sleep(2)
            resp = self._spot.get_flexible_loan_repay(
                loanCoin=p["loan_coin"], collateralCoin=p["activo"], amount=cuota
            )
            self._logger.warning(f"loan_repay [{p['activo']}] ${cuota:.2f} → {resp}")
            if not resp:
                errores.append(f"{p['activo']}:sin respuesta")
            elif "code" in resp and int(resp["code"]) < 0:
                errores.append(f"{p['activo']}:{resp.get('msg', resp['code'])}")
            else:
                ok += 1
                pagado += cuota
                detalle.append({"activo": p["activo"], "monto": cuota, "ltv_previo": round(p["ltv"], 4)})
        return {"pagado": pagado, "ok": ok, "errores": errores, "detalle": detalle}

    def ltv_check_and_adjust(self, lconfig):
        """Analiza el LTV de cada préstamo flexible activo y calcula el ajuste necesario.
        DRY RUN — solo calcula y retorna, no ejecuta ninguna llamada de ajuste.

        Retorna lista de dicts con: loanCoin, collateralCoin, ltv_actual,
        loan_usd, collateral_usd, estado, ajuste_direction, ajuste_coin.
        """
        target = float(lconfig.get("target", 0.50))
        tolerance = float(lconfig.get("tolerance", 0.05))
        critical = float(lconfig.get("critical", 0.65))
        rebalance_step = float(lconfig.get("rebalance_step", 0.25))
        ltv_lower = target * (1 - tolerance)
        ltv_upper = target * (1 + tolerance)

        resultado = self._spot.get_flexible_loan_ongoing_orders()
        if not resultado:
            return []
        rows = resultado.get("rows", [])
        if not rows:
            return []

        analisis = []
        for row in rows:
            if float(row.get("currentLTV", 0)) == 0:
                continue
            loan_coin = row.get("loanCoin", "")
            collateral_coin = row.get("collateralCoin", "")
            ltv_actual = float(row.get("currentLTV", 0))
            collateral_amount = float(row.get("collateralAmount", 0))
            loan_usd = float(row.get("loanValueInUSD") or row.get("totalDebt", 0))
            collateral_usd = float(row.get("collateralValueInUSD", 0))
            if collateral_usd == 0 and ltv_actual > 0:
                collateral_usd = loan_usd / ltv_actual

            if ltv_actual >= critical:
                estado = "CRITICO"
            elif ltv_actual > ltv_upper:
                estado = "ALTO"
            elif ltv_actual < ltv_lower:
                estado = "BAJO"
            else:
                estado = "NORMAL"

            ajuste_direction = None
            ajuste_coin = 0.0
            if estado in ("ALTO", "CRITICO"):
                colateral_obj_usd = loan_usd / target if target > 0 else 0
                delta_usd = (colateral_obj_usd - collateral_usd) * rebalance_step
                precio_col = collateral_usd / collateral_amount if collateral_amount > 0 else 0
                ajuste_coin = delta_usd / precio_col if precio_col > 0 else 0
                ajuste_direction = "ADDITIONAL"
            elif estado == "BAJO":
                colateral_obj_usd = loan_usd / target if target > 0 else 0
                delta_usd = (collateral_usd - colateral_obj_usd) * rebalance_step
                precio_col = collateral_usd / collateral_amount if collateral_amount > 0 else 0
                ajuste_coin = delta_usd / precio_col if precio_col > 0 else 0
                ajuste_direction = "REDUCED"

            analisis.append(
                {
                    "loanCoin": loan_coin,
                    "collateralCoin": collateral_coin,
                    "ltv_actual": ltv_actual,
                    "loan_usd": loan_usd,
                    "collateral_amount": collateral_amount,
                    "collateral_usd": collateral_usd,
                    "estado": estado,
                    "ajuste_direction": ajuste_direction,
                    "ajuste_coin": round(ajuste_coin, 6),
                }
            )
        return analisis

    def sync_trades_cartera(self, desde=None) -> dict:
        """Inserta en booktrading los trades de Binance que falten para la cartera de la cuenta.

        Rescata lo que el websocket no vio: booktrading se puebla en vivo desde `w_trade`, asi que un
        trade ejecutado con la app apagada no entra por ningun camino. Medido el 2026-10-10 sobre los 12
        pares en cartera: 55 trades que nunca entraron al libro, y los de 2026 todos en horario de
        madrugada. El avg del panel sale de ahi, asi que el faltante desplaza el costo medio.

        `sync_trades` arranca en el ultimo tradeId conocido de cada par, de modo que la corrida es
        incremental y no depende de cuando fue la anterior.
        """
        account, symbols = self._pares_activos()
        if not symbols:
            return {"insertados": 0, "simbolos": [], "detalle": f"sin pares activos para {account}"}

        return self._client.sync_trades(account=account, symbols=symbols, desde=desde)

    def sync_objetivo_cartera(self) -> dict:
        """Refresca otros_activos.objetivo con el maximo de 52 semanas de las klines de Binance.

        `insert_otros_activos` escribe el objetivo una sola vez, en el alta del par, con el
        fiftyTwoWeekHigh que Yahoo servia ese dia, y ningun camino lo vuelve a tocar. Medido el
        2026-11-06 sobre los 12 pares activos: todos los objetivos eran el maximo vigente el dia del
        alta — ADA 3 y DOT 53 contra precios de 0,186 y 0,917, picos del ciclo 2021 que ningun
        escenario alcanza. Lo que confirma que la fuente nunca estuvo mal es que FIL e ICP, de alta
        reciente, coincidian al decimal con Yahoo de hoy: el valor no era erroneo, estaba congelado.

        Las klines son las de la misma llamada que hace el panel de Crypto
        (`get_yfinance(vehiculo="Crypto")`, sin desde/hasta), asi que la corrida comparte su cache y
        no agrega descargas. Binance resuelve POL de forma nativa: en Yahoo `POL-USD` devuelve None y
        el ticker real es `POL28321-USD`, que no se deriva del par.

        Se persiste en vez de calcularse en el panel porque el websocket de Crypto relee
        `otros_activos` en cada tick (`DashMain.py:250`): un valor que viviera solo en memoria
        quedaria pisado por el viejo en el mensaje siguiente.

        Recorre las dos cuentas de Binance. Hasta el 2026-12-01 refrescaba solo la de la sesion, y BotCrypto se
        quedaba con el objetivo del alta de cada par. Un par de las dos cuentas lee las klines de la cache.
        """
        pares = self._pares_por_cuenta()
        if not any(pares.values()):
            return {"revisados": 0, "actualizados": 0, "sin_datos": [], "detalle": f"sin pares en {list(pares)}"}

        resultado = {"cuentas": {a: len(s) for a, s in pares.items()}, "revisados": 0, "actualizados": 0,
                     "sin_datos": []}
        for account, symbols in pares.items():
            for symbol in symbols:
                resultado["revisados"] += 1
                datos = get_yfinance(ticket=symbol, vehiculo="Crypto")
                klines = datos[1] if datos else None
                if klines is None or klines.empty or "High" not in klines.columns:
                    resultado["sin_datos"].append(f"{account}:{symbol}")
                    continue

                ventana = klines.index.max() - timedelta(weeks=52)
                maximo = float(klines.loc[klines.index >= ventana, "High"].max())
                if not maximo > 0:
                    resultado["sin_datos"].append(f"{account}:{symbol}")
                    continue

                PlanInversion().update_otros_activos(account=account, values={"objetivo": maximo}, symbol=symbol)
                resultado["actualizados"] += 1

        return resultado

    def sync_positioning_cartera(self) -> dict:
        """Persiste en crypto_positioning las series diarias de posicionamiento de futuros de la cartera.

        Binance solo expone los ultimos 31 dias de long/short, taker y open interest, asi que la serie
        larga no se puede consultar: hay que guardarla. La primera corrida trae los 30 dias que el
        endpoint ya publica y las siguientes reescriben esa ventana, de modo que el historico crece un
        dia por dia sin backfill aparte.

        31 dias no alcanzan para entrenar una feature del modelo —eso sigue siendo cierto y es lo que
        cerro la etapa 2 del plan— pero si alcanzan para votar: el eje de divergencia compara el
        posicionamiento de las cuentas grandes contra el de la masa, y ese numero contra la historia
        propia del par. Por eso la Senal se calcula leyendo la serie persistida y no la descarga:
        la tabla guarda mas dias que los que Binance expone.

        Un par sin contrato de futuros devuelve {} y se cuenta aparte (caso FDUSDUSDT).
        """
        account, symbols = self._pares_activos()
        if not symbols:
            return {"pares": 0, "filas": 0, "sin_futuros": [], "detalle": f"sin pares activos para {account}"}

        resultado = {"pares": len(symbols), "con_dato": 0, "filas": 0, "sin_futuros": []}
        filas, con_dato = [], []
        for symbol in symbols:
            series = self._client.fetch_positioning(symbol)
            if not series:
                resultado["sin_futuros"].append(symbol)
                continue
            resultado["con_dato"] += 1
            con_dato.append(symbol)
            for fecha, valores in series.items():
                filas.append((symbol, fecha, valores.get("ls_cuentas"), valores.get("ls_top_pos"),
                              valores.get("taker_ratio"), valores.get("open_interest")))

        if filas:
            # `filas` es lo enviado, no el retorno del insert: el rowcount de un executemany con
            # ON DUPLICATE KEY cuenta 1 por insert y 2 por update, asi que no es el numero de filas
            # escritas -- reescribir los 31 dias de 18 pares devuelve 1116 para 558 filas. El
            # retorno solo distingue una cosa: 0 con filas no vacias es un fallo de BD
            resultado["filas"] = len(filas)
            resultado["rango"] = f"{min(f[1] for f in filas)} -> {max(f[1] for f in filas)}"
            if not MarketScreen().insert_positioning(filas):
                # sin el dia de hoy en la tabla la Senal saldria de una serie vieja: no se sella
                resultado["error_bd"] = True
                return resultado
        historia = MarketScreen().load_positioning(con_dato, dias=DIAS_HISTORIA_DIVERGENCIA_CRIPTO) if con_dato else {}
        divergencias = {symbol: divergencia_cripto(symbol, historia.get(symbol)) for symbol in symbols}
        resultado.update(self._persiste_senal(account, divergencias))
        return resultado

    def beta_cartera(self, cierres=None) -> dict:
        """Beta de la cartera Crypto contra BTC, ponderado por valor de mercado: el β del %Mrg/Risk.

        Unica fuente: la usan Agente_CryptoBeta, que alimenta el panel, y Analisis, que pasa los cierres que ya bajo
        para el grafico. Pondera con inversion filtrada por la cuenta de la sesion.

        Un par sin historia en Yahoo (POL, AIGENSYN, CHIP) no entra a los retornos y pondera con β 1,5. Hasta el
        2026-12-07 el agente dejaba su columna vacia, el dropna de los retornos borraba todas las filas y el panel
        quedaba con el 1,5 por defecto hasta que alguien abria Analisis.
        """
        account = self._client.sesion.get("idcuenta", "")
        if not account:
            return {"beta": None, "motivo": "sin_cuenta"}

        cartera = PlanInversion().select_inversion(account=account, tipoin="Crypto", ticket="update") or []
        valores = {
            r["ticket"]: float(r.get("mrkprice") or 0) * float(r["position"])
            for r in cartera if r.get("iactiva") == "Y" and float(r.get("position") or 0) > 0
        }
        total = sum(valores.values())
        if total <= 0:
            return {"beta": None, "motivo": "sin_posiciones"}

        if cierres is None:
            cierres = self.cierres_yahoo(list(valores))
        cierres = cierres.dropna(axis=1, how="all")
        sin_datos = sorted(set(valores) - set(cierres.columns))
        retornos = cierres.pct_change().dropna()
        if len(retornos) < 10:
            return {"beta": None, "motivo": "historia_corta", "dias": len(retornos), "sin_datos": sin_datos}

        btc = next((c for c in retornos.columns if "BTC" in c.upper()), None)
        mercado = retornos[btc] if btc else retornos.mean(axis=1)
        varianza = mercado.var()
        if varianza == 0:
            return {"beta": None, "motivo": "varianza_cero", "sin_datos": sin_datos}

        betas = {c: retornos[c].cov(mercado) / varianza for c in retornos.columns}
        beta = sum(valor / total * betas.get(ticket, 1.5) for ticket, valor in valores.items())
        return {"beta": round(float(max(beta, 0.1)), 3), "pares": len(valores), "dias": len(retornos), "sin_datos": sin_datos}

    def _persiste_senal(self, account, divergencias):
        """Escribe consenso_tag / consenso_suma de los pares en market. Devuelve el conteo por tag.

        Va junto a la descarga y no en un metodo aparte a proposito: el tag describe la divergencia
        del dia que se acaba de traer. Separarlos abre la ventana a que market quede sellado con una
        serie vieja si la segunda corrida falla.

        Persistir y no calcular en la ventana es lo que hace que la Senal exista fuera del Screener:
        la leen el mensaje de oportunidad de Telegram, los gates via _consenso_clave y el Consenso.

        Un par sin divergencia medida se escribe NULL, no 0 -- la semantica de consenso_suma es que
        NULL significa "no se emitio Senal" y un 0 es un NEUTRO medido.
        """
        market, conteo = MarketScreen(), {}
        for symbol, div in divergencias.items():
            tag, suma, n = senal_cripto(div)
            ok = market.update(upd=["consenso_tag", "consenso_suma"],
                               val=[tag if n else None, suma if n else None],
                               symbol=symbol, account=account)
            if ok is None:
                self._logger.error(f"_persiste_senal({symbol}): fallo la BD, no se escribio el tag")
                continue
            conteo[tag] = conteo.get(tag, 0) + 1
        return {"senales": conteo}

    def _pares_activos(self):
        """Devuelve (cuenta de la sesion, pares USDT activos de la cartera Crypto)."""
        account = self._client.sesion.get("idcuenta", "")
        if not account:
            return "", []

        cartera = PlanInversion().select_inversion(account=account, tipoin="Crypto", ticket="update") or []
        symbols = sorted({
            t if t.endswith("USDT") else f"{t}USDT"
            for t in (r.get("ticket") for r in cartera if r.get("iactiva") == "Y") if t
        })
        return account, symbols

    def _pares_por_cuenta(self):
        """Devuelve {cuenta: pares} de las dos cuentas de Binance.

        Crypto lleva su cartera en inversion y la lee _pares_activos. BotCrypto no escribe en inversion: su universo
        son sus filas de otros_activos, las mismas que carga el bot (`_cargar_simbolos`).
        """
        account, symbols = self._pares_activos()
        pares = {account: symbols} if account else {}
        try:
            bot = BDsystem.get_sesion_by_vehiculo("BotCrypto").get("idcuenta", "")
        except Exception as e:
            self._logger.error(f"_pares_por_cuenta(): sin sesion BotCrypto - {e}")
            return pares

        filas, found = PlanInversion().select_otros_activos(account=bot, symbol="all")
        if bot and found:
            pares[bot] = sorted({f["symbol"] for f in filas if f.get("symbol")})
        return pares

    def _reparte_cuotas(self, monto, prestamos, exceso):
        """Reparte monto entre prestamos proporcional al exceso, descartando cuotas bajo el minimo.

        Binance rechaza los repagos dust, asi que una cuota bajo loan.delta_minimo es una llamada
        perdida y una linea de error en el log. Se descarta y su parte se redistribuye entre los
        que quedan; si todas caen bajo el minimo sobrevive la de mayor exceso, que se lleva el
        monto entero topeado por su deuda.
        Devuelve una lista de cuotas alineada posicion a posicion con prestamos.
        """
        minimo = float(self._loan_config()[0].get("delta_minimo", 1.0))
        elegibles = [i for i, e in enumerate(exceso) if e > 0]
        cuotas = [0.0] * len(prestamos)

        while elegibles:
            total_exceso = sum(exceso[i] for i in elegibles) or 1.0
            calculo = {i: round(monto * (exceso[i] / total_exceso), 2) for i in elegibles}
            chicas = [i for i in elegibles if calculo[i] < minimo]
            if not chicas or len(elegibles) == 1:
                for i in elegibles:
                    if calculo[i] >= minimo:
                        cuotas[i] = round(min(calculo[i], prestamos[i]["deuda"]), 2)
                break
            # si todas son chicas hay que quedarse con una, si no el pago entero se pierde
            elegibles = [i for i in elegibles if i not in chicas] or [max(elegibles, key=lambda i: exceso[i])]

        return cuotas

    def _loan_config(self):
        """Lee los bloques loan y ltv de sesion.parameters(Crypto). Devuelve (loan, ltv)."""
        try:
            sesion = BDsystem.get_sesion_by_vehiculo("Crypto")
            raw = sesion.get("parameters") if sesion else None
            params = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw) if raw else {}
        except Exception as e:
            self._logger.error(f"_loan_config(): {e}")
            return {}, {}
        return params.get("loan", {}), params.get("ltv", {})

    def _usdt_free(self):
        """USDT libre en spot, que es con lo que se paga la deuda."""
        try:
            data = self._spot.account_spot() or {}
            for b in data.get("balances", []):
                if b.get("asset") == "USDT":
                    return float(b.get("free", 0))
        except Exception as e:
            self._logger.error(f"_usdt_free(): {e}")
        return 0.0

    @staticmethod
    def cierres_yahoo(pares):
        """Cierres diarios de 6 meses de Yahoo, una columna por par (BTCUSDT se pide como BTC-USD).

        Un par que Yahoo no cotiza llega como columna vacia y se descarta aca: quien calcule retornos no la ve.
        """
        yahoo = {p[:-4] + "-USD" if p.endswith("USDT") else p: p for p in pares}
        if not yahoo:
            return pd.DataFrame()
        raw = yf.download(list(yahoo), period="6mo", auto_adjust=True, progress=False)
        if raw.empty:
            return pd.DataFrame()
        close = raw["Close"]
        if isinstance(close, pd.Series):
            close = close.to_frame(name=next(iter(yahoo)))
        return close.rename(columns=yahoo).dropna(axis=1, how="all")
