from Modulos_python import (
    pd,
    np,
    yf,
    datetime,
    Image,
    ImageTk,
    io,
    math,
    time,
    timedelta,
    hashlib,
    json,
    connect,
    Error,
    Optional,
    traceback,
    logging,
    PooledDB,
    pymysql,
)
from Modulos_Utilitarios import (
    is_none,
    valida_meses_consecutivos,
    sort_positions,
    read_json_tmp,
    write_json_tmp,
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
        try:
            conn = self._conectar(tabla="insert.performa_inversion")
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
            print("[Mysql:: insert_performa_inversion()]: {}".format(error))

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
            print("[Mysql:: select_diaria_performance]: {}".format(error))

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

    def purgar_desde(self, account, vehiculo, desde):
        """Elimina registros de diaria_performance y performa_inversion a partir de una fecha.

        Uso: reparación de datos corruptos — permite que schedule_diario reconstruya
        ambas tablas desde 'desde' en el próximo ciclo.

        Args:
            account:  id de cuenta (ej: '<cuenta_ib>')
            vehiculo: tipo de inversión (ej: 'Stock', 'Crypto')
            desde:    date o str 'YYYY-MM-DD' — fecha de inicio de la purga (inclusive)

        Returns:
            dict con claves 'diaria' y 'performa' indicando filas eliminadas en cada tabla.
        """
        conn = self._conectar(tabla="purgar_desde")
        try:
            cursor = conn.cursor()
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

    def select_all(self, account):
        """Retorna todas las filas de market para la cuenta sin filtro de tipo."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT * FROM market WHERE account = %s", (account,))
            sql = cursor.fetchall()
            ix = [c[0] for c in cursor.description]
            return sql, ix
        except (Exception, connect.Error) as e:
            print(f"[MarketScreen.select_all]: {e}")
            return [], []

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

    def delete(self, symbol, account):
        """Elimina un símbolo de fund_holdings y luego de market."""
        try:
            conn = self._conectar(tabla="delete.market")
            cursor = conn.cursor()
            cursor.execute("DELETE FROM fund_holdings WHERE symbol = %s", (symbol,))
            cursor.execute("DELETE FROM market WHERE symbol = %s AND account = %s", (symbol, account))
            conn.commit()
            cursor.close()
            conn.close()
        except (Exception, connect.Error) as error:
            print(f"[Mysql::delete_market({symbol})]: {error}")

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

    def select_top_marketcap(self, account, top_n=200) -> list:
        """Retorna lista de symbols ordenados por marketCap DESC, limitados a top_n.
        Excluye categoriaActivo I/S/X/C y símbolos sin marketCap."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT symbol FROM market WHERE account = %s AND marketCap IS NOT NULL "
                "AND categoriaActivo NOT IN ('I', 'S', 'X', 'C') ORDER BY marketCap DESC LIMIT %s",
                (account, top_n),
            )
            return [row[0] for row in cursor.fetchall()]
        except (Exception, connect.Error) as error:
            print(f"[Mysql::select_top_marketcap()]: {error}")
            return []
        finally:
            cursor.close()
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

    def update_fund_cik(self, fund_name: str, cik: str) -> None:
        """Actualiza el CIK de un fondo en tabla funds por nombre."""
        conn = self._conectar(tabla="update.market")
        cursor = conn.cursor()
        try:
            cursor.execute("UPDATE funds SET cik = %s WHERE fund_name = %s", (cik, fund_name[:200]))
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::update_fund_cik({fund_name})]: {error}")
        finally:
            cursor.close()
            conn.close()

    def load_top_funds_with_cik(self, top_n: int = 50) -> list:
        """Retorna lista de (fund_name, cik) con CIK asignado, ordenados por frecuencia desc."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT fund_name, cik FROM funds WHERE cik IS NOT NULL ORDER BY frequency DESC LIMIT %s",
                (top_n,),
            )
            return cursor.fetchall()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::load_top_funds_with_cik()]: {error}")
            return []

    def load_all_funds_with_cik(self, account: str = None) -> list:
        """Retorna lista de (fund_name, cik) con CIK asignado, ordenada por cik.

        Si se pasa account, filtra solo fondos que tienen holdings en símbolos
        de la tabla market para esa cuenta (Opción B — ~7.7K vs 98K total).
        """
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            if account:
                cursor.execute(
                    "SELECT DISTINCT f.fund_name, f.cik FROM funds f "
                    "INNER JOIN fund_holdings fh ON fh.fund_id = f.id "
                    "INNER JOIN market m ON m.symbol = fh.symbol AND m.account = %s "
                    "WHERE f.cik IS NOT NULL ORDER BY f.cik",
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

    def load_fund_filings_all(self) -> list:
        """Retorna lista de {filename, cik, filing_date} para todos los filings en BD."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT filename, cik, filing_date FROM fund_filings")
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

    def save_fund_filing(self, filename: str, cik: str, fund_name: str, filing_date: str, accession: str) -> None:
        """INSERT IGNORE de un filing en fund_filings."""
        conn = self._conectar(tabla="update.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "INSERT IGNORE INTO fund_filings (filename, cik, fund_name, filing_date, accession) "
                "VALUES (%s, %s, %s, %s, %s)",
                (filename, cik, fund_name, filing_date, accession),
            )
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::save_fund_filing({filename})]: {error}")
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

    def upsert_fund_holding(
        self,
        fund_name: str,
        symbol: str,
        shares: int,
        report_date,
        value: int = None,
        cusip: str = None,
        option_type: str = None,
    ) -> None:
        """INSERT o UPDATE en fund_holdings. Calcula operation vs registro anterior.
        Filtra bonos/preferreds: solo acepta símbolos puros de letras con ≤ 5 chars.
        option_type: None=acciones directas, 'CALL'/'PUT'=opciones."""
        if len(symbol) > 5 or not symbol.isalpha():
            return
        for attempt in range(3):
            conn = self._conectar(tabla="update.market")
            cursor = conn.cursor()
            try:
                cursor.execute("SELECT id FROM funds WHERE fund_name = %s", (fund_name[:200],))
                row = cursor.fetchone()
                if not row:
                    return
                fund_id = row[0]

                cursor.execute(
                    "SELECT shares FROM fund_holdings WHERE fund_id = %s AND symbol = %s "
                    "AND option_type = %s "
                    "ORDER BY report_date DESC LIMIT 1",
                    (fund_id, symbol, option_type or "STK"),
                )
                prev = cursor.fetchone()
                shares_prev = int(prev[0]) if prev else None

                if shares_prev is None:
                    operation, shares_delta, pct_change = "NEW", None, None
                elif shares > shares_prev:
                    operation = "BUY"
                    shares_delta = shares - shares_prev
                    pct_change = round(shares_delta / shares_prev, 4) if shares_prev > 0 else None
                elif shares < shares_prev:
                    operation = "SELL"
                    shares_delta = shares - shares_prev
                    pct_change = round(shares_delta / shares_prev, 4) if shares_prev > 0 else None
                else:
                    operation, shares_delta, pct_change = "HOLD", 0, 0.0

                cursor.execute(
                    "INSERT INTO fund_holdings (fund_id, symbol, shares, shares_prev, "
                    "shares_delta, pct_change, operation, report_date, value, cusip, option_type) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON DUPLICATE KEY UPDATE "
                    "shares=%s, shares_prev=%s, shares_delta=%s, "
                    "pct_change=%s, operation=%s, value=%s",
                    (
                        fund_id,
                        symbol,
                        shares,
                        shares_prev,
                        shares_delta,
                        pct_change,
                        operation,
                        report_date,
                        value,
                        cusip,
                        option_type,
                        shares,
                        shares_prev,
                        shares_delta,
                        pct_change,
                        operation,
                        value,
                    ),
                )
                conn.commit()
                return
            except connect.Error as error:
                if error.errno in (1213, 1412) and attempt < 2:  # deadlock / table def changed
                    cursor.close()
                    conn.close()
                    time.sleep(0.5 * (attempt + 1))
                    continue
                _logger.error(f"[Mysql::upsert_fund_holding({fund_name}, {symbol})]: {error}")
                return
            except Exception as error:
                _logger.error(f"[Mysql::upsert_fund_holding({fund_name}, {symbol})]: {error}")
                return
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
        """Retorna {symbol: {fh_count, fh_total_value, fh_buy_ratio, fh_sell_ratio,
        fh_call_count, fh_put_count, fh_call_shares, fh_put_shares}} con el último
        filing por fondo y tipo de posición.
        fh_count/buy_ratio/sell_ratio: solo posiciones directas (option_type='STK').
        fh_call_count/fh_put_count: fondos únicos con opciones.
        fh_call_shares/fh_put_shares: acciones totales en posiciones CALL/PUT."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            # Query principal — snapshot del último filing por fondo (igual que antes, probado y rápido)
            cursor.execute("""
                SELECT fh.symbol,
                    COUNT(DISTINCT CASE WHEN fh.option_type = 'STK' THEN fh.fund_id END) AS fh_count,
                    SUM(CASE WHEN fh.option_type = 'STK' THEN fh.value ELSE 0 END) AS fh_total_value,
                    SUM(CASE WHEN fh.option_type = 'STK' AND fh.operation IN ('NEW','BUY') THEN 1 ELSE 0 END)
                        / NULLIF(SUM(CASE WHEN fh.option_type = 'STK' THEN 1 ELSE 0 END), 0) AS fh_buy_ratio,
                    SUM(CASE WHEN fh.option_type = 'STK' AND fh.operation = 'SELL' THEN 1 ELSE 0 END)
                        / NULLIF(SUM(CASE WHEN fh.option_type = 'STK' THEN 1 ELSE 0 END), 0) AS fh_sell_ratio,
                    COUNT(DISTINCT CASE WHEN fh.option_type = 'CALL' THEN fh.fund_id END) AS fh_call_count,
                    COUNT(DISTINCT CASE WHEN fh.option_type = 'PUT'  THEN fh.fund_id END) AS fh_put_count,
                    SUM(CASE WHEN fh.option_type = 'CALL' THEN fh.shares ELSE 0 END) AS fh_call_shares,
                    SUM(CASE WHEN fh.option_type = 'PUT'  THEN fh.shares ELSE 0 END) AS fh_put_shares,
                    SUM(CASE WHEN fh.option_type = 'STK'  THEN fh.shares ELSE 0 END) AS fh_total_shares,
                    COUNT(DISTINCT CASE WHEN fh.option_type = 'STK' AND fh.operation = 'NEW'
                        THEN fh.fund_id END) AS new_entrants,
                    COUNT(DISTINCT CASE WHEN fh.option_type = 'STK' AND fh.operation = 'SELL'
                        AND fh.shares = 0 THEN fh.fund_id END) AS full_exits
                FROM fund_holdings fh
                INNER JOIN (
                    SELECT fund_id, symbol, option_type AS opt_grp,
                        MAX(report_date) AS max_date
                    FROM fund_holdings
                    GROUP BY fund_id, symbol, option_type
                ) latest ON fh.fund_id = latest.fund_id
                    AND fh.symbol = latest.symbol
                    AND fh.option_type = latest.opt_grp
                    AND fh.report_date = latest.max_date
                GROUP BY fh.symbol
            """)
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
                    fh_total_shares,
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
                    "fh_total_shares": int(fh_total_shares) if fh_total_shares else 0,
                    "new_entrants": int(new_entrants) if new_entrants else 0,
                    "full_exits": int(full_exits) if full_exits else 0,
                    "delta_call_shares": None,
                    "delta_put_shares": None,
                }

            # Query full_exits — fondos en Q_anterior que NO aparecen en Q_actual
            # Ventanas calculadas dinámicamente según el calendario 13F (45 días post-quarter end)
            today = datetime.today()
            m, y = today.month, today.year
            if m <= 5:  # Ene-May: Q4 en curso (Dec quarter)
                q_act_start = datetime(y, 1, 1).date()
                q_ant_start = datetime(y - 1, 8, 1).date()
                q_ant_end = datetime(y - 1, 12, 31).date()
            elif m <= 8:  # Jun-Ago: Q1 en curso (Mar quarter)
                q_act_start = datetime(y, 4, 1).date()
                q_ant_start = datetime(y - 1, 11, 1).date()
                q_ant_end = datetime(y, 3, 31).date()
            elif m <= 11:  # Sep-Nov: Q2 en curso (Jun quarter)
                q_act_start = datetime(y, 7, 1).date()
                q_ant_start = datetime(y, 2, 1).date()
                q_ant_end = datetime(y, 6, 30).date()
            else:  # Dic: Q3 en curso (Sep quarter)
                q_act_start = datetime(y, 10, 1).date()
                q_ant_start = datetime(y, 5, 1).date()
                q_ant_end = datetime(y, 9, 30).date()

            cursor.execute(
                """
                SELECT fh_q3.symbol, COUNT(DISTINCT fh_q3.fund_id) AS full_exits
                FROM (
                    SELECT DISTINCT fund_id, symbol FROM fund_holdings
                    WHERE option_type = 'STK'
                      AND report_date BETWEEN %s AND %s
                ) fh_q3
                LEFT JOIN (
                    SELECT DISTINCT fund_id, symbol FROM fund_holdings
                    WHERE option_type = 'STK' AND report_date >= %s
                ) fh_q4 ON fh_q3.fund_id = fh_q4.fund_id AND fh_q3.symbol = fh_q4.symbol
                WHERE fh_q4.fund_id IS NULL
                GROUP BY fh_q3.symbol
            """,
                (q_ant_start, q_ant_end, q_act_start),
            )
            for row in cursor.fetchall():
                sym, full_exits_val = row
                if sym in result:
                    result[sym]["full_exits"] = int(full_exits_val) if full_exits_val else 0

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

    def load_market_inst_fields(self, account: str) -> dict:
        """Retorna {symbol: {inst_ownership_pct, floatShares, sharesOutstanding}}."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT symbol, inst_ownership_pct, floatShares, sharesOutstanding "
                "FROM market WHERE account = %s AND categoriaActivo != 'X'",
                (account,),
            )
            return {
                row[0]: {
                    "inst_ownership_pct": row[1],
                    "floatShares": row[2],
                    "sharesOutstanding": row[3],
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

    def sentiment_already_run_today(self, account: str) -> bool:
        """True si ya existe al menos una lectura de hoy para símbolos de cartera."""
        conn = self._conectar(tabla="select.market")
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT COUNT(*) FROM market_sentiment ms "
                "WHERE DATE(ms.fecha_hora) = CURDATE() "
                "AND EXISTS ( "
                "    SELECT 1 FROM market m "
                "    WHERE m.symbol = ms.symbol AND m.account = %s AND m.encartera = 'Y' "
                ")",
                (account,),
            )
            return (cursor.fetchone()[0] or 0) > 0
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::sentiment_already_run_today]: {error}")
            return False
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
                "COALESCE(m.country, c.country) AS country "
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

    def set_youtube_candidato_status(self, symbol: str, status: str) -> None:
        """Cambia status de un candidato: pending / approved / rejected."""
        conn = self._conectar(tabla="update.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute("UPDATE youtube_candidatos SET status=%s WHERE symbol=%s", (status, symbol))
            conn.commit()
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::set_youtube_candidato_status]: {error}")
        finally:
            if cursor:
                cursor.close()
            conn.close()

    def load_youtube_candidatos_incomplete(self, limit: int = 5) -> list:
        """Retorna símbolos pending con campos incompletos (website/sector/market_cap nulos)."""
        conn = self._conectar(tabla="select.market")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT symbol FROM youtube_candidatos "
                "WHERE status = 'pending' "
                "AND (website IS NULL OR sector IS NULL OR market_cap IS NULL OR market_cap = 0 "
                "     OR country IS NULL OR last_price IS NULL OR last_price = 0) "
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
    ) -> None:
        """Actualiza solo los campos proporcionados (no pisa valores existentes)."""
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
        if not filas:
            return 0
        cols = (
            "account", "symbol", "fecha", "encartera", "sector", "industry", "precio",
            "eje_valor", "eje_futuro", "eje_pasado", "eje_salud", "eje_dividendo",
            "val_metodo", "val_desvio", "val_voto", "val_media", "val_cobertura", "val_motivos",
            "consenso_tag", "consenso_suma", "trailingPE", "forwardPE", "priceToBook", "trailingEps", "forwardEps",
            "dividendYield", "dividendRate", "trailingAnnualDividendRate", "payoutRatio", "returnOnEquity",
            "returnOnAssets", "operatingMargins", "revenueGrowth", "earningsGrowth", "totalDebt", "freeCashflow",
            "marketCap", "targetMeanPrice", "inst_score", "fh_count", "currency", "financialCurrency", "fx_balance",
        ) + _COLS_HISTORIA_EMPRESA
        clave = ("account", "symbol", "fecha")
        conn = self._conectar(tabla="insert.valoracion_historia")
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.executemany(
                "INSERT INTO valoracion_historia ({}) VALUES ({}) ON DUPLICATE KEY UPDATE {}".format(
                    ", ".join(cols),
                    ", ".join(["%s"] * len(cols)),
                    ", ".join(f"{c}=VALUES({c})" for c in cols if c not in clave),
                ),
                [tuple(f.get(c) for c in cols) for f in filas],
            )
            conn.commit()
            return cursor.rowcount
        except (Exception, connect.Error) as error:
            _logger.error(f"[Mysql::insert_valoracion_historia]: {error}")
            return 0
        finally:
            if cursor:
                cursor.close()
            conn.close()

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


