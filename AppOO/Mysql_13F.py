from Modulos_Mysql import BDsystem
from Modulos_python import date, timedelta, connect, logging


_logger = logging.getLogger("Mysql")
_13F_PLAZO_DIAS = 45


def _ventanas_13f(hoy: date) -> tuple:
    """(corte, previo) del 13F vigente: corte es el dia siguiente al cierre del ultimo trimestre cuyo plazo de
    presentacion (cierre + 45 dias, corrido al lunes si cae en fin de semana) ya vencio, y previo el comienzo del
    trimestre anterior. El 22-12-2026 son el 01-10 y el 01-07: los filings del cierre de setiembre."""
    corte = date(hoy.year, 3 * ((hoy.month - 1) // 3) + 1, 1)
    while True:
        plazo = corte - timedelta(days=1) + timedelta(days=_13F_PLAZO_DIAS)
        plazo += timedelta(days=(7 - plazo.weekday()) % 7 if plazo.weekday() >= 5 else 0)
        previo = date(corte.year - (corte.month <= 3), (corte.month - 4) % 12 + 1, 1)
        if plazo < hoy:
            return corte, previo
        corte = previo


class Fondos13F(BDsystem):  # ----------------------------------------------------------------------------------------
    """
    clase para manejar operaciones: select, insert y update sobre las tablas del 13F (funds, fund_filings y
    fund_holdings) y la columna market.cusip."""

    def __init__(self):
        self.display = False

    def _conectar(self, tabla=None):
        conn = BDsystem.connect_dbase(tabla, display=self.display)
        return conn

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

    def load_all_funds_with_cik(self, account: str = None) -> list:
        """Retorna lista de (fund_name, cik) con CIK asignado, ordenada por cik.

        Si se pasa account, filtra solo fondos que tienen holdings en símbolos
        de la tabla market para esa cuenta (Opción B — ~7.7K vs 98K total), mas los que nunca bajaron un 13F:
        sin eso un fondo nuevo del padron no tiene holdings y no entra nunca. Hasta el 2026-12-22 quedaban afuera
        los 533 fondos sin filing, entre ellos las entidades nuevas de Vanguard.
        """
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            if account:
                cursor.execute(
                    "SELECT DISTINCT f.fund_name, f.cik FROM funds f "
                    "INNER JOIN fund_holdings fh ON fh.fund_id = f.id "
                    "INNER JOIN market m ON m.symbol = fh.symbol AND m.account = %s "
                    "WHERE f.cik IS NOT NULL "
                    "UNION SELECT f.fund_name, f.cik FROM funds f "
                    "WHERE f.cik IS NOT NULL AND NOT EXISTS (SELECT 1 FROM fund_filings ff WHERE ff.cik = f.cik) "
                    "ORDER BY cik",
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

    def load_fund_filings_all(self, processed: int = None) -> list:
        """Retorna lista de {filename, cik, filing_date} de los filings en BD, del mas viejo al mas nuevo.
        processed filtra por estado (0 en cola, 1 cargado, 2 no cargable); None trae todos."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            if processed is None:
                cursor.execute("SELECT filename, cik, filing_date FROM fund_filings ORDER BY filing_date ASC")
            else:
                cursor.execute(
                    "SELECT filename, cik, filing_date FROM fund_filings WHERE processed = %s ORDER BY filing_date ASC",
                    (processed,),
                )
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
        """Retorna {symbol: {fh_count, fh_total_value, fh_buy_ratio, fh_sell_ratio, fh_call_count, fh_put_count,
        fh_call_shares, fh_put_shares, new_entrants, full_exits, delta_call_shares, delta_put_shares}}.

        Cuenta solo los fondos cuyo ultimo 13F cargado es del periodo vigente (`_ventanas_13f`) y trae el simbolo.
        El 13F nunca informa una posicion en cero: el fondo que presento sin el simbolo salio. Cada fondo se compara
        contra su 13F anterior, si es del periodo previo; si no, no hay contra que comparar. Es la regla corregida
        de `historia_13f` (`edgar_13f.py`), con el periodo del plazo de presentacion en vez del trimestre calendario:
        - fh_count: fondos con el simbolo en su ultimo 13F (acciones directas, option_type='STK').
        - new_entrants: lo tienen y su 13F anterior no. full_exits: lo tenian y su ultimo 13F no.
        - fh_buy_ratio = (nuevos + suben) / base y fh_sell_ratio = (bajan + salen) / base, con base = nuevos +
          suben + mantienen + bajan + salen: el fondo sin 13F anterior cuenta en fh_count y no en la base.
          Tampoco entra si el simbolo no tiene filas hasta la fecha de ese 13F anterior: un cusip aprendido tarde
          no tiene historia, y su ausencia no es una compra (RIO leia 100% de compras).
        - fh_call_count/fh_put_count y fh_call_shares/fh_put_shares: las opciones de esos mismos ultimos 13F.
        La presencia de un 13F se mide en `fund_holdings`, como en `load_historia_13f`.
        Hasta el 2026-12-22 contaba la ultima fila de cada fondo sin limite de antiguedad: CIG tenia 250 fondos,
        50 de ellos ya salidos o sin 13F desde enero (WhaleWisdom: 210)."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            corte, previo = _ventanas_13f(date.today())
            cursor.execute(
                """
                WITH filings AS (
                    SELECT fund_id, report_date AS ult,
                        LAG(report_date) OVER (PARTITION BY fund_id ORDER BY report_date) AS ant,
                        ROW_NUMBER() OVER (PARTITION BY fund_id ORDER BY report_date DESC) AS rn
                    FROM (SELECT DISTINCT fund_id, report_date FROM fund_holdings) p
                ),
                vigentes AS (
                    SELECT fund_id, ult, CASE WHEN ant >= %(previo)s THEN ant END AS ant
                    FROM filings WHERE rn = 1 AND ult >= %(corte)s
                ),
                ahora AS (
                    SELECT fh.fund_id, fh.symbol, fh.option_type, SUM(fh.shares) AS shares,
                        SUM(fh.value) AS value, v.ant
                    FROM fund_holdings fh
                    JOIN vigentes v ON v.fund_id = fh.fund_id AND fh.report_date = v.ult
                    GROUP BY fh.fund_id, fh.symbol, fh.option_type, v.ant
                ),
                antes AS (
                    SELECT fh.fund_id, fh.symbol, SUM(fh.shares) AS shares
                    FROM fund_holdings fh
                    JOIN vigentes v ON v.fund_id = fh.fund_id AND fh.report_date = v.ant
                    WHERE fh.option_type = 'STK'
                    GROUP BY fh.fund_id, fh.symbol
                ),
                desde AS (
                    SELECT symbol, MIN(report_date) AS primera
                    FROM fund_holdings WHERE option_type = 'STK' GROUP BY symbol
                ),
                mov AS (
                    SELECT a.symbol,
                        CASE WHEN p.shares IS NULL THEN IF(a.ant IS NULL OR d.primera > a.ant, 'SIN_ANT', 'NUEVO')
                            WHEN a.shares > p.shares THEN 'SUBE' WHEN a.shares < p.shares THEN 'BAJA'
                            ELSE 'MANTIENE' END AS movimiento
                    FROM ahora a LEFT JOIN antes p ON p.fund_id = a.fund_id AND p.symbol = a.symbol
                    JOIN desde d ON d.symbol = a.symbol
                    WHERE a.option_type = 'STK'
                    UNION ALL
                    SELECT p.symbol, 'SALE'
                    FROM antes p
                    LEFT JOIN ahora a ON a.fund_id = p.fund_id AND a.symbol = p.symbol AND a.option_type = 'STK'
                    WHERE a.fund_id IS NULL
                ),
                tenencia AS (
                    SELECT symbol,
                        SUM(option_type = 'STK') AS fh_count,
                        SUM(CASE WHEN option_type = 'STK' THEN value ELSE 0 END) AS fh_total_value,
                        SUM(option_type = 'CALL') AS fh_call_count,
                        SUM(option_type = 'PUT') AS fh_put_count,
                        SUM(CASE WHEN option_type = 'CALL' THEN shares ELSE 0 END) AS fh_call_shares,
                        SUM(CASE WHEN option_type = 'PUT' THEN shares ELSE 0 END) AS fh_put_shares
                    FROM ahora GROUP BY symbol
                ),
                movimientos AS (
                    SELECT symbol,
                        SUM(movimiento = 'NUEVO') AS nuevos,
                        SUM(movimiento IN ('NUEVO', 'SUBE')) AS compran,
                        SUM(movimiento IN ('BAJA', 'SALE')) AS venden,
                        SUM(movimiento = 'SALE') AS salen,
                        SUM(movimiento <> 'SIN_ANT') AS base
                    FROM mov GROUP BY symbol
                )
                SELECT t.symbol, t.fh_count, t.fh_total_value,
                    m.compran / NULLIF(m.base, 0), m.venden / NULLIF(m.base, 0),
                    t.fh_call_count, t.fh_put_count, t.fh_call_shares, t.fh_put_shares, m.nuevos, m.salen
                FROM tenencia t LEFT JOIN movimientos m ON m.symbol = t.symbol
                WHERE t.fh_count > 0
            """,
                {"corte": corte, "previo": previo},
            )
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
