import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from Modulos_python import ET, logging, re, requests, time, date, timedelta
from Mysql_13F import Fondos13F

_logger = logging.getLogger("InstitucionalScore")
_EDGAR_HEADERS = {"User-Agent": "InversionesWildaga Research Bot (gutierrez.madrid.wilmer@example.com)"}
SEC_HEADERS = {"User-Agent": "AppOO research@appoo.com"}
_EDGAR_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
_EDGAR_ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_no_dashes}/{filename}"
_OPENFIGI_URL = "https://api.openfigi.com/v3/mapping"
_13F_SAVE_DIR = os.path.join(
    os.environ.get("APPOO_TMP") or os.path.join(os.getcwd(), "tmp"),
    "EDGAR",
    "13F",
)
_13F_NS = {"tf": "http://www.sec.gov/edgar/document/thirteenf/informationtable"}
_13F_VALOR_EN_DOLARES_DESDE = "2023-01-03"  # la SEC pide value en dólares desde este filing; antes, en miles
_FILING_REFRESH_DAYS = 80  # umbral para re-chequear EDGAR (< 1 trimestre)
_SUFIJOS_EMISOR = (
    "INCORPORATED", "INC", "CORPORATION", "CORP", "COMPANY", "CO", "LIMITED", "LTD", "PLC", "LLC", "LP",
    "TRUST", "REIT", "GROUP", "HOLDINGS", "HOLDING", "SA", "NV", "AG", "THE", "COM", "ORD", "NEW", "USD",
)


def _sec_get(url: str, timeout: int = 20) -> requests.Response | None:
    """GET al SEC con retry x3 y backoff en 503/timeout."""
    for attempt in range(3):
        if attempt > 0:
            time.sleep(5 * attempt)
        try:
            r = requests.get(url, headers=_EDGAR_HEADERS, timeout=timeout)
            if r.status_code == 503:
                continue
            r.raise_for_status()
            return r
        except requests.exceptions.Timeout:
            continue
        except Exception:
            return None
    return None


def sec_tickers():
    """{ticker: (cik, exchange)} del padrón de la SEC; {} si no se pudo bajar. Lo usan sync_market y cleanup_market
    (Class_Screener) y el sec_form de sync_edgar_funds; vive acá para que el pipeline no importe la pantalla."""
    try:
        resp = requests.get(
            "https://www.sec.gov/files/company_tickers_exchange.json", headers=SEC_HEADERS, timeout=30
        )
        resp.raise_for_status()
        data = resp.json()
        i_tk, i_cik, i_ex = (data["fields"].index(c) for c in ("ticker", "cik", "exchange"))
        return {f[i_tk]: (f[i_cik], f[i_ex]) for f in data["data"]}
    except Exception as e:
        _logger.warning(f"sec_tickers: {e}")
        return {}


def _get_latest_13f_accession(cik: str) -> tuple | None:
    """Retorna (accession, filing_date) del último 13F-HR para el CIK dado."""
    r = _sec_get(_EDGAR_SUBMISSIONS_URL.format(cik=int(cik)))
    if not r:
        return None
    try:
        filings = r.json().get("filings", {}).get("recent", {})
        for form, acc, filing_date in zip(
            filings.get("form", []), filings.get("accessionNumber", []), filings.get("filingDate", [])
        ):
            if form == "13F-HR":
                return acc, filing_date
    except Exception as e:
        _logger.warning(f"_get_latest_13f_accession [{cik}]: {e}")
    return None


def _find_holdings_xml(cik: str, accession: str) -> str | None:
    """Busca el archivo XML de holdings (INFORMATION TABLE) en el índice del filing 13F-HR."""
    url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/index.json"
    r = _sec_get(url)
    if not r:
        _logger.warning(f"_find_holdings_xml [{cik}/{accession}]: sin respuesta")
        return None
    try:
        items = r.json().get("directory", {}).get("item", [])
        for item in items:
            if item.get("type", "").upper() == "INFORMATION TABLE":
                return item.get("name")
        for item in items:
            name = item.get("name", "")
            if name.lower().endswith(".xml") and "primary" not in name.lower():
                return name
    except Exception as e:
        _logger.warning(f"_find_holdings_xml [{cik}/{accession}]: {e}")
    return None


