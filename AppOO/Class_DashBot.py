# Class_DasBot.py
"""
┌─────────────────────┐       ┌──────────────────────┐        ┌──────────────────────┐
│ Dashmain            │ ----> | cvs_forChatbot(Write)|        | Agente_ManagerSell() |
│ (analiza, detecta)  │       │schedule_oportunidades|  ||    | readCSV(file)        |
└─────────────────────┘       └──────────────────────┘        └─────────┬────────────┘
          ┌─────────────────────────────────────────────────────────────┘
          ▼
┌─────────────────────┐
│ Bot Interno         │
│ (usa API Telegram)  │
└─────────┬───────────┘
          │ HTTP Request (API)
          ▼
┌─────────────────────┐
│ Telegram Server     │
│ (procesa   mensaje) │
└──────────┬──────────┘
           │
           ▼
┌─────────────────────┐
│ Tu Teléfono         │
│ (notificación)      │
└─────────────────────┘
"""

from Modulos_python import (
    asyncio,
    Bot,
    tk,
    sys,
    scrolledtext,
    pd,
    EmptyDataError,
    time,
    os,
    yf,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    CallbackQueryHandler,
    ApplicationBuilder,
    CommandHandler,
    BadRequest,
    filters,
    MessageHandler,
    logging,
    json,
    asyncio,
    textwrap,
    datetime,
    timedelta,
    Path,
    wraps,
    signal,
    traceback,
    requests,
    threading,
)

sys.path.insert(0, "..")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "AppValuations"))
from Modulos_Mysql import (
    RepositorioOportunidadesBuySell,
    BDsystem,
    DiariaCNV,
    IPerformance,
    PlanInversion,
    MarketScreen,
    IaTraceScreen,
)
from Class_customer import DataHub, TickerInfo
from Class_ServiciosCrypto import ServiciosCrypto
from Class_BrowserBridge import set_claude_contexto
from Class_IA_modelos import ModeloOportunidadesSell, ModeloOportunidadesBuy
from Modulos_Utilitarios import (
    define_FileCache,
    read_json_tmp,
    write_json_tmp,
    AGENTES_SCHEDULE,
    wait_rate,
    track_claude_usage,
    load_vehiculo_params,
)
from Class_AgentManager import AgentManager
from ConvergIA.Scanner_Sentimiento import scan_sentimiento
from ConvergIA.Interprete_Sentimiento import interpretar_sentimiento


# Cuanto vale una propuesta que el usuario no atendio, antes de re-evaluarla desde cero. NO es
# cada cuanto se reemite: mientras la clase propuesta siga disponible el agente la refresca en
# el lugar (ver el bloque `pendiente_autorizacion` de _gains_capture_run). Hasta el 2026-09-22
# valia 1800, identico al `wait_rate(1800)` del agente, asi que toda propuesta vencia justo en
# la vuelta siguiente y se recreaba entera: FIRY dio 18 propuestas en 8 horas y media.
GC_PENDIENTE_TTL = 14400

# Cuanto vale un "esperar" de Claude antes de volver a preguntarle. Se le vuelve a consultar cuando
# cambia lo que Claude tiene para decidir: otras clases disponibles, el ROI de referencia se movio
# GC_ESPERA_ROI o paso GC_ESPERA_TTL. Medido sobre los 105 "esperar" de FIRY con mercado abierto
# (07-09 al 14-11): entre dos turnos el ROI se mueve 0,5 puntos de mediana y 2,1 en el p90, asi
# que 1 punto / 4 h deja 42 consultas de 105. Sin muestra de Crypto: ahi el umbral esta sin calibrar.
GC_ESPERA_TTL = 14400
GC_ESPERA_ROI = 0.01

# RSI diario minimo para tratar el momento como "movimiento violento" y recien ahi consultar a
# Claude. Antes la violencia la juzgaba Claude solo, y se contradecia: FIRY el 23-09 con RSI 79
# recibio 29 "esperar" y 2 "vender". Medido sobre los 18 simbolos 'N' de Stock en 2026
# (AppTest/diag_gc_violento.py): el primer dia de un tramo con RSI >= 70 (49 tramos, 14 simbolos)
# el precio a 20 ruedas queda -14,2% de mediana y 72% de las veces abajo, contra -3,7% y 59% de
# un dia cualquiera. 75 y 80 no mejoran y dejan 18 y 3 tramos.
# Crypto, mismo corte (AppTest/diag_gc_violento_crypto.py, 25 pares 'N', klines de Binance): 70 tramos,
# -8,3% a 20 dias y 67% abajo contra -2,7% y 61%. La ventaja es menor y no es pareja: en BTC, SOL y BNB
# el precio no cae despues; la caida esta en los pares chicos.
# Se pisa con parameters.gains_capture.rsi_violento (0 = sin filtro).
GC_RSI_VIOLENTO = {"Stock": 70.0, "Crypto": 70.0}


