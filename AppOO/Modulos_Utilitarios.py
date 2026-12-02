from Modulos_python import (
    datetime,
    timedelta,
    pd,
    tk,
    ttk,
    os,
    sys,
    json,
    time,
    logging,
    wraps,
    E,
    W,
    N,
    S,
    date,
    relativedelta,
    Path,
    EMAIndicator,
    MACD,
    RSIIndicator,
    math,
    filedialog,
    messagebox,
    subprocess,
    threading,
    requests,
)

_SCHEDULE_LOCK = threading.Lock()

# TTL del caché de sesion.parameters — un UPDATE en BD se refleja sin reiniciar la app
PARAMS_TTL = 60

AGENTES_SCHEDULE = {
    "Agente_MarketScreener": {"intervalo": 86400, "desc": "Discovery + Yahoo (diario)", "active": True, "nivel": 1},
    "Agente_PriceSync": {
        "intervalo": 43200,
        "desc": "Precios batch Screener+Consenso+Candidatos (12h)",
        "active": True,
        "nivel": 1,
    },
    "Agente_InstitucionalScore": {
        "intervalo": 86400,
        "desc": "Ownership institucional (diario)",
        "active": True,
        "nivel": 2,
    },
    "Agente_ConsensoCache": {
        "intervalo": 300,
        "desc": "Materializa consenso_tag en market (5 min)",
        "active": True,
        "nivel": 2,
    },
    "Agente_EdgarFunds": {
        "intervalo": 2592000,
        "desc": "Fondos EDGAR company.idx (mensual)",
        "active": True,
        "nivel": 1,
    },
    "Agente_FundFilings": {"intervalo": 604800, "desc": "Descarga XMLs 13F-HR (semanal)", "active": True, "nivel": 2},
    "Agente_13FHoldings": {
        "intervalo": 86400,
        "desc": "Parsea XMLs → fund_holdings (diario)",
        "active": True,
        "nivel": 2,
    },
    "Agente_13FScores": {"intervalo": 86400, "desc": "Recalcula inst_score (diario)", "active": True, "nivel": 2},
    "Agente_AuditPortfolio": {
        "intervalo": 2592000,
        "desc": "Auditoría cartera delistados (mensual)",
        "active": True,
        "nivel": 1,
    },
    "Agente_ClasificadorETF": {
        "intervalo": 604800,
        "desc": "Clasifica ETFs con estrategia Balance (semanal)",
        "active": True,
        "nivel": 1,
    },
    "Agente_LtvControl": {"intervalo": 300, "desc": "LTV colateral Binance (5 min)", "active": True, "nivel": 1},
    "Agente_StockBeta": {"intervalo": 3600, "desc": "Beta portfolio Stock (1 hora)", "active": True, "nivel": 1},
    "Agente_ExtractosWatcher": {
        "intervalo": 3600,
        "desc": "Escanea tmp/extractos/ y carga PDFs (1 hora)",
        "active": True,
        "nivel": 1,
    },
    "Agente_SplitsControl": {
        "intervalo": 86400,
        "desc": "Detecta y aplica splits a booktrading (diario)",
        "active": True,
        "nivel": 1,
    },
    "Agente_PerformaValidator": {
        "intervalo": 3600,
        "desc": "Detecta precios yfinance corruptos y purga (1 hora)",
        "active": True,
        "nivel": 1,
    },
    "Agente_Sentimiento": {
        "intervalo": 28800,
        "desc": "Sentimiento general de noticias por símbolo vía Claude (3 veces/día)",
        "active": True,
        "nivel": 1,
    },
    "Agente_InterpreteSentimiento": {
        "intervalo": 86400,
        "desc": "Patrón histórico sentimiento vía Claude (diario)",
        "active": True,
        "nivel": 2,
    },
    "Agente_ApiCostTracker": {
        "intervalo": 3600,
        "desc": "Costos API Anthropic del mes (1 hora)",
        "active": True,
        "nivel": 1,
    },
    "Agente_YouTubeScanner": {
        "intervalo": 86400,
        "desc": "Candidatos de canales YouTube de inversión vía RSS + Claude (diario)",
        "active": True,
        "nivel": 1,
    },
    "Agente_SyncOrders": {
        "intervalo": 300,
        "desc": "Sincroniza order_trader con IB y Binance (5 min)",
        "active": True,
        "nivel": 1,
    },
    "Agente_OrderEodCleanup": {
        "intervalo": 3600,
        "desc": "Limpieza periódica order_trader: plazos + validación API (1 hora)",
        "active": True,
        "nivel": 1,
    },
    "Agente_GainsCapture": {
        "intervalo": 3600,
        "desc": "Venta parcial por niveles ROI en activos volátiles N — solo mercado abierto NY (1h)",
        "active": True,
        "nivel": 1,
    },
}