def sync_fund_filings(account: str = None, progress_cb=None) -> dict:
    """Descarga el último 13F-HR XML para fondos con CIK en tabla funds.

    Lógica de skip (refresh trimestral por filing_date):
    - Sin filing previo en BD       → descarga siempre.
    - filing_date < 80 días         → skip sin llamar a EDGAR (filing fresco).
    - filing_date ≥ 80 días         → consulta EDGAR; descarga solo si la accession cambió.
    Guarda en tabla fund_filings (persistente) en vez de JSON temporal.

    account: si se pasa, filtra solo fondos con holdings en símbolos de esa cuenta (~7.7K vs 98K).
    """
    fondos = Fondos13F()
    funds = fondos.load_all_funds_with_cik(account=account)
    os.makedirs(_13F_SAVE_DIR, exist_ok=True)
    cik_meta = fondos.load_fund_filings_cik_meta()
    total = len(funds)
    downloaded, skipped, failed = 0, 0, 0
    hoy = date.today()
    umbral = timedelta(days=_FILING_REFRESH_DAYS)
    pending_save = []  # acumula registros para bulk save cada 100 descargas

    for i, (fund_name, cik) in enumerate(funds, 1):
        if i % 100 == 0 or i == total:
            _logger.warning(
                f"sync_fund_filings: [{i}/{total}] descargados={downloaded} " f"skipped={skipped} fallidos={failed}"
            )
            if progress_cb:
                progress_cb(i, total)

        stored = cik_meta.get(cik)

        if stored:
            try:
                filing_date_stored = date.fromisoformat(stored["filing_date"])
            except (ValueError, TypeError):
                filing_date_stored = None

            if filing_date_stored and (hoy - filing_date_stored) < umbral:
                skipped += 1
                continue  # filing fresco — no hace falta consultar EDGAR

        # Sin filing previo o vencido — consultar EDGAR
        time.sleep(0.5)
        result = _get_latest_13f_accession(cik)
        if not result:
            failed += 1
            continue

        accession, filing_date = result
        accession_no_dashes = accession.replace("-", "")

        # Si la accession coincide con la almacenada — ya tenemos el más reciente
        if stored and stored.get("accession") == accession_no_dashes:
            skipped += 1
            continue

        xml_file = _find_holdings_xml(cik, accession)
        if not xml_file:
            skipped += 1
            continue

        filename = f"{cik}_{accession_no_dashes}_{xml_file}"
        local_path = os.path.join(_13F_SAVE_DIR, filename)

        if not os.path.exists(local_path):
            url = _EDGAR_ARCHIVES_URL.format(
                cik=int(cik),
                acc_no_dashes=accession_no_dashes,
                filename=xml_file,
            )
            r = _sec_get(url, timeout=30)
            if not r:
                _logger.warning(f"sync_fund_filings [{fund_name}]: sin respuesta al descargar XML")
                failed += 1
                continue
            try:
                with open(local_path, "wb") as f:
                    f.write(r.content)
                time.sleep(0.5)
            except Exception as e:
                _logger.warning(f"sync_fund_filings [{fund_name}]: {e}")
                failed += 1
                continue

        # Registrar en BD (XML descargado o ya existía en disco con accession nueva)
        pending_save.append((filename, cik, fund_name, filing_date, accession_no_dashes))
        downloaded += 1
        if len(pending_save) >= 100:
            fondos.bulk_save_fund_filings(pending_save)
            pending_save.clear()

    if pending_save:
        fondos.bulk_save_fund_filings(pending_save)

    return {"funds": total, "downloaded": downloaded, "skipped": skipped, "failed": failed}


def resolve_cusips_openfigi(cusips: list) -> dict:
    """Resuelve lista de CUSIPs a {cusip: ticker} via OpenFIGI batch API.
    Free tier: máx 10 items/request, 25 requests/min → 2.5s entre requests."""
    result = {}
    total = len(cusips)
    batch_size = 10
    for i in range(0, total, batch_size):
        batch = cusips[i : i + batch_size]
        if i % 500 == 0 or i + batch_size >= total:
            _logger.warning(f"  OpenFIGI: [{i}/{total}] resueltos={len(result)}")
        payload = [{"idType": "ID_CUSIP", "idValue": c, "exchCode": "US"} for c in batch]
        try:
            r = requests.post(_OPENFIGI_URL, json=payload, headers={"Content-Type": "application/json"}, timeout=30)
            if r.status_code == 429:
                time.sleep(60)
                r = requests.post(_OPENFIGI_URL, json=payload, headers={"Content-Type": "application/json"}, timeout=30)
            r.raise_for_status()
            for cusip, item in zip(batch, r.json()):
                data = item.get("data", [])
                if data:
                    ticker = data[0].get("ticker")
                    if ticker:
                        result[cusip] = ticker
        except Exception as e:
            _logger.warning(f"resolve_cusips_openfigi batch {i}: {e}")
        time.sleep(2.5)
    return result


