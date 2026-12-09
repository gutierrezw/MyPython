from Modulos_Mysql import BDsystem
from Modulos_python import datetime, time, timedelta, connect, logging
from Modulos_Utilitarios import is_none, read_json_tmp, write_json_tmp


_logger = logging.getLogger("Mysql")


class IPerformance(BDsystem):  # ------------------------------------------------------------------------------------
    """
    clase para manejar: select, insert y update sobre Diaria y Performa_inversion."""

    def __init__(self):
        self.display = False

    def _conectar(self, tabla=None):
        conn = BDsystem.connect_dbase(tabla, display=self.display)
        return conn

    def select_performa_inversion(self, account=None, vehiculo=None, accion=None, referencia=None):
        """
        @param account: id cuenta de inversion
        @param vehiculo: tipo de inversión acciones, Crypto
        @param accion: tipo de consulta
        @param referencia: Qué índice acompaña el vehículo de inversión
        @return: entrega lista de filas según parámetros de entrada."""

        conn = self._conectar(tabla="select.performa_inversion")
        try:
            cursor = conn.cursor()

            # consolida múltiples cuentas por vehículo (FCI: BBVA.ARS = BBVA0001 + SANT0001)
            if is_none(account):
                qry = """SELECT fechaclose,
                                sum(p_referencia) / COUNT(DISTINCT idcuenta) AS p_referencia,
                                sum(p_vehiculo)                               AS p_vehiculo,
                                sum(gyp_dia)                                  AS gyp_dia,
                                sum(nr_gyp)                                   AS nr_gyp,
                                sum(value)                                    AS value,
                                sum(costo_base)                               AS costo_base,
                                sum(dividends)                                AS dividends
                         FROM performa_inversion
                        WHERE vehiculo = '%s'
                        GROUP BY fechaclose
                        ORDER BY fechaclose ASC;"""
                cursor.execute(qry % vehiculo)
                sql = cursor.fetchall()

            # uso mas frecuente para sumar valores por account y vehiculo
            elif is_none(accion) and is_none(referencia):
                qry = """SELECT fechaclose, p_referencia, p_vehiculo, nr_gyp, value, costo_base,
                               gyp_dia, dividends
                        FROM performa_inversion
                        WHERE idcuenta = '%s'  AND vehiculo = '%s' ORDER by fechaclose ASC;"""
                cursor.execute(qry % (account, vehiculo))
                sql = cursor.fetchall()

            # consulta por acción y referencia específica
            elif not is_none(accion) and not is_none(referencia):
                qry = """SELECT * FROM performa_inversion WHERE idcuenta = '%s'  AND vehiculo = '%s' 
                                                            AND fechaclose ='%s' AND referencia = '%s';"""
                cursor.execute(qry % (account, vehiculo, accion, referencia))
                sql = cursor.fetchone()

            elif accion == "last":
                qry = """SELECT fechaclose, p_referencia, p_vehiculo FROM performa_inversion a
                        WHERE fechaclose = (SElECT max(fechaclose)  FROM performa_inversion
                                            WHERE idcuenta = a.idcuenta AND vehiculo = a.vehiculo)
                        AND idcuenta = '%s' AND vehiculo = '%s';"""
                cursor.execute(qry % (account, vehiculo))
                sql = cursor.fetchone()

            elif accion == "first":
                qry = """SELECT min(fechaclose) FROM performa_inversion 
                                                WHERE idcuenta = '%s' AND vehiculo = '%s';"""
                cursor.execute(qry % (account, vehiculo))
                sql = cursor.fetchone()
            else:
                qry = """SELECT * FROM performa_inversion 
                                WHERE idcuenta = '%s' AND vehiculo = '%s';"""
                cursor.execute(qry % (account, vehiculo))
                sql = cursor.fetchall()

            ix = [columna[0] for columna in cursor.description]
            return sql, ix
        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"Mysql:: select_performa_inversion(): {error}")
        finally:
            cursor.close()
            conn.close()

    def select_bbva_ars_cashflows(self, categoria="BBVA.ARS", cuentas=("BBVA0001", "SANT0001")):
        """
        Retorna flujos netos diarios de capital (USD) inyectado en el vehículo/categoría indicado
        (BBVA.ARS por defecto, o Stock/Crypto pasando categoria+cuentas).
        Usa cantidad × preciotrans / factor_cambio: el cash real que entró o salió en cada
        transacción. No usar basico — es el promedio móvil de la posición, no el precio de la
        operación, así que infla el flujo (Stock: 93.068 contra 51.222 reales).
        """
        if isinstance(cuentas, str):
            cuentas = (cuentas,)
        conn = self._conectar(tabla="select.bbva_ars_cashflows")
        try:
            cursor = conn.cursor()
            placeholders = ", ".join(["%s"] * len(cuentas))
            qry = f"""
                SELECT DATE(fechahora) AS fecha,
                       SUM(cantidad * preciotrans / NULLIF(factor_cambio, 0)) AS usd_invested
                FROM booktrading
                WHERE cuenta IN ({placeholders}) AND categoria = %s
                GROUP BY fecha
                ORDER BY fecha ASC
            """
            cursor.execute(qry, (*cuentas, categoria))
            rows = cursor.fetchall()
            return rows if rows else []
        except Exception as e:
            print(f"Mysql:: select_bbva_ars_cashflows(): {e}")
            return []
        finally:
            cursor.close()
            conn.close()

    def select_resumen_por_vehiculo(self, account=None):
        """Retorna G/P+Div acumulados por vehículo para 30, 60 y 90 días."""
        conn = self._conectar(tabla="select.resumen_por_vehiculo")
        try:
            cursor = conn.cursor()
            qry = """SELECT vehiculo,
                            SUM(CASE WHEN fechaclose >= DATE_SUB(CURDATE(), INTERVAL 30 DAY)
                                     THEN gyp_dia + dividends ELSE 0 END) AS d30,
                            SUM(CASE WHEN fechaclose >= DATE_SUB(CURDATE(), INTERVAL 60 DAY)
                                     THEN gyp_dia + dividends ELSE 0 END) AS d60,
                            SUM(CASE WHEN fechaclose >= DATE_SUB(CURDATE(), INTERVAL 90 DAY)
                                     THEN gyp_dia + dividends ELSE 0 END) AS d90
                       FROM performa_inversion
                      WHERE fechaclose >= DATE_SUB(CURDATE(), INTERVAL 90 DAY)
                        {where_account}
                      GROUP BY vehiculo
                      ORDER BY d90 DESC"""
            where = "AND idcuenta = %s" if account else ""
            if account:
                cursor.execute(qry.format(where_account=where), (account,))
            else:
                cursor.execute(qry.format(where_account=where))
            rows = cursor.fetchall()
            ix = [c[0] for c in cursor.description]
            return rows, ix
        except Exception as e:
            print(f"Mysql:: select_resumen_por_vehiculo(): {e}")
            return [], []
        finally:
            cursor.close()
            conn.close()

    def insert_performa_inversion(self, values=None):
        """
        @param values: de campos a actualizar en tabla performa_inversiones
        @return: insert de registros en performa_inversiones
        """
        conn = self._conectar(tabla="insert.performa_inversion")
        try:
            cursor = conn.cursor()
            valuesins = list()
            qry = "INSERT INTO performa_inversion ("

            for keys, vals in values.items():
                qry = qry + keys + ", "
                valuesins.append(vals)

            valuesins.append(datetime.now())

            valuesupd = tuple(valuesins)
            qry += " timestamp) VALUES ({});".format(",".join("%s" for _ in range(len(valuesins))))
            cursor.execute(qry, valuesupd)

            conn.commit()
            cursor.close()

        except (Exception, EncodingWarning, connect.Error) as error:
            _logger.error(f"insert_performa_inversion(): {error}")
        finally:
            if conn:
                conn.close()

    def select_diaria_performance(self, accion=None, account=None, date=None, symbol=None):
        """
        @param accion: parametro indicativo para seleccionar last o firth de la diaria
        @param account: id de cuenta inversionista
        @param date: fecha de consulta
        @param symbol: ticket a consultar
        @return: lista de activos y rendimiento por fecha
        """
        try:
            conn = self._conectar(tabla="select.traza.performa")
            cursor = conn.cursor()
            qry, sql, ix = " ", list(), list()

            if not is_none(symbol) and is_none(date) and is_none(accion):
                qry = """SELECT * FROM diaria_performance WHERE account= '%s' AND symbol = '%s';"""
                cursor.execute(qry % (account, symbol))
                sql = cursor.fetchall()

            elif not is_none(symbol) and is_none(date) and (accion == "last"):
                qry = """SELECT * FROM diaria_performance WHERE account= '%s' AND symbol = '%s' AND
                                    Date = (SELECT max(Date) FROM diaria_performance 
                                                WHERE account= '%s' AND symbol = '%s');"""
                cursor.execute(qry % (account, symbol, account, symbol))
                sql = cursor.fetchone()

            elif not is_none(symbol) and not is_none(date) and is_none(accion):

                qry = """SELECT * FROM diaria_performance WHERE account= '%s' AND Date = '%s' AND symbol = '%s';"""
                cursor.execute(qry % (account, symbol, date))
                sql = cursor.fetchall()

            # Query para extraer perfromace global en 3 o 6 ultimos meses
            elif symbol == "all" and not is_none(date) and (accion == "hasta"):
                qry = """SELECT * FROM diaria_performance WHERE Date >= '%s' 
                        ORDER BY Date DESC;"""
                cursor.execute(qry % (date))
                sql = cursor.fetchall()

            elif is_none(symbol) and not is_none(date) and is_none(accion):
                qry = """SELECT * FROM diaria_performance WHERE account= '%s' AND Date = '%s';"""
                cursor.execute(qry % (account, date))
                sql = cursor.fetchall()

            elif is_none(symbol) and not is_none(date) and (accion == "desde"):
                qry = """SELECT * FROM diaria_performance WHERE account= '%s' AND Date >= '%s';"""
                cursor.execute(qry % (account, date))
                sql = cursor.fetchall()

            elif is_none(symbol) and is_none(date) and is_none(accion):
                qry = """SELECT * FROM diaria_performance WHERE account= '%s' ORDER by date ASC;"""
                cursor.execute(qry % account)
                sql = cursor.fetchall()

            ix = [columna[0] for columna in cursor.description]
            sql = sql if not is_none(sql) else []
            return sql, ix

        except (Exception, EncodingWarning, connect.Error) as error:
            _logger.error(f"select_diaria_performance(): {error}")

    def insert_diaria_performance(self, values=None, symbol="SPX"):
        """@param values:   lista de valores de campos a insertar
        @param symbol: ticket a consultar en booktrading
        @return:
        """
        adj = values.get("AdjClose") if values else None
        if adj is None or str(adj).lower() == "nan":
            return
        conn = self._conectar(tabla="insert.diaria_performance")
        try:
            cursor = conn.cursor()
            valuesins = list()

            qry = "INSERT INTO diaria_performance ("
            for keys, vals in values.items():
                qry = qry + keys + ", "
                valuesins.append(vals)

            valuesins.append(symbol)
            placeholders = ",".join("%s" for _ in range(len(valuesins)))
            cols = [k for k in values.keys()] + ["symbol"]
            update_clause = ", ".join(f"{c}=VALUES({c})" for c in cols)
            qry += f"symbol) VALUES ({placeholders}) ON DUPLICATE KEY UPDATE {update_clause};"
            cursor.execute(qry, tuple(valuesins))
        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"Mysql:: insert_diaria_performance()]: {error} {qry}={tuple(valuesins)}")
        finally:
            conn.commit()
            cursor.close()
            conn.close()

    def purgar_desde(self, account, vehiculo, desde, diaria=True):
        """Elimina registros de diaria_performance y performa_inversion a partir de una fecha.

        Uso: reparación de datos corruptos — permite que schedule_diario reconstruya
        ambas tablas desde 'desde' en el próximo ciclo. Con diaria=False borra solo la performa:
        la usa proceso_update_performance cuando la diaria ya está bien y la performa quedó vieja.

        Args:
            account:  idcuenta de la sesion del vehículo
            vehiculo: tipo de inversión (ej: 'Stock', 'Crypto')
            desde:    date o str 'YYYY-MM-DD' — fecha de inicio de la purga (inclusive)
            diaria:   False deja la diaria intacta y borra solo la performa

        Returns:
            dict con claves 'diaria' y 'performa' indicando filas eliminadas en cada tabla.
        """
        conn = self._conectar(tabla="purgar_desde")
        try:
            cursor = conn.cursor()
            n_diaria = 0
            if diaria:
                cursor.execute(
                    "DELETE FROM diaria_performance WHERE account = %s AND Date >= %s",
                    (account, str(desde)),
                )
                n_diaria = cursor.rowcount
            cursor.execute(
                "DELETE FROM performa_inversion WHERE idcuenta = %s AND vehiculo = %s AND fechaclose >= %s",
                (account, vehiculo, str(desde)),
            )
            n_performa = cursor.rowcount
            conn.commit()
            return {"diaria": n_diaria, "performa": n_performa}
        except (Exception, connect.Error) as error:
            print(f"[Mysql:: IPerformance.purgar_desde()]: {error}")
            conn.rollback()
            return {"diaria": 0, "performa": 0}
        finally:
            cursor.close()
            conn.close()

    def validate_performa(self, account, vehiculo="Stock", threshold=2.0, low_threshold=0.1, extreme_threshold=100.0):
        """Detecta registros en diaria_performance con value_ratio fuera de rango vs día anterior.

        Usa LAG sobre toda la historia del símbolo para calcular value_ratio en los últimos 7 días.
        ratio > threshold  → precio corrupto al alza (ej: ABEV $7230)
        ratio < low_threshold → precio corrupto a la baja (ej: BIL $1.32 en vez de $91)
        ratio > extreme_threshold → anomalía extrema (ej: Crypto con 100x+ salto) — CRÍTICO

        Detecta además huecos: símbolo con posición abierta que no tiene fila ese día. LAG no los
        ve (una fila ausente no produce ratio) y el día agrega un portafolio más chico, dejando
        performa_inversion subestimada. Un hueco solo se reporta: no purga ni retrocede el schedule,
        porque la diaria escribe solo fechas posteriores a la última fila del símbolo y no lo rellena.

        Para Crypto: extreme_threshold=100 por defecto (detecta 100x+). Para Stock: usa threshold normal.

        Purga quirúrgica: solo elimina los registros del símbolo afectado (no todos los símbolos
        de esa fecha). Performa_inversion se purga desde la fecha mínima afectada para forzar
        reagregación. agents_schedule.json se resetea para que schedule_diario regenere.

        Returns:
            dict con 'anomalias' (list of dicts), 'purgados' (bool) y 'extremas' (count).
        """
        conn = self._conectar(tabla="validate_performa")
        try:
            cursor = conn.cursor()

            # ── 1. Validar diaria_performance.value ───────────────────────────
            # el ratio es de PRECIO (value / cantidad), no de valor: una compra que duplica la
            # posicion mueve el valor mas de 2x con el precio sano y se purgaba en lazo
            # (LUNR 18 → 32 unidades el 2026-11-09). Lo mismo en 1b y en el costo_base de 2
            cursor.execute(
                """
                SELECT t.Date, t.symbol, t.value, t.value_ayer,
                       t.precio / t.precio_ayer AS value_ratio
                FROM (
                    SELECT Date, symbol, value, value / cantidad AS precio,
                           LAG(value) OVER (PARTITION BY account, symbol ORDER BY Date) AS value_ayer,
                           LAG(value / cantidad) OVER (PARTITION BY account, symbol ORDER BY Date) AS precio_ayer
                    FROM diaria_performance
                    WHERE account = %s AND value > 0 AND cantidad > 0
                ) t
                WHERE t.precio_ayer > 0
                  AND t.Date >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
                  AND (t.precio / t.precio_ayer > %s OR t.precio / t.precio_ayer < %s)
                ORDER BY t.Date ASC
                """,
                (account, threshold, low_threshold),
            )
            anomalias_value = cursor.fetchall()

            # ── 1b. Para Crypto: detectar anomalías EXTREMAS (> 100x) ──────────
            anomalias_extremas = []
            if vehiculo == "Crypto" and extreme_threshold > threshold:
                cursor.execute(
                    """
                    SELECT t.Date, t.symbol, t.value, t.value_ayer,
                           t.precio / t.precio_ayer AS value_ratio
                    FROM (
                        SELECT Date, symbol, value, value / cantidad AS precio,
                               LAG(value) OVER (PARTITION BY account, symbol ORDER BY Date) AS value_ayer,
                               LAG(value / cantidad) OVER (PARTITION BY account, symbol ORDER BY Date) AS precio_ayer
                        FROM diaria_performance
                        WHERE account = %s AND value > 0 AND cantidad > 0
                    ) t
                    WHERE t.precio_ayer > 0
                      AND t.Date >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
                      AND (t.precio / t.precio_ayer > %s OR t.precio / t.precio_ayer < %s)
                    ORDER BY t.Date ASC
                    """,
                    (account, extreme_threshold, 1.0 / extreme_threshold),
                )
                anomalias_extremas = cursor.fetchall()

            # ── 2. Validar diaria_performance.costo_base ──────────────────────
            # Solo dias sin operacion: una venta consume lotes y el costo unitario de lo que queda
            # cambia de verdad (FIRY 11-18: 105 de 112 vendidas, 15,45 → 96,96 por accion).
            cursor.execute(
                """
                SELECT t.Date, t.symbol, t.costo_base, t.costo_base_ayer,
                       t.costo_u / t.costo_u_ayer AS ratio
                FROM (
                    SELECT Date, symbol, costo_base, cantidad, costo_base / cantidad AS costo_u,
                           LAG(costo_base) OVER (PARTITION BY account, symbol ORDER BY Date) AS costo_base_ayer,
                           LAG(costo_base / cantidad) OVER (PARTITION BY account, symbol ORDER BY Date) AS costo_u_ayer,
                           LAG(cantidad) OVER (PARTITION BY account, symbol ORDER BY Date) AS cantidad_ayer
                    FROM diaria_performance
                    WHERE account = %s AND costo_base > 0 AND cantidad > 0
                ) t
                WHERE t.costo_u_ayer > 0
                  AND ABS(t.cantidad - t.cantidad_ayer) < 0.0001
                  AND t.Date >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
                  AND (t.costo_u / t.costo_u_ayer > %s OR t.costo_u / t.costo_u_ayer < %s)
                ORDER BY t.Date ASC
                """,
                (account, threshold, low_threshold),
            )
            anomalias_cb = cursor.fetchall()

            # ── 2b. Huecos: simbolo con posicion abierta que no tiene fila ese dia ──
            # LAG no los ve: una fila ausente no produce ratio, asi que el dia agrega un
            # portafolio mas chico y performa_inversion queda subestimada en silencio.
            # Filtros: la fecha debe tener al menos la mitad de los simbolos del maximo de la
            # ventana (descarta un feriado local con una sola fila), el simbolo debe operar en
            # la divisa del vehiculo (factor_cambio = 1 — otra bolsa tiene su propio calendario)
            # y debe tener stock abierto en booktrading a esa fecha.
            cursor.execute(
                """
                SELECT g.dte, g.sym
                FROM (
                    SELECT c.Date AS dte, s.symbol AS sym
                    FROM (SELECT Date, COUNT(DISTINCT symbol) AS n FROM diaria_performance
                          WHERE account = %s AND Date >= DATE_SUB(CURDATE(), INTERVAL 10 DAY)
                          GROUP BY Date) c
                    CROSS JOIN (SELECT DISTINCT symbol FROM diaria_performance
                                WHERE account = %s
                                  AND Date >= DATE_SUB(CURDATE(), INTERVAL 10 DAY)) s
                    WHERE c.n >= (SELECT MAX(t.n) * 0.5 FROM (
                                      SELECT COUNT(DISTINCT symbol) AS n FROM diaria_performance
                                      WHERE account = %s
                                        AND Date >= DATE_SUB(CURDATE(), INTERVAL 10 DAY)
                                      GROUP BY Date) t)
                ) g
                LEFT JOIN diaria_performance d
                       ON d.account = %s AND d.symbol = g.sym AND d.Date = g.dte
                WHERE d.symbol IS NULL
                  AND EXISTS (SELECT 1 FROM diaria_performance a
                              WHERE a.account = %s AND a.symbol = g.sym AND a.Date < g.dte)
                  AND EXISTS (SELECT 1 FROM diaria_performance b
                              WHERE b.account = %s AND b.symbol = g.sym AND b.Date > g.dte)
                  AND COALESCE((SELECT a2.factor_cambio FROM diaria_performance a2
                                WHERE a2.account = %s AND a2.symbol = g.sym AND a2.Date < g.dte
                                ORDER BY a2.Date DESC LIMIT 1), 1) = 1
                  AND COALESCE((SELECT bt.stock FROM booktrading bt
                                WHERE bt.cuenta = %s AND bt.simbolo = g.sym
                                  AND DATE(bt.fechahora) <= g.dte
                                ORDER BY bt.fechahora DESC LIMIT 1), 0) > 0
                ORDER BY g.dte ASC, g.sym ASC
                """,
                (account,) * 8,
            )
            anomalias_huecos = cursor.fetchall()

            if not anomalias_value and not anomalias_cb and not anomalias_huecos:
                cursor.close()
                conn.close()
                return {"anomalias": [], "purgados": False}

            anomalias = [
                {"fecha": r[0], "symbol": r[1], "value": float(r[2]), "value_ayer": float(r[3]), "ratio": float(r[4]), "extrema": False}
                for r in anomalias_value
            ]
            anomalias += [
                {"fecha": r[0], "symbol": r[1], "costo_base": float(r[2]), "costo_base_ayer": float(r[3]), "ratio": float(r[4]), "extrema": False}
                for r in anomalias_cb
            ]

            # el hueco no lleva ratio: no hay dos valores que comparar. Antes iba en 0.0 y el log lo
            # imprimia como si fuera una medicion ("ratio=0.00x"), que se lee como precio colapsado
            anomalias += [
                {"fecha": r[0], "symbol": r[1], "hueco": True, "extrema": False}
                for r in anomalias_huecos
            ]

            # Agregar anomalías extremas (Crypto > 100x)
            for r in anomalias_extremas:
                anomalia_extrema = {"fecha": r[0], "symbol": r[1], "value": float(r[2]), "value_ayer": float(r[3]), "ratio": float(r[4]), "extrema": True}
                if anomalia_extrema not in anomalias:
                    anomalias.append(anomalia_extrema)

            # cuarentena: se evalua ANTES de purgar y bloquea la purga. Antes se evaluaba al final y
            # solo condicionaba el reset del schedule, asi que un simbolo cuarentenado se seguia
            # borrando y ya no se regeneraba: la cuarentena frenaba el rescate, no el dano
            _QUARANTINE_LIMIT = 3
            _QUARANTINE_WINDOW = 6 * 3600
            now = time.time()

            _ch = read_json_tmp("cache_health")
            purge_hist = _ch.get("purge_history", {})
            quarantine = _ch.get("quarantine", {})

            symbols_ok = []
            for a in anomalias:
                sym = a["symbol"]
                recientes = [t for t in purge_hist.get(sym, []) if now - t < _QUARANTINE_WINDOW]
                if len(recientes) >= _QUARANTINE_LIMIT:
                    quarantine[sym] = now
                    a["quarantined"] = True
                    continue
                a["quarantined"] = False
                # symbols_ok dispara el borrado de performa_inversion y el retroceso del schedule: un
                # hueco no entra (ver la nota de la purga)
                if not a.get("hueco"):
                    symbols_ok.append(sym)
                # purge_history cuenta PURGAS, no detecciones: un hueco no se purga, asi que no suma.
                # Si sumara, un hueco persistente se cuarentenaria a si mismo en 3 horas y quedaria
                # bloqueando su propia regeneracion
                purge_hist[sym] = recientes if a.get("hueco") else recientes + [now]

            write_json_tmp("cache_health", {"purge_history": purge_hist, "quarantine": quarantine})

            # purga quirúrgica: solo los registros del símbolo afectado.
            # Un hueco NO se purga. Es una fila ausente: en esa fecha no hay nada que borrar y el
            # DELETE desde ahi se lleva las filas POSTERIORES, que son las buenas — y justamente la
            # condicion del hueco exige una fila posterior, asi que el borrado destruye la evidencia
            # sin reparar nada y el hueco vuelve a detectarse a la hora siguiente.
            # Revertido 2026-11-25: se decia que el retroceso del schedule regeneraba el hueco. No lo
            # hace — read_csv_insert_diaria y carry_forward escriben solo Date > ultima fila del
            # simbolo, asi que un hueco interior nunca se rellena. El retroceso borraba la performa de
            # Stock cada hora y schedule_diario la reinsertaba: la serie quedo cortada en el 11-13.
            # Hoy el hueco solo se reporta; lo repara run_rebuild_diaria_cartera.py
            simbolos_purgados = set()
            for a in anomalias:
                if a.get("quarantined") or a.get("hueco"):
                    continue
                key = (a["symbol"], str(a["fecha"]))
                if key not in simbolos_purgados:
                    cursor.execute(
                        "DELETE FROM diaria_performance WHERE account = %s AND symbol = %s AND Date >= %s",
                        (account, a["symbol"], str(a["fecha"])),
                    )
                    simbolos_purgados.add(key)

            conn.commit()
            cursor.close()
            conn.close()

            # performa_inversion se reagrega desde la fecha minima a regenerar. Sin symbols_ok no hay
            # nada que regenerar: purgar el agregado dejaria la serie vacia y sin retroceso de
            # schedule que la reconstruya, que es el estado en el que quedo Stock el 2026-11-10
            fechas_reset = []
            if symbols_ok:
                fecha_min = min(a["fecha"] for a in anomalias if not a.get("quarantined") and not a.get("hueco"))
                fechas_reset.append(fecha_min)
                conn2 = self._conectar(tabla="validate_performa.purga_pi")
                try:
                    cur2 = conn2.cursor()
                    cur2.execute(
                        "DELETE FROM performa_inversion WHERE idcuenta = %s AND vehiculo = %s AND fechaclose >= %s",
                        (account, vehiculo, str(fecha_min)),
                    )
                    conn2.commit()
                finally:
                    cur2.close()
                    conn2.close()

            # ── validación adicional: costo_base en performa_inversion ────────
            # Detecta filas donde costo_base colapsa (ej: 313 vs 43K del día anterior)
            # sin que diaria_performance lo haya capturado
            conn3 = self._conectar(tabla="validate_performa.costo_base")
            try:
                cur3 = conn3.cursor()
                cur3.execute(
                    """
                    SELECT t.fechaclose, t.costo_base, t.costo_base_ayer,
                           t.costo_base / t.costo_base_ayer AS ratio
                    FROM (
                        SELECT fechaclose, costo_base,
                               LAG(costo_base) OVER (
                                   PARTITION BY idcuenta, vehiculo ORDER BY fechaclose
                               ) AS costo_base_ayer
                        FROM performa_inversion
                        WHERE idcuenta = %s AND vehiculo = %s AND costo_base > 0
                    ) t
                    WHERE t.costo_base_ayer > 0
                      AND t.fechaclose >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
                      AND (t.costo_base / t.costo_base_ayer > %s
                           OR t.costo_base / t.costo_base_ayer < %s)
                    ORDER BY t.fechaclose ASC
                    """,
                    (account, vehiculo, threshold, low_threshold),
                )
                cb_anomalias = cur3.fetchall()
                if cb_anomalias:
                    fecha_cb_min = cb_anomalias[0][0]
                    cur3.execute(
                        "DELETE FROM performa_inversion WHERE idcuenta = %s AND vehiculo = %s AND fechaclose >= %s",
                        (account, vehiculo, str(fecha_cb_min)),
                    )
                    conn3.commit()
                    fechas_reset.append(fecha_cb_min)
                    for row in cb_anomalias:
                        _logger.error(
                            f"[validate_performa] costo_base ANOMALIA — "
                            f"fechaclose={row[0]} costo_base={row[1]:.2f} "
                            f"ayer={row[2]:.2f} ratio={row[3]:.4f} → purgado desde {fecha_cb_min}"
                        )
            finally:
                cur3.close()
                conn3.close()

            # un solo reset, con la fecha mas antigua de las dos purgas: antes el bloque de costo_base
            # escribia el JSON despues y pisaba el retroceso de fecha_min, que puede ser anterior
            if fechas_reset:
                key = f"diaria_{vehiculo}"
                desde_reset = (min(fechas_reset) - timedelta(days=1)).strftime("%Y-%m-%d")
                data = read_json_tmp("agents_schedule.json")
                data[key] = desde_reset
                write_json_tmp("agents_schedule.json", data)

            extremas_count = sum(1 for a in anomalias if a.get("extrema", False))
            return {"anomalias": anomalias, "purgados": bool(simbolos_purgados), "extremas": extremas_count}

        except (Exception, connect.Error) as error:
            print(f"[Mysql:: IPerformance.validate_performa()]: {error}")
            return {"anomalias": [], "purgados": False, "extremas": 0}
