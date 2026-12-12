from Class_DataFrame import get_yfinance
from Modulos_Mysql import BDsystem
from Mysql_Oportunidades import RepositorioOportunidadesBuySell
from Mysql_Performance import IPerformance
from Modulos_Utilitarios import (
    vehiculo_parm,
    convierte_ticket_crypto,
    convierte_ticket_stock,
    define_FileCache,
    read_json_tmp,
)
from Modulos_python import datetime, date, pd, timedelta, csv, logging, time, brentq

_logger = logging.getLogger("ClassMyOrders")
_log_diaria_performa = logging.getLogger("DiariaPerforma")

# ventana en que proceso_update_performance compara la performa guardada con la diaria (BACKLOG 115)
_DIAS_REVISION_PERFORMA = 30


# construye e inserta diaria para los assets del vehiculo
def diaria_book_performance(account=None, vehiculo=None, proces=None):
    try:
        RepositorioOportunidades = RepositorioOportunidadesBuySell()
        update, ahora, book, ix = False, datetime.now(), [], []

        # print(
        #    f"diaria_book_performance() {vehiculo} {proces['diaria_book_performance'].date()} < {ahora.date()}"
        # )
        dbp = proces["diaria_book_performance"]
        if dbp is None:
            dbp_date = ahora.date() - timedelta(days=1)
        else:
            dbp_date = dbp if isinstance(dbp, date) else dbp.date()
        if dbp_date < ahora.date():

            # itera para recorrer booktrading  e insertar performance dia(s) anteriores
            book, ix = RepositorioOportunidades.select_booktrading(accion="diaria_app", account=account, idivisa="USD")
            path = detalle_book(account=account, vehiculo=vehiculo, book=book, ix=ix, option="app")

            # Leer CSV e inserta después de ultima diaria
            if path is None:
                return update
            diaria, iy = read_csv_insert_diaria(path=path, insert=True)

            # sin filas insertadas el dia NO esta procesado: devolver True estamparia la key del
            # schedule y el dia se perderia para siempre — diaria_app no reconstruye hacia atras
            update = bool(diaria)
            if not update:
                _logger.warning(
                    f"diaria_book_performance({vehiculo}): 0 filas insertadas — {len(book)} entradas de "
                    f"booktrading no produjeron ninguna fecha nueva"
                )

        return update
    except Exception as error:
        _logger.error(f"diaria_book_performance({vehiculo}): {error}")


