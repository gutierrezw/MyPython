from Modulos_Mysql import BDsystem
from Modulos_python import connect


class EstrategiaInversion(BDsystem):  # ------------------------------------------------------------------------------
    """
    clase para manejar operaciones: select, insert, read y update sobre tabla Estrategia.
    """

    def __init__(self):
        self.display = False

    def _conectar(self, tabla=None):
        conn = BDsystem.connect_dbase(tabla, display=self.display)
        return conn

    def read(self):
        """
        @return: construye estructura con a partir JOIN entre inversion y estrategia"""
        try:
            conn = self._conectar(tabla="select.estrategia")
            cursor = conn.cursor()
            estrategia = {}
            qry = """SELECT b.estrategia, b.descripcion, b.vehiculo, ticket, empresa, peso, costobase,
                            dividendo, unrealizedpnl, sector, deuda, country, region
                     FROM (SELECT * FROM inversion WHERE iactiva = 'Y') a
                     LEFT JOIN  estrategia b ON a.estrategia = b.estrategia
                     ORDER BY a.estrategia;"""

            cursor.execute(qry)
            ix = [column[0] for column in cursor.description]
            sql = cursor.fetchall()
            if sql:
                ebook = enumerate(sql)
                eof_book, read = next(ebook, (None, None))
                xlist, clave = [], read[ix.index("descripcion")]

                while eof_book is not None:
                    if clave != read[ix.index("descripcion")]:
                        estrategia.update({clave: xlist})
                        clave = read[ix.index("descripcion")]
                        xlist = []

                    rows = {
                        "symbol": read[ix.index("ticket")],
                        "empresa": read[ix.index("empresa")],
                        "peso": read[ix.index("peso")],
                        "costobase": read[ix.index("costobase")],
                        "dividendo": read[ix.index("dividendo")],
                        "unrealizedpnl": read[ix.index("unrealizedpnl")],
                        "sector": read[ix.index("sector")],
                        "deuda": read[ix.index("deuda")],
                        "country": read[ix.index("country")],
                        "region": read[ix.index("region")],
                        "vehiculo": read[ix.index("vehiculo")],
                    }
                    xlist.append(rows)

                    eof_book, read = next(ebook, (None, None))

                # por eof()
                if eof_book is None:
                    estrategia.update({clave: xlist})

            cursor.close()
            conn.close()
            return estrategia
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: Estrategia.read()]: {}".format(error))

    def select(self, accion=None, ticket=None, ivehiculo=None):
        """
        @param accion: que es solicitado a la función: Delete, Estrategia, Tabla, Select
        @param ticket: nombre del symbol
        @param ivehiculo: tipo de inversión
        @return: lista de registros de la tabla estrategia JOIN inversión."""
        try:
            conn = self._conectar(tabla="select.inversion")
            cursor = conn.cursor()
            qry, sql, xlis = None, None, []

            if accion == "detalle":
                qry = """SELECT * FROM inversion WHERE iactiva="Y" ORDER BY ticket"""

            if accion == "estrategia":
                qry = """SELECT a.*, b.descripcion FROM (SELECT DISTINCT estrategia 
                                                         FROM bdinv.inversion where iactiva = 'Y')
                                a JOIN  (SELECT * FROM estrategia WHERE vehiculo = '{}') b 
                                ON a.estrategia = b.estrategia;""".format(ivehiculo)

            if accion == "tabla":
                qry = """SELECT * FROM estrategia ORDER BY estrategia"""

            if accion == "Select":
                qry = "SELECT objetivo FROM inversion  WHERE ticket ='%s';" % ticket

            if accion == "vehiculo":
                qry = "SELECT * FROM estrategia WHERE vehiculo = '%s';" % ivehiculo

            cursor.execute(qry)
            sql = cursor.fetchall()
            columnas = [columna[0] for columna in cursor.description]

            if sql:
                if accion == "detalle":
                    for fila in sql:
                        x = dict(zip(columnas, fila))
                        xlis.append(x)

                if accion == "tabla":
                    for fila in sql:
                        x = dict(zip(columnas, fila))
                        xlis.append(x)

                if accion == "estrategia":
                    for fila in sql:
                        xlis.append(fila[0] + " - " + fila[1])

                if accion in ("Select", "vehiculo"):
                    for fila in sql:
                        x = dict(zip(columnas, fila))
                        xlis.append(x)

            return xlis
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: Estrategia.Select()]: {}".format(error))

    def _get_pendientes_query(self, qry: str, params: tuple, nombre: str) -> list:
        try:
            conn = self._conectar(tabla=f"select.{nombre}")
            cursor = conn.cursor()
            cursor.execute(qry, params)
            cols = [c[0] for c in cursor.description]
            rows = cursor.fetchall()
            return [dict(zip(cols, r)) for r in rows] if rows else []
        except Exception as e:
            print(f"[EstrategiaInversion.{nombre}()]: {e}")
            return []
        finally:
            try:
                cursor.close()
                conn.close()
            except Exception:
                pass

    def get_etfs_pendientes(self, account):
        """ETFs, commodities y posiciones con código de esquema viejo pendientes de clasificación."""
        return self._get_pendientes_query(
            """SELECT m.symbol, m.shortName
               FROM market m
               LEFT JOIN inversion i ON i.ticket = m.symbol AND i.useraccount = %s AND i.iactiva = 'Y'
               WHERE m.account = %s AND (
                 (m.categoriaActivo = 'X'
                  AND (i.estrategia IS NULL OR i.estrategia NOT IN ('P01','P02','P03','P04','P05')))
                 OR
                 (m.categoriaActivo IN ('I','S','N') AND m.encartera = 'Y'
                  AND (i.estrategia IS NULL OR i.estrategia = 'P02')
                  AND m.shortName REGEXP 'Gold|Silver|Plata|Oro')
                 OR
                 (i.iactiva = 'Y' AND m.encartera = 'Y'
                  AND i.estrategia IN ('A01','A02','A03','A04','A05','A99','C01','C02'))
               )""",
            (account, account), "get_etfs_pendientes",
        )

    def get_crypto_pendientes(self, account):
        """Crypto activos con estrategia NULL o código viejo pendientes de clasificación."""
        return self._get_pendientes_query(
            """SELECT i.ticket AS symbol, o.descripcion AS shortName
               FROM inversion i
               LEFT JOIN otros_activos o ON o.symbol = i.ticket
               WHERE i.useraccount = %s
                 AND i.tipoinv = 'Crypto'
                 AND i.iactiva = 'Y'
                 AND (i.estrategia IS NULL
                      OR i.estrategia IN ('A01','A02','A03','A04','A05','A99','C01','C02'))""",
            (account,), "get_crypto_pendientes",
        )

    def get_exchange_pendientes(self, account):
        """Assets con descripción 'Exchange' (categoría legacy) pendientes de reclasificación como Crypto."""
        return self._get_pendientes_query(
            """SELECT i.ticket AS symbol, COALESCE(o.descripcion, i.ticket) AS shortName
               FROM inversion i
               LEFT JOIN otros_activos o ON o.symbol = i.ticket
               LEFT JOIN estrategia e ON i.estrategia = e.estrategia
               WHERE i.useraccount = %s
                 AND i.iactiva = 'Y'
                 AND e.descripcion = 'Exchange'""",
            (account,), "get_exchange_pendientes",
        )

    def update_estrategia_etf(self, ticket, account, estrategia):
        """Actualiza estrategia en inversion para un ETF clasificado. Write-once."""
        try:
            conn = self._conectar(tabla="update.etf_estrategia")
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE inversion SET estrategia = %s WHERE ticket = %s AND useraccount = %s",
                (estrategia, ticket, account),
            )
            conn.commit()
        except Exception as e:
            print(f"[EstrategiaInversion.update_estrategia_etf({ticket})]: {e}")
        finally:
            try:
                cursor.close()
                conn.close()
            except Exception:
                pass