def normaliza_emisor(nombre: str) -> str:
    """Normaliza el nombre de un emisor para comparar informe 13F contra market.shortName."""
    limpio = re.sub(r"[^A-Z0-9 ]", " ", (nombre or "").upper())
    partes = [p for p in limpio.split() if p]
    while partes and partes[-1] in _SUFIJOS_EMISOR:
        partes.pop()
    return " ".join(partes)


def aprende_cusips_desde_emisores(account: str, emisores: dict, cusip_map: dict, escribir: bool = True) -> dict:
    """Aprende el cusip de los simbolos que no lo tienen, cruzando el nombre del emisor
    que reportan los informes 13F contra market.shortName.

    emisores: {cusip: nombre} de los cusip que cusip_map no reconoce.
    Descarta por ambiguedad (un nombre que apunta a varios simbolos, o un cusip ya
    asignado a otro simbolo) y confirma contra OpenFIGI los cusip de EE.UU. Los CINS
    extranjeros — primer caracter alfabetico — OpenFIGI no los indexa, asi que se
    aceptan con las reglas de ambiguedad.
    Retorna {symbol: cusip} de lo efectivamente escrito en market."""
    fondos = Fondos13F()
    por_nombre = {}
    for nombre, symbols in fondos.get_name_map(account).items():
        por_nombre.setdefault(normaliza_emisor(nombre), []).extend(symbols)

    candidatos = {}
    for cusip, nombre in emisores.items():
        if cusip in cusip_map:
            continue
        symbols = por_nombre.get(normaliza_emisor(nombre)) or []
        if len(symbols) != 1:
            continue
        candidatos.setdefault(symbols[0], set()).add(cusip)

    a_confirmar = [c for cusips in candidatos.values() for c in cusips if c[:1].isdigit()]
    tickers = resolve_cusips_openfigi(a_confirmar) if a_confirmar else {}

    escritos = {}
    for symbol, cusips in candidatos.items():
        confirmados = [c for c in cusips if (tickers.get(c) or "").upper() == symbol.upper()]
        elegidos = confirmados or [c for c in cusips if not c[:1].isdigit()]
        if len(elegidos) != 1:
            continue
        if escribir:
            fondos.update_market_cusip(symbol, account, elegidos[0])
        escritos[symbol] = elegidos[0]
    _logger.warning(
        f"aprende_cusips_desde_emisores: {len(emisores)} emisores sin cusip, "
        f"{len(candidatos)} simbolos candidatos, {len(escritos)} escritos"
    )
    return escritos


def parse_13f_xml(filepath: str, filing_date) -> list:
    """Parsea un XML 13F-HR y retorna lista de {cusip, name, shares, value, option_type}.
    value en USD: un filing anterior a _13F_VALOR_EN_DOLARES_DESDE lo trae en miles.
    option_type: None=acciones directas, 'CALL'/'PUT'=opciones sobre acciones.
    Una posicion por cusip y option_type: el fondo que reparte la tenencia en varias infoTable (un renglon por
    gestor o por discrecion de voto) la informa sumada. Hasta el 2026-12-22 quedaba solo el ultimo renglon:
    BlackRock declaraba 24,8 M de acciones de CIG en 7 renglones y se guardaban 201."""
    acumulado = {}
    escala = 1000 if str(filing_date) < _13F_VALOR_EN_DOLARES_DESDE else 1
    try:
        tree = ET.parse(filepath)
        root = tree.getroot()
        for info in root.findall("tf:infoTable", _13F_NS):
            cusip = (info.findtext("tf:cusip", namespaces=_13F_NS) or "").strip()
            name = (info.findtext("tf:nameOfIssuer", namespaces=_13F_NS) or "").strip()
            shares_elem = info.find("tf:shrsOrPrnAmt/tf:sshPrnamt", _13F_NS)
            shares = int(shares_elem.text) if shares_elem is not None and shares_elem.text else None
            value_text = info.findtext("tf:value", namespaces=_13F_NS)
            value = int(value_text) * escala if value_text else None
            put_call = (info.findtext("tf:putCall", namespaces=_13F_NS) or "").strip().upper()
            option_type = put_call if put_call in ("CALL", "PUT") else None
            if cusip and shares:
                pos = acumulado.setdefault(
                    (cusip, option_type),
                    {"cusip": cusip, "name": name, "shares": 0, "value": None, "option_type": option_type},
                )
                pos["shares"] += shares
                if value is not None:
                    pos["value"] = (pos["value"] or 0) + value
    except Exception as e:
        _logger.warning(f"parse_13f_xml [{filepath}]: {e}")
    return list(acumulado.values())