# organiza como la solicitud de datos para armar de performance del vehículo
def performa_asset(account=None, vehiculo=None, tipo=None, asset=None):
    """
    @param account: identifica cuentaid
    @param vehiculo: identifica tipo cálculo para el activo (Crypto, Stock.)
    @param tipo: identifica tipo de acción portafolio o activo individual
    @param asset: list() de symbol's
    @return: Dataframe historica del performa para el tipo de activo."""

    datos = pd.DataFrame()
    Performa = IPerformance()
    try:
        symbol, rtn_index, cum_index, index_ref = vehiculo_parm(vehiculo=vehiculo)

        # FCI (BBVA.ARS): TWR usando flujos reales de capital desde booktrading
        if tipo == "BBVA.ARS":
            sql, iy = Performa.select_performa_inversion(account=None, vehiculo=vehiculo)
            if sql and iy:
                df = pd.DataFrame(sql, columns=iy)
                df["fechaclose"] = pd.to_datetime(df["fechaclose"])
                for col in ["p_referencia", "value", "costo_base", "gyp_dia", "dividends"]:
                    if col in df.columns:
                        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
                df = df.groupby("fechaclose").agg(
                    value=("value", "sum"),
                    costo_base=("costo_base", "sum"),
                    gyp_dia=("gyp_dia", "sum"),
                    dividends=("dividends", "sum"),
                    p_referencia=("p_referencia", "mean"),
                ).sort_index()
                # Flujos reales de capital: delta_units × basico / factor por transacción
                # evita que basico reseteado en cada compra distorsione el costo_base
                cf_rows = Performa.select_bbva_ars_cashflows()
                if cf_rows:
                    cf_df = pd.DataFrame(cf_rows, columns=["fecha", "usd_invested"])
                    cf_df["fecha"] = pd.to_datetime(cf_df["fecha"])
                    cf_series = cf_df.set_index("fecha")["usd_invested"].astype(float)
                    new_capital = cf_series.reindex(df.index, fill_value=0.0)
                else:
                    new_capital = pd.Series(0.0, index=df.index)
                denom = (df["value"].shift(1) + new_capital).replace(0, float("nan"))
                df["daily_twr"] = (df["value"] / denom - 1).fillna(0)
                # Anular días con saltos imposibles para FCI: >30% diario indica precio CNV faltante
                df.loc[df["daily_twr"].abs() > 0.30, "daily_twr"] = 0.0
                df["CumPort"] = (1 + df["daily_twr"]).cumprod() - 1
                df[cum_index] = (1 + df["p_referencia"]).cumprod() - 1
                datos = df[["CumPort"] + [c for c in ("value", "costo_base") if c in df.columns] + [cum_index]].copy()
                datos[index_ref] = datos[cum_index]
                datos["++ Portafolio"] = datos["CumPort"]

        # Stock / Crypto: TWR sobre performa_inversion -- la serie persistida es la fuente del
        # grafico. Se habia cambiado a recalcular desde diaria_performance (cb3dea4, 2026-03-08,
        # sin motivo declarado): con eso el grafico mostraba dias que la tabla no tenia y una
        # tabla congelada dejaba de verse. El indice tambien sale de la tabla (p_referencia), asi
        # que el grafico ya no depende de una descarga de Yahoo para dibujarse
        elif tipo in ("Stock", "Crypto"):
            if account is None:
                try:
                    ses = BDsystem.get_sesion_by_vehiculo(vehiculo=vehiculo)
                    if ses and ses.get("idcuenta"):
                        account = ses["idcuenta"]
                except Exception:
                    pass

            sql, iy = Performa.select_performa_inversion(account=account, vehiculo=vehiculo)
            if sql and iy:
                df = pd.DataFrame(sql, columns=iy)
                df["fechaclose"] = pd.to_datetime(df["fechaclose"])
                for col in ["p_referencia", "value", "costo_base", "gyp_dia", "dividends"]:
                    if col in df.columns:
                        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
                df = df.groupby("fechaclose").agg(
                    value=("value", "sum"),
                    costo_base=("costo_base", "sum"),
                    gyp_dia=("gyp_dia", "sum"),
                    dividends=("dividends", "sum"),
                    p_referencia=("p_referencia", "mean"),
                ).sort_index()
                # mismo agregado que crea_dataframe_diaria: el valor del portafolio del dia incluye
                # lo devengado, no solo el valor de mercado
                df["value Portafolio"] = df["value"] + df["dividends"] + df["gyp_dia"]

                # TWR real: aisla flujos de capital (aportes/retiros) del rendimiento de mercado,
                # evita que value/costo_base se distorsione con cada compra/venta nueva (mismo
                # esquema que BBVA.ARS, reutiliza select_bbva_ars_cashflows)
                cf_rows = Performa.select_bbva_ars_cashflows(categoria=tipo, cuentas=account)
                if cf_rows:
                    cf_df = pd.DataFrame(cf_rows, columns=["fecha", "usd_invested"])
                    cf_df["fecha"] = pd.to_datetime(cf_df["fecha"])
                    cf_series = cf_df.set_index("fecha")["usd_invested"].astype(float)
                    new_capital = cf_series.reindex(df.index, fill_value=0.0)
                else:
                    new_capital = pd.Series(0.0, index=df.index)
                denom = (df["value Portafolio"].shift(1) + new_capital).replace(0, float("nan"))
                df["daily_twr"] = (df["value Portafolio"] / denom - 1).fillna(0)
                # Anula saltos imposibles (dato faltante/gap de fuente). Umbral mayor al 30% de
                # BBVA.ARS porque Stock/Crypto son activos mas volatiles que un FCI
                df.loc[df["daily_twr"].abs() > 0.50, "daily_twr"] = 0.0
                df["CumPort"] = (1 + df["daily_twr"]).cumprod() - 1
                df[cum_index] = (1 + df["p_referencia"]).cumprod() - 1
                datos = df[["CumPort", "value", "costo_base", cum_index]].copy()
                datos[index_ref] = datos[cum_index]
                datos["++ Portafolio"] = datos["CumPort"]

        # obtiene DataFrame para un activo individual desde diaria_performance
        if tipo == "activo":
            sql, iy = Performa.select_diaria_performance(account=account, symbol=asset)
            if sql:
                pdatos = pd.DataFrame(sql, columns=iy)
                drop_cols = ["id", "account", "cantidad", "gyp_dia", "comisiones", "symbol"]
                pdatos.drop(columns=[c for c in drop_cols if c in pdatos.columns], inplace=True)
                pdatos["Date"] = pd.to_datetime(pdatos["Date"])
                pdatos.set_index("Date", inplace=True)

                first_date = str(pdatos.index.min().date())
                result = crea_dataframe_index(vehiculo=vehiculo, desde=first_date)
                if result is not None:
                    indice, _, _ = result
                    indice.index = pd.to_datetime(indice.index)
                    datos = pdatos.join(indice[[rtn_index, cum_index]], how="inner")
                    datos[index_ref] = datos[cum_index]
                    datos["retorno"] = datos["AdjClose"].pct_change()
                    datos["++ index"] = (1 + datos["retorno"]).cumprod()

        return datos

    except Exception as error:
        pass


# carga de datos diarios desde CSV e inserta en la tabla diaria_performance
def read_csv_insert_diaria(path=None, insert=None):

    Performa = IPerformance()
    with open(path, mode="r", newline="") as file:
        reader = csv.reader(file)
        ix = next(reader)

        bkey, diaria, ebook = None, [], enumerate(reader)
        eof_book, read = next(ebook, (None, None))

        while eof_book is not None:
            if bkey != read[ix.index("symbol")]:
                bkey = read[ix.index("symbol")]
                last, iy = Performa.select_diaria_performance(
                    accion="last", account=read[ix.index("account")], symbol=bkey
                )

                # asegura tenga last actualización diaria
                if last:
                    last_date = last[iy.index("Date")]
                    s_date = last_date.strftime("%Y-%m-%d")
                else:
                    # para el caso que no exista diaria, manipula s_date
                    date = datetime.strptime(read[ix.index("Date")], "%Y-%m-%d").date()
                    last_date = date - timedelta(days=1)
                    s_date = last_date.strftime("%Y-%m-%d")

            if read[ix.index("Date")] > s_date:
                values = {}
                for i, campo in enumerate(ix):
                    if campo != "symbol":
                        values.update({campo: read[ix.index(campo)]})

                diaria.append(read)
                if insert:
                    Performa.insert_diaria_performance(values=values, symbol=bkey)

            eof_book, read = next(ebook, (None, None))
    return diaria, ix