def wait_rate(intervalo_segundos: int, persist: bool = False, initial_delay: int = 0, desc: str = "", nivel: int = 1,
              ventana: tuple = None):
    """Decorador: restringe la ejecución a una vez por intervalo. persist=True sobrevive reinicios.
    initial_delay: segundos a esperar en el primer arranque antes de ejecutar por primera vez.
    desc/nivel: si se pasan, registra el agente en AGENTES_SCHEDULE automáticamente.
    ventana: (hora_desde, hora_hasta) restringe la ejecución a esa franja horaria. Fuera de la franja
    NO se toca last_run — el turno queda pendiente en vez de consumirse sin trabajo. El atraso se
    acumula y, pasado intervalo*1.5, se ejecuta igual (_overdue)."""
    _FILE = "agents_schedule.json"

    def decorator(func):
        if desc and func.__name__ not in AGENTES_SCHEDULE:
            AGENTES_SCHEDULE[func.__name__] = {
                "intervalo": intervalo_segundos,
                "desc": desc,
                "active": True,
                "nivel": nivel,
            }
        if func.__name__ in AGENTES_SCHEDULE:
            AGENTES_SCHEDULE[func.__name__].setdefault("run_count", 0)
        func.last_run = 0

        @wraps(func)
        def wrapper(*args, **kwargs):
            ahora = time.time()
            forced = AGENTES_SCHEDULE.get(func.__name__, {}).get("force", False)
            if func.last_run == 0:
                if persist:
                    with _SCHEDULE_LOCK:
                        func.last_run = read_json_tmp(_FILE).get(func.__name__, 0)
                if func.last_run == 0 and initial_delay > 0:
                    func.last_run = ahora - intervalo_segundos + initial_delay
            transcurrido = ahora - func.last_run
            if not forced and transcurrido < intervalo_segundos:
                logging.getLogger("ClassAgenteIA").debug(
                    f"wait_rate: '{func.__name__}' bloqueado — faltan {int(intervalo_segundos - transcurrido)}s"
                )
                wrapper._overdue = False
                return None
            wrapper._overdue = transcurrido > intervalo_segundos * 1.5
            if ventana and not forced and not wrapper._overdue:
                if not (ventana[0] <= datetime.now().hour < ventana[1]):
                    logging.getLogger("ClassAgenteIA").debug(
                        f"wait_rate: '{func.__name__}' fuera de ventana {ventana} — turno pendiente"
                    )
                    return None
            import inspect  # import diferido — evita ciclo de inicialización con módulos que importan wait_rate
            if "forced" in inspect.signature(func).parameters:
                resultado = func(*args, forced=forced, **kwargs)
            else:
                resultado = func(*args, **kwargs)
            AGENTES_SCHEDULE.get(func.__name__, {}).pop("force", None)
            func.last_run = ahora
            if func.__name__ in AGENTES_SCHEDULE:
                AGENTES_SCHEDULE[func.__name__]["run_count"] = AGENTES_SCHEDULE[func.__name__].get("run_count", 0) + 1
            if persist:
                with _SCHEDULE_LOCK:
                    data = read_json_tmp(_FILE)
                    data[func.__name__] = ahora
                    write_json_tmp(_FILE, data)
            wrapper._overdue = False
            return resultado

        return wrapper

    return decorator



def track_claude_usage(vehiculo: str, tokens_in: int, tokens_out: int):
    """Acumula calls + tokens por clave API en tmp/claude_usage_by_key.json."""
    data = read_json_tmp("claude_usage_by_key.json")
    entry = data.setdefault(vehiculo, {"calls": 0, "tokens_in": 0, "tokens_out": 0})
    entry["calls"] += 1
    entry["tokens_in"] += tokens_in
    entry["tokens_out"] += tokens_out
    write_json_tmp("claude_usage_by_key.json", data)


def call_claude(prompt: str, api_key: str, session_key: str, logger, max_tokens: int = 500, timeout: int = 20):
    """POST a Claude API, retorna primer bloque JSON parseado o None. Los errores van al logger del llamador."""
    try:
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": "claude-haiku-4-5-20251001", "max_tokens": max_tokens,
                  "messages": [{"role": "user", "content": prompt}]},
            timeout=timeout,
        )
        if not resp.ok:
            logger.error(f"call_claude({session_key}): HTTP {resp.status_code} — {resp.text[:200]}")
            return None
        usage = resp.json().get("usage", {})
        track_claude_usage(session_key, usage.get("input_tokens", 0), usage.get("output_tokens", 0))
        text = resp.json()["content"][0]["text"].strip()
        start, end = text.find("{"), text.rfind("}") + 1
        if start >= 0 and end > start:
            return json.loads(text[start:end])
    except Exception as e:
        logger.error(f"call_claude({session_key}): {e}")
    return None


def format_financiero(width=0, importe=0, divisa="USD"):
    # Mapa de Versalitas
    small_caps = {"A": "ᴀ", "R": "ʀ", "S": "ꜱ", "V": "ᴠ", "E": "ᴇ", "U": "ᴜ", "D": "ᴅ"}
    divisa_pro = "".join(small_caps.get(c, c) for c in divisa.upper())

    # Primero formateamos el número con su coma
    formateado = "{:.0f}".format(importe)

    # Luego unimos con la divisa y aplicamos el ancho total al string resultante
    string_final = f"{formateado} {divisa_pro}"

    return "{:>{}s}".format(string_final, width)


POSICION_CAMPOS_MONETARIOS = (
    "mrkprice", "open", "costobase", "mktvalue", "unrealizedpnl", "dgyp", "dividendo", "objetivo", "deuda",
)


def posicion_a_usd(posicion, factor=1.0, divisa="USD"):
    """Convierte a USD los importes de una posicion y sella la divisa y el factor aplicado.

    Contrato de la tabla `inversion`: todo lo que se escribe ahi esta en USD. Los KPI del panel
    (Total dGyP, Total Inversion, UnP&L, Deuda) suman entre vehiculos sin mirar la moneda, asi que
    un vehiculo que escriba en moneda nativa contamina el consolidado sin que nada lo detecte.

    Hasta ahora cada `struct_positions_*` dividia por su factor a mano — BBVA.ARS lo hace bien,
    pero nada obliga a que un vehiculo nuevo se acuerde. Esta funcion es ese lugar unico.

    `divisa` y `factor_cambio` quedan en la posicion como el recibo de la conversion: sirven para
    reconstruir el valor en moneda nativa cuando la UI lo necesita (la pestana Ars multiplica por
    `factor_cambio` para mostrar pesos). NO son "lo que falta aplicar" — aplicarlos de nuevo al
    consumir duplica la conversion.

    Ratios (`retorno`, `peso`, `dividendYield`) y `position` no se tocan: son invariantes de moneda.
    """
    divisa = (divisa or "USD").upper()[:3]
    try:
        factor = float(factor or 0)
    except (TypeError, ValueError):
        factor = 0.0

    if divisa == "USD":
        posicion["divisa"] = "USD"
        posicion["factor_cambio"] = 1.0
        return posicion

    if factor <= 0:
        # sin factor no hay conversion posible: se deja el importe nativo y se sella factor 0 para
        # que la fila quede identificable en vez de pasar por USD sin que nadie lo note
        logging.getLogger().error(
            f"posicion_a_usd({posicion.get('ticket')}): divisa={divisa} sin factor de cambio valido "
            f"({factor}) — importes quedan en moneda nativa"
        )
        posicion["divisa"] = divisa
        posicion["factor_cambio"] = 0.0
        return posicion

    for campo in POSICION_CAMPOS_MONETARIOS:
        if campo in posicion:
            try:
                posicion[campo] = float(posicion[campo] or 0) / factor
            except (TypeError, ValueError):
                posicion[campo] = 0.0

    posicion["divisa"] = divisa
    posicion["factor_cambio"] = factor
    return posicion