# Admistrador de Agentes IA
class ClassAgenteIA:
    def __init__(self):

        # Obiene valores de session Stock
        self.vehiculo = "Stock"
        self.positions = []
        self.NotFound = []
        self.PlanInversion = PlanInversion()
        self.Market = MarketScreen()
        self.IaTrace = IaTraceScreen()
        self.sesion = self.PlanInversion.get_sesion_by_vehiculo(self.vehiculo)
        self.account = self.sesion["idcuenta"]
        _sesion_crypto = self.PlanInversion.get_sesion_by_vehiculo("Crypto")
        self.account_crypto = _sesion_crypto.get("idcuenta", "B0000001") if _sesion_crypto else "B0000001"

        # variables Modelo sell
        modelo = BDsystem.get_modelo_ia(modelo="modelo_sellv01")
        modelo_config = json.loads(modelo["paramts"].decode("utf-8"))
        self.Sellumbral = modelo_config.get("umbral_sell", 0.50)
        self.SellumbralObserv = modelo_config.get("umbral_observacion", 0.35)
        self.modo_etiquetado_sell = modelo_config.get("modo_etiquetado", False)

        # variables Modelo buy
        modelo = BDsystem.get_modelo_ia(modelo="modelo_buyv01")
        modelo_config = json.loads(modelo["paramts"].decode("utf-8"))
        self.Buyumbral = modelo_config.get("umbral_buy", 0.65)
        self.BuyumbralObserv = modelo_config.get("umbral_observacion", 0.35)
        self.modo_etiquetado_buy = modelo_config.get("modo_etiquetado", False)

        # Asigna Nombre Logging
        self.logger = logging.getLogger("ClassAgenteIA")
        self._preservation_logger = logging.getLogger("Preservation")

        # Estado del agente de preservación
        self.preservation_config = {}  # {vehiculo: sub-dict "preservation"} — extraído de _params_cache
        self.preservation_last_run = {}  # {vehiculo: datetime} — última evaluación por vehículo
        self._params_cache = {}  # {vehiculo: full parsed parameters dict} — compartido entre agentes
        self._preservation_dry_run = False
        # Cargar estado persistido (sobrevive reinicios — stop_prev correcto sin depender de IB)
        _saved = read_json_tmp("preservation_state.json")
        self.preservation_state = {
            k: {
                **v,
                "last_check": (
                    datetime.fromisoformat(v["last_check"])
                    if isinstance(v.get("last_check"), str)
                    else v.get("last_check")
                ),
            }
            for k, v in _saved.items()
            if not k.startswith("_last_run_")
        }
        # Restaurar last_run por vehículo — evita re-ejecución al reabrir Chatbot
        for _veh in ("Stock", "Crypto"):
            _lr = _saved.get(f"_last_run_{_veh}")
            if _lr:
                try:
                    self.preservation_last_run[_veh] = datetime.fromisoformat(_lr)
                except Exception:
                    pass

        # Estado GainsCapture — escalonamiento de salida para activos volátiles (categoriaActivo='N')
        _gc_saved = read_json_tmp("gains_capture_state.json")
        self.gains_capture_state = {k: v for k, v in _gc_saved.items() if not k.startswith("_")}
        _gc_params = self._load_params("Stock") or {}
        DataHub.modo_operacion = (_gc_params or {}).get("agente_ia", {}).get("modo", "OBSERVACION")
        self._gc_config_log = {}
        self._gc_run_log = {}
        self._gc_skip_log = {}

        # Filtro de Señal del menu Telegram — claves elegidas por el usuario; vacio = todas
        self.filtro_senal = set(read_json_tmp("telegram_filtro_senal.json").get("tags") or [])

        # Inicializar AgentManager — registra todos sus agentes @wait_rate en AGENTES_SCHEDULE
        self.agent_manager = AgentManager(account=self.account, vehiculo=self.vehiculo)

    _BUY_TAGS = {"UNANIME", "CONSENSO", "TENDENCIA"}
    _SELL_TAGS = {"ALERTA", "SALIDA"}
    # Orden y etiqueta de cada clave en el teclado del filtro de Telegram — "SD" es el simbolo sin señal
    _SENAL_MENU = (
        ("UNANIME", "★ UNÁNIME"),
        ("CONSENSO", "▲ CONSENSO"),
        ("TENDENCIA", "↗ TENDENCIA"),
        ("NEUTRO", "→ NEUTRO"),
        ("ALERTA", "↘ ALERTA"),
        ("SALIDA", "▼ SALIDA"),
        ("SD", "— sin señal"),
    )
    # cada cuanto una corrida repetida vuelve a escribir aunque no haya cambiado nada — es el latido
    # que separa "sin novedad" de "el agente dejo de correr"
    _LATIDO_SEG = 4 * 3600

    def _consenso_info(self, symbol):
        """Tag y suma del Consenso del simbolo. Busca en las dos cuentas, Stock y Crypto.

        Con la cuenta de Stock sola un par cripto no se encuentra nunca: vive en la cuenta de Crypto,
        asi que la linea de Señal del mensaje de oportunidad —condicional al tag— no salia. Pasar las
        dos no mezcla nada: el ticker de una accion y el par de Binance no coinciden (ZIL contra
        ZILUSDT), y la rama de `symbol` de select() filtra por `account IN (...)` sin el defecto de
        precedencia que arrastra la rama de busqueda por nombre.
        """
        rows, ix = MarketScreen().select(account=[self.account, self.account_crypto], symbol=symbol)
        if not rows or not ix:
            return None, None
        try:
            tag = rows[0][ix.index("consenso_tag")]
            suma = rows[0][ix.index("consenso_suma")]
            return tag, suma
        except (ValueError, IndexError):
            return None, None

    def _consenso_clave(self, tag):
        """Clave del tag, sin el simbolo que lo precede ni acentos.

        `market.consenso_tag` guarda la etiqueta ya formateada —"▲ CONSENSO"— porque es lo que devuelve
        `senal_consenso()`, y 3 filas viejas la traen pelada. Comparar el texto crudo contra un set de
        claves no coincide nunca, asi que todo gate normaliza antes de comparar. Sin tag —y con el
        "— S/D" que devuelve `senal_consenso()` sin votos— devuelve "", que es lo que los gates leen
        como "este simbolo no tiene señal" y dejan pasar.
        """
        if not tag:
            return ""
        clave = str(tag).strip().split()[-1].upper()
        if clave == "S/D":
            return ""
        for acento, llano in (("Á", "A"), ("É", "E"), ("Í", "I"), ("Ó", "O"), ("Ú", "U")):
            clave = clave.replace(acento, llano)
        return clave

    def _consenso_tag(self, symbol):
        tag, _ = self._consenso_info(symbol)
        return self._consenso_clave(tag)

    def _filtro_senal_ok(self, symbol):
        """Si el usuario eligio señales en el menu de Telegram, el simbolo tiene que traer una de ellas.

        Conjunto vacio = sin filtrar, que es el arranque y lo que deja el boton "Todas". El simbolo sin
        señal cuenta como "SD": queda fuera salvo que se lo elija, porque son 1315 de los 1361 de market.
        """
        if not self.filtro_senal:
            return True
        return (self._consenso_tag(symbol) or "SD") in self.filtro_senal

    # Controla si el mensaje debe enviarse a Telegram según reglas:
    def Agente_message_Manager_sell(self, row):
        """
        reglas:
        - mejora de ROI
        - tiempo mínimo desde último envío (DataHub.min_tiempo)
        - máximo de mensajes por ciclo (DataHub.max_mensajes).
        """
        symbol = row["Symbol"]
        roi = row["%Roi"]
        ahora = datetime.now()

        # Regla 1: mejora ROI
        if symbol in self.ultimo_envio:
            if roi <= self.ultimo_envio[symbol]["roi"]:
                self._marca_capa(
                    row,
                    "6_Agente_message_Manager_sell",
                    False,
                    f"roi {roi:.2%} sin mejora sobre {self.ultimo_envio[symbol]['roi']:.2%}",
                )
                return False  # no hay mejora

            # Regla 2: tiempo mínimo desde último mensaje
            delta = (ahora - self.ultimo_envio[symbol]["time"]).total_seconds()
            if delta < DataHub.min_tiempo:
                self._marca_capa(
                    row,
                    "6_Agente_message_Manager_sell",
                    False,
                    f"ultimo envio hace {delta:.0f}s < {DataHub.min_tiempo}s",
                )
                return False

        # Regla 3: máximo de mensajes por ciclo
        # if len(self.sell_enviados) >= DataHub.max_mensajes:
        #    return False

        # Gate Consenso: solo aplica si el modelo IA no tiene confianza suficiente.
        # Si confianza >= umbral, el modelo ya evaluó los fundamentos → bypass.
        confianza = row.get("confianza") or 0
        if confianza < self.Sellumbral:
            tag = self._consenso_tag(symbol)
            if tag and tag not in self._SELL_TAGS and roi < DataHub.MaxRoi:
                self._marca_capa(
                    row,
                    "6_Agente_message_Manager_sell",
                    False,
                    f"consenso {tag} y roi {roi:.2%} < MaxRoi {DataHub.MaxRoi}",
                )
                return False

        self._marca_capa(row, "6_Agente_message_Manager_sell", True)

        # si pasó todas las reglas → actualiza registro
        self.ultimo_envio[symbol] = {"roi": roi, "time": ahora}
        return True

    # Controla si el mensaje Buy debe enviarse a Telegram según reglas:
    def Agente_message_Manager_Buy(self, row):
        """
        Reglas para Buy:
        - mejora de score (mayor score = mejor oportunidad)
        - tiempo mínimo desde último envío (DataHub.min_tiempo_buy)
        """
        symbol = row.get("Symbol", "")
        score = row.get("score", 0)
        ahora = datetime.now()

        # Gate Consenso: BUY solo pasa si los fundamentos institucionales (sin voto Mod) apoyan
        tag = self._consenso_tag(symbol)
        if tag and tag not in self._BUY_TAGS:
            return False

        # Regla 1: mejora de score
        if symbol in self.ultimo_envio_buy:
            if score <= self.ultimo_envio_buy[symbol]["score"]:
                return False  # no hay mejora

            # Regla 2: tiempo mínimo desde último mensaje
            delta = (ahora - self.ultimo_envio_buy[symbol]["time"]).total_seconds()
            if delta < DataHub.min_tiempo_buy:
                return False

        # si pasó todas las reglas → actualiza registro
        self.ultimo_envio_buy[symbol] = {"score": score, "time": ahora}
        return True

    def Agente_message_Manager_Top10(self, tipo="sell"):
        """
        Controla si el TOP 10 debe enviarse a Telegram según reglas:
        - Cambio en el ranking (nuevo símbolo en top 3, o cambio de posición significativo)
        - Tiempo mínimo desde último envío (self.min_tiempo_top10)
        Retorna: (debe_enviar: bool, ranking_actual: list)
        """
        ahora = datetime.now()

        if tipo == "sell":
            top10 = self.get_top_sell()
            ultimo = self.ultimo_top10_sell
        else:
            top10 = self.get_top_buy()
            ultimo = self.ultimo_top10_buy

        if not top10:
            return False, []

        # Extraer símbolos del ranking actual
        ranking_actual = [row.get("Symbol", "") for row in top10]

        # Primera vez: siempre enviar
        if not ultimo["ranking"] or ultimo["time"] is None:
            return True, ranking_actual

        # Regla 1: Cambio en TOP 3 (los más importantes)
        top3_anterior = ultimo["ranking"][:3]
        top3_actual = ranking_actual[:3]
        cambio_top3 = top3_anterior != top3_actual

        # Regla 2: Nuevo símbolo entró al TOP 10
        nuevo_en_top10 = any(s not in ultimo["ranking"] for s in ranking_actual)

        # Regla 3: Tiempo mínimo transcurrido
        delta = (ahora - ultimo["time"]).total_seconds()
        tiempo_cumplido = delta >= self.min_tiempo_top10

        # Enviar si hay cambio significativo Y pasó tiempo mínimo
        if (cambio_top3 or nuevo_en_top10) and tiempo_cumplido:
            return True, ranking_actual

        return False, ranking_actual

    # agente para las recomendaciones de ventas ---------------------------------------------------------------------------------
    async def Agente_ManagerSell(self):
        try:
            df_sell = self.readCSV_sell(file="csv_datosIA_sell", filtrar=False)

            if df_sell.empty:
                return

            await self.evaluar_oportunidades_sell_con_IA(
                df_sell=df_sell,
                umbral_venta=self.Sellumbral,
                umbral_observacion=self.SellumbralObserv,
            )
        except Exception as e:
            self.logger.error(f"Agente_ManagerSell(): {e}")

    # agente para las recomendaciones de compras
    async def Agente_ManagerBuy(self):
        try:
            df_buy = self.readCSV_buy(file="csv_datosIA_buy", filtrar=False)

            if df_buy.empty:
                return

            await self.evaluar_oportunidades_buy_con_IA(
                df_buy=df_buy,
                umbral_compra=self.Buyumbral,
                umbral_observacion=self.BuyumbralObserv,
            )
        except Exception as e:
            self.logger.error(f"Agente_ManagerBuy(): {e}")

    # agente para enviar TOP 10 cuando cambia el ranking
    async def Agente_ManagerTop10(self):
        """
        Monitorea cambios en el TOP 10 y envía actualizaciones a Telegram
        cuando la opción Top10 está seleccionada.
        Envía 5 Sell + 5 Buy para entrenamiento efectivo.
        """
        try:
            # Solo procesar si la opción Top10 está activa
            if self.MostrarOpcionMenu_enTelegram != "Top10":
                return

            # Verificar y enviar TOP 5 Sell + TOP 5 Buy si hay cambios
            await self.send_top10_telegram(forzar=False)

        except Exception as e:
            self.logger.error(f"Agente_ManagerTop10(): {e}")

    def _call_claude(self, prompt: str, api_key: str, session_key: str, max_tokens: int = 500, timeout: int = 20):
        """POST a Claude API, retorna primer bloque JSON parseado o None."""
        try:
            resp = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": "claude-haiku-4-5-20251001", "max_tokens": max_tokens,
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=timeout,
            )
            if not resp.ok:
                self.logger.error(f"_call_claude({session_key}): HTTP {resp.status_code} — {resp.text[:200]}")
                return None
            usage = resp.json().get("usage", {})
            track_claude_usage(session_key, usage.get("input_tokens", 0), usage.get("output_tokens", 0))
            text = resp.json()["content"][0]["text"].strip()
            start, end = text.find("{"), text.rfind("}") + 1
            if start >= 0 and end > start:
                return json.loads(text[start:end])
        except Exception as e:
            self.logger.error(f"_call_claude({session_key}): {e}")
        return None

    def _consultar_claude(self, mensaje_usuario, contexto="", messages=None):
        """Llamada a Claude API. Si messages se provee, usa conversación multi-turno con historial."""
        sesion_claude = BDsystem.get_sesion_by_vehiculo("ClaudeAPIC")
        api_key = sesion_claude["userapi"].decode("utf-8")

        sistema = (
            "Sos un asistente de inversión integrado en una app de trading. "
            "Respondé en español, de forma concisa y directa. "
            "Tenés acceso al estado actual de la cartera del usuario."
        )
        if contexto:
            sistema += f"\n\nContexto actual:\n{contexto}"

        msgs = messages[-20:] if messages else [{"role": "user", "content": mensaje_usuario}]
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": "claude-haiku-4-5-20251001",
                "max_tokens": 512,
                "system": sistema,
                "messages": msgs,
            },
            timeout=30,
        )
        if not resp.ok:
            raise RuntimeError(f"{resp.status_code} — {resp.json()}")
        usage = resp.json().get("usage", {})
        track_claude_usage("ClaudeAPIC", usage.get("input_tokens", 0), usage.get("output_tokens", 0))
        return resp.json()["content"][0]["text"].strip()

    @wait_rate(300, persist=True)
    def Agente_SyncOrders(self):
        """Sincroniza order_trader con el estado real en IB (Stock) y Binance (Crypto) cada 5 min."""
        try:
            ib = DataHub.clients.get("Stock")
            if ib:
                n = self.RepositorioOportunidades.sync_orders_from_ib(ib, self.account)
                self.logger.warning(f"Agente_SyncOrders IB: {n} actualizadas")
                # las SIN_CONFIRMAR no las encuentra sync_orders_from_ib: no tienen clientOrderId
                # contra que cruzar. Se resuelven aparte, por simbolo y precio de stop
                conf, huer = self.RepositorioOportunidades.resolve_unconfirmed_orders(ib, self.account, "Stock")
                if conf or huer:
                    self.logger.warning(
                        f"Agente_SyncOrders sin_confirmar Stock: {conf} confirmadas, {huer} huerfanas"
                    )
        except Exception as e:
            self.logger.error(f"Agente_SyncOrders IB: {e}")
        try:
            bc = DataHub.clients.get("Crypto")
            if bc:
                n, ventas = self.RepositorioOportunidades.sync_orders_from_binance(bc, self.account_crypto)
                self.logger.warning(f"Agente_SyncOrders Binance: {n} actualizadas")
                # el repago cuelga de aca y no del executionReport del websocket: ese stream nunca
                # se suscribe (schedule_WebsocketBinanceApiClient solo hace polling de allOrders),
                # asi que la venta se detecta al pasar a FILLED en la sincronizacion
                for venta in ventas:
                    ServiciosCrypto().repay_venta_alerta(venta["symbol"], venta["importe"])
                # mismo motivo que en IB: las SIN_CONFIRMAR no tienen clientOrderId contra que cruzar.
                # Sin esta llamada una fila de Crypto quedaba comprometida para siempre — ni se
                # confirmaba ni llegaba a HUERFANA, porque el SELECT filtraba por la account de Stock
                conf, huer = self.RepositorioOportunidades.resolve_unconfirmed_orders(
                    bc, self.account_crypto, "Crypto"
                )
                if conf or huer:
                    self.logger.warning(
                        f"Agente_SyncOrders sin_confirmar Crypto: {conf} confirmadas, {huer} huerfanas"
                    )
        except Exception as e:
            self.logger.error(f"Agente_SyncOrders Binance: {e}")

    @wait_rate(3600, persist=True)
    def Agente_OrderEodCleanup(self):
        """Cleanup periódico de order_trader: plazos fijos + validación API para NEW/Submitted 2-7d."""
        try:
            d_stock = self.RepositorioOportunidades.cleanup_order_trader_eod(self.account)
            d_crypto = self.RepositorioOportunidades.cleanup_order_trader_eod(self.account_crypto)
            ib = DataHub.clients.get("Stock")
            v_stock = self.RepositorioOportunidades.validate_stale_stock_orders(self.account, ib) if ib else 0
            bc = DataHub.clients.get("Crypto")
            v_crypto = self.RepositorioOportunidades.validate_stale_crypto_orders(self.account_crypto, bc) if bc else 0
            self.logger.warning(f"Agente_OrderEodCleanup: deleted={d_stock + d_crypto} validated={v_stock + v_crypto}")
        except Exception as e:
            self.logger.error(f"Agente_OrderEodCleanup(): {e}")

    async def _flush_system_alerts(self):
        """Envía a Telegram las alertas de DataHub.system_alerts con telegram=True."""
        while DataHub.system_alerts:
            item = DataHub.system_alerts.pop(0)
            msg = item["msg"] if isinstance(item, dict) else item
            send = item.get("telegram", True) if isinstance(item, dict) else True
            incidencia_id = item.get("id", 0) if isinstance(item, dict) else 0
            try:
                if not send:
                    continue
                if msg.startswith("[FCI_BLOCKED]"):
                    texto = msg[len("[FCI_BLOCKED]"):]
                    markup = InlineKeyboardMarkup(
                        [[InlineKeyboardButton("🔓 Liberar bloqueo FCI", callback_data="fci_reset_blocked")]]
                    )
                    await self.send_Telegram(texto, reply_markup=markup)
                else:
                    await self.send_Telegram(
                        msg,
                        hash_id=item.get("hash_id") if isinstance(item, dict) else None,
                        reply_markup=item.get("markup") if isinstance(item, dict) else None,
                    )
                if incidencia_id:
                    BDsystem.mark_incidencia_sent(incidencia_id)
            except Exception as e:
                self.logger.error(f"_flush_system_alerts: {e}")

    async def _flush_telegram_deletes(self):
        """Borra del chat los mensajes cuyo hash quedo sin vigencia (DataHub.telegram_deletes)."""
        while DataHub.telegram_deletes:
            hash_id = DataHub.telegram_deletes.pop(0)
            try:
                for CHAT_ID in self.userAuth:
                    # message_id=None: ninguno queda excluido, se borran todos los del hash
                    await self._delete_message_hash(
                        {"chat_id": int(CHAT_ID), "hash_id": hash_id, "message_id": None}
                    )
            except Exception as e:
                self.logger.error(f"_flush_telegram_deletes({hash_id}): {e}")

    async def _flush_reconcile_pending(self):
        """Envía diffs IB pendientes de aprobación (DataHub.reconcile_pending) como botones Telegram."""
        if not DataHub.reconcile_pending:
            return
        diffs = list(DataHub.reconcile_pending)
        DataHub.reconcile_pending.clear()
        write_json_tmp("ib_reconcile_pending", diffs)
        lines = ["📋 *IB Reconcile — diffs detectados:*"]
        for i, d in enumerate(diffs):
            signo = "+" if d["diff"] > 0 else ""
            lines.append(f"  {i+1}. {d['symbol']}: {d['bt_current']:.0f} → {d['expected']:.0f} ({signo}{d['diff']:.0f})")
        lines.append("\nRequiere revisión manual — se corrige insertando el hecho que falta, no el stock.")
        texto = "\n".join(lines)
        # Sin botón de aplicar a propósito (2026-09-20). El que había hacía UPDATE booktrading SET stock =
        # expected sobre una sola fila: no insertaba el trade faltante, dejaba mal las filas intermedias y,
        # como nadie llama recalculate_stock_chain en este camino, el parche persistía y el diff desaparecía
        # del reconcile siguiente — el error quedaba tapado, no corregido. Así quedó INTC con stock 0 en 2024
        # cuando la suma real es +13. El diff tiene que seguir apareciendo hasta que se corrija de verdad,
        # como se hizo con ENB: raw_insert_bt_trade() del hecho faltante + recalculate_stock_chain().
        markup = InlineKeyboardMarkup([[
            InlineKeyboardButton("❌ Ignorar", callback_data="reconcile_rechazar"),
        ]])
        try:
            await self.send_Telegram(texto, reply_markup=markup)
        except Exception as e:
            self.logger.error(f"_flush_reconcile_pending: {e}")

    # agente especulativo: captura ganancias en activos volátiles con ventas parciales por niveles ROI
    @wait_rate(1800, persist=True)
    async def Agente_GainsCapture(self):
        """Captura de ganancias por escalones en activos especulativos (categoriaActivo='N').

        Stock y Crypto emiten orden real: LMT SELL en IB, LIMIT SELL GTC en Binance. Un vehiculo
        sin rama en build_trama_sell() queda logueado como candidato en observacion y
        no se propone - no queda simulando en silencio, que es lo que le paso a Preservation con
        Crypto (H6, 2026-08-21).
        """
        _gc_logger = logging.getLogger("GainsCapture")
        try:
            for vehiculo in ("Stock", "Crypto"):
                if DataHub.manager_sesion.get(vehiculo):
                    self._gains_capture_run(vehiculo)
                else:
                    # el SKIP se repetia cada 30 min las 24h y era el 54% del log; solo importa que
                    # el turno se consume, no cuantas veces, asi que se resume con el mismo latido
                    _skip_veces, _skip_ultimo = self._gc_skip_log.get(vehiculo, (0, 0))
                    if (time.time() - _skip_ultimo) < self._LATIDO_SEG:
                        self._gc_skip_log[vehiculo] = (_skip_veces + 1, _skip_ultimo)
                    else:
                        _skip_rep = f" | repetidas={_skip_veces}" if _skip_veces else ""
                        _gc_logger.warning(
                            f"Agente_GainsCapture: sesion {vehiculo} no activa → SKIP (timer consumido)"
                            f"{_skip_rep}"
                        )
                        self._gc_skip_log[vehiculo] = (0, time.time())
        except Exception as e:
            _gc_logger.error(f"Agente_GainsCapture(): {e}")

    @wait_rate(28800, persist=True)
    def Agente_Sentimiento(self):
        try:
            ses = BDsystem.get_sesion_by_vehiculo("ClaudeAPIP")
            api_key = ses["userapi"].decode("utf-8") if ses else ""
            result = scan_sentimiento(account=self.account, api_key=api_key)
            if result["symbols"] and not result["with_news"]:
                DataHub.add_alert(
                    f"⚠️ Sentimiento sin fuente — {result['symbols']} símbolos, 0 con noticias",
                    telegram=True, tipo="infra", dedup_key="sentimiento_sin_fuente", renotify=86400,
                )
            self.logger.warning(
                f"Agente_Sentimiento [iter={self.counter}]: "
                f"simbolos={result['symbols']} noticias={result['with_news']} clasificados={result['classified']}"
            )
        except Exception as e:
            self.logger.error(f"Agente_Sentimiento(): {e}")

    @wait_rate(86400, persist=True)
    def Agente_InterpreteSentimiento(self):
        try:
            ses = BDsystem.get_sesion_by_vehiculo("ClaudeAPIP")
            api_key = ses["userapi"].decode("utf-8") if ses else ""
            result = interpretar_sentimiento(account=self.account, api_key=api_key)
            deleted = self.Market.cleanup_sentiment(months=5)
            self.logger.warning(
                f"Agente_InterpreteSentimiento [iter={self.counter}]: "
                f"{len(result)} patrones → {result} | depurados={deleted}"
            )
        except Exception as e:
            self.logger.error(f"Agente_InterpreteSentimiento(): {e}")

    @wait_rate(86400, persist=True)
    def Agente_ExtractoBBVA(self):
        try:
            from Class_BrowserFCI import BrowserFCI  # import diferido — evita ciclo con Modulos_Mysql

            path = os.environ.get("APPOO_TMP") or os.path.join(os.getcwd(), "tmp")
            hoy = datetime.now().strftime("%Y%m%d")

            # Guardia: si los archivos de hoy ya existen no abre el browser
            bbva_existe = any(
                f.startswith(f"BBVA_Comprobante_{hoy}") for f in os.listdir(path) if os.path.isfile(os.path.join(path, f))
            )
            sant_existe = any(
                f.startswith(f"movimientos-de-superfondos-{datetime.now().strftime('%Y-%m-%d')}") for f in os.listdir(path) if os.path.isfile(os.path.join(path, f))
            )
            if bbva_existe and sant_existe:
                self.logger.warning("Agente_ExtractoBBVA: archivos de hoy ya existen, omitiendo")
                return

            browser = BrowserFCI()
            descargados = []
            if not bbva_existe and browser.download_bbva(desde=None, destino=path, prefijo="BBVA_Comprobante_"):
                descargados.append("BBVA")
            if not sant_existe and browser.download_santander(desde=None, destino=path, prefijo="movimientos-de-superfondos-"):
                descargados.append("SANT")
            self.logger.warning(f"Agente_ExtractoBBVA: descargados={descargados}")
        except Exception as e:
            self.logger.error(f"Agente_ExtractoBBVA(): {e}")

    @wait_rate(86400, persist=True, desc="AgIA — análisis diario portfolio + candidatos (Fase 1: observación)", nivel=2)
    def Agente_ClaudeIA(self):
        try:
            # Calendario: Stock y FCI/BBVA.ARS operan solo dias habiles — sin mercado no hay propuesta
            # que ejecutar, y la guarda va antes de la llamada a la API para no gastar el request
            if not DataHub.mercado_abierto("Stock"):
                self.logger.debug("Agente_ClaudeIA: fuera de calendario -> SKIP")
                return
            params = self._load_params("Stock")
            if not params:
                return
            ia_config = params.get("agente_ia", {})
            if not ia_config.get("activo", False):
                self.logger.debug("Agente_ClaudeIA: inactivo en configuración → SKIP")
                return
            try:
                ses = BDsystem.get_sesion_by_vehiculo("ClaudeAPIP")
                api_key = ses["userapi"].decode("utf-8") if ses else ""
            except Exception as _e:
                self.logger.error(f"Agente_ClaudeIA: ClaudeAPIP no disponible → {_e}")
                return
            ctx = self._armar_contexto_ia(params)
            if (
                not ctx.get("portfolio")
                and not ctx.get("candidatos")
                and not ctx.get("oport_buy")
                and not ctx.get("oport_sell")
            ):
                self.logger.warning("Agente_ClaudeIA: sin posiciones ni oportunidades → SKIP (sin llamada API)")
                return
            decision = self._claude_ia_eval(ctx, ia_config, api_key)
            if decision:
                trace_id = self.IaTrace.insert_trace(
                    vehiculo="Stock",
                    simbolo=decision.get("simbolo", ""),
                    decision=decision.get("decision", "HOLD"),
                    monto=decision.get("monto", 0),
                    motivo=decision.get("motivo", ""),
                    gates_ok={},
                )
                self.logger.warning(
                    f"Agente_ClaudeIA [Fase1]: decision={decision.get('decision')} "
                    f"simbolo={decision.get('simbolo','—')} "
                    f"motivo={str(decision.get('motivo',''))[:80]} trace_id={trace_id}"
                )
                modo = DataHub.modo_operacion
                accion = decision.get("decision", "HOLD")
                if modo == "SUPERVISADO" and accion in ("BUY", "SELL") and trace_id:
                    self._propuesta_supervisado(decision, trace_id)
        except Exception as e:
            self.logger.error(f"Agente_ClaudeIA(): {e}")

    def _propuesta_supervisado(self, decision: dict, trace_id: int):
        simbolo = decision.get("simbolo", "—")
        accion = decision.get("decision", "—")
        monto = decision.get("monto", 0)
        motivo = str(decision.get("motivo", ""))[:500]
        emoji = "🟢" if accion == "BUY" else "🔴"
        texto = (
            f"{emoji} *Propuesta IA — {accion} {simbolo}*\n"
            f"Monto: ${monto:,.0f}\n\n"
            f"_{motivo}_\n\n"
            f"⚙ Modo: SUPERVISADO — esperando aprobación"
        )
        botones = [
            [
                InlineKeyboardButton("✅ Ejecutar", callback_data=f"ia_ejecutar|{trace_id}"),
                InlineKeyboardButton("⏸ Diferir", callback_data=f"ia_diferir|{trace_id}"),
            ]
        ]
        markup = InlineKeyboardMarkup(botones)
        self.exec_modulo_async(self.send_Telegram(texto, reply_markup=markup))

    def _armar_contexto_ia(self, params: dict) -> dict:
        ia_config = params.get("agente_ia", {})
        gc_config = params.get("gains_capture", {})
        pinvertir = float(ia_config.get("monto_por_trade", 170))
        min_ganancia = float(gc_config.get("min_ganancia", 100.0))

        positions = DataHub.manager_positions.get("Stock", [])
        portfolio = []
        for p in positions:
            if not p.get("ticket"):
                continue
            gain_usd = round(float(p.get("unrealizedpnl", 0) or 0), 2)
            portfolio.append(
                {
                    "symbol": p.get("ticket"),
                    "roi_pct": round(float(p.get("roi", 0) or 0) * 100, 2),
                    "valor_mkt": round(float(p.get("valuemkt", 0) or 0), 2),
                    "gain_usd": gain_usd,
                    "gains_candidate": gain_usd >= min_ganancia,
                    "consenso": p.get("consenso_tag", ""),
                    "dividends": round(float(p.get("dividends", 0) or 0), 2),
                }
            )
        candidatos = self.IaTrace.select_candidatos_ia(self.account, consenso_min=ia_config.get("gate_consenso_min", 4))
        for c in candidatos:
            last = float(c.get("lastPrice") or 0)
            c["monto_sugerido"] = max(pinvertir, last) if last > 0 else pinvertir

        rebalanceo = {}
        mb = getattr(DataHub, "manager_buysell", {})
        for dim in ("sector", "region", "activos"):
            dim_data = mb.get(dim, {})
            summary = dim_data.get("summary", {})
            names = summary.get("Name", [])
            pesos = summary.get("Peso", [])
            total = dim_data.get("total_valor_market", 0)
            if names and pesos and total > 0:
                n = len(names)
                objetivo = 1 / n if n > 0 else 0
                items = [
                    {"name": nm, "peso": round(ps, 3), "gap": round(objetivo - ps, 3)} for nm, ps in zip(names, pesos)
                ]
                rebalanceo[dim] = {"items": items, "total_usd": round(total, 0)}
        div_data = mb.get("dividends", {})
        div_summary = div_data.get("summary", {})
        if div_summary:
            rebalanceo["dividends"] = {"meses": div_summary, "total_usd": div_data.get("total_valor_market", 0)}

        rebalanceo_ranking = []
        rb_engine = getattr(DataHub, "rebalanceo", {}).get("Stock", {})
        for item in rb_engine.get("ranking", [])[:5]:
            rebalanceo_ranking.append(
                {
                    "symbol": item.get("symbol"),
                    "score": round(item.get("score", 0), 3),
                    "dimension": item.get("dimension", ""),
                    "monto": round(item.get("monto_sugerido", 0), 0),
                }
            )

        info = getattr(DataHub, "info", {})
        oport_buy = []
        oport_sell = []
        for sym, data in info.items():
            buy_key = "dividends" if "dividends" in data else ("buy" if "buy" in data else None)
            if buy_key:
                b = data[buy_key]
                oport_buy.append(
                    {
                        "symbol": sym,
                        "tipo": buy_key,
                        "gain_inversion": round(float(b.get("ganancia inversión", 0)), 3),
                        "qty": int(b.get("cantidad buy", 0)),
                        "yield": round(float(b.get("dividendYield", 0)) * 100, 2),
                        "avgcost_post": round(float(b.get("avgCost post", 0)), 2),
                    }
                )
            if "sell" in data:
                s = data["sell"]
                profit = float(s.get("profit", 0))
                if profit > 0:
                    costo_cum = float(s.get("costoCum", 0))
                    oport_sell.append(
                        {
                            "symbol": sym,
                            "profit": round(profit, 2),
                            "roi": round(float(s.get("roi", 0)) * 100, 2),
                            "qty": round(float(s.get("cantidad sell", 0)), 4),
                            "lotes": int(s.get("cantidad lotes", 0)),
                            "importe_total": round(costo_cum + profit, 2),
                        }
                    )

        oport_buy.sort(key=lambda x: x["gain_inversion"])
        oport_sell.sort(key=lambda x: -x["profit"])

        _FCI_ENTIDADES = {
            "BBVA0001": ("FBA", "Supergestion"),
            "SANT0001": ("Superfondo", "Supergestion"),
        }
        fci_rotacion = {}
        fci_sell_symbols = {s["symbol"] for s in oport_sell}
        cnv_db = DiariaCNV()
        for cuenta, prefijos in _FCI_ENTIDADES.items():
            if any(any(s.startswith(p) for p in prefijos) for s in fci_sell_symbols):
                candidato = cnv_db.select_fci_rf_candidato(cuenta)
                if candidato:
                    fci_rotacion[cuenta] = candidato
        fci_contexto = cnv_db.get_fci_contexto(list(_FCI_ENTIDADES.keys()))

        return {
            "portfolio": portfolio,
            "candidatos": candidatos,
            "rebalanceo": rebalanceo,
            "rebalanceo_ranking": rebalanceo_ranking,
            "oport_buy": oport_buy[:8],
            "oport_sell": oport_sell[:5],
            "fci_rotacion": fci_rotacion,
            "fci_contexto": fci_contexto,
            "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "pinvertir": pinvertir,
            "min_ganancia": min_ganancia,
        }

    def _claude_ia_eval(self, ctx: dict, ia_config: dict, api_key: str) -> dict | None:
        def _portfolio_txt():
            rows = ctx.get("portfolio", [])
            if not rows:
                return "  (sin posiciones)"
            return "\n".join(
                f"  {p['symbol']}: ROI={p['roi_pct']:+.1f}% | mkt=${p['valor_mkt']:.0f} | "
                f"gain=${p['gain_usd']:.0f}"
                + (" [GAINS?]" if p.get("gains_candidate") else "")
                + f" | consenso={p['consenso']}"
                for p in rows
            )

        def _candidatos_txt():
            rows = ctx.get("candidatos", [])
            if not rows:
                return "  (sin candidatos con consenso suficiente)"
            return "\n".join(
                f"  {c['symbol']} ({(c.get('shortName') or '')[:20]}): "
                f"consenso_suma={c.get('consenso_suma')} "
                f"inst_score={c.get('inst_score') or '-'} "
                f"yield={c.get('dividendYield') or '-'} "
                f"monto_sugerido=${c.get('monto_sugerido', 0):.0f}"
                for c in rows
            )

        def _rebalanceo_txt():
            rb = ctx.get("rebalanceo", {})
            if not rb:
                return "  (sin datos — manager_buysell vacío)"
            dim_labels = {"sector": "Sectores", "region": "Regiones", "activos": "Tipos de activo"}
            lines = []
            for dim, label in dim_labels.items():
                data = rb.get(dim)
                if not data:
                    continue
                items = sorted(data.get("items", []), key=lambda x: -x["gap"])
                parts = " | ".join(
                    f"{it['name']}={it['peso']*100:.0f}%"
                    + ("▼" if it["gap"] > 0.03 else "▲" if it["gap"] < -0.03 else "✓")
                    for it in items[:6]
                )
                total = data.get("total_usd", 0)
                lines.append(f"  {label} (total ${total:.0f}): {parts}")
            div = rb.get("dividends", {})
            if div and div.get("total_usd", 0) > 0:
                lines.append(f"  Dividendos: ingreso total portafolio ${div['total_usd']:.0f}/año")
            return "\n".join(lines) if lines else "  (sin datos de dimensiones)"

        def _oport_buy_txt():
            rows = ctx.get("oport_buy", [])
            if not rows:
                return "  (ninguna)"
            return "\n".join(
                f"  {r['symbol']}: tipo={r['tipo']} qty={r['qty']} "
                f"yield={r['yield']:.1f}% gain_inv={r['gain_inversion']:+.3f} avgcost_post=${r['avgcost_post']:.2f}"
                for r in rows
            )

        def _oport_sell_txt():
            rows = ctx.get("oport_sell", [])
            if not rows:
                return "  (ninguna)"
            return "\n".join(
                f"  {r['symbol']}: profit=${r['profit']:.0f} ROI={r['roi']:+.1f}% "
                f"importe_total=${r.get('importe_total', 0):.0f} qty={r['qty']} lotes={r['lotes']}"
                for r in rows
            )

        def _ranking_txt():
            rows = ctx.get("rebalanceo_ranking", [])
            if not rows:
                return "  (sin ranking — RebalanceEngine no ejecutó aún)"
            return "\n".join(
                f"  {r['symbol']}: score={r['score']} dim={r['dimension']} monto=${r['monto']:.0f}" for r in rows
            )

        def _fci_rotacion_txt():
            rotacion = ctx.get("fci_rotacion", {})
            if not rotacion:
                return ""
            lineas = ["Rotación FCI sugerida (si SELL sobre RV, rotar al RF más deprimido de la misma entidad):"]
            for cuenta, c in rotacion.items():
                entidad = "BBVA" if "BBVA" in cuenta else "Santander"
                v30 = c.get("variacion30dias", 0) or 0
                v90 = c.get("variacion90dias", 0) or 0
                lineas.append(f"  {entidad} → {c['fondo']} (rend30d: {v30:+.2f}% | rend90d: {v90:+.2f}%)")
            return "\n".join(lineas) + "\n\n"

        def _fci_contexto_txt():
            fci = ctx.get("fci_contexto", {})
            fondos = fci.get("fondos", [])
            if not fondos:
                return ""
            arsx = fci.get("arsx_30d", 0)
            señal = fci.get("señal", "NEUTRO")
            candidatos = fci.get("candidatos_rf", {})
            valor_cuentas = fci.get("valor_usd_cuentas", {})
            total_usd = sum(valor_cuentas.values())
            header_usd = f" | total ${total_usd:.0f}" if total_usd > 0 else ""
            lineas = [f"Cartera FCI (ARS=X 30d: {arsx:+.2f}% | señal: {señal}{header_usd}):"]
            for f in fondos:
                alpha_mark = "✓" if f["alpha_30d"] >= 0 else "✗"
                lineas.append(
                    f"  [{f['tipo']}] {f['fondo']} | "
                    f"30d: {f['rend_30d']:+.2f}% | alpha vs USD: {f['alpha_30d']:+.2f}% {alpha_mark}"
                )
            for cuenta, c in candidatos.items():
                entidad = "BBVA" if "BBVA" in cuenta else "Santander"
                v30 = c.get("variacion30dias", 0) or 0
                lineas.append(f"  RF deprimido {entidad}: {c['fondo']} (30d: {v30:+.2f}%)")
            return "\n".join(lineas) + "\n\n"

        gains_symbols = [p["symbol"] for p in ctx.get("portfolio", []) if p.get("gains_candidate")]
        gains_txt = f"Posiciones con ganancia ≥${ctx.get('min_ganancia', 100):.0f} (candidatas a captura): " + (
            ", ".join(gains_symbols) if gains_symbols else "(ninguna)"
        )
        _plan = ia_config.get("plan", {})
        _meta_capital = _plan.get("meta_capital", "1.2M USD")
        _meta_año = _plan.get("meta_año", "2030")
        _ingreso_pct = _plan.get("ingreso_pasivo_pct", "≥3%")
        _mision_extra = _plan.get("mision", "En crisis → Hold o sumar posiciones, nunca vender por pánico.")
        prompt = (
            f"Sos el agente de inversión autónomo. Misión: acumular capital hacia {_meta_capital} en {_meta_año} "
            f"generando ingresos pasivos {_ingreso_pct}/año. Foco en dividendos, uso moderado de apalancamiento IB. "
            f"{_mision_extra}\n\n"
            f"Fecha: {ctx.get('fecha')}\n\n"
            f"Portfolio actual (Stock):\n{_portfolio_txt()}\n\n"
            f"{gains_txt}\n\n"
            f"Rebalanceo — diversificación actual (▼=subponderado, ▲=sobreponderado, ✓=equilibrado):\n"
            f"{_rebalanceo_txt()}\n\n"
            f"Ranking rebalanceo (top 5 por motor estructural):\n{_ranking_txt()}\n\n"
            f"Oportunidades BUY detectadas por el sistema:\n{_oport_buy_txt()}\n\n"
            f"Oportunidades SELL detectadas por el sistema:\n{_oport_sell_txt()}\n\n"
            f"Candidatos externos (consenso ≥ {ia_config.get('gate_consenso_min', 4)}):\n{_candidatos_txt()}\n\n"
            f"{_fci_contexto_txt()}"
            f"{_fci_rotacion_txt()}"
            f"Límites: monto_base=${ctx.get('pinvertir', 170):.0f} (se ajusta al precio del activo) | "
            f"leverage_max={ia_config.get('leverage_max', 1.8)}x | "
            f"inst_score_min={ia_config.get('gate_inst_score_min', 0.5)}\n\n"
            "Para BUY: cruzar oportunidades BUY del sistema con candidatos externos y ranking rebalanceo. "
            "Priorizar los que aparecen en más de una fuente y alineen con dimensiones subponderadas (▼). "
            "Para posiciones [GAINS?] o SELL del sistema: evaluá si el contexto justifica captura (SELL) u HOLD. "
            "Si el SELL es sobre un FCI de Renta Variable, en el motivo indicar hacia qué fondo de Renta Fija rotar.\n\n"
            "Producí UNA decisión con formato JSON exacto:\n"
            '{"decision": "BUY|SELL|HOLD|ALERTA", "simbolo": "TICKER_O_VACIO", '
            '"monto": 0, "motivo": "explicación en 2-3 oraciones completas: qué acción, por qué ahora, qué se espera lograr. Sin abreviaturas."}'
        )
        result = self._call_claude(prompt, api_key, "ClaudeAPIP", max_tokens=500, timeout=20)
        return result if result and "decision" in result else None

    def _gains_capture_categorias(self, vehiculo, positions):
        """Resuelve categoriaActivo por simbolo segun el vehiculo.

        Stock la tiene en market (fuente de verdad, incluye simbolos fuera de cartera); Crypto no
        esta en market, asi que sale de inversion, que es donde vive su categoria.
        """
        if vehiculo == "Stock":
            return self.Market.load_symbols(self.account)
        return {p.get("ticket"): p.get("categoriaActivo") for p in positions if p.get("ticket")}

    def _gains_capture_run(self, vehiculo="Stock"):
        _gc_logger = logging.getLogger("GainsCapture")

        params = self._load_params(vehiculo)
        if not params:
            return
        if not params.get("gains_capture"):
            _gc_logger.warning(f"_gains_capture_run: gains_capture no configurado en sesion {vehiculo} → SKIP")
            return

        _gc_cfg = DataHub.gains_config(vehiculo, "gains_capture")
        min_roi = _gc_cfg["min_roi"]
        min_ganancia = _gc_cfg["min_ganancia"]
        rsi_violento = float(params["gains_capture"].get("rsi_violento", GC_RSI_VIOLENTO.get(vehiculo, 0)))
        gc_modo = DataHub.modo_operacion  # semáforo único del sistema — GainsCapture no tiene switch propio

        _claude_key = None
        try:
            _ses = BDsystem.get_sesion_by_vehiculo("ClaudeAPIP")
            _claude_key = _ses["userapi"].decode("utf-8") if _ses else None
        except Exception as e:
            _gc_logger.error(f"GainsCapture: ClaudeAPIP no disponible → {e}")

        positions = self.PlanInversion.select_inversion(tipoin=vehiculo, ticket="all")
        conid_map = {p.get("ticket"): (p.get("conid"), p.get("useraccount")) for p in positions}
        # la cuenta la traen las posiciones (`useraccount`) y es la que se usa para consultar los
        # lotes. `self.account` no sirve: es siempre la de Stock, porque DashBot se construye sobre
        # esa sesion, y en Crypto logueaba <cuenta_ib> contra posiciones B0000001
        _cuentas_pos = sorted({p.get("useraccount") for p in positions if p.get("useraccount")})
        # la cuenta de la sesion del vehiculo no se loguea —es la misma— pero se contrasta: un
        # descuadre deja toda consulta por cuenta vacia sin excepcion y el sintoma visible seria
        # "sin lotes en ganancia", que se lee como una posicion que no califica
        _account_ses = (BDsystem.get_sesion_by_vehiculo(vehiculo) or {}).get("idcuenta")
        if _cuentas_pos and _account_ses not in _cuentas_pos:
            _gc_logger.error(
                f"GainsCapture({vehiculo}): la cuenta de la sesion ({_account_ses or '-'}) no esta "
                f"entre las de las posiciones ({','.join(_cuentas_pos)})"
            )
        categories = self._gains_capture_categorias(vehiculo, positions)
        symbols_gain = [s for s in DataHub.get_info_symbols_gain() if s.get("vehiculo") == vehiculo]

        symbols_in_gain = [s.get("symbol") for s in symbols_gain if s.get("symbol")]

        candidatos = [x for x in symbols_in_gain if categories.get(x) == "N"]

        # la config es estatica: se loguea al cargarla y cuando cambia, como ya hace Preservation.
        # Repetirla en cada corrida son ~96 lineas/dia que no dicen nada nuevo
        _cfg_snap = (min_roi, min_ganancia, rsi_violento, gc_modo)
        if self._gc_config_log.get(vehiculo) != _cfg_snap:
            self._gc_config_log[vehiculo] = _cfg_snap
            _gc_logger.warning(
                f"GainsCapture({vehiculo}): config cargada | min_roi={min_roi:.0%} | "
                f"min_gan={min_ganancia} | rsi_violento={rsi_violento or 'sin filtro'} | modo={gc_modo}"
            )

        self._gains_capture_expirar_pendientes()

        # los tres descartes de abajo son `continue` mudos y cada uno responde una pregunta distinta
        # de calibracion: no es lo mismo "ningun lote llega al ROI" que "llega pero no paga la friccion"
        _desc = {"sin_lotes": 0, "roi_lote": 0, "sin_escenario": 0, "sin_violencia": 0}

        for sym_data in symbols_gain:
            symbol = sym_data.get("symbol")
            categ = categories.get(symbol)
            if categ != "N":
                _gc_logger.debug(f"GainsCapture({symbol}): categoriaActivo={categ!r} != 'N' → SKIP")
                continue

            list_gain = sym_data.get("list_gain", [])
            if not list_gain:
                _desc["sin_lotes"] += 1
                continue

            # min_roi filtra LOTES (calidad: solo entran lotes maduros); min_ganancia filtra
            # ESCENARIOS (fricción: la orden completa debe justificar comisión e impuesto)
            lotes_validos = []
            for lote in list_gain:
                last_l = lote.get("last", 0)
                cantidad = lote.get("cantidad", 0)
                costo_lote = lote.get("costo lote", 0)
                if costo_lote <= 0:
                    continue
                roi_lote = (last_l * cantidad - costo_lote) / costo_lote
                if roi_lote >= min_roi:
                    lotes_validos.append(lote)

            if not lotes_validos:
                _desc["roi_lote"] += 1
                continue

            # Escenarios sobre los lotes que califican — maximiza_sell_lotes() reparte por conteo
            # de lotes completos, así que los escalones inalcanzables quedan en cero y se filtran
            ventas = DataHub.maximiza_sell_lotes(
                list_gain=lotes_validos,
                position=sym_data.get("position"),
                costobase=sym_data.get("costobase"),
            )
            escenarios = {
                k: v for k, v in ventas.items() if v["cantidad sell"] > 0 and v["profit"] >= min_ganancia
            }
            if not escenarios:
                _desc["sin_escenario"] += 1
                continue

            claves = list(escenarios)
            escenarios_disponibles = [k.strip() for k in claves]
            _ref = escenarios[claves[-1]]
            roi_ref = _ref["roi"]
            ganancia_ref = _ref["profit"]
            last = sym_data.get("last", 0)
            conid, account = conid_map.get(symbol, (None, None))

            # Contexto de la posicion completa: los lotes en ganancia pueden ser los unicos en verde
            # de una posicion en rojo, y venderlos sube el costo promedio del remanente
            _posicion = float(sym_data.get("position") or 0)
            _costobase = float(sym_data.get("costobase") or 0)
            roi_posicion = (last * _posicion - _costobase) / _costobase if _costobase > 0 else 0
            avgcost_actual = _costobase / _posicion if _posicion > 0 else 0

            _gc_logger.warning(
                f"GainsCapture: {symbol} → ROI={roi_ref:.1%} (${ganancia_ref:.2f}) | "
                f"{len(lotes_validos)}/{len(list_gain)} lotes | escenarios={escenarios_disponibles}"
            )

            # Vehiculo sin rama de trama: el candidato queda logueado (observacion) pero no se
            # evalua con Claude ni se propone - no tiene sentido pagar una decision que no se puede ejecutar
            if vehiculo not in DataHub.gains_capture_vehiculos_trama:
                _gc_logger.warning(
                    f"GainsCapture[{vehiculo}]({symbol}): candidato en observacion - vehiculo sin trama de orden"
                )
                continue

            state = self.gains_capture_state.get(symbol, {})
            estado = state.get("estado", "normal")

            if estado == "esperando_reset":
                self.gains_capture_state[symbol] = {**state, "estado": "normal"}
                write_json_tmp("gains_capture_state.json", self.gains_capture_state)
                _gc_logger.warning(f"GainsCapture({symbol}): reset completado → normal")
                estado = "normal"

            if estado == "pendiente_autorizacion":
                # Se refresca en el lugar, no se cancela y recrea. Cancelar+recrear reemitia la
                # misma decision en cada vuelta —FIRY el 2026-09-22: 18 filas en incidencias entre
                # 12:32 y 21:04, con el ROI clavado en 39.6% ($220) diez vueltas seguidas, de las
                # 14:02 a las 18:34— y cada una pagaba una evaluacion de Claude, dejaba su fila
                # pendiente y estrenaba pendiente_id, matando el boton del mensaje anterior.
                #
                # La decision no cambiaba; lo que envejece son sus numeros, y los dos salen de
                # `last`: el limite y la cantidad del escenario (mas precio → mas lotes sobre
                # min_roi → mas para vender).
                _pend = state.get("pendiente") or {}
                _esc = next((k for k in escenarios if k.strip() == _pend.get("escenario")), None)
                # se recalcula todo el escenario, no solo el precio: la cantidad del escenario sale
                # de los lotes que superan min_roi con el precio de ahora, asi que cuando el precio
                # sube entran lotes nuevos y hay mas para vender. Congelar la qty mostraba menos de
                # lo vendible y mandaba esa cantidad vieja al aprobar
                _q = self._gains_capture_qty(
                    vehiculo, account, symbol, escenarios[_esc], sym_data.get("position"),
                    min_ganancia, _gc_logger,
                ) if _esc else None
                if not _q or _q["motivo"]:
                    # o la clase dejo de calificar, o ya no hay cantidad vendible (todo comprometido,
                    # o la ganancia no llega al minimo tras el recorte). Cambio la decision, no el
                    # precio: vence y sigue al flujo normal, que la re-evalua con Claude desde cero
                    _causa = (
                        f"la clase {_pend.get('escenario')!r} ya no esta entre {escenarios_disponibles}"
                        if not _q else f"sin cantidad vendible ({_q['motivo']})"
                    )
                    state = {**state, "estado": "normal", "pendiente": None}
                    self.gains_capture_state[symbol] = state
                    DataHub.del_alert(f"gc_{symbol}")
                    write_json_tmp("gains_capture_state.json", self.gains_capture_state)
                    self._gains_capture_registrar_respuesta(
                        symbol, "CANCELLED", "vencida", f"vencida sin respuesta: {_causa}", _pend,
                    )
                    _gc_logger.warning(f"GainsCapture({symbol}): {_causa} → propuesta vencida, se re-evalua")
                    estado = "normal"
                else:
                    _sd = escenarios[_esc]
                    _lmt = DataHub.quantiza_precio(vehiculo, symbol, last * 0.995)
                    _det_pend = _pend.get("det") or {}
                    _msg = self._gains_capture_msg(
                        symbol,
                        _sd["roi"],
                        _q["ganancia"],
                        _esc.strip(),
                        _sd["lotes"],
                        _q["qty"],
                        DataHub.format_precio(vehiculo, symbol, _lmt),
                        (_det_pend.get("claude") or {}).get("razon", ""),
                        DataHub.info.get(symbol, {}).get("datos_tecnicos", {}),
                    )
                    if _msg == state.get("pendiente_msg"):
                        # nada que mostrar distinto: reescribir el chat con el mismo texto solo
                        # mueve el mensaje al pie y hace ruido
                        _gc_logger.debug(f"GainsCapture({symbol}): pendiente sin cambios → esperando")
                        continue
                    # registrar=False: la incidencia de esta propuesta ya esta en la tabla, esto es
                    # el mismo hecho con otros numeros. hash_id reescribe el mensaje del chat
                    DataHub.add_alert(
                        _msg,
                        telegram=True,
                        tipo="orden",
                        markup=self._gains_capture_markup(symbol, state.get("pendiente_id")),
                        hash_id=f"gc_{symbol}",
                        registrar=False,
                    )
                    # qty y position se reescriben porque _gains_capture_aprobar() manda las del
                    # pendiente tal cual y revalida el gate H5 contra ellas: si el mensaje dice una
                    # cantidad y el estado guarda otra, el boton vende la vieja.
                    # `pendiente_ts` NO se toca: el TTL mide cuanto lleva el usuario sin decidir, no
                    # cuanto hace del ultimo refresco. Reiniciarlo vuelve inmortal a la propuesta,
                    # que es justo lo contrario de lo que el TTL existe para acotar
                    self.gains_capture_state[symbol] = {
                        **state,
                        "pendiente": {
                            **_pend,
                            "qty": _q["qty"],
                            "position": _q["pos"],
                            "lmt_price": _lmt,
                            "det": {
                                **_det_pend,
                                "roi_escenario": _sd["roi"],
                                "ganancia_escenario": _q["ganancia"],
                                "lotes": _sd["lotes"],
                                "orden": {"qty": _q["qty"], "lmt_price": _lmt},
                            },
                        },
                        "pendiente_msg": _msg,
                    }
                    write_json_tmp("gains_capture_state.json", self.gains_capture_state)
                    _gc_logger.warning(
                        f"GainsCapture({symbol}): propuesta refrescada (clase {_esc.strip()}, "
                        f"qty {_pend.get('qty')}→{_q['qty']}, "
                        f"LMT ${DataHub.format_precio(vehiculo, symbol, _lmt)}) — sigue pendiente"
                    )
                    continue

            if estado == "escalon_pendiente":
                _gc_logger.debug(f"GainsCapture({symbol}): escalon_pendiente → esperando fill")
                continue

            # Fuera de la sesion regular el precio no se mueve y la orden no se puede ejecutar: la
            # consulta a Claude devuelve lo mismo que la ultima. De los 425 "esperar" de FIRY en
            # agentes_venta.log, 320 se pidieron con el mercado cerrado. Va despues del bloque de
            # pendientes a proposito: una propuesta viva se sigue refrescando y venciendo igual.
            # Crypto opera 24x7 y mercado_abierto() lo devuelve siempre abierto
            if not DataHub.mercado_abierto(vehiculo, con_horario=True):
                _gc_logger.debug(f"GainsCapture({symbol}): {vehiculo} fuera de sesion → no se consulta a Claude")
                continue

            # La violencia del movimiento es regla fija, no criterio de Claude: bajo el umbral no hay
            # nada que preguntarle. Sin RSI tampoco se consulta: no se puede afirmar que haya un pico.
            # Va despues del bloque de pendientes: una propuesta viva no se retira porque el RSI afloje
            datos_tecnicos = DataHub.info.get(symbol, {}).get("datos_tecnicos", {})
            _rsi_d = datos_tecnicos.get("diaria", {}).get("rsi")
            if rsi_violento and (not _rsi_d or float(_rsi_d) < rsi_violento):
                _desc["sin_violencia"] += 1
                _gc_logger.debug(
                    f"GainsCapture({symbol}): RSI_d={_rsi_d if _rsi_d else 'N/D'} < {rsi_violento:.0f} → "
                    f"sin movimiento violento, no se consulta a Claude"
                )
                continue

            _espera = state.get("espera") or {}
            if (
                _espera.get("clases") == escenarios_disponibles
                and abs(roi_ref - _espera.get("roi", 0)) < GC_ESPERA_ROI
                and (time.time() - _espera.get("ts", 0)) < GC_ESPERA_TTL
            ):
                _gc_logger.debug(
                    f"GainsCapture({symbol}): roi={roi_ref:.1%} → sigue el ESPERAR de Claude "
                    f"(roi {_espera.get('roi', 0):.1%}), sin consulta nueva"
                )
                continue

            claude_result = None
            if _claude_key:
                claude_result = self._gains_capture_claude_eval(
                    symbol, last, datos_tecnicos, _claude_key, escenarios, roi_posicion, avgcost_actual
                )
                # Nota: logging en json_audit_log se hace DESPUÉS de insertar en order_trader
                # (cuando ya existe clientOrderId). Aquí registramos en symbol_decision_history.
                try:
                    # el panel Symbol Events solo muestra la columna mensaje, asi que lleva lo que
                    # hace falta para entender la decision sin abrir el json: que decidio, sobre
                    # que clase, con que ROI y RSI, y el motivo. urgencia se saco: Claude nunca lo
                    # devuelve (accion/escenario/razon), siempre logueaba None
                    _razon = claude_result.get("razon") or ""
                    _clase = (claude_result.get("escenario") or "").strip()
                    _partes = [claude_result.get("accion") or "?"]
                    if _clase:
                        _partes.append(f"clase {_clase}")
                    _partes.append(f"ROI {roi_ref:.1%}")
                    if _rsi_d:
                        _partes.append(f"RSI_d {float(_rsi_d):.1f}")
                    self.RepositorioOportunidades.insert_symbol_decision_history(
                        symbol=symbol,
                        agente="GainsCapture",
                        tag="CLAUDE",
                        mensaje=f"{' | '.join(_partes)} — {_razon[:160]}" if _razon else " | ".join(_partes),
                        json_contexto={
                            "accion": claude_result.get("accion"),
                            "escenario": _clase or None,
                            "roi": round(float(roi_ref), 4),
                            "rsi_d": float(_rsi_d) if _rsi_d else None,
                            "razon": _razon[:300] or None,
                        },
                        order_trader_id=None,
                        dedup_key=f"{claude_result.get('accion') or '?'}|{_clase}",
                        account=account
                    )
                except Exception as _e:
                    _gc_logger.debug(f"[SYMBOL_HISTORY] {symbol}: error registrando CLAUDE → {_e}")

            if not claude_result or claude_result.get("accion") != "vender":
                razon = claude_result.get("razon", "") if claude_result else "sin evaluación"
                _gc_logger.warning(
                    f"GainsCapture({symbol}): roi={roi_ref:.1%} gain=${ganancia_ref:.0f} → ESPERAR — {razon}"
                )
                # solo se memoriza una respuesta real: sin evaluacion (sin clave o fallo de la API)
                # no hay decision que recordar y el proximo turno tiene que volver a intentar
                if claude_result:
                    self.gains_capture_state[symbol] = {
                        **state,
                        "espera": {"ts": time.time(), "roi": roi_ref, "clases": escenarios_disponibles},
                    }
                    write_json_tmp("gains_capture_state.json", self.gains_capture_state)
                continue

            # Claude dijo vender: el "esperar" anterior deja de valer, y los estados que siguen se
            # arman con **state
            state = {**state, "espera": None}

            # Si Claude elige una clase que no está entre las válidas, se usa la más chica (fail-closed)
            _elegido = (claude_result.get("escenario") or "").strip()
            escenario_key = next((k for k in claves if k.strip() == _elegido), claves[0])
            sell_data = escenarios[escenario_key]
            roi_ref = sell_data["roi"]
            _q = self._gains_capture_qty(
                vehiculo, account, symbol, sell_data, sym_data.get("position"), min_ganancia, _gc_logger
            )
            vender_qty, ganancia_ref, _pos = _q["qty"], _q["ganancia"], _q["pos"]
            _comprometida, _disp = _q["comprometida"], _q["disponible"]
            if _q["motivo"] == "qty_cero":
                _gc_logger.warning(
                    f"GainsCapture({symbol}): Claude decidió vender (clase={escenario_key.strip()}) pero "
                    f"vender_qty=0 (lotes_validos={len(lotes_validos)}) → anulado por regla fija, sin orden"
                )
                try:
                    self.RepositorioOportunidades.insert_symbol_decision_history(
                        symbol=symbol,
                        agente="GainsCapture",
                        tag="CANCELLED",
                        mensaje=f"vender_qty=0 escenario={escenario_key.strip()} lotes={len(lotes_validos)}",
                        json_contexto={
                            "escenario": escenario_key.strip(),
                            "lotes_validos": len(lotes_validos),
                            "lotes_en_ganancia": len(list_gain),
                            "roi_escenario": round(float(roi_ref), 4),
                        },
                        order_trader_id=None
                    )
                except Exception as _e:
                    _gc_logger.debug(f"[SYMBOL_HISTORY] {symbol}: error registrando CANCELLED (vender_qty=0) → {_e}")
                continue

            if _q["motivo"] == "sin_disponible":
                _gc_logger.warning(
                    f"GainsCapture({symbol}): position {_pos} ya comprometida en ventas vivas "
                    f"({_comprometida:g}) → sin orden"
                )
                continue

            if _q["recortada"]:
                _gc_logger.warning(
                    f"GainsCapture({symbol}): qty {_q['qty_escenario']} > disponible {_disp} "
                    f"(position {_pos} − comprometida {_comprometida:g}) → recortado a {vender_qty} "
                    f"(ganancia prorrateada ${ganancia_ref:.0f})"
                )
            if _q["motivo"] == "ganancia_insuficiente":
                _gc_logger.warning(
                    f"GainsCapture({symbol}): tras recorte ${ganancia_ref:.0f} < min_ganancia "
                    f"${min_ganancia:.0f} → sin orden"
                )
                try:
                    self.RepositorioOportunidades.insert_symbol_decision_history(
                        symbol=symbol,
                        agente="GainsCapture",
                        tag="CANCELLED",
                        mensaje=f"qty recortada a disponible={_disp}, ganancia < min_ganancia",
                        json_contexto={
                            "escenario": escenario_key.strip(),
                            "position": _pos,
                            "comprometida": _comprometida,
                            "disponible": _disp,
                            "ganancia_prorrateada": round(float(ganancia_ref), 2),
                            "min_ganancia": min_ganancia,
                        },
                        order_trader_id=None
                    )
                except Exception as _e:
                    _gc_logger.debug(f"[SYMBOL_HISTORY] {symbol}: error registrando CANCELLED (recorte) → {_e}")
                continue

            lmt_price = DataHub.quantiza_precio(vehiculo, symbol, last * 0.995)
            lmt_txt = DataHub.format_precio(vehiculo, symbol, lmt_price)
            _det = {
                "tipo": "gains_capture",
                "roi_escenario": roi_ref,
                "ganancia_escenario": ganancia_ref,
                "lotes": sell_data["lotes"],
                "escenario": escenario_key.strip(),
                "vehiculo": vehiculo,
                "modo": gc_modo,
                "claude": claude_result,
                "orden": {"qty": vender_qty, "lmt_price": lmt_price},
            }

            trama = DataHub.build_trama_sell(
                vehiculo, account, symbol, conid, vender_qty, price=lmt_price, intent="GAINS"
            )
            if not trama:
                _gc_logger.warning(
                    f"GainsCapture[{vehiculo}]({symbol}): sin trama para el vehiculo → sin orden "
                    f"(qty={vender_qty} lmt={lmt_price})"
                )
                continue

            # Fail-closed — solo AUTONOMO ejecuta en vivo, cualquier otro valor (incluido uno no
            # reconocido) pide confirmación por Telegram. GainsCapture siempre notifica: nunca
            # ejecuta solo, así que silenciarlo en OBSERVACION solo haría perder oportunidades
            if gc_modo != "AUTONOMO":
                razon = claude_result.get("razon", "")
                msg = self._gains_capture_msg(
                    symbol,
                    roi_ref,
                    ganancia_ref,
                    escenario_key.strip(),
                    sell_data["lotes"],
                    vender_qty,
                    lmt_txt,
                    razon,
                    datos_tecnicos,
                )
                # mismos botones que la propuesta IA. Los comandos /ok_SYMBOL y /no_SYMBOL siguen
                # funcionando: sirven para mensajes viejos y si el callback falla.
                # El pendiente_id viaja en el callback: el chat acumula propuestas viejas del mismo
                # simbolo y sin el, tocar el boton de un mensaje de hace una hora ejecutaba la
                # propuesta vigente — otra clase, otro precio
                pendiente_id = int(datetime.now().timestamp())
                markup = self._gains_capture_markup(symbol, pendiente_id)
                # via add_alert y no exec_modulo_async: _gains_capture_run corre DENTRO de la
                # corrutina del agente, y ahi create_task() queda pendiente y se descarta cuando
                # run_until_complete corta el loop — el mensaje no salia nunca. El flush si se
                # awaitea desde el hilo. Ademas add_alert deja registro en incidencias
                # hash_id: la propuesta nueva del simbolo borra del chat a la anterior, asi no
                # quedan mensajes vencidos con botones que ya no ejecutan
                # dedup_key: una propuesta que vence y se re-evalua es el MISMO hecho, no uno nuevo —
                # FIRY abrio 41 filas entre el 22-09 y el 3-11 por reabrirse ~1 vez por dia. Con
                # renotify el aviso sigue saliendo por Telegram, que es lo que antes obligaba a
                # emitirla sin clave: el usuario tiene que poder autorizarla
                DataHub.add_alert(msg, telegram=True, tipo="orden", markup=markup, hash_id=f"gc_{symbol}",
                                  dedup_key=f"gc_{symbol}", renotify=3600)
                self.gains_capture_state[symbol] = {
                    **state,
                    "estado": "pendiente_autorizacion",
                    "pendiente_id": pendiente_id,
                    "pendiente_msg": msg,
                    "pendiente": {
                        "escenario": escenario_key.strip(),
                        "vehiculo": vehiculo,
                        "qty": vender_qty,
                        # la revalidacion del gate cruzado al aprobar necesita contra que comparar
                        "position": _pos,
                        "lmt_price": lmt_price,
                        "conid": str(conid) if conid else None,
                        "account": account,
                        "det": _det,
                    },
                    "pendiente_ts": datetime.now().isoformat(),
                }
                write_json_tmp("gains_capture_state.json", self.gains_capture_state)
                _gc_logger.warning(f"GainsCapture({symbol}): propuesta enviada [{gc_modo}] (confirmación pendiente)")
                continue

            try:
                response = DataHub.preservation_send_order(vehiculo, trama)
                order_id = DataHub.preservation_extract_order_id(response)

                # Un rechazo del broker no levanta excepcion: vuelve como response vacio. Sin este
                # corte el simbolo queda en escalon_pendiente, que no expira, esperando un fill que
                # no va a llegar nunca
                if not order_id or str(order_id) in ("None", "null", ""):
                    _gc_logger.error(
                        f"GainsCapture[{vehiculo}]({symbol}): el broker no devolvio order_id → sin escalon, "
                        f"reintenta el proximo ciclo | response={response}"
                    )
                    DataHub.add_alert(
                        f"⚠️ GainsCapture {symbol}: orden rechazada por el broker — sin order_id",
                        telegram=True, tipo="orden",
                    )
                    continue

                self.gains_capture_state[symbol] = {
                    **state,
                    "estado": "escalon_pendiente",
                    "escalon_order_id": str(order_id) if order_id else None,
                    "last_check": datetime.now().isoformat(),
                }
                write_json_tmp("gains_capture_state.json", self.gains_capture_state)
                try:
                    if order_id and str(order_id) not in ("None", "null", ""):
                        limit_price = float(round(lmt_price * 0.99, 2))
                        values = {
                            "account": account,
                            "vehiculo": vehiculo,
                            "conid": int(conid or 0),
                            "orderType": "LMT",
                            "price": lmt_price,
                            "side": "SELL",
                            "tif": "DAY",
                            "quantity": float(vender_qty),
                            "clientOrderId": str(order_id),
                            "stampPlace": datetime.now(),
                            "stampSubmit": datetime.now(),
                            "hash_id_oportunidad": state.get("hash_id_Op"),
                            "json_detalle": json.dumps(_det),
                            "intent": "GAINS",
                        }
                        self.RepositorioOportunidades.insert_order_trader(values=values, symbol=symbol)
                        # Registrar en json_audit_log (ENVIADA)
                        try:
                            self.RepositorioOportunidades.append_order_audit_log(
                                order_id=str(order_id),
                                tag="ENVIADA",
                                mensaje=f"GainsCapture: LMT SELL {vender_qty} @ ${lmt_txt}",
                                data={
                                    "order_id": str(order_id),
                                    "qty": vender_qty,
                                    "lmt_price": lmt_price,
                                    "escenario": escenario_key.strip(),
                                    "modo": gc_modo
                                }
                            )
                        except Exception as _e:
                            _gc_logger.debug(f"[ORDER_AUDIT] {symbol}: error registrando ENVIADA → {_e}")
                        # Registrar en symbol_decision_history (ENVIADA)
                        try:
                            self.RepositorioOportunidades.insert_symbol_decision_history(
                                symbol=symbol,
                                agente="GainsCapture",
                                tag="ENVIADA",
                                mensaje=f"LMT SELL {vender_qty} @ ${lmt_txt}",
                                json_contexto={
                                    "order_id": int(order_id) if order_id else None,
                                    "qty": float(vender_qty),
                                    "lmt_price": round(float(lmt_price), 4),
                                    "nivel_roi": round(float(roi_ref), 4)
                                },
                                order_trader_id=None
                            )
                        except Exception as _e2:
                            _gc_logger.debug(f"[SYMBOL_HISTORY] {symbol}: error registrando ENVIADA → {_e2}")
                    self.RepositorioOportunidades.insert_preservation_order(
                        account,
                        vehiculo,
                        symbol,
                        str(conid),
                        str(order_id),
                        lmt_price,
                        float(vender_qty),
                        json.dumps(_det),
                    )
                except Exception as _e:
                    _gc_logger.error(f"GainsCapture({symbol}): insert_preservation_order → {_e}")
                DataHub.add_alert(
                    f"📈 GainsCapture {symbol}: vendiendo {vender_qty} LMT ${lmt_txt} "
                    f"escenario={escenario_key.strip()} — order_id={order_id}",
                    telegram=True, tipo="orden",
                )
                _gc_logger.warning(
                    f"GainsCapture({symbol}): LMT SELL {vender_qty} @ {lmt_txt} "
                    f"escenario={escenario_key.strip()} roi_lote={roi_ref:.1%} order_id={order_id}"
                )
            except Exception as e:
                _gc_logger.error(f"GainsCapture({symbol}): error enviando orden → {e}")

        # constancia de corrida, simetrica a la de Preservation: sin esto todos los descartes son
        # `continue` mudos y el log no distingue "corrio y no habia candidatos" de "no corrio".
        # Pero la respuesta cambia rara vez y ~48 corridas/dia por vehiculo escribian el mismo
        # desglose, asi que se emite solo cuando algo se movio y `repetidas` dice cuantas corridas
        # mudas hubo antes — mismo criterio que symbol_decision_history.veces
        # Pasado _LATIDO_SEG se emite igual aunque nada haya cambiado: sin eso el silencio no se
        # distingue de un agente caido, que es lo que pasa apenas el desglose se estabiliza
        _run_snap = (len(positions), len(symbols_in_gain), len(candidatos), tuple(sorted(_desc.items())))
        _prev, _veces, _ultimo = self._gc_run_log.get(vehiculo, (None, 0, 0))
        if _run_snap == _prev and (time.time() - _ultimo) < self._LATIDO_SEG:
            self._gc_run_log[vehiculo] = (_prev, _veces + 1, _ultimo)
        else:
            self._gc_run_log[vehiculo] = (_run_snap, 0, time.time())
            _rep = f" | repetidas={_veces}" if _veces else ""
            _gc_logger.warning(
                f"GainsCapture({vehiculo}): {len(positions)} posiciones | {len(symbols_in_gain)} en ganancia | "
                f"{len(candidatos)} con categoriaActivo='N' | account={','.join(_cuentas_pos) or '-'}"
            )
            _gc_logger.warning(
                f"GainsCapture({vehiculo}): CIERRE | sin lotes en ganancia={_desc['sin_lotes']} | "
                f"ningun lote llega a min_roi={_desc['roi_lote']} | ningun escenario llega a "
                f"min_ganancia={_desc['sin_escenario']} | sin movimiento violento={_desc['sin_violencia']}{_rep}"
            )

    def _gains_capture_claude_eval(
        self,
        symbol: str,
        last: float,
        datos_tecnicos: dict,
        api_key: str,
        escenarios: dict,
        roi_posicion: float,
        avgcost_actual: float,
    ) -> dict | None:
        d = datos_tecnicos.get("diaria", {})
        s = datos_tecnicos.get("semanal", {})
        rsi_d = d.get("rsi")
        rsi_w = s.get("rsi")
        macd_val = d.get("macd")
        macd_estado = "alcista" if macd_val and macd_val > 0 else ("bajista" if macd_val and macd_val < 0 else "neutro")
        ema50 = (d.get("ema(20,50,100,200)") or {}).get("EMA50")
        ema200 = (d.get("ema(20,50,100,200)") or {}).get("EMA200")
        ema50_rel = ("sobre" if last > ema50 else "bajo") if ema50 else "N/D"
        ema200_rel = ("sobre" if last > ema200 else "bajo") if ema200 else "N/D"

        def _f(v, fmt="{:.1f}", default="N/D"):
            return fmt.format(v) if v is not None else default

        descripciones = {
            "25%": "momentum presente, asegurar algo conservador\n",
            "33%": "señales mixtas, venta moderada\n",
            "100%": "spike claro o sobrecompra extrema, salida total del lote\n",
        }
        escenarios_disponibles = [k.strip() for k in escenarios]
        opciones_texto = "".join(
            f"- '{k.strip()}': {descripciones[k.strip()]}"
            f"    {v['lotes']} lotes, ganancia ${v['profit']:.0f}, ROI {v['roi']:.1%}, "
            f"costo promedio del remanente {v['pos avgCost']:.4f}\n"
            for k, v in escenarios.items()
        )
        enum_escenarios = "|".join(f'"{e}"' for e in escenarios_disponibles)

        prompt = (
            f"Eres un agente de captura de ganancias para un portfolio especulativo de acciones volátiles.\n"
            f"El activo {symbol} cotiza a ${last:.2f}.\n"
            f"Posicion completa: ROI={roi_posicion:.1%}, costo promedio actual {avgcost_actual:.4f}.\n"
            f"Los lotes en ganancia pueden ser los unicos en verde de una posicion en rojo: venderlos\n"
            f"realiza la ganancia pero sube el costo promedio de lo que queda. Compara el costo promedio\n"
            f"del remanente de cada escenario contra el actual antes de elegir.\n\n"
            f"Técnico:\n"
            f"- RSI diario: {_f(rsi_d)} | RSI semanal: {_f(rsi_w)} | MACD: {macd_estado}\n"
            f"- Precio vs EMA50: {ema50_rel} | vs EMA200: {ema200_rel}\n\n"
            f"Determiná si el precio está en un SPIKE/TECHO (vender) o en TENDENCIA ALCISTA sostenida (esperar).\n"
            f"Si vendés, elegí el escenario según convicción (solo estas opciones son válidas para este símbolo,\n"
            f"por la cantidad de lotes en ganancia disponibles):\n"
            f"{opciones_texto}\n"
            f'Respondé SOLO con JSON: {{"accion": "vender"|"esperar", "escenario": {enum_escenarios}, "razon": "max 120 chars"}}'
        )
        result = self._call_claude(prompt, api_key, "ClaudeAPIP", max_tokens=200, timeout=15)
        return result if result and "accion" in result else None

    def _load_params(self, vehiculo):
        return load_vehiculo_params(vehiculo, self._params_cache, self.PlanInversion)