# explota booktrading para la construcción de la tabla diaria_performance
def detalle_book(account=None, vehiculo=None, book=None, ix=None, option="inicio"):

    def write_csv(gyp, fee):
        try:
            nonlocal ebook, idatos, row, eof_book, read, a_read, writer

            skey = a_read[ix.index("simbolo")]
            stock = float(a_read[ix.index("stock")])

            # controla factor de cambio en divisa
            factor = float(a_read[ix.index("factor_cambio")])

            basic = float(a_read[ix.index("basico")] / factor)
            close = float(row["Close"] / factor)

            value = close * stock
            div = row["Dividends"] / factor * stock if "Dividends" in row else 0

            GyP = gyp / factor
            fee = fee / factor

            value = value
            costo = basic * stock
            nr_gyp, perf = 0.0, 0.0

            # escribe porque hay stock o reportar gyp
            if (costo >= 0) or (GyP != 0):

                if costo > 0:
                    nr_gyp = value - costo
                    perf = nr_gyp / costo

                if (costo <= 0) and (GyP != 0):
                    costo = 0.0
                    stock = float(abs(a_read[ix.index("cantidad")]))
                    x_cost = basic * stock
                    perf = (GyP / x_cost) if x_cost > 0 else 0.0

                writer.writerow(
                    [
                        account,
                        eof_datos.date(),
                        skey,
                        close,
                        value,
                        stock,
                        costo,
                        perf,
                        GyP,
                        nr_gyp,
                        fee,
                        div,
                        factor,
                    ]
                )
                fechas_escritas.add(eof_datos.date())
                return True
        except Exception as error:
            print(f"write_csv({vehiculo})]: {error}")

    def acumula_igual_date():
        nonlocal ebook, idatos, row, eof_book, read, a_read

        gyp, basic, stock, fee = 0.0, 0.0, 0.0, 0.0
        while (
            (eof_datos is not None)
            and (eof_book is not None)
            and (read[ix.index("simbolo")] == bkey)
            and (eof_datos.date() == read[ix.index("fechahora")].date())
        ):
            gyp += float(read[ix.index("gprealizadas")])
            fee += float(read[ix.index("tarifacomision")])
            a_read = read
            eof_book, read = next(ebook, (None, None))
        #
        write_csv(gyp, fee)
        return a_read

    def escribir_fecha():
        nonlocal ebook, idatos, eof_datos, row, eof_book, read, a_read

        gyp, fee = 0.0, 0.0
        if a_read:
            write_csv(gyp, fee)

    def completa_diaria():
        nonlocal ebook, idatos, eof_datos, row, eof_book, read, a_read

        gyp, fee = 0.0, 0.0
        while eof_datos is not None:
            write_csv(gyp, fee)
            eof_datos, row = next(idatos, (None, None))

    def carry_forward():
        nonlocal eof_datos, row, a_read

        if not pendientes or not fechas_escritas:
            return

        escritas = 0
        Performa = IPerformance()
        for skey, s_reads in pendientes:
            last, iy = Performa.select_diaria_performance(accion="last", account=account, symbol=skey)
            if not last:
                continue

            f_last = last[iy.index("Date")]
            f_last = f_last.date() if hasattr(f_last, "date") else f_last
            close_last = last[iy.index("AdjClose")]
            if close_last is None or float(close_last) <= 0:
                continue

            # cada fecha toma la fila del libro vigente ese dia, con la ganancia y la comision de sus
            # movimientos, como acumula_igual_date. Con la ultima fila sola, una reconstruccion copiaba hacia
            # atras la cantidad y el costo del final (PBR, BACKLOG 116). Pasado el ultimo movimiento sigue
            # solo con posicion abierta, como completa_diaria
            f_ultimo = s_reads[-1][ix.index("fechahora")].date()
            for fecha in sorted(f for f in fechas_escritas if f > f_last):
                vigentes = [r for r in s_reads if r[ix.index("fechahora")].date() <= fecha]
                if not vigentes:
                    continue
                a_read = vigentes[-1]
                if fecha > f_ultimo and float(a_read[ix.index("stock")] or 0) <= 0:
                    break

                del_dia = [r for r in vigentes if r[ix.index("fechahora")].date() == fecha]
                gyp = sum(float(r[ix.index("gprealizadas")] or 0) for r in del_dia)
                fee = sum(float(r[ix.index("tarifacomision")] or 0) for r in del_dia)
                eof_datos = pd.Timestamp(fecha)
                row = {"Close": float(close_last) * float(a_read[ix.index("factor_cambio")]), "Dividends": 0.0}
                if write_csv(gyp, fee):
                    escritas += 1

        if escritas:
            _log_diaria_performa.warning(
                f"detalle_book({vehiculo}): carry_forward {escritas} filas sobre "
                f"{len(pendientes)} simbolos sin precio del dia"
            )

    try:
        eof_datos, a_read = [], []
        eof_book, read = [], []
        pendientes, fechas_escritas = list(), set()

        prefijo = "csv_datos_" if option == "inicio" else "csv_app_"
        path = define_FileCache(name=f"{prefijo}{vehiculo}.csv")

        with open(path, mode="w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(
                [
                    "account",
                    "Date",
                    "symbol",
                    "AdjClose",
                    "value",
                    "cantidad",
                    "costo_base",
                    "performa",
                    "gyp_dia",
                    "nr_gyp",
                    "comisiones",
                    "dividends",
                    "factor_cambio",
                ]
            )

            # procesa hasta el dia anterior. diaria_app ya recorta en la consulta; accion="cartera" (la
            # reconstruccion) trae el libro entero, y un movimiento del dia de la corrida abria fila de hoy
            hasta = datetime.now() - timedelta(days=1)
            f_hasta = hasta.date()
            book = [r for r in book if r[ix.index("fechahora")].date() <= f_hasta]

            ebook = enumerate(book)
            eof_book, read = next(ebook, (None, None))

            # por cada symbol itera sobre su historia desde f_hasta, siempre que datos no este vacio
            while eof_book is not None:

                # por cada symbol itera sobre su historia desde f_hasta, siempre que datos no este vacio
                activo, a_read, datos = None, [], pd.DataFrame()
                bkey = read[ix.index("simbolo")]
                f_desde = read[ix.index("fechahora")].date()
                sym_hasta = f_hasta

                # delisted sin fecha_deliste → saltar completo
                # delisted con fecha_deliste → procesar hasta esa fecha (aporta hasta cierre)
                if "delisted" in ix and read[ix.index("delisted")] == 1:
                    fd = read[ix.index("fecha_deliste")] if "fecha_deliste" in ix else None
                    if fd is not None:
                        sym_hasta = fd
                        # compra posterior al deliste → zero-row a partir de f_desde
                        if f_desde > sym_hasta:
                            last_read = read
                            while eof_book is not None and read[ix.index("simbolo")] == bkey:
                                last_read = read
                                eof_book, read = next(ebook, (None, None))
                            try:
                                stock_d = float(last_read[ix.index("stock")])
                                basico_d = float(last_read[ix.index("basico")]) / float(
                                    last_read[ix.index("factor_cambio")]
                                )
                                if stock_d > 0:
                                    costo_d = basico_d * stock_d
                                    writer.writerow(
                                        [
                                            account,
                                            f_desde,
                                            bkey,
                                            0.0,
                                            0.0,
                                            stock_d,
                                            costo_d,
                                            -1.0,
                                            0.0,
                                            -costo_d,
                                            0.0,
                                            0.0,
                                            1.0,
                                        ]
                                    )
                            except Exception:
                                pass
                            continue
                    else:
                        while eof_book is not None and read[ix.index("simbolo")] == bkey:
                            eof_book, read = next(ebook, (None, None))
                        continue

                divisa = read[ix.index("divisa")] if "divisa" in ix else "USD"
                categoria = read[ix.index("categoria")] if "categoria" in ix else "Stock"

                # cuarentena: símbolo con datos corruptos recurrentes — saltear hasta que expire (24h)
                _quarantine = read_json_tmp("cache_health").get("quarantine", {})
                _q_ts = _quarantine.get(bkey, 0)
                if _q_ts and (time.time() - _q_ts) < 86400:
                    reads_sym = []
                    while eof_book is not None and read[ix.index("simbolo")] == bkey:
                        reads_sym.append(read)
                        eof_book, read = next(ebook, (None, None))
                    pendientes.append((bkey, reads_sym))
                    continue

                # ventana colapsada: el ultimo movimiento del simbolo cae en el dia a cerrar o
                # despues, y yfinance trata 'hasta' como exclusivo — devuelve vacio, el simbolo no
                # aporta fila y la diaria del dia queda incompleta
                if f_desde >= sym_hasta:
                    sym_hasta = f_desde + timedelta(days=1)

                # cuando Stock hace Ticker para bajar los dividends
                if categoria == "Stock":
                    yf_ticket = convierte_ticket_stock(bkey, divisa)
                    activo, datos = get_yfinance(ticket=yf_ticket, vehiculo="Dividends", desde=f_desde, hasta=sym_hasta)

                elif categoria == "BBVA.ARS":
                    yf_ticket = convierte_ticket_stock(bkey, divisa)
                    activo, datos = get_yfinance(ticket=yf_ticket, vehiculo="BBVA.ARS", desde=f_desde, hasta=sym_hasta)

                elif categoria in ("Crypto", "BotCrypto"):
                    # para Binance klines se pasa ticker sin convertir (ya está en formato USDT)
                    activo, datos = get_yfinance(ticket=bkey, vehiculo="Crypto", desde=f_desde, hasta=sym_hasta)

                else:
                    yf_ticket = convierte_ticket_stock(bkey, divisa)
                    activo, datos = get_yfinance(ticket=yf_ticket, vehiculo="download", desde=f_desde, hasta=sym_hasta)

                if datos is None or datos.empty:
                    reads_sym = []
                    while eof_book is not None and read[ix.index("simbolo")] == bkey:
                        reads_sym.append(read)
                        eof_book, read = next(ebook, (None, None))
                    last_read = reads_sym[-1]

                    # sin datos y con posicion abierta: el carry_forward del final le escribe la
                    # fila con su ultimo precio conocido — Agente_PerformaValidator solo detecta el
                    # hueco y nunca lo repara, no escribe ninguna fila
                    try:
                        if float(last_read[ix.index("stock")]) > 0:
                            _log_diaria_performa.warning(
                                f"detalle_book({vehiculo}): {bkey} sin datos yfinance "
                                f"({f_desde} -> {sym_hasta}) — se arrastra el ultimo precio"
                            )
                    except Exception:
                        pass

                    # no delisted: el simbolo aporta su fila con el ultimo precio conocido
                    if sym_hasta == f_hasta:
                        pendientes.append((bkey, reads_sym))

                    # delisted con fecha_deliste pero sin datos yfinance → registrar pérdida total
                    if sym_hasta != f_hasta:
                        try:
                            stock_d = float(last_read[ix.index("stock")])
                            basico_d = float(last_read[ix.index("basico")]) / float(
                                last_read[ix.index("factor_cambio")]
                            )
                            if stock_d > 0:
                                costo_d = basico_d * stock_d
                                writer.writerow(
                                    [
                                        account,
                                        sym_hasta,
                                        bkey,
                                        0.0,
                                        0.0,
                                        stock_d,
                                        costo_d,
                                        -1.0,
                                        0.0,
                                        -costo_d,
                                        0.0,
                                        0.0,
                                        1.0,
                                    ]
                                )
                        except Exception:
                            pass
                else:

                    # en caso hay datos yfinance
                    idatos = datos.iterrows()
                    eof_datos, row = next(idatos, (None, None))
                    while (eof_datos is not None) and (eof_book is not None) and (read[ix.index("simbolo")] == bkey):

                        if eof_datos.date() == read[ix.index("fechahora")].date():
                            a_read = acumula_igual_date()
                            eof_datos, row = next(idatos, (None, None))
                        else:
                            if eof_datos.date() < read[ix.index("fechahora")].date():
                                escribir_fecha()
                                eof_datos, row = next(idatos, (None, None))
                            else:
                                a_read = read
                                eof_book, read = next(ebook, (None, None))

                    # por fin simbolo completar diaria para el bkey anterior, si stock > 0
                    if (a_read[ix.index("simbolo")] == bkey) and (a_read[ix.index("stock")] > 0):
                        completa_diaria()

            carry_forward()

        return path
    except Exception as error:
        print("detalle_book({})]: {}".format(vehiculo, error))


