from Modulos_Mysql import BDsystem
from Modulos_python import datetime, timedelta, connect, logging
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

    def beta_cartera(self, account) -> dict:
        """Beta de la cartera Stock ponderado por valor de mercado: el β del %Mrg/Risk.
        Unica fuente: la usan Agente_StockBeta, que alimenta el panel, y Analisis. Un simbolo sin fila en `market` o
        sin beta pondera con 1,0. Hasta el 2026-12-07 el agente y Analisis lo calculaban cada uno con su consulta.
        """
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                """SELECT I.mrkprice * I.position, M.beta FROM inversion I
                   LEFT JOIN market M ON M.symbol = I.ticket AND M.account = I.useraccount
                   WHERE I.useraccount = %s AND I.tipoinv = 'Stock' AND I.iactiva = 'Y' AND I.position > 0""",
                (account,),
            )
            filas = cursor.fetchall()
        except (Exception, connect.Error) as e:
            _logger.error(f"beta_cartera(): {e}")
            return {"beta": None, "motivo": "error_bd"}
        total = sum(float(valor or 0) for valor, _ in filas)
        if total <= 0:
            return {"beta": None, "motivo": "sin_posiciones"}
        sin_beta = sum(1 for _, beta in filas if beta is None)
        beta = sum(float(valor or 0) / total * (1.0 if b is None else float(b)) for valor, b in filas)
        return {"beta": round(max(beta, 0.1), 3), "posiciones": len(filas), "sin_beta": sin_beta}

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

    def delete(self, symbol, account, motivo=None):
        """Elimina un símbolo de fund_holdings y luego de market.
        Con motivo, antes copia la fila a market_salidas (cuenta, símbolo, día, motivo y último precio), en la misma
        transacción: si el registro falla, no se borra nada. Devuelve True si borró sin error."""
        conn = self._conectar(tabla="delete.market")
        if conn is None:
            return False
        try:
            cursor = conn.cursor()
            if motivo:
                cursor.execute(
                    "INSERT INTO market_salidas (account, symbol, fecha, motivo, lastPrice) "
                    "SELECT account, symbol, CURDATE(), %s, lastPrice FROM market WHERE symbol = %s AND account = %s",
                    (motivo, symbol, account),
                )
            cursor.execute("DELETE FROM fund_holdings WHERE symbol = %s", (symbol,))
            cursor.execute("DELETE FROM market WHERE symbol = %s AND account = %s", (symbol, account))
            conn.commit()
            return True
        except (Exception, connect.Error) as error:
            conn.rollback()
            _logger.error(f"delete({symbol}, {motivo}): {error}")
            return False
        finally:
            conn.close()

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

    def load_market_inst_fields(self, account: str) -> dict:
        """Retorna {symbol: {inst_ownership_pct, floatShares, sharesOutstanding, sec_form}}."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT symbol, inst_ownership_pct, floatShares, sharesOutstanding, sec_form "
                "FROM market WHERE account = %s AND categoriaActivo != 'X'",
                (account,),
            )
            return {
                row[0]: {
                    "inst_ownership_pct": row[1],
                    "floatShares": row[2],
                    "sharesOutstanding": row[3],
                    "sec_form": row[4],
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
                "COALESCE(m.country, c.country) AS country, "
                "COALESCE(m.dividendRate, c.dividend_rate) AS dividendRate, "
                # mismo cálculo que el dividendYield de Yahoo: dividendRate y precio están en la moneda de cotización
                "COALESCE(m.dividendYield, 100 * c.dividend_rate / NULLIF(c.last_price, 0)) AS dividendYield, "
                "c.val_desvio, c.val_trampa "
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

    def load_youtube_candidatos_incomplete(self, limit: int = 5) -> list:
        """Retorna símbolos pending con campos incompletos (website/sector/market_cap/dividend_rate nulos) o con la
        valoración por dividendo sin calcular o de más de 7 días."""
        conn = self._conectar(tabla="select.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT symbol FROM youtube_candidatos "
                "WHERE status = 'pending' "
                "AND (website IS NULL OR sector IS NULL OR market_cap IS NULL OR market_cap = 0 "
                "     OR country IS NULL OR last_price IS NULL OR last_price = 0 OR dividend_rate IS NULL "
                "     OR val_update IS NULL OR val_update < NOW() - INTERVAL 7 DAY) "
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
        dividend_rate: float = None,
        val: dict = None,
    ) -> None:
        """Actualiza solo los campos proporcionados (no pisa valores existentes). La valoración `val` (`desvio`,
        `trampa`) sí se pisa: es la de la última descarga."""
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
        if dividend_rate is not None:
            # 0 es "no paga" medido: se guarda, a diferencia de market_cap y last_price
            parts.append("dividend_rate = COALESCE(dividend_rate, %s)")
            params.append(dividend_rate)
        if val is not None:
            parts.append("val_desvio = %s, val_trampa = %s, val_update = NOW()")
            params.extend([val["desvio"], val["trampa"]])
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
        cols = (
            "account", "symbol", "fecha", "encartera", "sector", "industry", "precio",
            "eje_valor", "eje_futuro", "eje_pasado", "eje_salud", "eje_dividendo",
            "val_metodo", "val_desvio", "val_voto", "val_media", "val_cobertura", "val_motivos",
            "consenso_tag", "consenso_suma", "trailingPE", "forwardPE", "priceToBook", "trailingEps", "forwardEps",
            "dividendYield", "dividendRate", "trailingAnnualDividendRate", "payoutRatio", "returnOnEquity",
            "returnOnAssets", "operatingMargins", "revenueGrowth", "earningsGrowth", "totalDebt", "freeCashflow",
            "marketCap", "targetMeanPrice", "inst_score", "fh_count", "currency", "financialCurrency", "fx_balance",
        ) + _COLS_HISTORIA_EMPRESA
        return self._upsert("valoracion_historia", cols, ("account", "symbol", "fecha"), filas)

    def insert_valoracion_sec(self, filas: list) -> int:
        """Upsert de los anuales y los 12 meses de la SEC en valoracion_sec. filas = dicts con las columnas de la tabla.

        Los importes van en la moneda de los estados (`moneda`); `precio` y `mcap`, en la de cotización, al cierre
        del período (`fin`). La fila de 12 meses lleva form 10-Q y cierra en ese 10-Q. Volver a cargar un período
        reescribe su fila (`uq_valoracion_sec`). El retorno es el rowcount del upsert: sirve para detectar el fallo
        (0), no para contar filas."""
        cols = (
            "symbol", "cik", "sic", "fin", "form", "accn", "presentado", "moneda", "moneda_cotizacion", "fx_prom",
            "fx_fin", "ingresos", "costo_ventas", "res_bruto", "gastos_op", "res_operativo", "res_antes_imp",
            "part_asociadas", "impuestos", "minoritarios", "discontinuadas", "res_neto", "nii", "div_preferentes",
            "neto_comunes", "neto_diluido", "bpa", "bpa_diluido", "acciones_prom", "acciones_dil", "da", "intereses",
            "flujo_operativo", "flujo_inversion", "capex", "dividendos", "caja", "deuda", "patrimonio", "activos",
            "acciones", "ebit", "ebitda", "fcf", "deuda_neta", "hueco_inversion", "precio", "mcap", "pe", "pb",
            "fcf_yield", "div_yield", "payout", "payout_fcf", "dn_ebitda", "cob_intereses", "roe", "ev_ebitda",
            "ev_ventas", "roic", "roa", "margen_ebitda", "origen", "banderas", "faltan",
        )
        return self._upsert("valoracion_sec", cols, ("symbol", "fin"), filas)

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

    def _upsert(self, tabla, cols, clave, filas) -> int:
        """INSERT ... ON DUPLICATE KEY UPDATE de `filas` (dicts) en `tabla`: actualiza todo lo que no es `clave`.
        Devuelve el rowcount (1 por insert, 2 por update) o 0 si no hay filas o la BD falla."""
        if not filas:
            return 0
        conn = self._conectar(tabla=f"insert.{tabla}")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.executemany(
                "INSERT INTO {} ({}) VALUES ({}) ON DUPLICATE KEY UPDATE {}".format(
                    tabla,
                    ", ".join(cols),
                    ", ".join(["%s"] * len(cols)),
                    ", ".join(f"{c}=VALUES({c})" for c in cols if c not in clave),
                ),
                [tuple(f.get(c) for c in cols) for f in filas],
            )
            conn.commit()
            return cursor.rowcount
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::_upsert {tabla}]: {error}")
            return 0
        finally:
            if cursor:
                cursor.close()
            conn.close()