def is_null(s):
    """Valida si el parametro contingent valor Null o espacios"""

    if s is None or (isinstance(s, str) and (s.isspace() or s == "")):
        rc = True
    else:
        rc = False
    return rc


def is_none(s) -> bool:
    """Valida si el parametro contingent valor None"""
    if s is None:
        rc = True
    else:
        rc = False
    return rc


def is_datetime(s):
    try:
        datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
        return True
    except ValueError:
        return False


def is_numeric(s) -> bool:
    """Valida si es numerico  string"""
    try:
        if is_none(s):
            return False
        else:
            float(s)
            return True
    except ValueError:
        return False


def is_vacio(s) -> bool:
    """
    @param s: dict o list
    @return:  Valida si 's' es vacio
    """
    sset = True
    try:
        if type(s) is dict:
            if s == {}:
                sset = False
            else:
                if "Stock" in s or "Crypto" in s:
                    sset = False

        if type(s) is list:
            if s == []:
                sset = False

    except ValueError:
        return sset


# Calcula la cantidad de dígitos decimales a partir de un step_size.
def calculate_decimal_places(step_size):
    """
    Calcula la cantidad de dígitos decimales a partir de un step_size.
    Ej: 0.1 -> 1, 0.01 -> 2, 0.00001 -> 5
    """
    if step_size > 0:
        return int(round(-math.log10(step_size)))


def is_magnitud(x) -> int:
    """
    @param x: numero decimal
    @return: obtiene magnitud de numero
    """
    try:
        i = 0
        if is_numeric(x):
            n = int(x)
            for i in range(0, 100):
                if n % 10 == 0:
                    if int(n / 10) == 0:
                        return i - 1

                n = int(n / 10)

    except ValueError:
        return -1


def str_float(s):
    try:
        return float(s)
    except (ValueError, TypeError):
        return 0.0


# ordena estructura array[dict()] donde cada elemento es dict()
def sort_positions(struct, orden) -> list:
    i = 0
    dic = list(orden[0].values())
    keys = dic[0]
    como = orden[1]
    if como == "ASC":
        for i in range(len(struct) - 1):
            for j in range(i + 1, len(struct)):
                if struct[i][keys] > struct[j][keys]:
                    sortposition = struct[i]
                    struct[i] = struct[j]
                    struct[j] = sortposition
    else:
        for i in range(len(struct) - 1):
            for j in range(i + 1, len(struct)):
                if struct[i][keys] < struct[j][keys]:
                    sortposition = struct[i]
                    struct[i] = struct[j]
                    struct[j] = sortposition

    return struct


def valida_meses_consecutivos(inicio=None, fin=None):
    """
    @param inicio:  fecha inicial
    @param fin: fecha final
    @return: retorna TRUE si los meses son consecutivos entre inicio y fin."""

    s_fin, s_inicio = "", ""
    if isinstance(inicio, date):
        s_inicio = inicio.strftime("%Y-%m")
    elif isinstance(inicio, str):
        s_inicio = datetime.strptime(inicio, "%Y-%m")

    if isinstance(fin, datetime):
        s_fin = fin.strftime("%Y-%m")
    elif isinstance(fin, date):
        s_fin = fin.strftime("%Y-%m")

    f_inicio = datetime.strptime(s_inicio, "%Y-%m")
    f_fin = datetime.strptime(s_fin, "%Y-%m")
    diferencia = relativedelta(dt1=f_fin, dt2=f_inicio, months=1)

    return f_fin == f_inicio + diferencia


def buscar_ticker(positions, ticket) -> float:
    """
    @param positions: estructura de portafolio
    @param ticket:  activo a buscar en positions
    @return:  logic de encontrado o NO y la información encontrada
    """
    keys, found = False, {}
    if type(positions) is dict:
        keys = dict()
        for keys in positions:
            ix = "contractDesc" if "contractDesc" in keys else "ticket"
            if keys[ix] == ticket:
                found = True
                break

    if type(positions) is list:
        keys = dict()
        for keys in positions:
            ix = "contractDesc" if "contractDesc" in keys else "ticket"
            if keys[ix] == ticket:
                found = True
                break

    return found, keys


def convierte_ticket_crypto(s: str) -> str:
    conversion_yfinance = {"VRLA": "VRLAF", "POL-USD": "POL28321-USD"}
    ticket = s
    ticket = ticket.replace("USDT", "-USD")
    ticket = ticket.replace(" CRYPTO", "-USD")

    # conversion temporal para los symbol IBKR's no están yfinance
    ticket = ticket if ticket not in conversion_yfinance else conversion_yfinance[ticket]
    return ticket


