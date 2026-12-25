"""Prueba de concepto: valoración propia desde los estados contables de la SEC, con historia de N ejercicios.

Por cada acción de la cartera de Stock:
  1. ticker → CIK con el padrón de la SEC (_sec_tickers, el mismo de sync_market)
  2. submissions → los últimos N anuales presentados (10-K, 20-F, 40-F), uno por ejercicio
  3. companyfacts → los campos de cada ejercicio. Cada campo tiene alternativas de etiquetas en orden de preferencia;
     vale el número tal como salió en el anual de ese ejercicio (lo que se sabía ese día), no el reexpresado después
  4. anual que la API no trae, empresa con etiquetas propias mapeadas (propios) o carátula sin total → el XBRL de ese
     filing. Quien tiene más de una clase de acciones las declara en la carátula solo por clase, y la API no trae los
     hechos con dimensiones: "etiqueta#clases" es su suma (SMR, LUNR). "etiqueta#Eje" es lo mismo sobre otro eje, para
     el dato que se declara solo por instrumento (las notas de PFLT, en CreditFacilityAxis)
  5. flujo de inversión que el capex no explica → bandera "hueco": hay que mapear las etiquetas propias de la
     empresa. El hueco nunca se rellena con un supuesto
  6. ratios al cierre de cada ejercicio (fin), con el precio y el tipo de cambio de ese día, como los publica
     TradingView. La capitalización de ese día es el precio de Yahoo por las acciones de la SEC del período. En quien
     presenta 20-F o 40-F se llevan a los títulos que cotizan con el cociente de hoy: capitalización / precio de una
     sola consulta a Yahoo, sobre las acciones de la SEC más recientes. Así no depende de la relación ADR/acción, que
     Yahoo no informa. Quien presenta 10-K no tiene ADR y no lleva cociente: Yahoo cuenta solo la clase que cotiza
     (SMR, LUNR) y llegó a usar acciones viejas (T, SWK, PSEC, UUUU, DLR: entre 4% y 9%). El precio de Yahoo viene
     ajustado por los splits; el ajuste se deshace salvo en un cambio de la relación ADR/acción

Un campo sin dato queda vacío y el ratio que lo usa no se calcula. Capex: en US-GAAP solo PP&E (las licencias de
espectro de un telco no entran, como en Yahoo); en IFRS PP&E + intangibles, donde viven el software y la
infraestructura de una concesión. Deuda: financiera, sin el arrendamiento operativo (Yahoo lo suma); el financiero
entra solo si la empresa lo declara junto con la deuda. Quien no declara un total la tiene sumada por instrumento
(bandera "deuda_suma"): le falta la deuda que la empresa informa solo con dimensiones, por contraparte o por
instrumento. Con el balance leído y ningún saldo con nombre de deuda, ni en companyfacts ni en el XBRL del anual con
sus dimensiones, la deuda es 0 con la bandera "sin_deuda". Si hay alguno y el mapeo no lo lee, o lo lee en 0, queda
NULL con "deuda_sin_leer"; NULL sin bandera es que no se leyó el balance. Un saldo propio con nombre de deuda que
no lo es (los warrants de NNDM) se declara en no_es_deuda de sus propios y no cuenta. El NII se lee solo en una BDC
(sic vacío en submissions y 10-K): los aseguradores usan la misma etiqueta para su resultado de inversiones.

Auditoría (capa 1): cada corrida marca en banderas lo que hay que mirar, y el resumen lo lista con los valores.
"ruta:campo" es que otra alternativa del campo lee bastante más que la elegida: al total le falta algo, o la otra
ruta suma de más. "salto:campo" es un ejercicio que se aleja de sus dos vecinos en la serie del símbolo.
"nosuma:deuda" es que las líneas con nombre de deuda del balance del anual (su linkbase de cálculo) suman bastante más
que la deuda leída: al mapeo le falta una línea. Lo revisado y correcto va en revisados y no se vuelve a marcar.

Las etiquetas de cada campo (comunes), las de cada empresa (propios) y las marcas revisadas (revisados) están en
AppTest/etiquetas_valoracion_sec.json, con el motivo de cada una: un caso nuevo se arregla ahí, sin tocar el programa.

12 meses: en quien presenta 10-Q, una fila más con los 12 meses que cierran en el último 10-Q. Es el último anual, más
lo acumulado del ejercicio en el 10-Q, menos lo mismo del año anterior, que el 10-Q trae como comparativo; los saldos
son los del balance del 10-Q. Quien presenta 20-F o 40-F no publica trimestres en XBRL y se queda con el anual.

La fila "hoy" son los 12 meses, o el último anual si no los hay, a la capitalización de hoy, y es la que se compara con
market (Yahoo), que usa 12 meses móviles: contra un anual la diferencia es esperable. En quien presenta 10-K esa
capitalización es el último cierre por las acciones de la SEC de esa fila; en quien presenta 20-F o 40-F, la de Yahoo.

Salida: tmp/poc_valoracion_sec.csv (una fila por símbolo y período, más la de hoy) y el resumen en pantalla. Lo
bajado de la SEC queda en tmp/sec_cache: companyfacts y submissions se reusan 7 días; el XBRL de un filing no cambia
nunca.

--guardar escribe los anuales y los 12 meses en valoracion_sec, un upsert por símbolo y período (fin): los importes en
la moneda de los estados, con los dos tipos de cambio que usó el cálculo (fx_prom y fx_fin). La fila de 12 meses va con
form 10-Q y el accn de ese 10-Q; se calcula solo la del último 10-Q y la anterior queda en la tabla. Sin --guardar no
escribe en la BD. La fila "hoy" no se guarda: cambia con el precio cada día. Una fila sin moneda tampoco: ningún importe
se podría leer.

--resultados imprime el estado de resultados con las líneas y el orden de TradingView, para compararlo renglón por
renglón. Una línea que la empresa no declara y que sale de restar otras va con "*"; TradingView arma algunas que la
SEC no trae (costo de ventas de quien presenta sus costos por función, como AT&T) y ahí la diferencia es esperable.
Va en la moneda de cotización (USD), al tipo de cambio promedio de cada ejercicio: un resultado se devenga en todo el
año. Sin tasa, la línea queda vacía.

    ..\\.venv\\Scripts\\python.exe AppTest\\poc_valoracion_sec.py [--anios 10] [--symbols CIG T] [--resultados]
                                                                [--guardar] [--refrescar]
"""

import argparse
import json
import math
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, timedelta

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from Modulos_Mysql import BDsystem  # noqa: E402

with open(os.path.join(BASE, "profiles", "main.json"), encoding="utf-8") as f:
    BDsystem.configure(json.load(f).get("db", {}))

# Class_Screener abre una conexión a la BD al importarse: el configure tiene que ir antes
from Class_Screener import _SEC_HEADERS, _sec_tickers  # noqa: E402
from Modulos_python import pd, requests, yf  # noqa: E402
from Mysql_Market import MarketScreen  # noqa: E402


CACHE = os.path.join(BASE, "tmp", "sec_cache")
SALIDA = os.path.join(BASE, "tmp", "poc_valoracion_sec.csv")
ETIQUETAS = os.path.join(BASE, "AppTest", "etiquetas_valoracion_sec.json")
ANUALES = ("10-K", "20-F", "40-F")
TRIMESTRAL = "10-Q"
# El último 10-Q cae entre el primer y el tercer trimestre del ejercicio que sigue al anual. Lo acumulado del ejercicio
# dura los días que lo separan del anual, con margen para los ejercicios de 52 o 53 semanas (KHC, SWK)
DIAS_ACUMULADO = (60, 300)
TOL_ACUMULADO = 20
SALDOS = {"caja", "deuda", "patrimonio", "activos", "acciones"}
DIAS_CACHE = 7
PAUSA_SEC = 0.11
TOL_FIN = 7
DIAS_EJERCICIO = (330, 400)
# Un split de Yahoo en quien presenta 20-F o 40-F puede ser un cambio de la relación ADR/acción, que no mueve las
# acciones de la SEC. TOL_SPLIT es la distancia, en logaritmo, entre el split de Yahoo y el que declara la empresa
EXTRANJEROS = ("20-F", "40-F")
SPLIT_DECLARADO = "us-gaap:StockholdersEquityNoteStockSplitConversionRatio1"
TOL_SPLIT = 0.05
# Acciones por ADS que declara la empresa. Cambia sin split de Yahoo si se subdividen las acciones y el ADS queda
# igual (BABA 2019: de 1 a 8)
RELACION_ADR = "dei:EntityListingDepositoryReceiptRatio"
UMBRAL_HUECO = 0.5
ORDEN_ORIGEN = ("api", "api-post", "xbrl")
CORE = ("res_neto", "flujo_operativo", "capex", "patrimonio", "acciones")
# Auditoría, medida en la cartera el 2026-12-14. Ruta: solo cuando otra lee más, porque las alternativas van del total
# a las sumas parciales, que leen menos por construcción (con las dos direcciones, 172 marcas contra 15). Salto: contra
# los dos vecinos, no contra la mediana, que marca las tendencias (213 marcas). Quedan afuera los campos con signo, las
# acciones (splits) y lo que se mueve solo: caja (T 2017, el efectivo para Time Warner), capex, intereses y costos
# (con ellos, 96 marcas; sin ellos, 21)
UMBRAL_RUTA = 0.2
CAMPOS_SALTO = ("ingresos", "dividendos", "deuda", "patrimonio", "activos")
K_SALTO = 3
MIN_SALTO = 4
ABSOLUTOS = {"capex", "dividendos", "intereses", "da", "costo_ventas"}
ACCIONES = {"acciones", "acciones_prom", "acciones_dil"}
POR_ACCION = {"bpa", "bpa_diluido"}
CARATULA = "dei:EntityCommonStockSharesOutstanding"
POR_ACCN = {CARATULA}
# Un hecho cuya única dimensión es la clase de acción entra en "etiqueta#clases", sumado entre las clases; uno cuya
# única dimensión es otro eje que nombra el archivo de etiquetas (EJES), en "etiqueta#Eje"
EJE_CLASES = "StatementClassOfStockAxis"
SUFIJO_CLASES = "#clases"
PREFIJOS = (("fasb.org/us-gaap", "us-gaap"), ("ifrs-full", "ifrs-full"), ("xbrl.sec.gov/dei", "dei"),
            ("fasb.org/srt", "srt"))