class FinanceScreen(BDsystem):  # -------------------------------------------------------------------------------------
    """
    Operaciones DB para el módulo de Finanzas Personales.
    Tablas: fin_accounts, fin_banks, fin_transactions, fin_categories, fin_import_rules.
    """

    # Grupo de la fila (income/expense/investment/transfer): lo decide la categoría; sin categoría, t.type.
    _SQL_GRUPO = "COALESCE(c.category_type, t.type)"
    # Monto con signo dentro de su grupo: suma si la fila va en el sentido del grupo (income entra, el resto
    # sale) y resta si va en contra — un reintegro baja los gastos, un rescate baja lo invertido.
    _SQL_NETO = (
        "CASE WHEN t.type = IF(COALESCE(c.category_type, t.type) = 'income', 'income', 'expense') "
        "THEN {col} ELSE -{col} END"
    )
    # Fecha con la que la fila cuenta en el período: una cuota de tarjeta cuenta en el cierre del resumen que la
    # cobra, no en la fecha de la compra. billing_date NULL = la fecha del movimiento ya es la que corresponde.
    _SQL_FECHA = "COALESCE(t.billing_date, t.date)"
    # Primer día del mes calendario en curso: desde ahí el mes está abierto — los extractos cierran después.
    _SQL_INICIO_MES = "DATE_SUB(CURDATE(), INTERVAL DAYOFMONTH(CURDATE()) - 1 DAY)"
    # Qué puede tocar la aplicación retroactiva de una regla: lo que no tiene categoría y lo que puso otra regla.
    # Nunca lo que decidió una persona. No alcanza con excluir 'manual': hay filas con categoría puesta por SQL
    # durante el saneamiento que quedaron con classified_by en NULL, y son decisiones igual de deliberadas —
    # medidas el 2026-09-18: 37 filas, y 26 de ellas coincidían con alguna regla activa (4.156 USD expuestos
    # contra 205 USD de filas realmente sin clasificar). La condición es "tener categoría", no quién la puso.
    # Va en el SELECT de candidatos, en el UPDATE y en el preview: cuando el preview usa un predicado y el
    # UPDATE otro, la UI promete filas que después no se mueven — eso fue el bug del paso 2.0.
    _SQL_RECLASIFICABLE = (
        "(t.classified_by = 'rule' "
        "OR (t.category_id IS NULL AND COALESCE(t.classified_by, '') NOT IN ('manual', 'synthetic')))"
    )
    # Texto contra el que se evalúa el patrón de una regla: encabezado + detalle, la misma cadena que arma
    # apply_rules() al importar. El retro leía solo COALESCE(raw_description, description), y hay cuentas que
    # parten el movimiento en dos columnas con el comercio del lado del detalle — medido el 2026-09-19: 682 de
    # 1.539 filas tienen detalle, y en Santander CA/CC (el día a día) las 108 compras con débito traen el
    # encabezado 'Compra con tarjeta de debito' y el comercio solo en raw_description_detail. Contra el texto
    # viejo el patrón del comercio no coincidía nunca: la regla clasificaba bien al importar y no se aplicaba
    # hacia atrás, así que el mismo comercio había que reclasificarlo a mano mes a mes.
    # Va calificado con el alias `t` —igual que _SQL_FECHA y _SQL_RECLASIFICABLE— porque el preview cruza con
    # fin_categories y sin alias cualquier columna homónima de esa tabla haría fallar la consulta.
    _SQL_TEXTO_REGLA = (
        "TRIM(CONCAT(COALESCE(t.raw_description, t.description), ' ', COALESCE(t.raw_description_detail, '')))"
    )
    # Ventanas del flujo por categoría, en meses cerrados hacia atrás. Cuatro porque una sola no distingue el
    # gasto que subió del gasto que pasó una vez: el mes contra el año es lo que muestra la deriva.
    _FLOW_VENTANAS = (1, 3, 6, 12)
    # Tasa de retiro del número de libertad financiera: 4% anual, o sea 25 veces el gasto de un año.
    _FLOW_TASA_RETIRO = 0.04
    # Rendimiento real —ya descontada la inflación— con el que se estiman los años que faltan. 5% es el piso
    # habitual de una cartera diversificada a largo plazo; es un supuesto, no un dato de la cartera del usuario,
    # y por eso el panel lo muestra escrito al lado del número de años.
    _FREEDOM_RENDIMIENTO_REAL = 0.05
    # Horizonte para sumar las cuotas de tarjeta que faltan: el plan más largo que emite un banco local es de 24
    # cuotas, así que 120 meses alcanzan para que "pendiente" signifique todo lo pendiente y no una ventana.
    _FREEDOM_HORIZONTE_CUOTAS = 120

    def __init__(self):
        self.display = False

    def _conectar(self, tabla=None):
        return BDsystem.connect_dbase(tabla, display=self.display)

    def get_bank_credentials(self, bank_name: str) -> dict | None:
        """Retorna {login_user, login_pass} para el banco indicado (ej: 'BBVA', 'Santander')."""
        conn = self._conectar("fin_banks.select")
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT login_user, login_pass FROM fin_banks WHERE name = %s AND is_active = 1",
                (bank_name,),
            )
            row = cursor.fetchone()
            if row and row[0]:
                return {"login_user": row[0], "login_pass": row[1] or ""}
            return None
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.get_bank_credentials({bank_name})]: {e}")
            return None
        finally:
            conn.close()

    def get_accounts(self) -> list[tuple]:
        """Retorna lista de cuentas activas: (label, account_id, bank_name, account_name, short_name)."""
        conn = self._conectar("fin_accounts.select")
        try:
            cursor = conn.cursor()
            cursor.execute("""SELECT CONCAT(b.name, ' — ', a.name), a.id, b.name, a.name, a.short_name
                   FROM fin_accounts a
                   JOIN fin_banks b ON b.id = a.bank_id
                   WHERE a.is_active = 1
                   ORDER BY b.name, a.name""")
            return cursor.fetchall()
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.get_accounts()]: {e}")
            return []
        finally:
            conn.close()

    def get_account_id(self, label: str) -> int | None:
        """Resuelve account_id a partir del label 'Banco — Cuenta'."""
        parts = label.split(" — ", 1)
        if len(parts) != 2:
            return None
        conn = self._conectar("fin_accounts.select")
        try:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT a.id FROM fin_accounts a
                   JOIN fin_banks b ON b.id = a.bank_id
                   WHERE b.name = %s AND a.name = %s""",
                (parts[0], parts[1]),
            )
            row = cursor.fetchone()
            return row[0] if row else None
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.get_account_id()]: {e}")
            return None
        finally:
            conn.close()

    def get_coverage(self) -> list[dict]:
        """
        Estado de carga de cada cuenta activa: último movimiento real, días de atraso, próximo cierre y semáforo.
        Las filas sintéticas (Binance, fecha fin de mes) no cuentan como dato cargado.
        En una tarjeta el atraso no se mide en días sino contra el cierre: si el próximo cierre ya pasó,
        falta el resumen que cerró.
        """
        conn = self._conectar("fin_accounts.coverage")
        try:
            cursor = conn.cursor()
            cursor.execute("""SELECT CONCAT(b.name, ' — ', a.name), a.type, MAX(t.date),
                          DATEDIFF(CURDATE(), MAX(t.date)), cc.next_closing,
                          CASE WHEN MAX(t.date) IS NULL THEN 'sin_datos'
                               WHEN a.type = 'credit' AND cc.next_closing IS NOT NULL
                                    THEN IF(cc.next_closing < CURDATE(), 'atraso', 'ok')
                               WHEN DATEDIFF(CURDATE(), MAX(t.date)) > 35 THEN 'atraso'
                               WHEN DATEDIFF(CURDATE(), MAX(t.date)) > 28 THEN 'aviso'
                               ELSE 'ok' END
                   FROM fin_accounts a
                   JOIN fin_banks b ON b.id = a.bank_id
                   LEFT JOIN (SELECT account_id, MAX(next_closing_date) AS next_closing
                                FROM fin_card_cycles GROUP BY account_id) cc ON cc.account_id = a.id
                   LEFT JOIN fin_transactions t ON t.account_id = a.id
                                               AND COALESCE(t.classified_by, '') <> 'synthetic'
                                               AND t.date <= CURDATE()
                   WHERE a.is_active = 1
                   GROUP BY a.id, b.name, a.name, a.type, cc.next_closing
                   ORDER BY MAX(t.date) IS NULL DESC, DATEDIFF(CURDATE(), MAX(t.date)) DESC""")
            return [
                {
                    "account": row[0],
                    "type": row[1],
                    "last_date": row[2],
                    "days": row[3],
                    "next_closing": row[4],
                    "status": row[5],
                }
                for row in cursor.fetchall()
            ]
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.get_coverage()]: {e}")
            return []
        finally:
            conn.close()

    def get_installments_pending(self, months: int = 6, account_ids: list[int] | None = None) -> list[dict]:
        """
        Cuotas de planes vigentes que todavía no aparecieron en ningún resumen, proyectadas hacia adelante.

        Un plan se identifica por (cuenta, comprobante, total de cuotas): el comprobante es estable, la descripción
        no —el mismo plan llega escrito distinto en cada resumen y agrupar por texto lo parte en dos—. Pendientes
        son las cuotas posteriores a la última cargada, una por mes desde su cobro. No hay doble conteo con los
        KPIs: lo ya facturado queda del lado de `ult_cuota` y la proyección arranca recién después.

        El monto en USD es el de la última cuota conocida. En un plan en pesos la cuota es fija en ARS, así que su
        equivalente en dólares baja con el tipo de cambio: la proyección queda del lado caro, nunca del barato.

        Una cuota proyectada con período anterior al mes en curso no es un error de cálculo — es un resumen que
        todavía no llegó, el mismo hueco que marca `get_coverage()`.
        """
        clause, extra = self._ids_clause(account_ids)
        hoy = datetime.now()
        tope = hoy.year * 12 + hoy.month - 1 + months

        conn = self._conectar("fin_transactions.installments")
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"""SELECT CONCAT(b.name, ' — ', a.name), a.type, MAX(t.raw_description), p.ult_cuota,
                           p.installment_total, MAX({self._SQL_FECHA}), MAX(t.amount), t.currency,
                           MAX(t.amount_usdt)
                   FROM (SELECT t.account_id,
                                COALESCE(NULLIF(t.comprobante, ''), t.raw_description) AS plan_key,
                                t.installment_total, MAX(t.installment_current) AS ult_cuota
                           FROM fin_transactions t
                           WHERE t.installment_current IS NOT NULL AND t.installment_total > 1 {clause}
                           GROUP BY t.account_id, plan_key, t.installment_total
                           HAVING ult_cuota < t.installment_total) p
                   JOIN fin_transactions t ON t.account_id = p.account_id
                                          AND COALESCE(NULLIF(t.comprobante, ''), t.raw_description) = p.plan_key
                                          AND t.installment_total = p.installment_total
                                          AND t.installment_current = p.ult_cuota
                   JOIN fin_accounts a ON a.id = p.account_id
                   JOIN fin_banks b ON b.id = a.bank_id
                   GROUP BY p.account_id, p.plan_key, p.installment_total, p.ult_cuota, b.name, a.name, a.type,
                            t.currency""",
                extra,
            )
            filas = []
            for cuenta, tipo, desc, ult_cuota, total, ult_cobro, monto, moneda, usdt in cursor.fetchall():
                if not ult_cobro:
                    continue
                base = ult_cobro.year * 12 + ult_cobro.month - 1
                for k in range(1, int(total) - int(ult_cuota) + 1):
                    idx = base + k
                    if idx > tope:
                        break
                    filas.append(
                        {
                            "period": f"{idx // 12:04d}-{idx % 12 + 1:02d}",
                            "account": cuenta,
                            "type": tipo or "",
                            "description": desc or "",
                            "installment": f"{int(ult_cuota) + k}/{int(total)}",
                            "amount": float(monto or 0),
                            "currency": moneda or "",
                            "usdt": float(usdt or 0),
                        }
                    )
            filas.sort(key=lambda r: (r["period"], -r["usdt"]))
            return filas
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.get_installments_pending()]: {e}")
            return []
        finally:
            conn.close()

    @staticmethod
    def _ids_clause(account_ids: list[int] | None) -> tuple[str, list]:
        """Helper: genera cláusula WHERE y params para filtro por lista de account_ids."""
        if not account_ids:
            return "", []
        placeholders = ",".join(["%s"] * len(account_ids))
        return f"AND t.account_id IN ({placeholders})", list(account_ids)

    def sync_binance_investment(self, year: int, month: int) -> dict:
        """
        Calcula el USDT neto retenido en Binance para el mes dado y hace upsert
        de una transacción sintética (classified_by='synthetic') con category_type='investment'.
        Fórmula: Compra USDT − Venta USDT USD − Remesa VES − Remesa Pay.
        Llama automáticamente desde load() de C2C y Pay, y desde save_rule() si afecta USDT.
        """
        from calendar import monthrange
        from datetime import date as _date
        from decimal import Decimal

        last_day = monthrange(year, month)[1]
        date_from = _date(year, month, 1)
        date_to = _date(year, month, last_day)
        comprobante = f"BINANCE-INV-{year:04d}-{month:02d}"

        conn = self._conectar("sync_binance_investment")
        try:
            cur = conn.cursor()
            cur.execute("SELECT id FROM fin_accounts WHERE account_ref='BINANCE-USDT' AND is_active=1")
            row = cur.fetchone()
            if not row:
                return {"net_usdt": 0, "action": "no_account"}
            account_id = row[0]

            cur.execute("SELECT id FROM fin_categories WHERE name='Retención USDT'")
            row = cur.fetchone()
            if not row:
                return {"net_usdt": 0, "action": "no_category"}
            retention_cat_id = row[0]

            cur.execute(
                """SELECT
                       COALESCE(SUM(CASE WHEN type='income'  THEN amount ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN type='expense' THEN amount ELSE 0 END), 0)
                   FROM fin_transactions
                   WHERE account_id=%s AND currency='USDT'
                     AND date BETWEEN %s AND %s
                     AND (classified_by IS NULL OR classified_by != 'synthetic')""",
                (account_id, date_from, date_to),
            )
            income, expense = cur.fetchone()
            net = round(float(income) - float(expense), 8)

            cur.execute(
                "SELECT id FROM fin_transactions WHERE comprobante=%s AND account_id=%s",
                (comprobante, account_id),
            )
            existing = cur.fetchone()

            if net <= 0:
                if existing:
                    cur.execute("DELETE FROM fin_transactions WHERE id=%s", (existing[0],))
                    conn.commit()
                return {"net_usdt": net, "action": "deleted"}

            if existing:
                cur.execute(
                    "UPDATE fin_transactions SET amount=%s, amount_usdt=%s, date=%s, category_id=%s " "WHERE id=%s",
                    (Decimal(str(net)), Decimal(str(net)), date_to, retention_cat_id, existing[0]),
                )
                action = "updated"
            else:
                cur.execute(
                    """INSERT INTO fin_transactions
                           (date, type, amount, currency, amount_usdt, category_id, account_id,
                            description, raw_description, raw_description_detail,
                            comprobante, classified_by)
                       VALUES (%s,'expense',%s,'USDT',%s,%s,%s,%s,%s,'',%s,'synthetic')""",
                    (
                        date_to,
                        Decimal(str(net)),
                        Decimal(str(net)),
                        retention_cat_id,
                        account_id,
                        f"USDT retenido {year}-{month:02d}",
                        "BINANCE RETENCION USDT",
                        comprobante,
                    ),
                )
                action = "inserted"

            conn.commit()
            cur.close()
            return {"net_usdt": net, "action": action}
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.sync_binance_investment()]: {e}")
            return {"net_usdt": 0, "action": "error"}
        finally:
            conn.close()

    def get_kpis(self, date_from: str, date_to: str, account_ids: list[int] | None = None) -> dict:
        """
        Retorna KPIs del período en USD equivalente, más el subtotal en pesos de las filas en ARS.
        Montos con el signo de _SQL_NETO: un reintegro baja los gastos, un rescate baja lo invertido.
          ingresos, gastos, invertido (neto) — suscripto / rescatado son los brutos de inversión.
        account_ids: None=todas, []=ninguna, [1,2,...]=filtro.
        """
        clause, extra = self._ids_clause(account_ids)
        params = [date_from, date_to] + extra
        grupo = self._SQL_GRUPO
        neto_usd = self._SQL_NETO.format(col="t.amount_usdt")
        neto_ars = self._SQL_NETO.format(col="IF(t.currency = 'ARS', t.amount, 0)")

        conn = self._conectar("fin_transactions.kpis")
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"""SELECT
                       COALESCE(SUM(CASE WHEN {grupo} = 'income'     THEN {neto_usd} ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN {grupo} = 'expense'    THEN {neto_usd} ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN {grupo} = 'investment' THEN {neto_usd} ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN {grupo} = 'income'     THEN {neto_ars} ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN {grupo} = 'expense'    THEN {neto_ars} ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN {grupo} = 'investment' THEN {neto_ars} ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN {grupo} = 'investment' AND t.type = 'expense' THEN t.amount_usdt END), 0),
                       COALESCE(SUM(CASE WHEN {grupo} = 'investment' AND t.type = 'income'  THEN t.amount_usdt END), 0)
                   FROM fin_transactions t
                   LEFT JOIN fin_categories c ON c.id = t.category_id
                   WHERE {self._SQL_FECHA} BETWEEN %s AND %s {clause}""",
                params,
            )
            row = cursor.fetchone()
            if row:
                return {
                    "ingresos": float(row[0]),  # USD equivalente — coincide con categorías
                    "gastos": float(row[1]),  # USD equivalente — coincide con categorías
                    "invertido": float(row[2]),  # USD neto: suscripto − rescatado, puede ser negativo
                    "ingresos_ars": float(row[3]),  # subtotal ARS pesos
                    "gastos_ars": float(row[4]),  # subtotal ARS pesos
                    "invertido_ars": float(row[5]),  # subtotal ARS pesos, neto
                    "suscripto": float(row[6]),  # USD bruto que salió a inversión
                    "rescatado": float(row[7]),  # USD bruto que volvió de inversión
                }
            return {}
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.get_kpis()]: {e}")
            return {}
        finally:
            conn.close()

    def _get_categories_by_type(
        self, cat_type: str, date_from: str, date_to: str, account_ids: list[int] | None = None
    ) -> list[dict]:
        """Agrupa por categoría las filas del grupo cat_type, con el signo de _SQL_NETO.
        pct sale de la suma de valores absolutos: conserva el signo y sirve de escala para la barra."""
        clause, extra = self._ids_clause(account_ids)
        params = [cat_type, date_from, date_to] + extra
        neto_usd = self._SQL_NETO.format(col="t.amount_usdt")
        neto_monto = self._SQL_NETO.format(col="t.amount")

        conn = self._conectar("fin_transactions.categories")
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"""SELECT
                       COALESCE(c.name, 'Sin categoría'),
                       COALESCE(SUM({neto_usd}), SUM({neto_monto})) AS total_usdt
                   FROM fin_transactions t
                   LEFT JOIN fin_categories c ON c.id = t.category_id
                   WHERE {self._SQL_GRUPO} = %s
                     AND {self._SQL_FECHA} BETWEEN %s AND %s {clause}
                   GROUP BY c.name
                   ORDER BY total_usdt DESC""",
                params,
            )
            rows = cursor.fetchall()
            total = sum(abs(float(r[1])) for r in rows) or 1
            return [{"name": r[0], "total": float(r[1]), "pct": float(r[1]) / total * 100} for r in rows]
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen._get_categories_by_type({cat_type})]: {e}")
            return []
        finally:
            conn.close()

    def get_categories_expense(self, date_from: str, date_to: str, account_ids: list[int] | None = None) -> list[dict]:
        return self._get_categories_by_type("expense", date_from, date_to, account_ids)

    def get_categories_income(self, date_from: str, date_to: str, account_ids: list[int] | None = None) -> list[dict]:
        return self._get_categories_by_type("income", date_from, date_to, account_ids)

    def get_categories_transfer(self, date_from: str, date_to: str, account_ids: list[int] | None = None) -> list[dict]:
        return self._get_categories_by_type("transfer", date_from, date_to, account_ids)

    def get_categories_investment(
        self, date_from: str, date_to: str, account_ids: list[int] | None = None
    ) -> list[dict]:
        return self._get_categories_by_type("investment", date_from, date_to, account_ids)

    def get_monthly_evolution(self, months: int = 6, account_ids: list[int] | None = None) -> list[dict]:
        """
        Retorna los últimos N meses calendario enteros (el en curso incluido) con ingresos, gastos e invertido neto
        en USD (signo de _SQL_NETO). Cada fila cuenta desde el tracked_since de su cuenta: antes de esa fecha solo hay
        escombro de cuotas viejas y meses a medias. en_curso marca el mes abierto, que no es comparable con el resto.
        """
        clause, extra = self._ids_clause(account_ids)
        grupo = self._SQL_GRUPO
        neto_usd = self._SQL_NETO.format(col="t.amount_usdt")
        conn = self._conectar("fin_transactions.evolution")
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"""SELECT
                        YEAR({self._SQL_FECHA})  AS yr,
                        MONTH({self._SQL_FECHA}) AS mo,
                        COALESCE(SUM(CASE WHEN {grupo} = 'income'     THEN {neto_usd} ELSE 0 END), 0),
                        COALESCE(SUM(CASE WHEN {grupo} = 'expense'    THEN {neto_usd} ELSE 0 END), 0),
                        COALESCE(SUM(CASE WHEN {grupo} = 'investment' THEN {neto_usd} ELSE 0 END), 0),
                        MAX({self._SQL_FECHA}) >= {self._SQL_INICIO_MES}
                    FROM fin_transactions t
                    JOIN fin_accounts a ON a.id = t.account_id
                    LEFT JOIN fin_categories c ON c.id = t.category_id
                    WHERE {self._SQL_FECHA} >= a.tracked_since
                      AND {self._SQL_FECHA} >= DATE_SUB({self._SQL_INICIO_MES}, INTERVAL %s MONTH) {clause}
                    GROUP BY yr, mo
                    ORDER BY yr, mo""",
                [months - 1] + extra,
            )
            _MESES = ["", "Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
            return [
                {
                    "year": int(r[0]),
                    "month": int(r[1]),
                    "label": _MESES[int(r[1])],
                    "ingresos": float(r[2]),
                    "gastos": float(r[3]),
                    "invertido": float(r[4]),
                    "en_curso": bool(r[5]),
                }
                for r in cursor.fetchall()
            ]
        except (Exception, connect.Error) as e:
            print(f"[Mysql::FinanceScreen.get_monthly_evolution()]: {e}")
            return []
        finally:
            conn.close()

    def get_category_flow(self, account_ids: list[int] | None = None, interes_margen: dict | None = None) -> dict:
        """
        Flujo por categoría en las ventanas de _FLOW_VENTANAS, como promedio mensual en USD (signo de _SQL_NETO).

        El mes en curso no entra en ninguna ventana: está abierto y arrastra el promedio para abajo. El divisor de
        cada ventana es la cantidad de meses **con movimiento** que caen dentro, no los meses del calendario — con
        tracked_since en enero, dividir el año por 12 inventa meses baratos que no existen (el borde de atrás del
        paso 1.4). La ventana de un mes es el último mes cerrado, sin promediar.

        @param interes_margen: serie {"YYYY-MM": usd} de PlanInversion.get_interes_margen(). Llega por parámetro
            porque vive en `extractos`, que es de la cartera: el panel coordina las dos clases igual que para el
            capital del progreso. Entra como una categoría más del costo de vida.
        Retorna {"ventanas": [{label, divisor}], "rows": [{tipo, clase, categoria, promedios}], "totales": {...}}.
        Las claves de "totales" traen una lista con un valor por ventana, en el orden de _FLOW_VENTANAS.
        """

        def _promedios(por_mes: dict) -> list:
            return [sum(por_mes.get(m, 0.0) for m in v["meses"]) / v["divisor"] for v in ventanas]

        def _total(filtro) -> list:
            return [sum(r["promedios"][i] for r in rows if filtro(r)) for i in range(len(ventanas))]

        clause, extra = self._ids_clause(account_ids)
        neto_usd = self._SQL_NETO.format(col="t.amount_usdt")
        ahora = datetime.now()
        etiquetas, yr, mo = [], ahora.year, ahora.month
        for _ in range(max(self._FLOW_VENTANAS)):
            mo -= 1
            if mo == 0:
                yr, mo = yr - 1, 12
            etiquetas.append(f"{yr:04d}-{mo:02d}")

        conn = self._conectar("fin_transactions.flow")
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"""SELECT
                        {self._SQL_GRUPO},
                        COALESCE(c.expense_class, ''),
                        COALESCE(c.name, 'Sin categoría'),
                        CONCAT(YEAR({self._SQL_FECHA}), '-', LPAD(MONTH({self._SQL_FECHA}), 2, '0')),
                        COALESCE(SUM({neto_usd}), 0)
                    FROM fin_transactions t
                    JOIN fin_accounts a ON a.id = t.account_id
                    LEFT JOIN fin_categories c ON c.id = t.category_id
                    WHERE {self._SQL_FECHA} >= a.tracked_since
                      AND {self._SQL_FECHA} <  {self._SQL_INICIO_MES}
                      AND {self._SQL_FECHA} >= DATE_SUB({self._SQL_INICIO_MES}, INTERVAL %s MONTH) {clause}
                    GROUP BY 1, 2, 3, 4""",
                [max(self._FLOW_VENTANAS)] + extra,
            )
            datos, meses_con_dato = {}, set()
            for tipo, clase, categoria, mes, usd in cursor.fetchall():
                datos.setdefault((tipo or "", clase, categoria), {})[mes] = float(usd)
                meses_con_dato.add(mes)

            # El interés de margen no pasa por ninguna cuenta bancaria —el broker lo cobra contra el saldo—, así
            # que no está en fin_transactions y se agrega como una fila más. No suma a meses_con_dato a propósito:
            # los extractos empiezan antes que la carga de Finanzas y correr el divisor diluiría todo lo demás.
            serie = {m: v for m, v in (interes_margen or {}).items() if m in meses_con_dato}
            if serie:
                fila = datos.setdefault(("expense", "fixed", "Intereses de margen"), {})
                for mes, usd in serie.items():
                    fila[mes] = fila.get(mes, 0.0) + usd

            ventanas = []
            for n in self._FLOW_VENTANAS:
                meses = etiquetas[:n]
                ventanas.append(
                    {
                        "label": "1Y" if n == 12 else f"{n}M",
                        "meses": meses,
                        "divisor": len([m for m in meses if m in meses_con_dato]) or 1,
                    }
                )

            rows = [
                {"tipo": t, "clase": cl, "categoria": cat, "promedios": _promedios(por_mes)}
                for (t, cl, cat), por_mes in datos.items()
            ]
            orden = self._FLOW_VENTANAS.index(6)
            rows.sort(key=lambda r: (r["tipo"], -abs(r["promedios"][orden])))

            ingreso = _total(lambda r: r["tipo"] == "income")
            gasto = _total(lambda r: r["tipo"] == "expense")
            costo_vida = _total(lambda r: r["tipo"] == "expense" and r["clase"] in ("fixed", "variable"))
            return {
                "ventanas": [{"label": v["label"], "divisor": v["divisor"]} for v in ventanas],
                "rows": rows,
                "totales": {
                    "ingreso": ingreso,
                    "gasto": gasto,
                    "costo_vida": costo_vida,
                    "extraordinario": _total(lambda r: r["tipo"] == "expense" and r["clase"] == "extraordinary"),
                    "sin_clase": _total(lambda r: r["tipo"] == "expense" and not r["clase"]),
                    "inversion": _total(lambda r: r["tipo"] == "investment"),
                    "ahorro": [ingreso[i] - gasto[i] for i in range(len(ventanas))],
                    "tasa_ahorro": [
                        (ingreso[i] - gasto[i]) / ingreso[i] * 100 if ingreso[i] else 0.0
                        for i in range(len(ventanas))
                    ],
                    "numero": [c * 12 / self._FLOW_TASA_RETIRO for c in costo_vida],
                },
            }
        except (Exception, connect.Error) as e:
            print(f"[Mysql::FinanceScreen.get_category_flow()]: {e}")
            return {}
        finally:
            conn.close()

    def get_freedom_progress(
        self, numero: float, ahorro: float, capital_invertido: float, valor_mercado: float,
        deuda_inversion: float = 0.0, account_ids: list[int] | None = None,
    ) -> dict:
        """
        Cuánto del número de libertad financiera está cubierto hoy, y cuántos años faltan al ritmo de ahorro.

        El objetivo lo calcula get_category_flow() desde el gasto; acá se mide el **avance**, que no sale de
        fin_transactions sino de la cartera: `capital_invertido` y `valor_mercado` son total_costo_base y
        total_mercado de PlanInversion.get_totales_inversiones() - el panel los pasa porque la tabla `inversion`
        es de otro dominio y este módulo no tiene por qué consultarla.

        **La base del avance es el capital invertido, no el valor de mercado.** Decisión del usuario del
        2026-09-20, que revierte el criterio con el que se cerró el paso 4.4: está en etapa de acumulación y no
        piensa retirar, así que gestiona contra lo que controla -lo aportado-, igual que su plan de inversión
        (`trazaplan.tinversion`). El costo de esa elección está medido: el 4% del número se retira del valor de
        mercado, y el 2026-09-20 la cartera valía 0,73 de lo aportado (79.713 -> 57.847; Stock 0,71, Crypto 0,62,
        BBVA.ARS 0,98, con `unrealizedpnl` cuadrando la brecha al centavo). Con esta base el avance da ~3 puntos
        más y los años ~2 menos que a mercado. Por eso se devuelve `k_mercado` y el panel lo escribe al lado: un
        solo valor, con la brecha a la vista.

        Lo que descuenta, y por qué: la deuda de inversión —margen de IB más préstamo flexible de Binance—
        porque comprado con plata prestada no es capital propio y su costo base entra en `costobase` igual que el
        resto; y las cuotas de tarjeta que todavía no vencieron, que son consumo ya hecho esperando su resumen.
        Reutiliza get_installments_pending() con un horizonte largo para que "pendiente" sea todo lo pendiente.
        La deuda la pasa el panel desde `DataHub` —la misma fuente que la barra `Deuda Total`— y no desde
        `inversion.deuda`, que daba 411 contra los 6.900 reales (corregido el 2026-09-20).

        **El saldo del préstamo bancario no está en ninguna tabla `fin_*`** -solo se ven las cuotas ya cobradas-,
        así que lo que devuelve es un TECHO por dos motivos a la vez: ese saldo sin restar y la base en aportes.
        Se informa con `techo=True` en vez de esconderlo, porque un porcentaje de avance optimista es peor que
        ninguno (paso 4.4 / 1.7).

        Los años salen de la anualidad con capital inicial, no de dividir el faltante por el ahorro: el capital
        ya invertido también rinde. FV = P(1+r)^n + PMT((1+r)^n - 1)/r, resuelta en n. El rendimiento es un
        supuesto (_FREEDOM_RENDIMIENTO_REAL), no una medición de la cartera.
        """
        cuotas = sum(f["usdt"] for f in self.get_installments_pending(self._FREEDOM_HORIZONTE_CUOTAS, account_ids))
        neto = capital_invertido - abs(deuda_inversion) - cuotas
        faltante = max(numero - neto, 0.0)
        r = (1 + self._FREEDOM_RENDIMIENTO_REAL) ** (1 / 12) - 1
        anios = 0.0
        if faltante > 0 and ahorro > 0:
            anios = math.log((numero * r + ahorro) / (neto * r + ahorro)) / math.log(1 + r) / 12
        return {
            "capital_invertido": capital_invertido,
            "valor_mercado": valor_mercado,
            "k_mercado": valor_mercado / capital_invertido if capital_invertido else 0.0,
            "deuda_inversion": abs(deuda_inversion),
            "cuotas_pendientes": cuotas,
            "neto": neto,
            "numero": numero,
            "faltante": faltante,
            "progreso_pct": neto / numero * 100 if numero else 0.0,
            "anios": anios,
            "rendimiento": self._FREEDOM_RENDIMIENTO_REAL,
            "techo": True,
        }

    def get_transactions(
        self, date_from: str, date_to: str, account_ids: list[int] | None = None, limit: int = 200,
        sin_categoria: bool = False,
    ) -> list[dict]:
        """
        Retorna últimas transacciones del período.
        Resultado: [{"date", "type", "amount", "currency", "description", "category", "account"}, ...]

        `sin_categoria` cambia el criterio: trae lo que no tiene categoría de cualquier mes e ignora el
        período. El panel muestra un mes por vez, así que una fila sin clasificar de un mes viejo no
        se ve desde ningún lado y no hay forma de corregirla sin adivinar el mes — medido el
        2026-09-26: 3 filas repartidas en 2025-12, 2026-05 y 2026-07, las tres invisibles.
        """
        clause, extra = self._ids_clause(account_ids)
        if sin_categoria:
            filtro, params = "t.category_id IS NULL", extra + [limit]
        else:
            filtro, params = f"{self._SQL_FECHA} BETWEEN %s AND %s", [date_from, date_to] + extra + [limit]

        conn = self._conectar("fin_transactions.select")
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"""SELECT
                       t.id, {self._SQL_FECHA}, t.type, t.amount, t.currency,
                       COALESCE(t.description, t.raw_description),
                       COALESCE(c.name, 'Sin categoría'),
                       t.category_id,
                       CONCAT(a.name,
                              IF(a.account_number_last4 IS NOT NULL,
                                 CONCAT(' ****', a.account_number_last4), ''))
                   FROM fin_transactions t
                   LEFT JOIN fin_categories c ON c.id = t.category_id
                   LEFT JOIN fin_accounts   a ON a.id = t.account_id
                   LEFT JOIN fin_banks      b ON b.id = a.bank_id
                   WHERE {filtro} {clause}
                   ORDER BY {self._SQL_FECHA} DESC
                   LIMIT %s""",
                params,
            )
            return [
                {
                    "txn_id": r[0],
                    "date": str(r[1]),
                    "type": r[2],
                    "amount": float(r[3]),
                    "currency": r[4],
                    "description": r[5],
                    "category": r[6],
                    "category_id": r[7],
                    "account": r[8],
                }
                for r in cursor.fetchall()
            ]
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.get_transactions()]: {e}")
            return []
        finally:
            conn.close()

    def get_categories(self) -> list[tuple]:
        """Retorna todas las categorías activas: [(id, name, category_type), ...]."""
        conn = self._conectar("fin_categories.select")
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT id, name, category_type FROM fin_categories ORDER BY name")
            return cursor.fetchall()
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.get_categories()]: {e}")
            return []
        finally:
            conn.close()

    def add_category(self, name: str, category_type: str) -> tuple[bool, str]:
        """Inserta una nueva categoría. Retorna (ok, mensaje)."""
        name = name.strip()
        if not name:
            return False, "El nombre no puede estar vacío."
        conn = self._conectar("fin_categories.insert")
        try:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO fin_categories (name, category_type) VALUES (%s, %s)",
                (name, category_type),
            )
            conn.commit()
            return True, f"Categoría '{name}' creada."
        except (Exception, connect.Error) as e:
            return False, str(e)
        finally:
            conn.close()

    def delete_category(self, cat_id: int) -> tuple[bool, str]:
        """Elimina categoría si no tiene transacciones asociadas. Retorna (ok, mensaje)."""
        conn = self._conectar("fin_categories.delete")
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM fin_transactions WHERE category_id=%s", (cat_id,))
            count = cursor.fetchone()[0]
            if count > 0:
                return (
                    False,
                    f"No se puede eliminar: tiene {count} transacción{'es' if count > 1 else ''} asignada{'s' if count > 1 else ''}.",
                )
            cursor.execute("DELETE FROM fin_categories WHERE id=%s", (cat_id,))
            conn.commit()
            return True, "Categoría eliminada."
        except (Exception, connect.Error) as e:
            return False, str(e)
        finally:
            conn.close()

    def get_last_loaded_period(self) -> tuple[int, int]:
        """
        Retorna (mes, año) del último mes con movimiento real anterior al mes en curso. El mes en curso nunca abre el
        panel: sus extractos todavía no cerraron y mostraba gasto 0 como si fuera el mes. Las filas sintéticas de
        Binance (fecha fin de mes) no cuentan como dato cargado, igual que en get_coverage().
        """
        conn = self._conectar("fin_transactions.last_period")
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"SELECT YEAR(MAX({self._SQL_FECHA})), MONTH(MAX({self._SQL_FECHA})) FROM fin_transactions t "
                f"WHERE {self._SQL_FECHA} < {self._SQL_INICIO_MES} AND COALESCE(t.classified_by, '') <> 'synthetic'"
            )
            row = cursor.fetchone()
            if row and row[0]:
                return int(row[1]), int(row[0])
        except (Exception, connect.Error):
            pass
        finally:
            conn.close()
        from datetime import datetime as _dt

        now = _dt.now()
        return now.month, now.year

    def get_tasa(self, currency: str, fecha) -> float | None:
        """Devuelve tasa fiat→USDT más cercana a fecha desde booktrading.
        USD → 1.0 directo. ARS/VES → busca en booktrading por categoria."""
        if currency == "USD":
            return 1.0
        categoria = {"ARS": "ARS", "VES": "VES"}.get(currency)
        if not categoria:
            return None
        conn = self._conectar("booktrading.tasa")
        try:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT preciotrans FROM booktrading
                   WHERE categoria=%s AND simbolo='USDT' AND preciotrans > 0
                   ORDER BY ABS(TIMESTAMPDIFF(SECOND, fechahora, %s))
                   LIMIT 1""",
                (categoria, fecha),
            )
            row = cursor.fetchone()
            return float(row[0]) if row else None
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.get_tasa()]: {e}")
            return None
        finally:
            conn.close()

    def update_txn_category(self, txn_id: int, category_id: int | None) -> bool:
        """Actualiza la categoría de una transacción. Retorna True si tuvo efecto."""
        conn = self._conectar("fin_transactions.update")
        try:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE fin_transactions SET category_id=%s, classified_by='manual' WHERE id=%s",
                (category_id, txn_id),
            )
            conn.commit()
            return cursor.rowcount == 1
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.update_txn_category()]: {e}")
            return False
        finally:
            conn.close()

    def update_txn_date(self, txn_id: int, new_date: str) -> bool:
        """Corrige la fecha de una transacción (desfase banco vs operación). Retorna True si tuvo efecto."""
        conn = self._conectar("fin_transactions.update_date")
        try:
            cursor = conn.cursor()
            cursor.execute("UPDATE fin_transactions SET date=%s WHERE id=%s", (new_date, txn_id))
            conn.commit()
            return cursor.rowcount == 1
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.update_txn_date()]: {e}")
            return False
        finally:
            conn.close()

    def save_rule(
        self, pattern: str, match_type: str, category_id: int, priority: int = 50, incluir_manual: bool = False
    ) -> bool:
        """
        Inserta o actualiza una regla en fin_import_rules (creada por el usuario).
        priority=50 → reglas de usuario tienen mayor precedencia que las del sistema (100).
        Luego aplica retroactivamente la regla a las transacciones que coincidan y que el usuario no haya
        clasificado a mano, para que el aprendizaje tenga efecto inmediato en el historial.
        Retorna True si se insertó o actualizó.

        Qué puede tocar el retro lo define `_SQL_RECLASIFICABLE`, el mismo predicado en el SELECT, en el UPDATE
        y en el preview. Antes eran dos distintos: el SELECT traía `classified_by IS NULL` y el UPDATE filtraba
        `!= 'manual'`, que en SQL es NULL para esas mismas filas y las descartaba todas.

        Sobre qué texto se evalúa el patrón lo define `_SQL_TEXTO_REGLA`: encabezado + detalle, la misma cadena
        que arma `apply_rules()` al importar. Cuando el import y el retro leen textos distintos, una regla que
        clasifica bien la fila nueva no se aplica a las viejas.

        `incluir_manual=True` pisa también lo que clasificó una persona. El caso real es corregir un manual
        equivocado: el combo del popup cambiaba la categoría con la rueda del mouse, así que hay filas en una
        categoría que nadie eligió. Nunca toca 'synthetic' — esas son filas calculadas, no decisiones.
        """
        # Qué se puede tocar: lo de siempre, o todo lo que no sea sintético cuando el usuario pide unificar.
        predicado = (
            "COALESCE(t.classified_by, '') <> 'synthetic'" if incluir_manual else self._SQL_RECLASIFICABLE
        )

        conn = self._conectar("fin_import_rules.upsert")
        try:
            cursor = conn.cursor()
            cursor.execute(
                """INSERT INTO fin_import_rules
                       (pattern, match_type, category_id, priority, created_by)
                   VALUES (%s, %s, %s, %s, 'user')
                   ON DUPLICATE KEY UPDATE
                       category_id = VALUES(category_id),
                       priority    = VALUES(priority),
                       is_active   = 1,
                       created_by  = 'user'""",
                (pattern.strip(), match_type, category_id, priority),
            )
            conn.commit()
            inserted = cursor.rowcount >= 1

            # ── aplicación retroactiva ────────────────────────────────────────
            cursor.execute(f"SELECT t.id, {self._SQL_TEXTO_REGLA} FROM fin_transactions t WHERE {predicado}")
            candidates = cursor.fetchall()

            p = pattern.strip()
            matched_ids = [txn_id for txn_id, desc in candidates if self._match_pattern(desc, p, match_type)]

            if matched_ids:
                placeholders = ",".join(["%s"] * len(matched_ids))
                cursor.execute(
                    f"UPDATE fin_transactions t SET t.category_id=%s, t.classified_by='rule' "
                    f"WHERE t.id IN ({placeholders}) AND {predicado}",
                    [category_id] + matched_ids,
                )
                conn.commit()

                # Si alguna transacción USDT fue afectada, recalcular inversión por mes
                id_pl = ",".join(["%s"] * len(matched_ids))
                cursor.execute(
                    f"SELECT DISTINCT YEAR(date), MONTH(date) FROM fin_transactions "
                    f"WHERE id IN ({id_pl}) AND currency='USDT'",
                    matched_ids,
                )
                usdt_months = cursor.fetchall()

            for year, month in (usdt_months if matched_ids else []):
                self.sync_binance_investment(year, month)

            return inserted
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.save_rule()]: {e}")
            return False
        finally:
            conn.close()

    def save_rule_preview(self, pattern: str, match_type: str) -> dict:
        """
        Devuelve qué haría la regla antes de guardarla: cuántas filas movería y desde qué categorías, cuántas no
        puede tocar porque las clasificó una persona, y el detalle de todas las que coinciden con fecha y monto.
        `detalle[*]["manual"]` marca las que solo se mueven con `incluir_manual=True`, para que la UI pueda mostrar
        el mismo listado con y sin la casilla tildada sin volver a consultar.

        Reemplaza un conteo suelto que además mentía: el label del popup decía "clasificará N transacciones sin
        categoría" cuando el retro también mueve las que tienen categoría puesta por otra regla. En el caso
        testigo eran 16 filas en 'Otros gastos' que el texto no mencionaba — aplicar así es aplicar a ciegas.
        El detalle con fecha y monto está porque el usuario reconoce el movimiento por la compra, no por el texto
        del resumen.

        Usa el mismo predicado y el mismo texto que `save_rule()`: el preview describe exactamente lo que se mueve.
        """
        vacio = {"mueve": [], "no_toca": [], "detalle": [], "total_mueve": 0, "total_no_toca": 0}
        p = pattern.strip()
        if not p or not match_type:
            return vacio

        conn = self._conectar("fin_import_rules.preview")
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"SELECT {self._SQL_TEXTO_REGLA}, {self._SQL_FECHA}, t.amount, t.currency, "
                f"COALESCE(c.name, '(sin categoria)'), CASE WHEN {self._SQL_RECLASIFICABLE} THEN 1 ELSE 0 END "
                "FROM fin_transactions t LEFT JOIN fin_categories c ON c.id = t.category_id"
            )
            mueve, no_toca, detalle = {}, {}, []
            for texto, fecha, monto, moneda, categoria, reclasificable in cursor.fetchall():
                if not self._match_pattern(texto, p, match_type):
                    continue
                destino = mueve if reclasificable else no_toca
                destino[categoria] = destino.get(categoria, 0) + 1
                detalle.append(
                    {
                        "fecha": fecha,
                        "monto": monto,
                        "moneda": moneda,
                        "categoria": categoria,
                        "texto": texto,
                        "manual": not reclasificable,
                    }
                )
            detalle.sort(key=lambda r: r["fecha"], reverse=True)
            return {
                "mueve": sorted(mueve.items(), key=lambda kv: -kv[1]),
                "no_toca": sorted(no_toca.items(), key=lambda kv: -kv[1]),
                "detalle": detalle,
                "total_mueve": sum(mueve.values()),
                "total_no_toca": sum(no_toca.values()),
            }
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: FinanceScreen.save_rule_preview()]: {e}")
            return vacio
        finally:
            conn.close()

    @staticmethod
    def _match_pattern(texto: str, pattern: str, match_type: str) -> bool:
        """
        Evalúa el patrón de una regla contra el texto de una transacción.

        Vive en un solo lugar porque `save_rule()` y `save_rule_preview()` tienen que coincidir fila por fila:
        dos copias del mismo criterio es lo que hacía que la UI prometiera filas que después no se movían.
        """
        import re as _re  # import local: `re` no está expuesto en Modulos_python

        if not texto:
            return False
        d, p = texto.upper(), pattern.upper()
        if match_type == "exact":
            return d == p
        if match_type == "contains":
            return p in d
        if match_type == "startswith":
            return d.startswith(p)
        if match_type == "regex":
            return bool(_re.search(pattern, texto, _re.IGNORECASE))
        return False


