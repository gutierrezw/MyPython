from Modulos_Mysql import BDsystem
from Modulos_python import pd, yf, datetime, math, time, timedelta, hashlib, json, connect, traceback, logging
from Modulos_Utilitarios import is_none
from Mysql_Inversion import PlanInversion


_logger = logging.getLogger("Mysql")


class RepositorioOportunidadesBuySell(PlanInversion):  # -------------------------------------------------------------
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

    def _next_sec(self, cursor, account, idivisa, symbol) -> int:
        """
        Siguiente sec de la serie (cuenta, divisa, simbolo).
        MAX(sec)+1 sin filtrar activa: sec numera la serie completa, no la ronda abierta.
        """
        cursor.execute(
            "SELECT COALESCE(MAX(sec),0)+1 FROM booktrading WHERE cuenta=%s AND divisa=%s AND simbolo=%s",
            (account, idivisa, symbol),
        )
        row = cursor.fetchone()
        return int(row[0]) if row else 1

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

    # return: lista de registros seleccionados
    def select_booktrading(
        self,
        accion="last",
        account="B0000001",
        idivisa="USD",
        idtrans=None,
        fecha=None,
        hasta=None,
        symbol=None,
        hash_id=None,
    ):
        """@param accion: tipo de consultar
        @param account: id cuenta de inversion
        @param idivisa: ticket a consultar en booktrading
        @param fecha: fecha de consults
        @param symbol: ticket a consultar en booktrading
        @param idtrans: Nro de transaction
        @param fecha: fecha de transaction
        @param hasta: fecha hasta de transaction
        @param hash_id: identificador unico
        @return: lista de registros seleccionados."""

        try:
            conn = self._conectar(tabla="select.booktrading")
            cursor = conn.cursor()
            xlist, sql = list(), None
            if accion == "inc_BTC":
                qry = """SELECT min(fecha_hora) FROM booktrading;"""
                cursor.execute(qry)
                sql = cursor.fetchone()

            # cálculo de precio medio solo se toma stock y basico de última operación suma(producto, comisiones)
            elif accion == "last":

                # ultima diaria para un determinado symbol
                if symbol is not None:
                    qry = """SELECT a.* FROM (SELECT sec, fechahora, stock, basico, gprealizadas, cantidad,
                                                    tarifacomision, idtrans, factor_cambio, preciocierre
                                            FROM booktrading WHERE cuenta = '%s' AND divisa = '%s'
                                                                AND simbolo = '%s' AND activa = 'Y'
                                                                AND delisted = 0) AS a
                            ORDER BY fechahora DESC, sec DESC;"""
                    cursor.execute(qry % (account, idivisa, symbol))
                    sql = cursor.fetchone()

                # ultima diaria registrada
                if symbol is None:
                    qry = """SELECT a.* FROM (SELECT sec, fechahora, stock, basico, gprealizadas, cantidad,
                                                    tarifacomision, idtrans FROM booktrading
                                            WHERE cuenta = '%s' AND divisa = '%s' AND activa = 'Y'
                                            AND delisted = 0) AS a
                            ORDER BY fechahora DESC, sec DESC;"""
                    cursor.execute(qry % (account, idivisa))
                    sql = cursor.fetchone()

            elif accion == "low":
                qry = """SELECT a.* FROM (SELECT * FROM booktrading  WHERE cuenta = '%s'  
                                                                    AND divisa = '%s' AND simbolo = '%s') AS a 
                                                                    ORDER BY fechahora ASC, sec ASC;"""
                cursor.execute(qry % (account, idivisa, symbol))
                sql = cursor.fetchone()

            elif accion == "valida":
                qry = """SELECT * FROM booktrading as x WHERE cuenta = '%s'  AND divisa = '%s' AND simbolo = '%s' 
                                                        AND idtrans = '%s';"""

                cursor.execute(qry % (account, idivisa, symbol, idtrans))
                sql = cursor.fetchone()

            elif accion == "select":
                qry = """SELECT a.* FROM (SELECT DATE(fechahora), basico, stock, gprealizadas, sec FROM booktrading
                                        WHERE cuenta = '%s'  AND divisa = '%s'
                                            AND simbolo = '%s' AND activa = 'Y'
                                            AND delisted = 0) AS a
                                            ORDER BY DATE(fechahora) ASC, sec ASC;"""

                cursor.execute(qry % (account, idivisa, symbol))
                sql = cursor.fetchall()

            elif accion == "fecha":
                istamp = pd.to_datetime(fecha)
                estamp = istamp + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)
                qry = """SELECT a.* FROM (SELECT DATE(fechahora), basico, stock  FROM booktrading  
                                        WHERE cuenta = '%s'  AND divisa = '%s' AND simbolo = '%s' AND codigo = 'O'
                                            AND fechahora >= '%s' AND fechahora <= '%s') AS a
                                        ORDER BY  DATE(fechahora) ASC;"""
                cursor.execute(qry % (account, idivisa, symbol, istamp, estamp))
                sql = cursor.fetchall()

            elif accion == "desde_hasta":
                qry = """SELECT * FROM booktrading 
                        WHERE cuenta = '%s'  AND divisa = '%s' AND codigo in ('C', 'O')
                            AND Date(fechahora) >= '%s' AND Date(fechahora) <= '%s' 
                        ORDER BY simbolo, fechahora ASC, sec ASC;"""
                cursor.execute(qry % (account, idivisa, fecha, hasta))
                sql = cursor.fetchall()

            elif accion == "Trade":
                istamp = pd.to_datetime(fecha)
                qry = """SELECT * FROM booktrading  WHERE cuenta = '%s' AND divisa = '%s' 
                                                    AND simbolo ='%s' AND fechahora = '%s' AND idtrans = '%s';"""
                cursor.execute(qry % (account, idivisa, symbol, istamp, idtrans))
                sql = cursor.fetchall()

            elif accion == "timestamp":
                qry = """SELECT max(a.fechahora) as fechahora FROM
                                (SELECT fechahora FROM booktrading
                                WHERE cuenta = '%s' AND divisa = '%s' AND activa = 'Y'
                                AND delisted = 0) AS a;"""

                cursor.execute(qry % (account, idivisa))
                sql = cursor.fetchone()

            elif accion == "select*":
                qry = """SELECT a.* FROM (SELECT * FROM booktrading WHERE cuenta = '%s'  AND divisa = '%s'
                                                                    AND simbolo = '%s' AND activa = 'Y'
                                                                    AND delisted = 0) AS a
                                                                    ORDER BY preciotrans ASC, fechahora ASC, sec ASC;"""

                cursor.execute(qry % (account, idivisa, symbol))
                sql = cursor.fetchall()

            # para obtener tasa de cambio mas reciente
            elif accion == "tasa_cambio":
                qry = """SELECT a.* FROM (SELECT * FROM booktrading WHERE cuenta = '%s'  AND divisa = '%s'
                                                                    AND simbolo = '%s' AND activa = 'Y'
                                                                    AND delisted = 0) AS a
                                                                    ORDER BY fechahora DESC, sec DESC;"""

                cursor.execute(qry % (account, idivisa, symbol))
                sql = cursor.fetchall()

            elif accion == "cuenta":
                qry = """SELECT a.* FROM (SELECT * FROM booktrading WHERE cuenta = '%s'  AND divisa = '%s') AS a
                                        ORDER BY fechahora ASC, sec ASC;"""

                cursor.execute(qry % (account, idivisa))
                sql = cursor.fetchall()

            elif accion == "hoy":
                qry = """SELECT cuenta, simbolo, codigo, cantidad, basico, gprealizadas, fechahora, idtrans
                         FROM booktrading
                         WHERE DATE(fechahora) = CURDATE()
                         ORDER BY cuenta, fechahora DESC;"""
                cursor.execute(qry)
                sql = cursor.fetchall()

            elif accion == "performa":
                qry = """SELECT a.* FROM (SELECT DATE(fechahora), basico, stock, gprealizadas, codigo, comisiones
                                        FROM booktrading  WHERE cuenta = '%s'  AND divisa = '%s' 
                                                            AND simbolo = '%s') AS a 
                        ORDER BY DATE(fechahora) ASC;"""

                cursor.execute(qry % (account, idivisa, symbol))
                sql = cursor.fetchall()

            # opción para reconstruir performa de la cartera — sin filtro divisa para incluir CAD, etc.
            elif accion == "cartera":
                qry = """SELECT * FROM booktrading
                        WHERE cuenta = '%s' AND codigo in ('C', 'O')
                        ORDER BY simbolo, fechahora ASC;"""

                cursor.execute(qry % (account,))
                sql = cursor.fetchall()

            # opción para obtener maxima ganancia en Trade de venta
            elif accion == "ganancias":
                qry = """SELECT a.* FROM (SELECT * FROM booktrading
                                        WHERE cuenta = '%s' AND divisa = '%s' AND activa = 'Y'
                                            AND codigo = 'O'  AND simbolo = '%s'
                                            AND delisted = 0) AS a
                        ORDER BY preciotrans ASC, fechahora DESC, sec DESC;"""

                cursor.execute(qry % (account, idivisa, symbol))
                sql = cursor.fetchall()

            # opción para obtener ganancia en BOTTrade de venta
            elif accion == "bottrader":
                qry = """SELECT a.* FROM (SELECT * FROM booktrading
                                        WHERE cuenta = '%s' AND divisa = '%s' AND activa = 'Y'
                                            AND codigo = 'O'  AND simbolo = '%s'
                                            AND delisted = 0) AS a
                        ORDER BY fechahora DESC, sec DESC;"""

                cursor.execute(qry % (account, idivisa, symbol))
                sql = cursor.fetchall()

            # opción para obtener última fecha de operaciones para el cálculo de la diaria
            elif accion == "diaria":
                qrq = """SELECT cuenta, simbolo,  max(fechahora) fechahora FROM bdinv.booktrading 
                        WHERE cuenta = '%s' GROUP by cuenta, simbolo  
                                            ORDER by fechahora ASC;"""
                cursor.execute(qrq % account)
                ix = [columna[0] for columna in cursor.description]
                sqx = cursor.fetchall()

                if sqx:
                    desde = sqx[0][ix.index("fechahora")]
                    qry = """SELECT * FROM bdinv.booktrading  
                            WHERE cuenta = '%s' AND fechahora >= '%s' ORDER by simbolo, fechahora ASC;"""

                    cursor.execute(qry % (account, desde))
                    sql = cursor.fetchall()

            elif accion == "diaria_app":
                hasta = datetime.now() - timedelta(days=1)
                desde = datetime.now() - timedelta(days=10)
                f_hasta = hasta.strftime("%Y-%m-%d")
                hasta_mes = hasta.month
                hasta_año = hasta.year

                qrq = f"""
                        SELECT X.cuenta, X.simbolo,  X.fechahora, sum(cantidad) as cantidad
                        FROM
                        (SELECT a.* from (SELECT cuenta, simbolo,  max(fechahora) fechahora, sum(cantidad) cantidad
                                        FROM bdinv.booktrading  WHERE cuenta = '{account}' and date(fechahora) <= '{f_hasta}'
                                        GROUP by cuenta, simbolo) as a
                        UNION
                        SELECT a.* from (SELECT cuenta, simbolo,  fechahora, sum(cantidad) cantidad
                                        FROM bdinv.booktrading  WHERE cuenta = '{account}' and date(fechahora) <= '{f_hasta}'
                                                                  and month(fechahora) = {hasta_mes} and year(fechahora) = {hasta_año}
                                        GROUP by cuenta, simbolo, fechahora) as a) as X
                        GROUP by X.cuenta, X.simbolo, X.fechahora
                        ORDER by simbolo, fechahora ASC;
                      """
                cursor.execute(qrq)
                ix = [columna[0] for columna in cursor.description]
                sqx = cursor.fetchall()

                # construye query con todos los activos para obtener el last record
                if sqx:

                    inicio_qry, qry = (
                        True,
                        """SELECT * FROM bdinv.booktrading WHERE cuenta = '%s'""",
                    )
                    vivos = set()

                    for i, row in enumerate(sqx):

                        # condicion que deja pasar las posiciones liquidadas más recientes (10 días atrás)
                        if (row[ix.index("cantidad")] > 0.0001) or (
                            row[ix.index("cantidad")] <= 0 and row[ix.index("fechahora")].date() > desde.date()
                        ):

                            vivos.add(row[ix.index("simbolo")])
                            fecha_dia = row[ix.index("fechahora")].strftime("%Y-%m-%d")
                            if inicio_qry:
                                concatena = """ AND ((simbolo, DATE(fechahora)) = ('%s', '%s')""" % (
                                    row[ix.index("simbolo")],
                                    fecha_dia,
                                )
                                inicio_qry = False
                            else:
                                concatena = """ OR (simbolo, DATE(fechahora)) = ('%s', '%s')""" % (
                                    row[ix.index("simbolo")],
                                    fecha_dia,
                                )
                            qry += concatena

                    # el simbolo arranca en el movimiento vigente en su ultima fila de la diaria, con
                    # todos los posteriores. Sin esto una compra del dia D lo arrancaba en D y el dia
                    # D-1, aun sin escribir (yfinance cierra en D+2), quedaba como hueco interior que
                    # nada rellena: la diaria escribe solo fechas posteriores a la ultima fila
                    # (FMC y CRNT el 2026-11-23). Un simbolo sin diaria no cambia
                    cursor.execute(
                        """SELECT b.simbolo, DATE(b.fechahora)
                           FROM bdinv.booktrading b
                           JOIN (SELECT symbol, MAX(Date) AS ultima FROM bdinv.diaria_performance
                                 WHERE account = %s GROUP BY symbol) d ON d.symbol = b.simbolo
                           WHERE b.cuenta = %s AND DATE(b.fechahora) <= %s
                             AND b.fechahora >= (SELECT MAX(v.fechahora) FROM bdinv.booktrading v
                                                 WHERE v.cuenta = b.cuenta AND v.simbolo = b.simbolo
                                                   AND DATE(v.fechahora) <= d.ultima)""",
                        (account, account, f_hasta),
                    )
                    for simbolo, fecha in cursor.fetchall():
                        if simbolo in vivos:
                            qry += """ OR (simbolo, DATE(fechahora)) = ('%s', '%s')""" % (simbolo, fecha)

                    qry += ") ORDER by simbolo, fechahora ASC;" ""
                    cursor.execute(qry % account)
                    sql = cursor.fetchall()

            # cosulta por hash_id
            elif accion == "hash":
                qry = "SELECT * FROM booktrading WHERE hash_id = '%s';"
                cursor.execute(qry % hash_id)
                sql = cursor.fetchone()

            xlis, columnas = list(), [columna[0] for columna in cursor.description]
            if sql:
                if accion in ("last", "low", "valida", "timestamp", "id", "Trade"):
                    xlis.append(dict(zip(columnas, sql)))
                else:
                    xlis = sql

            cursor.close()
            return xlis, columnas
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: select_booktrading()]: {}".format(error))

    def get_hash_booktrading(self, accion=None, values=None, symbol=None):
        """
        Genera un hash único para una operación en booktrading.
        Usa campos clave para asegurar unicidad.
        """
        # Puedes ajustar los campos según tu modelo de unicidad
        idtran = values.get("idtrans", "")
        idtran = str(idtran) if isinstance(idtran, int) else idtran

        campos = [
            values.get("cuenta", ""),
            values.get("divisa", ""),
            symbol,
            idtran,
            str(values.get("fechahora", "")),
            str(values.get("cantidad", "")),
            str(values.get("preciotrans", "")),
        ]
        hash_str = "_".join(campos)
        hashId = hashlib.md5(hash_str.encode()).hexdigest()

        if accion is None:
            return hashId

        # valida hashId en booktrading
        last, ix = self.select_booktrading(accion="hash", hash_id=hashId)
        return False if len(last) == 0 else True

    def insert_bottraderBook(self, values=None, symbol="SPX", object="bottrader"):
        """
        Inserta operación BotTrader en booktrading.
        Calcula basico (precio promedio), ganancias realizadas y stock acumulado.
        @param values: dict con datos de la operación (cuenta, divisa, cantidad, preciotrans, etc.)
        @param symbol: símbolo del activo
        @param object: tipo de consulta para select_booktrading ('bottrader')
        """

        def _last_bottrader():
            """Obtiene último registro activo de compra para calcular basico"""
            qry = """SELECT a.* FROM (
                        SELECT sec, fechahora, stock, basico, gprealizadas, cantidad,
                               tarifacomision, idtrans, factor_cambio
                        FROM booktrading
                        WHERE cuenta = %s AND divisa = %s AND simbolo = %s AND activa = 'Y'
                     ) AS a ORDER BY fechahora DESC, sec DESC;"""
            cursor.execute(qry, (account, idivisa, symbol))
            sql = cursor.fetchone()
            columnas = [col[0] for col in cursor.description]
            return [dict(zip(columnas, sql))] if sql else [], columnas

        def _update_indicador_activa(idcuenta, divisa, ticket, id_trans, activa, sell, update):
            """Actualiza indicador activa y sell en booktrading"""
            try:
                u_conn = self._conectar(tabla="update.booktrading")
                u_cursor = u_conn.cursor()
                upd = """UPDATE booktrading SET activa = %s, sell = %s, updateStamp = %s
                         WHERE cuenta = %s AND divisa = %s AND simbolo = %s AND idtrans = %s;"""
                u_cursor.execute(upd, (activa, sell, update, idcuenta, divisa, ticket, id_trans))
                u_conn.commit()
            except (Exception, connect.Error) as e:
                self.logger.error(f"_update_indicador_activa(): {e}")

        def _get_importe_sell(c_sell, update):
            """Calcula importe de lotes vendidos y marca como inactivos"""
            try:
                book, iy = self.select_booktrading(accion=object, account=account, idivisa=idivisa, symbol=symbol)
                ebook = enumerate(book)
                eof_book, read = next(ebook, (None, None))

                value, x_stock, ya_sell = 0.0, 0.0, 0.0
                while (eof_book is not None) and (x_stock + c_sell < 0):
                    a_sell = read[iy.index("sell")]
                    cant = read[iy.index("cantidad")] - a_sell
                    prec = read[iy.index("preciotrans")]

                    if (cant + ya_sell + c_sell) <= 0:
                        ya_sell += cant
                        a_sell += cant
                        activa = "N"
                        value += cant * prec
                    elif (cant + ya_sell + c_sell) > 0:
                        cant = abs(ya_sell + c_sell)
                        a_sell += cant
                        activa = "Y"
                        value += cant * prec

                    x_stock += cant
                    _update_indicador_activa(
                        read[iy.index("cuenta")],
                        read[iy.index("divisa")],
                        symbol,
                        read[iy.index("idtrans")],
                        activa,
                        a_sell,
                        update,
                    )

                    if x_stock + c_sell >= 0.0:
                        break
                    eof_book, read = next(ebook, (None, None))
                return value
            except (Exception, connect.Error) as e:
                self.logger.error(f"_get_importe_sell(): {e}")
                return 0.0

        def _update_codigo_sell(id_trader, update):
            """Marca como inactivas las ventas anteriores"""
            try:
                book, iy = self.select_booktrading(accion="select*", account=account, idivisa=idivisa, symbol=symbol)
                for _, read in enumerate(book):
                    if read[iy.index("codigo")] == "C" and read[iy.index("idtrans")] != id_trader:
                        _update_indicador_activa(
                            read[iy.index("cuenta")],
                            read[iy.index("divisa")],
                            symbol,
                            read[iy.index("idtrans")],
                            "N",
                            read[iy.index("cantidad")],
                            update,
                        )
            except (Exception, connect.Error) as e:
                self.logger.error(f"_update_codigo_sell(): {e}")

        try:
            conn = self._conectar(tabla="insert.booktrading")
            cursor = conn.cursor()

            account = values["cuenta"]
            idivisa = values["divisa"]
            idtrans = values["idtrans"]

            # Validar duplicado
            if self.get_hash_booktrading(accion="valida", values=values, symbol=symbol):
                return

            hashId = self.get_hash_booktrading(values=values, symbol=symbol)

            # Último registro para calcular basico y stock acumulado
            nw_producto, ustock, costo_avg = 0.0, 0.0, 0.0
            usec = self._next_sec(cursor, account, idivisa, symbol)
            utrading, _ = _last_bottrader()
            if utrading:
                last = utrading[0]
                costo_avg = last["basico"]
                ustock = last["stock"]

            stock = ustock + values["cantidad"]
            position = 0.0

            # Compra (cantidad > 0)
            if values["cantidad"] > 0:
                basico = (values["producto"] + values["tarifacomision"]) / values["cantidad"]
                gpreal = 0.0
                codigo = "O"
                activa = "Y"
                mtmgp = 0.0

            # Venta (cantidad < 0)
            elif values["cantidad"] < 0:
                basico = costo_avg
                codigo = "C"
                activa = "Y"
                importe = _get_importe_sell(values["cantidad"], values["fechahora"])
                gpreal = values["producto"] - (importe + values["tarifacomision"])
                mtmgp = gpreal / abs(values["cantidad"])
                _update_codigo_sell(idtrans, values["fechahora"])
            else:
                return

            # Completar registro
            values.update(
                {
                    "split": 1,
                    "activa": activa,
                    "stock": stock,
                    "mtmgp": mtmgp,
                    "basico": basico,
                    "codigo": codigo,
                    "gprealizadas": gpreal,
                    "updateStamp": datetime.now(),
                    "hash_id": hashId,
                    "sec": usec,
                }
            )

            # Insert
            columns = list(values.keys()) + ["simbolo"]
            placeholders = ",".join(["%s"] * len(columns))
            qry = f"INSERT INTO booktrading ({','.join(columns)}) VALUES ({placeholders});"
            cursor.execute(qry, tuple(list(values.values()) + [symbol]))
            conn.commit()
            last_id = cursor.lastrowid
            cursor.close()

            # Recalcula stock real desde BD para corregir desfase cuando se insertan
            # múltiples transacciones del mismo símbolo en la misma fecha/hora
            fix_cur = conn.cursor()
            fix_cur.execute(
                """
                UPDATE booktrading b
                JOIN (
                    SELECT SUM(t.cantidad) AS stock_real
                    FROM booktrading t
                    WHERE t.cuenta = %s AND t.simbolo = %s
                      AND (t.fechahora < %s OR (t.fechahora = %s AND t.sec <= %s))
                ) calc ON 1=1
                SET b.stock = calc.stock_real
                WHERE b.id = %s
                """,
                (account, symbol, values["fechahora"], values["fechahora"], values["sec"], last_id),
            )
            conn.commit()
            fix_cur.close()

            # Actualizar costo promedio en otros_activos
            time.sleep(0.4)
            self.update_otros_activos(
                account=account,
                values={"avgcost": basico, "fecupdate": values["fechahora"]},
                symbol=symbol,
            )
        except (Exception, connect.Error) as error:
            self.logger.error(f"insert_bottraderBook({symbol}): {error}")
            traceback.print_exc()

    # inserta operaciones buy-sell en booktrading
    def insert_booktrading(self, values=None, symbol="SPX"):

        # return: Mantiene indicador activa, en función de las sesiones de venta
        def update_indicador_activa(
            idcuenta=None,
            divisa=None,
            ticket=None,
            id_trans=None,
            activa=None,
            sell=None,
            update=None,
        ):
            try:
                u_conn = self._conectar(tabla="update.booktrading")
                u_cursor = u_conn.cursor()
                upd = """UPDATE booktrading SET activa = '%s', sell = '%s', updateStamp = '%s' 
                        WHERE cuenta = '%s' AND divisa = '%s' AND simbolo = '%s' and idtrans = '%s';"""

                u_cursor.execute(upd % (activa, sell, update, idcuenta, divisa, ticket, id_trans))
                u_conn.commit()
                if u_cursor.rowcount == 0:
                    # El lote queda abierto y la cadena baja igual: el descuadre solo aparece días después
                    self.logger.error(
                        f"update_indicador_activa(): {ticket} idtrans={id_trans} no actualizo ninguna fila — "
                        f"lote sin cerrar (activa={activa} sell={sell})"
                    )
            except (Exception, EncodingWarning, connect.Error) as e:
                self.logger.error(f"update_indicador_activa({ticket}): {e}")

        # aplica a las sell para obtener maxima's ganancias y marcas los códigos = 'O' como inactivo
        def maximiza_ganancias_corto_plazo(c_sell, update):
            try:
                book, iy = self.select_booktrading(accion="ganancias", account=account, idivisa=idivisa, symbol=symbol)
                ebook = enumerate(book)
                eof_book, read = next(ebook, (None, None))

                value, x_stock, ya_sell = 0.0, 0.0, 0.0
                while (eof_book is not None) and (x_stock + c_sell < 0):

                    a_sell = read[iy.index("sell")]
                    cant = read[iy.index("cantidad")] - a_sell
                    prec = read[iy.index("preciotrans")]

                    # recalcula la cantidad que es vendida para los casos que toma más de un lote
                    if (cant + ya_sell + c_sell) <= 0:
                        ya_sell += cant
                        a_sell += cant
                        activa = "N"

                        # se acumula el importe total del lote
                        value += cant * prec

                    elif (cant + ya_sell + c_sell) > 0:
                        cant = abs(ya_sell + c_sell)
                        a_sell += cant
                        activa = "Y"

                        # se acumula el importe parcial del lote, en función de la cantidad vendida del lote
                        value += cant * prec

                    x_stock += cant

                    update_indicador_activa(
                        idcuenta=read[iy.index("cuenta")],
                        divisa=read[iy.index("divisa")],
                        ticket=symbol,
                        id_trans=read[iy.index("idtrans")],
                        activa=activa,
                        sell=a_sell,
                        update=update,
                    )

                    if x_stock + c_sell >= 0.0:
                        break

                    eof_book, read = next(ebook, (None, None))
                return value
            except (Exception, EncodingWarning, connect.Error) as e:
                print("[Mysql:: maximiza_ganancias_corto_plazo()]: {}".format(e))

        # Objetivo es dejar solo como activa la venta más reciente
        def update_codigo_sell(id_trader=None, update=None):
            # MUERTA A PROPOSITO — no corregir el typo de la tercera condicion (idtrans == "Y" donde el
            # gemelo _update_codigo_sell de insert_bottraderBook dice activa). Nunca se cumple: idtrans es
            # char(25) y arriba ya se compara != id_trader. Despertarla marcaria activa='N' + sell negativo
            # en 245 ventas historicas sin beneficio. Cerrar la fila anterior solo tiene sentido en el camino
            # especulativo, donde una venta cierra la especulacion previa; aca rompe select_booktrading(
            # accion="last"), que filtra activa='Y' para dar el stock de la cadena. Medido 2026-09-20:
            # 0 discrepancias sobre 93 simbolos con la fila mas reciente inactiva.
            try:
                book, iy = self.select_booktrading(accion="select*", account=account, idivisa=idivisa, symbol=symbol)
                ebook = enumerate(book)

                eof_book, read = next(ebook, (None, None))
                while eof_book is not None:

                    if (
                        (read[iy.index("codigo")] == "C")
                        and (read[iy.index("idtrans")] != id_trader)
                        and (read[iy.index("idtrans")] == "Y")
                    ):

                        update_indicador_activa(
                            idcuenta=read[iy.index("cuenta")],
                            divisa=read[iy.index("divisa")],
                            ticket=symbol,
                            id_trans=read[iy.index("idtrans")],
                            activa="N",
                            sell=read[iy.index("cantidad")],
                            update=update,
                        )

                    eof_book, read = next(ebook, (None, None))
            except (Exception, EncodingWarning, connect.Error) as e:
                print("[Mysql:: update_codigo_sell()]: {}".format(e))

        try:
            if len(symbol) > 100:
                print(f"[Mysql:: insert_booktrading()]: símbolo demasiado largo ({len(symbol)} chars) → {symbol[:60]}…")
                return

            conn = self._conectar(tabla="insert.booktrading")
            cursor = conn.cursor()
            valuesins = []
            stock, basico, gpreal = 0.0, 0.0, 0.0
            mtmgp, codigo, qry = 0.0, "", ""

            account = values["cuenta"]
            idivisa = values["divisa"]
            idtrans = values["idtrans"]
            categoria = values["categoria"]

            # crea hashID y valida su existencia
            found_hash = self.get_hash_booktrading(accion="valida", values=values, symbol=symbol)
            if found_hash:
                return

            # el chequeo por hash no frena los duplicados reales: FIRY entro dos veces con el execID
            # 00010193.680a8fca.01.01 -secs 34 y 35, 97 contra 96 del broker- y las dos filas traen el
            # MISMO hash_id 91ca7cc397feb1216ccf070a3028c8d4; igual ADAUSDT con el tradeId 488521576
            # (ids 970 y 984). Con el hash repetido en BD, el camino que las inserto no lo valido o no
            # paso por aca -sin determinar-. Y donde si pasa, el hash es inestable: incluye fechahora,
            # cantidad y preciotrans, asi que el mismo trade reenviado con la hora corrida genera otro
            # hash -174 de 188 trades de Binance el 10-10-. El idtrans si identifica la ejecucion, pero
            # solo donde el broker lo garantiza unico: ARS y VES reusan el numero de 20 digitos del banco
            # -15 y 1 grupos repetidos con fecha, cantidad y precio distintos- y ahi el chequeo descartaria
            # movimientos reales. Va con symbol porque el tradeId de Binance se numera por par: los
            # correlativos 1..21 de las cargas manuales viejas se repiten entre ADA, DOT, VET y ZIL. Se
            # loguea porque llegar aca significa que el hash no lo reconocio: el trade cambio de fecha,
            # cantidad o precio, o el hash de la fila vieja nunca se valido.
            if categoria in ("Stock", "ETF", "Crypto"):
                if self.exists_bt_trade_by_idtrans(account, idtrans, symbol=symbol):
                    self.logger.warning(
                        f"[insert_booktrading] DUPLICADO por idtrans — {symbol}: idtrans={idtrans} "
                        f"ya existe en {account}, no se inserta"
                    )
                    return

            # procede con insert del trader
            hashId = self.get_hash_booktrading(values=values, symbol=symbol)

            # ubica último trader del symbol para obtener basico
            nw_producto, ubasico, ustock = 0.0, 0.0, 0.0

            usec = self._next_sec(cursor, account, idivisa, symbol)
            utrading, ix = self.select_booktrading(accion="last", account=account, idivisa=idivisa, symbol=symbol)
            retroactivo = False
            if utrading:
                nw_producto = utrading[0]["basico"] * utrading[0]["stock"]
                ubasico = utrading[0]["basico"]
                ustock = utrading[0]["stock"]
                # insert retroactivo: la fila que se toma como "anterior" es en realidad posterior, asi que el
                # stock nace de sumar cantidad sobre un acumulado del futuro y la serie entera queda torcida.
                # Caso POLUSDT: la carga masiva de Binance del 22/08 inserto un movimiento del 18/02 cuya
                # "ultima fila" era de agosto, y la cadena quedo en -9 contra una suma real de +0.5999.
                # Se detecta aca -donde la ultima fila ya esta a mano- y se repara recalculando la serie
                # despues del commit. Arreglarlo en los scripts de carga masiva no alcanza: hoy son tres
                # (run_binance_trades, run_binance_import, run_c2c_backfill) y el cuarto que aparezca vuelve
                # a ensuciar el dato. recalculate_stock_chain existia desde el arreglo de ENB pero no lo
                # llamaba ningun camino vivo.
                try:
                    retroactivo = values["fechahora"] < utrading[0]["fechahora"]
                except TypeError:
                    pass

            stock = ustock + values["cantidad"]

            # Rechazar venta que generaría posición en corto para stocks/ETFs
            if stock < -0.001 and values["cantidad"] < 0 and values.get("categoria") in ("Stock", "ETF"):
                # Si el broker ejecutó la venta, rechazarla deja booktrading sin el trade: el hueco no se ve
                # hasta que el reconcile contra IB lo encuentra. Va a ERROR para que quede en el log rotativo.
                self.logger.error(
                    f"[insert_booktrading] SHORT RECHAZADO — {symbol}: "
                    f"stock_actual={ustock:.4f}  venta={values['cantidad']:.4f}  "
                    f"resultado={stock:.4f}. No se permite vender más de lo que se tiene."
                )
                return

            # cuando es compra en largo
            if values["cantidad"] > 0:

                # obtener basico y recalcular el nuevo producto de utrading entre el nuevo stock
                # stock puede ser 0 (cierre de corto) o incluso positivo después de un corto — evitar /0
                if abs(stock) > 0.0001:
                    basico = (values["preciotrans"] * values["cantidad"] + values["tarifacomision"] + nw_producto) / stock
                else:
                    basico = 0.0
                gpreal = 0.0
                codigo = "O"
                mtmgp = 0.00
                values.update({"activa": "Y"})

            # cuando es venta en corto
            elif values["cantidad"] < 0:
                codigo = "C"

                # rutina para marcar como iactiva='N'
                importe = maximiza_ganancias_corto_plazo(values["cantidad"], values["fechahora"])

                # el costo de los lotes consumidos sale de `importe`: copiar el promedio previo lo deja
                # congelado y el error se acumula, porque la proxima compra arranca de nw_producto.
                # Revierte el divisor del 10-10, que era `position` -la del broker- para que avgcost por la
                # posicion reconstruyera costobase. El numerador `position * costo_avg` es `costobase *
                # factor_cambio`, o sea el total del broker, mientras `importe` lo calcula el libro
                # consumiendo sus lotes mas baratos: se le descontaba a un total ajeno un costo de otra
                # serie y el resto no cerraba contra la suma de los lotes abiertos. Medido en FIRY el
                # 29-10: arrancaba de 1500,77 (IB) con el libro en 1557,04, y una venta de 45 unidades
                # subio el basico a 18,7038 — por encima del lote vivo mas caro. Hoy el libro descuenta
                # del libro: numerador, divisor e `importe` de la misma fuente.
                resto = ustock + values["cantidad"]
                basico = (nw_producto - importe) / resto if resto > 0 else ubasico

                gpreal = values["producto"] - (importe + values["tarifacomision"])
                mtmgp = gpreal / abs(values["cantidad"])

                # coloca inactiva todas las sell anteriores y en caso de ser la última actuliza sellc
                update_codigo_sell(id_trader=idtrans, update=values["fechahora"])

            # complementa para actualizar información de la operación
            values.update({"split": 1})
            values.update({"activa": "Y"})
            values.update({"stock": stock})
            values.update({"mtmgp": mtmgp})
            values.update({"basico": basico})
            values.update({"codigo": codigo})
            values.update({"gprealizadas": gpreal})

            values.update({"updateStamp": datetime.now()})
            values.update({"hash_id": hashId})
            values.update({"sec": usec})

            # prepara Query Insert
            qry = "INSERT INTO booktrading ("
            for keys, vals in values.items():
                qry += keys + ", "
                valuesins.append(vals)

            valuesins.append(symbol)
            qry += "simbolo) VALUES ({});".format(",".join("%s" for _ in range(len(valuesins))))
            cursor.execute(qry, tuple(valuesins))
            conn.commit()
            cursor.close()

            sellado = False
            if retroactivo:
                filas = self.recalculate_stock_chain(account, symbol, idivisa)
                # el costo medio tambien queda torcido: las filas posteriores lo calcularon contra la
                # cadena vieja y es el de la ultima el que se sella en otros_activos.avgcost
                fcosto, basico_final = self.recalculate_cost_chain(account, symbol, idivisa)
                if fcosto:
                    basico = basico_final
                    sellado = True
                self.logger.warning(
                    f"insert_booktrading({symbol}): movimiento {values['fechahora']} anterior a la ultima fila "
                    f"— cadena recalculada, {filas} filas de stock y {fcosto} de costo (basico={basico:.6f})"
                )

            time.sleep(0.4)
            # update basico "otros_activos" e indicador "activa", cuando sea una venta (cantidad <0)
            # el recalculo retroactivo ya sello otros_activos con la fecha de la ultima fila de la cadena;
            # repetirlo aca la retrocederia a la del movimiento insertado, que es justamente una vieja
            if not sellado:
                cvalues = {}
                cvalues.update({"avgcost": basico})
                cvalues.update({"fecupdate": values["fechahora"]})
                self.update_otros_activos(account=account, values=cvalues, symbol=symbol)
        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: insert_booktrading()]: {error}")

    def update_preciotrans_fci(self, account, idivisa, symbol, idtrans, preciotrans, cantidad, producto):
        """
        Actualiza precio y cuotapartes de una operación FCI ajustada retroactivamente por el banco.
        Importe ARS fijo → precio ajustado implica cantidad distinta.
        Recalcula stock acumulado del símbolo ya que cantidad cambia.
        """
        try:
            conn = self._conectar(tabla="update.booktrading")
            cursor = conn.cursor()

            cursor.execute(
                """UPDATE booktrading
                   SET preciotrans = %s, preciocierre = %s, cantidad = %s, producto = %s, updateStamp = %s
                   WHERE cuenta = %s AND divisa = %s AND simbolo = %s AND idtrans = %s;""",
                (preciotrans, preciotrans, cantidad, producto, datetime.now(), account, idivisa, symbol, idtrans),
            )
            conn.commit()

            # Recalcula stock corrido para todos los registros del símbolo
            cursor.execute(
                """UPDATE booktrading b
                   JOIN (
                       SELECT id,
                              SUM(cantidad) OVER (
                                  PARTITION BY cuenta, simbolo, divisa
                                  ORDER BY fechahora, sec
                              ) AS stock_real
                       FROM booktrading
                       WHERE cuenta = %s AND simbolo = %s AND divisa = %s
                   ) calc ON b.id = calc.id
                   SET b.stock = calc.stock_real
                   WHERE b.cuenta = %s AND b.simbolo = %s AND b.divisa = %s;""",
                (account, symbol, idivisa, account, symbol, idivisa),
            )
            conn.commit()
            cursor.close()
            conn.close()
        except (Exception, EncodingWarning, connect.Error) as error:
            print(f"[Mysql:: update_preciotrans_fci()]: {error}")

    def select_botcrypto_performance(self, account, dias=90):
        """
        Retorna rendimiento diario del BotCrypto desde booktrading (últimos N días).
        Solo registros de venta (codigo='C') que son los que tienen gprealizadas != 0.
        Returns: (rows, columnas)
        """
        try:
            conn = self._conectar(tabla="select.botcrypto.performance")
            cursor = conn.cursor()
            qry = """
                SELECT
                    DATE(fechahora)                                             AS fecha,
                    simbolo,
                    SUM(gprealizadas)                                           AS pnl_dia,
                    COUNT(*)                                                    AS trades,
                    SUM(CASE WHEN gprealizadas > 0 THEN 1 ELSE 0 END)          AS wins,
                    SUM(CASE WHEN gprealizadas <= 0 THEN 1 ELSE 0 END)         AS losses,
                    SUM(tarifacomision)                                         AS comisiones,
                    MAX(gprealizadas)                                           AS mejor_trade,
                    MIN(gprealizadas)                                           AS peor_trade
                FROM booktrading
                WHERE cuenta = %s
                  AND divisa = 'USD'
                  AND codigo = 'C'
                  AND DATE(fechahora) >= DATE_SUB(CURDATE(), INTERVAL %s DAY)
                GROUP BY DATE(fechahora), simbolo
                ORDER BY fecha ASC, simbolo ASC;
            """
            cursor.execute(qry, (account, dias))
            rows = cursor.fetchall()
            columnas = [col[0] for col in cursor.description]
            cursor.close()
            return rows or [], columnas
        except Exception as e:
            self.logger.error(f"select_botcrypto_performance({account}): {e}")
            return [], []

    def min_fec_booktrading(self, list_asset=None, account=None, idivisa=None):
        """
        @param list_asset: lista de símbolos
        @param account: idcuenta
        @param idivisa: divisa
        @return: de booktrading fecha minima para los símbolos de la cuenta."""
        try:
            inicio, ifecha = {}, datetime.now()
            for ticket in list_asset:
                utrading, ix = self.select_booktrading(accion="low", account=account, idivisa=idivisa, symbol=ticket)
                if utrading:
                    if ifecha > utrading[0]["fechahora"]:
                        ifecha = utrading[0]["fechahora"]

                inicio.update({"asset": ticket, "ifecha": ifecha})
            return inicio
        except (Exception, EncodingWarning, connect.Error):
            return {}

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

    def sync_splits(self, account="<cuenta_ib>"):
        """Detecta splits via yfinance para posiciones abiertas (stock>0), registra en bdinv.split
        solo splits ocurridos después de la primera compra del símbolo, y aplica pendientes.
        Returns dict {nuevos, aplicados, residuos}."""
        nuevos, aplicados, residuos = 0, 0, 0
        try:
            conn = self._conectar(tabla="sync_splits.symbols")
            cursor = conn.cursor()
            cursor.execute(
                """SELECT b.simbolo, MIN(b.fechahora) AS primera_compra
                   FROM booktrading b
                   JOIN (
                       SELECT cuenta, simbolo, MAX(sec) AS max_sec
                       FROM booktrading WHERE cuenta=%s AND delisted=0 GROUP BY cuenta, simbolo
                   ) m ON b.cuenta=m.cuenta AND b.simbolo=m.simbolo AND b.sec=m.max_sec
                   WHERE b.stock > 0
                   GROUP BY b.simbolo""",
                (account,),
            )
            positions = {r[0]: r[1] for r in cursor.fetchall()}
            cursor.close()
            conn.close()
        except (Exception, connect.Error) as e:
            _logger.error(f"sync_splits(): {e}")
            return {"nuevos": 0, "aplicados": 0, "residuos": 0}

        for symbol, primera_compra in positions.items():
            try:
                splits = yf.Ticker(symbol).splits
                if splits.empty:
                    continue
                ts = pd.Timestamp(primera_compra)
                if splits.index.tz is not None and ts.tzinfo is None:
                    ts = ts.tz_localize(splits.index.tz)
                relevantes = splits[splits.index >= ts]
                for split_date, ratio in relevantes.items():
                    if ratio <= 0 or ratio == 1.0:
                        continue
                    self.insert_split(
                        symbol=symbol,
                        values={"date": split_date, "split": float(ratio), "preciocantidad": "A", "aplicado": "N"},
                    )
                    nuevos += 1
            except Exception as e:
                _logger.error(f"sync_splits detect {symbol}: {e}")

        try:
            pending, ix = self.select_split(symbol="all")
        except Exception as e:
            _logger.error(f"sync_splits select_split(): {e}")
            return {"nuevos": nuevos, "aplicados": 0, "residuos": 0}

        for row in pending:
            rec = dict(zip(ix, row))
            symbol = rec["ticket"]
            split_date = rec["date"]
            ratio = float(rec["split"])
            pc = rec.get("preciocantidad") or "A"
            split_id = rec["id"]
            if ratio <= 0 or ratio == 1.0:
                continue
            try:
                conn = self._conectar(tabla="sync_splits.apply")
                cursor = conn.cursor()
                if pc in ("A", None):
                    cursor.execute(
                        """UPDATE booktrading
                           SET cantidad=cantidad*%s, stock=stock*%s,
                               basico=basico/%s, preciotrans=preciotrans/%s, preciocierre=preciocierre/%s,
                               split=split*%s
                           WHERE cuenta=%s AND simbolo=%s AND fechahora<%s""",
                        (ratio, ratio, ratio, ratio, ratio, ratio, account, symbol, split_date),
                    )
                elif pc == "C":
                    cursor.execute(
                        """UPDATE booktrading
                           SET cantidad=cantidad*%s, stock=stock*%s, split=split*%s
                           WHERE cuenta=%s AND simbolo=%s AND fechahora<%s""",
                        (ratio, ratio, ratio, account, symbol, split_date),
                    )
                elif pc == "P":
                    cursor.execute(
                        """UPDATE booktrading
                           SET basico=basico/%s, preciotrans=preciotrans/%s, preciocierre=preciocierre/%s,
                               split=split*%s
                           WHERE cuenta=%s AND simbolo=%s AND fechahora<%s""",
                        (ratio, ratio, ratio, ratio, account, symbol, split_date),
                    )
                aplicados += cursor.rowcount
                cursor.execute("UPDATE split SET aplicado='Y' WHERE id=%s", (split_id,))
                conn.commit()
                cursor.close()
                conn.close()
            except (Exception, connect.Error) as e:
                _logger.error(f"sync_splits apply {symbol} {split_date}: {e}")

        try:
            conn = self._conectar(tabla="sync_splits.residuos")
            cursor = conn.cursor()
            cursor.execute(
                """UPDATE booktrading b
                   JOIN (
                       SELECT cuenta, simbolo, MAX(sec) AS max_sec
                       FROM booktrading WHERE cuenta=%s GROUP BY cuenta, simbolo
                   ) m ON b.cuenta=m.cuenta AND b.simbolo=m.simbolo AND b.sec=m.max_sec
                   SET b.stock=0
                   WHERE ABS(b.stock) < 0.01 AND b.stock != 0""",
                (account,),
            )
            residuos = cursor.rowcount
            conn.commit()
            cursor.close()
            conn.close()
        except (Exception, connect.Error) as e:
            _logger.error(f"sync_splits residuos: {e}")

        return {"nuevos": nuevos, "aplicados": aplicados, "residuos": residuos}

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

    def recalculate_stock_chain(self, account: str, symbol: str, divisa: str) -> int:
        """
        Recalcula el campo stock de TODOS los registros del símbolo usando
        SUM(cantidad) acumulada ordenada por (fechahora, sec).
        Retorna la cantidad de filas actualizadas.
        """
        conn = self._conectar(tabla="update.booktrading.recalc")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                """UPDATE booktrading b
                   JOIN (
                       SELECT id,
                              SUM(cantidad) OVER (
                                  PARTITION BY cuenta, simbolo, divisa
                                  ORDER BY fechahora, sec
                              ) AS stock_real
                       FROM booktrading
                       WHERE cuenta = %s AND simbolo = %s AND divisa = %s
                   ) calc ON b.id = calc.id
                   SET b.stock = calc.stock_real
                   WHERE b.cuenta = %s AND b.simbolo = %s AND b.divisa = %s""",
                (account, symbol, divisa, account, symbol, divisa),
            )
            conn.commit()
            return cursor.rowcount
        except (Exception, connect.Error) as e:
            self.logger.error(f"recalculate_stock_chain(): {e}")
            return 0
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def recalculate_cost_chain(self, account: str, symbol: str, divisa: str) -> tuple:
        """
        Recalcula el campo basico (costo medio) de TODOS los registros del simbolo, en orden
        (fechahora, sec). Retorna (filas_actualizadas, basico_final).

        `recalculate_stock_chain` solo reescribe `stock`, asi que una insercion retroactiva dejaba el
        costo medio de las filas posteriores calculado contra la cadena vieja — y es ese costo el que
        `insert_booktrading` sella en `otros_activos.avgcost`, la fuente del costo base del panel de
        Crypto. Este metodo cierra ese tramo.

        El replay acumula costo total, no promedia promedios:
          - compra: costo_total += preciotrans * cantidad + tarifacomision
          - venta:  costo_total -= importe

        `importe` es el costo de los lotes que la venta consumio, y no se recalcula: se despeja de
        `gprealizadas`, que la fila ya trae escrito desde el dia de la venta
        (`gpreal = producto - (importe + tarifacomision)`). Recalcularlo seria peor — el reparto lo
        decide `maximiza_ganancias_corto_plazo` por ROI contra los lotes vivos **de ese momento**, y
        esos lotes hoy estan marcados; el dato guardado es el unico testigo del reparto real.
        Una venta sin `gprealizadas` cae al promedio movil, que es lo mejor disponible sin ese testigo.

        Mismo criterio que el camino en vivo desde el 2026-10-29: los dos dividen por el stock del libro
        y descuentan `importe`. Antes el vivo dividia el total del broker (`position * costo_avg`), asi
        que este replay y la cadena en vivo daban distinto para el mismo simbolo. Lo que ninguno de los
        dos ve son los hechos que el libro no registra — rewards de staking, airdrops —, que entran a la
        posicion sin costo y bajan el promedio real por debajo del reconstruido.

        Cierra sellando `otros_activos.avgcost` con el costo final: es de ahi que el panel de Crypto lee
        el costo base, asi que reescribir solo el libro deja la cadena corregida y la pantalla con el
        valor viejo. La fecha es la de la ultima fila de la cadena — la posicion que ese costo describe —,
        no la del momento del recalculo.
        """
        conn = self._conectar(tabla="update.booktrading.recalc_cost")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT id, cantidad, preciotrans, producto, tarifacomision, gprealizadas, fechahora
                   FROM booktrading
                   WHERE cuenta = %s AND simbolo = %s AND divisa = %s
                   ORDER BY fechahora, sec""",
                (account, symbol, divisa),
            )
            filas = cursor.fetchall()

            costo_total, stock, basico, updates = 0.0, 0.0, 0.0, []
            ultima_fecha = None
            for fid, cantidad, precio, producto, comision, gpreal, fechahora in filas:
                cantidad = float(cantidad or 0)
                comision = float(comision or 0)
                if cantidad > 0:
                    costo_total += float(precio or 0) * cantidad + comision
                elif cantidad < 0:
                    if gpreal is None:
                        importe = basico * abs(cantidad)
                    else:
                        importe = float(producto or 0) - comision - float(gpreal)
                    costo_total -= importe

                stock += cantidad
                basico = costo_total / stock if stock > 0.0001 else 0.0
                if stock <= 0.0001:
                    costo_total = 0.0
                ultima_fecha = fechahora
                updates.append((basico, datetime.now(), fid))

            if not updates:
                return 0, 0.0

            cursor.executemany(
                "UPDATE booktrading SET basico = %s, updateStamp = %s WHERE id = %s", updates
            )
            conn.commit()
            filas_bt = cursor.rowcount
            cursor.close()
            cursor = None
            self.update_otros_activos(
                account=account, values={"avgcost": basico, "fecupdate": ultima_fecha}, symbol=symbol
            )
            return filas_bt, basico
        except (Exception, connect.Error) as e:
            self.logger.error(f"recalculate_cost_chain(): {e}")
            return 0, 0.0
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def recalculate_lots_chain(self, account: str, symbol: str, divisa: str, dry_run: bool = False) -> tuple:
        """
        Re-imputa `sell` y `activa` de TODOS los lotes del simbolo reproduciendo el reparto de las ventas
        en orden (fechahora, sec). Retorna (filas_a_corregir, lotes_vivos, sin_imputar).

        `dry_run=True` simula y no escribe: devuelve lo mismo que la corrida real, asi que el que llama
        puede medir contra el broker antes de tocar la cadena. Es el modo que usa `reconcile_lotes`.
        Las filas que ya tienen el `sell` y el `activa` correctos no entran en el UPDATE — el conteo que
        se devuelve es el de las que cambian, no el de los lotes del simbolo.

        El reparto solo corre dentro de `insert_booktrading` cuando entra una venta, asi que una cadena
        escrita antes de que ese camino existiera —o una venta que no lo atraveso— deja lotes marcados
        vivos que ya se consumieron. `recalculate_stock_chain` reescribe `stock` y
        `recalculate_cost_chain` reescribe `basico`; ninguno toca la imputacion. Caso testigo SNDL: el
        neto de la cadena da 410,0 exacto contra IB, pero el `sell` repartido sumaba 320 contra 330,2
        vendidas — 10,2 unidades vendidas sin imputar, y 70,2 marcadas vivas en el tramo 2020-2021, donde
        de siete ventas solo una fila quedo cerrada.

        Mismo criterio que el camino en vivo: consume el lote de menor `preciotrans` primero, con el
        desempate `fechahora DESC, sec DESC` del `SELECT` que lee `maximiza_ganancias_corto_plazo`. El
        recorrido cronologico es lo que mantiene valido el reparto — una venta solo puede consumir lotes
        que existian ese dia —, y por eso no alcanza con ordenar la cadena por precio de una sola vez.

        Una venta que no alcanza a imputarse deja remanente en `sin_imputar` y se loguea a ERROR: es el
        sintoma de una compra que el libro no registra, y silenciarla reparte de menos sin que se note.
        El umbral es el cero tecnico (0,0001), no el cero exacto: en Stock los restos de 1e-6 son
        redondeo de split y perseguirlos cerraria lotes vivos legitimos.
        """
        conn = self._conectar(tabla="update.booktrading.recalc_lots")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT id, sec, fechahora, codigo, cantidad, preciotrans, COALESCE(sell, 0), activa
                   FROM booktrading
                   WHERE cuenta = %s AND simbolo = %s AND divisa = %s AND delisted = 0
                   ORDER BY fechahora, sec""",
                (account, symbol, divisa),
            )
            filas = cursor.fetchall()

            lotes, sin_imputar = [], 0.0
            for fid, sec, fechahora, codigo, cantidad, precio, sell_bd, activa_bd in filas:
                cantidad = float(cantidad or 0)
                if cantidad > 0:
                    if codigo == "O":
                        lotes.append({"id": fid, "sec": sec, "fecha": fechahora, "sell": 0.0,
                                      "precio": float(precio or 0), "cantidad": cantidad,
                                      "sell_bd": float(sell_bd or 0), "activa_bd": activa_bd})
                    continue

                pendiente = abs(cantidad)
                for lote in sorted(lotes, key=lambda x: (x["precio"], -x["fecha"].timestamp(), -x["sec"])):
                    if pendiente <= 0.0001:
                        break
                    vivo = lote["cantidad"] - lote["sell"]
                    if vivo <= 0.0001:
                        continue
                    toma = vivo if vivo <= pendiente else pendiente
                    lote["sell"] += toma
                    pendiente -= toma

                if pendiente > 0.0001:
                    sin_imputar += pendiente
                    self.logger.error(
                        f"recalculate_lots_chain(): {symbol} venta sec={sec} sin lotes para "
                        f"{pendiente:.6f} unidades"
                    )

            if not lotes:
                return 0, 0.0, sin_imputar

            update = datetime.now()
            updates = []
            for x in lotes:
                activa = "N" if (x["cantidad"] - x["sell"]) <= 0.0001 else "Y"
                if abs(x["sell"] - x["sell_bd"]) <= 0.000001 and activa == x["activa_bd"]:
                    continue
                updates.append((activa, x["sell"], update, x["id"]))

            vivos = sum(x["cantidad"] - x["sell"] for x in lotes)
            if updates and not dry_run:
                cursor.executemany(
                    "UPDATE booktrading SET activa = %s, sell = %s, updateStamp = %s WHERE id = %s", updates
                )
                conn.commit()
            return len(updates), vivos, sin_imputar
        except (Exception, connect.Error) as e:
            self.logger.error(f"recalculate_lots_chain(): {e}")
            return 0, 0.0, 0.0
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    def reconcile_lotes(self, account: str, aplicar: bool = True) -> list:
        """
        Reconcilia los lotes del libro contra la position del broker y corrige los que el recalculo cierra.
        Retorna una fila por desfase: {simbolo, divisa, divisas, lotes_book, ib_position, delta, filas,
        vivos, delta_post, sin_imputar, corregido, motivo}.

        El criterio para escribir es el propio detector: se aplica solo si re-imputar la cadena deja el
        desfase por debajo del umbral de `check_lotes_vs_position()` y no quedan unidades sin imputar. Un
        desfase que el recalculo no cierra no es de imputacion sino de datos —una compra o una venta que
        el libro no registra— y ahi reescribir `sell` reparte de menos sin dejar rastro: se reporta y no
        se toca. Por eso el metodo no define umbral propio: el que decide corregir es el mismo que detecta.

        `aplicar=False` deja todo en DRY-RUN con la traza del antes/despues y sin escribir — el UPDATE
        mueve la imputacion de la que cuelga el costo medio de los lotes vivos.
        """
        resultado = []
        for dif in self.check_lotes_vs_position(account=account):
            fila = dict(dif, filas=0, vivos=None, delta_post=None, sin_imputar=0.0, corregido=False, motivo="")
            if dif["divisas"] > 1:
                fila["motivo"] = f"el simbolo tiene lotes en {dif['divisas']} divisas"
                resultado.append(fila)
                continue

            filas, vivos, sin_imputar = self.recalculate_lots_chain(
                account=account, symbol=dif["simbolo"], divisa=dif["divisa"], dry_run=True
            )
            delta_post = round(vivos - dif["ib_position"], 6)
            fila.update(filas=filas, vivos=vivos, delta_post=delta_post, sin_imputar=sin_imputar)

            if sin_imputar > 0.0001:
                fila["motivo"] = f"{sin_imputar:.6f} unidades vendidas sin lote de origen"
            elif abs(delta_post) >= self._TOL_LOTES:
                fila["motivo"] = f"el recalculo deja delta {delta_post:+.6f}"
            elif not filas:
                fila["motivo"] = "la imputacion ya es la correcta"
            elif not aplicar:
                fila["motivo"] = "DRY-RUN"
            else:
                filas, _, _ = self.recalculate_lots_chain(
                    account=account, symbol=dif["simbolo"], divisa=dif["divisa"]
                )
                fila.update(filas=filas, corregido=filas > 0)
            resultado.append(fila)
        return resultado

    def exists_bt_trade(self, account: str, symbol: str, divisa: str,
                        fechahora, cantidad: float, precio: float) -> bool:
        """True si existe un registro en booktrading que coincida en fecha/qty/precio."""
        conn = self._conectar(tabla="select.booktrading.exists")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT 1 FROM booktrading
                   WHERE cuenta = %s AND simbolo = %s AND divisa = %s
                     AND DATE(fechahora) = DATE(%s)
                     AND ABS(cantidad - %s) < 0.001
                     AND ABS(preciotrans - %s) < 0.001
                   LIMIT 1""",
                (account, symbol, divisa, fechahora, cantidad, precio),
            )
            return cursor.fetchone() is not None
        except (Exception, connect.Error) as e:
            self.logger.error(f"exists_bt_trade(): {e}")
            return False
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def exists_bt_trade_by_idtrans(self, account: str, idtrans: str, symbol: str = None) -> bool:
        """
        True si existe un registro en booktrading con ese idtrans (el execID de TWS).

        No filtra por símbolo ni por divisa a propósito: el execID ya identifica la ejecución, así que
        agregarlos no gana precisión y solo produce falsos negativos donde las dos fuentes difieren.
        Medido 2026-09-21 sobre los 7 CSV Flex: cuenta+idtrans cruza 971 filas, sumando simbolo baja a
        883 y sumando divisa a 877. Las 94 que se pierden son los renames (SKLZ 35, MPW 24, GOEV 15,
        NEP 9, SUP 4) y VRLA, que cotiza en EUR y booktrading guarda en USD — justo los casos que
        ensucian el reconcile.

        `symbol` es para Binance, donde el tradeId se numera **por par** y no es unico en la cuenta: sin
        el filtro el tradeId de un par puede chocar con el de otro y descartar un trade real. El execID
        de IB es global y va sin symbol.
        """
        conn = self._conectar(tabla="select.booktrading.exists_idtrans")
        cursor = None
        try:
            cursor = conn.cursor()
            qry = "SELECT 1 FROM booktrading WHERE cuenta = %s AND idtrans = %s"
            params = [account, idtrans]
            if symbol:
                qry += " AND simbolo = %s"
                params.append(symbol)
            cursor.execute(f"{qry} LIMIT 1", tuple(params))
            return cursor.fetchone() is not None
        except (Exception, connect.Error) as e:
            self.logger.error(f"exists_bt_trade_by_idtrans(): {e}")
            return False
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def get_bt_last_idtrans(self, account: str, symbol: str) -> int:
        """
        Mayor idtrans numerico en booktrading para esa cuenta y simbolo, o 0 si no hay ninguno.

        Es el punto de arranque de la paginacion de `sync_trades`: los tradeId de Binance son monotonos
        crecientes por par, asi que pedir desde el ultimo conocido no puede saltearse un trade nuevo,
        aunque la app haya estado apagada cuando se ejecuto.

        Filtra los no numericos a proposito: las filas viejas de ADA traen sufijos (`5x`, `488458471y`)
        de cargas manuales, y el execID de IB no es un entero. Un CAST sin filtro los lleva a 0 y
        devolveria un arranque falso.
        """
        conn = self._conectar(tabla="select.booktrading.last_idtrans")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT MAX(CAST(idtrans AS UNSIGNED)) FROM booktrading
                   WHERE cuenta = %s AND simbolo = %s AND idtrans REGEXP '^[0-9]+$'""",
                (account, symbol),
            )
            row = cursor.fetchone()
            return int(row[0]) if row and row[0] else 0
        except (Exception, connect.Error) as e:
            self.logger.error(f"get_bt_last_idtrans(): {e}")
            return 0
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def raw_insert_bt_trade(self, account: str, symbol: str, divisa: str,
                            fechahora, cantidad: float, precio: float,
                            commission: float, categoria: str = "Stock",
                            idtrans: str = None) -> bool:
        """
        Inserta un trade faltante en booktrading SIN calcular stock/basico.
        El campo stock queda en 0 — debe llamarse recalculate_stock_chain() después.
        idtrans: si se pasa (Flex format), se usa el TransactionID real de IB.
                 Si no, se genera un ID sintético basado en hash.
        """
        conn = self._conectar(tabla="insert.booktrading.raw")
        cursor = None
        try:
            cursor = conn.cursor()
            codigo = "O" if cantidad > 0 else "C"
            sec_next = self._next_sec(cursor, account, divisa, symbol)

            import hashlib as _hl
            import datetime as _dt
            if not idtrans:
                idtrans = _hl.md5(
                    f"IB_FLEX_{symbol}_{fechahora}_{cantidad}_{precio}".encode()
                ).hexdigest()[:24]
            cursor.execute(
                """INSERT INTO booktrading
                   (cuenta, simbolo, divisa, categoria, fechahora, cantidad,
                    preciotrans, preciocierre, tarifacomision, producto, codigo,
                    activa, stock, basico, gprealizadas, sec, split, idtrans, updateStamp)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'Y',0,%s,0,%s,1,%s,%s)""",
                (account, symbol, divisa, categoria, fechahora, cantidad,
                 precio, precio, commission, round(precio * abs(cantidad), 4),
                 codigo, precio, sec_next, str(idtrans), _dt.datetime.now()),
            )
            conn.commit()
            return True
        except (Exception, connect.Error) as e:
            self.logger.error(f"raw_insert_bt_trade(): {e}")
            return False
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def get_bt_delisted_symbols(self, account: str) -> set:
        """
        Símbolos cuyas filas en booktrading están TODAS marcadas delisted=1 para la cuenta.
        El reconcile los excluye: sus consultas filtran delisted = 0 y ib_flex_trades no tiene ese
        filtro, así que un símbolo dado de baja arroja un diff igual a todo lo operado, para siempre.
        """
        conn = self._conectar(tabla="select.booktrading.delisted")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT simbolo FROM booktrading
                   WHERE cuenta = %s
                   GROUP BY simbolo
                   HAVING MIN(delisted) = 1""",
                (account,),
            )
            return {row[0] for row in cursor.fetchall()}
        except (Exception, connect.Error) as e:
            self.logger.error(f"get_bt_delisted_symbols(): {e}")
            return set()
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def get_bt_stock_before(self, account: str, symbol: str, divisa: str, date: str):
        """Stock más reciente en booktrading estrictamente antes de la fecha dada (cualquier activa)."""
        conn = self._conectar(tabla="reconcile.bt_stock_before")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT stock FROM booktrading
                   WHERE cuenta = %s AND simbolo = %s AND divisa = %s
                     AND fechahora < %s AND delisted = 0
                   ORDER BY fechahora DESC, sec DESC
                   LIMIT 1""",
                (account, symbol, divisa, date),
            )
            row = cursor.fetchone()
            return float(row[0]) if row else None
        except (Exception, connect.Error) as e:
            self.logger.error(f"get_bt_stock_before(): {e}")
            return None
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def get_bt_latest_stock(self, account: str, symbol: str, divisa: str):
        """Retorna (id, stock) del último registro activo para el símbolo."""
        conn = self._conectar(tabla="reconcile.bt_latest_stock")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT id, stock FROM booktrading
                   WHERE cuenta = %s AND simbolo = %s AND divisa = %s
                     AND activa = 'Y' AND delisted = 0
                   ORDER BY fechahora DESC, sec DESC
                   LIMIT 1""",
                (account, symbol, divisa),
            )
            row = cursor.fetchone()
            return (int(row[0]), float(row[1])) if row else (None, None)
        except (Exception, connect.Error) as e:
            self.logger.error(f"get_bt_latest_stock(): {e}")
            return (None, None)
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def get_ib_trades(self, account_id: str, date_from: str, date_to: str = None) -> list:
        """
        Retorna trades de ib_flex_trades para el período dado.
        date_from / date_to : 'YYYY-MM-DD'
        Retorna lista de dicts con las columnas de la tabla.
        """
        conn = cursor = None
        try:
            conn = self._conectar(tabla="select.ib_flex_trades")
            cursor = conn.cursor()
            sql = """SELECT transaction_id, symbol, currency, trade_datetime,
                            trade_date, quantity, price, commission, buy_sell
                       FROM ib_flex_trades
                      WHERE account_id = %s AND trade_date >= %s"""
            params = [account_id, date_from]
            if date_to:
                sql += " AND trade_date <= %s"
                params.append(date_to)
            sql += " ORDER BY trade_datetime"
            cursor.execute(sql, params)
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as e:
            self.logger.error(f"get_ib_trades(): {e}")
            return []
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    def get_ib_trades_net(self, account_id: str, date_from: str, date_to: str = None) -> list:
        """
        Retorna neto de qty por symbol+currency en el período.
        Retorna lista de dicts: {symbol, currency, ib_net}
        """
        conn = cursor = None
        try:
            conn = self._conectar(tabla="select.ib_flex_trades.net")
            cursor = conn.cursor()
            sql = """SELECT symbol, currency, SUM(quantity) AS ib_net
                       FROM ib_flex_trades
                      WHERE account_id = %s AND trade_date >= %s"""
            params = [account_id, date_from]
            if date_to:
                sql += " AND trade_date <= %s"
                params.append(date_to)
            sql += " GROUP BY symbol, currency"
            cursor.execute(sql, params)
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as e:
            self.logger.error(f"get_ib_trades_net(): {e}")
            return []
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    def count_ib_trades(self, account_id: str) -> dict:
        """Retorna {total, date_min, date_max} de ib_flex_trades para la cuenta."""
        conn = cursor = None
        try:
            conn = self._conectar(tabla="select.ib_flex_trades.count")
            cursor = conn.cursor()
            cursor.execute(
                """SELECT COUNT(*), MIN(trade_date), MAX(trade_date)
                     FROM ib_flex_trades WHERE account_id = %s""",
                (account_id,),
            )
            row = cursor.fetchone()
            return {"total": row[0], "date_min": str(row[1] or ""), "date_max": str(row[2] or "")}
        except (Exception, connect.Error) as e:
            self.logger.error(f"count_ib_trades(): {e}")
            return {"total": 0, "date_min": "", "date_max": ""}
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    def get_max_booktrading_id(self, account):
        conn = self._conectar(tabla="get_max_booktrading_id")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT COALESCE(MAX(id), 0) FROM booktrading WHERE cuenta = %s", (account,))
            return cursor.fetchone()[0]
        except Exception as e:
            self.logger.error(f"get_max_booktrading_id(): {e}")
            return 0
        finally:
            if cursor:
                cursor.close()
            conn.close()