# Admistrador de mensajeria Telegram
class Telegram:
    def __init__(self):
        self.MostrarOpcionMenu_enTelegram = "menu"
        self.SentMessage = []
        self.DeleteMessageHash = []
        self.simulation = True

        # Control de frecuencia para TOP 10
        self.ultimo_top10_sell = {"ranking": [], "time": None}
        self.ultimo_top10_buy = {"ranking": [], "time": None}
        self.min_tiempo_top10 = 120  # segundos mínimo entre actualizaciones TOP 10

        # Token / ID que te da BotFather - personal (número)
        sesion = BDsystem.get_sesion_by_vehiculo("Chatbot")
        self.TOKEN = sesion["userapi"].decode("utf-8")
        self.CHAT_ID = int(sesion["iduser"])

        # 🔑 Definición de usuarios autorizados (Lista de Integers)
        self.userAuth = [self.CHAT_ID, 7726175446]

    # método para capturar cualquier mensaje de texto
    async def handle_segurity_message(self, update, context):

        chat_id = update.effective_chat.id
        nombre_usuario = update.effective_chat.first_name

        if chat_id not in self.userAuth:
            # 🛑 Acción de Seguridad: Loguea el ID del nuevo usuario
            self.logger.warning(textwrap.dedent(f"""
                  ==============================================================================================
                  handle_segurity_message(): 
                  = 
                  🚨 ACCESO DENEGADO. Nuevo chat_id para autorizar: {chat_id} | Nombre: {nombre_usuario}
                  ==============================================================================================

                  """))

            await update.message.reply_text(
                f"❌ Acceso Denegado. Por favor, contacta al administrador. ID de Chat asignado: `{chat_id}`",
                parse_mode="Markdown",
            )
            return

        # Si el usuario está en la lista:
        if update.message.text == "/start":
            await self.send_Telegram(f"¡Bienvenido de nuevo, {nombre_usuario}!")
            await self.handle_start()
        else:
            # Opcional: Reenvía el mensaje al chat interno (si quieres que el asistente responda)
            self._agregar_mensaje(f"👤 Telegram: {update.message.text}")
            # ... tu lógica de respuesta aquí ...

    def _texto_filtro_senal(self):
        if not self.filtro_senal:
            return "🎯 Señal: todas — tocá las que quieras recibir"
        activas = ", ".join(lbl for clave, lbl in self._SENAL_MENU if clave in self.filtro_senal)
        return f"🎯 Señal: {activas}"

    def _teclado_senal(self):
        """Teclado de toggles — Telegram no tiene multi-seleccion, se repinta el mismo mensaje."""
        filas, pareja = [], []
        for clave, lbl in self._SENAL_MENU:
            marca = "✅" if clave in self.filtro_senal else "⬜"
            pareja.append(InlineKeyboardButton(f"{marca} {lbl}", callback_data=f"senal_tog|{clave}"))
            if len(pareja) == 2:
                filas.append(pareja)
                pareja = []
        if pareja:
            filas.append(pareja)
        filas.append(
            [
                InlineKeyboardButton("🔄 Todas", callback_data="senal_todas"),
                InlineKeyboardButton("📨 Ver ahora", callback_data="senal_ver"),
                InlineKeyboardButton("☰ Menú", callback_data="menu_volver"),
            ]
        )
        return InlineKeyboardMarkup(filas)

    # Método para enviar menú principal
    async def handle_menu(self, update=None, context=None):
        CHAT_ID = [update.effective_chat.id] if update else self.userAuth

        await self.clear_bot_chat(CHAT_ID)

        n_alertas = len(DataHub.system_alerts)
        lbl_alertas = f"🚨 Alertas ({n_alertas})" if n_alertas else "🔕 Alertas"
        lbl_senal = f"🎯 Señal ({len(self.filtro_senal)})" if self.filtro_senal else "🎯 Señal"
        botones = [
            [
                InlineKeyboardButton("⬇️⬆️ Top(10)", callback_data="menu_top"),
                InlineKeyboardButton("⬇️ Sell", callback_data="menu_sell"),
                InlineKeyboardButton("⬆️ Buy", callback_data="menu_buy"),
            ],
            [
                InlineKeyboardButton("🎯 G/P Real", callback_data="performan"),
                InlineKeyboardButton("🟢🔴 Orders", callback_data="OrdersExec"),
                InlineKeyboardButton("🤖 BotTrader", callback_data="botrtrader"),
            ],
            [
                InlineKeyboardButton(lbl_alertas, callback_data="alertas"),
                InlineKeyboardButton(lbl_senal, callback_data="menu_senal"),
            ],
        ]
        menu_markup = InlineKeyboardMarkup(botones)

        await self.send_Telegram(
            texto="☰ Selecciona la categoría de mensajes que quieres recibir:",
            reply_markup=menu_markup,
        )

    # Menú a pedido del usuario: además del menú, reenvía las oportunidades vigentes
    async def handle_start(self, update=None, context=None):
        """/start y /menu: muestra el menú y reenvía las oportunidades vigentes para etiquetar."""
        await self.handle_menu(update, context)
        await self._flush_oportunidades_menu()

    # Aquí podrías iniciar/parar Telegram ------------------------------------------------------------------------
    async def toggle_telegram(self):
        def polling_callbackTelegram():
            try:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)

                # Construir app en el MISMO loop que hará polling
                self.telegram_app = ApplicationBuilder().token(self.TOKEN).connect_timeout(30).read_timeout(30).build()

                self.telegram_app.add_handler(CommandHandler("menu", self.handle_start))
                self.telegram_app.add_handler(CommandHandler("start", self.handle_start))
                self.telegram_app.add_handler(
                    MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_segurity_message)
                )
                self.telegram_app.add_handler(CallbackQueryHandler(self.handle_callback))
                self.telegram_app.add_handler(MessageHandler(filters.Regex(r"^/ok_\w+$"), self.handle_gains_capture_ok))
                self.telegram_app.add_handler(MessageHandler(filters.Regex(r"^/no_\w+$"), self.handle_gains_capture_no))

                # Captura errores de red dentro del loop de polling (ConnectError, NetworkError, etc.)
                async def _telegram_error_handler(update, context):
                    self.logger.warning(f"Telegram network error (ignorado): {context.error}")

                self.telegram_app.add_error_handler(_telegram_error_handler)

                # Enviar mensaje de bienvenida antes de polling
                async def _send_welcome():
                    await self.telegram_app.initialize()
                    self.bot = self.telegram_app.bot
                    modo = DataHub.modo_operacion
                    _emoji_modo = {"OBSERVACION": "🔴", "SUPERVISADO": "🟡", "AUTONOMO": "🟢"}
                    await self.send_Telegram(
                        f"🏁 Bot iniciado — {datetime.now().strftime('%d/%m %H:%M')}\n"
                        f"{_emoji_modo.get(modo, '⚪')} Modo operación: *{modo}*"
                    )
                    await self.handle_menu()
                    await self.telegram_app.shutdown()

                loop.run_until_complete(_send_welcome())

                # run_polling en el mismo loop donde se creó la app
                loop.run_until_complete(
                    self.telegram_app.run_polling(
                        allowed_updates=["message", "callback_query"],
                        drop_pending_updates=True,
                        bootstrap_retries=-1,
                    )
                )
            except Exception as e:
                self.logger.error(f"polling_callbackTelegram() error: {e}")
            finally:
                try:
                    loop.close()
                except:
                    pass

        try:
            if not self.estadoTelegram:
                self.estadoTelegram = True

                task_name = f"polling_callbackTelegram(On)"
                DataHub.procesos.append({"thread": {task_name: 1}})
                DataHub.manager_events.register_thread(
                    name=task_name,
                    target=polling_callbackTelegram,
                )

                self.logger.warning(f"Start: (toggle_telegram(On))")
        except Exception as e:
            self.logger.error(f"toggle_telegram(): {e}")
            traceback.print_exc()

    def _activar_telegram(self):
        self.exec_modulo_async(self.toggle_telegram())

    # envio de mensaje a Telegram
    async def send_Telegram(self, texto, hash_id=None, reply_markup=None):
        async def _send(bot, chat_id, text, markup):
            """Intenta con Markdown; si falla por parse error, reintenta sin parse_mode."""
            kwargs = {"chat_id": chat_id, "text": text}
            if markup is not None:
                kwargs["reply_markup"] = markup
            for mode in ("Markdown", None):
                try:
                    if mode:
                        kwargs["parse_mode"] = mode
                    else:
                        kwargs.pop("parse_mode", None)
                    msg = await bot.send_message(**kwargs)
                    return msg
                except BadRequest as e:
                    if mode and "parse" in str(e).lower():
                        continue
                    raise

        try:
            async with Bot(token=self.TOKEN) as bot:
                for CHAT_ID in self.userAuth:
                    if reply_markup is not None:
                        sent_message = await _send(bot, CHAT_ID, texto, reply_markup)
                        # con hash_id el mensaje pisa al anterior del mismo hash en el chat
                        await self._save_message(sent_message, CHAT_ID, hash_id)
                        return

                    elif hash_id is None:
                        sent_message = await _send(bot, CHAT_ID, texto, None)
                        await self._save_message(sent_message, CHAT_ID)
                        return

                    else:
                        botones = [
                            [
                                InlineKeyboardButton("✅ Aprobar", callback_data=f"aprobar|{hash_id}"),
                                InlineKeyboardButton("❌ Rechazar", callback_data=f"rechazar|{hash_id}"),
                            ]
                        ]
                        markup = InlineKeyboardMarkup(botones)
                        sent_message = await _send(bot, CHAT_ID, texto, markup)
                        await self._save_message(sent_message, CHAT_ID, hash_id=hash_id)
                        return
        except Exception as e:
            self.logger.warning(f"send_Telegram(): {e}")

    def put_order(self, symbol, vehiculo, account, opt, qty, price, conid=None, hash_id=None, razon="Orden ejecutada"):
        try:
            Ticker = TickerInfo(account=account, vehiculo=vehiculo)
            _, tip, tim = Ticker.params_order(vehiculo=vehiculo, elementos=0)
            order = Ticker.format_orden(vehiculo, symbol, conid, tip, price, opt, tim, qty)
            trama = {
                "account": account,
                "vehiculo": vehiculo,
                "symbol": symbol,
                "pedido": order,
                "hash_id_Op": hash_id,
                "intent": f"IA_{opt}",
            }
            response = DataHub.QremoteOrder[vehiculo]._request(trama)
            if hash_id and response.get("status") in ("Submitted", "PreSubmitted", "FILLED"):
                self.RepositorioOportunidades.marcar_oportunidad(
                    hash_id, recomendado=1, estado="ejecutada", razon=razon
                )
            return response, symbol
        except Exception as e:
            self.logger.error(f"put_order(): {e}\n{traceback.format_exc()}")
            return {}, None

    def put_order_stockTelegram(self, op, ix):
        detalle = json.loads(op[ix.index("json_detalle")])
        last = op[ix.index("mrkprice")] or 0.0
        tipo_op = op[ix.index("tipo")]
        opt = "SELL" if tipo_op == "sell" else "BUY"
        qty = detalle.get("cantidad_sell", 0) if tipo_op == "sell" else detalle.get("cantidad_buy", 0)
        price_op = detalle.get("price_market") or 0.0
        prc = price_op if price_op > last else last
        return self.put_order(
            symbol=op[ix.index("symbol")],
            vehiculo=op[ix.index("vehiculo")],
            account=op[ix.index("account")],
            opt=opt,
            qty=qty,
            price=prc,
            conid=op[ix.index("conid")],
            hash_id=op[ix.index("hash_id")],
        )

    def put_order_cryptoTelegram(self, op, ix):
        detalle = json.loads(op[ix.index("json_detalle")])
        symbol = op[ix.index("symbol")]
        last = op[ix.index("mrkprice")] or 0.0
        tipo_op = op[ix.index("tipo")]
        opt = "SELL" if tipo_op == "sell" else "BUY"
        qty = detalle.get("cantidad_sell", 0) if tipo_op == "sell" else detalle.get("cantidad_buy", 0)
        price_op = detalle.get("price_market") or 0.0
        prc = price_op if price_op > last else last
        crypto, found = self.RepositorioOportunidades.select_otros_activos(symbol=symbol)
        conid = crypto[0]["idcrypto"] if found else None
        return self.put_order(
            symbol=symbol,
            vehiculo=op[ix.index("vehiculo")],
            account=op[ix.index("account")],
            opt=opt,
            qty=qty,
            price=prc,
            conid=conid,
            hash_id=op[ix.index("hash_id")],
        )

    # enlace con TickerInfo() para colocar orders
    def put_order_aprovate_telegram(self, hash_id):
        try:
            oportunidad, ix = self.RepositorioOportunidades.obtener_id_por_hash(hash_id=hash_id)
            if not oportunidad:
                return {}, None, None

            if oportunidad[ix.index("estado")] == "ejecutada":
                return {"status": "ya_ejecutada"}, oportunidad[ix.index("simbolo")], oportunidad[ix.index("vehiculo")]

            vehiculo = oportunidad[ix.index("vehiculo")]
            razon = "Aprobada desde Telegram"
            razon += "." if oportunidad[ix.index("origen")] == "system" else " (IA)"

            if vehiculo == "Stock":
                values, symbol = self.put_order_stockTelegram(oportunidad, ix)
            elif vehiculo == "Crypto":
                values, symbol = self.put_order_cryptoTelegram(oportunidad, ix)
            else:
                return {}, None, None

            if values.get("status") in ("Submitted", "PreSubmitted", "FILLED"):
                self.RepositorioOportunidades.marcar_oportunidad(
                    hash_id, recomendado=1, estado="ejecutada", razon=razon
                )

            return values, symbol, vehiculo
        except Exception as e:
            self.logger.error(f"put_order_aprovate_telegram(): {e}\n{traceback.format_exc()}")
            return {}, None, None

    async def _safe_remove_buttons(self, query):
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except Exception:
            pass

    async def _safe_edit(self, query, text, **kwargs):
        try:
            await query.edit_message_text(text, **kwargs)
        except BadRequest as e:
            _err = str(e).lower()
            if "not modified" in _err:
                return
            if "not found" not in _err:
                raise

            # el mensaje original ya no existe (borrado, o de una sesion anterior del bot).
            # varios callers editan DESPUES de ejecutar la accion — aprobar GainsCapture,
            # aplicar el reconcile —, asi que el texto es el resultado de algo que ya paso:
            # se manda como mensaje nuevo en vez de perderse. Mismo criterio que query.answer()
            # en handle_callback(): la accion del usuario no puede desaparecer en silencio.
            if query.message is None:
                self.logger.error(f"_safe_edit(): mensaje inexistente y sin chat al que responder → {e}")
                return
            try:
                await query.get_bot().send_message(chat_id=query.message.chat_id, text=text, **kwargs)
            except Exception as e2:
                self.logger.error(f"_safe_edit(): fallback send_message fallo → {e2}")

    # Maneja los callbacks de los botones de aprobación/rechazo
    async def handle_callback(self, update, context):
        try:

            # opciones de menu seleccionado
            query = update.callback_query

            # answer() solo apaga el reloj del boton: si el callback expiro (mensaje viejo) falla,
            # pero la accion del usuario sigue siendo valida y no puede perderse en silencio
            try:
                await query.answer()
            except Exception as e:
                self.logger.warning(f"handle_callback(): query.answer() fallo, se continua → {e}")

            accion, *args = query.data.split("|")

            # solicita put Order & wait response de ManagerOrderQueue
            if accion == "aprobar":
                await self._safe_remove_buttons(query)
                response, symbol, vehiculo = self.put_order_aprovate_telegram(hash_id=args[0])

                if response.get("status") == "ya_ejecutada":
                    await self._safe_edit(query, f"⚠️ {symbol}: orden ya ejecutada anteriormente.")
                elif response and response.get("status"):
                    status = response.get("status", "Pendiente")
                    price = response.get("price", 0)
                    message = f"✅ Oportunidad procesada: {status}\n"
                    message += f"Symbol {symbol}: @price {round(price, 4) if price else 0}"
                    await self._safe_edit(query, message)
                else:
                    broker = "IB Gateway" if vehiculo == "Stock" else "Binance API"
                    message = f"⚠️ Sin servicio de broker.\n"
                    message += f"Symbol: {symbol or 'N/A'}\nVerifique conexión {broker}."
                    await self._safe_edit(query, message)

            elif accion == "rechazar":
                self.RepositorioOportunidades.marcar_oportunidad(
                    args[0],
                    recomendado=-1,
                    estado="rechazada",
                    razon="Rechazada desde Telegram.",
                )
                await self._safe_edit(query, "❌ Oportunidad rechazada.")

            # Aquí podrías activar solo mensajes de venta
            elif accion == "menu_sell":
                await self._safe_edit(query, "⬇️🔴 Has seleccionado *Oportunidades de Ventas*.", parse_mode="Markdown")
                self.MostrarOpcionMenu_enTelegram = "Sell"
                await self._flush_sell_actual()

            elif accion == "menu_buy":
                await self._safe_edit(query, "⬆️🟢 Has seleccionado *Oportunidades de Compra*.", parse_mode="Markdown")
                self.MostrarOpcionMenu_enTelegram = "Buy"
                await self._flush_buy_actual()

            elif accion == "menu_top":
                self.MostrarOpcionMenu_enTelegram = "Top10"
                await self._safe_edit(
                    query,
                    "📊 Has seleccionado *TOP 10 Oportunidades* (5 Sell + 5 Buy).\nRecibirás las mejores para entrenar.",
                    parse_mode="Markdown",
                )
                # Enviar TOP 5 Sell + TOP 5 Buy para entrenamiento
                await self.send_top10_telegram(forzar=True)

            elif accion == "menu_reconnect":
                await self._safe_edit(query, "⚙️ Ajustes: próximamente más opciones.", parse_mode="Markdown")

            elif accion == "performan":
                await self._safe_edit(query, "🎯 Cargando performance…", parse_mode="Markdown")
                await self._send_performa()

            elif accion == "OrdersExec":
                self.MostrarOpcionMenu_enTelegram = "ListOrder"

                # se pasa el chat que solicitó la lista (opcional)
                await self.list_orders_exec(chat_id=update.effective_chat.id)

            elif accion == "botrtrader":
                await self.list_positions_BotCrypto(chat_id=update.effective_chat.id)

            elif accion == "alertas":
                alertas = DataHub.system_alerts[:]
                DataHub.system_alerts.clear()
                if not alertas:
                    await self._safe_edit(query, "🔕 Sin alertas pendientes.")
                else:
                    texto = "\n\n".join(alertas)
                    await self._safe_edit(query, f"🚨 *{len(alertas)} Alertas*\n\n{texto}", parse_mode="Markdown")

            elif accion == "menu_senal":
                await self._safe_edit(query, self._texto_filtro_senal(), reply_markup=self._teclado_senal())

            elif accion == "senal_tog":
                clave = args[0]
                self.filtro_senal.symmetric_difference_update({clave})
                write_json_tmp("telegram_filtro_senal.json", {"tags": sorted(self.filtro_senal)})
                await self._safe_edit(query, self._texto_filtro_senal(), reply_markup=self._teclado_senal())

            elif accion == "senal_todas":
                self.filtro_senal.clear()
                write_json_tmp("telegram_filtro_senal.json", {"tags": []})
                await self._safe_edit(query, self._texto_filtro_senal(), reply_markup=self._teclado_senal())

            elif accion == "senal_ver":
                # Cambiar el filtro no reenvia nada por si solo: el envio pasivo exige que
                # MostrarOpcionMenu_enTelegram este en Buy o Sell, y arranca en "menu". Este boton
                # repite lo que hace /menu para que el filtro recien elegido se vea sin salir de aqui
                await self._safe_edit(query, f"{self._texto_filtro_senal()} — 📨 reenviando las vigentes…")
                await self._flush_oportunidades_menu()

            elif accion == "menu_volver":
                await self.handle_menu(update, context)

            elif accion == "ia_ejecutar":
                trace_id = int(args[0])
                self.IaTrace.update_trace_estado(trace_id, estado="APROBADO")
                await self._safe_remove_buttons(query)
                await self._safe_edit(
                    query,
                    f"✅ Propuesta IA aprobada (trace #{trace_id})\n_Ejecución manual por ahora — AUTONOMO pendiente._",
                    parse_mode="Markdown",
                )

            elif accion == "ia_diferir":
                trace_id = int(args[0])
                self.IaTrace.update_trace_estado(trace_id, estado="DIFERIDO")
                await self._safe_remove_buttons(query)
                await self._safe_edit(query, f"⏸ Propuesta diferida (trace #{trace_id})", parse_mode="Markdown")

            elif accion == "gc_ok":
                await self._safe_remove_buttons(query)
                _pid = args[1] if len(args) > 1 else None
                await self._safe_edit(query, self._gains_capture_aprobar(args[0].upper(), pendiente_id=_pid))

            elif accion == "gc_no":
                await self._safe_remove_buttons(query)
                _pid = args[1] if len(args) > 1 else None
                await self._safe_edit(query, self._gains_capture_rechazar(args[0].upper(), pendiente_id=_pid))

            elif accion == "fci_reset_blocked":
                from Class_BrowserFCI import BrowserFCI  # import diferido — evita ciclo

                BrowserFCI().reset_blocked()
                await self._safe_remove_buttons(query)
                await self._safe_edit(query, "🔓 Bloqueo FCI liberado. El agente reintentará en el próximo ciclo.")

            elif accion == "reconcile_rechazar":
                write_json_tmp("ib_reconcile_pending", [])
                await self._safe_remove_buttons(query)
                await self._safe_edit(query, "❌ Diffs IB ignorados.")

        except Exception as e:
            self.logger.error(f"handle_callback(): {e}\n{traceback.format_exc()}")

    def _gains_capture_qty(self, vehiculo, account, symbol, sell_data, position, min_ganancia, _gc_logger):
        """Cantidad vendible del escenario y su ganancia, tras el tope duro y el gate cruzado H5.

        Devuelve {"qty", "ganancia", "qty_escenario", "pos", "comprometida", "disponible",
        "recortada", "motivo"}. `motivo` es None cuando hay orden posible; si no, dice cual de los
        tres cortes la anulo: "qty_cero", "sin_disponible" o "ganancia_insuficiente".

        Vive aparte porque se corre dos veces por ciclo: al proponer y al refrescar una propuesta
        pendiente. La cantidad del escenario NO es fija — sale de los lotes que superan `min_roi`
        con el precio de ahora, asi que cuando el precio sube entran lotes nuevos y crece. Refrescar
        el precio sin recalcularla mostraria una cantidad vieja, mas chica que la vendible.

        `pos == 0` no corta: es el comportamiento previo y se conserva tal cual — sin posicion del
        broker contra que topear, manda la cantidad del escenario.
        """
        qty = DataHub.quantiza_qty(vehiculo, symbol, sell_data["cantidad sell"])
        res = {
            "qty": qty, "ganancia": sell_data["profit"], "qty_escenario": qty,
            "pos": 0, "comprometida": 0, "disponible": 0, "recortada": False, "motivo": None,
        }
        if qty <= 0:
            res["motivo"] = "qty_cero"
            return res

        # Tope duro contra la posicion real del broker — los lotes salen de booktrading y pueden
        # descuadrar (splits, dividendos en acciones): nunca pedir mas de lo que hay. Al tope se le
        # descuenta lo ya comprometido en ventas vivas (gate cruzado H5): Preservation puede tener
        # un STOP sobre el mismo simbolo y entre los dos agentes se llegaba a comprometer mas
        # acciones de las que hay.
        pos = DataHub.quantiza_qty(vehiculo, symbol, position or 0)
        comprometida = DataHub.qty_comprometida_sell(account, vehiculo, symbol, logger=_gc_logger)
        # la resta se cuantiza: `comprometida` viene crudo de order_trader y en Crypto el remanente
        # cae fuera del stepSize (Binance rechaza la orden). En Stock es un int()
        disp = DataHub.quantiza_qty(vehiculo, symbol, pos - comprometida)
        res.update({"pos": pos, "comprometida": comprometida, "disponible": disp})
        if pos > 0 and disp <= 0:
            res.update({"qty": 0, "motivo": "sin_disponible"})
            return res
        if 0 < disp < qty:
            res.update({"qty": disp, "ganancia": res["ganancia"] * disp / qty, "recortada": True})
            if res["ganancia"] < min_ganancia:
                res["motivo"] = "ganancia_insuficiente"
        return res

    def _gains_capture_markup(self, symbol, pendiente_id):
        """Botones Ejecutar/Diferir de la propuesta. El pendiente_id viaja en el callback.

        El refresco reusa el id vigente a proposito: el mensaje se reescribe en el chat y el boton
        tiene que seguir apuntando a la misma propuesta. Uno nuevo por vuelta mataba el anterior.
        """
        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ Ejecutar", callback_data=f"gc_ok|{symbol}|{pendiente_id}"),
                    InlineKeyboardButton("⏸ Diferir", callback_data=f"gc_no|{symbol}|{pendiente_id}"),
                ]
            ]
        )

    def _gains_capture_msg(self, symbol, roi, ganancia, escenario, lotes, qty, lmt_txt, razon, datos_tecnicos):
        """Texto de la propuesta. Unico para la propuesta y para su refresco.

        El verde del encabezado es el mismo criterio que la ventana de ordenes, donde una SELL
        ejecutada va con tag `green` (DashMain.py). Telegram no pinta el fondo de un mensaje, asi
        que el color solo puede venir del emoji.
        """
        rsi_txt = self._rsi_texto(datos_tecnicos)
        return (
            f"🟩 *GainsCapture — {symbol}*\n"
            f"ROI: {roi:.1%} | Ganancia: ${ganancia:.0f}\n"
            f"Clase {escenario} ({lotes} lotes) | Vender {qty} LMT ${lmt_txt}\n"
            + (f"RSI d/w: {rsi_txt}\n" if rsi_txt else "")
            + f"{razon}"
        )

    def _rsi_texto(self, datos_tecnicos):
        """Devuelve '💚 80.4 / 71.2' con el RSI diario/semanal, o None si no hay dato.

        Misma escala de color que los mensajes de oportunidades: en una venta, RSI alto es a favor.
        """
        try:
            rsi_d = (datos_tecnicos or {}).get("diaria", {}).get("rsi")
            rsi_w = (datos_tecnicos or {}).get("semanal", {}).get("rsi")
            if rsi_d is None:
                return None
            rsi_d = float(rsi_d)
            emoji = "💚" if rsi_d >= 70 else "🟢" if rsi_d >= 60 else "🟡" if rsi_d >= 50 else "🟠" if rsi_d >= 40 else "🔴"
            return f"{emoji} {rsi_d:.1f} / {float(rsi_w):.1f}" if rsi_w is not None else f"{emoji} {rsi_d:.1f} / N/A"
        except Exception:
            return None

    def _gains_capture_expirar_pendientes(self):
        """Vence las propuestas sin autorizar y borra su mensaje del chat.

        Corre antes del loop de candidatos a proposito. Cuando el chequeo vivia adentro del loop
        solo se llegaba a el si el simbolo seguia siendo candidato hoy — habia cinco `continue`
        antes (categoria != 'N', sin lotes, ninguno supera min_roi, ningun escenario supera
        min_ganancia, vehiculo sin trama). Asi que la propuesta se congelaba con los botones vivos
        justo cuando dejaba de ser candidata, que es cuando mas hace falta borrarla: BTG quedo
        pendiente al restaurarsele la categoria a 'S', y cuatro Crypto al pasarse el spike que las
        habia originado.

        No filtra por vehiculo: el vencimiento es temporal y no depende de quien lo detecte.
        Un pendiente sin `pendiente_ts` tambien vence — no hay forma de validarlo y sus botones
        son exactamente el caso huerfano.
        """
        _gc_logger = logging.getLogger("GainsCapture")
        expirados = []
        for symbol, state in self.gains_capture_state.items():
            if symbol.startswith("_") or state.get("estado") != "pendiente_autorizacion":
                continue
            ts_raw = state.get("pendiente_ts")
            if not ts_raw:
                expirados.append((symbol, "sin pendiente_ts"))
                continue
            try:
                elapsed = (datetime.now() - datetime.fromisoformat(ts_raw)).total_seconds()
            except Exception as e:
                _gc_logger.error(f"GainsCapture({symbol}): pendiente_ts ilegible {ts_raw!r} → {e}")
                expirados.append((symbol, "pendiente_ts ilegible"))
                continue
            if elapsed > GC_PENDIENTE_TTL:
                expirados.append((symbol, f"{elapsed / 60:.0f}m"))

        for symbol, motivo in expirados:
            self._gains_capture_registrar_respuesta(
                symbol, "CANCELLED", "vencida", f"vencida sin respuesta ({motivo})",
                self.gains_capture_state[symbol].get("pendiente"),
            )
            self.gains_capture_state[symbol] = {
                **self.gains_capture_state[symbol], "estado": "normal", "pendiente": None
            }
            # el mensaje sin vigencia se va del chat: sus botones ya no ejecutan nada
            DataHub.del_alert(f"gc_{symbol}")
            _gc_logger.warning(f"GainsCapture({symbol}): propuesta expirada ({motivo}) → cancelada")

        if expirados:
            write_json_tmp("gains_capture_state.json", self.gains_capture_state)

    def _gains_capture_id_vigente(self, state, pendiente_id):
        """True si pendiente_id corresponde a la propuesta vigente del simbolo.

        Los comandos de texto (/ok_SYMBOL) no lo mandan y actuan sobre la vigente, como siempre.
        """
        if pendiente_id is None:
            return True
        return str(state.get("pendiente_id", "")) == str(pendiente_id)

    def _gains_capture_registrar_respuesta(self, symbol, tag, respuesta, mensaje, pendiente, order_id=None):
        """Deja en symbol_decision_history como termino una propuesta: aprobada, diferida o vencida.

        La tabla solo guardaba la opinion de Claude (tag CLAUDE), nunca el desenlace, asi que no se
        podia medir cuantas propuestas se aprobaron ni unir una recomendacion con su orden. Va sin
        dedup_key: cada desenlace es un hecho unico y ademas cierra la corrida de la recomendacion.
        """
        pendiente = pendiente or {}
        try:
            self.RepositorioOportunidades.insert_symbol_decision_history(
                symbol=symbol,
                agente="GainsCapture",
                tag=tag,
                mensaje=mensaje,
                json_contexto={
                    "respuesta": respuesta,
                    "escenario": pendiente.get("escenario"),
                    "qty": pendiente.get("qty"),
                    "lmt_price": pendiente.get("lmt_price"),
                    "order_id": str(order_id) if order_id else None,
                },
                order_trader_id=self.RepositorioOportunidades.get_order_trader_id(
                    pendiente.get("account"), order_id
                ) if order_id else None,
            )
        except Exception as e:
            logging.getLogger("GainsCapture").error(
                f"GainsCapture({symbol}): no se pudo registrar la respuesta {respuesta!r} → {e}"
            )

    def _gains_capture_aprobar(self, symbol, pendiente_id=None):
        """Aprueba una propuesta GainsCapture pendiente y manda la orden. Devuelve el texto a responder.

        La logica vive aca y no en el handler porque entra por dos puertas: el boton Ejecutar del
        mensaje de Telegram y el comando /ok_SYMBOL. pendiente_id lo manda el boton para asegurar
        que se ejecuta la propuesta que el usuario esta mirando y no la vigente.
        """
        state = self.gains_capture_state.get(symbol, {})
        if state.get("estado") != "pendiente_autorizacion":
            return f"⚠️ {symbol}: sin propuesta GainsCapture pendiente."
        if not self._gains_capture_id_vigente(state, pendiente_id):
            return f"⚠️ {symbol}: esa propuesta ya vencio. Hay una nueva mas abajo en el chat."
        pendiente = state.get("pendiente", {})
        vehiculo = pendiente.get("vehiculo", "Stock")

        # revalidar el gate cruzado (H5): entre la propuesta y este click pueden pasar horas, y
        # Preservation pudo colocar su STOP sobre el mismo simbolo en el medio. El chequeo del loop
        # no sirve — describe el estado de entonces, no el de ahora.
        _pos_ok = DataHub.quantiza_qty(vehiculo, symbol, pendiente.get("position") or 0)
        _comp = DataHub.qty_comprometida_sell(
            pendiente["account"], vehiculo, symbol, logger=logging.getLogger("GainsCapture")
        )
        if _pos_ok > 0 and float(pendiente["qty"]) + _comp > _pos_ok:
            logging.getLogger("GainsCapture").warning(
                f"GainsCapture({symbol}): aprobacion rechazada — qty={pendiente['qty']} + "
                f"comprometida={_comp:g} > position={_pos_ok:g}"
            )
            self._gains_capture_registrar_respuesta(
                symbol, "CANCELLED", "aprobada_bloqueada",
                f"aprobada por el usuario, bloqueada: venta viva por {_comp:g} sobre {_pos_ok:g}", pendiente,
            )
            return (
                f"⚠️ {symbol}: ya hay una venta viva por {_comp:g} sobre esta posicion "
                f"({_pos_ok:g}). No se manda la orden para no comprometer mas de lo que hay."
            )

        trama = DataHub.build_trama_sell(
            vehiculo,
            pendiente["account"],
            symbol,
            pendiente["conid"],
            pendiente["qty"],
            price=pendiente["lmt_price"],
            intent="GAINS",
        )
        if not trama:
            return f"⚠️ {symbol}: sin trama para el vehiculo {vehiculo}."
        response = DataHub.preservation_send_order(vehiculo, trama)
        order_id = DataHub.preservation_extract_order_id(response)
        if not order_id or str(order_id) in ("None", "null", ""):
            # el estado queda en pendiente_autorizacion: se puede reintentar con /ok
            logging.getLogger("GainsCapture").error(
                f"GainsCapture({symbol}): el broker no devolvio order_id | response={response}"
            )
            self._gains_capture_registrar_respuesta(
                symbol, "CANCELLED", "aprobada_rechazada_broker",
                f"aprobada por el usuario, rechazada por el broker — LMT SELL {pendiente.get('qty')}", pendiente,
            )
            return f"⚠️ {symbol}: el broker rechazo la orden. La propuesta sigue pendiente, podes reintentar."
        niveles_ejecutados = state.get("niveles_ejecutados", []) + [pendiente.get("escenario")]
        self.gains_capture_state[symbol] = {
            **state,
            "estado": "escalon_pendiente",
            "escalon_order_id": str(order_id) if order_id else None,
            "niveles_ejecutados": niveles_ejecutados,
            "pendiente": None,
            "last_check": datetime.now().isoformat(),
        }
        write_json_tmp("gains_capture_state.json", self.gains_capture_state)
        try:
            if order_id and str(order_id) not in ("None", "null", ""):
                lmt_price = float(pendiente["lmt_price"])
                values = {
                    "account": pendiente["account"],
                    "vehiculo": vehiculo,
                    "conid": int(pendiente["conid"] or 0),
                    "orderType": "LMT",
                    "price": lmt_price,
                    "side": "SELL",
                    "tif": "DAY",
                    "quantity": float(pendiente["qty"]),
                    "clientOrderId": str(order_id),
                    "stampPlace": datetime.now(),
                    "stampSubmit": datetime.now(),
                    "hash_id_oportunidad": state.get("hash_id"),
                    "json_detalle": json.dumps(pendiente.get("det", {})),
                }
                self.RepositorioOportunidades.insert_order_trader(values=values, symbol=symbol)
            self.RepositorioOportunidades.insert_preservation_order(
                pendiente["account"],
                vehiculo,
                symbol,
                pendiente["conid"],
                str(order_id),
                pendiente["lmt_price"],
                float(pendiente["qty"]),
                json.dumps(pendiente.get("det", {})),
            )
        except Exception as _e:
            self.logger.error(f"_gains_capture_aprobar({symbol}): insert → {_e}")
        self._gains_capture_registrar_respuesta(
            symbol, "ENVIADA", "aprobada",
            f"aprobada por el usuario — LMT SELL {pendiente['qty']} @ "
            f"${DataHub.format_precio(vehiculo, symbol, pendiente['lmt_price'])}",
            pendiente, order_id=order_id,
        )
        logging.getLogger("GainsCapture").warning(
            f"GainsCapture({symbol}): aprobado por usuario → order_id={order_id}"
        )
        return (
            f"✅ GainsCapture {symbol}: orden enviada — {pendiente['qty']} LMT "
            f"${DataHub.format_precio(vehiculo, symbol, pendiente['lmt_price'])}"
        )

    def _gains_capture_rechazar(self, symbol, pendiente_id=None):
        """Rechaza una propuesta GainsCapture pendiente. Devuelve el texto a responder."""
        state = self.gains_capture_state.get(symbol, {})
        if state.get("estado") != "pendiente_autorizacion":
            return f"⚠️ {symbol}: sin propuesta GainsCapture pendiente."
        if not self._gains_capture_id_vigente(state, pendiente_id):
            return f"⚠️ {symbol}: esa propuesta ya vencio. Hay una nueva mas abajo en el chat."
        self.gains_capture_state[symbol] = {**state, "estado": "normal", "pendiente": None}
        write_json_tmp("gains_capture_state.json", self.gains_capture_state)
        self._gains_capture_registrar_respuesta(
            symbol, "CANCELLED", "diferida", "diferida por el usuario", state.get("pendiente"),
        )
        logging.getLogger("GainsCapture").warning(f"GainsCapture({symbol}): rechazado por usuario")
        return f"❌ GainsCapture {symbol}: propuesta cancelada."

    async def handle_gains_capture_ok(self, update, context):
        """Handler /ok_SYMBOL — mismo camino que el boton Ejecutar."""
        try:
            symbol = update.message.text.strip().replace("/ok_", "").upper()
            await update.message.reply_text(self._gains_capture_aprobar(symbol))
        except Exception as e:
            self.logger.error(f"handle_gains_capture_ok(): {e}")

    async def handle_gains_capture_no(self, update, context):
        """Handler /no_SYMBOL — mismo camino que el boton Diferir."""
        try:
            symbol = update.message.text.strip().replace("/no_", "").upper()
            await update.message.reply_text(self._gains_capture_rechazar(symbol))
        except Exception as e:
            self.logger.error(f"handle_gains_capture_no(): {e}")

    # delete message puntual
    async def _delete_message_hash(self, message):

        FileMessage = define_FileCache(name="telegram_message_ids.json")
        async with Bot(token=self.TOKEN) as bot:
            with open(FileMessage, "r") as f:
                for line in f:
                    try:
                        data = json.loads(line)
                        # Solo borra del chat el mensajes anterior
                        if (
                            data.get("chat_id") == message.get("chat_id")
                            and data.get("hash_id") == message.get("hash_id")
                            and data.get("message_id") != message.get("message_id")
                        ):
                            await bot.delete_message(
                                chat_id=data.get("chat_id"),
                                message_id=data.get("message_id"),
                            )
                    except (json.JSONDecodeError, BadRequest):
                        continue

    # Path to JSON file for storing message IDs
    async def _save_message(self, sent_message, CHAT_ID, hash_id=None):
        try:
            if sent_message is None:
                return

            # Obtiene el message_id del mensaje enviado
            message_id = sent_message.message_id
            FileMessage = define_FileCache(name="telegram_message_ids.json")
            self.DeleteMessageHash = []

            # Guarda el chat_id y el message_id en el archivo JSON
            with open(FileMessage, "a") as f:

                # option para mensajes comunes
                if hash_id is None:
                    json.dump({"chat_id": int(CHAT_ID), "message_id": message_id}, f)
                    f.write("\n")

                # option para borrar oportunidad que se ha mejorado
                if hash_id is not None:

                    # salmacena hash:id y message_id que se preservan
                    message = {
                        "chat_id": int(CHAT_ID),
                        "message_id": message_id,
                        "hash_id": hash_id,
                    }
                    json.dump(message, f)
                    f.write("\n")

            # elimina mensaje previo
            if hash_id is not None:
                await self._delete_message_hash(message)
        except Exception as e:
            self.logger.warning(f"_save_message(): {e}")

    # Scrach message
    async def clear_bot_chat(self, CHAT_ID):
        try:
            # Lee los IDs de los mensajes desde el archivo
            self.SentMessage = []
            FileMessage = define_FileCache(name="telegram_message_ids.json")
            with open(FileMessage, "r") as f:
                for line in f:
                    try:
                        # Solo borra los mensajes de todos los usuarios
                        data = json.loads(line)

                        if data.get("chat_id") not in CHAT_ID:
                            self.SentMessage.append(data)

                        elif data.get("chat_id") in CHAT_ID:
                            await self.bot.delete_message(
                                chat_id=data.get("chat_id"),
                                message_id=data.get("message_id"),
                            )
                    except (json.JSONDecodeError, BadRequest):
                        continue

            # eof(): limpiar el archivo de IDs
            open(FileMessage, "w").close()

            # Guarda el chat_id y el message_id en el archivo JSON
            for data in self.SentMessage:

                with open(FileMessage, "a") as f:
                    json.dump(data, f)
                    f.write("\n")
        except (FileNotFoundError, Exception) as e:
            self.logger.warning(f"clear_bot_chat(): {e}")