def convierte_ticket_stock(simbolo: str, divisa: str = "USD") -> str:
    # IB registra tickers canadienses sin sufijo; yfinance necesita .TO para TSX
    if divisa == "CAD" and not simbolo.endswith(".TO"):
        return simbolo + ".TO"
    return simbolo


def currency(y=None, pos=None):
    """The two arguments are the value and tick position"""
    x = y if y >= 0 else -y

    if x >= 1e6:
        s = "${:1.1f}M".format(y * 1e-6)
    else:
        if x < 1e3:
            if x > 1:
                s = "${:3.1f}".format(y)
            else:
                s = "${:3.3f}".format(y)
        else:
            s = "${:1.1f}K".format(y * 1e-3)

    return s


def porcentaje(y, pos=1):
    """The two arguments are the value porcentaje"""
    x = y if y >= 0 else -y

    if x >= 1e3:
        s = "{:4.0%}".format(y)
    else:
        if x < 1e2:
            s = "{:3.2%}".format(y)
        else:
            s = "{:2.1%}".format(y)

    return s


def display_red_green(campo=None, i=None) -> str:
    if not is_none(i):
        if i % 2 != 0:
            cbg = "Wr.TLabel" if campo < 0 else "Wg.TLabel"

        if i % 2 == 0:
            cbg = "Br.TLabel" if campo < 0 else "Bg.TLabel"

    if is_none(i):
        cbg = "Wr.TLabel" if campo < 0 else "Wg.TLabel"

    return cbg


def display_azul(campo, i) -> str:
    if campo < 0.10:
        iibg = "Cb.TLabel" if i == 5 else ("Cb.TLabel" if i % 2 == 0 else "Cw.TLabel")
    else:
        iibg = "Sy.TLabel" if i == 5 else ("Sy.TLabel" if i % 2 == 0 else "Cw.TLabel")

    return iibg


def margin_risk_status(margen):
    """Semáforo de riesgo de margen. margen = (deuda/equity) × beta.
    %Uso        Estado      Acción
    0%–20%      🟢 Seguro   OK
    20%–50%     🟡 Moderado Cuidado
    50%–80%     🟠 Alto     Reducir
    80%+        🔴 Peligro  Riesgo real
    """
    if margen < 0.20:
        return {"emoji": "🟢", "estado": "Seguro", "accion": "OK", "color": "#2ecc71"}
    if margen < 0.50:
        return {"emoji": "🟡", "estado": "Moderado", "accion": "Cuidado", "color": "#f1c40f"}
    if margen < 0.80:
        return {"emoji": "🟠", "estado": "Alto", "accion": "Reducir", "color": "#e67e22"}
    return {"emoji": "🔴", "estado": "Peligro", "accion": "Riesgo real", "color": "#e74c3c"}


def vehiculo_parm(vehiculo=None):
    """
    @param vehiculo:
    @return:
    """
    if vehiculo in ("Crypto", "token", "BotCrypto"):
        symbol = "BTCUSDT"
        rtn_index = "Return BTC"
        cum_index = "Cum BTC"
        index_ref = "BTC++index"

    elif vehiculo == "Stock":
        symbol = "^GSPC"
        rtn_index = "Return SPX"
        cum_index = "Cum SPX"
        index_ref = "SPX++index"

    elif vehiculo == "BBVA.ARS":
        symbol = "ARS=X"
        rtn_index = "Return ARS"
        cum_index = "Cum ARS"
        index_ref = "USD/ARS"

    return symbol, rtn_index, cum_index, index_ref


# Función para calcular retorceso de fibonacci
def retrocesos_fib(low=None, high=None, ema09=None, ema21=None, datos=None, desde=None):
    """
    @param low:
    @param high:
    @param ema09: serie de media movil exponencial 9
    @param ema21: serie de media movil exponencial 21
    @param datos: serie de datos de precios
    @param desde: fecha desde la cual se calcularan los retrocesos
    @return:  sucesión fibonacci y tendencia alcista o bajista."""

    fib = [0, 0.236, 0.382, 0.50, 0.618, 0.786, 1.0, 1.272, 1.618, 2.0]
    t_alcista, t_bajista, long = {}, {}, True
    rango = high - low
    for ix, valor in enumerate(fib):
        key = "{:> 3.1%}".format(valor)
        t_alcista.update({key: float(low + valor * rango)})

        if high - valor * rango > 0:
            fib_ant = high - valor * rango
            t_bajista.update({key: float(fib_ant)})
        else:
            t_bajista.update({key: float(fib_ant)})

    if ema09 <= ema21:
        zone_fib0 = dict(
            y1=t_alcista[" 0.0%"],
            y2=t_alcista[" 23.6%"],
            color="red",
            alpha=0.2,
            interpolate=True,
            where=(datos["EMA009"].index > desde),
        )
        zone_fib1 = dict(
            y1=t_alcista[" 23.6%"],
            y2=t_alcista[" 38.2%"],
            color="green",
            alpha=0.2,
            interpolate=True,
            where=(datos["EMA009"].index > desde),
        )
        zone_fib2 = dict(
            y1=t_alcista[" 38.2%"],
            y2=t_alcista[" 61.8%"],
            color="lime",
            alpha=0.2,
            interpolate=True,
            where=(datos["EMA009"].index > desde),
        )
        zone_fib3 = dict(
            y1=t_alcista[" 61.8%"],
            y2=t_alcista[" 78.6%"],
            color="cyan",
            alpha=0.2,
            interpolate=True,
            where=(datos["EMA009"].index > desde),
        )
        zone_fib4 = dict(
            y1=t_alcista[" 78.6%"],
            y2=t_alcista[" 100.0%"],
            color="gray",
            alpha=0.2,
            interpolate=True,
            where=(datos["EMA009"].index > desde),
        )
        zone_fib5 = dict(
            y1=t_alcista[" 100.0%"],
            y2=t_alcista[" 127.2%"],
            color="blue",
            alpha=0.2,
            interpolate=True,
            where=(datos["EMA009"].index > desde),
        )
    else:
        long = False
        zone_fib0 = dict(
            y1=t_bajista[" 0.0%"],
            y2=t_bajista[" 23.6%"],
            color="red",
            alpha=0.2,
            interpolate=True,
            where=(datos["EMA009"].index > desde),
        )
        zone_fib1 = dict(
            y1=t_bajista[" 23.6%"],
            y2=t_bajista[" 38.2%"],
            color="green",
            alpha=0.2,
            interpolate=True,
            where=(datos["EMA009"].index > desde),
        )
        zone_fib2 = dict(
            y1=t_bajista[" 38.2%"],
            y2=t_bajista[" 61.8%"],
            color="lime",
            alpha=0.2,
            interpolate=True,
            where=(datos["EMA009"].index > desde),
        )
        zone_fib3 = dict(
            y1=t_bajista[" 61.8%"],
            y2=t_bajista[" 78.6%"],
            color="cyan",
            alpha=0.2,
            interpolate=True,
            where=(datos["EMA009"].index > desde),
        )
        zone_fib4 = dict(
            y1=t_bajista[" 78.6%"],
            y2=t_bajista[" 100.0%"],
            color="gray",
            alpha=0.2,
            interpolate=True,
            where=(datos["EMA009"].index > desde),
        )
        zone_fib5 = dict(
            y1=t_bajista[" 100.0%"],
            y2=t_bajista[" 127.2%"],
            color="blue",
            alpha=0.3,
            interpolate=True,
            where=(datos["EMA009"].index > desde),
        )

    return (
        long,
        t_alcista,
        t_bajista,
        zone_fib0,
        zone_fib1,
        zone_fib2,
        zone_fib3,
        zone_fib4,
        zone_fib5,
    )