# inserta en performa_inversiones desempeño del índice y los activos de la cartera
def actualiza_performa_inversion(account=None, vehiculo=None):

    def inserta_index_performa(dataframe=None, index=None, performa=None, insert=True):
        for date, rows in dataframe.iterrows():
            values = dict()
            values.update({"idcuenta": account})
            values.update({"vehiculo": vehiculo})
            values.update({"fechaclose": date})
            values.update({"referencia": index})
            values.update({"p_referencia": rows[performa]})
            values.update({"p_vehiculo": rows["retorno"]})
            values.update({"gyp_dia": rows["gyp_dia"]})
            values.update({"nr_gyp": rows["nr_gyp"]})
            values.update({"value": rows["value"]})
            values.update({"costo_base": rows["costo_base"]})
            values.update({"dividends": rows["dividends"]})

            if insert:
                Performa.insert_performa_inversion(values)

    try:
        Performa = IPerformance()
        last_update, ix = Performa.select_performa_inversion(account=account, vehiculo=vehiculo, accion="last")
        if last_update:

            # obtiene a partir last fecha de performa, registros diarias pendientes
            f_desde = last_update[ix.index("fechaclose")]
            f_inicio = f_desde - timedelta(days=1)
            diaria, iy = Performa.select_diaria_performance(account=account, date=f_inicio, accion="desde")

            datos = pd.DataFrame(diaria, columns=iy)

            columns_to_clean = [
                "AdjClose",
                "value",
                "gyp_dia",
                "nr_gyp",
                "costo_base",
                "dividends",
            ]
            datos[columns_to_clean] = datos[columns_to_clean].apply(pd.to_numeric, errors="coerce").fillna(0)
            datos["Date"] = pd.to_datetime(datos["Date"])

            # Calcular valor del portafolio por día
            datos["value Portafolio"] = datos["value"] + datos["dividends"] + datos["gyp_dia"]

            # agrupa y suma
            columnas = [
                "value",
                "nr_gyp",
                "gyp_dia",
                "costo_base",
                "dividends",
                "value Portafolio",
            ]
            pdatos = datos.groupby("Date")[columnas].sum()
            pdatos.index = pdatos.index.date

            # excluir días donde costo_base es residual (<$1) — evita ratio infinito por posición cerrada
            pdatos = pdatos[pdatos["costo_base"] >= 1.0]

            # Normalizar para crear índice
            pdatos["performa"] = pdatos["value Portafolio"] / pdatos["costo_base"]

            # inserta tabla performance
            if not pdatos.empty:

                # calcula performance de procesamiento de la diaria
                pdatos["retorno"] = pdatos["performa"].pct_change()
                pdatos["CumPort"] = (1 + pdatos["retorno"]).cumprod() - 1

                # busca desempeño del índice asociado al vehículo, medido entre las fechas de la diaria
                df_indice, index_ref, rtn_index = crea_dataframe_index(
                    vehiculo=vehiculo, desde=f_inicio - timedelta(days=7)
                )
                pdatos[rtn_index] = _retorno_indice_en_fechas(df_indice, rtn_index, pdatos.index).values
                df_previo = pdatos.dropna(subset=[rtn_index])

                # deja en df_update las filas Date > f_desde
                f_limite = f_desde.date() if hasattr(f_desde, "date") else f_desde
                df_update = df_previo[df_previo.index > f_limite]

                # saltar fechas con cobertura de símbolos < 80% vs día anterior (diaria incompleta)
                n_simbolos = datos.groupby("Date")["symbol"].nunique()
                n_simbolos.index = pd.to_datetime(n_simbolos.index).date
                n_ayer = n_simbolos.shift(1)
                fechas_incompletas = set(n_simbolos[(n_simbolos < n_ayer * 0.8)].index)
                if fechas_incompletas:
                    omitidas = df_update.index.isin(fechas_incompletas)
                    print(
                        f"[actualiza_performa_inversion] fechas omitidas por cobertura < 80%: "
                        f"{sorted(fechas_incompletas)}"
                    )
                    df_update = df_update[~omitidas]

                inserta_index_performa(
                    dataframe=df_update,
                    index=index_ref,
                    performa=rtn_index,
                    insert=True,
                )

    except Exception as error:
        print("[actualiza_performa_inversion({})]: {}".format(vehiculo, error))