class IaTraceScreen(BDsystem):  # ---------------------------------------------------------------------------------

    def __init__(self):
        self.display = False

    def _conectar(self, tabla=None):
        return BDsystem.connect_dbase(tabla, display=self.display)

    def insert_trace(
        self, vehiculo: str, simbolo: str, decision: str, monto: float, motivo: str, gates_ok: dict
    ) -> int | None:
        conn = self._conectar(tabla="ia_trace.insert")
        try:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO ia_trace (vehiculo, simbolo, decision, monto, motivo, gates_ok) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (vehiculo, (simbolo or "")[:100], decision, monto or 0, motivo or "", json.dumps(gates_ok or {})),
            )
            conn.commit()
            return cursor.lastrowid
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: IaTraceScreen.insert_trace()]: {e}")
            return None
        finally:
            cursor.close()
            conn.close()

    def update_trace_estado(self, trace_id: int, estado: str, telegram_id: str = None):
        conn = self._conectar(tabla="ia_trace.update")
        try:
            cursor = conn.cursor()
            if telegram_id:
                cursor.execute(
                    "UPDATE ia_trace SET estado = %s, telegram_id = %s WHERE id = %s",
                    (estado, telegram_id, trace_id),
                )
            else:
                cursor.execute(
                    "UPDATE ia_trace SET estado = %s WHERE id = %s",
                    (estado, trace_id),
                )
            conn.commit()
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: IaTraceScreen.update_trace_estado()]: {e}")
        finally:
            cursor.close()
            conn.close()

    def select_trace(self, limit: int = 100, simbolo: str = None) -> list:
        conn = self._conectar(tabla="ia_trace.select")
        try:
            cursor = conn.cursor()
            filtro = "WHERE simbolo = %s " if simbolo else ""
            cursor.execute(
                "SELECT id, timestamp, vehiculo, simbolo, decision, monto, motivo, estado, gates_ok "
                f"FROM ia_trace {filtro}ORDER BY timestamp DESC LIMIT %s",
                ((simbolo, limit) if simbolo else (limit,)),
            )
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: IaTraceScreen.select_trace()]: {e}")
            return []
        finally:
            conn.close()

    def insert_mejora(
        self, categoria: str, titulo: str, descripcion: str, impacto: str = "medio", origen: str = None
    ) -> bool:
        conn = self._conectar(tabla="ia_mejoras.insert")
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id FROM ia_mejoras WHERE titulo = %s AND estado = 'pendiente' LIMIT 1",
                (titulo,),
            )
            if cursor.fetchone():
                return False
            cursor.execute(
                "INSERT INTO ia_mejoras (categoria, titulo, descripcion, impacto, origen) "
                "VALUES (%s, %s, %s, %s, %s)",
                (categoria, titulo, descripcion or "", impacto, origen or ""),
            )
            conn.commit()
            return True
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: IaTraceScreen.insert_mejora()]: {e}")
            return False
        finally:
            cursor.close()
            conn.close()

    def select_mejoras(self, estado: str = "pendiente") -> list:
        conn = self._conectar(tabla="ia_mejoras.select")
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, timestamp, categoria, titulo, descripcion, impacto, estado "
                "FROM ia_mejoras WHERE estado = %s ORDER BY timestamp DESC",
                (estado,),
            )
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: IaTraceScreen.select_mejoras()]: {e}")
            return []
        finally:
            conn.close()

    def select_candidatos_ia(self, account: str, consenso_min: int = 4) -> list:
        """Ex-cartera con buen consenso y sin marca de no reingreso — candidatos de entrada.
        Una empresa nueva entra a cartera siempre por criterio humano (plan-valoracion § 5b)."""
        conn = self._conectar(tabla="ia_trace.candidatos")
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT symbol, shortName, lastPrice, consenso_tag, consenso_suma, "
                "inst_score, inst_ownership_pct, dividendYield, categoriaActivo "
                "FROM market "
                "WHERE account = %s AND consenso_suma >= %s "
                "AND encartera = 'N' AND reingreso IS NULL "
                "AND categoriaActivo NOT IN ('X') "
                "ORDER BY consenso_suma DESC, inst_score DESC "
                "LIMIT 10",
                (account, consenso_min),
            )
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: IaTraceScreen.select_candidatos_ia()]: {e}")
            return []
        finally:
            conn.close()