# Main ChatBot
class Chatbot(tk.Toplevel, ClassAgenteIA, Telegram):
    def __init__(self, master=None, on_minimizar=None):
        super().__init__(master)
        self.withdraw()
        ClassAgenteIA.__init__(self)
        Telegram.__init__(self)

        # colores
        self.bgcolor = "#1e1e2e"
        self.usercolor = "#cba6f7"
        self.botcolor = "#cdd6f4"
        self.fgcolor = "#cdd6f4"

        self.title("🤖 Asistente de Inversión")
        self.geometry("920x740+1000+100")
        self.configure(bg=self.bgcolor)
        self.resizable(True, True)
        self.attributes("-topmost", True)

        self.ultimo_envio = {}
        self.ultimo_envio_buy = {}
        self.logger = logging.getLogger("ClassChatbot")
        self.on_minimizar = on_minimizar

        # Accesos MySql
        self.RepositorioOportunidades = RepositorioOportunidadesBuySell()
        self.IAsell = ModeloOportunidadesSell()
        self.IAbuy = ModeloOportunidadesBuy()
        self.modelo_name = self.IAsell.modelo_name
        self.modelo_name_buy = self.IAbuy.modelo_name

        self.bot = None
        self.MessageTelegram = None
        self.counter = 0
        self.sell_enviados = {}
        self._capas_ultimo = {}
        self.buy_enviados = {}

        # ── BARRA ICONOS (top) ───────────────────────────────────────────────
        barra = tk.Frame(self, bg="#181825", height=40)
        barra.pack(fill=tk.X, side=tk.TOP)
        barra.pack_propagate(False)

        Imagen_tk = BDsystem.select_image(idd=333, size=(26, 26))
        self.BNews = tk.Button(
            barra,
            image=Imagen_tk,
            bg="#181825",
            relief=tk.FLAT,
            cursor="hand2",
            command=self.ver_noticias,
        )
        self.BNews.imagen = Imagen_tk
        self.BNews.pack(side=tk.LEFT, padx=(10, 4), pady=6)

        Imagen_tk = BDsystem.select_image(idd=334, size=(26, 26))
        self.IA = tk.Button(barra, image=Imagen_tk, bg="#181825", relief=tk.FLAT)
        self.IA.imagen = Imagen_tk
        self.IA.pack(side=tk.LEFT, padx=4, pady=6)

        # referencia para compatibilidad con código existente
        self.iconos = barra
        self.chat = self

        # ── CONTENEDOR PRINCIPAL — dos columnas ──────────────────────────────
        main = tk.Frame(self, bg=self.bgcolor)
        main.pack(fill=tk.BOTH, expand=True, padx=10, pady=(4, 0))

        # ── COLUMNA IZQUIERDA — teletipo decisiones autónomas ────────────────
        left = tk.Frame(main, bg="#0d0d1a", width=300)
        left.pack(side=tk.LEFT, fill=tk.BOTH, padx=(0, 4))
        left.pack_propagate(False)

        tk.Label(
            left,
            text="🤖 Decisiones Autónomas",
            bg="#0d0d1a",
            fg="#00BFFF",
            font=("Consolas", 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, padx=6, pady=(4, 2))

        self._feed_txt = tk.Text(
            left,
            bg="#0d0d1a",
            fg="#aaaaaa",
            font=("Consolas", 9),
            relief=tk.FLAT,
            wrap=tk.WORD,
            state="disabled",
            padx=6,
            pady=2,
        )
        self._feed_txt.tag_configure("BUY", foreground="#00FF66")
        self._feed_txt.tag_configure("SELL", foreground="#FF6B6B")
        self._feed_txt.tag_configure("HOLD", foreground="#AAAAAA")
        self._feed_txt.tag_configure("ALERTA", foreground="#FFB347")
        self._feed_txt.tag_configure("meta", foreground="#444466")
        self._feed_txt.pack(fill=tk.BOTH, expand=True)
        self._feed_rows = []
        self._feed_txt.bind("<Double-Button-1>", self._ia_feed_click)

        # separador vertical
        tk.Frame(main, bg="#2a2a3a", width=1).pack(side=tk.LEFT, fill=tk.Y)

        # ── COLUMNA DERECHA — chat ────────────────────────────────────────────
        right = tk.Frame(main, bg=self.bgcolor)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # ── AREA CHAT ────────────────────────────────────────────────────────
        self.area_mensaje = scrolledtext.ScrolledText(
            right,
            wrap=tk.WORD,
            bg="#181825",
            fg=self.fgcolor,
            font=("Segoe UI", 11),
            relief=tk.FLAT,
            padx=16,
            pady=12,
            selectbackground="#45475a",
        )
        self.area_mensaje.pack(fill=tk.BOTH, expand=True, pady=(0, 4))

        self.area_mensaje.tag_configure("usuario", foreground=self.usercolor, font=("Segoe UI", 11, "bold"))
        self.area_mensaje.tag_configure("asistente", foreground=self.botcolor, font=("Segoe UI", 11))
        self.area_mensaje.tag_configure("thinking", foreground="#6c7086", font=("Segoe UI", 11, "italic"))

        self._chat_messages = []
        self._chat_display = []
        _hist = read_json_tmp("chatbot_history.json")
        if _hist:
            self._chat_messages = _hist.get("messages", [])[-40:]
            self._chat_display = _hist.get("display", [])[-40:]
            self.area_mensaje.configure(state="normal")
            for _item in self._chat_display:
                self.area_mensaje.insert(tk.END, _item["text"] + "\n\n", _item["tag"])
        else:
            self.area_mensaje.insert(tk.END, "🤖  ¿En qué puedo ayudarte?\n\n", "asistente")
        self.area_mensaje.configure(state="disabled")
        self.area_mensaje.yview(tk.END)

        # ── INPUT ────────────────────────────────────────────────────────────
        footer = tk.Frame(right, bg=self.bgcolor)
        footer.pack(fill=tk.X, pady=(0, 4))

        self.entrada = tk.Entry(
            footer,
            font=("Segoe UI", 11),
            bg="#313244",
            fg="white",
            insertbackground="white",
            relief=tk.FLAT,
        )
        self.entrada.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=8, padx=(0, 8))
        self.entrada.bind("<Return>", self._enviar)

        tk.Button(
            footer,
            text="▶",
            bg="#cba6f7",
            fg="#1e1e2e",
            font=("Segoe UI", 11, "bold"),
            relief=tk.FLAT,
            cursor="hand2",
            command=self._enviar,
            padx=10,
        ).pack(side=tk.LEFT)

        self.protocol("WM_DELETE_WINDOW", self._al_perder_foco)

        # variables de trabajo
        self.estadoTelegram = False
        self.estadoOportunidades = True
        self.telegram_app = None
        self.threadCall = None
        self.activaIA = True

        modelo = BDsystem.get_modelo_ia(modelo="modelo_sellv01")
        modelo_config = json.loads(modelo["paramts"].decode("utf-8"))
        self.umbral = modelo_config.get("umbral_sell", 0.50)
        self.umbralObserv = modelo_config.get("umbral_observacion", 0.35)

        self._activar_telegram()
        self.after(400, self._ia_feed_refresh)

    def _ia_feed_refresh(self):
        try:
            ia_db = IaTraceScreen()
            rows = ia_db.select_trace(limit=20)
            self._feed_rows = rows
            self._feed_txt.configure(state="normal")
            self._feed_txt.delete("1.0", tk.END)
            if not rows:
                self._feed_txt.insert(tk.END, "  (sin decisiones aún)\n", "meta")
            for r in rows:
                ts = str(r.get("timestamp", ""))[:16]
                dec = r.get("decision", "HOLD")
                sym = r.get("simbolo", "") or ""
                monto = r.get("monto", 0) or 0
                motivo = r.get("motivo", "") or ""
                linea1 = f"[{dec}] {sym}  ${monto:.0f}  {ts}\n"
                linea2 = f"  {motivo[:80]}\n\n"
                tag = dec if dec in ("BUY", "SELL", "HOLD", "ALERTA") else "meta"
                self._feed_txt.insert(tk.END, linea1, tag)
                self._feed_txt.insert(tk.END, linea2, "meta")
            self._feed_txt.configure(state="disabled")
            self._feed_txt.yview(tk.END)
        except Exception as e:
            self.logger.error(f"_ia_feed_refresh: {e}")
        self.after(60_000, self._ia_feed_refresh)

    def _ia_feed_click(self, event):
        try:
            line_no = int(self._feed_txt.index(f"@{event.x},{event.y}").split(".")[0])
            idx = (line_no - 1) // 3
            if not self._feed_rows or idx < 0 or idx >= len(self._feed_rows):
                return
            r = self._feed_rows[idx]
            ts = str(r.get("timestamp", ""))[:19]
            dec = r.get("decision", "HOLD")
            sym = r.get("simbolo", "") or ""
            monto = float(r.get("monto", 0) or 0)
            motivo = r.get("motivo", "") or ""
            vehiculo = r.get("vehiculo", "") or ""
            estado = r.get("estado", "") or ""
            gates_raw = r.get("gates_ok") or {}
            if isinstance(gates_raw, (str, bytes)):
                try:
                    gates_raw = json.loads(gates_raw)
                except Exception:
                    gates_raw = {}

            mkt = self.Market.select_feed_context(sym, self.account) if sym else {}
            pos = self.Market.select_last_position(sym, self.account) if sym else {}

            last_price = float(mkt.get("lastPrice") or 0)
            short_name = mkt.get("shortName") or sym
            sector = mkt.get("sector") or "—"
            country = mkt.get("country") or "—"
            inst_score = mkt.get("inst_score")
            inst_pct = mkt.get("inst_ownership_pct")
            fh_count = mkt.get("fh_count")
            consenso_tag = mkt.get("consenso_tag") or "—"
            consenso_suma = mkt.get("consenso_suma")

            stock_qty = float(pos.get("stock") or 0)
            basico = float(pos.get("basico") or 0)
            valor_pos = stock_qty * last_price if last_price > 0 else 0
            roi_pct = ((last_price - basico) / basico * 100) if basico > 0 and last_price > 0 else None
            qty_sug = max(1, int(monto / last_price)) if last_price > 0 and monto > 0 and vehiculo == "Stock" else (
                (monto / last_price) if last_price > 0 and monto > 0 else 0
            )

            def _fmt(v, decimals=2, suffix=""):
                if v is None:
                    return "—"
                return f"{v:.{decimals}f}{suffix}"

            gates_lines = []
            for k, v in (gates_raw.items() if isinstance(gates_raw, dict) else []):
                gates_lines.append(f"  {'✓' if v else '✗'} {k}")
            gates_str = "\n".join(gates_lines) if gates_lines else "  —"

            sep = "─" * 48
            lineas = [
                f"{sep}",
                f"  [{dec}] {short_name} ({sym})   ${monto:,.0f}",
                f"  {ts}   Cuenta: {vehiculo}   Estado: {estado}",
                f"{sep}",
            ]

            if stock_qty > 0 or basico > 0:
                roi_str = f"  ROI: {roi_pct:+.1f}%" if roi_pct is not None else ""
                lineas += [
                    "💰 POSICIÓN ACTUAL",
                    f"  Precio actual:  ${last_price:,.2f}    Costo prom: ${basico:,.2f}",
                    f"  Tenencia:       {stock_qty:,.0f} acc   Valor: ${valor_pos:,.0f}{roi_str}",
                ]
            elif last_price > 0:
                lineas += [
                    "💰 PRECIO ACTUAL",
                    f"  ${last_price:,.2f}  (sin posición registrada)",
                ]
            lineas.append("")

            lineas += ["🎯 ACCIÓN SUGERIDA"]
            if dec == "BUY":
                qty_txt = f"~{qty_sug} acc @ ${last_price:,.2f}" if qty_sug > 0 else ""
                lineas.append(f"  COMPRAR  ${monto:,.0f}  {qty_txt}")
                if stock_qty == 0:
                    lineas.append("  ⚠️  Sin posición previa — evaluar capital disponible antes")
                else:
                    lineas.append("  ⚠️  Velar deuda: si no hay cash libre, vender posición débil primero")
            elif dec == "SELL":
                qty_txt = f"~{qty_sug} acc @ ${last_price:,.2f}" if qty_sug > 0 else ""
                pnl_str = f"  PnL est: ${(last_price - basico) * qty_sug:+,.0f}" if basico > 0 and qty_sug > 0 else ""
                lineas.append(f"  VENDER   ${monto:,.0f}  {qty_txt}{pnl_str}")
            else:
                lineas.append(f"  {dec}  ${monto:,.0f}")
            lineas.append("")

            if mkt:
                lineas += [
                    "📊 CONTEXTO MERCADO",
                    f"  Sector: {sector}   País: {country}",
                    f"  Señal: {consenso_tag}" + (f" ({consenso_suma} votos)" if consenso_suma else ""),
                    f"  Inst Score: {_fmt(inst_score)}   13F Inst: {fh_count or '—'}   Inst %: {_fmt(inst_pct)}%",
                    "",
                ]

            if gates_raw:
                lineas += [
                    "🔍 GATES",
                    gates_str,
                    "",
                ]

            lineas += [
                "📝 RAZONAMIENTO",
                f"  {motivo}",
                sep,
            ]

            self._agregar_mensaje("\n".join(lineas), tag="asistente")
        except Exception as e:
            self.logger.error(f"_ia_feed_click: {e}")

    def _enviar(self, event=None):
        texto = self.entrada.get().strip()
        if not texto:
            return
        self._agregar_mensaje(f"👤  {texto}", tag="usuario")
        self._agregar_mensaje("⏳  Analizando...", tag="thinking")
        self.entrada.delete(0, tk.END)
        self.entrada.config(state="disabled")

        def _worker():
            respuesta = ""
            try:
                contexto = self._build_contexto()
                self._chat_messages.append({"role": "user", "content": texto})
                respuesta = self._consultar_claude(texto, contexto, messages=self._chat_messages)
                self._chat_messages.append({"role": "assistant", "content": respuesta})
                self._chat_display.append({"text": f"👤  {texto}", "tag": "usuario"})
                self._chat_display.append({"text": f"🤖  {respuesta}", "tag": "asistente"})
                write_json_tmp(
                    "chatbot_history.json",
                    {
                        "messages": self._chat_messages[-40:],
                        "display": self._chat_display[-40:],
                    },
                )
            except Exception as e:
                respuesta = f"Error al consultar Claude: {e}"
            self.after(0, lambda: self._reemplazar_ultimo(f"🤖  {respuesta}", tag="asistente"))
            self.after(0, lambda: self.entrada.config(state="normal"))

        threading.Thread(target=_worker, daemon=True).start()

    def _agregar_mensaje(self, mensaje, tag="asistente"):
        self.area_mensaje.configure(state="normal")
        self.area_mensaje.insert(tk.END, mensaje + "\n\n", tag)
        self.area_mensaje.configure(state="disabled")
        self.area_mensaje.yview(tk.END)

    def _reemplazar_ultimo(self, nuevo, tag="asistente"):
        self.area_mensaje.configure(state="normal")
        self.area_mensaje.delete("end-3l linestart", "end-1l lineend+1c")
        self.area_mensaje.insert(tk.END, nuevo + "\n\n", tag)
        self.area_mensaje.configure(state="disabled")
        self.area_mensaje.yview(tk.END)

    def _build_contexto(self):
        posiciones = []
        for symbol, data in DataHub.info.copy().items():
            if not isinstance(data, dict):
                continue
            activos = data.get("activos", {})
            if not activos or not isinstance(activos, dict):
                continue
            precio = activos.get("currentPrice") or activos.get("regularMarketPrice", 0)
            nombre = activos.get("shortName", symbol)
            posiciones.append({"symbol": symbol, "nombre": nombre, "precio": precio})
        set_claude_contexto({"posiciones": posiciones[:20]})
        if not posiciones:
            return ""
        lineas = [f"{p['symbol']} ({p['nombre']}): ${p['precio']:.2f}" for p in posiciones[:20]]
        return "Posiciones en cartera:\n" + "\n".join(lineas)

    def ver_noticias(self):
        mensaje = "📰 Últimas noticias relacionadas con tu cartera..."
        self.enviar_mensaje(mensaje)

    def ver_consejos(self):
        mensaje = "💡 Consejo de hoy: Rebalancear tu cartera puede mejorar tu rendimiento."
        self.enviar_mensaje(mensaje)

        # muestra botón flotante

    def _al_perder_foco(self, event=None):
        self.withdraw()
        if self.on_minimizar:
            self.on_minimizar()

        # start agentes IA -------------------------------------------------------------------------------------------

    # read CSV : Oportunity
    @staticmethod
    def readCSV_sell(file=None, filtrar=True):
        try:
            vacio = pd.DataFrame()
            path = define_FileCache(name=f"{file}.CSV")

            # look read CSV sell
            with DataHub.lockCsvAi:
                df = pd.read_csv(path, header=0, sep=",", encoding="utf-8", index_col=False)
            if df.empty:
                return vacio

            df.columns = df.columns.str.strip()
            df.reset_index(drop=True, inplace=True)

            # Verificar que existen las columnas necesarias
            if "Opcion" in df.columns:
                df["Opcion"] = df["Opcion"].astype(str).str.strip()

            df = df.dropna(how="all", axis=1)

            # Si no queremos filtrar, devolver todo (para monitor)
            if not filtrar:
                return df

            # Filtrar recomendaciones válidas — piso de ganancia por vehículo (BD).
            # Sin fail-open: si ninguna fila califica se devuelve vacío, antes se
            # devolvía el df completo sin filtrar y pasaban clases bajo el umbral
            if "%Roi" in df.columns and "Profit" in df.columns:
                if "vehiculo" in df.columns:
                    cfgs = {v: DataHub.gains_config(v, "gains_oportunidades") for v in df["vehiculo"].unique()}
                    pisos = df["vehiculo"].map(lambda v: cfgs[v]["min_ganancia"])
                    rois = df["vehiculo"].map(lambda v: cfgs[v]["min_roi"])
                else:
                    cfg = DataHub.gains_config("Stock", "gains_oportunidades")
                    pisos, rois = cfg["min_ganancia"], cfg["min_roi"]
                return df[(df["%Roi"] >= rois) & (df["Profit"] >= pisos)]
            return df
        except (EmptyDataError, FileNotFoundError):
            return vacio
        except Exception as e:
            print(f"readCSV_sell(): {e}")
            return vacio

    # read CSV : Oportunity Buy
    @staticmethod
    def readCSV_buy(file=None, filtrar=True):
        try:
            vacio = pd.DataFrame()
            path = define_FileCache(name=f"{file}.CSV")

            # look read CSV buy
            with DataHub.lockCsvAi:
                df = pd.read_csv(path, header=0, sep=",", encoding="utf-8", index_col=False)
            if df.empty:
                return vacio

            df.columns = df.columns.str.strip()
            df.reset_index(drop=True, inplace=True)

            # Verificar que existen las columnas necesarias
            if "vehiculo" in df.columns:
                df["vehiculo"] = df["vehiculo"].astype(str).str.strip()

            df = df.dropna(how="all", axis=1)

            # Si no queremos filtrar, devolver todo (para monitor)
            if not filtrar:
                return df

            # Filtrar recomendaciones válidas para buy
            # ganancia_precio >= MinGananciaPrecio (ej: 5%) y score >= MinScoreBuy (ej: 0.5)
            if "score" in df.columns and "ganancia_precio" in df.columns:
                df_recom = df[
                    (df["ganancia_precio"] >= DataHub.MinGananciaPrecio) & (df["score"] >= DataHub.MinScoreBuy)
                ]
                return df_recom if not df_recom.empty else df
            return df
        except (EmptyDataError, FileNotFoundError):
            return vacio
        except Exception as e:
            print(f"readCSV_buy(): {e}")
            return vacio

    # Aquí podrías iniciar/parar oportunidades chat---------------------------------------------------------------
    def toggle_oportunidades(self):
        try:
            # activa y desactiva mensajería Telegram
            if self.estadoOportunidades:
                self.estadoOportunidades = False
                print(f"Start: (toggle_oportunidades(Off))")

            if not self.estadoOportunidades:
                self.estadoOportunidades = True
                print(f"Start: (toggle_oportunidades(On))")
        except Exception as e:
            print(f"toggle_oportunidades(): {e}")

    # esto sí lanza la coroutine correctamente
    @staticmethod
    def exec_modulo_async(modulo):
        if modulo is None:
            return
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                loop.create_task(modulo)
            else:
                loop.run_until_complete(modulo)
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.run_until_complete(modulo)

    # Consultar y enviar por Telegram un resumen de órdenes ejecutadas.
    async def list_positions_BotCrypto(self, chat_id=None, limit=25):
        """
        Consultar y enviar por Telegram un resumen de posiciones activas BotCrypto.
        """
        try:
            info = DataHub.telegram_botcrypto
            if not info:
                await self.send_Telegram("ℹ️ BotCrypto no ha publicado datos aún.", None)
                return

            env = info.get("env", "?")
            trades = info.get("trades", 0)
            posiciones = info.get("posiciones", [])
            activas = [p for p in posiciones if p["position"] == "LONG"]
            waiting = [p for p in posiciones if p["position"] == "NONE"]

            if not activas:
                message = f"🤖 *BotTrader* ({env}) | Trades: {trades}\n"
                message += "ℹ️ Sin posiciones abiertas\n"
                if waiting:
                    message += f"\n⏳ *Esperando señal:* {', '.join(p['symbol'] for p in waiting)}"
                await self.send_Telegram(message, None)
                return

            lines = []
            total_pnl = 0.0
            for p in activas[:limit]:
                emoji = "🟢" if p["pnl_pct"] >= 0 else "🔴"
                lines.append(
                    f"{emoji}{p['symbol']:<8} {p['price']:>9.4f} "
                    f"{p['qty']:>8.2f} {p['pnl_pct']:>+6.2f}% ${p['pnl_usdt']:>+7.2f}"
                )
                total_pnl += p.get("pnl_usdt", 0)

            message = f"🤖 *BotTrader* ({env}) | Trades: {trades}\n"
            message += f"```\n"
            message += f"{'symbol':<9} {'price':>9} {'qty':>8} {'pnl%':>7} {'pnl$':>8}\n"
            message += f"{'-' * 54}\n"
            message += "\n".join(lines)
            message += f"\n{'-' * 54}\n"
            message += f"{'Total PnL':>37} ${total_pnl:>+7.2f}"
            message += "```"

            if waiting:
                message += f"\n⏳ *Esperando señal:* {', '.join(p['symbol'] for p in waiting)}"

            await self.send_Telegram(message, None)
        except Exception as e:
            self.logger.error(f"list_positions_BotCrypto(): {e}")

    # Consultar y enviar por Telegram un resumen de órdenes ejecutadas.
    async def list_orders_exec(self, chat_id=None, limit=25):
        """
        Consultar y enviar por Telegram un resumen de órdenes ejecutadas.
        Ajusta la consulta según la fuente real (BD, RepositorioOportunidades, MyOrders, QremoteOrder, etc.).
        """
        try:
            lista, ix = self.RepositorioOportunidades.select_order_trader(account="all")
            orders = []
            for i, trader in enumerate(lista):
                timestamp = trader[ix.index("stampPlace")]

                orders.append(
                    {
                        "timestamp": timestamp.strftime("%d-%b,%H:%M"),
                        "symbol": trader[ix.index("symbol")],
                        "side": trader[ix.index("side")],
                        "quantity": trader[ix.index("quantity")],
                        "price": trader[ix.index("price")],
                        "status": trader[ix.index("status")][0:9],
                    }
                )

            # Si no hay órdenes, informar
            if not orders:
                await self.send_Telegram("ℹ️ No hay órdenes ejecutadas recientes.", None)
                return

            sep = "─" * 37
            lines = [f"{'Sym':<7} {'Side':<4} {'Qty':>8} {'@Precio':>15}", sep]
            for o in orders[:limit]:
                if not isinstance(o, dict):
                    continue
                sym = (o.get("symbol") or "")[:7]
                side = o.get("side") or ""
                qty = o.get("quantity") or 0
                price = f"@{o.get('price') or 0}"
                ts = o.get("timestamp") or ""
                status = (o.get("status") or "")[:8]
                lines.append(f"{sym:<7} {side:<4} {qty:>8} {price:>15}")
                lines.append(f"  {ts:<14} {status:>18}")
                lines.append(sep)

            message = f"🟢🔴 *Trader recent (-7 days):*\n"
            message += f"```\n"
            message += "\n".join(lines)
            message += "```"

            await self.send_Telegram(message, None)
        except Exception as e:
            print(f"list_orders_exec(): {e}")

    async def _send_performa(self):
        """Envía resumen de G/P y dividendos acumulados por vehículo."""
        try:
            performa = IPerformance()
            rows, ix = performa.select_resumen_por_vehiculo(account=None)
            if not rows:
                await self.send_Telegram("ℹ️ Sin datos de performance.", None)
                return
            sep = "─" * 37
            msg = "```\n"
            msg += f"{'Vehículo':<10} {'30d':>8} {'60d':>8} {'90d':>8}\n"
            msg += sep + "\n"
            tot30 = tot60 = tot90 = 0.0
            for row in rows:
                d = dict(zip(ix, row))
                veh = (d.get("vehiculo") or "")[:10]
                d30 = float(d.get("d30") or 0)
                d60 = float(d.get("d60") or 0)
                d90 = float(d.get("d90") or 0)
                tot30 += d30
                tot60 += d60
                tot90 += d90
                msg += f"{veh:<10} {d30:>+8,.0f} {d60:>+8,.0f} {d90:>+8,.0f}\n"
            msg += sep + "\n"
            msg += f"{'TOTAL':<10} {tot30:>+8,.0f} {tot60:>+8,.0f} {tot90:>+8,.0f}\n"
            msg += "```"
            await self.send_Telegram(f"🎯 *Performance Acumulada*\n{msg}", None)
        except Exception as e:
            self.logger.error(f"_send_performa(): {e}")

    async def _flush_sell_actual(self):
        """Envía las oportunidades de venta actuales al seleccionar el modo Sell."""
        try:
            df_sell = self.readCSV_sell(file="csv_datosIA_sell", filtrar=False)
            if df_sell is None or df_sell.empty:
                return
            await self.evaluar_oportunidades_sell_con_IA(
                df_sell=df_sell,
                umbral_venta=self.Sellumbral,
                umbral_observacion=self.SellumbralObserv,
            )
        except Exception as e:
            self.logger.error(f"_flush_sell_actual(): {e}")

    async def _flush_buy_actual(self):
        """Envía las oportunidades de compra actuales al seleccionar el modo Buy."""
        try:
            df_buy = self.readCSV_buy(file="csv_datosIA_buy", filtrar=False)
            if df_buy is None or df_buy.empty:
                return
            await self.evaluar_oportunidades_buy_con_IA(
                df_buy=df_buy,
                umbral_compra=self.Buyumbral,
                umbral_observacion=self.BuyumbralObserv,
            )
        except Exception as e:
            self.logger.error(f"_flush_buy_actual(): {e}")

    async def _flush_oportunidades_menu(self):
        """Reenvía las oportunidades vigentes (Sell + Buy) cuando el usuario pide el menú.

        Reproduce las condiciones de arranque de la app, que es el único momento en que hoy se ven.
        Son tres filtros distintos los que bloquean el reenvío:
        - ultimo_envio / ultimo_envio_buy → exigen mejora de ROI/score (Agente_message_Manager_*)
        - sell_enviados / buy_enviados → en modo etiquetado, oportunity_handler_buy() corta en seco
        - MostrarOpcionMenu_enTelegram → cada handler solo notifica si el menú está en su modo
        """
        modo_previo = self.MostrarOpcionMenu_enTelegram
        try:
            self.ultimo_envio.clear()
            self.ultimo_envio_buy.clear()
            self.sell_enviados.clear()
            self.buy_enviados.clear()

            self.MostrarOpcionMenu_enTelegram = "Sell"
            await self._flush_sell_actual()

            self.MostrarOpcionMenu_enTelegram = "Buy"
            await self._flush_buy_actual()
        except Exception as e:
            self.logger.error(f"_flush_oportunidades_menu(): {e}")
        finally:
            self.MostrarOpcionMenu_enTelegram = modo_previo

    async def send_top10_telegram(self, forzar=False):
        """
        Envía las TOP oportunidades (5 Sell + 5 Buy) a Telegram para entrenamiento.
        Envía cada oportunidad individual con botones de aprobar/rechazar.
        - forzar=True: envía siempre (usado al seleccionar menú)
        - forzar=False: solo envía si hay cambios significativos en el ranking
        """
        try:
            # Verificar si debe enviar (control de frecuencia)
            if not forzar:
                debe_enviar_sell, ranking_sell = self.Agente_message_Manager_Top10("sell")
                debe_enviar_buy, ranking_buy = self.Agente_message_Manager_Top10("buy")

                if not debe_enviar_sell and not debe_enviar_buy:
                    return

            # Obtener TOP 5 de cada tipo
            top_sell = self.get_top_sell(top=5)
            top_buy = self.get_top_buy(top=5)

            # Enviar oportunidades de SELL individualmente
            for row in top_sell:
                hash_id = self.RepositorioOportunidades.generar_hash_id(
                    row.get("account"),
                    row.get("Symbol"),
                    row.get("Opcion"),
                    row.get("Fecha"),
                    "sell",
                    "gain",
                    row.get("Recomendado"),
                )
                # Enviar con origen "top10" para identificar que viene del ranking
                await self.opportunity_handler_message_sell(hash_id=hash_id, row=row, origen="top10")

            # Enviar oportunidades de BUY individualmente
            for row in top_buy:
                hash_id = self.RepositorioOportunidades.generar_hash_id(
                    row.get("account"),
                    row.get("Symbol"),
                    row.get("vehiculo"),
                    row.get("Fecha"),
                    "buy",
                    "rebalanceo",
                    row.get("Recomendado"),
                )
                # Enviar con origen "top10" para identificar que viene del ranking
                await self.opportunity_handler_message_buy(hash_id=hash_id, row=row, origen="top10")

            # Actualizar registro de último envío
            self.ultimo_top10_sell = {
                "ranking": [r.get("Symbol", "") for r in top_sell],
                "time": datetime.now(),
            }
            self.ultimo_top10_buy = {
                "ranking": [r.get("Symbol", "") for r in top_buy],
                "time": datetime.now(),
            }

        except Exception as e:
            print(f"send_top10_telegram(): {e}")

    # Inicio del chatbot
    def run(self):
        def _log_schedule_status():
            """Loguea tabla de estado de agentes al arrancar agentesIA."""

            def _fmt_intervalo(seg):
                if seg >= 86400:
                    return f"{seg // 86400}d"
                if seg >= 3600:
                    return f"{seg // 3600}h"
                return f"{seg // 60}m"

            sched = read_json_tmp("agents_schedule.json")
            ahora = time.time()
            sep = "─" * 100
            header = f"{'Agente':<28} {'Intervalo':<10} {'Último run':<22} {'Próximo run':<22} {'Estado'}"
            lineas = ["\nAgentesIA — schedule al arrancar:", sep, header, sep]
            ok, pendiente, vencido = 0, 0, 0

            for nombre, cfg in AGENTES_SCHEDULE.items():
                intervalo = cfg["intervalo"]
                ts = sched.get(nombre, 0)
                if not ts:
                    estado = "⚠  NUNCA"
                    ultimo_str, proximo_str = "nunca", "al arrancar"
                    pendiente += 1
                else:
                    ultimo_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
                    proximo_str = datetime.fromtimestamp(ts + intervalo).strftime("%Y-%m-%d %H:%M")
                    transcurrido = ahora - ts
                    if transcurrido >= intervalo * 1.5:
                        estado = "🔴 VENCIDO"
                        vencido += 1
                    elif transcurrido >= intervalo:
                        estado = "🟡 PENDIENTE"
                        pendiente += 1
                    else:
                        estado = "🟢 OK"
                        ok += 1
                lineas.append(
                    f"{nombre:<28} {_fmt_intervalo(intervalo):<10} {ultimo_str:<22} {proximo_str:<22} {estado}"
                )

            lineas.append(sep)
            lineas.append(f"Resumen: 🟢 OK={ok}  🟡 Pendiente={pendiente}  🔴 Vencido={vencido}")
            self.logger.critical("\n".join(lineas))

        def agentesIA():
            try:
                _log_schedule_status()
                agent_mgr = AgentManager(self.account, self.vehiculo)
                while True:
                    self.exec_modulo_async(self.Agente_ManagerSell())
                    self.exec_modulo_async(self.Agente_ManagerBuy())
                    self.exec_modulo_async(self.Agente_ManagerTop10())
                    agent_mgr.run_loop()
                    self.exec_modulo_async(self.Agente_GainsCapture())
                    self.Agente_Sentimiento()
                    self.Agente_InterpreteSentimiento()
                    # self.Agente_ExtractoBBVA()  # DESACTIVADO — incompatible con Santander (UI diferente)
                    self.Agente_ClaudeIA()
                    self.Agente_SyncOrders()
                    self.Agente_OrderEodCleanup()
                    self.exec_modulo_async(self._flush_system_alerts())
                    self.exec_modulo_async(self._flush_telegram_deletes())
                    self.exec_modulo_async(self._flush_reconcile_pending())
                    time.sleep(15)
                    self.counter += 1
                    DataHub.update_self_procesos(proces="thread", tarea=task_name, itera=self.counter)
            except Exception as e:
                print(f"agentesIA(): {e}")

        try:
            task_name = f"run_agentesIA(all)"
            DataHub.procesos.append({"thread": {task_name: 1}})
            DataHub.manager_events.register_thread(
                name=task_name,
                target=agentesIA,
            )
            agent_mgr = AgentManager(self.account, self.vehiculo)
            agent_mgr.register_threads()
        except Exception as error:
            print(f"agentesIA(): {error}")

    # ============================================================================
    # soporte para gestion de sell
    #
    # ============================================================================
    def message_format_sell(self, row, modo=None):
        try:

            mensaje = []
            symbol = row["Symbol"]
            option = row["Opcion"]
            price = f"{row['PriceMarket']:>12.4f}".strip()

            if modo == "system":
                mensaje = f"🔴 *System Sell: ${symbol} ({option};  @price: {price})*\n"
                if self.modo_etiquetado_sell:
                    mensaje += "⚠️ Modo etiquetado (IA no evalúa)\n"
                mensaje += "```\n"

            elif modo == "top10":
                roi = (row.get("%Roi", 0) or 0) * 100
                mensaje = f"🔴📊 *TOP Sell: ${symbol} ({option};  @price: {price})*\n"
                mensaje += f"*ROI: {roi:.2f}%*\n"
                mensaje += "```\n"

            elif modo == "ia":
                confianza = row["confianza"]
                mensaje = f"🔴 *IA Sell: ${symbol} ({option};  @price: {price})*\n"
                mensaje += "```\n"

            mensaje += f"{'Métrica':<18} {'Valor':>12}\n"
            mensaje += f"{'-' * 37}\n"
            mensaje += f"{'Profit'          :<18} {row['Profit']:>12.2f}\n"
            mensaje += f"{'ROI (%)'         :<18} {row['%Roi'] * 100:>12.2f}\n"
            _cant = f"{row['CantidadSell']:.1f}/{row['Disponible']:.1f}"
            mensaje += f"{'Cant Sell'        :<18} {_cant:>12}\n"
            _importe_sell = row['CantidadSell'] * row['PriceMarket']
            mensaje += f"{'Importe'          :<18} {_importe_sell:>12.2f}\n"
            mensaje += f"{'CostoAcum'        :<18} {row['CostoCum']:>12.2f}\n"
            mensaje += f"{'Prec. posVenta'   :<18} {row['PosAvgCost']:>12.4f}\n"
            mensaje += f"{'Pos. posVenta'    :<18} {row['PosPosition']:>12.4f}\n"
            mensaje += f"{'CostoB posVenta'  :<18} {row['PosCostobase']:>12.2f}\n"
            mensaje += f"{'Objetivo'         :<18} {row.get('Objetivo', 0):>12.4f}\n"
            mensaje += f"{'Valoracion'       :<18} {""}\n"

            if modo == "ia" and confianza is not None:
                mensaje += f"{'-' * 37}\n"
                mensaje += f"{'Confianza IA'     :<18} {confianza:>12.1%}\n"

            tag, suma = self._consenso_info(symbol)
            if tag:
                mensaje += f"{'-' * 37}\n"
                mensaje += f"{'Señal'            :<18} {tag} ({suma:+d})\n"

            _raw_tec = row.get("Datostecnicos") or row.get("datos_tecnicos")
            if _raw_tec:
                _tec = json.loads(_raw_tec) if isinstance(_raw_tec, str) else _raw_tec
                _rsi_d = _tec.get("diaria", {}).get("rsi")
                _rsi_w = _tec.get("semanal", {}).get("rsi")
                if _rsi_d is not None:
                    _emoji = "💚" if _rsi_d >= 70 else "🟢" if _rsi_d >= 60 else "🟡" if _rsi_d >= 50 else "🟠" if _rsi_d >= 40 else "🔴"
                    _rsi_w_str = f"{_rsi_w:.1f}" if _rsi_w is not None else "N/A"
                    mensaje += f"{'-' * 37}\n"
                    mensaje += f"{'RSI d/w':<18} {_emoji} {_rsi_d:.1f} / {_rsi_w_str}\n"
                    if _rsi_d < 45:
                        mensaje += f"⚠️ Vendiendo en debilidad (RSI<45)\n"

            mensaje += "```"

            return mensaje
        except Exception as e:
            print(f"message_format_sell(): {e}")

    def _marca_capa(self, row, capa, ok, dato=None):
        """Anota el resultado de una capa en la fila — viaja hasta json_detalle.capas."""
        capas = row.get("capas")
        if not isinstance(capas, dict):
            capas = {}
        casilla = {"ok": bool(ok)}
        if dato:
            casilla["dato"] = str(dato)
        capas[capa] = casilla
        row["capas"] = capas

    def _marca_capas_previas(self, row, umbral):
        """Capas 1 a 3: el CSV filtro por piso, el agente leyo sin filtrar, el modelo puntuo."""
        conf = row.get("confianza") or 0
        self._marca_capa(
            row,
            "1_csv_OptionSales_write",
            True,
            f"roi {row.get('%Roi', 0):.2%} | ganancia {row.get('Profit', 0):.2f}",
        )
        self._marca_capa(row, "2_Agente_ManagerSell", True)
        self._marca_capa(
            row,
            "3_evaluar_oportunidades_sell_con_IA",
            conf >= umbral,
            f"confianza {conf:.2f} vs umbral {umbral}",
        )

    def _persistir_capas(self, row, hash_id=None):
        """Escribe las capas solo cuando cambia el veredicto — el agente relee el CSV cada 15s.

        La firma toma unicamente los ok, nunca el dato: el dato trae ROI y precio vivos, se mueve con
        cada tick y haria que el candado no frene nada.
        """
        hash_id = hash_id or row.get("hash_id")
        capas = row.get("capas")
        if not hash_id or not capas:
            return
        firma = json.dumps({capa: casilla["ok"] for capa, casilla in capas.items()}, sort_keys=True)
        if self._capas_ultimo.get(hash_id) == firma:
            return
        self._capas_ultimo[hash_id] = firma
        self.RepositorioOportunidades.actualizar_capas(hash_id, capas)

    async def opportunity_handler_message_sell(self, hash_id, row, origen="system"):
        try:
            # Calendario: si el vehículo no opera hoy, la oportunidad queda en BD pero no se notifica
            _vehiculo = row.get("vehiculo", "Stock")
            if not DataHub.mercado_abierto(_vehiculo):
                self._marca_capa(
                    row, "7_opportunity_handler_message_sell", False, f"{_vehiculo} fuera de calendario"
                )
                self.logger.debug(f"opportunity_handler_message_sell(): {_vehiculo} fuera de calendario → no envía")
                return

            # Para top10: siempre enviar (son los mejores para entrenar)
            # Para otros: filtrar mensajes repetidos o sin mejora
            if origen != "top10" and not self.Agente_message_Manager_sell(row):
                return

            # Marcar como enviado y da formato al mensaje
            self.sell_enviados.update({hash_id: row})
            message = self.message_format_sell(row, modo=origen)

            # send a Telegram si esta activo
            if self.estadoTelegram:
                await self.send_Telegram(message, hash_id)

            # send al chat si esta activo
            if self.estadoOportunidades:
                self._agregar_mensaje(message)

            self._marca_capa(row, "7_opportunity_handler_message_sell", True, f"enviado ({origen})")
        except Exception as e:
            print(f"opportunity_handler_message_sell(): {e}")

    # maneja las oportunidades hash_id e insert de oportunidades en función del origen
    async def oportunity_handler_sell(self, row, origen="system"):
        try:
            insert = False
            hash_id = self.RepositorioOportunidades.generar_hash_id(
                row.get("account"),
                row.get("Symbol"),
                row.get("Opcion"),
                row.get("Fecha"),
                "sell",
                "gain",
                row.get("Recomendado"),
            )

            # Capa 4: a partir de aca la oportunidad queda registrada en BD si o si
            self._marca_capa(row, "4_oportunity_handler_sell", True)

            # válida los mensajes ya enviados o que no tenga el tope Minimo de Profit
            if hash_id in self.sell_enviados.keys():

                # update RepositorioOportunidadescon nuevos Sell
                insert = self.RepositorioOportunidades.actualizar_oportunidad(
                    hash_id=hash_id,
                    estado="pendiente",
                    origen=self.modelo_name,
                    row=row,
                )

                insert = True

            # inserta Oportunidad de venta
            elif hash_id not in self.sell_enviados.keys():

                # Verifica  y actuliza hash_id y fecha de oportinidad si existe
                existe = self.RepositorioOportunidades.actualizar_oportunidad(
                    hash_id=None,
                    estado="pendiente",
                    origen=self.modelo_name,
                    tipo="sell",
                    subtipo="gain",
                    row=row,
                )
                # en casos de existir, elimina hash_id anterior y notifica si el modo está activo
                if existe:
                    self.sell_enviados.pop(hash_id, None)
                    insert = True

                # en casos de no existente, inserta nueva oportunidad
                if not existe:
                    Worigen = origen if origen == "system" else self.modelo_name
                    insert = self.RepositorioOportunidades.insertar_sell(
                        row=row,
                        tipo="sell",
                        subtipo="gain",
                        origen=Worigen,
                        tolerancia_roi=DataHub.Toleranciasell,
                    )
                # marca hash_id como enviada
                self.sell_enviados.update({hash_id: row})

            # si insert es True, significa que se insertó correctamente
            if insert:
                # Verifica que este TRUE mostrar las ventas
                menu_ok = self.MostrarOpcionMenu_enTelegram == "Sell"
                senal_ok = self._filtro_senal_ok(row.get("Symbol", ""))
                _motivo = None
                if not menu_ok:
                    _motivo = f"menu en {self.MostrarOpcionMenu_enTelegram}"
                elif not senal_ok:
                    _motivo = f"filtro de señal {sorted(self.filtro_senal)}"
                self._marca_capa(row, "5_gate_menu", menu_ok and senal_ok, _motivo)
                if menu_ok and senal_ok:
                    await self.opportunity_handler_message_sell(hash_id=hash_id, row=row, origen=origen)

                # capas 5 a 7 se resuelven despues del insert — se anotan sobre la fila ya escrita
                self._persistir_capas(row, hash_id)
        except Exception as e:
            print(f"opportunity_handler(): {e}")

    # Obtener oportunidades desde modelo IA
    async def evaluar_oportunidades_sell_con_IA(self, df_sell=None, umbral_venta=0.65, umbral_observacion=0.35):
        """
        Sistema de dos umbrales:
        - confianza >= umbral_venta (0.65): Enviar a Telegram para vender
        - umbral_observacion <= confianza < umbral_venta (0.35-0.65): En observación
        - confianza < umbral_observacion (0.35): Ignorar
        """

        def filtrar_por_confianza(df_merged, umbral_min, umbral_max=None, estado=None):
            """Filtra oportunidades por rango de confianza usando merge de pandas."""
            if umbral_max is None:
                # Solo umbral mínimo (aprobadas)
                df_filtrado = df_merged[df_merged["confianza"] >= umbral_min].copy()
                df_filtrado["Comentarios"] = df_filtrado["confianza"].apply(
                    lambda c: f"Oportunity sent by Sell IA Model, confianza {c:.2f}"
                )
            else:
                # Rango de umbrales (observación)
                df_filtrado = df_merged[
                    (df_merged["confianza"] >= umbral_min) & (df_merged["confianza"] < umbral_max)
                ].copy()
                if estado:
                    df_filtrado["estado_ia"] = estado
            return df_filtrado

        try:
            # Modo etiquetado forzado: enviar sin cargar modelo (evita joblib.load innecesario)
            if self.modo_etiquetado_sell:
                for _, row in df_sell.iterrows():
                    await self.oportunity_handler_sell(row=row, origen="system")
                return

            # Cargar modelo (solo cuando se necesita para predicción)
            self.IAsell.load_modelo(self.modelo_name)

            # Sin modelo: enviar para etiquetado
            if self.IAsell.modelo is None:
                self.logger.info("evaluar_oportunidades_sell_con_IA(): Sin modelo, enviando para etiquetado")
                for _, row in df_sell.iterrows():
                    await self.oportunity_handler_sell(row=row, origen="system")
                return

            # Camino unico de prediccion — el panel Sell IA llama exactamente a este metodo
            df_merged = self.IAsell.predecir_oportunidades(df_sell, self.account, DataHub.SellCsvJsonDcolumnas)
            if df_merged is None or df_merged.empty:
                self.logger.warning("evaluar_oportunidades_sell_con_IA(): sin prediccion")
                return

            # 1. Aprobadas para venta (confianza >= umbral_venta)
            aprobadas = filtrar_por_confianza(df_merged, umbral_min=umbral_venta)

            # 2. En observación (umbral_observacion <= confianza < umbral_venta)
            # observacion = filtrar_por_confianza(
            #     df_merged, umbral_min=umbral_observacion, umbral_max=umbral_venta, estado="observacion"
            # )

            # Capas 1 a 3: se anotan para toda fila del CSV, pase o no el umbral.
            # Las descartadas solo dejan rastro si ya tienen oportunidad en BD.
            hash_aprobados = set(aprobadas["hash_id"]) if "hash_id" in aprobadas.columns else set()
            for _, row in df_merged.iterrows():
                if row.get("hash_id") in hash_aprobados:
                    continue
                self._marca_capas_previas(row, umbral_venta)
                self._persistir_capas(row)

            # Procesar aprobadas
            for _, row in aprobadas.iterrows():
                self._marca_capas_previas(row, umbral_venta)
                await self.oportunity_handler_sell(row=row, origen="ia")
        except Exception as e:
            self.logger.error(f"evaluar_oportunidades_sell_con_IA(): {e}")
            traceback.print_exc()

            # Filtrar por confianza mínima
            # aprobadas = resultado[resultado["confianza"] >= umbral].copy()

    def _set_modo_etiquetado(self, tipo: str, valor: bool):
        if tipo == "buy":
            self.modo_etiquetado_buy = valor
            modelo_name = self.modelo_name_buy
        else:
            self.modo_etiquetado_sell = valor
            modelo_name = self.modelo_name
        try:
            modelo_data = BDsystem.get_modelo_ia(modelo_name)
            if modelo_data and modelo_data.get("paramts"):
                params = json.loads(modelo_data["paramts"].decode("utf-8"))
                params["modo_etiquetado"] = valor
                BDsystem.update_modelo_ia(modelo=modelo_name, paramts=json.dumps(params).encode("utf-8"))
        except Exception as e:
            self.logger.error(f"_set_modo_etiquetado(): {e}")

    def get_top_sell(self, top=5) -> list:
        def _tecnicos(row):
            raw = row.get("datos_tecnicos") or row.get("Datostecnicos")
            if not raw:
                return None, {}
            try:
                d = json.loads(raw) if isinstance(raw, str) else raw
                diaria = d.get("diaria", {})
                return diaria.get("rsi"), diaria.get("ema(20,50,100,200)", {})
            except Exception:
                return None, {}

        def _score_hibrido(o):
            confianza = o.get("confianza") or 0
            rsi, emas = _tecnicos(o)
            rsi_score = max(0.0, (rsi - 60) / 40) if rsi is not None else 0.0
            e20 = emas.get("EMA020") or 0
            e50 = emas.get("EMA050") or 0
            e100 = emas.get("EMA100") or 0
            if e20 > 0 and e50 > 0 and e100 > 0 and e20 > e50 > e100:
                tendencia = 1.0
            elif e20 > 0 and e50 > 0 and e20 > e50:
                tendencia = 0.5
            else:
                tendencia = 0.0
            return (confianza * 0.50) + (rsi_score * 0.30) + (tendencia * 0.20)

        def _es_candidato(o):
            cfg = DataHub.gains_config(o.get("vehiculo", "Stock"), "gains_oportunidades")
            if (o.get("Profit") or 0) < cfg["min_ganancia"]:
                return False
            if o.get("confianza") is not None:
                return _score_hibrido(o) >= 0.25
            return (o.get("%Roi") or 0) > DataHub.Toleranciasell

        try:
            if not self.sell_enviados:
                return []
            oportunidades = [o for o in self.sell_enviados.values() if _es_candidato(o)]
            if not oportunidades:
                return []
            return sorted(oportunidades, key=_score_hibrido, reverse=True)[:top]
        except Exception as e:
            print(f"get_top_sell(): {e}")
            return []

    # ============================================================================
    # soporte para gestion de buy
    #
    # ============================================================================
    def message_format_buy(self, row, modo=None):
        try:
            symbol = row.get("Symbol", "")
            vehiculo = row.get("vehiculo", "")
            last = row.get("last", 0)

            if modo == "system":
                mensaje = f"🟢 *System Buy: ${symbol} ({vehiculo};  @price: {last:.4f})*\n"
                if self.modo_etiquetado_buy:
                    mensaje += "⚠️ Modo etiquetado (IA no evalúa)\n"
                mensaje += "```\n"
            elif modo == "top10":
                score = row.get("score", 0) or 0
                gap = (row.get("ganancia_precio", 0) or 0) * 100
                mensaje = f"🟢📊 *TOP Buy: ${symbol} ({vehiculo};  @price: {last:.4f})*\n"
                mensaje += f"*Score: {score:.1f} | Gap: {gap:.2f}%*\n"
                mensaje += "```\n"
            elif modo == "ia":
                confianza = row.get("confianza", 0)
                mensaje = f"🟢 *IA Buy: ${symbol} ({vehiculo};  @price: {last:.4f})*\n"
                mensaje += "```\n"

            mensaje += f"{'Métrica':<18} {'Valor':>12}\n"
            mensaje += f"{'-' * 37}\n"
            mensaje += f"{'Ganancia Precio'  :<18} {row.get('ganancia_precio', 0):>12.2%}\n"
            mensaje += f"{'Ganancia Inv.'    :<18} {row.get('ganancia_inversion', 0):>12.2f}\n"
            mensaje += f"{'Dividend Yield'   :<18} {row.get('dividend_yield', 0):>12.2%}\n"
            mensaje += f"{'Monto Invertir'   :<18} {row.get('pinvertir', 0):>12.2f}\n"
            mensaje += f"{'Cantidad Buy'     :<18} {row.get('cantidad_buy', 0):>12.1f}\n"
            _importe_buy = row.get("cantidad_buy", 0) * last
            mensaje += f"{'Importe'          :<18} {_importe_buy:>12.2f}\n"
            mensaje += f"{'Prec. preBuy'     :<18} {row.get('avgcost', 0):>12.4f}\n"
            mensaje += f"{'Prec. posBuy'     :<18} {row.get('avgcost_post', 0):>12.4f}\n"
            mensaje += f"{'Objetivo'         :<18} {row.get('objetivo', 0):>12.4f}\n"
            mensaje += f"{'Valoracion'       :<18} {""}\n"

            _raw_tec = row.get("Datostecnicos") or row.get("datos_tecnicos")
            if _raw_tec:
                _tec = json.loads(_raw_tec) if isinstance(_raw_tec, str) else _raw_tec
                _rsi_d = _tec.get("diaria", {}).get("rsi")
                _rsi_w = _tec.get("semanal", {}).get("rsi")
                if _rsi_d is not None:
                    _emoji = "💚" if _rsi_d < 30 else "🟢" if _rsi_d < 45 else "🟡" if _rsi_d < 60 else "🟠"
                    _rsi_w_str = f"{_rsi_w:.1f}" if _rsi_w is not None else "N/A"
                    mensaje += f"{'-' * 37}\n"
                    mensaje += f"{'RSI d/w':<18} {_emoji} {_rsi_d:.1f} / {_rsi_w_str}\n"

            if modo == "ia" and confianza is not None:
                mensaje += f"{'-' * 37}\n"
                mensaje += f"{'Confianza IA'     :<18} {confianza:>12.1%}\n"

            tag, suma = self._consenso_info(symbol)
            if tag:
                mensaje += f"{'-' * 37}\n"
                mensaje += f"{'Señal'            :<18} {tag} ({suma:+d})\n"

            if row.get("rsi_alerta"):
                mensaje += f"{'-' * 37}\n"
                mensaje += f"⚠️ RSI elevado en ambos TF (d≥60 + w≥55)\n"

            mensaje += "```"
            return mensaje
        except Exception as e:
            self.logger.error(f"message_format_buy(): {e}")

    async def opportunity_handler_message_buy(self, hash_id, row, origen="system"):
        try:
            # Calendario: si el vehículo no opera hoy, la oportunidad queda en BD pero no se notifica
            _vehiculo = row.get("vehiculo", "Stock")
            if not DataHub.mercado_abierto(_vehiculo):
                self.logger.debug(f"opportunity_handler_message_buy(): {_vehiculo} fuera de calendario → no envía")
                return

            # Para top10: siempre enviar (son los mejores para entrenar)
            # Para otros: verificar control de frecuencia y mejora de score
            if origen != "top10" and not self.modo_etiquetado_buy and not self.Agente_message_Manager_Buy(row):
                return

            # Marcar como enviado y da formato al mensaje
            self.buy_enviados.update({hash_id: row})
            message = self.message_format_buy(row, modo=origen)

            # Send a Telegram si esta activo
            if self.estadoTelegram:
                await self.send_Telegram(message, hash_id)

            # Send al chat si esta activo
            if self.estadoOportunidades:
                self._agregar_mensaje(message)
        except Exception as e:
            self.logger.error(f"opportunity_handler_message_buy(): {e}")

    # Handler para oportunidades de compra
    async def oportunity_handler_buy(self, row, origen="system"):
        try:
            insert = False
            hash_id = self.RepositorioOportunidades.generar_hash_id(
                row.get("account"),
                row.get("Symbol"),
                row.get("vehiculo"),
                row.get("Fecha"),
                "buy",
                "rebalanceo",
                row.get("Recomendado"),
            )

            # Válida los mensajes ya enviados
            if hash_id in self.buy_enviados.keys():
                # En etiquetado: skip DB update + skip reenvío (ya fue procesado)
                if self.modo_etiquetado_buy:
                    return
                self.RepositorioOportunidades.actualizar_oportunidad_buy(
                    hash_id=hash_id,
                    estado="pendiente",
                    origen=self.modelo_name_buy,
                    row=row,
                )
                insert = True

            # Inserta Oportunidad de compra
            elif hash_id not in self.buy_enviados.keys():
                # Verifica y actualiza hash_id y fecha de oportunidad si existe
                existe = self.RepositorioOportunidades.actualizar_oportunidad_buy(
                    hash_id=None,
                    estado="pendiente",
                    origen=self.modelo_name_buy,
                    tipo="buy",
                    subtipo="rebalanceo",
                    row=row,
                )
                # En caso de existir, elimina hash_id anterior y notifica si el modo está activo
                if existe:
                    self.buy_enviados.pop(hash_id, None)
                    insert = True

                # En caso de no existente, inserta nueva oportunidad
                if not existe:
                    Worigen = origen if origen == "system" else self.modelo_name_buy
                    insert = self.RepositorioOportunidades.insertar_buy(
                        row=row,
                        tipo="buy",
                        subtipo="rebalanceo",
                        origen=Worigen,
                    )
                # Marca hash_id como enviada
                self.buy_enviados.update({hash_id: row})

            # Si insert es True, significa que se insertó correctamente
            if insert:
                # En modo etiquetado: siempre enviar (bypassea el filtro de menú Telegram)
                # El filtro de Señal manda igual: es preferencia del usuario, no un gate de calidad
                _menu_ok = self.MostrarOpcionMenu_enTelegram == "Buy" or self.modo_etiquetado_buy
                if _menu_ok and self._filtro_senal_ok(row.get("Symbol", "")):
                    await self.opportunity_handler_message_buy(hash_id=hash_id, row=row, origen=origen)
        except Exception as e:
            self.logger.error(f"oportunity_handler_buy(): {e}")

    # Obtener oportunidades de compra desde modelo IA
    async def evaluar_oportunidades_buy_con_IA(self, df_buy=None, umbral_compra=0.65, umbral_observacion=0.35):
        """
        Sistema de dos umbrales para Buy:
        - confianza >= umbral_compra (0.65): Enviar a Telegram para comprar
        - umbral_observacion <= confianza < umbral_compra: En observación
        - confianza < umbral_observacion: Ignorar
        """

        def filtrar_por_confianza(df_merged, umbral_min, umbral_max=None, estado=None):
            """Filtra oportunidades por rango de confianza usando merge de pandas."""
            if umbral_max is None:
                df_filtrado = df_merged[df_merged["confianza"] >= umbral_min].copy()
                df_filtrado["Comentarios"] = df_filtrado["confianza"].apply(
                    lambda c: f"Oportunity sent by Buy IA Model, confianza {c:.2f}"
                )
            else:
                df_filtrado = df_merged[
                    (df_merged["confianza"] >= umbral_min) & (df_merged["confianza"] < umbral_max)
                ].copy()
                if estado:
                    df_filtrado["estado_ia"] = estado
            return df_filtrado

        try:
            # Modo etiquetado forzado: enviar sin cargar modelo (evita joblib.load innecesario)
            if self.modo_etiquetado_buy:
                for _, row in df_buy.iterrows():
                    await self.oportunity_handler_buy(row=row, origen="system")
                return

            # Cargar modelo solo cuando se necesita para predicción
            self.IAbuy.load_modelo(self.modelo_name_buy)

            # Sin modelo: enviar para etiquetado
            if self.IAbuy.modelo is None:
                self.logger.info("evaluar_oportunidades_buy_con_IA(): Sin modelo, enviando para etiquetado")
                for _, row in df_buy.iterrows():
                    await self.oportunity_handler_buy(row=row, origen="system")
                return

            # Camino unico de prediccion — el panel Buy IA llama exactamente a este metodo
            df_merged = self.IAbuy.predecir_oportunidades(df_buy, self.account, DataHub.BuyCsvJsonDcolumnas)
            if df_merged is None or df_merged.empty:
                self.logger.warning("evaluar_oportunidades_buy_con_IA(): sin prediccion")
                return

            # Aprobadas para compra (confianza >= umbral_compra)
            aprobadas = filtrar_por_confianza(df_merged, umbral_min=umbral_compra)

            # Procesar aprobadas
            for _, row in aprobadas.iterrows():
                await self.oportunity_handler_buy(row=row, origen="ia")
        except Exception as e:
            self.logger.error(f"evaluar_oportunidades_buy_con_IA(): {e}")
            traceback.print_exc()

    # obtenen muestra para entrenamiento del modelo de sell
    def obtener_dataframe_entrenamiento_IA(self, tipo="sell", return_stats=False):
        """
        Extrae las oportunidades con decisión tomada y devuelve un DataFrame
        con todos los campos necesarios para entrenamiento IA.

        Criterio de filtrado:
        - Solo oportunidades con recomendado = 1 (aprobada) o -1 (rechazada)
        - Excluye automáticamente pendientes (recomendado = 0 o NULL)
        - Independiente del estado (ejecutada, rechazada, no repetir, etc.)
        - El campo 'recomendado' es el indicador definitivo de decisión humana

        Args:
            tipo: Tipo de oportunidad ("sell" o "buy")
            return_stats: Si True, retorna (df, errores_parseo)

        Returns:
            DataFrame con datos de entrenamiento, o (DataFrame, dict) si return_stats=True
        """
        try:
            # Obtener todas las oportunidades del tipo (sin filtro de estado)
            # Filtraremos solo por recomendado in [1, -1] que es el indicador real de decisión
            oportunidades, ix = self.RepositorioOportunidades.obtener_por_tipo(tipo=tipo)

            registros = []
            errores_parseo = {
                "sin_decision": 0,
                "json_invalido": 0,
                "detalle_no_dict": 0,
                "indicadores_no_dict": 0,
                "otros": 0,
            }

            for op in oportunidades:
                try:
                    # Filtro único: verificar decisión tomada (recomendado = 1 o -1)
                    # Esto excluye automáticamente pendientes (recomendado = 0 o NULL)
                    if op[ix.index("recomendado")] not in [1, -1]:
                        errores_parseo["sin_decision"] += 1
                        continue

                    # Parsear json_detalle (maneja doble/triple codificación)
                    json_detalle_raw = op[ix.index("json_detalle")]
                    try:
                        if isinstance(json_detalle_raw, str):
                            detalle = json.loads(json_detalle_raw)
                            if isinstance(detalle, str):
                                detalle = json.loads(detalle)
                        else:
                            detalle = json_detalle_raw
                    except json.JSONDecodeError:
                        errores_parseo["json_invalido"] += 1
                        continue

                    if not isinstance(detalle, dict):
                        errores_parseo["detalle_no_dict"] += 1
                        continue

                    # Parsear indicadores (puede ser string con triple codificación)
                    indicadores_raw = detalle.get("indicadores", {})
                    if isinstance(indicadores_raw, str):
                        try:
                            indicadores = json.loads(indicadores_raw)
                        except json.JSONDecodeError:
                            errores_parseo["indicadores_no_dict"] += 1
                            continue
                    else:
                        indicadores = indicadores_raw

                    if not isinstance(indicadores, dict):
                        errores_parseo["indicadores_no_dict"] += 1
                        continue

                    # Extraer datos de indicadores diarios (preferencia)
                    indicadores_diaria = (
                        indicadores.get("diaria", {}) if isinstance(indicadores.get("diaria"), dict) else {}
                    )

                    # Extraer EMAs largos y cortos
                    emas_largos = (
                        indicadores_diaria.get("ema(20,50,100,200)", {})
                        if isinstance(indicadores_diaria.get("ema(20,50,100,200)"), dict)
                        else {}
                    )
                    emas_cortos = (
                        indicadores_diaria.get("ema(09,21,055,144)", {})
                        if isinstance(indicadores_diaria.get("ema(09,21,055,144)"), dict)
                        else {}
                    )
                    fibo = (
                        indicadores_diaria.get("retroceso_fibonacci", {})
                        if isinstance(indicadores_diaria.get("retroceso_fibonacci"), dict)
                        else {}
                    )

                    # Nombres con sufijo _d para compatibilidad con cargar_datos() en Class_IA_modelos
                    fila = {
                        "symbol": op[ix.index("symbol")],
                        "recomendado": op[ix.index("recomendado")],
                        "profit": detalle.get("profit"),
                        "roi": detalle.get("roi"),
                        # Indicadores diarios con sufijo _d
                        "rsi_d": indicadores_diaria.get("rsi"),
                        "macd_d": indicadores_diaria.get("macd"),
                        "Close_d": indicadores_diaria.get("precio_calculo"),
                        "EMA020_d": emas_largos.get("EMA020"),
                        "EMA050_d": emas_largos.get("EMA050"),
                        "EMA100_d": emas_largos.get("EMA100"),
                        "EMA200_d": emas_largos.get("EMA200"),
                        "EMA009_d": emas_cortos.get("EMA009"),
                        "EMA021_d": emas_cortos.get("EMA021"),
                        "EMA055_d": emas_cortos.get("EMA055"),
                        "EMA144_d": emas_cortos.get("EMA144"),
                        "fibo_longico_d": fibo.get("longico"),
                        # NOTA: fibo_alcista y fibo_bajista son dicts con niveles (23.6%, 38.2%, etc.)
                        # Por ahora los omitimos para evitar error "float() argument must be a string or real number, not 'dict'"
                    }
                    registros.append(fila)

                except Exception as e:
                    errores_parseo["otros"] += 1
                    continue

            df = pd.DataFrame(registros)

            if return_stats:
                return df, errores_parseo
            return df
        except Exception as e:
            print(f"obtener_dataframe_entrenamiento_IA(): {e}")
            if return_stats:
                return pd.DataFrame(), {"error_general": str(e)}
            return pd.DataFrame()

    def get_top_buy(self, top=5) -> list:
        def _tecnicos(row):
            raw = row.get("Datostecnicos")
            if not raw:
                return None, {}
            try:
                d = json.loads(raw) if isinstance(raw, str) else raw
                diaria = d.get("diaria", {})
                return diaria.get("rsi"), diaria.get("ema(20,50,100,200)", {})
            except Exception:
                return None, {}

        def _score_hibrido(o):
            confianza = o.get("confianza") or 0
            rsi, emas = _tecnicos(o)
            rsi_score = max(0.0, (60 - rsi) / 60) if rsi is not None else 0.0
            e20 = emas.get("EMA020") or 0
            e50 = emas.get("EMA050") or 0
            e100 = emas.get("EMA100") or 0
            if e20 > 0 and e50 > 0 and e100 > 0 and e20 > e50 > e100:
                tendencia = 1.0
            elif e20 > 0 and e50 > 0 and e20 > e50:
                tendencia = 0.5
            else:
                tendencia = 0.0
            return (confianza * 0.50) + (rsi_score * 0.30) + (tendencia * 0.20)

        def _es_candidato(o):
            if o.get("confianza") is not None:
                return _score_hibrido(o) >= 0.25
            return (
                (o.get("score") or 0) >= DataHub.MinScoreBuy
                and (o.get("ganancia_precio") or 0) >= DataHub.MinGananciaPrecio
            )

        try:
            if not self.buy_enviados:
                return []
            oportunidades = [o for o in self.buy_enviados.values() if _es_candidato(o)]
            if not oportunidades:
                return []
            return sorted(oportunidades, key=_score_hibrido, reverse=True)[:top]
        except Exception as e:
            print(f"get_top_buy(): {e}")
            return []