# Modulo para crear performance del indice asociado al vehiculo
def crea_dataframe_index(vehiculo=None, desde=None):
    try:
        from Modulos_Utilitarios import convierte_ticket_crypto
        hoy = (datetime.now() - timedelta(days=1)).date()
        symbol, rtn_index, cum_index, index_ref = vehiculo_parm(vehiculo=vehiculo)

        indice = pd.DataFrame()
        # Convertir símbolo crypto a formato Yahoo (BTCUSDT → BTC-USD)
        if vehiculo in ("Crypto", "token", "BotCrypto"):
            symbol = convierte_ticket_crypto(symbol)
        activo, datos = get_yfinance(ticket=symbol, vehiculo="download", desde=desde, hasta=hoy)

        if datos is None or datos.empty or "Close" not in datos.columns:
            return None

        # asegura tomar solo la primera columna si hay varias
        if isinstance(datos["Close"], pd.DataFrame):
            datos["Close"] = datos["Close"].iloc[:, 0]

        # elimina zona horaria, convierte a date object para consistencia con crea_dataframe_diaria
        datos.reset_index(inplace=True)

        datos["Date"] = pd.to_datetime(datos["Date"])
        if datos["Date"].dt.tz is not None:
            datos["Date"] = datos["Date"].dt.tz_convert(None)
        datos["Date"] = datos["Date"].dt.date
        datos.set_index("Date", inplace=True)

        # calcula la variación porcentual entre dos precios sucesivos
        indice[rtn_index] = datos["Close"].pct_change()
        indice[cum_index] = (1 + indice[rtn_index]).cumprod() - 1

        return indice, index_ref, rtn_index
    except Exception as error:
        _log_diaria_performa.error(f"crea_dataframe_index({vehiculo}): {error}")