# Un saldo con este nombre, en cualquier taxonomía, es indicio de deuda: si hay uno distinto de 0, la deuda no se
# puede dar por 0 aunque el mapeo no la lea. Ante la duda el nombre cuenta como deuda: el error caro es el 0 falso.
DEUDA_TAG = re.compile(r"Debt|Borrowing|Loan|Notes|Bond|Debenture|LineOfCredit|CommercialPaper", re.I)
# La deuda de titulización (AssetBackedDebt, PFLT) sí es deuda
NO_DEUDA_TAG = re.compile(r"Receivable|Securities|Investment|Capacity|Asset(?!Backed)|Allowance|Doubtful|Exposure|"
                          r"Commitment|Guarantee|AdvancesTo", re.I)
# Marca "nosuma:deuda", medida en la cartera el 2026-12-15: marca cuando las líneas de deuda del balance pasan la deuda
# leída en más de UMBRAL_RUTA y la diferencia pasa el 1% de los activos (sin ese piso, NNDM marcaba 0,1 M). Sin las
# correcciones de PROPIOS marca los 11 errores conocidos con deuda leída (PLUG, TLRY, AMT, ENB, CIG 2020), 4 de ellos
# sin marca de ruta (PLUG 2019 a 2021, TLRY 2021), y ninguna fila correcta. Desde el pasivo se baja por el árbol de
# cálculo sin entrar en el patrimonio ni en una línea de deuda. No son líneas de deuda, aunque el nombre lo diga: el
# pasivo "distinto de las notas", el descuento y el costo de emisión, que restan dentro de la línea, y las debentures
# participativas de VALE, que pagan una regalía y no son deuda financiera
RAICES_BALANCE = {"us-gaap:LiabilitiesAndStockholdersEquity", "ifrs-full:EquityAndLiabilities"}
PASIVO = {"us-gaap:Liabilities", "us-gaap:LiabilitiesCurrent", "us-gaap:LiabilitiesNoncurrent",
          "ifrs-full:Liabilities", "ifrs-full:CurrentLiabilities", "ifrs-full:NoncurrentLiabilities"}
PATRIMONIO = re.compile(r"Equity|NoncontrollingInterest|MinorityInterest|TemporaryEquity", re.I)
NO_LINEA_DEUDA = re.compile(r"OtherThan|OtherThen|UnamortizedDiscount|IssuanceCost|Participative", re.I)
MATERIAL_NOSUMA = 0.01
# Una suma del linkbase de cálculo cierra si lo que sobra no pasa el 1% del mayor de sus miembros
TOL_SUMA = 0.01
# Sumas que valen aunque el linkbase no las declare: el resultado de operaciones continuas es el antes de impuestos
# menos el impuesto. CIG no la declara, y su impuesto de 2020 quedaba invertido. Deciden solo con todos sus miembros
IDENTIDADES = [(continuas, [(antes, 1.0), (impuesto, -1.0)]) for continuas, antes, impuesto in (
    ("ifrs-full:ProfitLossFromContinuingOperations", "ifrs-full:ProfitLossBeforeTax",
     "ifrs-full:IncomeTaxExpenseContinuingOperations"),
    ("us-gaap:IncomeLossFromContinuingOperations",
     "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
     "us-gaap:IncomeTaxExpenseBenefit"),
    ("us-gaap:IncomeLossFromContinuingOperations",
     "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
     "MinorityInterestAndIncomeLossFromEquityMethodInvestments",
     "us-gaap:IncomeTaxExpenseBenefit"),
)]
XLINK = "{http://www.w3.org/1999/xlink}"


def _cargar_etiquetas():
    def componentes(lista):
        salida = []
        for c in lista:
            if isinstance(c, str):
                salida += [tuple(e) for e in datos["listas"][c[1:]]["componentes"]]
            else:
                salida.append(tuple(c))
        return tuple(salida)

    def alternativas(lista):
        salida = []
        for a in lista:
            if isinstance(a, str):
                salida += alternativas(datos["grupos"][a[1:]]["alternativas"])
                continue
            alt = (componentes(a.get("requeridos", [])), componentes(a.get("opcionales", [])))
            salida.append(alt + (a["bandera"],) if "bandera" in a else alt)
        return salida

    with open(ETIQUETAS, encoding="utf-8") as f:
        datos = json.load(f)
    campos = {campo: alternativas(alts) for campo, alts in datos["comunes"].items()}
    propios = {symbol: {campo: alternativas(alts) for campo, alts in p["campos"].items()}
               for symbol, p in datos["propios"].items()}
    no_es_deuda = {symbol: frozenset(p["no_es_deuda"]) for symbol, p in datos["propios"].items() if "no_es_deuda" in p}
    revisados = {(symbol, marca): (tuple(r["ejercicios"]), r["motivo"])
                 for symbol, marcas in datos["revisados"].items() for marca, r in marcas.items()}
    return campos, propios, revisados, no_es_deuda


# Las tablas de siempre, armadas desde el archivo de etiquetas. CAMPOS: campo → alternativas (requeridos,
# opcionales[, bandera]), cada componente una tupla de etiquetas. PROPIOS: symbol → {campo: alternativas}, delante de
# CAMPOS. REVISADOS: (symbol, marca) → (ejercicios, motivo). NO_ES_DEUDA: symbol → etiquetas con nombre de deuda
# que no lo son
CAMPOS, PROPIOS, REVISADOS, NO_ES_DEUDA = _cargar_etiquetas()
TAGS_PROMEDIO = tuple(tag for alt in CAMPOS["acciones_prom"] for componente in alt[0] for tag in componente)
EJES = frozenset(tag.partition("#")[2]
                 for alts in (*CAMPOS.values(), *(a for p in PROPIOS.values() for a in p.values()))
                 for alt in alts for parte in alt[:2] for componente in parte for tag in componente
                 if "#" in tag and not tag.endswith(SUFIJO_CLASES))

# Estado de resultados de TradingView, en su orden: (etiqueta, campo declarado, cálculo). El cálculo vale cuando el
# campo no está: un campo de la fila ya calculado, o un par (a, b) que es a − b. Lo calculado se marca con "*".
# Sin campo ni cálculo es una línea que la SEC no tiene ("n/d").
LINEAS_TV = (
    ("Total revenue", "ingresos", None),
    ("Cost of goods sold", "costo_ventas", None),
    ("Gross profit", "res_bruto", ("ingresos", "costo_ventas")),
    ("Operating expenses (excl. COGS)", "gastos_op", ("res_bruto", "res_operativo")),
    ("Operating income", "res_operativo", ("res_bruto", "gastos_op")),
    ("Non-operating income (total)", None, ("res_antes_imp", "res_operativo")),
    ("Pretax income", "res_antes_imp", None),
    ("Equity in earnings", "part_asociadas", None),
    ("Taxes", "impuestos", None),
    ("Non-controlling/minority interest", "minoritarios", None),
    ("After tax other income/expense", None, None),
    ("Net income before discontinued operations", None, ("res_neto", "discontinuadas")),
    ("Discontinued operations", "discontinuadas", None),
    ("Net income", "res_neto", None),
    ("Dilution adjustment", None, ("neto_diluido", "neto_comunes")),
    ("Preferred dividends", "div_preferentes", None),
    ("Diluted net income available to common stockholders", "neto_diluido", None),
    ("Basic earnings per share (basic EPS)", "bpa", None),
    ("Diluted earnings per share (diluted EPS)", "bpa_diluido", None),
    ("Average basic shares outstanding", "acciones_prom", None),
    ("Diluted shares outstanding", "acciones_dil", None),
    ("EBITDA", None, "ebitda"),
    ("EBIT", "res_operativo", "ebit"),
)

