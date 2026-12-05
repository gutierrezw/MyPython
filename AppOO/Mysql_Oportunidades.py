from Modulos_Mysql import BDsystem
from Modulos_python import datetime, math, time, timedelta, hashlib, json, connect, logging
from Modulos_Utilitarios import is_none
from Mysql_BookTrading import BookTrading


_logger = logging.getLogger("Mysql")


class RepositorioOportunidadesBuySell(BookTrading):  # ---------------------------------------------------------------
    """
    -- Class de oportunidades generadas, acciones y trading realziados."""

    def __init__(self):
        self.display = False
        self.logger = logging.getLogger("RepositorioOportunidades")

    def _conectar(self, tabla=None) -> object:
        try:
            conn = BDsystem.connect_dbase(tabla, display=self.display)
            return conn
        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: RepositorioOportunidadesBuySell_conectar(): {error}]")

    # consulta oportunidades por tipo, subtipo y estado
    def obtener_por_tipo(self, tipo="sell", subtipo=None, estado=None):
        # Este es el dataset de entrenamiento de los modelos IA, y hash_id no es unico en la tabla:
        # el fallback de actualizar_oportunidad* solo mira estado='pendiente', asi que una fila ya
        # ejecutada queda invisible y se inserta otra con el mismo hash. Medido 2026-11-10: 12 filas
        # excedentes de 122 en buy (9,8%) — FIRY pesaba 4x y UUUU 3x en el entrenamiento.
        # Se agrupa por (hash_id, recomendado) y no por hash_id solo: el duplicado con la misma
        # etiqueta colapsa, pero el grupo con etiquetas distintas conserva sus dos filas. Con MAX(id)
        # sobre hash_id solo ganaria la fila mas nueva, que en 3 grupos es la propuesta sin cerrar
        # (recomendado 0) y no el hecho consumado — se perdian VGSH rechazada, NOMD y PBR ejecutadas.
        # El filtro de recomendado lo aplica el consumidor, asi que aqui el contrato no cambia:
        # las pendientes siguen devolviendose
        sql = """
            SELECT * FROM oportunidadesbuysell
             WHERE tipo = %s
               AND id IN (SELECT MAX(id) FROM oportunidadesbuysell
                           WHERE tipo = %s GROUP BY hash_id, recomendado)
        """
        params = [tipo, tipo]
        if subtipo:
            sql += " AND subtipo = %s"
            params.append(subtipo)

        if estado:
            sql += " AND estado = %s"
            params.append(estado)

        with self._conectar(tabla="oportunidadesbuysell") as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            columns = [column[0] for column in cursor.description]
            return cursor.fetchall(), columns

    # consulta oportunidades por symbol
    def obtener_por_symbol(self, symbol):
        sql = "SELECT * FROM oportunidadesbuysell WHERE symbol = %s"
        with self._conectar(tabla="oportunidadesbuysell") as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(sql, (symbol,))
            return cursor.fetchall()

    # Elimina oportunidades por hash_id
    def eliminar_por_hash(self, hash_id):
        sql = "DELETE FROM oportunidadesbuysell WHERE hash_id = %s"
        with self._conectar(tabla="oportunidadesbuysell") as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (hash_id,))
            conn.commit()

    # Elimina por inciio de sesión, tipo y subtipo
    def eliminar_por_estado(self, estado, tipo, subtipo):
        sql = "DELETE FROM oportunidadesbuysell WHERE estado = %s AND tipo = %s AND subtipo = %s"
        with self._conectar(tabla="oportunidadesbuysell") as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (estado, tipo, subtipo))
            conn.commit()

    @staticmethod
    def generar_hash_id(account, symbol, option, fecha=None, tipo=None, subtipo=None, recomendado=None):
        try:
            date = fecha if fecha is not None else datetime.now().strftime("%Y-%m-%d")
            hash_id = f"{account}_{symbol}_{option}_{date}_{tipo}_{subtipo}_{recomendado}"
            return hashlib.md5(hash_id.encode()).hexdigest()

        except (Exception, EncodingWarning, connect.Error) as e:
            print(f"evaluar_generar_hash_id(): {e}")

    # Verifica si ya existe una oportunidad con tolerancia en el ROI
    def ya_existe_con_tolerancia(self, symbol, option, fecha, nuevo_roi, tolerancia=0.10):
        try:
            sql = """
                SELECT json_detalle->>'$.roi' AS roi
                FROM oportunidadesbuysell
                WHERE symbol = %s AND opcion = %s AND fecha = %s AND tipo = 'sell' AND estado = 'pendiente' AND enviada < 2
                ORDER BY timestamp DESC
                LIMIT 1
            """
            with self._conectar(tabla="oportunidadesbuysell") as conn:
                # cursor = conn.cursor(dictionary=True)
                cursor = conn.cursor()
                cursor.execute(sql, (symbol, option, fecha))
                resultado = cursor.fetchone()

                # Si hay un resultado, verifica la tolerancia del ROI
                if resultado and resultado[0]:
                    roi_existente = float(resultado[0])
                    diferencia = abs(nuevo_roi - roi_existente) / max(abs(roi_existente), 1e-6)
                    return diferencia <= tolerancia
                return False
        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: RepositorioOportunidadesBuySell.ya_existe_con_tolerancia(): {error}]")

    def ya_existe_hash(self, hash_id):
        # True existe, False no existe, None error de BD. El fallback de actualizar_oportunidad* solo
        # mira estado='pendiente', asi que una fila ya ejecutada o rechazada queda invisible, devuelve
        # existe=False y nace otra fila pendiente con el mismo hash. Medido 2026-11-10: 15 grupos
        # duplicados sobre 370 filas y 12 excedentes de 122 en el dataset de entrenamiento buy (9,8%)
        # — FIRY pesaba 4x y UUUU 3x. No se cierra con un indice UNIQUE: abortaria con 1062 el
        # UPDATE ... SET hash_id de actualizar_oportunidad*, que reescribe el hash de las pendientes
        try:
            sql = "SELECT id FROM oportunidadesbuysell WHERE hash_id = %s LIMIT 1"
            with self._conectar(tabla="oportunidadesbuysell") as conn:
                cursor = conn.cursor()
                cursor.execute(sql, (hash_id,))
                return cursor.fetchone() is not None
        except (Exception, EncodingWarning, connect.Error) as error:
            _logger.error(f"[Mysql:: RepositorioOportunidadesBuySell.ya_existe_hash(): {error}]")
            return None

    # Detalle de oportunidad de venta
    def detalle_OportunidadSell(self, origen, grafico_url=None, row=None):

        detalle = {
            "profit": row.get("Profit"),
            "roi": row.get("%Roi"),
            "Confianza": row.get("confianza", 0),
            "Nro_lotes": row.get("NroLotes"),
            "cantidad_sell": row.get("CantidadSell"),
            "price_market": row.get("PriceMarket"),
            "costo_acumulado": row.get("CostoCum"),
            "costo_base": row.get("CostoBase"),
            "position": row.get("Position"),
            "Disponible": row.get("Disponible"),
            "Pos_AvgCost": row.get("PosAvgCost"),
            "Pos_Position": row.get("PosPosition"),
            "Pos_CostBase": row.get("PosCostobase"),
            "recomendado": row.get("Recomendado"),
            "comentarios": row.get("Comentarios"),
            "indicadores": row.get("Datostecnicos") or {},
            "capas": row.get("capas") or {},
            "grafico_url": grafico_url,
            "otros": {"modelo": origen, "timestamp_local": str(datetime.now())},
        }
        return json.dumps(detalle)

    def detalle_OportunidadBuy(self, origen, row=None):
        import math

        def _sanitize(v):
            if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                return None
            if isinstance(v, dict):
                return {k: _sanitize(val) for k, val in v.items()}
            if isinstance(v, list):
                return [_sanitize(i) for i in v]
            return v

        detalle = {
            "ganancia_precio": row.get("ganancia_precio", 0),
            "ganancia_inversion": row.get("ganancia_inversion", 0),
            "dividend_yield": row.get("dividend_yield", 0),
            "score": row.get("score", 0),
            "Confianza": row.get("confianza", 0),
            "monto_sugerido": row.get("monto_sugerido", 0),
            "cantidad_buy": row.get("cantidad_buy", 0),
            "last": row.get("last", 0),
            "avgcost": row.get("avgcost", 0),
            "cantidad_post": row.get("cantidad_post", 0),
            "avgcost_post": row.get("avgcost_post", 0),
            "retorno_post": row.get("retorno_post", 0),
            "objetivo": row.get("objetivo", 0),
            "ex_dividend_date": row.get("ex_dividend_date"),
            "pre_dividendos": row.get("pre_dividendos", 0),
            "post_dividendos": row.get("post_dividendos", 0),
            "pre_costobase": row.get("pre_costobase", 0),
            "post_costobase": row.get("post_costobase", 0),
            "recomendado": row.get("Recomendado"),
            "comentarios": row.get("Comentarios"),
            "indicadores": _sanitize(row.get("Datostecnicos") or {}),
            "otros": {"modelo": origen, "timestamp_local": str(datetime.now())},
        }
        return json.dumps(detalle)

    # Inserta una nueva oportunidad de compra
    def insertar_buy(self, row, tipo="buy", subtipo=None, origen=None):
        try:
            hash_id = self.generar_hash_id(
                row.get("account"),
                row.get("Symbol"),
                row.get("vehiculo"),
                row.get("Fecha"),
                tipo,
                subtipo,
                row.get("Recomendado"),
            )
            # None es error de BD y tampoco inserta: ante la duda no se ensucia el dataset de
            # entrenamiento, la propuesta se re-evalua en el ciclo siguiente
            if self.ya_existe_hash(hash_id) is not False:
                return False

            detalle = self.detalle_OportunidadBuy(origen, row)

            sql = """
                    INSERT IGNORE INTO oportunidadesbuysell
                    (symbol, account, vehiculo, opcion, tipo, subtipo, origen, hash_id,
                    recomendado, estado, fecha, nota, json_detalle)
                    VALUES (%s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s, %s)
                """

            datos = (
                row["Symbol"],
                row["account"],
                row["vehiculo"],
                row.get("tipo", ""),
                tipo,
                subtipo,
                origen,
                hash_id,
                row.get("Recomendado"),
                "pendiente",
                row["Fecha"],
                row.get("Comentarios"),
                detalle,
            )

            with self._conectar(tabla="insert.oportunidadesbuysell") as conn:
                cursor = conn.cursor()
                cursor.execute(sql, datos)
                conn.commit()
                return True
        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: RepositorioOportunidadesBuySell.insertar_buy(): {error}]")
            return False

    # Inserta una nueva oportunidad en la base de datos
    def insertar_sell(
        self,
        row,
        grafico_url=None,
        tipo="sell",
        subtipo=None,
        origen=None,
        tolerancia_roi=0.10,
    ):

        try:
            if tipo == "sell" and self.ya_existe_con_tolerancia(
                row["Symbol"], row["Opcion"], row["Fecha"], row["%Roi"], tolerancia_roi
            ):
                return False

            hash_id = self.generar_hash_id(
                row.get("account"),
                row.get("Symbol"),
                row.get("Opcion"),
                row.get("Fecha"),
                tipo,
                subtipo,
                row.get("Recomendado"),
            )
            # None es error de BD y tampoco inserta: ante la duda no se ensucia el dataset de
            # entrenamiento, la propuesta se re-evalua en el ciclo siguiente
            if self.ya_existe_hash(hash_id) is not False:
                return False

            detalle = self.detalle_OportunidadSell(origen, grafico_url, row)

            sql = """
                    INSERT IGNORE INTO oportunidadesbuysell
                    (symbol, account, vehiculo, opcion, tipo, subtipo, origen, hash_id, 
                    recomendado, estado, fecha, nota, json_detalle)
                    VALUES (%s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s, %s)
                """

            datos = (
                row["Symbol"],
                row["account"],
                row["vehiculo"],
                row["Opcion"],
                tipo,
                subtipo,
                origen,
                hash_id,
                row.get("Recomendado"),
                "pendiente",
                row["Fecha"],
                row.get("Comentarios"),
                detalle,
            )

            with self._conectar(tabla="insert.oportunidadesbuysell") as conn:
                cursor = conn.cursor()
                cursor.execute(sql, datos)
                conn.commit()
                return True
        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: RepositorioOportunidadesBuySell.insert(): {error}]")
            return False

    # update de una oportunidad existente
    def actualizar_capas(self, hash_id, capas):
        """Escribe json_detalle.capas sin tocar timestamp.

        El timestamp dice cuando corrio el pipeline completo; anotar una capa no es una corrida.
        """
        try:
            sql = """
                UPDATE oportunidadesbuysell
                SET json_detalle = JSON_SET(COALESCE(json_detalle, '{}'), '$.capas', CAST(%s AS JSON))
                WHERE hash_id = %s
            """
            with self._conectar(tabla="accionoportunidades") as conn:
                cursor = conn.cursor()
                cursor.execute(sql, (json.dumps(capas), hash_id))
                rows_afectadas = cursor.rowcount
                conn.commit()
                return True if rows_afectadas > 0 else False

        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: RepositorioOportunidadesBuySell.actualizar_capas(): {error}]")

    def actualizar_oportunidad(self, hash_id=None, estado=None, origen=None, tipo=None, subtipo=None, row=None):
        try:
            # caso de actualización con hash_id (actualiza oportunidad específica)
            if hash_id is not None:
                sql = """
                    UPDATE oportunidadesbuysell
                    SET json_detalle = %s, timestamp = NOW()
                    WHERE hash_id = %s AND estado = %s
                """
                detalle = self.detalle_OportunidadSell(origen=origen, row=row)
                datos = (detalle, hash_id, estado)

            # caso de actualización sin hash_id (actualiza la última oportunidad pendiente)
            if hash_id is None:
                sql = """
                    UPDATE oportunidadesbuysell
                    SET json_detalle = %s, timestamp = NOW(), hash_id = %s, fecha = %s
                    WHERE account = %s AND symbol = %s AND opcion = %s AND estado = 'pendiente'
                """
                account = row.get("account", "")
                symbol = row.get("Symbol", "")
                opcion = row.get("Opcion", "")
                fecha = row.get("Fecha", "")

                # genera nuevo hash_id
                hash_id = self.generar_hash_id(
                    account,
                    symbol,
                    opcion,
                    fecha,
                    tipo,
                    subtipo,
                    row.get("Recomendado"),
                )

                detalle = self.detalle_OportunidadSell(origen=origen, row=row)
                datos = (detalle, hash_id, fecha, account, symbol, opcion)

            with self._conectar(tabla="accionoportunidades") as conn:
                cursor = conn.cursor()
                cursor.execute(sql, datos)
                rows_afectadas = cursor.rowcount
                conn.commit()

                # True si se actualizó al menos una fila, False si no se encontró la oportunidad
                return True if rows_afectadas > 0 else False

        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: RepositorioOportunidadesBuySell.actualizar_oportunidad(): {error}]")

    # update de una oportunidad de compra existente
    def actualizar_oportunidad_buy(self, hash_id=None, estado=None, origen=None, tipo=None, subtipo=None, row=None):
        try:
            # caso de actualización con hash_id (actualiza oportunidad específica)
            if hash_id is not None:
                sql = """
                    UPDATE oportunidadesbuysell
                    SET json_detalle = %s, timestamp = NOW()
                    WHERE hash_id = %s AND estado = %s
                """
                detalle = self.detalle_OportunidadBuy(origen=origen, row=row)
                datos = (detalle, hash_id, estado)

            # caso de actualización sin hash_id (actualiza la última oportunidad pendiente)
            if hash_id is None:
                sql = """
                    UPDATE oportunidadesbuysell
                    SET json_detalle = %s, timestamp = NOW(), hash_id = %s, fecha = %s
                    WHERE account = %s AND symbol = %s AND vehiculo = %s AND tipo = 'buy' AND estado = 'pendiente'
                """
                account = row.get("account", "")
                symbol = row.get("Symbol", "")
                vehiculo = row.get("vehiculo", "")
                fecha = row.get("Fecha", "")

                # genera nuevo hash_id
                hash_id = self.generar_hash_id(
                    account,
                    symbol,
                    vehiculo,
                    fecha,
                    tipo,
                    subtipo,
                    row.get("Recomendado"),
                )

                detalle = self.detalle_OportunidadBuy(origen=origen, row=row)
                datos = (detalle, hash_id, fecha, account, symbol, vehiculo)

            with self._conectar(tabla="accionoportunidades") as conn:
                cursor = conn.cursor()
                cursor.execute(sql, datos)
                rows_afectadas = cursor.rowcount
                conn.commit()

                return True if rows_afectadas > 0 else False

        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: RepositorioOportunidadesBuySell.actualizar_oportunidad_buy(): {error}]")

    # establec enlace entre oportunidad y buySell
    def registrar_venta(self, recom_id, precio_venta, ganancia_real, comentario=""):
        sql = """
            INSERT INTO accionoportunidades (recom_id, precio_venta, ganancia_real, comentario)
            VALUES (%s, %s, %s, %s)
        """
        with self._conectar(tabla="accionoportunidades") as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (recom_id, precio_venta, ganancia_real, comentario))
            conn.commit()

    def obtener_id_por_hash(self, hash_id):
        sql = """SELECT O.*, conid, mrkprice FROM oportunidadesbuysell as O, inversion 
                  WHERE hash_id = %s AND useraccount = account  AND tipoinv = vehiculo AND ticket = symbol;"""

        with self._conectar(tabla="accionoportunidades") as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (hash_id,))
            row = cursor.fetchone()
            ix = [columna[0] for columna in cursor.description]
            return row, ix if row else None

    # marca una oportunidad como rechazada
    def marcar_oportunidad(
        self,
        hash_id,
        recomendado=-1,
        estado="rechazada",
        razon="Rechazada manualmente.",
    ):
        try:
            sql = """
                UPDATE oportunidadesbuysell
                SET recomendado = %s,
                    estado = %s,
                    enviada = 2,
                    nota = %s,
                    json_detalle = JSON_SET(
                        json_detalle,
                        '$.recomendado', %s
                    )
                WHERE hash_id = %s
            """
            with self._conectar(tabla="accionoportunidades") as conn:
                cursor = conn.cursor()
                cursor.execute(sql, (recomendado, estado, razon, recomendado, hash_id))
                conn.commit()
        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: RepositorioOportunidadesBuySell.marcar_oportunidad(): {error}]")

    def obtener_no_enviadas(self, limite=15):
        try:
            sql = """
                SELECT id, hash_id, symbol, opcion, origen, json_detalle
                FROM oportunidadesbuysell
                WHERE enviada = FALSE AND estado = 'pendiente'
                ORDER BY timestamp
                LIMIT %s
            """
            with self._conectar(tabla="accionoportunidades") as conn:
                cursor = conn.cursor()
                cursor.execute(sql, (limite,))
                ix = [columna[0] for columna in cursor.description]

                return cursor.fetchall(), ix
        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: RepositorioOportunidadesBuySell.obtener_no_enviadas(): {error}]")

    def marcar_como_enviada(self, hash_id):
        try:
            sql = "UPDATE oportunidadesbuysell SET enviada = TRUE WHERE hash_id = %s"
            with self._conectar(tabla="accionoportunidades") as conn:
                cursor = conn.cursor()
                cursor.execute(sql, (hash_id,))
                conn.commit()
        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: RepositorioOportunidadesBuySell.marcar_como_enviada(): {error}]")

    def insert_order_trader(self, values=None, symbol=None):
        """
        @param values:  lista de valores de campos a insertar
        @param symbol: ticket a consultar en Order
        @return: agrega fila  en order_trader."""

        conn = self._conectar(tabla="insert.order_trader")
        cursor = conn.cursor()
        valuesins = list()
        qry = " "
        try:
            qry = "INSERT INTO order_trader ("
            for keys, vals in values.items():
                qry = qry + keys + ", "
                valuesins.append(vals)

            valuesins.append(symbol)
            qry += "symbol) VALUES ({});".format(",".join("%s" for _ in range(len(valuesins))))
            cursor.execute(qry, tuple(valuesins))
            conn.commit()
            cursor.close()
        except (ValueError, Exception, EncodingWarning) as error:
            print("[Mysql:: insert_order_trader()]: {}".format(error))

    def update_order_trader(self, account=None, values=None, symbol=None, orderid=None):
        """
        @param account: cuenta id del vehículo Crypto
        @param values: diccionario con atributos a actualizar
        @param symbol: identificador del activo
        @param orderid: identificador de la orden
        @return:
        """
        conn = self._conectar(tabla="insert.order_trader")
        cursor = conn.cursor()
        valuesins = []
        qry = "UPDATE order_trader SET "

        try:
            for keys, vals in values.items():

                qry = qry + keys + "='%s', "
                valuesins.append(vals)

            valuesins.append(account)
            valuesins.append(symbol)
            valuesins.append(orderid)

            qry += "WHERE account='%s' AND symbol='%s' AND id_order='%s';"
            qry = qry.replace(", WHERE", " WHERE")

            valuesupd = tuple(valuesins)
            cursor.execute(qry % valuesupd)
            conn.commit()
            cursor.close()
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: update_order_trader()]: {}".format(error))

    def update_order_trader_by_client_id(
        self, client_order_id: str, account: str, status: str, stamp_submit=None
    ) -> bool:
        """Actualiza status (y opcionalmente stampSubmit) en order_trader usando clientOrderId."""
        conn = self._conectar(tabla="insert.order_trader")
        cursor = None
        try:
            cursor = conn.cursor()
            if stamp_submit:
                cursor.execute(
                    "UPDATE order_trader SET status=%s, stampSubmit=%s WHERE clientOrderId=%s AND account=%s AND tif IS NOT NULL",
                    (status, stamp_submit, client_order_id, account),
                )
            else:
                cursor.execute(
                    "UPDATE order_trader SET status=%s WHERE clientOrderId=%s AND account=%s AND tif IS NOT NULL",
                    (status, client_order_id, account),
                )
            conn.commit()
            return cursor.rowcount > 0
        except (Exception, connect.Error) as error:
            print(f"[Mysql::update_order_trader_by_client_id]: {error}")
            return False
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def insert_symbol_decision_history(self, symbol: str, agente: str, tag: str, mensaje: str = None, json_contexto: dict = None, order_trader_id: int = None, dedup_key: str = None, account: str = None):
        """
        Registra un evento de decisión en symbol_decision_history.

        @param symbol: símbolo del activo (ej: 'SKLZ', 'BP')
        @param agente: 'GainsCapture' o 'Preservation'
        @param tag: 'CLAUDE', 'ENVIADA', 'FILLED', 'MODIFICADA', 'EXIT', etc
        @param mensaje: descripción legible del evento
        @param json_contexto: dict con contexto técnico (roi, rsi_d, etc)
        @param order_trader_id: referencia a order_trader.id (nullable)
        @param dedup_key: clave estable de la decisión. Si viene, una repetición consecutiva
                          suma en `veces` en vez de insertar fila nueva.
        @param account: cuenta del símbolo. Cierra la corrida cuando aparece una orden nueva.

        `dedup_key` existe porque los agentes que proponen y esperan autorización repiten la
        misma recomendación en cada turno: GainsCapture escribió 63 filas en dos días y 16 de
        ellas eran "vender clase 100%" sobre ADAUSDT el mismo día. El `mensaje` no sirve de
        clave — trae el ROI del momento y la prosa de Claude, que cambian siempre —, así que la
        arma el que llama con lo estable de la decisión (accion+escenario, o la urgencia).

        Los tags de acción real (ENVIADA, FILLED, EXIT, CANCELLED) no pasan `dedup_key`: cada
        orden es un evento único y agruparlas perdería el hecho.

        Solo colapsa repeticiones **consecutivas** — compara contra la última fila de ese
        (symbol, agente). Si en el medio pasó otra cosa, empieza fila nueva: `veces=16` dice
        "16 veces seguidas lo mismo", no "16 veces en la historia", y la línea de tiempo del
        panel sigue leyéndose en orden.

        **Una orden nueva cierra la corrida**, aunque no la haya emitido el agente. El corte no
        puede depender de que el propio agente escriba un ENVIADA: BTG se vendió a mano el
        25/08 (`order_trader.intent='MANUAL'`) mientras GainsCapture recomendaba vender, y sin
        este chequeo la fecha "hasta" se habría seguido estirando por encima de una decisión ya
        tomada — el panel mostraría como pendiente algo que el usuario ya resolvió. `order_trader`
        es donde queda la acción venga del agente, de la autorización por Telegram o del broker,
        así que el corte se mide ahí y no contra los tags de esta misma tabla.
        """
        conn = self._conectar(tabla="insert.symbol_decision_history")
        cursor = None
        try:
            import json
            from datetime import datetime

            json_str = json.dumps(json_contexto) if json_contexto else None
            ahora = datetime.now()
            cursor = conn.cursor()

            if dedup_key:
                cursor.execute(
                    """SELECT id, tag, dedup_key, timestamp FROM symbol_decision_history
                       WHERE symbol = %s AND agente = %s
                       ORDER BY timestamp DESC, id DESC LIMIT 1""",
                    (symbol, agente)
                )
                ultima = cursor.fetchone()
                hubo_orden = False
                if ultima:
                    if account:
                        cursor.execute(
                            """SELECT 1 FROM order_trader
                               WHERE account = %s AND symbol = %s AND stampPlace > %s LIMIT 1""",
                            (account, symbol, ultima[3])
                        )
                    else:
                        cursor.execute(
                            "SELECT 1 FROM order_trader WHERE symbol = %s AND stampPlace > %s LIMIT 1",
                            (symbol, ultima[3])
                        )
                    hubo_orden = cursor.fetchone() is not None

                if ultima and not hubo_orden and ultima[1] == tag and ultima[2] == dedup_key:
                    # se conserva el mensaje y el contexto del último turno: el ROI y el precio
                    # de ahora dicen más que los de la primera vez que se recomendó
                    cursor.execute(
                        """UPDATE symbol_decision_history
                           SET veces = veces + 1, timestamp = %s, mensaje = %s, json_contexto = %s
                           WHERE id = %s""",
                        (ahora, mensaje, json_str, ultima[0])
                    )
                    conn.commit()
                    return

            cursor.execute(
                """INSERT INTO symbol_decision_history
                   (symbol, agente, tag, mensaje, json_contexto, order_trader_id, timestamp,
                    primera_vez, veces, dedup_key)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1, %s)""",
                (symbol, agente, tag, mensaje, json_str, order_trader_id, ahora, ahora, dedup_key)
            )
            conn.commit()
        except (Exception, connect.Error) as error:
            print(f"[Mysql::insert_symbol_decision_history]: {error}")
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def select_symbol_decision_history(self, symbol: str = None, limit: int = 15) -> list:
        """Ultimos eventos de decision de los agentes (GainsCapture, Preservation), del simbolo o de todos.
        Una fila con veces > 1 es la misma recomendacion repetida sin novedad desde primera_vez."""
        conn = self._conectar(tabla="select.symbol_decision_history")
        try:
            cursor = conn.cursor()
            filtro = "WHERE symbol = %s " if symbol else ""
            cursor.execute(
                "SELECT timestamp, symbol, agente, tag, veces, primera_vez, mensaje "
                f"FROM symbol_decision_history {filtro}ORDER BY timestamp DESC LIMIT %s",
                ((symbol, limit) if symbol else (limit,)),
            )
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            _logger.error(f"select_symbol_decision_history({symbol}): {error}")
            return []
        finally:
            conn.close()

    def append_order_audit_log(self, order_id: int, tag: str, mensaje: str = None, data: dict = None) -> bool:
        """
        Registra un evento en order_trader.json_audit_log (Fase 1 - GainsCapture + Preservation).

        @param order_id: clientOrderId de order_trader
        @param tag: 'CLAUDE', 'ENVIADA', 'MODIFIED', 'FILLED', 'EXIT', etc
        @param mensaje: descripción legible del evento
        @param data: dict con contexto técnico (roi, rsi_d, stop_final, etc)
        @return: True si se registró exitosamente
        """
        conn = self._conectar(tabla="insert.order_trader")
        cursor = None
        try:
            import json
            from datetime import datetime

            event = {
                "ts": datetime.now().isoformat(),
                "tag": tag,
                "msg": mensaje,
                "data": data or {}
            }
            event_json = json.dumps(event)

            cursor = conn.cursor()
            # Verificar si ya existe json_audit_log
            cursor.execute(
                "SELECT json_audit_log FROM order_trader WHERE clientOrderId=%s",
                (order_id,)
            )
            result = cursor.fetchone()

            if result and result[0]:  # Si ya tiene eventos
                cursor.execute(
                    """UPDATE order_trader
                       SET json_audit_log=JSON_ARRAY_APPEND(json_audit_log, '$.events', %s)
                       WHERE clientOrderId=%s""",
                    (event_json, order_id)
                )
            else:  # Primer evento
                audit_log = json.dumps({"events": [event]})
                cursor.execute(
                    """UPDATE order_trader
                       SET json_audit_log=%s
                       WHERE clientOrderId=%s""",
                    (audit_log, order_id)
                )

            conn.commit()
            return cursor.rowcount > 0
        except (Exception, connect.Error) as error:
            print(f"[Mysql::append_order_audit_log]: {error}")
            return False
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def select_order_trader(self, account=None, vehiculo=None, symbol=None, conid=None):
        """
        @param account: id de cuenta inversionista
        @param vehículo: tipo de inversión
        @param conid: activo a consultar
        @param symbol: activo a consultar
        """
        conn = self._conectar(tabla="select.order_trader")
        cursor = conn.cursor()
        qry, sql, ix = " ", list(), list()
        try:

            if account == "all":
                desde = datetime.now() - timedelta(days=7)
                qry = """SELECT * FROM order_trader WHERE date(stampPlace) >= '%s'
                         ORDER BY stampPlace DESC;"""
                cursor.execute(qry % (desde.date()))
                sql = cursor.fetchall()

            elif not is_none(symbol):
                qry = """SELECT * FROM order_trader WHERE account= '%s' AND vehiculo = '%s' AND symbol = '%s';"""
                cursor.execute(qry % (account, vehiculo, symbol))
                sql = cursor.fetchall()

            elif not is_none(conid):
                qry = """SELECT * FROM order_trader WHERE account= '%s' AND vehiculo = '%s' AND conid = '%s';"""
                cursor.execute(qry % (account, vehiculo, conid))
                sql = cursor.fetchall()

            ix = [columna[0] for columna in cursor.description]
            return sql, ix
        except conn.ProgrammingError as error:
            print("[Mysql:: select_order_trader({})]: {}".format(vehiculo, error))

    def select_order_trader_today(self, account: str, vehiculo: str, symbol: str = None) -> tuple:
        """Retorna órdenes de hoy (cualquier status) + órdenes activas de días anteriores (ej: STOPs de preservation).

        `symbol` acota a un símbolo — lo usa el panel de TradingView, que muestra las órdenes del activo
        que se está mirando. Sin filtro devuelve el vehículo completo, como siempre.
        """
        conn = self._conectar(tabla="select.order_trader")
        cursor = None
        try:
            cursor = conn.cursor()
            filtro_symbol = " AND symbol = %s" if symbol else ""
            params = (account, vehiculo) + ((symbol,) if symbol else ())
            cursor.execute(
                "SELECT * FROM order_trader "
                "WHERE account = %s AND vehiculo = %s "
                "AND (DATE(stampPlace) = CURDATE() "
                "     OR status IN ('New','NEW','Submitted','PreSubmitted','PendingSubmit','PARTIALLY_FILLED')) "
                f"{filtro_symbol} ORDER BY stampPlace DESC",
                params,
            )
            rows = cursor.fetchall()
            ix = [col[0] for col in cursor.description]
            return rows, ix
        except (Exception, connect.Error) as error:
            print(f"[Mysql::select_order_trader_today]: {error}")
            return [], []
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def get_order_trader_id(self, account: str, client_order_id: str):
        """Devuelve el `id` de la fila de order_trader de esa orden, o None si no esta.

        Es el puente de symbol_decision_history.order_trader_id: une la decision del agente con
        la orden que produjo. MIN(id) porque la fila que escribe el envio es la primera.
        """
        if not client_order_id:
            return None
        conn = self._conectar(tabla="select.order_trader")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT MIN(id) FROM order_trader WHERE clientOrderId = %s AND account = %s",
                (str(client_order_id), account),
            )
            row = cursor.fetchone()
            return row[0] if row else None
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::get_order_trader_id]: {error}")
            return None
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def select_pending_orders(self, account: str, vehiculo: str, symbol: str = None) -> tuple:
        """Retorna todas las órdenes pendientes (sin importar fecha) para account/vehiculo.

        `symbol` acota a un símbolo — lo usa el gate de qty comprometida, que necesita saber cuántas
        acciones de ESE símbolo ya están comprometidas en el broker antes de proponer una venta nueva.
        Sin filtro devuelve el vehículo completo, como siempre.

        Una fila con `sync_broker = 'SIN_CONFIRMAR'` entra sin importar su `status`: es una orden que
        se envió al broker y no devolvió id_order, así que puede estar viva y su `status` no significa
        nada todavía. Ante la duda cuenta como comprometida — el gate bloquea de más, nunca de menos.
        """
        _PENDING = ("New", "NEW", "Submitted", "PreSubmitted", "PendingSubmit", "PARTIALLY_FILLED")
        conn = self._conectar(tabla="select.order_trader")
        cursor = None
        try:
            cursor = conn.cursor()
            placeholders = ",".join(["%s"] * len(_PENDING))
            filtro_symbol = " AND symbol = %s" if symbol else ""
            params = (account, vehiculo, *_PENDING) + ((symbol,) if symbol else ())
            cursor.execute(
                f"SELECT * FROM order_trader WHERE account = %s AND vehiculo = %s "
                f"AND (status IN ({placeholders}) OR sync_broker = 'SIN_CONFIRMAR'){filtro_symbol} "
                f"ORDER BY stampPlace DESC",
                params,
            )
            rows = cursor.fetchall()
            ix = [col[0] for col in cursor.description]
            return rows, ix
        except (Exception, connect.Error) as error:
            print(f"[Mysql::select_pending_orders]: {error}")
            return [], []
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def resolve_unconfirmed_orders(self, client, account: str, vehiculo: str, horas_gracia: int = 1) -> tuple:
        """Resuelve contra el broker las filas `sync_broker = 'SIN_CONFIRMAR'`. Retorna (confirmadas, huerfanas).

        Una fila queda SIN_CONFIRMAR cuando Preservation manda el STOP y el broker no devuelve
        `order_id`: la orden puede estar viva y el sistema no tiene con que identificarla. Mientras
        siga asi el gate cruzado la cuenta como comprometida, asi que hay que resolverla o bloquea
        el simbolo para siempre.

        `client` es el cliente del vehiculo — solo se le pide `get_preservation_stops()`, que IB y
        Binance implementan con el mismo contrato. Antes el metodo consultaba IB en duro y ademas
        se lo llamaba solo desde la rama IB del agente, asi que una fila de Crypto no se resolvia
        nunca: ni siquiera llegaba a marcarse HUERFANA, el bloqueo era permanente.

        No se puede cruzar por `clientOrderId` — ese es justamente el dato que falta, y por eso
        `sync_orders_from_ib()` nunca la encuentra. Se cruza por simbolo y precio de disparo. El
        disparo sale de `json_detalle.resultado.stop_final`, que es el valor exacto que se envio:
        reconstruirlo desde `price` obligaba a conocer la holgura con que se armo esa fila, y
        `stop_limit_pct` ahora se afina por vehiculo desde `parameters.preservation`. Las filas
        viejas sin ese dato caen al calculo anterior.

        La tolerancia es relativa: un margen fijo de centavos no significa lo mismo en una accion
        de 700 que en una cripto de 0.0004.

        `horas_gracia` es el margen antes de dar una fila por huerfana. El broker publica la orden
        apenas la acepta, asi que no aparecer tras una hora significa que nunca entro **o** que ya
        se ejecuto. No se distinguen los dos casos sin consultar ejecuciones, y para el gate dan lo
        mismo: en ninguno quedan acciones comprometidas hacia adelante. Se loguea fuerte porque el
        segundo caso si importa para la auditoria.
        """
        conn = self._conectar(tabla="select.order_trader")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, symbol, price, quantity, stampPlace, json_detalle FROM order_trader "
                "WHERE account = %s AND vehiculo = %s AND sync_broker = 'SIN_CONFIRMAR'",
                (account, vehiculo),
            )
            pendientes = cursor.fetchall()
            if not pendientes:
                return 0, 0

            try:
                stops = client.get_preservation_stops() or []
            except Exception as e:
                _logger.error(f"[resolve_unconfirmed_orders] {vehiculo} get_preservation_stops: {e}")
                return 0, 0

            confirmadas = 0
            huerfanas = 0
            limite = datetime.now() - timedelta(hours=horas_gracia)
            for row_id, symbol, price, qty, stamp, detalle in pendientes:
                stop_esperado = 0.0
                try:
                    stop_esperado = float((json.loads(detalle or "{}").get("resultado") or {}).get("stop_final") or 0)
                except (ValueError, TypeError, AttributeError):
                    stop_esperado = 0.0
                if not stop_esperado:
                    stop_esperado = float(price or 0) / 0.99  # filas previas a stop_limit_pct
                tolerancia = max(abs(stop_esperado) * 0.005, 0.01)
                match = next(
                    (
                        s
                        for s in stops
                        if s.get("symbol") == symbol
                        and abs(float(s.get("stop_price") or 0) - stop_esperado) < tolerancia
                    ),
                    None,
                )
                if match:
                    cursor.execute(
                        "UPDATE order_trader SET id_order = %s, clientOrderId = %s, status = %s, "
                        "sync_broker = 'OK' WHERE id = %s",
                        (str(match.get("order_id")), str(match.get("order_id")), match.get("status"), row_id),
                    )
                    confirmadas += 1
                    _logger.warning(
                        f"[resolve_unconfirmed_orders] {vehiculo}/{symbol}: confirmada contra el broker -> "
                        f"order_id={match.get('order_id')} status={match.get('status')}"
                    )
                elif stamp and stamp < limite:
                    cursor.execute(
                        "UPDATE order_trader SET sync_broker = 'HUERFANA' WHERE id = %s", (row_id,)
                    )
                    huerfanas += 1
                    _logger.error(
                        f"[resolve_unconfirmed_orders] {vehiculo}/{symbol}: {qty} @ stop {stop_esperado:g} no "
                        f"aparece en el broker tras {horas_gracia}h -> HUERFANA. Nunca entro o ya se ejecuto; "
                        "deja de contar como comprometida. Revisar contra las ejecuciones del dia"
                    )
            conn.commit()
            return confirmadas, huerfanas
        except (Exception, connect.Error) as error:
            print(f"[Mysql::resolve_unconfirmed_orders]: {error}")
            return 0, 0
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def sync_orders_from_ib(self, ib_client, account: str) -> int:
        """Sincroniza order_trader con get_live_orders() de IB. Retorna registros actualizados."""
        _STATUS_MAP = {
            "Cancelled": "CANCELED",
            "Filled": "Filled",
            "Submitted": "Submitted",
            "PreSubmitted": "PreSubmitted",
            "Inactive": "Inactive",
            "New": "New",
        }
        try:
            orders = (ib_client.get_live_orders() or {}).get("orders", [])
        except Exception as e:
            _logger.error(f"[sync_orders_from_ib] get_live_orders: {e}")
            return 0
        updated = 0
        for o in orders:
            coid = str(o.get("orderId", ""))
            ib_status = o.get("status", "")
            if not coid or not ib_status:
                continue
            if self.update_order_trader_by_client_id(coid, account, _STATUS_MAP.get(ib_status, ib_status)):
                updated += 1
                # Registrar en symbol_decision_history si es FILLED
                if ib_status == "Filled":
                    try:
                        # Obtener símbolo y otros detalles de order_trader
                        conn = self._conectar(tabla="select.order_trader")
                        cursor = conn.cursor()
                        cursor.execute(
                            "SELECT symbol, intent FROM order_trader WHERE clientOrderId = %s AND account = %s",
                            (coid, account)
                        )
                        row = cursor.fetchone()
                        cursor.close()
                        conn.close()
                        if row:
                            symbol, intent = row[0], row[1]
                            # Solo registrar órdenes de agentes (PRESERV o GAINS)
                            # Órdenes manuales (intent=NULL) se ignoran — symbol_decision_history es audit de agentes
                            if intent == "PRESERV":
                                agente = "Preservation"
                            elif intent == "GAINS":
                                agente = "GainsCapture"
                            else:
                                # Sin intent específico = orden manual, no se registra
                                continue

                            self.insert_symbol_decision_history(
                                symbol=symbol,
                                agente=agente,
                                tag="FILLED",
                                mensaje=f"Orden {coid} completada",
                                json_contexto={"order_id": int(coid) if coid.isdigit() else coid},
                                order_trader_id=None
                            )
                            self.append_order_audit_log(
                                order_id=coid,
                                tag="FILLED",
                                mensaje=f"{agente}: orden {coid} completada en IB",
                                data={"symbol": symbol},
                            )
                    except Exception as _e:
                        _logger.debug(f"[sync_orders_from_ib] error registrando FILLED {coid}: {_e}")
        if updated:
            _logger.warning(f"sync_orders_from_ib: {updated} actualizadas account={account}")
        return updated

    def sync_orders_from_binance(self, b_client, account: str):
        """Sincroniza order_trader (Crypto) comparando contra órdenes abiertas en Binance.
        Órdenes que ya no están abiertas → consulta estado real y actualiza BD.

        Devuelve (actualizadas, ventas): ventas son las SELL que acaban de pasar a FILLED, para
        que el agente dispare el repago de deuda. Aca solo se detectan — la capa de datos no
        ejecuta logica de negocio."""
        _STATUS_MAP = {
            "FILLED": "Filled",
            "CANCELED": "CANCELED",
            "EXPIRED": "CANCELED",
            "NEW": "Submitted",
            "PARTIALLY_FILLED": "Submitted",
        }
        try:
            open_orders = b_client.Myget_open_orders() or []
            open_ids = {str(o.get("orderId", "")) for o in open_orders}
        except Exception as e:
            _logger.error(f"[sync_orders_from_binance] get_open_orders: {e}")
            return 0, []

        rows, ix = self.select_pending_orders(account, "Crypto")
        pending = [dict(zip(ix, r)) for r in rows]
        updated = 0
        ventas = []
        for r in pending:
            binance_order_id = str(r.get("id_order") or "")
            coid = str(r.get("clientOrderId") or "")
            if not binance_order_id or binance_order_id in open_ids:
                continue
            try:
                detail = b_client.get_order_status(symbol=r["symbol"], order_id=int(binance_order_id))
                if not detail:
                    continue
                bn_status = _STATUS_MAP.get(detail.get("status", ""), detail.get("status", ""))
                if self.update_order_trader_by_client_id(coid, account, bn_status):
                    updated += 1
                    # Registrar en symbol_decision_history si es FILLED
                    if detail.get("status") == "FILLED":
                        if detail.get("side") == "SELL":
                            # cummulativeQuoteQty = los USDT que entraron por la venta. Se acota a
                            # fills recientes: una orden vieja que recien se sincroniza no debe
                            # gatillar un repago tardio con precios que ya no son los de esa venta
                            if (time.time() * 1000 - float(detail.get("updateTime") or 0)) < 86400000:
                                ventas.append(
                                    {
                                        "symbol": r["symbol"],
                                        "importe": float(detail.get("cummulativeQuoteQty") or 0),
                                    }
                                )
                        try:
                            symbol = r.get("symbol")
                            intent = r.get("intent", "")
                            # Solo registrar órdenes de agentes (PRESERV o GAINS)
                            # Órdenes manuales sin intent se ignoran
                            if intent == "PRESERV":
                                agente = "Preservation"
                            elif intent == "GAINS":
                                agente = "GainsCapture"
                            else:
                                # Sin intent específico = orden manual, no se registra en audit de agentes
                                continue

                            self.insert_symbol_decision_history(
                                symbol=symbol,
                                agente=agente,
                                tag="FILLED",
                                mensaje=f"Orden {coid} completada en Binance",
                                json_contexto={"order_id": int(coid) if coid.isdigit() else coid},
                                order_trader_id=None
                            )
                            self.append_order_audit_log(
                                order_id=coid,
                                tag="FILLED",
                                mensaje=f"{agente}: orden {coid} completada en Binance",
                                data={"symbol": symbol},
                            )
                        except Exception as _e2:
                            _logger.debug(f"[sync_orders_from_binance] error registrando FILLED {coid}: {_e2}")
            except Exception as e:
                _logger.warning(f"[sync_orders_from_binance] {r.get('symbol')}: {e}")
        if updated:
            _logger.warning(f"sync_orders_from_binance: {updated} actualizadas account={account}")
        return updated, ventas

    def cleanup_order_trader_eod(self, account: str) -> int:
        """Elimina órdenes obsoletas por plazo fijo (sin validación API).
        - Hoy: CANCELED, Inactive.
        - >1d: PendingSubmit.
        - >2d: PreSubmitted, PARTIALLY_FILLED.
        - >7d: todo excepto Filled (last resort)."""
        conn = self._conectar(tabla="insert.order_trader")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM order_trader WHERE account = %s AND DATE(stampPlace) < CURDATE() "
                "AND status IN ('CANCELED', 'Inactive')",
                (account,),
            )
            d1 = cursor.rowcount
            cursor.execute(
                "DELETE FROM order_trader WHERE account = %s AND DATE(stampPlace) < CURDATE() "
                "AND status IN ('PendingSubmit', 'CANCELED', 'Inactive')",
                (account,),
            )
            d2 = cursor.rowcount
            cursor.execute(
                "DELETE FROM order_trader WHERE account = %s "
                "AND DATE(stampPlace) <= DATE_SUB(CURDATE(), INTERVAL 2 DAY) "
                "AND status IN ('PreSubmitted', 'PARTIALLY_FILLED') "
                "AND orderType NOT LIKE 'STP%%' AND orderType NOT LIKE 'STOP%%'",
                (account,),
            )
            d3 = cursor.rowcount
            cursor.execute(
                "DELETE FROM order_trader WHERE account = %s "
                "AND DATE(stampPlace) <= DATE_SUB(CURDATE(), INTERVAL 7 DAY) "
                "AND status NOT IN ('Filled', 'FILLED') "
                "AND orderType NOT LIKE 'STP%%' AND orderType NOT LIKE 'STOP%%'",
                (account,),
            )
            d4 = cursor.rowcount
            conn.commit()
            return d1 + d2 + d3 + d4
        except (Exception, connect.Error) as error:
            print(f"[Mysql::cleanup_order_trader_eod]: {error}")
            return 0
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def get_stale_pending_orders(self, account: str, vehiculo: str, days_min: int = 2, days_max: int = 7) -> list:
        """Retorna órdenes NEW/Submitted entre days_min y days_max días, con id_order válido."""
        conn = self._conectar(tabla="select.order_trader")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, symbol, status, id_order, clientOrderId "
                "FROM order_trader "
                "WHERE account = %s AND vehiculo = %s "
                "AND status IN ('NEW', 'New', 'Submitted') "
                "AND DATE(stampPlace) <= DATE_SUB(CURDATE(), INTERVAL %s DAY) "
                "AND DATE(stampPlace) > DATE_SUB(CURDATE(), INTERVAL %s DAY) "
                "AND id_order IS NOT NULL AND id_order != '' "
                "AND orderType NOT LIKE 'STP%%' AND orderType NOT LIKE 'STOP%%'",
                (account, vehiculo, days_min, days_max),
            )
            cols = [d[0] for d in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            print(f"[Mysql::get_stale_pending_orders]: {error}")
            return []
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def delete_order_trader_by_id(self, record_id: int, account: str) -> bool:
        """Elimina un registro de order_trader por su id (PK)."""
        conn = self._conectar(tabla="insert.order_trader")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM order_trader WHERE id = %s AND account = %s", (record_id, account))
            conn.commit()
            return cursor.rowcount > 0
        except (Exception, connect.Error) as error:
            print(f"[Mysql::delete_order_trader_by_id]: {error}")
            return False
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def validate_stale_crypto_orders(self, account: str, b_client, days_min: int = 2, days_max: int = 7) -> int:
        """Valida con Binance órdenes NEW/Submitted de days_min-days_max días.
        Actualiza status o elimina registros huérfanos según respuesta de la API."""
        _STATUS_MAP = {"FILLED": "Filled", "CANCELED": "CANCELED", "EXPIRED": "CANCELED"}
        candidates = self.get_stale_pending_orders(account, "Crypto", days_min, days_max)
        if not candidates:
            return 0
        try:
            open_ids = {str(o.get("orderId", "")) for o in (b_client.Myget_open_orders() or [])}
        except Exception as e:
            _logger.error(f"[validate_stale_crypto_orders] get_open_orders: {e}")
            return 0
        resolved = 0
        for row in candidates:
            order_id = str(row.get("id_order", ""))
            if order_id in open_ids:
                continue
            try:
                detail = b_client.get_order_status(symbol=row["symbol"], order_id=int(order_id))
                bn_raw = (detail or {}).get("status", "")
                new_status = _STATUS_MAP.get(bn_raw)
                if bn_raw == "NEW":
                    continue  # activa en Binance → no tocar
                if new_status:
                    coid = str(row.get("clientOrderId") or "")
                    if coid and self.update_order_trader_by_client_id(coid, account, new_status):
                        resolved += 1
                else:
                    if self.delete_order_trader_by_id(row["id"], account):
                        resolved += 1
            except Exception as e:
                err = str(e)
                if "-2011" in err or "Unknown order" in err:
                    if self.delete_order_trader_by_id(row["id"], account):
                        resolved += 1
                        _logger.warning(
                            f"[validate_stale_crypto_orders] {row['symbol']} id={order_id} no existe en Binance → eliminado"
                        )
                else:
                    _logger.warning(f"[validate_stale_crypto_orders] {row['symbol']}: {e}")
        if resolved:
            _logger.warning(f"validate_stale_crypto_orders: {resolved} resueltas account={account}")
        return resolved

    def validate_stale_stock_orders(self, account: str, ib_client, days_min: int = 2, days_max: int = 7) -> int:
        """Valida con IB órdenes Submitted de days_min-days_max días.
        Las no encontradas en live orders se eliminan (registros huérfanos)."""
        candidates = self.get_stale_pending_orders(account, "Stock", days_min, days_max)
        if not candidates:
            return 0
        try:
            orders = (ib_client.get_live_orders() or {}).get("orders", [])
            live_coids = {str(o.get("orderId", "")) for o in orders}
        except Exception as e:
            _logger.error(f"[validate_stale_stock_orders] get_live_orders: {e}")
            return 0
        resolved = 0
        for row in candidates:
            coid = str(row.get("clientOrderId") or "")
            if coid and coid in live_coids:
                continue
            if self.delete_order_trader_by_id(row["id"], account):
                resolved += 1
                _logger.warning(
                    f"[validate_stale_stock_orders] {row['symbol']} coid={coid} no está en IB live → eliminado"
                )
        if resolved:
            _logger.warning(f"validate_stale_stock_orders: {resolved} eliminadas account={account}")
        return resolved

    def insert_preservation_order(
        self,
        account: str,
        vehiculo: str,
        symbol: str,
        conid: str,
        order_id: str,
        stop_price: float,
        qty: float,
        json_detalle: str,
        cancelar_previas: bool = True,
    ) -> bool:
        """Enriquece la fila ya insertada por place_OrderStock con el detalle de la decisión.
        Cancela registros previos activos del mismo símbolo (excluyendo el order_id actual).

        `cancelar_previas=False` solo guarda el detalle. Lo pasa GainsCapture: su venta LMT no
        reemplaza al STOP de Preservation, que sigue vivo en el broker — marcarlo cancelado aca
        lo esconde del gate de qty comprometida.
        """
        if not order_id or str(order_id) in ("None", "null", ""):
            _logger.error(
                f"[Mysql::insert_preservation_order({symbol})]: order_id inválido ({order_id!r}) — "
                "se omite actualización para no cancelar registros activos por error"
            )
            return False
        _ACTIVE = ("New", "NEW", "Submitted", "PreSubmitted", "PendingSubmit")
        conn = self._conectar(tabla="insert.order_trader")
        cursor = None
        try:
            cursor = conn.cursor()
            placeholders = ",".join(["%s"] * len(_ACTIVE))
            if cancelar_previas:
                cursor.execute(
                    f"UPDATE order_trader SET status='Cancelled' "
                    f"WHERE account=%s AND vehiculo=%s AND symbol=%s "
                    f"AND (intent='PRESERV' OR (orderType='STP LMT' AND side='SELL' AND intent IS NULL)) "
                    f"AND status IN ({placeholders}) "
                    f"AND (clientOrderId != %s OR clientOrderId IS NULL)",
                    (account, vehiculo, symbol, *_ACTIVE, str(order_id)),
                )
            cursor.execute(
                "UPDATE order_trader SET json_detalle=%s "
                "WHERE clientOrderId=%s AND account=%s",
                (json_detalle, str(order_id), account),
            )
            conn.commit()
            return True
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::insert_preservation_order({symbol})]: {error}")
            return False
        finally:
            if cursor:
                cursor.close()
            conn.close()