# retorno del índice entre cada fecha de la diaria y la anterior. El movimiento de un día con cotización y sin diaria
# (feriado local en FCI) entra en la fila siguiente en vez de perderse; un día de diaria sin cotización vale 0. Una
# fecha posterior a la última cotización queda NaN: el índice todavía no llegó y el escritor la reintenta
def _retorno_indice_en_fechas(indice, rtn_index, fechas):
    fechas = pd.to_datetime(fechas)
    serie = indice[rtn_index].copy()
    serie.index = pd.to_datetime(serie.index)
    nivel = (1 + serie.fillna(0)).cumprod()
    nivel = nivel.reindex(nivel.index.union(fechas)).ffill().reindex(fechas)
    nivel = nivel.where(nivel.index <= serie.index.max())
    return nivel / nivel.shift(1) - 1


# modulo para crear dataframe de tabla
def crea_dataframe_diaria(diaria=None, ix=None):
    try:
        datos = pd.DataFrame(diaria, columns=ix)

        columns_to_clean = [
            "AdjClose",
            "value",
            "gyp_dia",
            "nr_gyp",
            "costo_base",
            "dividends",
        ]
        datos[columns_to_clean] = datos[columns_to_clean].apply(pd.to_numeric, errors="coerce").fillna(0)

        # estandariza formato Date y lo define como index
        datos["Date"] = pd.to_datetime(datos["Date"])
        datos["Date"] = datos["Date"].dt.date
        datos.set_index("Date", inplace=True)

        # Calcular valor del portafolio por día
        datos["value Portafolio"] = datos["value"] + datos["dividends"] + datos["gyp_dia"]

        # agrupa y suma
        columnas = [
            "value",
            "nr_gyp",
            "gyp_dia",
            "costo_base",
            "dividends",
            "value Portafolio",
        ]
        pdatos = datos.groupby("Date")[columnas].sum()

        # excluir días donde costo_base es residual — evita ratio infinito por posición cerrada
        pdatos = pdatos[pdatos["costo_base"] >= 1.0]

        pdatos["performa"] = pdatos["value Portafolio"] / pdatos["costo_base"]

        return pdatos
    except Exception as error:
        _log_diaria_performa.error(f"crea_dataframe_diaria(): {error}")
        return pd.DataFrame()