SQL_CARTERA = """
    SELECT i.ticket, i.useraccount, m.categoriaActivo, m.currency, m.financialCurrency, m.lastPrice, m.marketCap,
           m.trailingPE, m.priceToBook, m.freeCashflow, m.payoutRatio, m.returnOnEquity, m.totalDebt
    FROM inversion i
    LEFT JOIN market m ON m.symbol = i.ticket AND m.account = i.useraccount
    WHERE i.tipoinv = %s AND i.iactiva = 'Y'
    ORDER BY i.ticket
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--anios", type=int, default=10)
    ap.add_argument("--symbols", nargs="*")
    ap.add_argument("--tipoinv", default="Stock")
    ap.add_argument("--resultados", action="store_true", help="estado de resultados con las líneas de TradingView")
    ap.add_argument("--guardar", action="store_true", help="upsert de los anuales y los 12 meses en valoracion_sec")
    ap.add_argument("--refrescar", action="store_true", help="vuelve a bajar companyfacts y submissions")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    os.makedirs(CACHE, exist_ok=True)

    cartera = _cartera(args.tipoinv, args.symbols)
    padron = _sec_tickers()
    if not padron:
        print("No bajó el padrón de la SEC: no se puede seguir")
        return
    filas, sin_cik, errores = [], [], {}
    for symbol, mrow in cartera.items():
        cik = padron.get(symbol, (None,))[0]
        if not cik:
            sin_cik.append(symbol)
            continue
        try:
            propias = _filas_symbol(symbol, int(cik), args.anios, args.refrescar)
            filas += propias
            anuales = sum(1 for f in propias if _es_anual(f))
            print(f"  {symbol}: {anuales} anuales{' y 12 meses' if anuales < len(propias) else ''}", flush=True)
        except Exception as e:
            errores[symbol] = str(e)
            print(f"  {symbol}: error {e}", flush=True)

    _valuar(filas, cartera)
    pd.DataFrame(filas).to_csv(SALIDA, index=False)
    _imprimir(filas, cartera, args.anios, sin_cik, errores)
    if args.resultados:
        _imprimir_resultados(filas, cartera)
    if args.guardar:
        _guardar(filas, cartera)
    print(f"\nCSV: {SALIDA}")


def _cartera(tipoinv, symbols):
    """{symbol: fila de market} de las acciones vivas del tipo de inversión, sin fondos ni pares cripto."""
    conn = BDsystem.connect_dbase("poc_valoracion_sec")
    try:
        cur = conn.cursor()
        cur.execute(SQL_CARTERA, (tipoinv,))
        nombres = [d[0] for d in cur.description]
        filas = [dict(zip(nombres, r)) for r in cur.fetchall()]
    finally:
        conn.close()
    cartera = {}
    for fila in filas:
        if symbols and fila["ticket"] not in symbols:
            continue
        if fila["categoriaActivo"] in ("X", "C"):
            print(f"  {fila['ticket']}: fondo o par cripto, no se valúa")
            continue
        cartera[fila["ticket"]] = fila
    return cartera


def _filas_symbol(symbol, cik, anios, refrescar):
    """Una fila por anual con los campos del ejercicio, su origen y las banderas; delante, la de los 12 meses que
    cierran en el último 10-Q, si lo hay. El 10-Q se agrega al índice después de leer los anuales: su balance trae el
    cierre del ejercicio como comparativo, y no tiene que llegarle a un anual. El XBRL de un filing se lee si la API
    no lo trae, si la empresa tiene etiquetas propias o si su carátula no tiene total: las acciones van por clase."""
    def agregar_xbrl(periodos):
        for periodo in periodos:
            caratula = any(h["accn"] == periodo["accn"] for _, h in idx.get(CARATULA, ()))
            if propios or periodo["accn"] not in accns or not caratula:
                ruta = _xbrl_instancia(cik, periodo["accn"])
                for tag, lista in (_hechos_xbrl(ruta, periodo) if ruta else {}).items():
                    idx.setdefault(tag, []).extend(lista)

    sub = _sec_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", f"sub_{cik}.json", refrescar)
    anuales = _anuales(sub, anios, refrescar)
    facts = _sec_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", f"facts_{cik}.json",
                      refrescar)
    idx, accns = _indice(facts)
    propios = PROPIOS.get(symbol, {})
    agregar_xbrl(anuales)
    filas = [_fila(symbol, cik, anual, idx, propios) for anual in anuales]
    _saltos(filas)
    periodos = _trimestre(sub, anuales)
    if periodos:
        agregar_xbrl(periodos[:1])
        filas.insert(0, _doce_meses(filas[0], *(_fila(symbol, cik, p, idx, propios) for p in periodos)))
    for fila in filas:
        fila["adr"] = _relacion_adr(idx, fila["fin"])
        del fila["lecturas"]
    return filas


def _valuar(filas, cartera):
    """Capitalización y ratios de cada período al cierre (fin); agrega la fila "hoy" de cada símbolo, que sale de la
    primera: los 12 meses si los hay, si no el último anual.

    La capitalización es el precio de Yahoo por las acciones de la SEC de la fila, por un factor. En quien presenta
    20-F o 40-F son los títulos que cotizan hoy (capitalización / precio de una sola consulta a Yahoo) sobre las
    acciones de la fila de referencia, la presentada más tarde: la relación ADR/acción. Quien presenta 10-K no tiene
    ADR y el factor es 1: el de Yahoo cuenta solo la clase que cotiza y puede venir con acciones viejas. El precio de
    Yahoo ya viene en la base de acciones de hoy, y las acciones de cada fila son las de la carátula del día en que se
    presentó: se deshacen los splits entre ese día y el de la referencia, o hasta hoy sin factor (_ajuste_split). Si la
    empresa declara las acciones por ADS y entre la fila y la referencia cambiaron sin que Yahoo registrara un split,
    el precio no lo trae y la fila va además por ese cambio (BABA 2019)."""
    if not filas:
        return
    symbols = sorted({f["symbol"] for f in filas})
    desde = min(f["fin"] for f in filas)
    precios = _descarga(symbols, desde, actions=True)
    pares = {(f["moneda"], cartera[f["symbol"]]["currency"]) for f in filas}
    pares |= {(m["financialCurrency"], m["currency"]) for m in cartera.values()}
    pares = {(a, b) for a, b in pares if a and b and a != b}
    desde_fx = (pd.Timestamp(min(f["fin"] for f in filas)) - pd.DateOffset(years=1)).strftime("%Y-%m-%d")
    fx_df = _descarga(sorted(f"{a}{b}=X" for a, b in pares), desde_fx)
    hoy = []
    for symbol in symbols:
        propias = [f for f in filas if f["symbol"] == symbol]
        mrow = cartera[symbol]
        cierre = _serie(precios, "Close", symbol)
        splits = _serie(precios, "Stock Splits", symbol)
        splits = splits[splits > 0]
        aplica = _splits_aplicables(splits, propias)
        ref = max((f for f in propias if f["acciones"]), key=lambda f: f["presentado"], default=None)
        if ref and ref["form"] not in EXTRANJEROS:
            p_hoy, bandera, factor, hasta, adr_ref = _al_dia(cierre, None), "", 1.0, date.today().isoformat(), None
            k_hoy = _ajuste_split(splits, aplica, ref["presentado"], hasta, ref["acciones"], ref["acciones"])[0]
            mcap_hoy = p_hoy * k_hoy * ref["acciones"] if p_hoy else None
        else:
            mcap_hoy, p_hoy, bandera = _capitalizacion_hoy(symbol, mrow)
            factor = mcap_hoy / (p_hoy * ref["acciones"]) if mcap_hoy and p_hoy and ref else None
            hasta = ref["presentado"] if ref else None
            adr_ref = ref["adr"] if ref else None
        for fila in propias:
            fila["precio"] = _al_dia(cierre, fila["fin"])
            fila["fx"] = _fx(fx_df, fila["moneda"], mrow["currency"], fila["fin"])
            fila["fx_prom"] = _fx_promedio(fx_df, fila["moneda"], mrow["currency"], fila["fin"])
            fila["mcap"] = None
            if fila["precio"] and fila["acciones"] and factor:
                k, sin_aplicar = _ajuste_split(splits, aplica, fila["presentado"], hasta, fila["acciones"],
                                               ref["acciones"])
                adr = adr_ref / fila["adr"] if adr_ref and fila["adr"] and sin_aplicar == 1.0 else 1.0
                fila["mcap"] = fila["precio"] * k * fila["acciones"] * factor * adr
                if k != 1.0:
                    fila["banderas"] += f" split×{k:.3g}"
                if sin_aplicar != 1.0:
                    fila["banderas"] += f" split×{sin_aplicar:.3g} sin aplicar"
                if adr != 1.0:
                    fila["banderas"] += f" adr×{adr:.3g}"
                fila["banderas"] += bandera
            fila.update(_ratios(fila, fila["mcap"], fila["fx"]))
        if propias and mcap_hoy:
            actual = dict(propias[0], presentado="hoy", precio=p_hoy, mcap=mcap_hoy,
                          fx=_fx(fx_df, propias[0]["moneda"], mrow["currency"], None),
                          fx_yahoo=_fx(fx_df, mrow["financialCurrency"] or mrow["currency"], mrow["currency"], None))
            actual.update(_ratios(actual, mcap_hoy, actual["fx"]))
            hoy.append(actual)
    filas += hoy


def _imprimir(filas, cartera, anios, sin_cik, errores):
    print()
    for symbol in sorted({f["symbol"] for f in filas}):
        propias = [f for f in filas if f["symbol"] == symbol]
        cab = next(f for f in propias if _es_anual(f))
        print(f"=== {symbol} · {cab['form']} · {cab['moneda']} · CIK {cab['cik']}  (millones de {cab['moneda']})")
        print(f"  {'Base':<12}{'presentado':<12}{'origen':<18}{'Res.neto':>10}{'FCF':>10}{'Dividendos':>11}"
              f"{'P/E':>7}{'P/B':>6}{'FCF y':>7}{'Div y':>7}{'Payout':>7}{'DN/EBITDA':>10}{'ROE':>7}  banderas")
        for f in propias:
            print(f"  {_base(f):<12}{f['presentado']:<12}{f['origen']:<18}{_m(f['res_neto']):>10}{_m(f['fcf']):>10}"
                  f"{_m(f['dividendos']):>11}{_x(f['pe'], 1):>7}{_x(f['pb'], 2):>6}{_p(f['fcf_yield']):>7}"
                  f"{_p(f['div_yield']):>7}{_p(f['payout']):>7}{_x(f['dn_ebitda'], 1):>10}{_p(f['roe']):>7}  "
                  f"{f['banderas'].strip()}{' faltan:' + f['faltan'] if f['faltan'] else ''}")

    anuales = [f for f in filas if _es_anual(f)]
    leidas = [f for f in filas if f["presentado"] != "hoy"]
    completos = [s for s in {f["symbol"] for f in anuales}
                 if sum(1 for f in anuales if f["symbol"] == s and not f["faltan"]) >= anios]
    print(f"\nCon {anios} ejercicios completos ({', '.join(CORE)}): {len(completos)} de {len(cartera)}")
    incompletos = sorted({f["symbol"] for f in anuales} - set(completos))
    for s in incompletos:
        propias = [f for f in anuales if f["symbol"] == s]
        detalle = "; ".join(f"{f['fin'][:4]}: {f['faltan']}" for f in propias if f["faltan"])
        print(f"  {s}: {len(propias)} anuales · {detalle or 'menos anuales que los pedidos'}")
    huecos = [f"{f['symbol']} {_base(f)}" for f in leidas if "hueco" in f["banderas"]]
    print(f"Hueco en el flujo de inversión (mapear etiquetas propias): {', '.join(huecos) or 'ninguno'}")
    marcadas = sorted((f for f in leidas if f["revisar"]), key=lambda f: (f["symbol"], f["fin"]))
    print(f"Para revisar: {len(marcadas)} períodos en {len({f['symbol'] for f in marcadas})} símbolos "
          "(ruta: otra alternativa lee más; salto: se aleja de sus vecinos; nosuma: el balance tiene más deuda)")
    for f in marcadas:
        print(f"  {f['symbol']:<6}{_base(f):<12}{f['revisar']}")
    for (symbol, marca), (ejercicios, motivo) in REVISADOS.items():
        print(f"  revisado, no se marca: {symbol} {marca} {', '.join(ejercicios)}: {motivo}")
    print(f"Sin CIK en la SEC: {', '.join(sin_cik) or 'ninguno'}")
    for s, e in errores.items():
        print(f"Error {s}: {e}")

    print("\nA la capitalización de hoy: 12 meses del último 10-Q o último anual (propio | Yahoo, que usa 12 meses)")
    print(f"  {'Symbol':<8}{'Base':<12}{'P/E':>14}{'P/B':>14}{'FCF y':>16}{'Payout':>16}{'ROE':>16}{'Deuda M':>22}")
    for f in (f for f in filas if f["presentado"] == "hoy"):
        m = cartera[f["symbol"]]
        fcf_y = _num(m["freeCashflow"])
        fcfy_yahoo = fcf_y * f["fx_yahoo"] / f["mcap"] if fcf_y is not None and f["fx_yahoo"] else None
        deuda_y = _num(m["totalDebt"])
        print(f"  {f['symbol']:<8}{_base(f):<12}{_x(f['pe'], 1):>7}|{_x(_num(m['trailingPE']), 1):<6}"
              f"{_x(f['pb'], 2):>7}|{_x(_num(m['priceToBook']), 2):<6}"
              f"{_p(f['fcf_yield']):>8}|{_p(fcfy_yahoo):<7}{_p(f['payout']):>8}|{_p(_num(m['payoutRatio'])):<7}"
              f"{_p(f['roe']):>8}|{_p(_num(m['returnOnEquity'])):<7}"
              f"{_m(f['deuda']):>11}|{_m(deuda_y):<10}")


def _imprimir_resultados(filas, cartera):
    """Estado de resultados de cada símbolo con las líneas de TradingView, ejercicios de izquierda a derecha, en la
    moneda de cotización al promedio de cada ejercicio. Las acciones no se convierten."""
    print('\nEstado de resultados como TradingView ("*" calculado; n/d: la SEC no tiene la línea)')
    for symbol in sorted({f["symbol"] for f in filas}):
        anuales = sorted((f for f in filas if f["symbol"] == symbol and _es_anual(f)), key=lambda f: f["fin"])
        moneda, cotiza = anuales[-1]["moneda"], cartera[symbol]["currency"]
        print(f"\n=== {symbol} · {anuales[-1]['form']} · en TradingView, Currency: {cotiza}")
        print(f"  {'':<52}" + "".join(f"{f['fin'][:4]:>11}" for f in anuales))
        print(f"  {f'Tipo de cambio {moneda}→{cotiza}, promedio del ejercicio':<52}"
              + "".join(f"{_x(f['fx_prom'], 4):>11}" for f in anuales))
        # Lo calculado de una línea alimenta a las siguientes (el bruto de TU, el operativo de CIG) y conserva el "*"
        valores = [(dict(f), set()) for f in anuales]
        for etiqueta, declarado, calculo in LINEAS_TV:
            celdas = []
            for v, calculados in valores:
                val, marca = _linea_tv(v, declarado, calculo, calculados)
                if declarado and marca:
                    v[declarado] = val
                    calculados.add(declarado)
                if declarado not in ACCIONES:
                    val = val * v["fx_prom"] if val is not None and v["fx_prom"] else None
                celdas.append(_tv(val) + (marca if val is not None else "") if declarado or calculo else "n/d")
            print(f"  {etiqueta:<52}" + "".join(f"{c:>11}" for c in celdas))


def _guardar(filas, cartera):
    """Upsert de los anuales y los 12 meses en valoracion_sec. `fx` pasa a `fx_fin` y la moneda de cotización sale de
    market."""
    def a_bd(campo, v):
        if campo in ACCIONES:
            return int(v) if v is not None else None
        if campo == "sic":
            return v  # "" es un dato (sin código: con 10-K, BDC) y no se vuelve NULL
        if isinstance(v, float):
            return _num(v)
        return (v.strip() or None) if isinstance(v, str) else v

    leidas = [f for f in filas if f["presentado"] != "hoy"]
    sin_moneda = sorted(f"{f['symbol']} {_base(f)}" for f in leidas if not f["moneda"])
    a_guardar = [{c: a_bd(c, v) for c, v in f.items()}
                 | {"fx_fin": _num(f["fx"]), "moneda_cotizacion": cartera[f["symbol"]]["currency"]}
                 for f in leidas if f["moneda"]]
    if sin_moneda:
        print(f"\nvaloracion_sec: sin moneda, no se guardan: {', '.join(sin_moneda)}")
    if not a_guardar:
        return
    if MarketScreen().insert_valoracion_sec(a_guardar):
        doce = sum(1 for f in a_guardar if f["form"] == TRIMESTRAL)
        print(f"\nvaloracion_sec: {len(a_guardar) - doce} anuales y {doce} de 12 meses enviados "
              f"({len({f['symbol'] for f in a_guardar})} símbolos)")
    else:
        print("\nvaloracion_sec: no se guardó nada, ver el error del logger Mysql")


def _anuales(sub, n, refrescar):
    """Los últimos n anuales presentados, uno por ejercicio (el primero que se presentó), del más nuevo al más viejo.
    Cada uno lleva el cik y el sic de la empresa: "" es sin código, None que submissions no lo trae."""
    anuales = _filings_de(sub["filings"]["recent"], ANUALES)
    for archivo in sub["filings"].get("files", []):
        if len({a["fin"] for a in anuales}) >= n:
            break
        anuales += _filings_de(_sec_json(f"https://data.sec.gov/submissions/{archivo['name']}", archivo["name"],
                                         refrescar), ANUALES)
    por_fin = {}
    for anual in sorted(anuales, key=lambda a: a["presentado"]):
        por_fin.setdefault(anual["fin"], anual)
    return [dict(a, cik=int(sub["cik"]), sic=sub.get("sic"))
            for a in sorted(por_fin.values(), key=lambda a: a["fin"], reverse=True)[:n]]


def _trimestre(sub, anuales):
    """(acumulado, anterior) del último 10-Q posterior al último anual: lo acumulado del ejercicio y lo mismo del año
    anterior, que el 10-Q trae como comparativo. Los dos llevan el accn del 10-Q y la duración de lo acumulado (dias).
    None si no hay 10-Q (quien presenta 20-F o 40-F no los presenta) o si no cae en el ejercicio que sigue al anual."""
    if not anuales:
        return None
    ultimo = anuales[0]
    trimestres = sorted((q for q in _filings_de(sub["filings"]["recent"], (TRIMESTRAL,)) if q["fin"] > ultimo["fin"]),
                        key=lambda q: q["presentado"])
    if not trimestres:
        return None
    q = max(trimestres, key=lambda t: t["fin"])
    dias = (q["fin"] - ultimo["fin"]).days
    if not DIAS_ACUMULADO[0] <= dias <= DIAS_ACUMULADO[1]:
        return None
    acumulado = dict(ultimo, **q, dias=(dias - TOL_ACUMULADO, dias + TOL_ACUMULADO))
    return acumulado, dict(acumulado, fin=q["fin"] - timedelta(days=365))


def _filings_de(bloque, formas):
    filas = zip(bloque["form"], bloque["accessionNumber"], bloque["filingDate"], bloque["reportDate"])
    return [{"form": form, "accn": accn, "presentado": presentado, "fin": date.fromisoformat(fin)}
            for form, accn, presentado, fin in filas if form in formas and fin]


def _indice(facts):
    """{tag: [(unidad, hecho)]} de companyfacts y el conjunto de filings que la API ya incorporó."""
    idx, accns = {}, set()
    for tax, conceptos in facts.get("facts", {}).items():
        for nombre, nodo in conceptos.items():
            lista = [(unidad, h) for unidad, hechos in nodo.get("units", {}).items() for h in hechos]
            idx[f"{tax}:{nombre}"] = lista
            accns.update(h["accn"] for _, h in lista)
    return idx, accns


def _fila(symbol, cik, anual, idx, propios):
    fila = {"symbol": symbol, "cik": cik, "sic": anual["sic"], "form": anual["form"], "fin": anual["fin"].isoformat(),
            "presentado": anual["presentado"], "accn": anual["accn"]}
    unidades, origenes, banderas, rutas, lecturas = {}, set(), [], [], {}
    for campo, alternativas in CAMPOS.items():
        completas = list(_alternativas(idx, propios.get(campo, []) + alternativas, anual, campo in ABSOLUTOS))
        r = completas[0] if completas else None
        fila[campo] = r[0] if r else None
        if r:
            lecturas[campo] = {o[4]: o[0] for o in completas if o[1] == r[1]}
            unidades[campo] = r[1]
            origenes.add(r[2])
            if r[3]:
                banderas.append(r[3])
            otra = max((o[0] for o in completas[1:] if o[1] == r[1]), key=abs, default=None)
            if otra is not None and abs(r[0]) < (1 - UMBRAL_RUTA) * abs(otra):
                rutas.append((campo, r[0], otra))
    moneda = next((unidades[c] for c in ("res_neto", "patrimonio", "ingresos") if c in unidades), None)
    esperada = {c: "shares" for c in ACCIONES} | {c: f"{moneda}/shares" for c in POR_ACCION}
    for campo, unidad in unidades.items():
        if unidad != esperada.get(campo, moneda):
            fila[campo] = None
            banderas.append(f"moneda:{campo}")
    if not (fila["sic"] == "" and fila["form"] == "10-K"):
        fila["nii"] = None
    # Con el balance leído, una deuda vacía o en 0 se confirma: 0 medido si no hay ningún saldo de deuda; si lo hay, el
    # mapeo no lo leyó y queda vacía (UUUU 2019: LongTermDebt 0 y la parte corriente en 16,9). Los saldos con
    # dimensiones cuentan solo si no se leyó un total: el detalle de una nota no desmiente el 0 del balance (CHPT 2022,
    # con un préstamo de 2018 ya cancelado). Sin balance, nada se leyó y queda vacía
    if fila["deuda"] == 0 or fila["deuda"] is None and fila["activos"] is not None:
        sin_total = fila["deuda"] is None or "deuda_suma" in banderas
        ignorar = NO_ES_DEUDA.get(symbol, frozenset())
        if _declara_deuda(idx, anual, ignorar) or sin_total and _declara_deuda_xbrl(cik, anual, ignorar):
            fila["deuda"] = None
            banderas.append("deuda_sin_leer")
        elif fila["deuda"] is None:
            fila["deuda"] = 0.0
            banderas.append("sin_deuda")

    banderas += _derivados(fila)
    fila["moneda"] = moneda
    fila["origen"] = "/".join(o for o in ORDEN_ORIGEN if o in origenes)
    fila["faltan"] = ",".join(c for c in CORE if fila[c] is None)
    fila["banderas"] = " ".join(banderas)
    fila["revisar"] = ""
    fila["lecturas"] = lecturas
    # Un campo que quedó vacío (otra moneda, deuda_sin_leer) ya tiene su bandera
    for campo, elegida, otra in rutas:
        if fila[campo] is not None:
            _marcar(fila, f"ruta:{campo}", f"{_tv(elegida)} (otra ruta {_tv(otra)})")
    if fila["deuda"] is not None:
        _deuda_no_sumada(fila, cik, anual, idx)
    return fila


def _derivados(fila):
    """EBIT, EBITDA, FCF, deuda neta y el hueco del flujo de inversión, calculados en la fila. Devuelve las banderas
    que agregan."""
    banderas = []
    ebit = fila["res_operativo"]
    if ebit is None and fila["res_bruto"] is not None and fila["gastos_op"] is not None:
        ebit = fila["res_bruto"] - fila["gastos_op"]
    if ebit is None and fila["res_antes_imp"] is not None and fila["intereses"] is not None:
        ebit = fila["res_antes_imp"] + fila["intereses"]
        banderas.append("ebit_aprox")
    fila["ebit"] = ebit
    fila["ebitda"] = ebit + fila["da"] if ebit is not None and fila["da"] is not None else None
    fila["fcf"] = (fila["flujo_operativo"] - fila["capex"]
                   if fila["flujo_operativo"] is not None and fila["capex"] is not None else None)
    if fila["deuda"] is not None and fila["caja"] is not None:
        fila["deuda_neta"] = fila["deuda"] - fila["caja"]
    else:
        fila["deuda_neta"] = None
    inv = fila["flujo_inversion"]
    fila["hueco_inversion"] = round(1 - fila["capex"] / -inv, 3) if inv and inv < 0 and fila["capex"] else None
    if fila["hueco_inversion"] is not None and fila["hueco_inversion"] > UMBRAL_HUECO:
        banderas.append("hueco")
    return banderas


def _doce_meses(anual, acumulado, anterior):
    """Fila de los 12 meses que cierran en el 10-Q: el anual, más lo acumulado del ejercicio, menos lo mismo del año
    anterior. Los saldos son los del balance del 10-Q, las acciones promedio se ponderan por los días y el BPA es la
    suma de los trimestres, como en TradingView. Un flujo al que le falta una de las tres partes queda vacío: nunca se
    completa con el anual. Las tres partes salen de la misma alternativa de etiquetas, la primera que leen las tres; si
    ninguna lee las tres, cada parte va con la suya. Sin eso, una etiqueta que el 10-Q no trae mezcla dos definiciones
    (XIFR: discontinuadas de la controlante en el anual y el total en los acumulados). Las banderas y la auditoría son
    las de la lectura del 10-Q; las de _derivados se rehacen."""
    fila = dict(acumulado)
    peso = (date.fromisoformat(acumulado["fin"]) - date.fromisoformat(anual["fin"])).days / 365
    misma = len({anual["moneda"], acumulado["moneda"], anterior["moneda"]} - {None}) <= 1
    for campo in CAMPOS:
        partes = (anual[campo], acumulado[campo], anterior[campo])
        if campo in SALDOS:
            continue
        lecturas = [f["lecturas"].get(campo, {}) for f in (anual, acumulado, anterior)]
        comun = next((p for p in lecturas[0] if p in lecturas[1] and p in lecturas[2]), None)
        if comun is not None and None not in partes:
            partes = tuple(lect[comun] for lect in lecturas)
        if not misma or any(p is None for p in partes):
            fila[campo] = None
        elif campo in ACCIONES:
            fila[campo] = partes[0] + (partes[1] - partes[2]) * peso
        else:
            fila[campo] = partes[0] + partes[1] - partes[2]
    banderas = [b for b in acumulado["banderas"].split() if b not in ("ebit_aprox", "hueco")]
    banderas += _derivados(fila)
    if not misma:
        banderas.append("moneda:12m")
    fila["banderas"] = " ".join(banderas)
    fila["faltan"] = ",".join(c for c in CORE if fila[c] is None)
    return fila


def _es_anual(fila):
    return fila["form"] in ANUALES and fila["presentado"] != "hoy"


def _base(fila):
    """Qué período valúa la fila: "FY 2025-12" un anual, "12m 2026-09" los 12 meses que cierran en un 10-Q."""
    return f"{'12m' if fila['form'] == TRIMESTRAL else 'FY'} {fila['fin'][:7]}"


def _saltos(filas):
    """Marca "salto:campo" en el ejercicio que se aleja más de K_SALTO veces de sus dos vecinos, los dos del mismo
    lado: un error de etiqueta se ve como un año suelto (CIG 2020: Borrowings 2.310 en una serie de 15.000). En un
    extremo de la serie los vecinos son los dos más cercanos. Se mide contra los activos, que descuentan el
    crecimiento; los activos, en crudo. Un 0 no entra: deuda 0 y dividendo 0 tienen su propia lectura."""
    orden = sorted(filas, key=lambda f: f["fin"])
    for campo in CAMPOS_SALTO:
        serie = [(f, f[campo] / (1 if campo == "activos" else f["activos"])) for f in orden
                 if (f[campo] or 0) > 0 and (f["activos"] or 0) > 0]
        if len(serie) < MIN_SALTO:
            continue
        for i, (f, r) in enumerate(serie):
            if 0 < i < len(serie) - 1:
                vecinos = (serie[i - 1], serie[i + 1])
            else:
                vecinos = (serie[1], serie[2]) if i == 0 else (serie[i - 1], serie[i - 2])
            if all(r > K_SALTO * x for _, x in vecinos) or all(r < x / K_SALTO for _, x in vecinos):
                _marcar(f, f"salto:{campo}", f"{_tv(f[campo])} (vecinos "
                        + ", ".join(f"{g['fin'][:4]}: {_tv(g[campo])}" for g, _ in vecinos) + ")")


def _marcar(fila, marca, detalle):
    """Marca de la auditoría en banderas, con el detalle en "revisar", salvo que el ejercicio esté en REVISADOS."""
    if fila["fin"][:4] in REVISADOS.get((fila["symbol"], marca), ((), None))[0]:
        return
    fila["banderas"] = f"{fila['banderas']} {marca}".strip()
    fila["revisar"] = "; ".join(filter(None, (fila["revisar"], f"{marca} {detalle}")))


def _alternativas(idx, alternativas, anual, absoluto):
    """(valor, unidad, origen, bandera, posición) de cada alternativa completa, en el orden de preferencia: vale la
    primera, y las demás sirven a la auditoría (marca "ruta") y a los 12 meses (_doce_meses)."""
    for posicion, (requeridos, opcionales, *bandera) in enumerate(alternativas):
        partes = [_primero(idx, comp, anual) for comp in requeridos]
        if any(p is None for p in partes):
            continue
        for p in (_primero(idx, comp, anual) for comp in opcionales):
            # El mismo saldo con dos etiquetas se cuenta una vez: DLR 2019 declara sus notas como SeniorNotes y como
            # UnsecuredDebt, CRNT 2016 su línea como LineOfCredit y como ShortTermBorrowings
            if p is not None and not (p[0] and any(p[0] == q[0] for q in partes)):
                partes.append(p)
        if not partes or len({p[1] for p in partes}) > 1:
            continue
        total = sum(abs(p[0]) if absoluto else p[0] for p in partes)
        yield (total, partes[0][1], max((p[2] for p in partes), key=ORDEN_ORIGEN.index), next(iter(bandera), None),
               posicion)


def _declara_deuda(idx, anual, ignorar):
    """True si al cierre del ejercicio hay algún saldo en moneda con nombre de deuda y distinto de 0, en cualquier
    taxonomía, la propia de la empresa incluida, salvo las etiquetas de ignorar (no_es_deuda de sus propios)."""
    for tag, hechos in idx.items():
        if not DEUDA_TAG.search(tag) or NO_DEUDA_TAG.search(tag) or tag in ignorar:
            continue
        for unidad, h in hechos:
            if "start" not in h and len(unidad) == 3 and unidad.isupper() and float(h["val"]) \
                    and _mismo_periodo(h, anual):
                return True
    return False


def _declara_deuda_xbrl(cik, anual, ignorar):
    """_declara_deuda sobre el XBRL del anual con sus hechos con dimensiones: la deuda que se informa solo por
    contraparte o por instrumento (CTRM 2024) no llega a companyfacts ni a los hechos sin dimensiones."""
    ruta = _xbrl_instancia(cik, anual["accn"])
    return ruta is not None and _declara_deuda(_hechos_xbrl(ruta, anual, dimensiones=True), anual, ignorar)


def _deuda_no_sumada(fila, cik, anual, idx):
    """Marca "nosuma:deuda" si las líneas de deuda del balance suman bastante más que la deuda leída (PLUG 2021: los
    convertibles van en su propia línea, fuera de LongTermDebt). El balance es el rol de cálculo con el pasivo como
    padre, y cada línea vale lo que declara el anual mismo; la etiqueta propia de la empresa, del XBRL del anual."""
    ruta = _calculo_xbrl(cik, anual["accn"])
    roles = {r: a for r, a in _roles_calculo(ruta).items() if (RAICES_BALANCE | PASIVO) & set(a)} if ruta else {}
    if not roles:
        return
    rol = max(roles, key=lambda r: (bool(re.search(r"Balance|Position|Condition", r, re.I))
                                    and "arenthetical" not in r, len(roles[r])))
    hechos, partes = None, []
    for tag, peso in _lineas_deuda(roles[rol]):
        hecho = _hecho(idx, tag, anual, True)
        if hecho is None:
            if hechos is None:
                instancia = _xbrl_instancia(cik, anual["accn"])
                hechos = _hechos_xbrl(instancia, anual) if instancia else {}
            hecho = _hecho(hechos, tag, anual, True)
        if hecho is not None and hecho[1] == fila["moneda"]:
            partes.append((tag, peso * hecho[0]))
    balance, leida = sum(v for _, v in partes), fila["deuda"]
    if balance > leida * (1 + UMBRAL_RUTA) and balance - leida > MATERIAL_NOSUMA * (fila["activos"] or 0):
        lineas = ", ".join(f"{tag.partition(':')[2]} {_tv(v)}" for tag, v in partes)
        _marcar(fila, "nosuma:deuda", f"{_tv(leida)} (balance {_tv(balance)}: {lineas})")


def _roles_calculo(ruta):
    """{rol: {padre: [(hijo, peso)]}} de los roles de cálculo del linkbase."""
    roles = {}
    for link in ET.parse(ruta).getroot().iter():
        if not isinstance(link.tag, str) or not link.tag.endswith("calculationLink"):
            continue
        locs = {loc.get(XLINK + "label"): _concepto(loc.get(XLINK + "href"))
                for loc in link if loc.tag.endswith("}loc")}
        arbol = roles.setdefault(link.get(XLINK + "role"), {})
        for arco in link:
            if arco.tag.endswith("calculationArc"):
                padre, hijo = locs.get(arco.get(XLINK + "from")), locs.get(arco.get(XLINK + "to"))
                if padre and hijo:
                    arbol.setdefault(padre, []).append((hijo, float(arco.get("weight", "1"))))
    return roles


def _lineas_deuda(arbol):
    """[(etiqueta, peso)] de las líneas con nombre de deuda bajo el pasivo, sin bajar dentro de una de ellas: sus
    hijas son el detalle de la misma deuda."""
    inicio = [c for c in arbol if c in RAICES_BALANCE] or [c for c in arbol if c in PASIVO]
    lineas, vistos, pila = [], set(), [(c, 1.0) for c in inicio]
    while pila:
        tag, peso = pila.pop()
        if tag in vistos:
            continue
        vistos.add(tag)
        local = tag.partition(":")[2]
        if tag not in RAICES_BALANCE and tag not in PASIVO and PATRIMONIO.search(local):
            continue
        if DEUDA_TAG.search(local) and not NO_DEUDA_TAG.search(local) and not NO_LINEA_DEUDA.search(local):
            lineas.append((tag, peso))
            continue
        pila.extend((hijo, peso * w) for hijo, w in arbol.get(tag, ()))
    return lineas


def _concepto(href):
    """Etiqueta de un loc del linkbase. El prefijo sale del fragmento si es de una taxonomía conocida (la URL de IFRS
    dice full_ifrs, no ifrs-full); si no, de la URL, y lo demás es de la empresa."""
    base, _, fragmento = href.partition("#")
    prefijo, _, local = fragmento.partition("_")
    if prefijo in {p for _, p in PREFIJOS}:
        return f"{prefijo}:{local}"
    return f"{_prefijo(base)}:{local or fragmento}"


def _primero(idx, tags, anual):
    """El primer tag con dato del anual mismo; si ninguno lo tiene, el primero que lo trae en un filing posterior."""
    for original in (True, False):
        for tag in tags:
            hecho = _hecho(idx, tag, anual, original)
            if hecho is not None:
                return hecho
    return None


def _hecho(idx, tag, anual, original):
    por_accn = tag.partition("#")[0] in POR_ACCN
    candidatos = []
    for unidad, h in idx.get(tag, ()):
        propio = h["accn"] == anual["accn"]
        if original and not propio:
            continue
        coincide = propio if por_accn else _mismo_periodo(h, anual)
        if coincide:
            candidatos.append((not propio, h.get("filed", ""), unidad, h))
    if not candidatos:
        return None
    no_propio, _, unidad, h = min(candidatos, key=lambda c: (c[0], c[1]))
    val = float(h["val"])
    if not no_propio and val and not por_accn:
        # Un filing posterior que repite el valor con el signo contrario dice que uno de los dos etiquetó mal. Lo
        # decide la suma que la empresa declara en el linkbase de cálculo o una de IDENTIDADES; si ninguna cierra, el
        # último que lo repite.
        # Contar filings no sirve: el 20-F 2021 de CIG etiquetó el impuesto en -946 y el de 2023 lo repite así, y el
        # 20-F 2025 de TIMB invierte el resultado antes de impuestos de 2022, que el de 2024 repite bien. Uno con otro
        # valor reexpresa y no opina: los gastos de CIG 2021 son 1.205 en el 20-F 2023
        posteriores = sorted((x for u, x in idx.get(tag, ()) if u == unidad and x["accn"] != h["accn"]
                              and x.get("filed", "") > h.get("filed", "") and abs(float(x["val"])) == abs(val)
                              and _mismo_periodo(x, anual)), key=lambda x: x.get("filed", ""))
        if any(float(x["val"]) == -val for x in posteriores):
            elegido = _por_suma(idx, tag, anual, unidad, abs(val), [h["accn"]] + [x["accn"] for x in posteriores])
            if elegido is None:
                elegido = float(posteriores[-1]["val"])
            if elegido != val:
                return -val, unidad, "api-post"
    return val, unidad, "api-post" if no_propio else h.get("origen", "api")


def _por_suma(idx, tag, anual, unidad, valor, accns):
    """El signo de valor que cierra las sumas en que entra tag, con valor y signo: las de IDENTIDADES y las del
    linkbase de cálculo de los filings accns. None si ninguna decide o si no coinciden. Cada miembro vale lo que
    declara el anual mismo o, si no lo declara, el primer filing que lo hace; en el linkbase un miembro sin dato no
    suma, como en XBRL, pero el padre tiene que estar, y en IDENTIDADES tienen que estar todos. Una suma decide si
    cierra con un solo signo, con TOL_SUMA del mayor de sus miembros, y no la decide un miembro que algún filing
    repite con el signo contrario."""
    relaciones = [(padre, hijos, True) for padre, hijos in IDENTIDADES]
    for accn in dict.fromkeys(accns):
        ruta = _calculo_xbrl(anual["cik"], accn)
        if ruta:
            relaciones += [(padre, hijos, False) for arbol in _roles_calculo(ruta).values()
                           for padre, hijos in arbol.items()]
    decididos = set()
    for padre, hijos, completa in relaciones:
        pesos = {padre: 1.0}
        for hijo, peso in hijos:
            pesos[hijo] = pesos.get(hijo, 0.0) - peso
        if tag not in pesos:
            continue
        otros = {m: _declarados(idx, m, anual, unidad) for m in pesos if m != tag}
        if any(v and v[0] and -v[0] in v for v in otros.values()) or (padre != tag and not otros[padre]) \
                or (completa and not all(otros.values())):
            continue
        presentes = {m: v[0] for m, v in otros.items() if v}
        resto = sum(pesos[m] * x for m, x in presentes.items())
        tolerancia = TOL_SUMA * max([abs(x) for x in presentes.values()] + [valor])
        cierran = [s for s in (1, -1) if abs(resto + pesos[tag] * s * valor) <= tolerancia]
        if len(cierran) == 1:
            decididos.add(cierran[0] * valor)
    return decididos.pop() if len(decididos) == 1 else None


def _declarados(idx, tag, anual, unidad):
    """Los valores de tag en el período, el del anual mismo primero y los demás por fecha de presentación."""
    hechos = sorted(((x["accn"] != anual["accn"], x.get("filed", "")), float(x["val"]))
                    for u, x in idx.get(tag, ()) if u == unidad and _mismo_periodo(x, anual))
    return [v for _, v in hechos]


def _mismo_periodo(h, periodo):
    """El hecho termina en el fin del período y es un saldo o dura lo que el período: un ejercicio, o lo acumulado del
    ejercicio en un 10-Q (dias)."""
    desde, hasta = periodo.get("dias", DIAS_EJERCICIO)
    try:
        fin_h = date.fromisoformat(h["end"])
        if abs((fin_h - periodo["fin"]).days) > TOL_FIN:
            return False
        return "start" not in h or desde <= (fin_h - date.fromisoformat(h["start"])).days <= hasta
    except (KeyError, ValueError):
        return False


def _sec_json(url, archivo, refrescar):
    ruta = os.path.join(CACHE, archivo)
    if not refrescar and os.path.exists(ruta) and time.time() - os.path.getmtime(ruta) < DIAS_CACHE * 86400:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    time.sleep(PAUSA_SEC)
    resp = requests.get(url, headers=_SEC_HEADERS, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return data


def _xbrl_instancia(cik, accn):
    """Ruta local del XBRL del filing (en un inline, el _htm.xml que extrae la SEC); None si el filing no tiene."""
    def elegir(nombres):
        return next((n for n in nombres if n.endswith("_htm.xml")), None) or next(
            (n for n in nombres if n.endswith(".xml") and n != "FilingSummary.xml"
             and not n.endswith(("_cal.xml", "_def.xml", "_lab.xml", "_pre.xml"))), None)

    return _archivo_filing(cik, accn, os.path.join(CACHE, f"{accn}.xml"), elegir)


def _calculo_xbrl(cik, accn):
    """Ruta local del linkbase de cálculo del filing; desde 2024 algunos lo traen dentro del esquema (.xsd). None si el
    filing no lo trae: una BDC no etiquetaba sus estados hasta 2022 (PFLT, PSEC)."""
    def elegir(nombres):
        return next((n for n in nombres if n.endswith("_cal.xml")), None) or next(
            (n for n in nombres if n.endswith(".xsd")), None)

    return _archivo_filing(cik, accn, os.path.join(CACHE, f"{accn}_cal.xml"), elegir)


def _archivo_filing(cik, accn, ruta, elegir):
    """Ruta local del archivo del filing que elegir toma de los nombres de su índice, bajado una vez: un filing no
    cambia nunca. None si elegir no encuentra ninguno."""
    if os.path.exists(ruta):
        return ruta
    carpeta = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}"
    indice = _sec_json(f"{carpeta}/index.json", f"{accn}_index.json", False)
    elegido = elegir([i["name"] for i in indice.get("directory", {}).get("item", [])])
    if not elegido:
        return None
    time.sleep(PAUSA_SEC)
    resp = requests.get(f"{carpeta}/{elegido}", headers=_SEC_HEADERS, timeout=180)
    resp.raise_for_status()
    with open(ruta, "wb") as f:
        f.write(resp.content)
    return ruta


def _hechos_xbrl(ruta, anual, dimensiones=False):
    """{tag: [(unidad, hecho)]} con los hechos numéricos del XBRL, en la forma de companyfacts: sin dimensiones, salvo
    que se pidan (y entonces sin decir cuáles). Los que tienen por única dimensión la clase de acción entran además en
    "tag#clases", sumados entre las clases de cada período; los de un eje de EJES, en "tag#Eje"."""
    raiz = ET.parse(ruta).getroot()
    contextos, unidades, hechos, sumas = {}, {}, {}, {}
    for el in raiz:
        local = el.tag.rpartition("}")[2] if isinstance(el.tag, str) else ""
        if local == "context":
            contextos[el.get("id")] = _contexto(el, dimensiones)
        elif local == "unit":
            unidades[el.get("id")] = _unidad(el)
    for el in raiz:
        ctx, unidad = contextos.get(el.get("contextRef")), unidades.get(el.get("unitRef"))
        if ctx is None or unidad is None or not el.text:
            continue
        try:
            val = float(el.text)
        except ValueError:
            continue
        uri, _, local = el.tag[1:].partition("}")
        tag = f"{_prefijo(uri)}:{local}"
        periodo = {k: v for k, v in ctx.items() if k not in ("sufijo", "miembro")}
        if "sufijo" in ctx:
            # Una vez por miembro: un inline repite el hecho donde aparece
            sumas.setdefault((tag + ctx["sufijo"], unidad, tuple(periodo.items())), {})[ctx["miembro"]] = val
            if not dimensiones:
                continue
        hecho = dict(periodo, val=val, accn=anual["accn"], filed=anual["presentado"], origen="xbrl")
        hechos.setdefault(tag, []).append((unidad, hecho))
    for (tag, unidad, periodo), por_miembro in sumas.items():
        hecho = dict(periodo, val=sum(por_miembro.values()), accn=anual["accn"], filed=anual["presentado"],
                     origen="xbrl")
        hechos.setdefault(tag, []).append((unidad, hecho))
    return hechos


def _contexto(el, dimensiones):
    """{start, end} o {end} del contexto, con "sufijo" y "miembro" si su única dimensión es la clase de acción o un eje
    de EJES; None si lleva otras dimensiones y no se piden."""
    datos, miembros, otras = {}, [], False
    for sub in el.iter():
        local = sub.tag.rpartition("}")[2]
        eje = sub.get("dimension", "").rpartition(":")[2]
        if local == "explicitMember" and (eje == EJE_CLASES or eje in EJES):
            miembros.append((SUFIJO_CLASES if eje == EJE_CLASES else f"#{eje}", sub.text.strip()))
        elif local in ("explicitMember", "typedMember", "scenario"):
            otras = True
        elif local == "startDate":
            datos["start"] = sub.text.strip()
        elif local in ("endDate", "instant"):
            datos["end"] = sub.text.strip()
    if len(miembros) == 1 and not otras:
        datos["sufijo"], datos["miembro"] = miembros[0]
    elif (miembros or otras) and not dimensiones:
        return None
    return datos


def _unidad(el):
    """Moneda (BRL), "shares", "pure" o un cociente con el nombre de companyfacts (BRL/shares); None si no se lee."""
    num = next((s for s in el.iter() if s.tag.endswith("}unitNumerator")), None)
    den = next((s for s in el.iter() if s.tag.endswith("}unitDenominator")), None)
    nodos = (num, den) if num is not None and den is not None else (el,)
    medidas = [[m.text.strip().rpartition(":")[2] for m in n.iter() if m.tag.endswith("}measure") and m.text]
               for n in nodos]
    return "/".join(m[0] for m in medidas) if all(len(m) == 1 for m in medidas) else None


def _prefijo(uri):
    return next((prefijo for clave, prefijo in PREFIJOS if clave in uri), "ext")


def _descarga(tickers, desde, actions=False):
    if not tickers:
        return pd.DataFrame()
    inicio = (pd.Timestamp(desde) - pd.Timedelta(days=10)).strftime("%Y-%m-%d")
    return yf.download(" ".join(tickers), start=inicio, auto_adjust=False, actions=actions, progress=False,
                       threads=False)


def _serie(df, campo, ticker):
    try:
        serie = df[campo][ticker] if isinstance(df.columns, pd.MultiIndex) else df[campo]
    except KeyError:
        return pd.Series(dtype=float)
    return serie.dropna()


def _al_dia(serie, dia):
    """Último valor hasta `dia` inclusive; el último de la serie si `dia` es None."""
    tramo = serie if dia is None else serie[serie.index <= pd.Timestamp(dia)]
    return float(tramo.iloc[-1]) if len(tramo) else None


def _fx(fx_df, desde, hacia, dia):
    if not desde or not hacia:
        return None
    if desde == hacia:
        return 1.0
    return _al_dia(_serie(fx_df, "Close", f"{desde}{hacia}=X"), dia)


def _fx_promedio(fx_df, desde, hacia, fin):
    """Promedio del tipo de cambio en el ejercicio que cierra en `fin`; None si la serie no cubre el año."""
    if not desde or not hacia:
        return None
    if desde == hacia:
        return 1.0
    serie = _serie(fx_df, "Close", f"{desde}{hacia}=X")
    fin = pd.Timestamp(fin)
    inicio = fin - pd.DateOffset(years=1)
    if not len(serie) or serie.index[0] > inicio + pd.Timedelta(days=TOL_FIN):
        return None
    return float(serie[(serie.index > inicio) & (serie.index <= fin)].mean())


def _capitalizacion_hoy(symbol, mrow):
    """(capitalización, precio, bandera) de hoy de quien presenta 20-F o 40-F, de una sola consulta a Yahoo: el
    cociente son los títulos que cotizan.
    Si Yahoo no contesta, los de market con la bandera "mcap_market": se escriben en momentos distintos, y el cociente
    llegó a errar en un 30% (CHPT, 2026-12-19)."""
    try:
        info = yf.Ticker(symbol).info or {}
    except Exception:
        info = {}
    mcap, precio = _num(info.get("marketCap")), _num(info.get("regularMarketPrice"))
    if mcap and precio:
        return mcap, precio, ""
    return _num(mrow["marketCap"]), _num(mrow["lastPrice"]), " mcap_market"


def _splits_aplicables(splits, propias):
    """{día: True, False o None} de cada split de Yahoo del símbolo: si se deshace sobre las acciones de la SEC.

    Yahoo ajusta el precio por todo lo que registra como split, también un spin-off (T 2022, FMC 2019). En quien
    presenta 10-K los títulos que cotizan son las acciones de la SEC, y todo split se deshace. En quien presenta 20-F o
    40-F puede ser un cambio de la relación ADR/acción (NNDM 2019), que no mueve las acciones de la SEC y no se deshace:
    se deshace si la empresa declara el split, o si el promedio ponderado de un mismo ejercicio cambia entre el anual
    de antes y el de después como el producto de los splits del medio; si se queda quieto, no. Sin ninguna de las dos
    pruebas queda None, y lo decide _ajuste_split."""
    anuales = sorted((f for f in propias if _es_anual(f)), key=lambda f: f["presentado"])
    aplica, idx = {}, None
    for dia, k in splits.items():
        antes = [f for f in anuales if pd.Timestamp(f["presentado"]) < dia]
        cerca = antes[-1] if antes else next(iter(anuales), None)
        if cerca is None:
            aplica[dia] = None
        elif cerca["form"] not in EXTRANJEROS:
            aplica[dia] = True
        else:
            if idx is None:
                cik = cerca["cik"]
                idx = _indice(_sec_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json",
                                        f"facts_{cik}.json", False))[0]
            aplica[dia] = _split_declarado(idx, dia, float(k)) or _split_en_promedios(idx, splits, dia)
    return aplica


def _split_declarado(idx, dia, k):
    """True si la empresa declara un split de razón k, o 1/k, a TOL_FIN días del de Yahoo; None si no lo declara."""
    for unidad, h in idx.get(SPLIT_DECLARADO, ()):
        try:
            cerca = abs((pd.Timestamp(h["end"]) - dia).days) <= TOL_FIN
            razon = float(h["val"])
        except (KeyError, TypeError, ValueError):
            continue
        if unidad == "pure" and cerca and razon > 0 and min(abs(math.log(k * razon)),
                                                            abs(math.log(k / razon))) < TOL_SPLIT:
            return True
    return None


def _relacion_adr(idx, fin):
    """Acciones por ADS que la empresa declara vigentes al cierre `fin`: la del último hecho hasta ese día, o la del
    primero si todos son posteriores. None si no la declara."""
    hechos = sorted((h["end"], h.get("filed", ""), float(h["val"])) for unidad, h in idx.get(RELACION_ADR, ())
                    if unidad == "pure" and h.get("end") and h.get("val"))
    if not hechos:
        return None
    previos = [h for h in hechos if h[0] <= fin]
    return (previos[-1] if previos else hechos[0])[2]


def _split_en_promedios(idx, splits, dia):
    """True si el promedio ponderado de acciones de un mismo ejercicio, en el último anual presentado antes del split y
    en el primero desde el split, cambia más como el producto de los splits entre los dos que como 1; si no, False.
    None si falta alguno de los dos anuales o no comparten ejercicio."""
    por_filing = {}
    for tag in TAGS_PROMEDIO:
        for unidad, h in idx.get(tag, ()):
            if unidad != "shares" or not h.get("start") or not h["form"].startswith(ANUALES) or not h["val"]:
                continue
            dias = (date.fromisoformat(h["end"]) - date.fromisoformat(h["start"])).days
            if DIAS_EJERCICIO[0] <= dias <= DIAS_EJERCICIO[1]:
                por_filing.setdefault(h["filed"], {}).setdefault((h["start"], h["end"]), float(h["val"]))
    antes = [f for f in por_filing if pd.Timestamp(f) < dia]
    despues = [f for f in por_filing if pd.Timestamp(f) >= dia]
    if not antes or not despues:
        return None
    a, b = max(antes), min(despues)
    comunes = set(por_filing[a]) & set(por_filing[b])
    if not comunes:
        return None
    ejercicio = max(comunes)
    cociente = por_filing[b][ejercicio] / por_filing[a][ejercicio]
    k = float(splits[(splits.index > pd.Timestamp(a)) & (splits.index <= pd.Timestamp(b))].prod())
    return abs(math.log(cociente / k)) < abs(math.log(cociente)) if cociente > 0 else None


def _ajuste_split(splits, aplica, desde, hasta, acciones, acciones_ref):
    """(factor aplicado, factor sin aplicar) de los splits entre `desde`, el día en que se presentó la fila, y `hasta`,
    el de la referencia, u hoy. Los que _splits_aplicables no decide se aplican si el salto de las acciones entre las
    dos filas se parece más a su producto que a 1."""
    tramo = splits[(splits.index > pd.Timestamp(desde)) & (splits.index <= pd.Timestamp(hasta))]
    k, sin_aplicar, dudosos = 1.0, 1.0, 1.0
    for dia, valor in tramo.items():
        if aplica.get(dia):
            k *= float(valor)
        elif aplica.get(dia) is False:
            sin_aplicar *= float(valor)
        else:
            dudosos *= float(valor)
    if dudosos != 1.0:
        salto = acciones_ref / (acciones * k)
        if abs(math.log(salto / dudosos)) < abs(math.log(salto)):
            k *= dudosos
        else:
            sin_aplicar *= dudosos
    return k, sin_aplicar


def _ratios(fila, mcap, fx):
    def div(a, b):
        return a / b if a is not None and b else None

    def positivo(x):
        return x if x is not None and x > 0 else None

    def suma(*xs):
        return sum(xs) if all(x is not None for x in xs) else None

    # P/E, payout, ROE y ROA van con el resultado de operaciones continuas, como Yahoo y TradingView: la venta de un
    # negocio no mueve el ratio de ese año (CCI 2025: neto 444, continuas 1.103). Sin discontinuadas declaradas, 0
    continuas = fila["res_neto"] - (fila["discontinuadas"] or 0) if fila["res_neto"] is not None else None
    neto, patrimonio = positivo(continuas), positivo(fila["patrimonio"])
    ingresos, ebitda = positivo(fila["ingresos"]), positivo(fila["ebitda"])
    mcap_balance = mcap / fx if mcap and fx else None
    ev = suma(mcap_balance, fila["deuda_neta"])
    tasa = div(fila["impuestos"], fila["res_antes_imp"])
    capital = suma(fila["deuda_neta"], fila["patrimonio"])
    nopat = fila["ebit"] * (1 - min(max(tasa, 0.0), 0.5)) if fila["ebit"] is not None and tasa is not None else None
    return {
        "pe": div(mcap_balance, neto),
        "pb": div(mcap_balance, patrimonio),
        "fcf_yield": div(fila["fcf"], mcap_balance),
        "div_yield": div(fila["dividendos"], mcap_balance),
        "payout": div(fila["dividendos"], neto),
        "payout_fcf": div(fila["dividendos"], positivo(fila["fcf"])),
        "dn_ebitda": div(fila["deuda_neta"], ebitda),
        "cob_intereses": div(fila["ebit"], positivo(fila["intereses"])),
        "roe": div(continuas, patrimonio),
        "ev_ebitda": div(ev, ebitda),
        "ev_ventas": div(ev, ingresos),
        "roic": div(nopat, positivo(capital)),
        "roa": div(continuas, positivo(fila["activos"])),
        "margen_ebitda": div(fila["ebitda"], ingresos),
    }


def _linea_tv(valores, declarado, calculo, calculados):
    """(valor, marca) de una línea de LINEAS_TV: lo declarado sin marca; si falta, el cálculo con "*"."""
    if declarado and valores.get(declarado) is not None:
        return valores[declarado], "*" if declarado in calculados else ""
    if isinstance(calculo, str):
        return valores.get(calculo), "*" if valores.get(calculo) is not None else ""
    if calculo and all(valores.get(c) is not None for c in calculo):
        return valores[calculo[0]] - valores[calculo[1]], "*"
    return None, ""


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else v


def _m(x):
    return "—" if x is None else f"{x / 1e6:,.0f}"


def _x(x, dec):
    return "—" if x is None else f"{x:.{dec}f}"


def _p(x):
    return "—" if x is None else f"{x * 100:.1f}%"


def _tv(x):
    """Como lo muestra TradingView: 2 decimales con sufijo T/B/M/K; el BPA, sin sufijo."""
    if x is None:
        return "—"
    escala = next(((d, s) for d, s in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")) if abs(x) >= d), (1, ""))
    return f"{x / escala[0]:.2f}{escala[1]}"


if __name__ == "__main__":
    main()
