from Modulos_Mysql import BDsystem
from Modulos_python import json, connect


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

    def select_candidatos_ia(self, account: str, consenso_min: int = 4, reentrada: bool = False) -> list:
        """Ex-cartera con buen consenso y sin marca de no reingreso — candidatos de entrada.
        Una empresa nueva entra a cartera siempre por criterio humano (plan-valoracion § 5b).

        `reentrada` es el filtro del Re-entry Scanner: suma lo que el libro sabe de esa salida y deja solo las que
        cerraron con ganancia y hoy cotizan bajo el costo medio de compra. Trae el `sector` y la `estrategia` de su
        fila de `inversion`, con los que el scanner arma el sector interno y lo cruza contra los pesos de la
        cartera; la estrategia es NULL si la fila ya no existe. El libro de la ex-cartera esta todo en USD y sin
        splits (medido el 2026-12-07); `activa = 'N'` es lote cerrado, no anulado, asi que entra.
        """
        cols = (
            "symbol, shortName, lastPrice, consenso_tag, consenso_suma, "
            "inst_score, inst_ownership_pct, dividendYield, categoriaActivo"
        )
        libro, condicion, params = "", "", (account, consenso_min)
        if reentrada:
            cols += ", sector, i.estrategia, ganancia, costo_compra, ultima_venta"
            libro = (
                "JOIN (SELECT simbolo, SUM(gprealizadas) AS ganancia, "
                "SUM(CASE WHEN cantidad > 0 THEN preciotrans * cantidad END) "
                "/ NULLIF(SUM(CASE WHEN cantidad > 0 THEN cantidad END), 0) AS costo_compra, "
                "MAX(CASE WHEN cantidad < 0 THEN fechahora END) AS ultima_venta "
                "FROM booktrading WHERE cuenta = %s GROUP BY simbolo) b ON b.simbolo = market.symbol "
                "LEFT JOIN (SELECT ticket, useraccount, estrategia FROM inversion) i "
                "ON i.ticket = market.symbol AND i.useraccount = market.account "
            )
            condicion = "AND ganancia > 0 AND lastPrice < costo_compra "
            params = (account, account, consenso_min)
        conn = self._conectar(tabla="ia_trace.candidatos")
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"SELECT {cols} FROM market {libro}"
                "WHERE account = %s AND consenso_suma >= %s "
                "AND encartera = 'N' AND reingreso IS NULL "
                f"AND categoriaActivo NOT IN ('X') {condicion}"
                "ORDER BY consenso_suma DESC, inst_score DESC "
                "LIMIT 10",
                params,
            )
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]
        except (Exception, connect.Error) as e:
            print(f"[Mysql:: IaTraceScreen.select_candidatos_ia()]: {e}")
            return []
        finally:
            conn.close()