def registros_historia_13f(objetivo: dict) -> list:
    """Arma las filas de fund_holdings de los cusip de `objetivo` ({cusip: symbol}) desde los 13F ya cargados.

    Un cusip que se aprende tarde no tiene historia: el pipeline descarto sus posiciones mientras no lo reconocia,
    y esos filings ya estan con processed=1. Sin historia, cada fondo que lo tiene se lee como NUEVO (RIO, el
    2026-12-22, marcaba 89% de compras). Recorre los XML en disco del mas viejo al mas nuevo con su propio estado
    previo: el de load_fund_holdings_prev ya trae el ultimo filing y convertiria todo en HOLD.
    Lee unos 30.000 XML, cerca de 20 minutos. No escribe: el upsert lo hace quien lo llama."""
    fondos = Fondos13F()
    fund_ids, prev, records = {}, {}, []
    for entry in fondos.load_fund_filings_all(processed=1):
        filepath = os.path.join(_13F_SAVE_DIR, entry["filename"])
        if not os.path.exists(filepath):
            continue
        cik = entry["cik"]
        if cik not in fund_ids:
            fund_ids[cik] = fondos.get_fund_id_by_cik(cik)
        fund_id = fund_ids[cik]
        if not fund_id:
            continue
        for pos in parse_13f_xml(filepath, entry["filing_date"]):
            symbol = objetivo.get(pos["cusip"])
            if not symbol:
                continue
            opt = pos.get("option_type") or "STK"
            clave = (fund_id, pos["cusip"], opt)
            shares_prev = prev.get(clave)
            operation, shares_delta, pct_change = _movimiento_13f(pos["shares"], shares_prev)
            prev[clave] = pos["shares"]
            records.append(
                (
                    fund_id,
                    symbol,
                    pos["shares"],
                    shares_prev,
                    shares_delta,
                    pct_change,
                    operation,
                    entry["filing_date"],
                    pos["value"],
                    pos["cusip"],
                    opt,
                )
            )
    return records


