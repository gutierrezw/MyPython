from Modulos_Mysql import BDsystem
from Modulos_python import pd, yf, datetime, timedelta, hashlib, json, connect, Optional, traceback
from Modulos_Utilitarios import is_none, valida_meses_consecutivos, sort_positions


class PlanInversion(BDsystem):  # ------------------------------------------------------------------------------------
    """
    clase para manejar operaciones: select, insert y update sobre tabla Plan, TrazaPlan y VariablesPlan.
    """

    # Desfase de lotes que se considera real: por debajo es redondeo de split (GHSI 0,0003) o lotes
    # fraccionarios legitimos (WKHS suma 20,000009 contra 20 de IB con 33 lotes de un split 1:12)
    _TOL_LOTES = 0.01

    def __init__(self):
        self.display = False

    def _conectar(self, tabla=None):
        conn = BDsystem.connect_dbase(tabla, display=self.display)
        return conn

    def select_plan(self, idcuenta=None):
        """
        @param idcuenta: cuenta ID de inversor
        @return: estructura de plan de inversiones."""
        try:
            conn = self._conectar(tabla="select_plan")
            cursor = conn.cursor()
            xlis = []
            qry = """SELECT * from plan WHERE idcuenta = '%s';"""
            cursor.execute(qry % idcuenta)
            sql = cursor.fetchall()
            if sql:
                columnas = [columna[0] for columna in cursor.description]
                for fila in sql:
                    x = dict(zip(columnas, fila))
                    xlis.append(x)
            return xlis
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: select_plan()]: {}".format(error))

    def select_trazaplan(self, idcuenta=None, orden="ASC"):
        """
        @param idcuenta: cuenta ID de inversor
        @param orden: que orden se entregan los datos
        @return: estructura de plan de inversiones"""
        try:
            conn = self._conectar(tabla="select.trazaplan")
            cursor = conn.cursor()
            qry = """SELECT * from trazaplan WHERE idcuenta = '%s' 
                      ORDER BY meta %s;"""
            cursor.execute(qry % (idcuenta, orden))
            sql, xlis = cursor.fetchall(), []
            if sql:
                columnas = [columna[0] for columna in cursor.description]
                for fila in sql:
                    x = dict(zip(columnas, fila))
                    xlis.append(x)
            return xlis
        except (Exception, EncodingWarning) as error:
            print("[Mysql:: select_trazaplan()]: {}".format(error))

    def insert_trazaplan(self, idcuenta, meta, vision, extracto=None, status="proyectado"):
        """Inserta nuevo registro en trazaplan con valores por defecto."""
        try:
            conn = self._conectar(tabla="insert.trazaplan")
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO trazaplan (idcuenta, meta, vision, extracto, costobase, dividendo, ccapital, trendimiento, tinversion, efectividad, status) VALUES (%s, %s, %s, %s, 0, 0, 0, 0, 0, 0, %s)",
                (idcuenta, meta, vision, extracto, status)
            )
            conn.commit()
        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: insert_trazaplan()]: {error}")
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    def delete_trazaplan_proyectados(self, idcuenta, meta_min):
        """Elimina pasos futuros aún no alcanzados (status='proyectado') con meta >= meta_min.

        Nunca borra pasos Cumplido/Ejecucion — el filtro por status protege el historial real aunque
        meta_min caiga dentro del rango ya alcanzado. Se usa al acortar el horizonte del plan (año
        objetivo más próximo que el guardado antes)."""
        try:
            conn = self._conectar(tabla="delete.trazaplan")
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM trazaplan WHERE idcuenta = %s AND meta >= %s AND status = 'proyectado'",
                (idcuenta, meta_min)
            )
            conn.commit()
        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: delete_trazaplan_proyectados()]: {error}")
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    def update_plan_inversion(self, idcuenta=None, vision="deseada", values=None):
        """
        @param idcuenta: cuenta ID de inversor
        @param vision: tipo de visión a actualizar para el plan
        @param values: dict() con información para actualizar."""

        def update_traza():
            traza = self.select_trazaplan(idcuenta, orden="DESC")

            if traza:
                inversion, campos = values["Financiera"], {}

                # tasa de crecimiento anual implícita: la que lleva del capital base (meta más antiguo,
                # el punto de partida real del plan) al objetivo actual, distribuida en la cantidad de
                # pasos/años que separan ambos extremos. Reemplaza el ÷2 fijo (100% anual) por una tasa
                # que se adapta al plazo y monto objetivo.
                meta_max, meta_min = traza[0]["meta"], traza[-1]["meta"]
                vision_base, pasos_totales = traza[-1]["vision"], meta_max - meta_min
                tasa = (inversion / vision_base) ** (1 / pasos_totales) - 1 if vision_base > 0 and pasos_totales > 0 else 1.0

                for i, key in enumerate(traza):
                    campos["vision"] = inversion
                    campos["efectividad"] = 0.0
                    campos["trendimiento"] = 0.0

                    if key["tinversion"] > 0:
                        campos["efectividad"] = (key["tinversion"] - campos["vision"]) / campos["vision"]
                        # "ccapital" ya es el neto (ingresos - costos) y ya incluye "dividendo" —
                        # ver Class_gestion.py::update_plan(): ingresos = crecimiento + dividendos +
                        # idevengo. Sumar "dividendo" de nuevo aquí duplicaba el aporte de dividendos.
                        campos["trendimiento"] = key["ccapital"] / key["tinversion"]

                    inversion = inversion / (1 + tasa)
                    self.update_trazaplan_inversion(idcuenta=idcuenta, meta=key["meta"], values=campos)

        try:
            conn = self._conectar(tabla="update.trazaplan")
            cursor = conn.cursor()

            # actualiza deseada o actual de la cuenta de inversión
            if vision == "deseada":
                qry = """UPDATE plan SET deseada = '%s', timestamp = '%s' WHERE idcuenta = '%s' AND vision = '%s';"""

            if vision == "actual":
                qry = """UPDATE plan SET actual = '%s', timestamp = '%s' WHERE idcuenta = '%s' AND vision = '%s';"""

            if vision == "indicador":
                qry = """UPDATE plan SET indicador = '%s', timestamp = '%s' WHERE idcuenta = '%s' AND vision = '%s';"""

            if vision == "objetivo":
                qry = """UPDATE plan SET objetivo = '%s', timestamp = '%s' WHERE idcuenta = '%s' AND vision = '%s';"""

            found = self.select_plan(idcuenta=idcuenta)
            if found:
                for keys, val in values.items():
                    valuesupd = [val, datetime.now(), idcuenta, keys]
                    cursor.execute(qry % tuple(valuesupd))

                # si es deseada ajusta trazaplan
                if vision == "deseada":
                    update_traza()

                conn.commit()
                cursor.close()
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: update_plan_inversion()]: {}".format(error))

    def update_trazaplan_inversion(self, idcuenta=None, meta=None, values=None):
        """
        @param idcuenta: cuenta ID de inversor
        @param meta: Identificación de registro a modificar
        @param values: dict() con información para actualizar."""
        try:
            conn = self._conectar(tabla="update.trazaplan")
            cursor = conn.cursor()
            qry = """UPDATE trazaplan SET """
            valuesupd = []
            for keys, val in values.items():
                qry = qry + keys + "='%s', "
                valuesupd.append(val)

            valuesupd.append(datetime.now())
            valuesupd.append(idcuenta)
            valuesupd.append(meta)
            qry += "timestamp='%s' WHERE idcuenta ='%s' AND meta = '%s';"

            cursor.execute(qry % tuple(valuesupd))
            conn.commit()
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: update_trazaplan_inversion()]: {}".format(error))

    def select_variablesplan(self, idcuenta):
        """
        @param idcuenta: cuenta ID de inversor
        @return: retornas las variables asociadas al plan."""
        try:
            conn = self._conectar(tabla="select_variablesplan")
            cursor = conn.cursor()
            xlis, sql, qry = (
                [],
                None,
                """SELECT * from variablesplan WHERE idcuenta = '%s';""",
            )
            cursor.execute(qry % idcuenta)
            sql = cursor.fetchall()
            if sql:
                columnas = [columna[0] for columna in cursor.description]
                for fila in sql:
                    x = dict(zip(columnas, fila))
                    xlis.append(x)
            return xlis
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: select_variablesplan()]: {}".format(error))

    def update_variablesplan_item(self, id, ditem, observaciones=""):
        try:
            conn = self._conectar(tabla="update.variablesplan")
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE variablesplan SET ditem=%s, observaciones=%s WHERE id=%s",
                (ditem[:50], observaciones[:50], id),
            )
            conn.commit()
        except (Exception, connect.Error) as error:
            print(f"[Mysql:: update_variablesplan_item()]: {error}")
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    def insert_variablesplan_item(self, idcuenta, tipo, ditem, observaciones=""):
        try:
            conn = self._conectar(tabla="insert.variablesplan")
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO variablesplan (idcuenta, tipo, codigo, ditem, valor, unidad, observaciones) "
                "VALUES (%s, %s, %s, %s, 0, '', %s)",
                (idcuenta, tipo, tipo[:3].upper(), ditem[:50], observaciones[:50]),
            )
            conn.commit()
        except (Exception, connect.Error) as error:
            print(f"[Mysql:: insert_variablesplan_item()]: {error}")
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    def delete_variablesplan_item(self, id):
        try:
            conn = self._conectar(tabla="delete.variablesplan")
            cursor = conn.cursor()
            cursor.execute("DELETE FROM variablesplan WHERE id=%s", (id,))
            conn.commit()
        except (Exception, connect.Error) as error:
            print(f"[Mysql:: delete_variablesplan_item()]: {error}")
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    def update_plan_proyecto(self, id, proyecto):
        try:
            conn = self._conectar(tabla="update.plan")
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE plan SET proyecto=%s WHERE id=%s",
                (proyecto[:200], id),
            )
            conn.commit()
        except (Exception, connect.Error) as error:
            print(f"[Mysql:: update_plan_proyecto()]: {error}")
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    def select_extracto(self, account=None, extract="last") -> dict:
        """
        @param account: id de cuenta de inversión
        @param extract: fecha o extract de extracto a consultar
        @return: lista de registros seleccionados."""
        try:
            conn = self._conectar(tabla="select.extracto")
            cursor = conn.cursor()
            xlis = []

            if extract == "last":
                qry = """SELECT * FROM extractos WHERE idcuenta='%s' ORDER BY extracto DESC;"""
                cursor.execute(qry % account)
                sql = cursor.fetchone()

            elif extract == "sum":
                qry = """SELECT sum(depositos), sum(retiros), sum(crecimiento), sum(dividendos), sum(perdidas),
                                sum(fee), sum(comisiones), sum(tax), sum(idevengo), sum(imargen)
                         FROM extractos WHERE idcuenta='%s'
                                          AND year(extracto) = (SELECT MAX(year(extracto)) FROM extractos);"""
                cursor.execute(qry % account)
                sql = cursor.fetchone()

            elif extract == "fiscal":
                hasta = datetime.now().date()
                year = hasta.year - 1
                desde = datetime.strptime(str(year) + "-08-31", "%Y-%m-%d").date()
                qry = """SELECT sum(depositos), sum(retiros), sum(crecimiento), sum(dividendos), sum(perdidas),
                                sum(fee), sum(comisiones), sum(tax), sum(idevengo), sum(imargen), avg(cierreanterior)
                         FROM extractos WHERE idcuenta='%s'
                                          AND extracto >= '%s' and extracto <= '%s';"""
                cursor.execute(qry % (account, desde, hasta))
                sql = cursor.fetchone()

            elif extract == "select*":
                qry = """SELECT * FROM extractos WHERE idcuenta='%s' ORDER BY extracto DESC;"""
                cursor.execute(qry % account)
                sql = cursor.fetchall()

            elif extract == "sum*":
                qry = """SELECT extracto, sum(depositos) depositos, sum(retiros) retiros, sum(crecimiento) crecimiento, 
                                          sum(dividendos) dividendos, sum(perdidas) perdidas, sum(fee) fee, 
                                          sum(comisiones) comisiones, sum(tax) tax, sum(cierreanterior) cierreanterior,
                                          sum(idevengo) idevengo, sum(navcierre) navcierre, sum(costobase) costobase, 
                                          sum(imargen) imargen
                           FROM bdinv.extractos GROUP BY extracto 
                                                ORDER BY extracto DESC;"""
                cursor.execute(qry)
                sql = cursor.fetchall()

            else:
                # if extract not in ('last', 'sum', 'fiscal', 'select*'):
                qry = """SELECT * FROM bdinv.extractos WHERE idcuenta='%s' AND extracto = '%s';"""
                cursor.execute(qry % (account, extract))
                sql = cursor.fetchone()

            if sql:
                columnas = [columna[0] for columna in cursor.description]
                if extract in ("last", "sum", "fiscal"):
                    xlis.append(dict(zip(columnas, sql)))

                elif extract in ("select*", "sum*"):
                    for fila in sql:
                        x = dict(zip(columnas, fila))
                        xlis.append(x)
                else:
                    xlis.append(dict(zip(columnas, sql)))

            return xlis
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: select_extracto()]: {e} {traceback.print_exc()}")

    def get_interes_margen(self, meses: int = 12) -> dict:
        """
        Interés de margen pagado por mes, sumando todas las cuentas de inversión.

        Sale de `extractos.imargen` —la línea "Interest / Debit" del extracto del broker—, que es lo que se pagó
        de verdad y no una estimación sobre la tasa. Lo consume el costo de vida de Finanzas: mientras haya deuda
        el interés es un gasto de todos los meses, así que empuja el número de libertad financiera hacia arriba
        al mismo tiempo que baja el ahorro. Es el precio del crédito, medido donde el crédito se cobra.

        No se devuelve el mes en curso: su extracto todavía no cerró y el parcial leería como un mes barato.

        @param meses: cuántos meses hacia atrás contar, desde el mes anterior al actual.
        @return: dict {"YYYY-MM": usd} con los meses que tuvieron interés; vacío si nunca se pagó.
        """
        conn = self._conectar(tabla="select.extracto")
        try:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT DATE_FORMAT(extracto, '%%Y-%%m'), SUM(COALESCE(imargen, 0))
                     FROM extractos
                    WHERE extracto >= DATE_SUB(DATE_FORMAT(CURDATE(), '%%Y-%%m-01'), INTERVAL %s MONTH)
                      AND extracto <  DATE_FORMAT(CURDATE(), '%%Y-%%m-01')
                    GROUP BY 1
                   HAVING SUM(COALESCE(imargen, 0)) <> 0;""",
                (meses,),
            )
            return {mes: abs(float(usd)) for mes, usd in cursor.fetchall()}
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: get_interes_margen()]: {e}")
            return {}
        finally:
            conn.close()

    def insert_extracto(self, account=None, values=None):
        """
        @param account: id de cuenta de inversión
        @param values:   lista de valores de campos a insertar
        @return:"""

        def insert_account_exists():

            qry = "INSERT INTO extractos (idcuenta, cierreanterior,"
            listvalues.append(account)
            listvalues.append(acierre)
            long = len(values)

            for i, (key, valor) in enumerate(values.items()):
                if key not in ("id", "idcuenta", "cierreanterior"):
                    listvalues.append(valor)
                    if i < long - 1:
                        qry += key + ", "
                    else:
                        qry += key

            valuesins = tuple(listvalues)
            qry += ") VALUES ({});".format(",".join("%s" for _ in range(len(valuesins))))
            cursor.execute(qry, valuesins)

            conn.commit()
            cursor.close()

        try:
            conn = self._conectar(tabla="select.extracto")
            cursor = conn.cursor()
            acierre, listvalues = 0.0, []

            if is_none(account) or not bool(values):
                return

            # Eliminar registros existentes del mismo (idcuenta, mes/año) — permite re-cierre
            extracto_mes = values["extracto"].strftime("%Y-%m")
            cursor.execute(
                "DELETE FROM extractos WHERE idcuenta=%s AND DATE_FORMAT(extracto, '%%Y-%%m') = %s",
                (account, extracto_mes),
            )
            conn.commit()

            # Obtener el último registro restante (mes anterior real)
            uextract = self.select_extracto(account=account, extract="last")
            if uextract:
                acierre = uextract[0]["navcierre"]
                # Validar que el mes sea consecutivo al anterior
                if not valida_meses_consecutivos(inicio=uextract[0]["extracto"], fin=values["extracto"]):
                    return

            insert_account_exists()
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: insert_extracto()]: {}".format(error))

    def select_inversion(self, account=None, tipoin: str = "Stock", ticket="all"):
        """
        @param account: id account para el vehículo
        @param tipoin: se indica el tipo de activo
        @param ticket: simbolo específico a consultar
        @return: Lista de activos de la cartera asociada al tipoin, incluye el last - precio
        """
        try:
            conn = self._conectar(tabla="select.inversion")
            cursor = conn.cursor()
            xlis, curs = [], []

            if (account == "selectIA") and (tipoin is None):
                qry = """SELECT *, mrkprice * position as mktvalue FROM inversion 
                        WHERE nivelIA ='01' AND  iactiva = 'Y' AND ticket = '%s';"""
                cursor.execute(qry % ticket)
                curs = cursor.fetchone()

            elif (ticket == "all") and (tipoin == "activo"):
                qry = """SELECT *, mrkprice * position as mktvalue, descripcion as tipoActivo FROM inversion a, estrategia b 
                        WHERE iactiva = 'Y' AND a.estrategia = b.estrategia;"""
                cursor.execute(qry)
                curs = cursor.fetchall()

            elif ticket == "update":
                qry = """SELECT * FROM inversion 
                        WHERE useraccount = '%s' AND tipoinv ='%s';"""
                cursor.execute(qry % (account, tipoin))
                curs = cursor.fetchall()

            elif ticket == "all":
                qry = """SELECT *, mrkprice * position as mktvalue FROM inversion 
                        WHERE tipoinv ='%s' AND  iactiva = '%s';"""
                cursor.execute(qry % (tipoin, "Y"))
                curs = cursor.fetchall()

            elif ticket == "all*":
                qry = """SELECT *, mrkprice * position as mktvalue FROM inversion 
                        WHERE tipoinv ='%s' AND  iactiva = '%s';"""
                cursor.execute(qry % (tipoin, "Y"))
                curs = cursor.fetchall()

            elif ticket == "hist":
                qry = """SELECT *, mrkprice * position as mktvalue FROM inversion 
                        WHERE tipoinv ='%s';"""
                cursor.execute(qry % tipoin)

                curs = cursor.fetchall()
            else:
                # con account devuelve la fila de esa cuenta: el conid guardado es el mercado donde operó ella
                qry = "SELECT * FROM inversion WHERE tipoinv = %s AND ticket = %s"
                params = [tipoin, ticket]
                if account:
                    qry += " AND useraccount = %s"
                    params.append(account)
                cursor.execute(qry, tuple(params))
                curs = cursor.fetchone()

            ix = [column[0] for column in cursor.description]
            if curs:
                if ticket in ("all", "hist", "update"):
                    for row in curs:
                        x = dict(zip(ix, row))
                        xlis.append(x)
                    return xlis

                elif ticket == "all*":
                    return curs[0], ix

                else:
                    xlis.append(dict(zip(ix, curs)))
                    return xlis

            return []
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: select_inversion()]: {}".format(error))
        finally:
            try:
                cursor.close()
                conn.close()
            except Exception:
                pass

    # actualiza tabla de cartera
    def update_inversion(self, vehiculo=None, account=None, positions=None):
        """
        @param vehiculo: tipo de cartera "Stock", "Crypto"
        @param account:
        @param positions: cartera activa que se actualiza en inversiones
        @return: actualiza lo que hay positions en inversiones
        """

        def update(keys, ticket):
            try:
                xlistvalues = []
                qry = """UPDATE inversion  SET  position = '%s', peso = '%s', costobase = '%s', conid = '%s',
                                                sector = '%s', dividendo = '%s', objetivo = '%s', retorno = '%s',
                                                unrealizedpnl = '%s', dividendYield = '%s', exDividendDate = '%s',
                                                factor_cambio = '%s', deuda = '%s',  mrkprice = '%s', open = '%s',
                                                dgyp = '%s', iactiva = '%s', empresa = '%s', region = '%s',
                                                country = '%s', timestamp = '%s',
                                                estrategia = CASE WHEN estrategia IN ('A01','A02','A03','A04','A05','A99','C01','C02') OR estrategia IS NULL THEN '%s' ELSE estrategia END,
                                                categoriaActivo = IFNULL(categoriaActivo, NULLIF('%s',''))
                        WHERE ticket ='%s' AND useraccount ='%s';"""

                factor = keys["factor_cambio"] if "factor_cambio" in keys else 1
                xlistvalues.append(max(0, keys["position"]))
                xlistvalues.append(keys["peso"])
                xlistvalues.append(keys["costobase"])
                xlistvalues.append(keys["conid"])
                xlistvalues.append(keys["sector"])

                if vehiculo == "Stock":
                    xlistvalues.append(keys["dividendo"] * keys["position"])
                elif vehiculo == "Crypto":
                    xlistvalues.append(keys["dividendo"])
                else:
                    xlistvalues.append(keys["dividendo"])

                xlistvalues.append(keys["objetivo"])
                xlistvalues.append(keys["retorno"])
                xlistvalues.append(keys["unrealizedpnl"])
                xlistvalues.append(keys["dividendYield"])
                xlistvalues.append(keys["exDividendDate"])
                xlistvalues.append(factor)
                xlistvalues.append(keys["deuda"])
                xlistvalues.append(keys["mrkprice"])
                xlistvalues.append(keys["open"])
                xlistvalues.append(keys["dgyp"])

                # La posicion se cierra cuando no quedan unidades, no cuando vale poco: con el umbral
                # de 5 USD un mrkprice que no llego (0) daba de baja una posicion viva, y una compra
                # chica nacia de baja en el ciclo siguiente al insert, que escribe iactiva='Y'.
                Debaja = keys["position"] == 0
                if Debaja:
                    xlistvalues[0] = 0  # position[0] = 0 cuando iactiva='N'
                xlistvalues.append("N" if Debaja else "Y")
                if Debaja:
                    cursor.execute(
                        "UPDATE market SET encartera = 'N' WHERE symbol = %s AND account = %s",
                        (ticket, account),
                    )
                xlistvalues.append(keys["empresa"])
                xlistvalues.append(keys["region"] if "region" in keys else "")
                xlistvalues.append(keys["country"] if "country" in keys else "")
                xlistvalues.append(datetime.now())
                xlistvalues.append(keys["estrategia"] if "estrategia" in keys else "")
                xlistvalues.append("N" if vehiculo == "Crypto" else keys.get("categoriaActivo", ""))

                xlistvalues.append(ticket)
                xlistvalues.append(account)
                valuesupd = tuple(xlistvalues)
                cursor.execute(qry % valuesupd)
            except Exception as e:
                print("[update_inversion.update({})]: {} - {}={}".format(vehiculo, e, qry, valuesupd))

        def insert(keys, ticket):
            try:
                found = self.select_inversion(tipoin=vehiculo, ticket=ticket)
                if not found:
                    qry = """INSERT INTO inversion (ticket, iactiva, fealta, febaja, estrategia, empresa, costobase, conid, 
                                                            mrkprice, position, sector, exDividendDate, factor_cambio,
                                                            divisa, tipoinv, useraccount, region, country,
                                                            categoriaActivo"""
                    fectime = datetime.now()
                    exdiv = keys["exDividendDate"] if "exDividendDate" in keys else "9999-12-31"
                    factor = keys["factor_cambio"] if "factor_cambio" in keys else 1
                    divisa = keys["divisa"] if "divisa" in keys else "USD"
                    region = keys["region"] if "region" in keys else ""
                    country = keys["country"] if "country" in keys else ""
                    ylistvalues = [
                        ticket,
                        "Y",
                        fectime.date(),
                        "9999-12-31",
                        keys["estrategia"],
                        keys["empresa"],
                        keys["costobase"],
                        keys["conid"],
                        keys["mrkprice"],
                        keys["position"],
                        keys["sector"],
                        exdiv,
                        factor,
                        divisa,
                        vehiculo,
                        account,
                        region,
                        country,
                        "N" if vehiculo == "Crypto" else keys.get("categoriaActivo") or None,
                        str(datetime.now()),
                    ]

                    valuesins = tuple(ylistvalues)
                    qry += ", timestamp) VALUES ({});".format(",".join("%s" for _ in range(len(valuesins))))
                    cursor.execute(qry, valuesins)

            except Exception as e:
                print("[update_inversion.insert({})]: {}".format(vehiculo, e))

        def baja(keys):
            try:
                xlistvalues = []
                qry = """UPDATE inversion SET iactiva = '%s', position = 0, timestamp = '%s'
                        WHERE ticket ='%s' AND useraccount ='%s';"""

                xlistvalues.append("N")
                xlistvalues.append(datetime.now())

                xlistvalues.append(keys)
                xlistvalues.append(account)
                valuesupd = tuple(xlistvalues)
                cursor.execute(qry % valuesupd)
                # Este es el camino real de cierre -- el broker deja de reportar el simbolo -- y no
                # tocaba market: encartera quedaba en 'Y' para siempre. El umbral de valor dentro de
                # update() solo se dispara si el broker todavia reporta la posicion.
                cursor.execute(
                    "UPDATE market SET encartera = 'N' WHERE symbol = %s AND account = %s",
                    (keys, account),
                )
            except Exception as e:
                print("[update_inversion.baja({})]: {}".format(vehiculo, e))

        try:
            conn = self._conectar(tabla="update.inversion")
            cursor = conn.cursor()

            # recupera cartera actual
            cartera = self.select_inversion(account=account, tipoin=vehiculo, ticket="update")

            # enumera new positions para el apareamiento
            orden = [{"ticket": "ticket"}, "ASC"]
            in_cartera = sort_positions(cartera, orden)

            old = enumerate(in_cartera)
            eof_old, old_position = next(old, (None, None))

            # enumera new positions para el apareamiento
            orden = [{"ticket": "ticket"}, "ASC"]
            in_positions = sort_positions(positions, orden)

            new = enumerate(in_positions)
            eof_new, new_position = next(new, (None, None))

            # aparea positions y assets para construir positions actualizada
            while (eof_old is not None) and (eof_new is not None):

                # actualiza position
                if old_position["ticket"] == new_position["ticket"]:

                    update(new_position, new_position["ticket"])
                    eof_old, old_position = next(old, (None, None))
                    eof_new, new_position = next(new, (None, None))
                else:
                    # inserta position
                    if old_position["ticket"] > new_position["ticket"]:

                        insert(new_position, new_position["ticket"])
                        eof_new, new_position = next(new, (None, None))
                    else:
                        # inactiva position
                        if old_position["iactiva"] == "Y":
                            baja(old_position["ticket"])

                        eof_old, old_position = next(old, (None, None))

            # cuando sea nueva cartera y no tenga historia
            if eof_new is not None:
                while eof_new is not None:
                    insert(new_position, new_position["ticket"])
                    eof_new, new_position = next(new, (None, None))

            # posiciones viejas que ya no están en la nueva cartera — dar de baja
            while eof_old is not None:
                if old_position["iactiva"] == "Y":
                    baja(old_position["ticket"])
                eof_old, old_position = next(old, (None, None))

            conn.commit()
            cursor.close()
            conn.close()
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: update_inversion({})]: {}".format(vehiculo, error))

    def get_totales_inversiones(self, vehiculo=None):
        """
        Obtiene los totales consolidados de todas las inversiones activas.
        @return: dict con total_costo_base, total_mercado, total_ganancia_dia, total_unrealized_pnl, total_deuda
        """
        try:
            conn = self._conectar(tabla="select.inversion")
            cursor = conn.cursor()

            qry = """SELECT
                        SUM(costobase) as total_costo_base,
                        SUM(mrkprice * position) as total_mercado,
                        SUM(dgyp) as total_ganancia_dia,
                        SUM(unrealizedpnl) as total_unrealized_pnl,
                        SUM(deuda) as total_deuda
                     FROM inversion
                     WHERE iactiva = 'Y'"""

            if vehiculo is None:
                qry += ";"
                cursor.execute(qry)
                result = cursor.fetchone()

            elif vehiculo is not None:
                qry += " AND tipoinv = %s;"
                cursor.execute(qry, vehiculo)
                result = cursor.fetchone()

            cursor.close()
            conn.close()

            if result:
                return {
                    "total_costo_base": result[0] or 0.0,
                    "total_mercado": result[1] or 0.0,
                    "total_ganancia_dia": result[2] or 0.0,
                    "total_unrealized_pnl": result[3] or 0.0,
                    "total_deuda": result[4] or 0.0,
                }
            else:
                return {
                    "total_costo_base": 0.0,
                    "total_mercado": 0.0,
                    "total_ganancia_dia": 0.0,
                    "total_unrealized_pnl": 0.0,
                    "total_deuda": 0.0,
                }

        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: get_totales_inversiones()]: {}".format(error))
            return {
                "total_costo_base": 0.0,
                "total_mercado": 0.0,
                "total_ganancia_dia": 0.0,
                "total_unrealized_pnl": 0.0,
                "total_deuda": 0.0,
            }

    def get_totales_otros_activos(self, vehiculo=None):
        """
        Obtiene los totales consolidados de todas las inversiones activas asociada al vehiculo y otros activos.
        @return: dict con total_costo_base, total_mercado, total_ganancia_dia, total_unrealized_pnl
        """
        try:
            conn = self._conectar(tabla="select.inversion")
            cursor = conn.cursor()

            qry = """SELECT
                        O.symbol as symbol,
                        I.conid,
                        O.descripcion as asset,
                        I.position as posicion,
                        I.costobase as total_costo_base,
                        (I.mrkprice * I.position) as total_mercado,
                        (I.dgyp) as total_ganancia_dia,
                        (I.unrealizedpnl) as total_unrealized_pnl,
                        I.divisa as divisa,
                        I.factor_cambio as tasa
                     FROM inversion I, otros_activos O
                     WHERE I.iactiva = 'Y'
                     AND   I.ticket = O.symbol"""

            if vehiculo is None:
                qry += ";"

                cursor.execute(qry)
                result = cursor.fetchone()

            elif vehiculo is not None:
                qry += " AND I.tipoinv = %s;"
                cursor.execute(qry, (vehiculo,))
                result = cursor.fetchall()

            cursor.close()
            conn.close()

            if result:
                ix = [columna[0] for columna in cursor.description]
                lista = []
                for keys in result:
                    lista.append(dict(zip(ix, keys)))

                return lista
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: get_totales_otros_activos()]: {}".format(error))
            return []

    def select_otros_activos(
        self,
        symbol=None,
        idSymbol=None,
        account=None,
        descripcion=None,
    ):
        """
        @param symbol:
        @param account:
        @return: retorna list() de asset."""
        try:
            conn = self._conectar(tabla="select.otros_activos")
            cursor = conn.cursor()
            qry, sql, found, desc, xlis = None, None, False, None, []

            if symbol == "all" and account is None:
                qry = "SELECT * FROM otros_activos;"
                cursor.execute(qry)
                sql = cursor.fetchall()

            elif symbol == "all" and account is not None:
                qry = "SELECT * FROM otros_activos where cuenta = '%s';"
                cursor.execute(qry % account)
                sql = cursor.fetchall()

            elif idSymbol is not None:
                qry = "SELECT * FROM otros_activos WHERE idcrypto = %s;"
                cursor.execute(qry, idSymbol)
                sql = cursor.fetchone()

            elif descripcion is not None:
                qry = "SELECT * FROM otros_activos WHERE descripcion LIKE %s LIMIT 1;"
                cursor.execute(qry, (f"%{descripcion}%",))
                sql = cursor.fetchone()

            elif account is not None:
                # sin la cuenta devolvia la fila del id mas bajo: un par en dos cuentas leia la de la otra
                qry = "SELECT * FROM otros_activos WHERE symbol = %s AND cuenta = %s;"
                cursor.execute(qry, (symbol, account))
                sql = cursor.fetchone()

            else:
                qry = "SELECT * FROM otros_activos WHERE symbol = %s;"
                cursor.execute(qry, symbol)
                sql = cursor.fetchone()

            if sql:
                found = True
                ix = [columna[0] for columna in cursor.description]

                if idSymbol is not None or descripcion is not None:
                    xlis.append(dict(zip(ix, sql)))

                elif symbol != "all":
                    xlis.append(dict(zip(ix, sql)))

                elif symbol == "all":
                    for keys in sql:
                        xlis.append(dict(zip(ix, keys)))

            return xlis, found
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: select_otros_activos()]: {}".format(error))
            return [], False
        finally:
            cursor.close()
            conn.close()

    def update_otros_activos(self, account=None, values=None, symbol=None):
        """
        @param values:
        @param symbol:
        @return: actualiza taraba otros_activos."""
        try:
            conn = self._conectar(tabla="update.crypto")
            cursor = conn.cursor()
            valuesins = []
            qry = "UPDATE otros_activos SET "

            _, found = self.select_otros_activos(account=account, symbol=symbol)
            if found:

                for keys, vals in values.items():

                    qry = qry + keys + "='%s', "
                    valuesins.append(vals)

                valuesins.append(account)
                valuesins.append(symbol)
                qry += "WHERE cuenta='%s' AND symbol='%s';"
                qry = qry.replace(", WHERE", " WHERE")

                valuesupd = tuple(valuesins)
                cursor.execute(qry % valuesupd)
            conn.commit()
            cursor.close()
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: update_otros_activos()]: {}".format(error))

    def update_otros_activos_indicadores(self, symbol, cuenta, data):
        """Actualiza campo indicadores (JSON) en otros_activos."""
        try:
            conn = self._conectar(tabla="update.crypto")
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE otros_activos SET indicadores = %s WHERE symbol = %s AND cuenta = %s",
                (json.dumps(data, default=str), symbol, cuenta),
            )
            conn.commit()
            cursor.close()
        except Exception as e:
            self.logger.error(f"update_otros_activos_indicadores({symbol}): {e}")

    def delete_otros_activos(self, symbol=None, cuenta=None):
        """
        Elimina un registro de la tabla otros_activos.
        @param symbol: símbolo a eliminar
        @param cuenta: cuenta específica (opcional)
        @return: True si se eliminó correctamente
        """
        try:
            conn = self._conectar(tabla="delete.otros_activos")
            cursor = conn.cursor()

            if cuenta:
                qry = "DELETE FROM otros_activos WHERE symbol = %s AND cuenta = %s;"
                cursor.execute(qry, (symbol, cuenta))
            else:
                qry = "DELETE FROM otros_activos WHERE symbol = %s;"
                cursor.execute(qry, (symbol,))

            conn.commit()
            deleted = cursor.rowcount > 0
            cursor.close()
            conn.close()
            return deleted
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: delete_otros_activos()]: {}".format(error))
            return False

    # get info from en formato yfinance into otros_activos
    def get_yf_CNV(self, symbol: str, start: Optional[str] = None, end: Optional[str] = None):
        """
        Simula la función yf.download, extrayendo datos de rendimiento y volumen
        calculado de la tabla 'diaria_cnv' de MySQL.

        Args:
            symbol (str): El codCAFCI (ej. 'FCI001').
            start (str, opcional): Fecha de inicio para el filtro (YYYY-MM-DD).
            end (str, opcional): Fecha de fin para el filtro (YYYY-MM-DD).

        Returns:
            pd.DataFrame: DataFrame con las columnas 'Close' y 'Volume',
                        indexado por 'Date'.
        """

        # obtiene idcrypto desde tabla otros_activos
        OtrActivos, found = self.select_otros_activos(symbol=symbol)
        if not found or not OtrActivos:
            return pd.DataFrame()

        # 1. Construir la consulta SQL con los cálculos y el filtro principal
        sql_query = f"""
        SELECT
            fecha AS Date,
            valorAnterior/1000 Open, 
            GREATEST(valorAnterior, valoractual)/1000 High , 
            LEAST(valorAnterior, valoractual)/1000 Low, 
            valorActual / 1000 AS Close,
            TRUNCATE(patrimonioActual / valorActual, 0) AS Volume
        FROM
            diaria_cnv
        WHERE
            codCAFCI = '{OtrActivos[0]["idcrypto"]}'
        """

        # 2. Añadir filtros de fecha si se proporcionan
        if start:
            sql_query += f" AND fecha >= '{start}'"

        elif start is None:
            inicio = datetime.now() - timedelta(days=1800)
            desde = inicio.strftime("%Y-%m-%d")
            sql_query += f" AND fecha >= '{desde}'"

        if end:
            sql_query += f" AND fecha <= '{end}'"
        elif end is None:
            sql_query += f" AND fecha <= CURDATE()"

        sql_query += " ORDER BY fecha ASC"  # Es buena práctica ordenar por fecha

        # 3. Conexión y ejecución (Bloque robusto try...except)
        conn = None
        try:
            conn = self._conectar(tabla="select.diaria_cnv.yf")
            cursor = conn.cursor()
            cursor.execute(sql_query)
            rows = cursor.fetchall()
            cols = [desc[0] for desc in cursor.description]
            cursor.close()

            df = pd.DataFrame.from_records(rows, columns=cols, coerce_float=True)

            # 4. Formatear la salida (como un resultado de yfinance)
            if not df.empty:
                df.set_index("Date", inplace=True)
                df.index = pd.to_datetime(df.index)

            return df

        except (Exception, EncodingWarning, connect.Error) as e:
            print(f"get_yf_CNV(): {e}")
            return pd.DataFrame()  # Devolver DataFrame vacío en caso de error

        finally:
            if conn:
                conn.close()

    def insert_otros_activos(
        self,
        symbol=None,
        values=None,
        cuenta="B0000001",
        avgcost_override=0,
        base_asset=None,
        idcrypto_override=None,
        descripcion=None,
    ):
        """
        @param symbol: ticket (crypto) o nombre del fondo (FCI)
        @param cuenta: cuenta destino
        @param avgcost_override: si >0 usa este valor directo y saltea yfinance (FCI/ARS)
        @param base_asset: asset base override (ej: 'ARS' para fondos FCI)
        @return: agrega symbol en tabla otros_activos."""
        try:
            conn = self._conectar(tabla="insert.otros_activos")
            cursor = conn.cursor()
            valuesins = list()
            qry, values, xlis, found = " ", dict(), list(), False
            ix = (
                "cuenta",
                "idcrypto",
                "descripcion",
                "base_asset",
                "quote_asset",
                "objetivo",
                "fecupdate",
            )
            row, found = self.select_otros_activos(account=cuenta, symbol=symbol)

            if not found:

                if avgcost_override > 0:
                    name = descripcion if descripcion else symbol
                    avg = avgcost_override
                    h52w = 0
                else:
                    ticket = yf.Ticker(symbol.replace("USDT", "-USD"))
                    name = ticket.info["name"] if "name" in ticket.info else " "
                    avg = ticket.info["previousClose"] if "previousClose" in ticket.info else 0
                    h52w = ticket.info["fiftyTwoWeekHigh"] if "fiftyTwoWeekHigh" in ticket.info else 0

                qry = "INSERT INTO otros_activos ("

                if idcrypto_override is not None:
                    conid = idcrypto_override
                else:
                    conidHex = hashlib.sha256(symbol.encode("utf-8")).hexdigest()
                    conid = int(conidHex[:15], 16)

                values.update({"cuenta": cuenta})
                values.update({"idcrypto": conid})
                values.update({"descripcion": name})
                values.update({"base_asset": base_asset if base_asset else symbol.replace("USDT", "")})
                values.update({"quote_asset": "ARS" if avgcost_override > 0 else "USDT"})
                values.update({"avgcost": avg})
                values.update({"objetivo": h52w})
                values.update({"fecupdate": datetime.now()})

                for keys, vals in values.items():
                    qry = qry + keys + ", "
                    valuesins.append(vals)

                valuesins.append(symbol)
                qry += "symbol) VALUES ({});".format(",".join("%s" for _ in range(len(valuesins))))
                cursor.execute(qry, tuple(valuesins))
                values.update({"symbol": symbol})
                xlis.append(values)
                found = True

            else:
                xlis = row
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql::  insert_otros_activos()]: {}".format(error))

        conn.commit()
        cursor.close()
        return xlis, found

    def insert_split(self, symbol=None, values=None):
        """
        @param symbol:
        @param values: dict() con información de campos a actualizar
        @return:"""
        try:
            conn = self._conectar(tabla="select.split")
            cursor = conn.cursor()
            sql = "SELECT * FROM split Where ticket='%s' and date='%s';"
            valuesins = list()
            qry, found = " ", False

            cursor.execute(sql % (symbol, values["date"]))
            found = cursor.fetchone()
            if not found:

                qry = "INSERT INTO split ("

                for keys, vals in values.items():
                    qry = qry + keys + ", "
                    valuesins.append(vals)

                valuesins.append(symbol)
                qry += "ticket) VALUES ({});".format(",".join("'%s'" for _ in range(len(valuesins))))
                cursor.execute(qry, tuple(valuesins))

            conn.commit()
            cursor.close()
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: insert_split()]: {}".format(error))

    def select_split(self, symbol="all") -> list:
        """
        @param symbol:
        @return:"""
        try:
            conn = self._conectar(tabla="select.split")
            cursor = conn.cursor()
            sql, ix, found = " ", list(), False

            if symbol == "all":
                sql = """SELECT * FROM split Where aplicado ='N';"""
                cursor.execute(sql)
            else:
                sql = """SELECT * FROM split Where aplicado ='N' AND ticket = '%s';"""
                cursor.execute(sql % symbol)

        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: select_split()]: {}".format(error))

        found = cursor.fetchall()
        ix = [columna[0] for columna in cursor.description]
        return found, ix

    def monitor_residual_positions(self) -> list:
        UMBRAL_STOCK = 0.01
        UMBRAL_VALOR_FCI = 5.0

        conn = self._conectar(tabla="monitor_residual_positions")
        cursor = conn.cursor()
        try:
            cursor.execute("""
                SELECT i.ticket, i.useraccount, i.tipoinv,
                       COALESCE(i.position, 0)          AS position,
                       COALESCE(i.mrkprice * i.position, 0) AS mktvalue,
                       COALESCE(b.book_stock, 0)        AS book_stock
                FROM inversion i
                LEFT JOIN (
                    SELECT b1.simbolo, b1.cuenta, b1.stock AS book_stock
                    FROM booktrading b1
                    INNER JOIN (
                        SELECT simbolo, cuenta, MAX(fechahora) AS max_fh
                        FROM booktrading WHERE delisted = 0
                        GROUP BY simbolo, cuenta
                    ) b2 ON b1.simbolo = b2.simbolo
                         AND b1.cuenta  = b2.cuenta
                         AND b1.fechahora = b2.max_fh
                ) b ON i.ticket = b.simbolo AND i.useraccount = b.cuenta
                WHERE i.iactiva = 'Y'
            """)
            rows_activas = cursor.fetchall()

            # inversion.iactiva='N' pero booktrading sigue con activa='Y' — desincronizado
            cursor.execute("""
                SELECT i.ticket, i.useraccount, i.tipoinv,
                       COALESCE(b.stock, 0)                        AS book_stock,
                       COALESCE(b.stock * b.preciocierre, 0)       AS mktvalue
                FROM bdinv.inversion i
                INNER JOIN (
                    SELECT b1.simbolo, b1.cuenta, b1.stock, b1.preciocierre
                    FROM booktrading b1
                    INNER JOIN (
                        SELECT simbolo, cuenta, MAX(fechahora) AS max_fh
                        FROM booktrading WHERE delisted = 0 AND activa = 'Y'
                        GROUP BY simbolo, cuenta
                    ) b2 ON b1.simbolo = b2.simbolo
                         AND b1.cuenta  = b2.cuenta
                         AND b1.fechahora = b2.max_fh
                ) b ON b.simbolo = i.ticket AND b.cuenta = i.useraccount
                WHERE i.iactiva = 'N'
                  AND i.tipoinv NOT IN ('Stock', 'Crypto', 'BotCrypto')
            """)
            rows_book = cursor.fetchall()
        finally:
            cursor.close()
            conn.close()

        alertas = []
        for ticket, account, tipoin, position, mktvalue, book_stock in rows_activas:
            book_stock = float(book_stock or 0)
            mktvalue = float(mktvalue or 0)
            es_fci = tipoin not in ("Stock", "Crypto", "BotCrypto")

            if abs(book_stock) < UMBRAL_STOCK:
                alertas.append(
                    {
                        "symbol": ticket,
                        "account": account,
                        "tipoin": tipoin,
                        "book_stock": book_stock,
                        "mktvalue": mktvalue,
                        "motivo": "book_stock≈0",
                    }
                )
            elif es_fci and 0 < mktvalue < UMBRAL_VALOR_FCI:
                alertas.append(
                    {
                        "symbol": ticket,
                        "account": account,
                        "tipoin": tipoin,
                        "book_stock": book_stock,
                        "mktvalue": mktvalue,
                        "motivo": f"residual_fci ${mktvalue:.2f}",
                    }
                )

        # inversion inactiva pero booktrading sigue activo — desincronizado
        simbolos_ya = {(a["symbol"], a["account"]) for a in alertas}
        for ticket, account, tipoin, book_stock, mktvalue in rows_book:
            if (ticket, account) not in simbolos_ya:
                alertas.append(
                    {
                        "symbol": ticket,
                        "account": account,
                        "tipoin": tipoin,
                        "book_stock": float(book_stock or 0),
                        "mktvalue": float(mktvalue or 0),
                        "motivo": f"residual_fci ${float(mktvalue or 0):.4f}",
                        "source": "desync",
                    }
                )

        return alertas

    def close_residual_fci(self, account: str, symbol: str) -> bool:
        """Cierra una posición residual de FCI: activa='N' + stock=0 en booktrading, iactiva='N' en inversion."""
        conn = self._conectar(tabla="close_residual_fci")
        try:
            cursor = conn.cursor()
            # activa='N' en todos los rows — señal para monitoreo y write_csv
            cursor.execute(
                "UPDATE booktrading SET activa = 'N' "
                "WHERE cuenta = %s AND simbolo = %s AND divisa = 'ARS' AND delisted = 0",
                (account, symbol),
            )
            # stock=0 solo en el último row — impide extrapolación hacia adelante sin borrar historia
            cursor.execute(
                """UPDATE booktrading SET stock = 0
                   WHERE cuenta = %s AND simbolo = %s AND divisa = 'ARS' AND delisted = 0
                   AND fechahora = (
                       SELECT max_fh FROM (
                           SELECT MAX(fechahora) AS max_fh FROM booktrading
                           WHERE cuenta = %s AND simbolo = %s AND divisa = 'ARS' AND delisted = 0
                       ) AS t
                   )""",
                (account, symbol, account, symbol),
            )
            cursor.execute(
                "UPDATE inversion SET iactiva = 'N', position = 0, timestamp = %s "
                "WHERE useraccount = %s AND ticket = %s",
                (datetime.now(), account, symbol),
            )
            conn.commit()
            return True
        except Exception as e:
            print(f"[Mysql:: close_residual_fci({symbol}, {account})]: {e}")
            return False
        finally:
            cursor.close()
            conn.close()

    def check_lotes_vs_position(self, account: str) -> list:
        """
        Compara lotes activos en booktrading vs position en inversion para la cuenta.
        Retorna lista de dicts con delta != 0: {simbolo, lotes_book, ib_position, delta, divisa, divisas}
        Excluye: divisa ARS (FCI), codigo != 'O', delisted, inversion no Stock.
        El lote disponible es cantidad - sell: una venta parcial descuenta en sell y deja la fila activa.
        """
        conn = cursor = None
        try:
            conn = self._conectar(tabla="select.booktrading.lotes_reconcile")
            cursor = conn.cursor()
            cursor.execute(
                """SELECT simbolo, SUM(cantidad - COALESCE(sell, 0)) AS lotes_book,
                          MAX(divisa) AS divisa, COUNT(DISTINCT divisa) AS divisas
                     FROM booktrading
                    WHERE cuenta = %s
                      AND activa = 'Y'
                      AND codigo = 'O'
                      AND delisted = 0
                      AND divisa <> 'ARS'
                    GROUP BY simbolo""",
                (account,),
            )
            cols = [c[0] for c in cursor.description]
            book_map = {r["simbolo"]: r for r in (dict(zip(cols, row)) for row in cursor.fetchall())}

            cursor.execute(
                """SELECT ticket, COALESCE(position, 0) AS position
                     FROM inversion
                    WHERE useraccount = %s AND iactiva = 'Y' AND tipoinv = 'Stock'""",
                (account,),
            )
            cols2 = [c[0] for c in cursor.description]
            inv_map = {r["ticket"]: float(r["position"]) for r in (dict(zip(cols2, row)) for row in cursor.fetchall())}

            all_symbols = set(book_map) | set(inv_map)
            deltas = []
            for sym in sorted(all_symbols):
                fila_book = book_map.get(sym) or {}
                lotes_book = float(fila_book.get("lotes_book") or 0)
                ib_position = inv_map.get(sym, 0.0)
                delta = round(lotes_book - ib_position, 6)
                if abs(delta) >= self._TOL_LOTES:
                    deltas.append({"simbolo": sym, "lotes_book": lotes_book, "ib_position": ib_position,
                                   "delta": delta, "divisa": fila_book.get("divisa") or "USD",
                                   "divisas": int(fila_book.get("divisas") or 1)})
            return deltas
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: check_lotes_vs_position()]: {e}")
            return []
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()


    def roi_ordenes_venta(self, account: str = None, meses: int = 6, umbrales: dict = None) -> dict:
        """
        Distribución de ROI y ganancia por ORDEN de venta (símbolo + día) en booktrading.
        La orden es la unidad que mide min_ganancia; min_roi mide lotes.
        ROI de la orden = SUM(gprealizadas) / (SUM(producto) - SUM(gprealizadas))
        umbrales: {etiqueta: {"min_roi": x, "min_ganancia": y}} — cuenta cuántas órdenes pasarían.
        Retorna dict con ordenes, percentiles, pasan y resumen (texto listo para log).
        """
        def percentil(vals, p):
            k = (len(vals) - 1) * p / 100.0
            lo = int(k)
            hi = min(lo + 1, len(vals) - 1)
            return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)

        conn = cursor = None
        desde = (datetime.now() - timedelta(days=meses * 30)).date()
        try:
            conn = self._conectar(tabla="select.booktrading.roi_ventas")
            cursor = conn.cursor()
            cursor.execute(
                """SELECT simbolo, DATE(fechahora) AS fecha, SUM(producto) AS producto,
                          SUM(gprealizadas) AS gp, COUNT(*) AS lotes
                     FROM booktrading
                    WHERE codigo = 'C' AND cuenta = %s AND fechahora >= %s
                    GROUP BY simbolo, DATE(fechahora)
                    ORDER BY 2""",
                (account, desde),
            )
            ordenes = []
            for simbolo, fecha, producto, gp, lotes in cursor.fetchall():
                producto, gp = float(producto or 0), float(gp or 0)
                base = producto - gp
                if base > 0:
                    ordenes.append({"simbolo": simbolo, "fecha": str(fecha), "roi": gp / base,
                                    "ganancia": gp, "lotes": int(lotes)})

            if not ordenes:
                return {"account": account, "desde": str(desde), "ordenes": [], "pasan": {},
                        "resumen": f"sin ventas desde {desde}"}

            rois = sorted(o["roi"] for o in ordenes)
            gans = sorted(o["ganancia"] for o in ordenes)
            roi_p = {p: percentil(rois, p) for p in (25, 50, 75, 90)}
            gan_p = {p: percentil(gans, p) for p in (25, 50, 75, 90)}

            pasan = {}
            for etiqueta, cfg in (umbrales or {}).items():
                min_roi = float(cfg.get("min_roi", 0))
                min_gan = float(cfg.get("min_ganancia", 0))
                n = sum(1 for o in ordenes if o["roi"] >= min_roi and o["ganancia"] >= min_gan)
                pasan[etiqueta] = {"min_roi": min_roi, "min_ganancia": min_gan, "n": n,
                                   "pct": n / len(ordenes)}

            resumen = "{} ordenes desde {} ({} -> {}) | ROI {} | Ganancia {} max={:.0f}".format(
                len(ordenes), desde, ordenes[0]["fecha"], ordenes[-1]["fecha"],
                "/".join("p{}={:.0%}".format(p, roi_p[p]) for p in (25, 50, 75, 90)),
                "/".join("p{}={:.0f}".format(p, gan_p[p]) for p in (25, 50, 75, 90)),
                max(gans),
            )
            for etiqueta, d in pasan.items():
                resumen += " | {} (ROI>={:.0%} gan>={:.0f}): {} ({:.0%})".format(
                    etiqueta, d["min_roi"], d["min_ganancia"], d["n"], d["pct"])

            return {"account": account, "desde": str(desde), "ordenes": ordenes,
                    "roi_pct": roi_p, "ganancia_pct": gan_p, "pasan": pasan, "resumen": resumen}
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: roi_ordenes_venta()]: {e}")
            return {"account": account, "desde": str(desde), "ordenes": [], "pasan": {},
                    "resumen": f"error: {e}"}
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()