def nivel_fib(ax, l_ix, t_alcista, t_bajista, long):
    if long:
        t_fib = t_alcista
    else:
        t_fib = t_bajista
    i = 0
    for key, valor in t_fib.items():
        if i != 0 and long:
            ax.text(l_ix, valor, key, fontsize=5, ha="center", color="white")

        if i != 6 and not long:
            ax.text(l_ix, valor, key, fontsize=5, ha="center", color="white")

        i += 1
    return ax


def numero_fib(n=None) -> int:
    """
    @param n:  numero de entrada
    @return: obtiene numero fibonacci inmediato inferior al input
    """
    fib = [0, 1, 2]
    for i in range(3, 15):
        fib.append(fib[i - 2] + fib[i - 1])
        if fib[i] > n:
            break
    return fib[i - 1]


# reemplaza nan por null -- esto es para escribitra de json
def limpiar_nan(obj):
    if isinstance(obj, dict):
        return {k: limpiar_nan(v) for k, v in obj.items()}
    elif isinstance(obj, float) and math.isnan(obj):
        return None
    else:
        return obj


def calcular_indicadores_df(df, rsi_window=14, ema_fast=9, ema_slow=21, macd_fast=12, macd_slow=26, macd_signal=9):
    """
    Calcula indicadores técnicos base sobre un DataFrame con columna 'Close'.
    Agrega columnas: rsi, macd, macd_signal, macd_hist, ema_fast, ema_slow.
    Modifica el DataFrame in-place y lo retorna.
    """
    close = df["Close"]
    df["rsi"] = RSIIndicator(close=close, window=rsi_window).rsi()
    macd_obj = MACD(close=close, window_slow=macd_slow, window_fast=macd_fast, window_sign=macd_signal)
    df["macd"] = macd_obj.macd()
    df["macd_signal"] = macd_obj.macd_signal()
    df["macd_hist"] = macd_obj.macd_diff()
    df["ema_fast"] = EMAIndicator(close=close, window=ema_fast).ema_indicator()
    df["ema_slow"] = EMAIndicator(close=close, window=ema_slow).ema_indicator()
    df["ema100"] = EMAIndicator(close=close, window=100).ema_indicator()
    df["ema200"] = EMAIndicator(close=close, window=200).ema_indicator()
    return df


