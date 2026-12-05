from Modulos_Mysql import BDsystem
from Modulos_python import datetime, timedelta, connect, logging


_logger = logging.getLogger("Mysql")


class DiariaCNV(BDsystem):  # --------------------------------------------------------------------------------------
    """
    clase para manejar operaciones: select, insert y update sobre tabla diaria_CNV."""

    def __init__(self):
        self.display = False

    def _conectar(self, tabla=None):
        conn = BDsystem.connect_dbase(tabla, display=self.display)
        return conn

    def select_CNV(self, symbol=None, fecha=None, accion="last"):
        """
        @param symbol: activo a consultar."""

        try:
            conn = self._conectar(tabla="select.diaria_CNV")
            found, columns, sql = False, [], []
            cursor = conn.cursor()
            if fecha is not None:
                last_fecha = self.last_insert_CNV(symbol, fecha)

            elif accion == "last":
                last_fecha = self.last_insert_CNV(symbol)

            if symbol is not None:
                qry = """SELECT * FROM diaria_CNV WHERE codCAFCI='%s' and fecha='%s';"""
                cursor.execute(qry % (symbol, last_fecha))
                sql = cursor.fetchone()
                columns = [columna[0] for columna in cursor.description]
                found = True if sql else False
                return sql, columns, found
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: select_diaria_CNV(): {}]".format(error))
            return None, [], False

    def last_insert_CNV(self, symbol=None, date=None):
        """@param symbol:  activo a consultar
        @param date: fecha a consultar
        @return: última fecha insertada en diaria_CNV para el activo ticket."""

        try:
            conn = self._conectar(tabla="select.last_insert_CNV")
            cursor = conn.cursor()

            if date is None and symbol is not None:
                query = """SELECT max(fecha) FROM diaria_CNV WHERE codCAFCI='%s';"""
                cursor.execute(query % symbol)

            elif date is None and symbol is None:
                query = """SELECT max(fecha) FROM diaria_CNV;"""
                cursor.execute(query)
            else:
                query = """SELECT fecha FROM diaria_CNV WHERE codCAFCI='%s' and fecha='%s';"""
                cursor.execute(query % (symbol, date))

            last = cursor.fetchone()
            u_fecha = "0001-01-01"

            if last and last[0] is not None:
                u_fecha = last[0].strftime("%Y-%m-%d")
            return u_fecha
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: last_insert_CNV(): {}]".format(error))
            return "0001-01-01"

    def select_CNV_by_precio(self, precio, fecha=None):
        """Busca en diaria_cnv el fondo cuyo valorActual/1000 sea más cercano a precio.
        @param precio: valor cuota parte en ARS (ej: 613.34)
        @param fecha: date — si None usa la fecha más reciente disponible
        @return: (codCAFCI, found)"""
        try:
            conn = self._conectar(tabla="select.diaria_CNV.by_precio")
            cursor = conn.cursor()
            if fecha is not None:
                cursor.execute(
                    """SELECT codCAFCI, valorActual/1000 AS precio_cnv
                       FROM diaria_cnv WHERE DATE(fecha) = %s
                       ORDER BY ABS(valorActual/1000 - %s) LIMIT 1""",
                    (fecha, precio),
                )
            else:
                cursor.execute(
                    """SELECT codCAFCI, valorActual/1000 AS precio_cnv
                       FROM diaria_cnv WHERE fecha = (SELECT MAX(fecha) FROM diaria_cnv)
                       ORDER BY ABS(valorActual/1000 - %s) LIMIT 1""",
                    (precio,),
                )
            row = cursor.fetchone()
            if row:
                return row[0], True
            return None, False
        except (Exception, connect.Error) as error:
            print(f"[Mysql:: select_CNV_by_precio(): {error}]")
            return None, False
        finally:
            cursor.close()
            conn.close()

    def get_fechas_incompletas(self, account=None, dias=3):
        """
        @param account: cuenta FCI dueña del universo de fondos a exigir (inversion.useraccount)
        @param dias: ventana hacia atras, en dias calendario
        @return: lista de fechas 'YYYY-MM-DD' habiles donde falta algun codCAFCI activo de la cuenta."""

        try:
            conn = self._conectar(tabla="select.diaria_CNV.incompletas")
            cursor = conn.cursor()
            qry = """SELECT DISTINCT conid FROM inversion
                      WHERE useraccount='%s' AND iactiva='Y' AND conid IS NOT NULL;"""
            cursor.execute(qry % account)
            universo = {str(row[0]) for row in cursor.fetchall() if str(row[0]).isdigit()}

            if not universo:
                return []

            desde = (datetime.now() - timedelta(days=dias)).date()
            qry = """SELECT fecha, COUNT(DISTINCT codCAFCI) FROM diaria_CNV
                      WHERE fecha >= '%s' AND fecha < CURDATE() AND codCAFCI IN (%s) GROUP BY fecha;"""
            cursor.execute(qry % (desde, ",".join(sorted(universo))))
            cobertura = {row[0]: row[1] for row in cursor.fetchall()}
            cursor.close()
            conn.close()

            incompletas, fecha = [], desde
            while fecha < datetime.now().date():
                if fecha.weekday() < 5 and cobertura.get(fecha, 0) < len(universo):
                    incompletas.append(fecha.strftime("%Y-%m-%d"))
                fecha += timedelta(days=1)
            return incompletas
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: get_fechas_incompletas(): {}]".format(error))
            return []

    def insert_CNV(self, values=None, symbol=None, upsert=False):
        """
        @param values:  lista de valores de campos a insertar
        @param symbol: ticket a consultar en diaria_CNV
        @param upsert: si la fila ya existe la reescribe — la planilla de CNV manda sobre una fila parcial
        @return: agrega fila  en diaria_CNV."""
        try:
            conn = self._conectar(tabla="insert.diaria_CNV")
            x, y, found = self.select_CNV(symbol=symbol, fecha=values["fecha"])
            if found and upsert:
                self.update(values=values, symbol=symbol)

            if not found:
                cursor = conn.cursor()
                valuesins, qry = [], "INSERT INTO diaria_CNV ("
                for keys, vals in values.items():
                    if keys != "codCAFCI":
                        qry = qry + keys + ", "
                        valuesins.append(vals)

                valuesins.append(symbol)
                qry += "codCAFCI) VALUES ({});".format(",".join("'%s'" for _ in range(len(valuesins))))
                cursor.execute(qry % tuple(valuesins))
                conn.commit()
                cursor.close()
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: insert_diaria_CNV()]: {}".format(error))

    def update(self, values=None, symbol=None):
        """
        @param values: diccionario con atributos a actualizar
        @param symbol: identificador del activo
        @return: modifica fila tabla diaria_CNV."""
        try:
            conn = self._conectar(tabla="insert.diaria_CNV")
            cursor = conn.cursor()
            valuesins, qry = [], "UPDATE diaria_CNV SET "

            x, y, found = self.select_CNV(symbol=symbol, fecha=values["fecha"])
            if found:
                for keys, vals in values.items():
                    if keys != "codCAFCI":
                        qry = qry + keys + "='%s', "
                        valuesins.append(vals)

                valuesins.append(symbol)
                valuesins.append(values["fecha"])

                qry += "WHERE codCAFCI='%s' and fecha = '%s'"
                qry = qry.replace(", WHERE", " WHERE")

                cursor.execute(qry % tuple(valuesins))
                conn.commit()
                cursor.close()
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: update_diaria_CNV()]: {}".format(error))

    def select_fci_rf_candidato(self, cuenta_fci: str) -> dict:
        """Devuelve el fondo RF activo de `cuenta_fci` con menor variacion30dias (más deprimido).
        Busca en inversion (iactiva='Y') los fondos activos de esa cuenta y cruza con
        diaria_cnv para obtener el rendimiento. Excluye fondos de renta variable
        (Acciones / Renta Variable en el nombre).
        @param cuenta_fci: 'BBVA0001' o 'SANT0001'
        @return: dict con fondo, variacion30dias, variacion90dias — vacío si no hay candidato."""
        try:
            conn = self._conectar(tabla="select.diaria_cnv.rf_candidato")
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT d.fondo, d.variacion30dias, d.variacion90dias
                FROM bdinv.otros_activos o
                JOIN bdinv.inversion i ON i.ticket = o.symbol AND i.iactiva = 'Y'
                JOIN bdinv.diaria_cnv d
                  ON d.fondo = i.ticket
                  AND d.fecha = (SELECT MAX(fecha) FROM bdinv.diaria_cnv)
                WHERE o.cuenta = %s
                  AND d.fondo NOT LIKE '%%Acciones%%'
                  AND d.fondo NOT LIKE '%%Renta Variable%%'
                ORDER BY d.variacion30dias ASC
                LIMIT 1
                """,
                (cuenta_fci,),
            )
            row = cursor.fetchone()
            cols = [d[0] for d in cursor.description]
            cursor.close()
            conn.close()
            if row:
                return dict(zip(cols, row))
        except Exception as e:
            _logger.error(f"select_fci_rf_candidato({cuenta_fci}): {e}")
        return {}

    def get_fci_contexto(self, cuentas: list) -> dict:
        """Retorna contexto FCI completo para el agente IA: holdings, alpha vs ARS=X, señal RF/RV.
        @param cuentas: lista de cuentas FCI, ej. ['BBVA0001', 'SANT0001']
        @return: dict con fondos[], arsx_30d, señal, candidatos_rf{}"""
        try:
            conn = self._conectar(tabla="select.diaria_cnv.fci_contexto")
            cursor = conn.cursor()

            cursor.execute("""
                SELECT ROUND(SUM(p_referencia) * 100, 2)
                FROM bdinv.performa_inversion
                WHERE vehiculo = 'BBVA.ARS'
                  AND idcuenta = 'BBVA0001'
                  AND fechaclose >= DATE_SUB(CURDATE(), INTERVAL 32 DAY)
            """)
            row = cursor.fetchone()
            arsx_30d = float(row[0] or 0) if row else 0.0

            # Valor USD real por cuenta desde performa_inversion (evita cálculos con cuotaparte/factor)
            placeholders = ", ".join(["%s"] * len(cuentas))
            cursor.execute(
                f"""
                SELECT idcuenta, ROUND(SUM(value), 2)
                FROM bdinv.performa_inversion
                WHERE vehiculo = 'BBVA.ARS'
                  AND idcuenta IN ({placeholders})
                  AND fechaclose = (
                      SELECT MAX(fechaclose) FROM bdinv.performa_inversion
                      WHERE vehiculo = 'BBVA.ARS'
                  )
                GROUP BY idcuenta
                """,
                cuentas,
            )
            valor_usd_por_cuenta = {r[0]: float(r[1] or 0) for r in cursor.fetchall()}

            # Holdings activos con rendimientos — GROUP BY para evitar duplicados por clase de fondo
            cursor.execute(
                f"""
                SELECT o.cuenta, o.symbol,
                       AVG(d.variacion30dias) AS v30d,
                       AVG(d.variacion90dias) AS v90d
                FROM bdinv.otros_activos o
                JOIN bdinv.inversion i ON i.ticket = o.symbol AND i.iactiva = 'Y'
                JOIN bdinv.diaria_cnv d
                  ON d.fondo = i.ticket
                  AND d.fecha = (SELECT MAX(fecha) FROM bdinv.diaria_cnv)
                WHERE o.cuenta IN ({placeholders})
                GROUP BY o.cuenta, o.symbol
                ORDER BY o.cuenta, o.symbol
                """,
                cuentas,
            )
            fondos = []
            for r in cursor.fetchall():
                cuenta, simbolo = r[0], r[1]
                v30d = float(r[2] or 0)
                v90d = float(r[3] or 0)
                es_rv = any(k in simbolo for k in ("Acciones", "Renta Variable"))
                fondos.append({
                    "cuenta": cuenta,
                    "fondo": simbolo,
                    "rend_30d": round(v30d, 2),
                    "rend_90d": round(v90d, 2),
                    "alpha_30d": round(v30d - arsx_30d, 2),
                    "tipo": "RV" if es_rv else "RF/Mix",
                })
            cursor.close()
            conn.close()

            rv = [f["rend_30d"] for f in fondos if f["tipo"] == "RV"]
            rf = [f["rend_30d"] for f in fondos if f["tipo"] != "RV"]
            señal = "NEUTRO"
            if rv and rf:
                spread = sum(rv) / len(rv) - sum(rf) / len(rf)
                if spread < -3:
                    señal = "RV_OPORTUNIDAD"
                elif spread > 5:
                    señal = "RF_CAUTELA"

            candidatos_rf = {}
            for cuenta in cuentas:
                c = self.select_fci_rf_candidato(cuenta)
                if c:
                    candidatos_rf[cuenta] = c

            return {
                "fondos": fondos,
                "arsx_30d": round(arsx_30d, 2),
                "señal": señal,
                "candidatos_rf": candidatos_rf,
                "valor_usd_cuentas": valor_usd_por_cuenta,
            }
        except Exception as e:
            _logger.error(f"get_fci_contexto(): {e}")
            return {}