def sync_13f_holdings(account: str) -> dict:
    """Parsea XMLs 13F no procesados y pobla fund_holdings.
    Usa tabla fund_filings (processed=0) en vez de JSON temporal."""
    fondos = Fondos13F()
    unprocessed = fondos.load_unprocessed_filings()
    cusip_map = fondos.get_cusip_map(account)

    _logger.warning(f"sync_13f_holdings: {len(unprocessed)} XMLs pendientes")

    # Paso 1: recolectar posiciones de los XMLs no procesados
    all_positions = {}
    no_cargables = []
    for entry in unprocessed:
        xml_file = entry["filename"]
        cik = entry["cik"]
        fund_id = fondos.get_fund_id_by_cik(cik)
        if not fund_id:
            no_cargables.append((xml_file, "fondo no registrado"))
            continue
        filepath = os.path.join(_13F_SAVE_DIR, xml_file)
        if not os.path.exists(filepath):
            no_cargables.append((xml_file, "XML ausente en disco"))
            continue
        positions = parse_13f_xml(filepath, entry["filing_date"])
        all_positions[xml_file] = (fund_id, entry["filing_date"], positions)

    # Paso 1b: aprender el cusip de los emisores que el mapa no reconoce — sin esto el
    # paso 2 los descarta y el simbolo nunca llega a tener datos institucionales
    emisores = {}
    for _fid, _fecha, positions in all_positions.values():
        for pos in positions:
            if pos["cusip"] not in cusip_map and pos.get("name"):
                emisores.setdefault(pos["cusip"], pos["name"])
    aprendidos = aprende_cusips_desde_emisores(account, emisores, cusip_map) if emisores else {}
    cusip_map.update({c: s for s, c in aprendidos.items()})

    # Paso 1c: historia de los cusip recien aprendidos, antes del paso 2 para que su estado previo la incluya.
    # Hasta el 2026-12-22 se cargaba a mano con AppTest/run_carga_13f_cusips_nuevos.py
    historia = registros_historia_13f({c: s for s, c in aprendidos.items()}) if aprendidos else []
    if historia:
        fondos.bulk_upsert_fund_holdings(historia)
        _logger.warning(f"sync_13f_holdings: historia de {len(aprendidos)} cusip aprendidos, {len(historia)} filas")

    # Paso 2: bulk upsert fund_holdings
    _logger.warning("sync_13f_holdings: cargando estado previo de fund_holdings...")
    prev_map = fondos.load_fund_holdings_prev()

    records = []
    inserted_holdings = 0
    inserted_options = 0
    for xml_file, (fund_id, filing_date, positions) in all_positions.items():
        for pos in positions:
            symbol = cusip_map.get(pos["cusip"])
            if not symbol:
                continue
            opt = pos.get("option_type") or "STK"
            shares = pos["shares"]
            prev_key = (fund_id, pos["cusip"], opt)
            shares_prev = prev_map.get(prev_key)
            operation, shares_delta, pct_change = _movimiento_13f(shares, shares_prev)

            # Actualizar prev_map en memoria para que el siguiente filing del mismo fondo
            # compare contra este (permite BUY/SELL/HOLD entre trimestres consecutivos)
            prev_map[prev_key] = shares

            records.append(
                (
                    fund_id,
                    symbol,
                    shares,
                    shares_prev,
                    shares_delta,
                    pct_change,
                    operation,
                    filing_date,
                    pos["value"],
                    pos["cusip"],
                    opt,
                )
            )
            if opt != "STK":
                inserted_options += 1
            else:
                inserted_holdings += 1

    _logger.warning(
        f"sync_13f_holdings: bulk insert {len(records)} registros "
        f"({inserted_holdings} directos, {inserted_options} opciones)..."
    )
    fondos.bulk_upsert_fund_holdings(records)

    # Marcar como procesados en BD
    fondos.mark_filings_processed(list(all_positions.keys()))

    # Un filing que no se puede cargar queda fuera de la cola con processed=2. Sin esto se
    # recorre en cada corrida sin avanzar nunca: la unica condicion que lo cargaria es tener
    # el XML, y si el archivo no esta no vuelve solo (sync_fund_filings solo reintenta la
    # accession mas reciente del fondo). Medido 2026-11-06: 4152 filings atascados asi.
    if no_cargables:
        fondos.mark_filings_processed([f for f, _m in no_cargables], estado=2)
        motivos = {}
        for _f, motivo in no_cargables:
            motivos[motivo] = motivos.get(motivo, 0) + 1
        _logger.warning(f"sync_13f_holdings: {len(no_cargables)} filings no cargables {motivos}")

    return {
        "xml_files": len(unprocessed),
        "inserted_holdings": inserted_holdings,
        "inserted_options": inserted_options,
        "historia": len(historia),
    }


def _movimiento_13f(shares: int, shares_prev: int | None) -> tuple:
    """(operation, shares_delta, pct_change) de una posicion contra la del filing anterior del mismo fondo."""
    if shares_prev is None:
        return "NEW", None, None
    if shares == shares_prev:
        return "HOLD", 0, 0.0
    shares_delta = shares - shares_prev
    pct_change = round(shares_delta / shares_prev, 4) if shares_prev > 0 else None
    return ("BUY" if shares > shares_prev else "SELL"), shares_delta, pct_change


_MOVIMIENTOS_13F = ("Entran", "Suben", "Mantienen", "Bajan", "Salen", "Sin 13F ant", "Sin 13F")