def calcular_atr(df, window=14):
    """Calcula ATR (Average True Range) sobre DataFrame con High/Low/Close."""
    high, low, close = df["High"], df["Low"], df["Close"]
    tr = pd.concat(
        [
            high - low,
            (high - close.shift(1)).abs(),
            (low - close.shift(1)).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.rolling(window).mean().iloc[-1]


# Función para calcular indicadores técnicos
def get_indicadores(symbol=None, datos=None):
    """
    Calcula indicadores técnicos para el símbolo. Devuelve un diccionario
    con los indicadores del último punto de cada serie,
    para temporalidad diaria, semanal y mensual.
    """
    temporalidades = {"diaria": "D", "semanal": "W", "mensual": "ME"}
    MaximoMInimos = {
        "diaria": ("13_semanas_max", "13_semanas_min"),
        "semanal": ("26_semanas_max", "26_semanas_min"),
        "mensual": ("52_semanas_max", "52_semanas_min"),
    }

    df = datos.copy().dropna()
    if not df.empty:

        value = {"datos_tecnicos": {}}
        highs_lows = get_highs_lows(symbol=symbol, df=df)

        for nombre_temp, freq in temporalidades.items():
            try:
                # Resamplear según la temporalidad
                df_resampled = (
                    df.resample(freq)
                    .agg(
                        {
                            "Open": "first",
                            "High": "max",
                            "Low": "min",
                            "Close": "last",
                            "Volume": "sum",
                        }
                    )
                    .dropna()
                )

                if df_resampled.empty:
                    continue

                calcular_indicadores_df(df_resampled)
                df_resampled["EMA009"] = df_resampled["ema_fast"]
                df_resampled["EMA021"] = df_resampled["ema_slow"]
                df_resampled["EMA020"] = EMAIndicator(close=df_resampled["Close"], window=20).ema_indicator()
                df_resampled["EMA050"] = EMAIndicator(close=df_resampled["Close"], window=50).ema_indicator()
                df_resampled["EMA100"] = EMAIndicator(close=df_resampled["Close"], window=100).ema_indicator()
                df_resampled["EMA200"] = EMAIndicator(close=df_resampled["Close"], window=200).ema_indicator()
                df_resampled["EMA055"] = EMAIndicator(close=df_resampled["Close"], window=55).ema_indicator()
                df_resampled["EMA144"] = EMAIndicator(close=df_resampled["Close"], window=144).ema_indicator()
                df_resampled["macd"] = MACD(close=df_resampled["Close"]).macd()

                # Calcular máximos y mínimos y retroceso fibonacci
                ndatos = numero_fib(n=df_resampled.shape[0])
                minimax = df_resampled[["High", "Low"]].tail(ndatos)
                xmax = minimax["High"].max()
                f_desde = minimax.loc[minimax["High"] == xmax].index[0]
                xmin = minimax["Low"].loc[f_desde.strftime("%Y-%m-%d") :].min()
                xmax = minimax["High"].max()

                ema09, ema21 = (
                    df_resampled["EMA009"].iloc[-1],
                    df_resampled["EMA021"].iloc[-1],
                )
                x_long, x_alcista, x_bajista, *_ = retrocesos_fib(
                    low=xmin,
                    high=xmax.max(),
                    ema09=ema09,
                    ema21=ema21,
                    datos=df_resampled,
                    desde=f_desde,
                )

                ultima = df_resampled.iloc[-1]

                atr = calcular_atr(df_resampled) if len(df_resampled) >= 14 else None
                atr_pct = float(round(atr / ultima["Close"], 6)) if atr and ultima["Close"] else None

                value["datos_tecnicos"][nombre_temp] = {
                    "rsi": float(round(ultima["rsi"], 7)),
                    "ema(20,50,100,200)": {
                        "EMA020": float(round(ultima["EMA020"], 7)),
                        "EMA050": float(round(ultima["EMA050"], 7)),
                        "EMA100": float(round(ultima["EMA100"], 7)),
                        "EMA200": float(round(ultima["EMA200"], 7)),
                    },
                    "ema(09,21,055,144)": {
                        "EMA009": float(round(ultima["EMA009"], 7)),
                        "EMA021": float(round(ultima["EMA021"], 7)),
                        "EMA055": float(round(ultima["EMA055"], 7)),
                        "EMA144": float(round(ultima["EMA144"], 7)),
                    },
                    "retroceso_fibonacci": {
                        "longico": x_long,
                        "tendencia alcista": x_alcista,
                        "tendencia_bajista": x_bajista,
                    },
                    "macd": float(round(ultima["macd"], 7)),
                    "atr": float(round(atr, 7)) if atr else None,
                    "atr_pct": atr_pct,
                    MaximoMInimos[nombre_temp][0]: highs_lows[MaximoMInimos[nombre_temp][0]],  # Maximo
                    MaximoMInimos[nombre_temp][1]: highs_lows[MaximoMInimos[nombre_temp][1]],  # Minimo
                    "precio_calculo": float(round(ultima["Close"], 7)),
                }
            except (EncodingWarning, Exception) as e:
                print(f"get_indicadores({symbol}, {nombre_temp}): {e}")
                continue

        return value["datos_tecnicos"]


# Calcula los máximos y mínimos de 52, 26 y 13 semanas para symbol
def get_highs_lows(symbol: str, df=None) -> dict:
    try:
        # Calcular los máximos y mínimos
        today = date.today()
        highs_lows = {}

        if df.empty:
            return highs_lows

        # Detectar si el índice tiene timezone (yfinance) o no (CNV/FCI)
        index_has_tz = df.index.tz is not None

        def make_timestamp(days_ago):
            """Crea timestamp compatible con el índice del DataFrame"""
            ts = pd.Timestamp(today - timedelta(days=days_ago))
            if index_has_tz:
                # Para datos con timezone (yfinance Stock/Crypto)
                ts = ts.tz_localize("UTC").tz_convert("America/New_York")
            return ts

        # 52 semanas (365 días)
        timestamp = make_timestamp(365)
        periodo_52_sem = df.loc[df.index >= timestamp]
        if not periodo_52_sem.empty:
            highs_lows["52_semanas_max"] = float(periodo_52_sem["High"].max())
            highs_lows["52_semanas_min"] = float(periodo_52_sem["Low"].min())

        # 26 semanas (182 días)
        timestamp = make_timestamp(182)
        periodo_26_sem = df.loc[df.index >= timestamp]
        if not periodo_26_sem.empty:
            highs_lows["26_semanas_max"] = float(periodo_26_sem["High"].max())
            highs_lows["26_semanas_min"] = float(periodo_26_sem["Low"].min())

        # 13 semanas (91 días)
        timestamp = make_timestamp(91)
        periodo_13_sem = df.loc[df.index >= timestamp]
        if not periodo_13_sem.empty:
            highs_lows["13_semanas_max"] = float(periodo_13_sem["High"].max())
            highs_lows["13_semanas_min"] = float(periodo_13_sem["Low"].min())

        return highs_lows

    except (EncodingWarning, Exception) as e:
        print(f"get_highs_lows({symbol}): {e}")


def style_app(main=None) -> object:
    """
    @param main:  windonw principal de la aplicación
    @return: configura colores y style de la aplicación
    """
    style = ttk.Style(main)
    style.theme_use("clam")  # 'clam' respeta fieldbackground en Treeview — el tema nativo de Windows lo ignora

    # TFrame
    style.configure("TFrame", font=("Courier", 8), foreground="white", background="black")
    style.map(
        "TFrame",
        background=[("selected", "lightblue")],  # Fondo de selección
        foreground=[("selected", "black")],
    )  # Texto de selección

    style.configure("B.TFrame", font=("Courier", 8), foreground="black", background="black")
    style.configure("C.TFrame", font=("Courier", 8), foreground="white", background="DarkCyan")
    style.configure("W.TFrame", font=("Courier", 8), foreground="black", background="white")
    style.configure("R.TFrame", font=("Courier", 8), background="red")

    # Button
    style.configure("TButton", background="gray30", foreground="white", font=("Courier", 8), padding=0)
    style.map(
        "TButton",
        background=[("disabled", "gray30"), ("active", "gray50")],
        foreground=[("disabled", "white")],
    )
    style.configure("W.TButton", foreground="white")
    style.configure("B.TButton", foreground="black")
    style.configure("C.TButton", background="DarkCyan", foreground="black")

    # Flat.TButton — botón unificado para popups/formularios (spec-style-guide.md)
    style.configure(
        "Flat.TButton",
        background="#444444",
        foreground="white",
        font=("Segoe UI", 8),
        relief="flat",
        padding=4,
    )
    style.map("Flat.TButton", background=[("active", "#606060"), ("disabled", "#2a2a2a")])

    # TNoteBook
    style.configure("TNotebook", background="DarkCyan", borderwidth=1)
    style.configure("TNotebook.Tab", background="DarkCyan", foreground="black")
    style.configure(
        "I.TNotebook.Tab",
        background="lightcoral",  # Color de fondo cuando NO está seleccionada
        foreground="white",  # Color del texto
    )

    style.configure("Custom.TNotebook.Tab", background="lightblue", font=("Arial", 10, "bold"))
    style.configure("IB_OFFLINE.TNotebook.Tab", background="darkorange", foreground="white")

    # TLabel
    style.configure("TLabel", font=("Courier", 8), foreground="white", background="black")
    style.configure("C.TLabel", font=("Courier", 8), foreground="white", background="DarkCyan")
    style.configure("Cb.TLabel", font=("Courier", 8), foreground="black", background="DarkCyan")
    style.configure("Cw.TLabel", font=("Courier", 8), foreground="white", background="black")
    style.configure("Sy.TLabel", font=("Courier", 8), foreground="black", background="Silver")
    style.configure("Br.TLabel", font=("Courier", 8), foreground="black", background="red3")
    style.configure("Bg.TLabel", font=("Courier", 8), foreground="black", background="green2")
    style.configure("Wr.TLabel", font=("Courier", 8), foreground="White", background="firebrick4")
    style.configure("Wg.TLabel", font=("Courier", 8), foreground="White", background="dark green")
    # (C.TScrollbar)
    style.configure(
        "C.TScrollbar",
        troughcolor="gray",
        background="DarkCyan",
        arrowcolor="black",
        relief="flat",
        gripcount=10,
    )

    # (Treeview)
    style.configure(
        "Treeview",
        background="Black",
        foreground="white",
        fieldbackground="black",
        font=("Courier", 8),
    )

    style.map(
        "Treeview",
        background=[("selected", "lightblue")],
        foreground=[("selected", "black")],
    )

    # Treeview.Heading
    style.configure("Treeview.Heading", background="gray30", foreground="white", font=("Courier", 8), relief="flat")
    style.map("Treeview.Heading", background=[("active", "gray40")])

    # B.Heading
    style.configure("B.Heading", font=("Arial", 10, "bold"), background="blue", foreground="white")

    # R.Heading
    style.configure("R.Heading", font=("Arial", 10, "bold"), background="red", foreground="white")
    # G.Heading
    style.configure("G.Heading", font=("Arial", 10, "bold"), background="green", foreground="white")

    # TCombobox
    style.configure(
        "TCombobox",
        fieldbackground="black",
        background="DarkCyan",
        foreground="white",
        selectbackground="DarkCyan",
        selectforeground="black",
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", "black")],
        background=[("readonly", "DarkCyan")],
        foreground=[("readonly", "white")],
        selectbackground=[("readonly", "DarkCyan")],
        selectforeground=[("readonly", "black")],
    )

    # TEntry
    style.configure("TEntry", fieldbackground="black", foreground="white", insertcolor="white")

    # (TRadiobutton)
    style.configure("C.TRadiobutton", background="DarkCyan", foreground="black", font=("Courier", 8))

    # (TCheckbutton)
    # style.configure("T.TCheckbutton", font=("Helvetica", 10), foreground="gray")
    style.configure("T.TCheckbutton", foreground="gray")
    style.map(
        "T.TCheckbutton",
        background=[("selected", "green"), ("!selected", "red")],
        foreground=[("selected", "white"), ("!selected", "white")],
    )
    style.configure(
        "TScrollbar",
        background="gray",
        troughcolor="black",
        arrowcolor="blue",
        gripcount=5,
        width=5,
    )

    return style


def ui_section_bar(parent, text, bg="#37474f", row=0, column=0, columnspan=2, font=("Segoe UI", 9, "bold"),
                    pady=(8, 4)):
    """
    Barra de sección de ancho completo — encabezado unificado de "sesión" dentro de un formulario/popup
    (spec-style-guide.md). Reutiliza el patrón ya validado en Editar Plan (Class_gestion.py::edit_plan).
    """
    tk.Button(
        parent,
        text=text,
        height=1,
        state="disabled",
        font=font,
        fg="white",
        disabledforeground="white",
        bg=bg,
        relief=tk.FLAT,
    ).grid(row=row, column=column, columnspan=columnspan, padx=2, pady=pady, sticky="ew")


PANEL_CAMPOS_MONETARIOS = (
    " Valor liq. :", " Debit      :", " UnProfit   :", " UnPyl      :", " Dividendos :", " Cash       :",
)


def mask_numero(numero, decimales=1, ancho=0, base=None):
    """Escala un importe a K/M/B/T para que entre en el ancho del panel sin perder el orden de magnitud.

    Es solo presentacion: quien la llama pinta el resultado, nunca lo guarda. Los importes del panel
    se releen como numero (`self.resumen` -> `float()` en Cash y Dividendos) y se suman entre filas,
    asi que enmascarar el dato en vez del texto rompe esas cuentas.

    `base` da los decimales del tramo < 1.000; sin `base` se devuelve `str(numero)`, que es el
    comportamiento del que depende el Screener. Un valor no numerico vuelve intacto — el header
    mezcla importes con texto (`Conexion`, `%Mrg/Risk`).
    """
    try:
        n = float(numero)
    except (TypeError, ValueError):
        return numero

    if abs(n) >= 1_000_000_000_000:
        texto = f"{n / 1_000_000_000_000:.{decimales}f}T"
    elif abs(n) >= 1_000_000_000:
        texto = f"{n / 1_000_000_000:.{decimales}f}B"
    elif abs(n) >= 1_000_000:
        texto = f"{n / 1_000_000:.{decimales}f}M"
    elif abs(n) >= 1_000:
        texto = f"{n / 1_000:.{decimales}f}K"
    else:
        texto = f"{n:.{base}f}" if base is not None else str(numero)

    return "{:>{}s}".format(texto, ancho) if ancho else texto


def spaces(s):
    blancos = " " * s
    return blancos


# Crear una lista de fechas mensuales (al inicio de cada mes)
def meses_list(mask="B", orden="asc", mes="anterior"):
    try:
        f_desde = datetime.now()

        # calcula ultimo dia del mes anterior
        if mes == "anterior":
            dia = f_desde.day
            f_desde = f_desde - timedelta(days=dia)
            f_hasta = f_desde + timedelta(days=360)

        # calcula 1er dia del mes actual
        elif mes != "anterior":
            dia = f_desde.day - 1
            f_hasta = f_desde - timedelta(days=dia)
            f_desde = f_hasta - timedelta(days=360)

        temp = pd.date_range(start=f_desde, end=f_hasta, freq="MS")
        meses = temp.sort_values(ascending=True if orden == "asc" else False)
        l_meses = [Date.strftime(mask) for Date in meses]

        return l_meses
    except Exception as error:
        print("[meses_list()]: {}".format(error))


# Elimina archivos
def delete_file(ruta=None, patron=None, display=True):
    """Elimina varios archivos que coincidan con un patrón en un directorio."""

    s_archivo = None
    ruta_directorio = Path(ruta)

    # Elimina patron del directorio
    if patron is not None:
        for s_archivo in ruta_directorio.glob(patron):
            try:
                s_archivo.unlink()
            except Exception as e:
                if display:
                    print(f"delete_file(): {e}")

    else:
        try:
            s_archivo = Path(ruta)
            s_archivo.unlink()
        except Exception as e:
            if display:
                print(f"delete_file(): {e}")


# establece cache -- para yfinance
def define_FileCache(name=None):
    tmp_dir = os.environ.get("APPOO_TMP") or os.path.join(os.getcwd(), "tmp")
    os.makedirs(tmp_dir, exist_ok=True)
    if name is not None:
        cache = os.path.join(tmp_dir, name)
    else:
        temp = datetime.now().strftime("%Y%m%d_%H%M%S")
        cache = os.path.join(tmp_dir, f"cache_{temp}")
    return cache


def read_json_tmp(name: str) -> dict:
    """Lee un JSON del directorio tmp. Retorna {} si no existe o hay error."""
    try:
        with open(define_FileCache(name), "r") as f:
            return json.load(f)
    except Exception:
        return {}


def write_json_tmp(name: str, data: dict) -> None:
    """Escribe un dict como JSON en el directorio tmp (escritura atómica vía .tmp + replace)."""
    target = define_FileCache(name)
    tmp_path = target + ".tmp"
    try:
        with open(tmp_path, "w") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp_path, target)
    except Exception as e:
        logging.getLogger(__name__).error(f"write_json_tmp({name}): {e}")
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass


def load_vehiculo_params(vehiculo: str, cache: dict, plan_inversion) -> dict:
    """Carga el JSON de parameters de la sesión de un vehículo, con caché de PARAMS_TTL segundos."""
    ts, params = cache.get(vehiculo, (0.0, None))
    if time.time() - ts < PARAMS_TTL:
        return params

    sesion = plan_inversion.get_sesion_by_vehiculo(vehiculo)
    params_raw = sesion.get("parameters") if sesion else None
    if not params_raw:
        params = None
    else:
        params = json.loads(params_raw.decode("utf-8") if isinstance(params_raw, bytes) else params_raw)
    cache[vehiculo] = (time.time(), params)
    return params


_OBSIDIAN_DOCS_MAP = {
    "DataHub": "20-Proyecto/ref-datahub",
    "Cache": "20-Proyecto/ref-cache",
    "BuySell": "20-Proyecto/ref-oportunidades",
    "Rebalanceo": "20-Proyecto/design-rebalanceo",
    "Screener": "20-Proyecto/spec-consenso",
}


def documentar_estructura(nombre_estructura: str, parent=None, colors: dict = None) -> None:
    vault = os.environ.get("APPOO_OBSIDIAN_VAULT", "")
    if not vault:
        return
    file_path = _OBSIDIAN_DOCS_MAP.get(nombre_estructura, "00-Home")
    url = f"obsidian://open?vault={vault}&file={file_path.replace('/', '%2F')}"
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", f'Start-Process "{url}"'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except Exception:
        pass


if __name__ == "__main__":
    print("rutinas-----")
    print(is_magnitud(1000))
