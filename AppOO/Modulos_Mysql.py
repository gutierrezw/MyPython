from Modulos_python import (
    np,
    Image,
    ImageTk,
    io,
    json,
    connect,
    Error,
    Optional,
    logging,
    PooledDB,
    pymysql,
)

_logger = logging.getLogger("Mysql")


class BDsystem:  # ----------------------------------------------------------------------------------------------------
    """
    clase para manejar accesos genericos a mysql."""

    DB_CONFIG = {
        "user": "root",
        "password": "",
        "host": "localhost",
        "database": "bdinv",
    }
    _pool = None

    @staticmethod
    def configure(db_config: dict):
        BDsystem.DB_CONFIG.update(db_config)
        BDsystem._pool = None  # fuerza recreación del pool con nueva config

    @staticmethod
    def get_sesion_by_vehiculo(vehiculo=None, principal=False) -> dict:
        """
        Obtiene sesión por vehículo.

        Args:
            vehiculo: Tipo de vehículo (Stock, Crypto, etc.)

        Returns:
            dict con todos los campos de la tabla sesion

        Raises:
            ValueError: Si no existe sesión para el vehículo
        """
        conn = BDsystem.connect_dbase("select.sesion", False)
        cursor = None
        try:
            cursor = conn.cursor()
            if not principal:
                sql = "SELECT * FROM sesion WHERE vehiculo = %s"
                cursor.execute(sql, (vehiculo,))

            elif principal:
                sql = "SELECT * FROM sesion WHERE Idcuenta_principal=1"
                cursor.execute(sql)
            qry = cursor.fetchone()

            if not qry:
                raise ValueError(f"No existe sesión para vehículo: {vehiculo}")

            # Construir diccionario con nombres de columnas
            ix = [columna[0] for columna in cursor.description]
            sesion = {}
            for i, nombre_columna in enumerate(ix):
                sesion[nombre_columna] = qry[i]

            return sesion
        except Exception as error:
            print(f"[Mysql::get_sesion_by_vehiculo()]: {error}")
            raise
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def get_vehiculo_by_ticket(ticket: str) -> Optional[dict]:
        """
        Obtiene información del vehículo y presupuesto dado un ticket (símbolo).

        Args:
            ticket: Símbolo del activo (ej: 'AAPL', 'BTC-USD')

        Returns:
            dict con keys: ticket, vehiculo, Pinvertir
            None si no se encuentra el ticket

        Example:
            >>> BDsystem.get_vehiculo_by_ticket('AAPL')
            {'ticket': 'AAPL', 'vehiculo': 'Stock', 'Pinvertir': 10000.0}
        """
        conn = BDsystem.connect_dbase("select.vehiculo_by_ticket", False)
        try:
            cursor = conn.cursor()
            sql = """
                SELECT a.ticket, b.vehiculo, b.Pinvertir
                FROM bdinv.inversion a, bdinv.sesion b
                WHERE a.ticket = %s
                AND b.vehiculo = a.tipoinv
            """
            cursor.execute(sql, (ticket,))
            result = cursor.fetchone()

            if not result:
                return None

            return {"ticket": result[0], "vehiculo": result[1], "Pinvertir": result[2]}
        except Exception as error:
            print(f"[Mysql::get_vehiculo_by_ticket()]: {error}")
            return None
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def update_sesion_fecha_orden(vehiculo: str, fesesion, orcartera: str) -> bool:
        """
        Actualiza fesesion y orcartera de una sesión.

        Args:
            vehiculo: Tipo de vehículo (Stock, Crypto, BotCrypto, etc.)
            fesesion: Fecha de sesión
            orcartera: Orden de cartera

        Returns:
            bool: True si actualización exitosa, False en caso contrario
        """
        sql = "UPDATE sesion SET fesesion=%s, orcartera=%s WHERE vehiculo=%s"
        conn = BDsystem.connect_dbase("Sesion.Update", False)

        try:
            cursor = conn.cursor()
            cursor.execute(sql, (fesesion, orcartera, vehiculo))
            conn.commit()
            return True
        except Exception as error:
            print(f"[Mysql::update_sesion_fecha_orden()]: {error}")
            conn.rollback()
            return False
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def update_sesion_environment(vehiculo: str, environment: str) -> bool:
        """
        Actualiza el campo environment de una sesión.

        Args:
            vehiculo: Tipo de vehículo (BotCrypto, Crypto, etc.)
            environment: Ambiente (TESTNET | PRODUCTION)

        Returns:
            bool: True si actualización exitosa, False en caso contrario
        """
        sql = "UPDATE sesion SET environment=%s WHERE vehiculo=%s"
        conn = BDsystem.connect_dbase("Environment.Update", False)

        try:
            cursor = conn.cursor()
            cursor.execute(sql, (environment, vehiculo))
            conn.commit()
            return True
        except Exception as error:
            print(f"[Mysql::update_sesion_environment()]: {error}")
            conn.rollback()
            return False
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def update_sesion_config(vehiculo: str, config: dict) -> bool:
        """
        Actualiza el campo private_key (JSON config) de una sesión.

        Args:
            vehiculo: Tipo de vehículo (BotCrypto, Crypto, etc.)
            config: Diccionario con la configuración a guardar como JSON

        Returns:
            bool: True si actualización exitosa, False en caso contrario
        """
        import json

        sql = "UPDATE sesion SET private_key=%s WHERE vehiculo=%s"
        conn = BDsystem.connect_dbase("Config.Update", False)

        try:
            cursor = conn.cursor()
            config_json = json.dumps(config)
            cursor.execute(sql, (config_json, vehiculo))
            conn.commit()
            return True
        except Exception as error:
            print(f"[Mysql::update_sesion_config()]: {error}")
            conn.rollback()
            return False
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def update_sesion_parameters(vehiculo: str, config: dict) -> bool:
        import json

        sql = "UPDATE sesion SET parameters=%s WHERE vehiculo=%s"
        conn = BDsystem.connect_dbase("Config.Update", False)
        cursor = None
        try:
            cursor = conn.cursor()
            config_json = json.dumps(config)
            cursor.execute(sql, (config_json, vehiculo))
            conn.commit()
            return True
        except Exception as error:
            print(f"[Mysql::update_sesion_parameters()]: {error}")
            conn.rollback()
            return False
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def update_sesion_fecha_fund(vehiculo: str, fecha_fund) -> bool:
        """
        Actualiza fechaFund de una sesión.

        Args:
            vehiculo: Tipo de vehículo (Stock, Crypto, etc.)
            fecha_fund: Fecha fundamental

        Returns:
            bool: True si actualización exitosa, False en caso contrario
        """
        sql = "UPDATE sesion SET fefund=%s WHERE vehiculo=%s"
        conn = BDsystem.connect_dbase("Fe.fundamental.Update", False)

        try:
            cursor = conn.cursor()
            cursor.execute(sql, (fecha_fund, vehiculo))
            conn.commit()
            return True
        except Exception as error:
            print(f"[Mysql::update_sesion_fecha_fund()]: {error}")
            conn.rollback()
            return False
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def update_sesion_strategy(vehiculo: str, xstrategy: str) -> bool:
        """
        Actualiza xstrategy de una sesión.

        Args:
            vehiculo: Tipo de vehículo (Stock, Crypto, etc.)
            xstrategy: Estrategia a aplicar

        Returns:
            bool: True si actualización exitosa, False en caso contrario
        """
        sql = "UPDATE sesion SET xstrategy=%s WHERE vehiculo=%s"
        conn = BDsystem.connect_dbase("Strategy.Update", False)

        try:
            cursor = conn.cursor()
            cursor.execute(sql, (xstrategy, vehiculo))
            conn.commit()
            return True
        except Exception as error:
            print(f"[Mysql::update_sesion_strategy()]: {error}")
            conn.rollback()
            return False
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    # cagar imagen desde sys_objetos
    def select_image(idd=None, size=(20, 20)):
        imagen0, xlis = BDsystem.select_objeto(codigo=idd)
        imagen = Image.open(io.BytesIO(imagen0))
        imagen = imagen.resize(size, Image.ADAPTIVE)
        imagen_tk = ImageTk.PhotoImage(imagen)
        return imagen_tk

    def select_objeto(codigo=None, usamodo=None) -> object:
        """
        @param codigo: id del registro a seleccionar
        @param usamodo: grupo de registros a seleccionar
        @return: lista de objetos."""
        try:
            conn = BDsystem.connect_dbase("select.sys_objeto")
            cursor = conn.cursor()
            listvalues, qry, sql, objeto, xlis = [], None, None, None, []

            if codigo is not None:
                qry = "SELECT objeto FROM sys_objeto WHERE id = '%s';"
                listvalues = [codigo]
            elif usamodo is not None:
                qry = "SELECT id, descripcion FROM sys_objeto WHERE usamodulo = %s;"
                listvalues = [usamodo]

            cursor.execute(qry, tuple(listvalues))
            ix = [columna[0] for columna in cursor.description]

            if codigo is not None:
                sql = cursor.fetchone()

            elif usamodo is not None:
                sql = cursor.fetchall()

            if sql:
                if usamodo is not None:
                    for fila in sql:
                        x = dict(zip(ix, fila))
                        xlis.append(x)
                else:
                    objeto = sql[ix.index("objeto")]
                    xlis.append({"id": codigo})

            return objeto, xlis
        except (Exception, EncodingWarning, connect.Error) as error:
            print("[Mysql:: select_objeto()]: {}".format(error))

    # conector a BaseDatos
    def connect_dbase(tabla, display=False) -> object:
        try:
            if BDsystem._pool is None:
                BDsystem._pool = PooledDB(
                    creator=pymysql,
                    maxconnections=12,
                    mincached=2,
                    maxcached=8,
                    blocking=True,
                    host=BDsystem.DB_CONFIG.get("host"),
                    user=BDsystem.DB_CONFIG.get("user"),
                    passwd=BDsystem.DB_CONFIG.get("password"),
                    db=BDsystem.DB_CONFIG.get("database"),
                )
            conn = BDsystem._pool.connection()
            if display:
                print("[Message]: connect a Mysql: " + tabla)
            return conn
        except (Exception, EncodingWarning, connect.Error) as e:
            print("[MySql:: connect_dbase()] ", e)

    @staticmethod
    def select_all_sesion():
        """Obtiene todos los registros de sesión ordenados por fecha ascendente"""
        try:
            conn = BDsystem.connect_dbase("select.all_sesion", False)
            cursor = conn.cursor()
            sql = (
                """SELECT * FROM sesion WHERE vehiculo != "DataHub"  ORDER BY Idcuenta_principal DESC, fiscalYear ASC"""
            )
            cursor.execute(sql)
            rows = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]

            sessions = []
            for row in rows:
                sessions.append(dict(zip(columns, row)))

            cursor.close()
            conn.close()
            return sessions
        except Exception as error:
            print(f"[Mysql::select_all_sesion()]: {error}")
            return []

    @staticmethod
    def insert_sesion(values):
        """Inserta nuevo registro de sesión"""
        try:
            conn = BDsystem.connect_dbase("insert.sesion", False)
            cursor = conn.cursor()

            sql = """INSERT INTO sesion
                     (vehiculo, fesesion, iduser, idcuenta, orcartera, fiscalYear,
                      fefund, Pinvertir, xstrategy, environment, userapi, userpass,
                      private_key, public_key, port,
                      id_transaccion, load_csv, gypPrecio, gainInversion, parameters)
                     VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"""

            data = (
                values.get("vehiculo"),
                values.get("fesesion"),
                values.get("iduser"),
                values.get("idcuenta"),
                values.get("orcartera"),
                values.get("fiscalYear"),
                values.get("fefund"),
                values.get("Pinvertir"),
                values.get("xstrategy"),
                values.get("environment"),
                values.get("userapi"),
                values.get("userpass"),
                values.get("private_key"),
                values.get("public_key"),
                values.get("port"),
                values.get("id_transaccion", False),
                values.get("load_csv", False),
                values.get("gypPrecio"),
                values.get("gainInversion"),
                values.get("parameters"),
            )

            cursor.execute(sql, data)
            conn.commit()
            cursor.close()
            conn.close()
            return True
        except Exception as error:
            print(f"[Mysql::insert_sesion()]: {error}")
            return False

    @staticmethod
    def update_sesion(session_id, vehiculo, values):
        """Actualiza registro de sesión existente"""
        try:
            conn = BDsystem.connect_dbase("update.sesion", False)
            cursor = conn.cursor()

            sql = """UPDATE sesion SET
                     fesesion=%s, iduser=%s, idcuenta=%s, orcartera=%s,
                     fiscalYear=%s, fefund=%s, Pinvertir=%s, xstrategy=%s,
                     environment=%s, userapi=%s, userpass=%s, private_key=%s,
                     public_key=%s, port=%s,
                     id_transaccion=%s, load_csv=%s, gypPrecio=%s, gainInversion=%s,
                     parameters=%s
                     WHERE id=%s AND vehiculo=%s"""

            data = (
                values.get("fesesion"),
                values.get("iduser"),
                values.get("idcuenta"),
                values.get("orcartera"),
                values.get("fiscalYear"),
                values.get("fefund"),
                values.get("Pinvertir"),
                values.get("xstrategy"),
                values.get("environment"),
                values.get("userapi"),
                values.get("userpass"),
                values.get("private_key"),
                values.get("public_key"),
                values.get("port"),
                values.get("id_transaccion", False),
                values.get("load_csv", False),
                values.get("gypPrecio"),
                values.get("gainInversion"),
                values.get("parameters"),
                session_id,
                vehiculo,
            )

            cursor.execute(sql, data)
            conn.commit()
            cursor.close()
            conn.close()
            return True
        except Exception as error:
            print(f"[Mysql::update_sesion()]: {error}")
            return False

    @staticmethod
    def delete_sesion(session_id, vehiculo):
        """Elimina registro de sesión"""
        try:
            conn = BDsystem.connect_dbase("delete.sesion", False)
            cursor = conn.cursor()

            sql = "DELETE FROM sesion WHERE id=%s AND vehiculo=%s"
            cursor.execute(sql, (session_id, vehiculo))
            conn.commit()

            rows_affected = cursor.rowcount
            cursor.close()
            conn.close()
            return rows_affected > 0
        except Exception as error:
            print(f"[Mysql::delete_sesion()]: {error}")
            return False

    # =========================
    # Métodos para define_modelosia
    # =========================
    @staticmethod
    def get_modelo_ia(modelo: str) -> Optional[dict]:
        """
        Obtiene configuración de un modelo IA por nombre.

        Args:
            modelo: Nombre del modelo (ej: 'modelo_sellv01')

        Returns:
            dict con campos: id, modelo, Nombre, paramts, define_modelo, timestamp
            None si no existe
        """
        try:
            conn = BDsystem.connect_dbase("select.define_modelosia", False)
            cursor = conn.cursor()

            sql = "SELECT * FROM bdinv.modelos_ia WHERE modelo = %s"
            cursor.execute(sql, (modelo,))
            result = cursor.fetchone()

            if not result:
                return None

            columns = [col[0] for col in cursor.description]
            return dict(zip(columns, result))
        except Exception as error:
            print(f"[Mysql::get_modelo_ia()]: {error}")
            return None
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def get_all_modelos_ia() -> list:
        """
        Obtiene todos los modelos IA registrados.

        Returns:
            Lista de dicts con la configuración de cada modelo
        """
        try:
            conn = BDsystem.connect_dbase("select.define_modelosia", False)
            cursor = conn.cursor()

            sql = "SELECT * FROM bdinv.modelos_ia ORDER BY modelo"
            cursor.execute(sql)
            results = cursor.fetchall()

            if not results:
                return []

            columns = [col[0] for col in cursor.description]
            return [dict(zip(columns, row)) for row in results]
        except Exception as error:
            print(f"[Mysql::get_all_modelos_ia()]: {error}")
            return []
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def insert_modelo_ia(
        modelo: str,
        nombre: str,
        paramts: bytes = None,
        tipo_modelo: str = None,
        define_modelo: str = None,
    ) -> bool:
        try:
            conn = BDsystem.connect_dbase("insert.define_modelosia", False)
            cursor = conn.cursor()

            sql = """
                INSERT INTO bdinv.modelos_ia
                (modelo, Nombre, paramts, define_modelo, tipo_modelo)
                VALUES (%s, %s, %s, %s, %s)
            """
            cursor.execute(sql, (modelo, nombre, paramts, define_modelo, tipo_modelo))
            conn.commit()

            rows_affected = cursor.rowcount
            cursor.close()
            conn.close()
            return rows_affected > 0
        except Exception as error:
            print(f"[Mysql::insert_modelo_ia()]: {error}")
            return False

    @staticmethod
    def update_modelo_ia(
        modelo: str,
        nombre: str = None,
        paramts: bytes = None,
        define_modelo: str = None,
        tipo_modelo: str = None,
    ) -> bool:
        try:
            conn = BDsystem.connect_dbase("update.define_modelosia", False)
            cursor = conn.cursor()

            updates = []
            values = []

            if nombre is not None:
                updates.append("Nombre = %s")
                values.append(nombre)
            if paramts is not None:
                updates.append("paramts = %s")
                values.append(paramts)
            if define_modelo is not None:
                updates.append("define_modelo = %s")
                values.append(define_modelo)
            if tipo_modelo is not None:
                updates.append("tipo_modelo = %s")
                values.append(tipo_modelo)

            if not updates:
                return False

            # Agregar timestamp de actualización
            values.append(modelo)

            sql = f"UPDATE bdinv.modelos_ia SET {', '.join(updates)} WHERE modelo = %s"
            cursor.execute(sql, values)
            conn.commit()

            rows_affected = cursor.rowcount
            cursor.close()
            conn.close()
            return rows_affected > 0
        except Exception as error:
            print(f"[Mysql::update_modelo_ia()]: {error}")
            return False

    @staticmethod
    def delete_modelo_ia(modelo: str) -> bool:
        """
        Elimina un modelo IA.

        Args:
            modelo: Identificador del modelo a eliminar

        Returns:
            True si se eliminó correctamente, False en caso de error
        """
        try:
            conn = BDsystem.connect_dbase("delete.define_modelosia", False)
            cursor = conn.cursor()

            sql = "DELETE FROM bdinv.modelos_ia WHERE modelo = %s"
            cursor.execute(sql, (modelo,))
            conn.commit()

            rows_affected = cursor.rowcount
            cursor.close()
            conn.close()
            return rows_affected > 0
        except Exception as error:
            print(f"[Mysql::delete_modelo_ia()]: {error}")
            return False

    @staticmethod
    def insert_incidencia(msg: str, telegram: bool = True, tipo: str = None, dedup_key: str = None,
                          renotify: int = 0) -> tuple:
        """Registra una incidencia. Devuelve (id, veces, notificar) — veces>1 es repeticion, no un hecho nuevo.

        `dedup_key` existe porque la mayoria de las alertas describen un estado que persiste, no un
        evento: "IB Gateway caido" se emitio 1238 veces y tapo las otras 556 incidencias del panel.
        La clave la arma el emisor con lo estable del hecho — el `msg` no sirve, lleva el dato del
        momento (los ms de deriva NTP, los simbolos del diff) y cambia en cada repeticion.

        Solo agrupa contra una fila **pendiente**: marcarla leida cierra el grupo, y la proxima
        aparicion abre fila nueva y vuelve a notificar por Telegram. Es lo que hace que "leida"
        signifique "ya me hice cargo" y no "no me lo muestres mas".

        `renotify` (segundos) separa notificar de agrupar: la repeticion sigue sumando en `veces`
        pero vuelve a salir por Telegram si el ultimo envio real fue hace mas de ese plazo. Existe
        porque para un hecho que va y vuelve "ya te avise" no es la pregunta — `ib_sso_expired`
        quedo pendiente desde el 2026-10-23 y acumulo 862 caidas con un solo aviso. Reiniciar la
        app no reabre el canal: el reenvio del arranque busca `enviado_tg=0` y esa fila ya estaba
        en 1. `notificado` NULL cuenta como silencio infinito — ante la duda avisa, nunca de menos.

        El silencio lo mide `TIMESTAMPDIFF` **dentro de MySQL**, no restando `datetime.now()`: el
        servicio cachea la zona con la que arranco y corria en UTC-4 (Venezuela) mientras Windows ya
        estaba en UTC-3, asi que mezclar relojes regalaba 3600s exactos y con `renotify=3600` habria
        renotificado siempre. El desfase se cerro el 2026-11-04 con `SET PERSIST time_zone='-03:00'`,
        pero la regla queda: el que sella la fecha y el que la mide tienen que ser el mismo reloj.
        """
        conn = cursor = None
        try:
            conn = BDsystem.connect_dbase("insert.incidencias")
            cursor = conn.cursor()
            if dedup_key:
                cursor.execute(
                    "SELECT id, veces, TIMESTAMPDIFF(SECOND, notificado, NOW()) FROM incidencias "
                    "WHERE dedup_key=%s AND leida=0 ORDER BY id DESC LIMIT 1",
                    (dedup_key,),
                )
                ultima = cursor.fetchone()
                if ultima:
                    # se conserva el mensaje del ultimo turno: el estado de ahora dice mas que el
                    # de la primera vez — que banco esta bloqueado hoy, cuantos lotes difieren hoy
                    cursor.execute(
                        "UPDATE incidencias SET veces=veces+1, timestamp=NOW(), msg=%s WHERE id=%s",
                        (msg, ultima[0]),
                    )
                    conn.commit()
                    notificar = bool(renotify) and (ultima[2] is None or ultima[2] > renotify)
                    return ultima[0], ultima[1] + 1, notificar
            cursor.execute(
                "INSERT INTO incidencias (msg, telegram, tipo, dedup_key, primera_vez) "
                "VALUES (%s, %s, %s, %s, NOW())",
                (msg, int(telegram), tipo, dedup_key),
            )
            conn.commit()
            return cursor.lastrowid, 1, True
        except (Exception, connect.Error) as e:
            _logger.error(f"[Mysql::insert_incidencia()]: {e}")
            return 0, 1, True
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def mark_incidencia_sent(incidencia_id: int):
        conn = cursor = None
        try:
            conn = BDsystem.connect_dbase("update.incidencias.sent")
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE incidencias SET enviado_tg=1, notificado=NOW() WHERE id=%s", (incidencia_id,)
            )
            conn.commit()
        except (Exception, connect.Error) as e:
            _logger.error(f"[Mysql::mark_incidencia_sent()]: {e}")
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def mark_incidencias_leidas(incidencia_id: int = None):
        conn = cursor = None
        try:
            conn = BDsystem.connect_dbase("update.incidencias.leidas")
            cursor = conn.cursor()
            if incidencia_id:
                cursor.execute("UPDATE incidencias SET leida=1 WHERE id=%s", (incidencia_id,))
            else:
                cursor.execute("UPDATE incidencias SET leida=1 WHERE leida=0")
            conn.commit()
        except (Exception, connect.Error) as e:
            _logger.error(f"[Mysql::mark_incidencias_leidas()]: {e}")
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def get_incidencias(leida: bool = False) -> list:
        conn = cursor = None
        try:
            conn = BDsystem.connect_dbase("select.incidencias")
            cursor = conn.cursor()
            sql = ("SELECT id, timestamp, tipo, msg, telegram, enviado_tg, leida, veces, primera_vez "
                   "FROM incidencias")
            if not leida:
                sql += " WHERE leida=0"
            sql += " ORDER BY timestamp DESC LIMIT 200"
            cursor.execute(sql)
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as e:
            _logger.error(f"[Mysql::get_incidencias()]: {e}")
            return []
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def get_incidencias_pending_telegram() -> list:
        conn = cursor = None
        try:
            conn = BDsystem.connect_dbase("select.incidencias.pending")
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, msg FROM incidencias WHERE telegram=1 AND enviado_tg=0 AND leida=0 ORDER BY timestamp"
            )
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as e:
            _logger.error(f"[Mysql::get_incidencias_pending_telegram()]: {e}")
            return []
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def upsert_app_metrics(fila: dict) -> bool:
        """Guarda una medición de `metricas_codigo.py`. Un commit ya medido se reescribe
        (`uq_app_metrics_commit`)."""
        cols = list(fila)
        conn = cursor = None
        try:
            conn = BDsystem.connect_dbase("insert.app_metrics")
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO app_metrics ({}) VALUES ({}) ON DUPLICATE KEY UPDATE {}, fecha_medicion=NOW()".format(
                    ", ".join(cols),
                    ", ".join(["%s"] * len(cols)),
                    ", ".join(f"{c}=VALUES({c})" for c in cols if c != "commit_sha"),
                ),
                tuple(fila.values()),
            )
            conn.commit()
            return True
        except (Exception, connect.Error) as e:
            _logger.error(f"[Mysql::upsert_app_metrics()]: {e}")
            return False
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    @staticmethod
    def select_app_metrics(antes_de=None, limite=None) -> list:
        """Mediciones de `app_metrics`, la más nueva primero. `antes_de` deja solo el código anterior a esa
        fecha: con `limite=1` es la base del delta. [] si no hay o si la BD falla."""
        conn = cursor = None
        try:
            conn = BDsystem.connect_dbase("select.app_metrics")
            cursor = conn.cursor()
            sql, params = "SELECT * FROM app_metrics", []
            if antes_de is not None:
                sql += " WHERE fecha_codigo < %s"
                params.append(antes_de)
            sql += " ORDER BY fecha_codigo DESC"
            if limite is not None:
                sql += " LIMIT %s"
                params.append(int(limite))
            cursor.execute(sql, tuple(params))
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, fila)) for fila in cursor.fetchall()]
        except (Exception, connect.Error) as e:
            _logger.error(f"[Mysql::select_app_metrics()]: {e}")
            return []
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()