# módulo para crear performance del vehiculo a partir de la diaria
def crea_dataframe_performa_Index(account=None, vehiculo=None, display=True, diaria=None, iy=None):
    try:
        # define index a partir 1er dia de la diaria; la semana previa da el nivel del índice en ese día aunque no
        # haya cotizado, para medir el retorno de la fila siguiente. Es el mínimo: el select "desde" no ordena y el
        # CSV de Batch_reproceso viene por símbolo, con la fecha en texto
        f_desde = min(pd.to_datetime([fila[iy.index("Date")] for fila in diaria])).date()
        result = crea_dataframe_index(vehiculo=vehiculo, desde=f_desde - timedelta(days=7))
        indice = None
        index_ref, rtn_index = None, None
        if result is not None:
            indice, index_ref, rtn_index = result

        # evalua calculo del retorno
        pdatos = crea_dataframe_diaria(diaria=diaria, ix=iy)

        if not pdatos.empty:
            pdatos["retorno"] = pdatos["performa"].pct_change()
            pdatos["CumPort"] = (1 + pdatos["retorno"]).cumprod() - 1

            if indice is not None:
                # pdatos es la tabla maestra; el índice se mide entre sus fechas
                pdatos.index = pd.to_datetime(pdatos.index)
                _, _, cum_index, _ = vehiculo_parm(vehiculo=vehiculo)
                c_pdatos = pdatos.fillna(0)
                c_pdatos[rtn_index] = _retorno_indice_en_fechas(indice, rtn_index, pdatos.index)
                c_pdatos[cum_index] = (1 + c_pdatos[rtn_index]).cumprod() - 1
            else:
                # sin índice externo disponible — no crear columna de índice (evita p_referencia=0 ficticio)
                c_pdatos = pdatos.copy()

        if display:
            hoy = datetime.now().date()
            print("=" * 100)
            print(" - Procesado desde: {} hasta {}".format(f_desde, hoy))
            print(" ")
            print(" - Indice referencia: {}, Registros {}".format(index_ref, indice.shape[0]))
            print(
                " - Inicio insert.performance()::",
                account,
                "Registros Booktrading de",
                vehiculo,
            )
            print(" - Registros diaria=", len(diaria))
            print("=" * 100)

            print(
                "===================================================================================================="
            )
            print("dataframe=pdatos, base=", account)
            print(
                "===================================================================================================="
            )
            print(
                pdatos[
                    [
                        "value",
                        "nr_gyp",
                        "gyp_dia",
                        "costo_base",
                        "dividends",
                        "value Portafolio",
                    ]
                ]
            )

        return c_pdatos

    except (Exception, ValueError, EncodingWarning) as e:
        _log_diaria_performa.error(f"crea_dataframe_performa_Index({vehiculo}): {e}")


def calcular_tir(account=None, vehiculo=None):
    """
    Calcula TIR anualizada en USD desde performa_inversion.
    Flujos: Δcosto_base por fecha (negativo = aporte, positivo = retiro).
    Flujo terminal: value del último día (liquidación hipotética hoy).
    Cuando account=None agrupa por fecha para consolidar múltiples cuentas.
    Retorna tasa anualizada (ej: 0.183 = 18.3%) o None si no hay datos suficientes.
    """
    try:
        Performa = IPerformance()
        sql, iy = Performa.select_performa_inversion(account=account, vehiculo=vehiculo)
        if not sql or len(sql) < 2:
            return None

        df = pd.DataFrame(sql, columns=iy)
        df["fechaclose"] = pd.to_datetime(df["fechaclose"])
        df["costo_base"] = pd.to_numeric(df["costo_base"], errors="coerce").fillna(0)
        df["value"] = pd.to_numeric(df["value"], errors="coerce").fillna(0)

        # consolidar múltiples cuentas sumando por fecha
        df = df.groupby("fechaclose")[["costo_base", "value"]].sum().reset_index()
        df.sort_values("fechaclose", inplace=True)
        df.reset_index(drop=True, inplace=True)

        # Flujos: solo días con movimiento de costo_base + día terminal
        flujos, fechas = [], []
        cb_prev = 0.0
        for _, row in df.iterrows():
            delta = float(row["costo_base"]) - cb_prev
            if abs(delta) > 0.01:
                flujos.append(-delta)
                fechas.append(row["fechaclose"])
            cb_prev = float(row["costo_base"])

        if not flujos:
            return None

        # Flujo terminal: valor de mercado del último día
        last_date = df.iloc[-1]["fechaclose"]
        last_value = float(df.iloc[-1]["value"])
        if fechas and fechas[-1] == last_date:
            flujos[-1] += last_value
        else:
            flujos.append(last_value)
            fechas.append(last_date)

        if len(flujos) < 2 or last_value <= 0:
            return None

        # XIRR: tasa anual que hace VPN = 0 con fechas irregulares
        t0 = fechas[0]

        def xnpv(rate):
            return sum(cf / (1 + rate) ** ((d - t0).days / 365.0)
                       for cf, d in zip(flujos, fechas))

        tir_anual = brentq(xnpv, -0.99, 100.0, maxiter=500)
        return tir_anual

    except Exception as e:
        print(f"calcular_tir({vehiculo}): {e}")
        return None


