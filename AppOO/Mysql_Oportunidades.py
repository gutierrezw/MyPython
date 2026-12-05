from Modulos_Mysql import BDsystem
from Modulos_python import datetime, math, hashlib, json, connect, logging
from Mysql_BookTrading import BookTrading
from Mysql_OrderTrader import OrderTrader


_logger = logging.getLogger("Mysql")


class RepositorioOportunidadesBuySell(OrderTrader, BookTrading):  # --------------------------------------------------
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