# Inicio chatbot ----------------------------------------------------------------------------------------------------------------
class BotonFlotante(tk.Toplevel):
    def __init__(self, master=None, on_click=None):
        super().__init__(master)
        self.bgcolor = "DarkCyan"
        self.geometry("80x80+1830+945")
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.70)
        self.configure(bg=self.bgcolor)

        self.on_click = on_click

        # chatbot y/o asistente ---------------------------------------------------------------------------------------
        Imagen_tk = BDsystem.select_image(idd=330, size=(84, 84))

        boton = tk.Button(
            self,
            image=Imagen_tk,
            bg=self.bgcolor,
            fg="blue",
            font=("Segoe UI", 43),
            bd=0,
            relief="flat",
            activebackground="#555",
            command=self.activar_chatbot,
        )
        boton.image = Imagen_tk
        boton.pack(fill=tk.BOTH, expand=True)

    def activar_chatbot(self):
        self.withdraw()
        if self.on_click:
            self.on_click()


# 🎯 Integración ---------------------------------------------------------------------------------------------------------------
def AsistenteChatbot(root=None):
    def mostrar_asistente():
        bot.deiconify()

    def mostrar_boton():
        boton_flotante.deiconify()

    try:
        bot = Chatbot(master=root, on_minimizar=mostrar_boton)
        boton_flotante = BotonFlotante(root, on_click=mostrar_asistente)
        bot.run()

        # oculta chat al inicio. Solo se activa desde el boton flotante
        bot._al_perder_foco()

    except Exception as error:
        print(f"AsistenteChatbot(): {error}")


def app():
    master = tk.Tk()
    master.withdraw()
    AsistenteChatbot(root=master)
    master.mainloop()


if __name__ == "__main__":
    app()