# primer día reciente en que la performa guardada no coincide con la diaria: se escribió con un día incompleto y la
# diaria se completó después (BACKLOG 115). Por construcción costo_base es la suma de la diaria de esa fecha. Solo
# mira los últimos _DIAS_REVISION_PERFORMA días: las diferencias más viejas no se reconstruyen
def _primer_dia_desalineado(Performa, account, vehiculo, df_performa):
    guardada, ix = Performa.select_performa_inversion(account=account, vehiculo=vehiculo)
    if not guardada:
        return None
    desde = datetime.now().date() - timedelta(days=_DIAS_REVISION_PERFORMA)
    calculada = {(d.date() if hasattr(d, "date") else d): float(c) for d, c in df_performa["costo_base"].items()}
    for fila in guardada:
        fecha = fila[ix.index("fechaclose")]
        if fecha < desde or fecha not in calculada:
            continue
        guardado = float(fila[ix.index("costo_base")] or 0)
        if abs(guardado - calculada[fecha]) > 0.01 * max(abs(calculada[fecha]), 1.0):
            return fecha
    return None


# orquesta la construcción del performance a partir de la diaria
def proceso_update_performance(account=None, vehiculo=None):
    try:
        Performa = IPerformance()
        last_update, ix = Performa.select_performa_inversion(account=account, vehiculo=vehiculo, accion="last")

        if last_update:
            hasta = last_update[ix.index("fechaclose")]
            desde = hasta - timedelta(days=60)
            diaria, iy = Performa.select_diaria_performance(account=account, date=desde, accion="desde")
        else:
            # primera vez: performa_inversion vacía — carga desde el inicio de diaria_performance
            hasta = None
            diaria, iy = Performa.select_diaria_performance(account=account)

        if diaria:
            df_performa = crea_dataframe_performa_Index(
                account=account,
                vehiculo=vehiculo,
                display=False,
                diaria=diaria,
                iy=iy,
            )

            if df_performa is None:
                _log_diaria_performa.error(
                    f"proceso_update_performance({account}, {vehiculo}): no se armó la performa, no se escribe nada"
                )
                return

            symbol, rtn_index, cum_index, index_ref = vehiculo_parm(vehiculo=vehiculo)

            # la performa vieja se borra y el loop la reescribe desde ese día. Sin el índice de referencia no se
            # borra: el loop saltaría todas las fechas. Sin borrado no se retrocede: performa_inversion no tiene
            # clave única por fecha y el insert duplicaría
            if hasta is not None and rtn_index in df_performa.columns:
                desalineado = _primer_dia_desalineado(Performa, account, vehiculo, df_performa)
                if desalineado:
                    borradas = Performa.purgar_desde(account, vehiculo, desalineado, diaria=False)["performa"]
                    if borradas:
                        hasta = desalineado - timedelta(days=1)
                    _log_diaria_performa.warning(
                        f"proceso_update_performance({vehiculo}): costo_base de la performa distinto de la diaria "
                        f"desde {desalineado}; {borradas} fila(s) borradas para reescribir"
                    )

            saltadas = []
            for date, rows in df_performa.iterrows():
                date_val = date.date() if hasattr(date, "date") else date
                if hasta is None or date_val > hasta:
                    if not (rtn_index and rtn_index in rows.index) or pd.isna(rows.get(rtn_index)):
                        saltadas.append(date_val)
                        continue
                    p_ref = float(rows[rtn_index])
                    values = {
                        "idcuenta": account,
                        "vehiculo": vehiculo,
                        "fechaclose": date_val,
                        "referencia": index_ref,
                        "p_referencia": p_ref,
                        "p_vehiculo": float(rows["retorno"]),
                        "gyp_dia": float(rows["gyp_dia"]),
                        "nr_gyp": float(rows["nr_gyp"]),
                        "value": float(rows["value"]),
                        "costo_base": float(rows["costo_base"]),
                        "dividends": float(rows["dividends"]),
                    }
                    Performa.insert_performa_inversion(values)

            if saltadas:
                _log_diaria_performa.warning(
                    f"proceso_update_performance({account}, {vehiculo}): {len(saltadas)} fila(s) "
                    f"saltadas por falta de índice '{rtn_index}' — fechas: {min(saltadas)} a {max(saltadas)}"
                )
    except Exception as e:
        _log_diaria_performa.error(f"proceso_update_performance({vehiculo}): error: {e}")
