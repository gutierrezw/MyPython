from Modulos_Mysql import BDsystem
from Modulos_python import datetime, math, connect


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
