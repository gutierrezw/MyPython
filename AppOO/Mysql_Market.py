from Modulos_Mysql import BDsystem
from Modulos_python import datetime, time, timedelta, connect, logging
from Modulos_Utilitarios import is_none


_logger = logging.getLogger("Mysql")


# Columnas de `market` que la foto semanal copia tal cual: `market` las pisa en cada corrida y la foto es su única
# historia. Lo que se puede volver a bajar de Yahoo (precio, volumen, dividendos) no entra.
_COLS_HISTORIA_EMPRESA = (
    "inst_ownership_pct", "fh_buy_ratio", "fh_sell_ratio", "fh_total_value", "new_entrants", "full_exits",
    "fh_call_shares", "fh_put_shares", "delta_call_shares", "delta_put_shares",
    "insider_ownership_pct", "inst_top_holder", "inst_top_holder_shares", "sharesOutstanding",
    "analyst_rec", "analyst_mean", "analyst_count", "targetHighPrice", "targetLowPrice",
    "grossMargins", "ebitdaMargins", "categoriaActivo",
)


class MarketScreen(BDsystem):  # -------------------------------------------------------------------------------------
    """
    clase para manejar operaciones: select, insert y update sobre tabla Market."""

    def __init__(self):
        self.display = False

    def _conectar(self, tabla=None):
        conn = BDsystem.connect_dbase(tabla, display=self.display)
        return conn

    def select(self, account=None, tipo=None, symbol=None, country=None, sector=None, name=None):
        """@param account: id de cuenta inversionista, o lista de ids cuando la pantalla muestra
                          el universo de varias cuentas a la vez (Screener: Stock + Crypto)
        @param tipo: tipo de inversion: Dividends y crecimiento
        @param symbol: activo a consultar
        @param country: pais a consultar
        @param sector: sector productivo a consultar
        @param name: busca por shortname y entrega lista
        @return: de activos con alto rendimiento y/o mejor momento e inversión."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        qry, sql, ix = " ", [], []
        accs = account if isinstance(account, (list, tuple, set)) else [account]
        acc_in = ",".join("'{}'".format(a) for a in accs)
        try:

            if not is_none(symbol) and is_none(name):
                qry = """SELECT * FROM market WHERE account IN (%s) AND symbol = '%s';"""
                cursor.execute(qry % (acc_in, symbol))
                sql = cursor.fetchall()

            if not is_none(symbol) and not is_none(name):

                qry = """SELECT * FROM market WHERE account IN (%s) AND shortname LIKE '%s' OR symbol = '%s';"""
                key = name + "%"
                cursor.execute(qry % (acc_in, key.upper(), symbol.upper()))
                sql = cursor.fetchall()

            if is_none(symbol) and is_none(name) and is_none(country) and is_none(sector):
                qry = """SELECT  * FROM market WHERE account IN (%s) AND tipo = '%s';"""
                cursor.execute(qry % (acc_in, tipo))
                sql = cursor.fetchall()

            if is_none(symbol) and is_none(name) and not is_none(country) and is_none(sector):
                qry = """SELECT  * FROM market WHERE account IN (%s) AND country = '%s';"""
                cursor.execute(qry % (acc_in, country))
                sql = cursor.fetchall()

            if is_none(symbol) and is_none(name) and is_none(country) and not is_none(sector):
                qry = """SELECT  * FROM market WHERE account IN (%s) AND sector = '%s';"""
                cursor.execute(qry % (acc_in, sector))
                sql = cursor.fetchall()

            if is_none(symbol) and is_none(name) and not is_none(country) and not is_none(sector):
                qry = """SELECT  * FROM market WHERE account IN (%s) AND country = '%s' AND sector = '%s';"""
                cursor.execute(qry % (acc_in, country, sector))
                sql = cursor.fetchall()

            ix = [columna[0] for columna in cursor.description]
            return sql, ix
        except (Exception, EncodingWarning, connect.Error) as error:
            _logger.error("select(): {}".format(error))
            return [], []

    def select_all(self, account):
        """Retorna todas las filas de market para la cuenta sin filtro de tipo."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT * FROM market WHERE account = %s", (account,))
            sql = cursor.fetchall()
            ix = [c[0] for c in cursor.description]
            return sql, ix
        except (Exception, connect.Error) as e:
            print(f"[MarketScreen.select_all]: {e}")
            return [], []

    def load_booktrading_symbols(self, account: str) -> set:
        """Retorna set de símbolos con historial en booktrading para la cuenta (ex-cartera)."""
        conn = self._conectar(tabla="select.booktrading")
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT DISTINCT simbolo FROM booktrading WHERE cuenta = %s AND delisted = 0",
                (account,),
            )
            return {row[0] for row in cursor.fetchall()}
        except (Exception, connect.Error) as e:
            _logger.error(f"load_booktrading_symbols: {e}")
            return set()
        finally:
            conn.close()

    def insert(self, upd=None, val=None, symbol=None, account=None):
        """
        @param upd:  list() de campos para insertar en market
        @param val:  list() de valores que acompañan a upd
        @param symbol: symbol o ticket que se inserta en market
        @param account: cuenta de la fila. Sin account la fila es invisible para load_symbols()
                        y select(), y el Screener inserta un duplicado (caso FIRY, 2026-11-07)
        @return:  Agrega fila a partir de symbol y campos pasados como parameter
        """
        # Guard: rechazar preferreds/warrants (no tienen data suficiente)
        if symbol and ("-" in symbol or "^" in symbol):
            _logger.warning(f"MarketScreen.insert(): preferencial/warrant rechazado: {symbol}")
            return

        try:
            conn = self._conectar(tabla="insert.market")
            cursor = conn.cursor()
            listvalues = []
            cursor.execute("SELECT MAX(id) FROM market")
            row = cursor.fetchone()
            listvalues.append(row[0] + 1 if not is_none(row[0]) else 0)

            qry = "INSERT INTO market (id, "

            for i, value in enumerate(val):
                if upd[i] in ("sector", "country"):
                    if value == "None":
                        listvalues.append("SV")
                    else:
                        listvalues.append(value)
                else:
                    listvalues.append(value)
                qry = qry + upd[i] + ", "

            # Agregar categoriaActivo con valor por defecto 'N' si no está en los parámetros
            if "categoriaActivo" not in upd:
                listvalues.append("N")
                qry = qry + "categoriaActivo, "

            if account and "account" not in upd:
                listvalues.append(account)
                qry = qry + "account, "

            listvalues.append(datetime.now())
            listvalues.append(symbol)
            valuesins = tuple(listvalues)
            # Usar parametrización segura sin comillas - el driver maneja NULL correctamente
            qry += "timestamp, symbol) VALUES ({});".format(", ".join("%s" for _ in range(len(valuesins))))
            cursor.execute(qry, valuesins)  # Parametrización segura
            conn.commit()
        except (Exception, EncodingWarning, connect.Error) as error:
            _logger.error("insert(): {}".format(error))

    def sync_market_to_inversion(self, account: str) -> int:
        """Propaga market.sector y market.categoriaActivo → inversion, para los Stock en cartera.

        market es la fuente de verdad de Stock: pisa el valor de inversion salvo que venga vacío.
        """
        try:
            conn = self._conectar(tabla="update.market")
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE inversion i "
                "JOIN market m ON m.symbol = i.ticket AND m.account = %s "
                "SET i.sector = IFNULL(NULLIF(m.sector, ''), i.sector), "
                "    i.categoriaActivo = IFNULL(NULLIF(m.categoriaActivo, ''), i.categoriaActivo) "
                "WHERE i.tipoinv = 'Stock'",
                (account,),
            )
            conn.commit()
            return cursor.rowcount
        except (Exception, connect.Error) as error:
            _logger.error(f"sync_market_to_inversion(): {error}")
            return 0
        finally:
            cursor.close()
            conn.close()

    def update(self, upd=None, val=None, symbol=None, account=None):
        """
        @param upd:     list() de campos para actualizar en market
        @param val:     list() de valores que acompañan a upd
        @param symbol:  symbol que se actualiza en market
        @param account: filtra por account si se provee
        @return:  True si se afectó al menos una fila, False si la fila no existe, None si
                  falló la BD. None no es False: un error leído como "no existe" produce un
                  insert duplicado (caso FIRY, 2026-11-07)
        """
        try:
            conn = self._conectar(tabla="update.market")
            cursor = conn.cursor()
            listvalues = []
            qry = "UPDATE market SET "

            for i, value in enumerate(val):
                if upd[i] in ("sector", "country"):
                    listvalues.append("SV" if value == "None" else value)
                else:
                    listvalues.append(value)
                qry = qry + upd[i] + "=%s,"

            listvalues.append(datetime.now())
            listvalues.append(symbol)
            qry += "timestamp=%s WHERE symbol=%s"
            if account:
                qry += " AND account=%s"
                listvalues.append(account)
            qry += ";"
            cursor.execute(qry, tuple(listvalues))
            conn.commit()
            return cursor.rowcount > 0
        except (Exception, EncodingWarning, connect.Error) as error:
            _logger.error("update(): {}".format(error))
            return None

    def load_symbols(self, account):
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT symbol, categoriaActivo FROM market WHERE account = %s", (account,))
            return {row[0]: row[1] for row in cursor.fetchall()}
        except (Exception, connect.Error) as error:
            print("[Mysql::load_symbols()]: {}".format(error))
            return {}

    def delete(self, symbol, account):
        """Elimina un símbolo de fund_holdings y luego de market."""
        try:
            conn = self._conectar(tabla="delete.market")
            cursor = conn.cursor()
            cursor.execute("DELETE FROM fund_holdings WHERE symbol = %s", (symbol,))
            cursor.execute("DELETE FROM market WHERE symbol = %s AND account = %s", (symbol, account))
            conn.commit()
            cursor.close()
            conn.close()
        except (Exception, connect.Error) as error:
            print(f"[Mysql::delete_market({symbol})]: {error}")

    def rename_symbol(self, old_symbol: str, new_symbol: str, account: str) -> dict:
        """Renombra un ticker en todas las tablas que lo referencian.

        Tablas actualizadas: market, booktrading (simbolo), oportunidadesbuysell,
        order_trader, trazaplan, youtube_candidatos, ia_trace (simbolo).
        Devuelve dict {tabla: filas_afectadas} para log.
        """
        conn = self._conectar(tabla="rename.market")
        cursor = conn.cursor()
        result = {}
        ops = [
            ("market",               "UPDATE market SET symbol=%s WHERE symbol=%s AND account=%s",        (new_symbol, old_symbol, account)),
            ("booktrading",          "UPDATE booktrading SET simbolo=%s WHERE simbolo=%s AND cuenta=%s",  (new_symbol, old_symbol, account)),
            ("oportunidadesbuysell", "UPDATE oportunidadesbuysell SET symbol=%s WHERE symbol=%s",        (new_symbol, old_symbol)),
            ("order_trader",         "UPDATE order_trader SET symbol=%s WHERE symbol=%s AND account=%s", (new_symbol, old_symbol, account)),
            ("trazaplan",            "UPDATE trazaplan SET symbol=%s WHERE symbol=%s AND idcuenta=%s",    (new_symbol, old_symbol, account)),
            ("youtube_candidatos",   "UPDATE youtube_candidatos SET symbol=%s WHERE symbol=%s",           (new_symbol, old_symbol)),
            ("ia_trace",             "UPDATE ia_trace SET simbolo=%s WHERE simbolo=%s",                   (new_symbol, old_symbol)),
        ]
        try:
            for tabla, sql, params in ops:
                cursor.execute(sql, params)
                result[tabla] = cursor.rowcount
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"rename_symbol({old_symbol}→{new_symbol}): {error}")
        finally:
            cursor.close()
            conn.close()
        return result

    def load_cartera_symbols(self, account) -> list:
        """Retorna lista de dicts {symbol, shortName, lastPrice, categoriaActivo} para activos encartera='Y'."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT symbol, shortName, lastPrice, categoriaActivo "
                "FROM market WHERE account = %s AND encartera = 'Y' "
                "ORDER BY symbol",
                (account,),
            )
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            _logger.error(f"load_cartera_symbols({account}): {error}")
            return []
        finally:
            conn.close()

    def load_cartera_inst(self, account, categoria=None, orden=None, encartera="Y") -> list:
        """Retorna lista de dicts con campos institucionales para activos en cartera (encartera='Y').
        @param account: id de cuenta, o lista de ids cuando el llamador abarca varias cuentas
        @param categoria: categoriaActivo exacta a traer; sin ella se excluyen los ETF ('X')
        @param orden: columna de orden; por defecto inst_score DESC, que en cripto es NULL
        @param encartera: 'N' trae la ex-cartera con los mismos campos
        """
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        accs = account if isinstance(account, (list, tuple, set)) else [account]
        acc_in = ",".join("'{}'".format(a) for a in accs)
        filtro = "categoriaActivo = '{}'".format(categoria) if categoria else "categoriaActivo != 'X'"
        try:
            cursor.execute(
                "SELECT symbol, shortName, lastPrice, inst_ownership_pct, inst_score, "
                "fh_count, fh_total_value, fh_buy_ratio, fh_sell_ratio, "
                "fh_call_shares, fh_put_shares, new_entrants, full_exits, "
                "delta_call_shares, delta_put_shares, "
                "analyst_rec, analyst_mean, analyst_count, categoriaActivo, "
                "floatShares, sharesOutstanding, volume, insider_ownership_pct, website, "
                "marketCap, averageVolume, fiftyTwoWeekHigh, fiftyTwoWeekLow, consenso_tag, consenso_suma "
                "FROM market WHERE account IN ({}) AND encartera = '{}' AND {} "
                "ORDER BY {}".format(acc_in, encartera, filtro, orden or "inst_score DESC")
            )
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            _logger.error(f"load_cartera_inst({account}): {error}")
            return []
        finally:
            conn.close()

    def set_reingreso(self, account, symbol, motivo=None):
        """Pone o quita la marca de no reingreso (plan-valoracion § 5b). La pone siempre una persona.
        @param symbol: un simbolo o una lista de simbolos
        @param motivo: con motivo se marca, y solo a una ex-cartera (encartera 'N'); sin motivo se quita la marca
        @return: filas cambiadas; None si fallo la BD
        """
        syms = [symbol] if isinstance(symbol, str) else list(symbol)
        if not syms:
            return 0
        marcas = ",".join(["%s"] * len(syms))
        if motivo:
            sql = (
                "UPDATE market SET reingreso = 'N', reingreso_motivo = %s, reingreso_update = %s "
                "WHERE account = %s AND symbol IN ({}) AND encartera = 'N'".format(marcas)
            )
            params = [motivo[:120], datetime.now(), account] + syms
        else:
            sql = (
                "UPDATE market SET reingreso = NULL, reingreso_motivo = NULL, reingreso_update = %s "
                "WHERE account = %s AND symbol IN ({}) AND reingreso IS NOT NULL".format(marcas)
            )
            params = [datetime.now(), account] + syms
        conn = self._conectar(tabla="update.market")
        try:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            conn.commit()
            return cursor.rowcount
        except (Exception, connect.Error) as error:
            _logger.error(f"set_reingreso({account}, {symbol}): {error}")
            return None
        finally:
            conn.close()

    def baja_excartera_sin_operaciones(self, account):
        """Baja a NULL la marca de ex-cartera (encartera 'N') de los simbolos sin operaciones en booktrading. Cuando un
        ticker cambia, rename_symbol lleva las operaciones al nuevo y el simbolo viejo, que otra empresa puede tomar,
        queda 'N' sin historia (caso GOLD, BACKLOG 113).
        @return: simbolos bajados; None si fallo la BD
        """
        conn = self._conectar(tabla="update.market")
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT m.symbol FROM market m WHERE m.account = %s AND m.encartera = 'N' AND NOT EXISTS "
                "(SELECT 1 FROM booktrading b WHERE b.simbolo = m.symbol AND b.cuenta = m.account)",
                (account,),
            )
            syms = [fila[0] for fila in cursor.fetchall()]
            if syms:
                marcas = ",".join(["%s"] * len(syms))
                cursor.execute(
                    "UPDATE market SET encartera = NULL "
                    "WHERE account = %s AND encartera = 'N' AND symbol IN ({})".format(marcas),
                    [account] + syms,
                )
                conn.commit()
            return syms
        except (Exception, connect.Error) as error:
            _logger.error(f"baja_excartera_sin_operaciones({account}): {error}")
            return None
        finally:
            conn.close()

    def mark_booktrading_delisted(self, symbol, account, fecha_deliste=None) -> int:
        """Marca delisted=1 en todos los registros de booktrading para symbol+account.
        fecha_deliste: date en que dejó de cotizar; detalle_book procesa hasta esa fecha.
        """
        try:
            conn = self._conectar(tabla="update.booktrading")
            cursor = conn.cursor()
            if fecha_deliste is not None:
                cursor.execute(
                    "UPDATE booktrading SET delisted = 1, fecha_deliste = %s, updateStamp = %s "
                    "WHERE simbolo = %s AND cuenta = %s",
                    (fecha_deliste, datetime.now(), symbol, account),
                )
            else:
                cursor.execute(
                    "UPDATE booktrading SET delisted = 1, updateStamp = %s " "WHERE simbolo = %s AND cuenta = %s",
                    (datetime.now(), symbol, account),
                )
            conn.commit()
            affected = cursor.rowcount
            cursor.close()
            conn.close()
            return affected
        except (Exception, connect.Error) as error:
            _logger.error(f"mark_booktrading_delisted({symbol}): {error}")
            return 0

    def load_symbols_needing_fundamentals(self, account) -> list:
        """Retorna símbolos activos con cualquier campo fundamental NULL o vacío."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                SELECT symbol FROM market
                WHERE account = %s
                  AND categoriaActivo NOT IN ('I','S','X','C')
                  AND (
                    country       IS NULL OR country       = ''  OR
                    sector        IS NULL OR sector        = ''  OR
                    shortName     IS NULL OR shortName     = ''  OR
                    website       IS NULL OR website       = ''  OR
                    targetMeanPrice     IS NULL OR
                    returnOnEquity      IS NULL OR
                    returnOnAssets      IS NULL OR
                    pegRatio            IS NULL OR
                    priceToBook         IS NULL OR
                    earningsGrowth      IS NULL OR
                    revenueGrowth       IS NULL OR
                    freeCashflow        IS NULL OR
                    grossMargins        IS NULL OR
                    ebitdaMargins       IS NULL OR
                    operatingMargins    IS NULL OR
                    lastFiscalYearEnd   IS NULL OR
                    analyst_rec      IS NULL OR analyst_rec   = ''  OR
                    analyst_mean     IS NULL OR
                    analyst_count    IS NULL OR
                    sharesOutstanding IS NULL OR
                    floatShares       IS NULL
                  )
                """,
                (account,),
            )
            return [row[0] for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            _logger.error(f"load_symbols_needing_fundamentals({account}): {error}")
            return []
        finally:
            conn.close()

    def select_top_marketcap(self, account, top_n=200) -> list:
        """Retorna lista de symbols ordenados por marketCap DESC, limitados a top_n.
        Excluye categoriaActivo I/S/X/C y símbolos sin marketCap."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT symbol FROM market WHERE account = %s AND marketCap IS NOT NULL "
                "AND categoriaActivo NOT IN ('I', 'S', 'X', 'C') ORDER BY marketCap DESC LIMIT %s",
                (account, top_n),
            )
            return [row[0] for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            print(f"[Mysql::select_top_marketcap()]: {error}")
            return []
        finally:
            cursor.close()
            conn.close()

    def select_screener_ex_cartera(self, account: str, limit: int = 150) -> list:
        """Retorna símbolos del screener fuera de cartera activa, candidatos para actualizar categoriaActivo.

        Ordena por categoria_update ascendente (NULL primero): siempre entran los 150 más alejados
        de su última actualización, así el universo rota completo en vez de repetir los mismos.
        """
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                SELECT symbol FROM market
                WHERE account = %s
                  AND (encartera IS NULL OR encartera != 'Y')
                  AND (categoriaActivo IS NULL OR categoriaActivo NOT IN ('X', 'C'))
                ORDER BY
                  CASE WHEN categoria_update IS NULL THEN 0 ELSE 1 END,
                  categoria_update ASC
                LIMIT %s
                """,
                (account, limit),
            )
            return [row[0] for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            _logger.error(f"select_screener_ex_cartera({account}): {error}")
            return []
        finally:
            cursor.close()
            conn.close()

    def get_cusip_map(self, account: str) -> dict:
        """Retorna {cusip: symbol} combinando market + fund_holdings.
        fund_holdings ya tiene el mapeo completo de runs anteriores — evita
        re-llamar OpenFIGI para CUSIPs ya resueltos."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT cusip, symbol FROM market WHERE cusip IS NOT NULL AND account = %s", (account,))
            result = {row[0]: row[1] for row in cursor.fetchall()}
            cursor.execute(
                "SELECT DISTINCT cusip, symbol FROM fund_holdings " "WHERE cusip IS NOT NULL AND symbol IS NOT NULL"
            )
            for cusip, symbol in cursor.fetchall():
                if cusip not in result:
                    result[cusip] = symbol
            return result
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::get_cusip_map()]: {error}")
            return {}
        finally:
            cursor.close()
            conn.close()

    def get_name_map(self, account: str) -> dict:
        """Retorna {shortName: symbol} de los simbolos que aun no tienen cusip.
        Es la entrada para aprender el cusip desde el nombre del emisor que
        reportan los informes 13F — ver sync_13f_holdings."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT shortName, symbol FROM market "
                "WHERE (cusip IS NULL OR cusip = '') AND shortName IS NOT NULL AND shortName <> '' "
                "AND account = %s",
                (account,),
            )
            result = {}
            for nombre, symbol in cursor.fetchall():
                result.setdefault(nombre, []).append(symbol)
            return result
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::get_name_map()]: {error}")
            return {}
        finally:
            cursor.close()
            conn.close()

    def update_market_cusip(self, symbol: str, account: str, cusip: str) -> None:
        """Actualiza el campo cusip en market para un símbolo."""
        conn = self._conectar(tabla="update.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "UPDATE market SET cusip = %s WHERE symbol = %s AND account = %s",
                (cusip, symbol, account),
            )
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::update_market_cusip({symbol})]: {error}")
        finally:
            cursor.close()
            conn.close()

    def bulk_insert_edgar_funds(self, funds_list: list) -> int:
        """INSERT IGNORE masivo de fondos EDGAR en tabla funds.
        funds_list: lista de (fund_name, cik). No pisa registros existentes.
        Retorna cantidad de filas insertadas."""
        if not funds_list:
            return 0
        _CHUNK = 500
        inserted = 0
        conn = self._conectar(tabla="update.market")
        cursor = conn.cursor()
        try:
            for i in range(0, len(funds_list), _CHUNK):
                chunk = funds_list[i : i + _CHUNK]
                placeholders = ",".join(["(%s,%s)"] * len(chunk))
                sql = f"INSERT IGNORE INTO funds (fund_name, cik) VALUES {placeholders}"
                flat = [v for row in chunk for v in row]
                cursor.execute(sql, flat)
                inserted += cursor.rowcount
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::bulk_insert_edgar_funds()]: {error}")
        finally:
            cursor.close()
            conn.close()
        return inserted

    def update_fund_cik(self, fund_name: str, cik: str) -> None:
        """Actualiza el CIK de un fondo en tabla funds por nombre."""
        conn = self._conectar(tabla="update.market")
        cursor = conn.cursor()
        try:
            cursor.execute("UPDATE funds SET cik = %s WHERE fund_name = %s", (cik, fund_name[:200]))
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::update_fund_cik({fund_name})]: {error}")
        finally:
            cursor.close()
            conn.close()

    def load_top_funds_with_cik(self, top_n: int = 50) -> list:
        """Retorna lista de (fund_name, cik) con CIK asignado, ordenados por frecuencia desc."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT fund_name, cik FROM funds WHERE cik IS NOT NULL ORDER BY frequency DESC LIMIT %s",
                (top_n,),
            )
            return cursor.fetchall()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_top_funds_with_cik()]: {error}")
            return []

    def load_all_funds_with_cik(self, account: str = None) -> list:
        """Retorna lista de (fund_name, cik) con CIK asignado, ordenada por cik.

        Si se pasa account, filtra solo fondos que tienen holdings en símbolos
        de la tabla market para esa cuenta (Opción B — ~7.7K vs 98K total).
        """
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            if account:
                cursor.execute(
                    "SELECT DISTINCT f.fund_name, f.cik FROM funds f "
                    "INNER JOIN fund_holdings fh ON fh.fund_id = f.id "
                    "INNER JOIN market m ON m.symbol = fh.symbol AND m.account = %s "
                    "WHERE f.cik IS NOT NULL ORDER BY f.cik",
                    (account,),
                )
            else:
                cursor.execute("SELECT fund_name, cik FROM funds WHERE cik IS NOT NULL ORDER BY cik")
            return cursor.fetchall()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_all_funds_with_cik()]: {error}")
            return []
        finally:
            cursor.close()
            conn.close()

    def get_fund_id_by_cik(self, cik: str) -> int | None:
        """Retorna el id del fondo en tabla funds dado su CIK."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT id FROM funds WHERE cik = %s", (cik,))
            row = cursor.fetchone()
            return row[0] if row else None
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::get_fund_id_by_cik({cik})]: {error}")
            return None
        finally:
            cursor.close()
            conn.close()

    def load_screener_health(self, account: str) -> dict:
        """Retorna métricas de salud del pipeline 13F para el status bar del Screener:
        - pendientes     : fund_filings con processed=0
        - por_renovar    : fondos con filing_date >= 70 días (próximos al umbral 80d)
        - fh_sin_symbol  : fund_holdings con symbol no en market
        - market_sin_cusip: symbols en market sin cusip (invisibles al pipeline 13F)"""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            # Solo fondos con holdings en símbolos de esta cuenta
            cursor.execute(
                "SELECT COUNT(*) FROM fund_filings ff "
                "JOIN funds f ON f.cik = ff.cik "
                "WHERE ff.processed = 0 "
                "  AND EXISTS ("
                "    SELECT 1 FROM fund_holdings fh "
                "    JOIN market m ON m.symbol = fh.symbol AND m.account = %s "
                "    WHERE fh.fund_id = f.id"
                "  )",
                (account,),
            )
            pendientes = cursor.fetchone()[0] or 0

            cursor.execute(
                "SELECT COUNT(*) FROM funds f "
                "WHERE EXISTS (SELECT 1 FROM fund_filings ff WHERE ff.cik = f.cik) "
                "  AND (SELECT MAX(ff.filing_date) FROM fund_filings ff WHERE ff.cik = f.cik) "
                "      <= DATE_SUB(CURDATE(), INTERVAL 70 DAY) "
                "  AND EXISTS ("
                "    SELECT 1 FROM fund_holdings fh "
                "    JOIN market m ON m.symbol = fh.symbol AND m.account = %s "
                "    WHERE fh.fund_id = f.id"
                "  )",
                (account,),
            )
            por_renovar = cursor.fetchone()[0] or 0

            cursor.execute(
                "SELECT COUNT(DISTINCT fh.symbol) FROM fund_holdings fh "
                "LEFT JOIN market m ON m.symbol = fh.symbol AND m.account = %s "
                "WHERE m.symbol IS NULL",
                (account,),
            )
            fh_sin_symbol = cursor.fetchone()[0] or 0

            cursor.execute(
                "SELECT COUNT(*) FROM market " "WHERE account = %s AND cusip IS NULL AND encartera = 'Y'",
                (account,),
            )
            market_sin_cusip = cursor.fetchone()[0] or 0

            return {
                "pendientes": pendientes,
                "por_renovar": por_renovar,
                "fh_sin_symbol": fh_sin_symbol,
                "market_sin_cusip": market_sin_cusip,
            }
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_screener_health]: {error}")
            return {"pendientes": 0, "por_renovar": 0, "fh_sin_symbol": 0, "market_sin_cusip": 0}
        finally:
            cursor.close()
            conn.close()

    def load_fund_filings_all(self) -> list:
        """Retorna lista de {filename, cik, filing_date} para todos los filings en BD."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT filename, cik, filing_date FROM fund_filings")
            return [
                {"filename": filename, "cik": cik, "filing_date": str(filing_date)}
                for filename, cik, filing_date in cursor.fetchall()
            ]
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_fund_filings_all]: {error}")
            return []
        finally:
            cursor.close()
            conn.close()

    def load_fund_filings_cik_meta(self) -> dict:
        """Retorna {cik: {filing_date, accession, filename}} con el filing más reciente
        por fondo. Reemplaza el JSON 13f_metadata temporal."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute("""
                SELECT cik, filing_date, accession, filename
                FROM fund_filings ff1
                WHERE filing_date = (
                    SELECT MAX(ff2.filing_date) FROM fund_filings ff2 WHERE ff2.cik = ff1.cik
                )
            """)
            return {
                cik: {"filing_date": str(filing_date), "accession": accession, "filename": filename}
                for cik, filing_date, accession, filename in cursor.fetchall()
            }
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_fund_filings_cik_meta]: {error}")
            return {}
        finally:
            cursor.close()
            conn.close()

    def load_unprocessed_filings(self) -> list:
        """Retorna lista de {filename, cik, fund_name, filing_date} de filings
        no procesados aún en fund_holdings. Reemplaza holdings_processed.json."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT filename, cik, fund_name, filing_date FROM fund_filings WHERE processed = 0 ORDER BY filing_date ASC"
            )
            return [
                {"filename": fn, "cik": cik, "fund_name": fn_name, "filing_date": str(fd)}
                for fn, cik, fn_name, fd in cursor.fetchall()
            ]
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_unprocessed_filings]: {error}")
            return []
        finally:
            cursor.close()
            conn.close()

    def save_fund_filing(self, filename: str, cik: str, fund_name: str, filing_date: str, accession: str) -> None:
        """INSERT IGNORE de un filing en fund_filings."""
        conn = self._conectar(tabla="update.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "INSERT IGNORE INTO fund_filings (filename, cik, fund_name, filing_date, accession) "
                "VALUES (%s, %s, %s, %s, %s)",
                (filename, cik, fund_name, filing_date, accession),
            )
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::save_fund_filing({filename})]: {error}")
        finally:
            cursor.close()
            conn.close()

    def bulk_save_fund_filings(self, records: list) -> int:
        """INSERT IGNORE masivo de filings en fund_filings.
        records: lista de (filename, cik, fund_name, filing_date, accession)."""
        if not records:
            return 0
        conn = self._conectar(tabla="update.market")
        cursor = conn.cursor()
        try:
            cursor.executemany(
                "INSERT IGNORE INTO fund_filings (filename, cik, fund_name, filing_date, accession) "
                "VALUES (%s, %s, %s, %s, %s)",
                records,
            )
            conn.commit()
            return cursor.rowcount
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::bulk_save_fund_filings]: {error}")
            return 0
        finally:
            cursor.close()
            conn.close()

    def mark_filings_processed(self, filenames: list, estado: int = 1) -> None:
        """Marca con processed=estado los filenames indicados en fund_filings.
        estado=1 cargado en fund_holdings; estado=2 no cargable (XML ausente en disco o
        fondo sin registrar) - lo saca de la cola de load_unprocessed_filings."""
        if not filenames:
            return
        conn = self._conectar(tabla="update.market")
        cursor = conn.cursor()
        try:
            placeholders = ",".join(["%s"] * len(filenames))
            cursor.execute(
                f"UPDATE fund_filings SET processed = %s WHERE filename IN ({placeholders})",
                [estado] + list(filenames),
            )
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::mark_filings_processed]: {error}")
        finally:
            cursor.close()
            conn.close()

    def upsert_fund_holding(
        self,
        fund_name: str,
        symbol: str,
        shares: int,
        report_date,
        value: int = None,
        cusip: str = None,
        option_type: str = None,
    ) -> None:
        """INSERT o UPDATE en fund_holdings. Calcula operation vs registro anterior.
        Filtra bonos/preferreds: solo acepta símbolos puros de letras con ≤ 5 chars.
        option_type: None=acciones directas, 'CALL'/'PUT'=opciones."""
        if len(symbol) > 5 or not symbol.isalpha():
            return
        for attempt in range(3):
            conn = self._conectar(tabla="update.market")
            cursor = conn.cursor()
            try:
                cursor.execute("SELECT id FROM funds WHERE fund_name = %s", (fund_name[:200],))
                row = cursor.fetchone()
                if not row:
                    return
                fund_id = row[0]

                cursor.execute(
                    "SELECT shares FROM fund_holdings WHERE fund_id = %s AND symbol = %s "
                    "AND option_type = %s "
                    "ORDER BY report_date DESC LIMIT 1",
                    (fund_id, symbol, option_type or "STK"),
                )
                prev = cursor.fetchone()
                shares_prev = int(prev[0]) if prev else None

                if shares_prev is None:
                    operation, shares_delta, pct_change = "NEW", None, None
                elif shares > shares_prev:
                    operation = "BUY"
                    shares_delta = shares - shares_prev
                    pct_change = round(shares_delta / shares_prev, 4) if shares_prev > 0 else None
                elif shares < shares_prev:
                    operation = "SELL"
                    shares_delta = shares - shares_prev
                    pct_change = round(shares_delta / shares_prev, 4) if shares_prev > 0 else None
                else:
                    operation, shares_delta, pct_change = "HOLD", 0, 0.0

                cursor.execute(
                    "INSERT INTO fund_holdings (fund_id, symbol, shares, shares_prev, "
                    "shares_delta, pct_change, operation, report_date, value, cusip, option_type) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON DUPLICATE KEY UPDATE "
                    "shares=%s, shares_prev=%s, shares_delta=%s, "
                    "pct_change=%s, operation=%s, value=%s",
                    (
                        fund_id,
                        symbol,
                        shares,
                        shares_prev,
                        shares_delta,
                        pct_change,
                        operation,
                        report_date,
                        value,
                        cusip,
                        option_type,
                        shares,
                        shares_prev,
                        shares_delta,
                        pct_change,
                        operation,
                        value,
                    ),
                )
                conn.commit()
                return
            except connect.Error as error:
                if error.errno in (1213, 1412) and attempt < 2:  # deadlock / table def changed
                    cursor.close()
                    conn.close()
                    time.sleep(0.5 * (attempt + 1))
                    continue
                _logger.error(f"[Mysql::upsert_fund_holding({fund_name}, {symbol})]: {error}")
                return
            except Exception as error:
                _logger.error(f"[Mysql::upsert_fund_holding({fund_name}, {symbol})]: {error}")
                return
            finally:
                cursor.close()
                conn.close()

    def cleanup_fund_holdings_nulls(self) -> int:
        """Elimina filas con cusip IS NULL cuando ya existe otra fila del mismo (fund_id, symbol) con cusip."""
        conn = self._conectar(tabla="update.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "DELETE fh1 FROM fund_holdings fh1 "
                "INNER JOIN fund_holdings fh2 "
                "  ON fh2.fund_id = fh1.fund_id AND fh2.symbol = fh1.symbol AND fh2.cusip IS NOT NULL "
                "WHERE fh1.cusip IS NULL"
            )
            conn.commit()
            return cursor.rowcount
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::cleanup_fund_holdings_nulls]: {error}")
            return 0
        finally:
            cursor.close()
            conn.close()

    def load_fund_holdings_stats(self) -> dict:
        """Retorna {symbol: {fh_count, fh_total_value, fh_buy_ratio, fh_sell_ratio,
        fh_call_count, fh_put_count, fh_call_shares, fh_put_shares}} con el último
        filing por fondo y tipo de posición.
        fh_count/buy_ratio/sell_ratio: solo posiciones directas (option_type='STK').
        fh_call_count/fh_put_count: fondos únicos con opciones.
        fh_call_shares/fh_put_shares: acciones totales en posiciones CALL/PUT."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            # Query principal — snapshot del último filing por fondo (igual que antes, probado y rápido)
            cursor.execute("""
                SELECT fh.symbol,
                    COUNT(DISTINCT CASE WHEN fh.option_type = 'STK' THEN fh.fund_id END) AS fh_count,
                    SUM(CASE WHEN fh.option_type = 'STK' THEN fh.value ELSE 0 END) AS fh_total_value,
                    SUM(CASE WHEN fh.option_type = 'STK' AND fh.operation IN ('NEW','BUY') THEN 1 ELSE 0 END)
                        / NULLIF(SUM(CASE WHEN fh.option_type = 'STK' THEN 1 ELSE 0 END), 0) AS fh_buy_ratio,
                    SUM(CASE WHEN fh.option_type = 'STK' AND fh.operation = 'SELL' THEN 1 ELSE 0 END)
                        / NULLIF(SUM(CASE WHEN fh.option_type = 'STK' THEN 1 ELSE 0 END), 0) AS fh_sell_ratio,
                    COUNT(DISTINCT CASE WHEN fh.option_type = 'CALL' THEN fh.fund_id END) AS fh_call_count,
                    COUNT(DISTINCT CASE WHEN fh.option_type = 'PUT'  THEN fh.fund_id END) AS fh_put_count,
                    SUM(CASE WHEN fh.option_type = 'CALL' THEN fh.shares ELSE 0 END) AS fh_call_shares,
                    SUM(CASE WHEN fh.option_type = 'PUT'  THEN fh.shares ELSE 0 END) AS fh_put_shares,
                    COUNT(DISTINCT CASE WHEN fh.option_type = 'STK' AND fh.operation = 'NEW'
                        THEN fh.fund_id END) AS new_entrants,
                    COUNT(DISTINCT CASE WHEN fh.option_type = 'STK' AND fh.operation = 'SELL'
                        AND fh.shares = 0 THEN fh.fund_id END) AS full_exits
                FROM fund_holdings fh
                INNER JOIN (
                    SELECT fund_id, symbol, option_type AS opt_grp,
                        MAX(report_date) AS max_date
                    FROM fund_holdings
                    GROUP BY fund_id, symbol, option_type
                ) latest ON fh.fund_id = latest.fund_id
                    AND fh.symbol = latest.symbol
                    AND fh.option_type = latest.opt_grp
                    AND fh.report_date = latest.max_date
                GROUP BY fh.symbol
            """)
            result = {}
            for row in cursor.fetchall():
                (
                    symbol,
                    fh_count,
                    fh_total_value,
                    fh_buy_ratio,
                    fh_sell_ratio,
                    fh_call_count,
                    fh_put_count,
                    fh_call_shares,
                    fh_put_shares,
                    new_entrants,
                    full_exits,
                ) = row
                result[symbol] = {
                    "fh_count": int(fh_count) if fh_count else 0,
                    "fh_total_value": int(fh_total_value) if fh_total_value else None,
                    "fh_buy_ratio": float(fh_buy_ratio) if fh_buy_ratio else 0.0,
                    "fh_sell_ratio": float(fh_sell_ratio) if fh_sell_ratio else 0.0,
                    "fh_call_count": int(fh_call_count) if fh_call_count else 0,
                    "fh_put_count": int(fh_put_count) if fh_put_count else 0,
                    "fh_call_shares": int(fh_call_shares) if fh_call_shares else 0,
                    "fh_put_shares": int(fh_put_shares) if fh_put_shares else 0,
                    "new_entrants": int(new_entrants) if new_entrants else 0,
                    "full_exits": int(full_exits) if full_exits else 0,
                    "delta_call_shares": None,
                    "delta_put_shares": None,
                }

            # Query full_exits — fondos en Q_anterior que NO aparecen en Q_actual
            # Ventanas calculadas dinámicamente según el calendario 13F (45 días post-quarter end)
            today = datetime.today()
            m, y = today.month, today.year
            if m <= 5:  # Ene-May: Q4 en curso (Dec quarter)
                q_act_start = datetime(y, 1, 1).date()
                q_ant_start = datetime(y - 1, 8, 1).date()
                q_ant_end = datetime(y - 1, 12, 31).date()
            elif m <= 8:  # Jun-Ago: Q1 en curso (Mar quarter)
                q_act_start = datetime(y, 4, 1).date()
                q_ant_start = datetime(y - 1, 11, 1).date()
                q_ant_end = datetime(y, 3, 31).date()
            elif m <= 11:  # Sep-Nov: Q2 en curso (Jun quarter)
                q_act_start = datetime(y, 7, 1).date()
                q_ant_start = datetime(y, 2, 1).date()
                q_ant_end = datetime(y, 6, 30).date()
            else:  # Dic: Q3 en curso (Sep quarter)
                q_act_start = datetime(y, 10, 1).date()
                q_ant_start = datetime(y, 5, 1).date()
                q_ant_end = datetime(y, 9, 30).date()

            cursor.execute(
                """
                SELECT fh_q3.symbol, COUNT(DISTINCT fh_q3.fund_id) AS full_exits
                FROM (
                    SELECT DISTINCT fund_id, symbol FROM fund_holdings
                    WHERE option_type = 'STK'
                      AND report_date BETWEEN %s AND %s
                ) fh_q3
                LEFT JOIN (
                    SELECT DISTINCT fund_id, symbol FROM fund_holdings
                    WHERE option_type = 'STK' AND report_date >= %s
                ) fh_q4 ON fh_q3.fund_id = fh_q4.fund_id AND fh_q3.symbol = fh_q4.symbol
                WHERE fh_q4.fund_id IS NULL
                GROUP BY fh_q3.symbol
            """,
                (q_ant_start, q_ant_end, q_act_start),
            )
            for row in cursor.fetchall():
                sym, full_exits_val = row
                if sym in result:
                    result[sym]["full_exits"] = int(full_exits_val) if full_exits_val else 0

            # Query delta CALL/PUT — Q actual vs Q anterior por símbolo (solo símbolos con 2 trimestres)
            cursor.execute("""
                SELECT symbol,
                    SUM(CASE WHEN es_actual = 1 THEN call_sh ELSE 0 END) -
                    SUM(CASE WHEN es_actual = 0 THEN call_sh ELSE 0 END) AS delta_call,
                    SUM(CASE WHEN es_actual = 1 THEN put_sh ELSE 0 END) -
                    SUM(CASE WHEN es_actual = 0 THEN put_sh ELSE 0 END) AS delta_put
                FROM (
                    SELECT fh.symbol,
                        SUM(CASE WHEN fh.option_type='CALL' THEN fh.shares ELSE 0 END) AS call_sh,
                        SUM(CASE WHEN fh.option_type='PUT'  THEN fh.shares ELSE 0 END) AS put_sh,
                        (fh.report_date = max_dates.max_date) AS es_actual
                    FROM fund_holdings fh
                    INNER JOIN (
                        SELECT symbol,
                            MAX(report_date) AS max_date,
                            MIN(report_date) AS min_date
                        FROM fund_holdings
                        WHERE option_type IN ('CALL','PUT')
                        GROUP BY symbol
                        HAVING COUNT(DISTINCT report_date) >= 2
                    ) max_dates ON fh.symbol = max_dates.symbol
                        AND (fh.report_date = max_dates.max_date
                             OR fh.report_date = max_dates.min_date)
                    WHERE fh.option_type IN ('CALL','PUT')
                    GROUP BY fh.symbol, es_actual
                ) t
                GROUP BY symbol
            """)
            for row in cursor.fetchall():
                sym, delta_call, delta_put = row
                if sym in result:
                    result[sym]["delta_call_shares"] = int(delta_call) if delta_call is not None else None
                    result[sym]["delta_put_shares"] = int(delta_put) if delta_put is not None else None
            return result
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_fund_holdings_stats]: {error}")
            return {}
        finally:
            cursor.close()
            conn.close()

    def load_fund_holdings_prev(self) -> dict:
        """Carga el último registro por (fund_id, cusip, option_type) en memoria.
        Retorna {(fund_id, cusip, opt_grp): shares} donde opt_grp='STK' para acciones directas."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute("""
                SELECT fh.fund_id, fh.cusip, fh.option_type, fh.shares
                FROM fund_holdings fh
                INNER JOIN (
                    SELECT fund_id, cusip, option_type AS opt_grp,
                        MAX(report_date) AS max_date
                    FROM fund_holdings
                    GROUP BY fund_id, cusip, option_type
                ) latest ON fh.fund_id = latest.fund_id
                    AND fh.cusip = latest.cusip
                    AND fh.option_type = latest.opt_grp
                    AND fh.report_date = latest.max_date
            """)
            return {(fund_id, cusip, opt): shares for fund_id, cusip, opt, shares in cursor.fetchall()}
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_fund_holdings_prev]: {error}")
            return {}
        finally:
            cursor.close()
            conn.close()

    def bulk_upsert_fund_holdings(self, records: list, chunk_size: int = 5000) -> int:
        """INSERT ... ON DUPLICATE KEY UPDATE masivo usando execute con multi-row VALUES.
        Cada record: (fund_id, symbol, shares, shares_prev, shares_delta, pct_change,
                      operation, report_date, value, cusip, option_type)"""
        if not records:
            return 0
        # Garantizar option_type != NULL — la clave UNIQUE requiere valor explícito
        records = [r[:10] + (r[10] or "STK",) for r in records]
        _SQL_BASE = (
            "INSERT INTO fund_holdings "
            "(fund_id, symbol, shares, shares_prev, shares_delta, pct_change, "
            "operation, report_date, value, cusip, option_type) VALUES "
        )
        _SQL_UPDATE = (
            " ON DUPLICATE KEY UPDATE "
            "shares=VALUES(shares), shares_prev=VALUES(shares_prev), "
            "shares_delta=VALUES(shares_delta), pct_change=VALUES(pct_change), "
            "operation=VALUES(operation), value=VALUES(value)"
        )
        _ROW_PH = "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
        total = 0
        for i in range(0, len(records), chunk_size):
            chunk = records[i : i + chunk_size]
            sql = _SQL_BASE + ",".join([_ROW_PH] * len(chunk)) + _SQL_UPDATE
            flat = [v for r in chunk for v in r]
            conn = self._conectar(tabla="update.market")
            cursor = conn.cursor()
            try:
                cursor.execute(sql, flat)
                conn.commit()
                total += cursor.rowcount
            except (Exception, connect.Error) as error:
                _logger.error(f"[Mysql::bulk_upsert_fund_holdings chunk {i}]: {error}")
            finally:
                cursor.close()
                conn.close()
        return total

    def load_market_inst_fields(self, account: str) -> dict:
        """Retorna {symbol: {inst_ownership_pct, floatShares, sharesOutstanding}}."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT symbol, inst_ownership_pct, floatShares, sharesOutstanding "
                "FROM market WHERE account = %s AND categoriaActivo != 'X'",
                (account,),
            )
            return {
                row[0]: {
                    "inst_ownership_pct": row[1],
                    "floatShares": row[2],
                    "sharesOutstanding": row[3],
                }
                for row in cursor.fetchall()
            }
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_market_inst_fields]: {error}")
            return {}
        finally:
            cursor.close()
            conn.close()

    def bulk_save_sentiment(self, records: list) -> int:
        """INSERT IGNORE de lecturas de sentimiento.
        records: lista de (symbol, fecha_hora, sentimiento, headlines_count, fuente)."""
        if not records:
            return 0
        conn = self._conectar(tabla="update.market")
        cursor = conn.cursor()
        try:
            cursor.executemany(
                "INSERT IGNORE INTO market_sentiment "
                "(symbol, fecha_hora, sentimiento, headlines_count, fuente) "
                "VALUES (%s, %s, %s, %s, %s)",
                records,
            )
            conn.commit()
            return cursor.rowcount
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::bulk_save_sentiment]: {error}")
            return 0
        finally:
            cursor.close()
            conn.close()

    def load_latest_sentiment(self, account: str) -> dict:
        """Retorna {symbol: sentimiento} con la lectura más reciente por símbolo de cartera."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT ms.symbol, ms.sentimiento "
                "FROM market_sentiment ms "
                "INNER JOIN ( "
                "    SELECT symbol, MAX(fecha_hora) AS max_fh "
                "    FROM market_sentiment "
                "    GROUP BY symbol "
                ") latest ON ms.symbol = latest.symbol AND ms.fecha_hora = latest.max_fh "
                "WHERE EXISTS ( "
                "    SELECT 1 FROM market m "
                "    WHERE m.symbol = ms.symbol AND m.account = %s AND m.encartera = 'Y' "
                ")",
                (account,),
            )
            return {row[0]: row[1] for row in cursor.fetchall()}
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_latest_sentiment]: {error}")
            return {}
        finally:
            cursor.close()
            conn.close()

    def sentiment_already_run_today(self, account: str) -> bool:
        """True si ya existe al menos una lectura de hoy para símbolos de cartera."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT COUNT(*) FROM market_sentiment ms "
                "WHERE DATE(ms.fecha_hora) = CURDATE() "
                "AND EXISTS ( "
                "    SELECT 1 FROM market m "
                "    WHERE m.symbol = ms.symbol AND m.account = %s AND m.encartera = 'Y' "
                ")",
                (account,),
            )
            return (cursor.fetchone()[0] or 0) > 0
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::sentiment_already_run_today]: {error}")
            return False
        finally:
            cursor.close()
            conn.close()

    def load_sentiment_history(self, symbol: str, days: int = 7) -> list:
        """Retorna lecturas de sentimiento de los últimos N días para un símbolo.
        Resultado: lista de dicts {fecha_hora, sentimiento, headlines_count, fuente}."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT fecha_hora, sentimiento, headlines_count, fuente "
                "FROM market_sentiment "
                "WHERE symbol = %s AND fecha_hora >= DATE_SUB(NOW(), INTERVAL %s DAY) "
                "ORDER BY fecha_hora ASC",
                (symbol, days),
            )
            cols = ["fecha_hora", "sentimiento", "headlines_count", "fuente"]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_sentiment_history]: {error}")
            return []
        finally:
            cursor.close()
            conn.close()

    def save_sentiment_analysis(self, symbol: str, fecha, interpretacion: str, patron: str) -> None:
        """Upsert de interpretación diaria de sentimiento para un símbolo."""
        conn = self._conectar(tabla="update.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "INSERT INTO market_sentiment_analysis (symbol, fecha, interpretacion, patron) "
                "VALUES (%s, %s, %s, %s) "
                "ON DUPLICATE KEY UPDATE interpretacion = VALUES(interpretacion), patron = VALUES(patron)",
                (symbol, fecha, interpretacion, patron),
            )
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::save_sentiment_analysis]: {error}")
        finally:
            cursor.close()
            conn.close()

    def load_sentiment_analysis(self, account: str) -> dict:
        """Retorna {symbol: {interpretacion, patron}} con el análisis de hoy para cartera."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT sa.symbol, sa.interpretacion, sa.patron "
                "FROM market_sentiment_analysis sa "
                "WHERE sa.fecha = CURDATE() "
                "AND EXISTS ( "
                "    SELECT 1 FROM market m "
                "    WHERE m.symbol = sa.symbol AND m.account = %s AND m.encartera = 'Y' "
                ")",
                (account,),
            )
            return {row[0]: {"interpretacion": row[1], "patron": row[2]} for row in cursor.fetchall()}
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_sentiment_analysis]: {error}")
            return {}
        finally:
            cursor.close()
            conn.close()

    def load_sentiment_features(self, account: str) -> dict:
        """Retorna {symbol: {sentiment_score, sentiment_3d_avg, sentiment_7d_avg, sentiment_patron}}
        para todos los símbolos en cartera. Ventana máxima: 7 días. Fallback 0 cuando sin datos."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT ms.symbol, "
                "    MAX(CASE WHEN ms.fecha_hora = latest.max_fh THEN ms.sentimiento END) AS sentiment_score, "
                "    AVG(CASE WHEN ms.fecha_hora >= DATE_SUB(NOW(), INTERVAL 3 DAY) THEN ms.sentimiento END) AS sentiment_3d_avg, "
                "    AVG(ms.sentimiento) AS sentiment_7d_avg, "
                "    MAX(msa.patron) AS sentiment_patron "
                "FROM market_sentiment ms "
                "INNER JOIN ( "
                "    SELECT symbol, MAX(fecha_hora) AS max_fh "
                "    FROM market_sentiment "
                "    WHERE fecha_hora >= DATE_SUB(NOW(), INTERVAL 7 DAY) "
                "    GROUP BY symbol "
                ") latest ON ms.symbol = latest.symbol "
                "LEFT JOIN market_sentiment_analysis msa ON msa.symbol = ms.symbol AND msa.fecha = CURDATE() "
                "WHERE ms.fecha_hora >= DATE_SUB(NOW(), INTERVAL 7 DAY) "
                "AND EXISTS ( "
                "    SELECT 1 FROM market m "
                "    WHERE m.symbol = ms.symbol AND m.account = %s AND m.encartera = 'Y' "
                ") "
                "GROUP BY ms.symbol",
                (account,),
            )
            _PATRON_MAP = {"acumulacion": 1.0, "inflexion": 0.5, "neutro": 0.0, "distribucion": -1.0}
            result = {}
            for row in cursor.fetchall():
                sym, score, avg3, avg7, patron = row
                result[sym] = {
                    "sentiment_score": float(score) if score is not None else 0.0,
                    "sentiment_3d_avg": round(float(avg3), 4) if avg3 is not None else 0.0,
                    "sentiment_7d_avg": round(float(avg7), 4) if avg7 is not None else 0.0,
                    "sentiment_patron": _PATRON_MAP.get(patron, 0.0) if patron else 0.0,
                }
            return result
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_sentiment_features]: {error}")
            return {}
        finally:
            cursor.close()
            conn.close()

    def load_consenso_features(self, account: str) -> dict:
        """Retorna {symbol: {consenso_suma, inst_score, fh_buy_ratio}} del universo de market.
        Sin filtro de encartera: las oportunidades de compra incluyen símbolos fuera de cartera.
        El filtro es por CUALQUIERA de las tres: consenso_suma solo esta calculada en cartera, y
        exigirla descartaba filas con inst_score y fh_buy_ratio medidos. Fallback 0 cuando sin datos."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT symbol, consenso_suma, inst_score, fh_buy_ratio "
                "FROM market "
                "WHERE account = %s AND (consenso_suma IS NOT NULL "
                "OR inst_score IS NOT NULL OR fh_buy_ratio IS NOT NULL)",
                (account,),
            )
            result = {}
            for row in cursor.fetchall():
                sym, suma, inst, buy_ratio = row
                result[sym] = {
                    "consenso_suma": float(suma) if suma is not None else 0.0,
                    "inst_score": round(float(inst), 4) if inst is not None else 0.0,
                    "fh_buy_ratio": round(float(buy_ratio), 4) if buy_ratio is not None else 0.0,
                }
            return result
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_consenso_features]: {error}")
            return {}
        finally:
            cursor.close()
            conn.close()

    def load_target_prices(self, account: str) -> dict:
        """Retorna {symbol: {objetivo, origen}} — fuente única del precio objetivo.
        Cascada targetMean -> targetHigh -> targetLow -> fiftyTwoWeekHigh; origen distingue
        el objetivo de analistas del máximo de 52 semanas, que no es una proyección."""
        cascada = (
            "COALESCE(NULLIF(targetMeanPrice, 0), NULLIF(targetHighPrice, 0), "
            "NULLIF(targetLowPrice, 0), NULLIF(fiftyTwoWeekHigh, 0))"
        )
        analistas = (
            "COALESCE(NULLIF(targetMeanPrice, 0), NULLIF(targetHighPrice, 0), NULLIF(targetLowPrice, 0))"
        )
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                f"SELECT symbol, {cascada}, CASE WHEN {analistas} IS NOT NULL THEN 'analistas' ELSE '52w' END "
                f"FROM market WHERE account = %s AND {cascada} IS NOT NULL",
                (account,),
            )
            return {row[0]: {"objetivo": float(row[1]), "origen": row[2]} for row in cursor.fetchall()}
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_target_prices]: {error}")
            return {}
        finally:
            cursor.close()
            conn.close()

    def cleanup_sentiment(self, months: int = 6) -> int:
        """Elimina lecturas de market_sentiment y analysis más antiguas de N meses."""
        conn = self._conectar(tabla="update.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "DELETE FROM market_sentiment WHERE fecha_hora < DATE_SUB(NOW(), INTERVAL %s MONTH)",
                (months,),
            )
            deleted = cursor.rowcount
            cursor.execute(
                "DELETE FROM market_sentiment_analysis WHERE fecha < DATE_SUB(CURDATE(), INTERVAL %s MONTH)",
                (months,),
            )
            deleted += cursor.rowcount
            conn.commit()
            return deleted
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::cleanup_sentiment]: {error}")
            return 0
        finally:
            cursor.close()
            conn.close()

    def load_youtube_canales_all(self) -> list:
        """Retorna todos los canales (activos e inactivos) como lista de dicts para la UI de mantenimiento."""
        conn = self._conectar(tabla="select.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, canal, channel_id, url, active, score, detecciones, validados, last_scan "
                "FROM youtube_canales ORDER BY score DESC, canal ASC"
            )
            cols = [d[0] for d in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_youtube_canales_all]: {error}")
            return []
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def insert_youtube_canal(self, canal: str, channel_id: str, url: str, active: int, score: int) -> bool:
        conn = self._conectar(tabla="update.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO youtube_canales (canal, channel_id, url, active, score) VALUES (%s, %s, %s, %s, %s)",
                (canal, channel_id, url or None, active, score),
            )
            conn.commit()
            return True
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::insert_youtube_canal]: {error}")
            return False
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def update_youtube_canal(
        self, canal_id: int, canal: str, channel_id: str, url: str, active: int, score: int
    ) -> bool:
        conn = self._conectar(tabla="update.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE youtube_canales SET canal=%s, channel_id=%s, url=%s, active=%s, score=%s WHERE id=%s",
                (canal, channel_id, url or None, active, score, canal_id),
            )
            conn.commit()
            return True
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::update_youtube_canal]: {error}")
            return False
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def delete_youtube_canal(self, canal_id: int) -> bool:
        conn = self._conectar(tabla="update.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM youtube_canales WHERE id=%s", (canal_id,))
            conn.commit()
            return True
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::delete_youtube_canal]: {error}")
            return False
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def load_youtube_canales(self) -> dict:
        """Retorna {canal: {channel_id, score}} de canales activos, ordenados por score desc."""
        conn = self._conectar(tabla="select.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT canal, channel_id, score FROM youtube_canales WHERE active = 1 ORDER BY score DESC")
            return {row[0]: {"channel_id": row[1], "score": row[2]} for row in cursor.fetchall()}
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_youtube_canales]: {error}")
            return {}
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def update_youtube_canal_stats(self, channel_id: str, detecciones: int, validados: int) -> None:
        """Actualiza contadores acumulados y last_scan de un canal."""
        conn = self._conectar(tabla="update.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE youtube_canales SET "
                "detecciones = detecciones + %s, "
                "validados = validados + %s, "
                "last_scan = NOW() "
                "WHERE channel_id = %s",
                (detecciones, validados, channel_id),
            )
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::update_youtube_canal_stats]: {error}")
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def upsert_youtube_candidato(
        self, symbol: str, confidence: float, market_cap: int, canal: str, company_name: str = "", website: str = ""
    ) -> None:
        """INSERT nuevo candidato o incrementa apariciones si ya existe (solo si sigue en pending)."""
        conn = self._conectar(tabla="update.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT apariciones, canales FROM youtube_candidatos WHERE symbol = %s", (symbol,))
            row = cursor.fetchone()
            hoy = datetime.now().date()
            if row:
                apariciones = row[0] + 1
                canales_set = set((row[1] or "").split(","))
                canales_set.add(canal)
                canales_str = ",".join(sorted(canales_set))
                cursor.execute(
                    "UPDATE youtube_candidatos SET apariciones=%s, confidence=GREATEST(confidence,%s), "
                    "market_cap=%s, canales=%s, ultima_vez=%s, "
                    "company_name=COALESCE(company_name, %s), "
                    "website=COALESCE(website, NULLIF(%s,'')) WHERE symbol=%s AND status='pending'",
                    (
                        apariciones,
                        confidence,
                        market_cap,
                        canales_str,
                        hoy,
                        company_name or None,
                        website or None,
                        symbol,
                    ),
                )
            else:
                cursor.execute(
                    "INSERT INTO youtube_candidatos (symbol, company_name, apariciones, confidence, market_cap, canales, website, primera_vez, ultima_vez) "
                    "VALUES (%s, %s, 1, %s, %s, %s, %s, %s, %s)",
                    (symbol, company_name or None, confidence, market_cap, canal, website or None, hoy, hoy),
                )
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::upsert_youtube_candidato]: {error}")
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def load_youtube_candidatos(self, status: str = "pending") -> list:
        """Retorna candidatos con estado en market: en_market, en_cartera."""
        conn = self._conectar(tabla="select.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT c.symbol, COALESCE(c.company_name, m.shortName) AS company_name, "
                "c.apariciones, c.confidence, c.market_cap, c.canales, "
                "c.primera_vez, c.ultima_vez, c.status, "
                "CASE WHEN m.symbol IS NOT NULL THEN 1 ELSE 0 END AS en_market, "
                "COALESCE(m.encartera, 'N') AS en_cartera, "
                "COALESCE(c.sector, m.sector) AS sector, "
                "COALESCE(m.lastPrice, c.last_price) AS lastPrice, "
                "COALESCE(m.website, c.website) AS website, "
                "COALESCE(m.country, c.country) AS country "
                "FROM youtube_candidatos c "
                "LEFT JOIN market m ON m.symbol = c.symbol "
                "WHERE c.status = %s "
                "ORDER BY c.apariciones DESC, c.confidence DESC",
                (status,),
            )
            cols = [d[0] for d in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_youtube_candidatos]: {error}")
            return []
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def set_youtube_candidato_status(self, symbol: str, status: str) -> None:
        """Cambia status de un candidato: pending / approved / rejected."""
        conn = self._conectar(tabla="update.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute("UPDATE youtube_candidatos SET status=%s WHERE symbol=%s", (status, symbol))
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::set_youtube_candidato_status]: {error}")
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def load_youtube_candidatos_incomplete(self, limit: int = 5) -> list:
        """Retorna símbolos pending con campos incompletos (website/sector/market_cap nulos)."""
        conn = self._conectar(tabla="select.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT symbol FROM youtube_candidatos "
                "WHERE status = 'pending' "
                "AND (website IS NULL OR sector IS NULL OR market_cap IS NULL OR market_cap = 0 "
                "     OR country IS NULL OR last_price IS NULL OR last_price = 0) "
                "ORDER BY apariciones DESC LIMIT %s",
                (limit,),
            )
            return [row[0] for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_youtube_candidatos_incomplete]: {error}")
            return []
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def update_youtube_candidato_fields(
        self,
        symbol: str,
        website: str = None,
        sector: str = None,
        market_cap: int = None,
        company_name: str = None,
        country: str = None,
        last_price: float = None,
    ) -> None:
        """Actualiza solo los campos proporcionados (no pisa valores existentes)."""
        parts = []
        params = []
        if website is not None:
            parts.append("website = COALESCE(website, NULLIF(%s, ''))")
            params.append(website)
        if sector is not None:
            parts.append("sector = COALESCE(sector, NULLIF(%s, ''))")
            params.append(sector)
        if market_cap is not None and market_cap > 0:
            parts.append("market_cap = COALESCE(NULLIF(market_cap, 0), %s)")
            params.append(market_cap)
        if company_name is not None:
            parts.append("company_name = COALESCE(company_name, NULLIF(%s, ''))")
            params.append(company_name)
        if country is not None:
            parts.append("country = COALESCE(country, NULLIF(%s, ''))")
            params.append(country)
        if last_price is not None and last_price > 0:
            parts.append("last_price = COALESCE(NULLIF(last_price, 0), %s)")
            params.append(last_price)
        if not parts:
            return
        params.append(symbol)
        conn = self._conectar(tabla="update.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(f"UPDATE youtube_candidatos SET {', '.join(parts)} WHERE symbol = %s", params)
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::update_youtube_candidato_fields]: {error}")
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def cleanup_youtube_candidatos(self) -> int:
        """Rechaza candidatos pendientes que no reaparecer en el tiempo esperado."""
        conn = self._conectar(tabla="update.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE youtube_candidatos SET status = 'rejected' "
                "WHERE status = 'pending' AND ("
                "  (apariciones = 1 AND ultima_vez < CURDATE() - INTERVAL 15 DAY) "
                "  OR "
                "  (apariciones < 3 AND ultima_vez < CURDATE() - INTERVAL 30 DAY) "
                ")"
            )
            conn.commit()
            return cursor.rowcount
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::cleanup_youtube_candidatos]: {error}")
            return 0
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def load_youtube_candidatos_symbols(self) -> list:
        """Retorna todos los símbolos de youtube_candidatos con status='pending'."""
        conn = self._conectar(tabla="select.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT symbol FROM youtube_candidatos WHERE status = 'pending'")
            return [row[0] for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_youtube_candidatos_symbols]: {error}")
            return []
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def update_prices_batch(self, rows: list) -> int:
        """Actualiza lastPrice y volume en market. rows = [(symbol, account, price, volume), ...]"""
        if not rows:
            return 0
        conn = self._conectar(tabla="update.market")
        cursor = None
        try:
            cursor = conn.cursor()
            now = datetime.now()
            data = [(price, vol if vol else None, now, sym, acc) for sym, acc, price, vol in rows]
            cursor.executemany(
                "UPDATE market SET lastPrice=%s, volume=%s, timestamp=%s " "WHERE symbol=%s AND account=%s",
                data,
            )
            conn.commit()
            return cursor.rowcount
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::update_prices_batch]: {error}")
            return 0
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def update_youtube_prices(self, prices: dict) -> int:
        """Actualiza last_price en youtube_candidatos. prices = {symbol: price}"""
        if not prices:
            return 0
        conn = self._conectar(tabla="update.market")
        cursor = None
        try:
            cursor = conn.cursor()
            data = [(price, sym) for sym, price in prices.items() if price and price > 0]
            cursor.executemany(
                "UPDATE youtube_candidatos SET last_price=%s WHERE symbol=%s",
                data,
            )
            conn.commit()
            return cursor.rowcount
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::update_youtube_prices]: {error}")
            return 0
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def select_preservation_context(self, symbol: str, account: str) -> dict:
        """Contexto fundamental para evaluación Claude en preservation.
        Junta market (consenso + inst) + market_sentiment_analysis (patron).
        Indicadores técnicos en tiempo real los agrega _build_preservation_context desde DataHub.
        Retorna dict con todos los campos; ausentes quedan como None."""
        conn = self._conectar(tabla="select.market")
        cursor = None
        ctx = {}
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT consenso_tag, consenso_suma, inst_score, inst_ownership_pct, "
                "fh_buy_ratio, analyst_rec, analyst_mean "
                "FROM market WHERE symbol = %s AND account = %s LIMIT 1",
                (symbol, account),
            )
            row = cursor.fetchone()
            if row:
                keys = (
                    "consenso_tag",
                    "consenso_suma",
                    "inst_score",
                    "inst_ownership_pct",
                    "fh_buy_ratio",
                    "analyst_rec",
                    "analyst_mean",
                )
                ctx.update(dict(zip(keys, row)))

            cursor.execute(
                "SELECT patron FROM market_sentiment_analysis msa "
                "WHERE msa.symbol = %s ORDER BY msa.fecha DESC LIMIT 1",
                (symbol,),
            )
            row = cursor.fetchone()
            if row:
                ctx["patron"] = row[0]

        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::select_preservation_context({symbol})]: {error}")
        finally:
            if cursor:
                cursor.close()
            conn.close()
        return ctx

    def select_feed_context(self, symbol: str, account: str) -> dict:
        """Contexto de mercado para la plantilla de decisiones IA. Retorna dict con campos; ausentes como None."""
        conn = self._conectar(tabla="select.market")
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT lastPrice, shortName, sector, country, inst_score, inst_ownership_pct, "
                "fh_count, consenso_tag, consenso_suma "
                "FROM market WHERE symbol = %s AND account = %s LIMIT 1",
                (symbol, account),
            )
            row = cursor.fetchone()
            if not row:
                return {}
            keys = (
                "lastPrice",
                "shortName",
                "sector",
                "country",
                "inst_score",
                "inst_ownership_pct",
                "fh_count",
                "consenso_tag",
                "consenso_suma",
            )
            return dict(zip(keys, row))
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::select_feed_context({symbol})]: {error}")
            return {}
        finally:
            conn.close()

    def select_last_position(self, symbol: str, account: str) -> dict:
        """Retorna {'stock': qty, 'basico': costo_promedio} desde booktrading. Dict vacío si no hay posición."""
        conn = self._conectar(tabla="select.booktrading")
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT stock, basico FROM booktrading "
                "WHERE simbolo = %s AND cuenta = %s "
                "ORDER BY fechahora DESC LIMIT 1",
                (symbol, account),
            )
            row = cursor.fetchone()
            if not row:
                return {}
            return {"stock": float(row[0] or 0), "basico": float(row[1] or 0)}
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::select_last_position({symbol})]: {error}")
            return {}
        finally:
            conn.close()

    def insert_positioning(self, rows: list) -> int:
        """Upsert en crypto_positioning. rows = [(symbol, fecha, ls_cuentas, ls_top_pos, taker, oi), ...]

        Binance solo expone los ultimos 31 dias de estas series, asi que el valor de la tabla es acumular:
        se reescribe el dia por si la corrida anterior lo trajo incompleto, y los dias ya fuera de la ventana
        del endpoint quedan intactos."""
        if not rows:
            return 0
        conn = self._conectar(tabla="insert.crypto_positioning")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.executemany(
                "INSERT INTO crypto_positioning "
                "(symbol, fecha, ls_cuentas, ls_top_pos, taker_ratio, open_interest) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "ON DUPLICATE KEY UPDATE ls_cuentas=VALUES(ls_cuentas), ls_top_pos=VALUES(ls_top_pos), "
                "taker_ratio=VALUES(taker_ratio), open_interest=VALUES(open_interest)",
                rows,
            )
            conn.commit()
            return cursor.rowcount
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::insert_positioning]: {error}")
            return 0
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def load_positioning(self, symbols=None, dias: int = 30) -> dict:
        """Devuelve {symbol: [{fecha, ls_cuentas, ls_top_pos, taker_ratio, open_interest}, ...]} por fecha ASC.

        `dias` cuenta hacia atras desde hoy. Sin `symbols` trae todos los pares de la tabla."""
        conn = self._conectar(tabla="select.crypto_positioning")
        cursor = None
        try:
            cursor = conn.cursor()
            qry = ("SELECT symbol, fecha, ls_cuentas, ls_top_pos, taker_ratio, open_interest "
                   "FROM crypto_positioning WHERE fecha >= %s")
            params = [(datetime.now() - timedelta(days=int(dias))).date()]
            if symbols:
                lista = [symbols] if isinstance(symbols, str) else list(symbols)
                qry += " AND symbol IN ({})".format(", ".join(["%s"] * len(lista)))
                params.extend(lista)
            cursor.execute(qry + " ORDER BY symbol, fecha ASC", params)
            salida = {}
            for sym, fecha, lsc, lst, tk, oi in cursor.fetchall():
                salida.setdefault(sym, []).append({
                    "fecha": fecha,
                    "ls_cuentas": float(lsc) if lsc is not None else None,
                    "ls_top_pos": float(lst) if lst is not None else None,
                    "taker_ratio": float(tk) if tk is not None else None,
                    "open_interest": float(oi) if oi is not None else None,
                })
            return salida
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_positioning]: {error}")
            return {}
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def load_universo_valoracion(self, account) -> list:
        """Filas de `market` que entran a la foto semanal de valoración: Stock sin ETF ('X') ni cripto ('C').
        Trae los insumos de `valoracion` y `ejes_radar`, más los que la foto guarda crudos.

        `fx_balance` es el de la última foto: el voto Val de la Señal corre cada 5 min y no baja tipos de cambio.
        `sync_valoracion_semanal` lo pisa con la tasa del día. NULL si el símbolo no estaba en esa foto."""
        columnas = (
            "symbol", "encartera", "sector", "industry", "lastPrice", "currency", "financialCurrency",
            "trailingAnnualDividendRate", "dividendRate", "dividendYield", "payoutRatio", "trazaDividends",
            "trailingPE", "forwardPE", "priceToBook", "trailingEps", "forwardEps", "revenueGrowth", "earningsGrowth",
            "returnOnEquity", "returnOnAssets", "operatingMargins", "totalDebt", "freeCashflow", "marketCap",
            "targetMeanPrice", "inst_score", "fh_count", "consenso_tag", "consenso_suma",
        ) + _COLS_HISTORIA_EMPRESA
        conn = self._conectar(tabla="select.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"SELECT {', '.join('m.' + c for c in columnas)}, vh.fx_balance "
                "FROM market m "
                "LEFT JOIN valoracion_historia vh ON vh.account = m.account AND vh.symbol = m.symbol "
                "AND vh.fecha = (SELECT MAX(fecha) FROM valoracion_historia WHERE account = %s) "
                "WHERE m.account = %s AND m.categoriaActivo NOT IN ('X', 'C')",
                (account, account),
            )
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_universo_valoracion]: {error}")
            return []
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def insert_valoracion_historia(self, filas: list) -> int:
        """Upsert de la foto semanal en valoracion_historia. filas = dicts con las columnas de la tabla.

        Si el agente corre dos veces el mismo día, la segunda foto reescribe la primera (`uq_valoracion_historia`)."""
        if not filas:
            return 0
        cols = (
            "account", "symbol", "fecha", "encartera", "sector", "industry", "precio",
            "eje_valor", "eje_futuro", "eje_pasado", "eje_salud", "eje_dividendo",
            "val_metodo", "val_desvio", "val_voto", "val_media", "val_cobertura", "val_motivos",
            "consenso_tag", "consenso_suma", "trailingPE", "forwardPE", "priceToBook", "trailingEps", "forwardEps",
            "dividendYield", "dividendRate", "trailingAnnualDividendRate", "payoutRatio", "returnOnEquity",
            "returnOnAssets", "operatingMargins", "revenueGrowth", "earningsGrowth", "totalDebt", "freeCashflow",
            "marketCap", "targetMeanPrice", "inst_score", "fh_count", "currency", "financialCurrency", "fx_balance",
        ) + _COLS_HISTORIA_EMPRESA
        clave = ("account", "symbol", "fecha")
        conn = self._conectar(tabla="insert.valoracion_historia")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.executemany(
                "INSERT INTO valoracion_historia ({}) VALUES ({}) ON DUPLICATE KEY UPDATE {}".format(
                    ", ".join(cols),
                    ", ".join(["%s"] * len(cols)),
                    ", ".join(f"{c}=VALUES({c})" for c in cols if c not in clave),
                ),
                [tuple(f.get(c) for c in cols) for f in filas],
            )
            conn.commit()
            return cursor.rowcount
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::insert_valoracion_historia]: {error}")
            return 0
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def load_radar(self, account, symbol=None, fotos=1, universo=False, columnas=None) -> list:
        """Ejes del radar de las últimas `fotos` fechas de `valoracion_historia`, sin calcular nada.

        Con `symbol`, solo ese símbolo. Con `universo`, todas las filas: los pares de la mediana del sector.
        Si no, los símbolos en cartera en la última foto, con su historia completa aunque antes no estuvieran
        en cartera. Devuelve dicts ordenados por símbolo y fecha DESC: la primera fila de cada símbolo es su
        foto más nueva. [] si no hay foto o la BD falla. `columnas` reemplaza a las del radar: la pantalla
        Historia lee con esto las columnas de empresa de la foto."""
        columnas = columnas or (
            "symbol", "fecha", "encartera", "sector", "industry", "precio", "eje_valor", "eje_futuro",
            "eje_pasado", "eje_salud", "eje_dividendo", "consenso_tag", "consenso_suma",
        )
        if symbol:
            filtro, params = "vh.symbol = %s", [symbol]
        elif universo:
            filtro, params = "1 = 1", []
        else:
            filtro = (
                "vh.symbol IN (SELECT symbol FROM valoracion_historia WHERE account = %s AND encartera = 'Y' "
                "AND fecha = (SELECT MAX(fecha) FROM valoracion_historia WHERE account = %s))"
            )
            params = [account, account]
        conn = self._conectar(tabla="select.valoracion_historia")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"SELECT {', '.join('vh.' + c for c in columnas)} "
                "FROM valoracion_historia vh "
                "JOIN (SELECT DISTINCT fecha FROM valoracion_historia WHERE account = %s "
                "ORDER BY fecha DESC LIMIT %s) f ON f.fecha = vh.fecha "
                f"WHERE vh.account = %s AND {filtro} "
                "ORDER BY vh.symbol, vh.fecha DESC",
                [account, int(fotos), account] + params,
            )
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_radar]: {error}")
            return []
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def load_historia_13f(self, symbol) -> dict:
        """Historia cruda del 13F de un símbolo, sin calcular nada: la arma `historia_13f` (`edgar_13f.py`).

        Devuelve {"filas": [(fund_id, report_date, shares, operation)] de las acciones (STK),
        "presencia": [(fund_id, report_date)] de cualquier 13F cargado de esos fondos, "nombres": {fund_id: nombre}}.
        La presencia dice si el fondo presentó un 13F ese trimestre aunque no nombre al símbolo: es lo que separa
        una salida de un trimestre sin carga. Se mide en `fund_holdings`, no en `fund_filings`. {} si la BD falla."""
        conn = self._conectar(tabla="select.fund_holdings")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT fund_id, report_date, shares, operation FROM fund_holdings "
                "WHERE symbol = %s AND option_type = 'STK'",
                (symbol,),
            )
            filas = cursor.fetchall()
            ids = sorted({f[0] for f in filas})
            if not ids:
                return {"filas": [], "presencia": [], "nombres": {}}
            marcas = ", ".join(["%s"] * len(ids))
            cursor.execute(f"SELECT DISTINCT fund_id, report_date FROM fund_holdings WHERE fund_id IN ({marcas})", ids)
            presencia = cursor.fetchall()
            cursor.execute(f"SELECT id, fund_name FROM funds WHERE id IN ({marcas})", ids)
            return {"filas": filas, "presencia": presencia, "nombres": dict(cursor.fetchall())}
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_historia_13f]: {error}")
            return {}
        finally:
            if cursor:
                cursor.close()
            conn.close()