def historia_13f(filas: list, presencia: list) -> list:
    """Una fila por trimestre del 13F de un símbolo, con la regla de hoy y con la corregida. No escribe nada.

    `filas` y `presencia` son las de `Fondos13F.load_historia_13f`. El trimestre es el de `report_date`, que es
    la fecha de presentación: lo informado es la tenencia del trimestre anterior. Cada fondo entra con su última
    fila del trimestre y se compara contra su última fila del trimestre calendario anterior.

    - Lo tiene en los dos: Suben, Bajan o Mantienen, por acciones.
    - Lo tiene ahora y no antes: Entran si el fondo presentó un 13F el trimestre anterior; si no, Sin 13F ant.
    - Lo tenía y ya no: Salen si el fondo presentó un 13F este trimestre; si no, Sin 13F.

    La regla de hoy es la `operation` guardada: (NEW + BUY) / filas y SELL / filas. La corregida es
    (Entran + Suben) / base y (Bajan + Salen) / base, con base = Entran + Suben + Mantienen + Bajan + Salen: los
    dos Sin 13F quedan afuera porque no hay contra qué comparar. Devuelve el trimestre más nuevo primero."""
    def _trimestre(fecha):
        return fecha.year, (fecha.month - 1) // 3 + 1

    def _anterior(q):
        return (q[0], q[1] - 1) if q[1] > 1 else (q[0] - 1, 4)

    def _ratio(parte, total):
        return parte / total if total else None

    tenencia = {}
    for fund_id, fecha, shares, operation in filas:
        q = _trimestre(fecha)
        vigente = tenencia.setdefault(q, {}).get(fund_id)
        if vigente is None or fecha > vigente[0]:
            tenencia[q][fund_id] = (fecha, shares or 0, operation)
    cargado = {}
    for fund_id, fecha in presencia:
        cargado.setdefault(fund_id, set()).add(_trimestre(fecha))

    resultado = []
    for q in sorted(tenencia, reverse=True):
        previo = _anterior(q)
        ahora, antes = tenencia[q], tenencia.get(previo, {})
        conteo = dict.fromkeys(_MOVIMIENTOS_13F, 0)
        detalle = []
        for fund_id, (_fecha, shares, _op) in ahora.items():
            previas = antes[fund_id][1] if fund_id in antes else None
            if previas is not None:
                mov = "Suben" if shares > previas else "Bajan" if shares < previas else "Mantienen"
                delta = shares - previas
            elif previo in cargado.get(fund_id, ()):
                mov, delta = "Entran", shares
            else:
                mov, delta = "Sin 13F ant", None
            conteo[mov] += 1
            detalle.append({"fund_id": fund_id, "movimiento": mov, "antes": previas, "ahora": shares, "delta": delta})
        for fund_id, (_fecha, previas, _op) in antes.items():
            if fund_id in ahora:
                continue
            if q in cargado.get(fund_id, ()):
                mov, shares, delta = "Salen", 0, -previas
            else:
                mov, shares, delta = "Sin 13F", None, None
            conteo[mov] += 1
            detalle.append({"fund_id": fund_id, "movimiento": mov, "antes": previas, "ahora": shares, "delta": delta})
        detalle = [d for d in detalle if d["movimiento"] != "Mantienen"]
        detalle.sort(key=lambda d: -abs(d["delta"] if d["delta"] is not None else (d["ahora"] or d["antes"] or 0)))

        operaciones = [op for _f, _s, op in ahora.values()]
        base = sum(conteo[m] for m in ("Entran", "Suben", "Mantienen", "Bajan", "Salen"))
        acciones = sum(s for _f, s, _op in ahora.values())
        resultado.append({
            "trimestre": f"{q[0]}-T{q[1]}",
            "fondos": len(ahora),
            "acciones": acciones,
            "delta_acciones": acciones - sum(s for _f, s, _op in antes.values()) if antes else None,
            **conteo,
            "buy_hoy": _ratio(sum(op in ("NEW", "BUY") for op in operaciones), len(operaciones)),
            "sell_hoy": _ratio(sum(op == "SELL" for op in operaciones), len(operaciones)),
            "buy_corr": _ratio(conteo["Entran"] + conteo["Suben"], base),
            "sell_corr": _ratio(conteo["Bajan"] + conteo["Salen"], base),
            "detalle": detalle,
        })
    return resultado
