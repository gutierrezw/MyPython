"""Prueba de concepto: valoración propia desde los estados contables de la SEC, con historia de N ejercicios.

Por cada acción de la cartera de Stock:
  1. ticker → CIK con el padrón de la SEC (_sec_tickers, el mismo de sync_market)
  2. submissions → los últimos N anuales presentados (10-K, 20-F, 40-F), uno por ejercicio
  3. companyfacts → los campos de cada ejercicio. Cada campo tiene alternativas de etiquetas en orden de preferencia;
     vale el número tal como salió en el anual de ese ejercicio (lo que se sabía ese día), no el reexpresado después
  4. anual que la API no trae, o empresa con etiquetas propias mapeadas (PROPIOS) → el XBRL de ese filing
  5. flujo de inversión que el capex no explica → bandera "hueco": hay que mapear las etiquetas propias de la
     empresa. El hueco nunca se rellena con un supuesto
  6. ratios al cierre de cada ejercicio (fin), con el precio y el tipo de cambio de ese día, como los publica
     TradingView. La capitalización de ese día es la de hoy (market) escalada por el precio y por las acciones de
     cada anual: así no depende de la relación ADR/acción, que Yahoo no informa

Un campo sin dato queda vacío y el ratio que lo usa no se calcula. Capex: en US-GAAP solo PP&E (las licencias de
espectro de un telco no entran, como en Yahoo); en IFRS PP&E + intangibles, donde viven el software y la
infraestructura de una concesión. Deuda: financiera, sin el arrendamiento operativo (Yahoo lo suma); el financiero
entra solo si la empresa lo declara junto con la deuda. Quien no declara un total la tiene sumada por instrumento
(bandera "deuda_suma"): le falta la deuda que la empresa informa solo con dimensiones, por contraparte o por
instrumento. Con el balance leído y ningún saldo con nombre de deuda, ni en companyfacts ni en el XBRL del anual con
sus dimensiones, la deuda es 0 con la bandera "sin_deuda". Si hay alguno y el mapeo no lo lee, o lo lee en 0, queda
NULL con "deuda_sin_leer"; NULL sin bandera es que no se leyó el balance. El NII se lee solo en una BDC (sic vacío en
submissions y 10-K): los aseguradores usan la misma etiqueta para su resultado de inversiones.

Auditoría (capa 1): cada corrida marca en banderas lo que hay que mirar, y el resumen lo lista con los valores.
"ruta:campo" es que otra alternativa del campo lee bastante más que la elegida: al total le falta algo, o la otra
ruta suma de más. "salto:campo" es un ejercicio que se aleja de sus dos vecinos en la serie del símbolo.
"nosuma:deuda" es que las líneas con nombre de deuda del balance del anual (su linkbase de cálculo) suman bastante más
que la deuda leída: al mapeo le falta una línea. Lo revisado y correcto va en REVISADOS y no se vuelve a marcar.

La fila "hoy" es el último ejercicio valuado a la capitalización de hoy, y es la que se compara con market (Yahoo).
Yahoo usa 12 meses móviles: en un emisor que presenta 10-Q la diferencia es esperable.

Salida: tmp/poc_valoracion_sec.csv (una fila por símbolo y ejercicio) y el resumen en pantalla. Lo bajado de la SEC
queda en tmp/sec_cache: companyfacts y submissions se reusan 7 días; el XBRL de un filing no cambia nunca.

--guardar escribe los anuales en valoracion_sec, un upsert por símbolo y ejercicio: los importes en la moneda de los
estados, con los dos tipos de cambio que usó el cálculo (fx_prom y fx_fin). Sin --guardar no escribe en la BD. La
fila "hoy" no se guarda: cambia con el precio cada día. Un anual sin moneda tampoco: ningún importe se podría leer.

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
from datetime import date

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
ANUALES = ("10-K", "20-F", "40-F")
DIAS_CACHE = 7
PAUSA_SEC = 0.11
TOL_FIN = 7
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
POR_ACCN = {"dei:EntityCommonStockSharesOutstanding"}
PREFIJOS = (("fasb.org/us-gaap", "us-gaap"), ("ifrs-full", "ifrs-full"), ("xbrl.sec.gov/dei", "dei"),
            ("fasb.org/srt", "srt"))
# Un saldo con este nombre, en cualquier taxonomía, es indicio de deuda: si hay uno distinto de 0, la deuda no se
# puede dar por 0 aunque el mapeo no la lea. Ante la duda el nombre cuenta como deuda: el error caro es el 0 falso.
DEUDA_TAG = re.compile(r"Debt|Borrowing|Loan|Notes|Bond|Debenture|LineOfCredit|CommercialPaper", re.I)
NO_DEUDA_TAG = re.compile(r"Receivable|Securities|Investment|Capacity|Asset|Allowance|Doubtful|Exposure|Commitment|"
                          r"Guarantee", re.I)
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
XLINK = "{http://www.w3.org/1999/xlink}"

# Deuda por instrumento, para quien no declara un total. Del mismo instrumento, la parte no corriente va antes que el
# total, porque la corriente se suma aparte. LineOfCredit cede ante ShortTermBorrowings: hay quien declara en ella el
# tamaño de la línea y no lo usado (CRNT: línea de 40, usado 14,6 en 2019).
INSTRUMENTOS_LP = (("us-gaap:SeniorLongTermNotes", "us-gaap:SeniorNotes"),
                   ("us-gaap:UnsecuredLongTermDebt", "us-gaap:UnsecuredDebt"),
                   ("us-gaap:SecuredLongTermDebt", "us-gaap:SecuredDebt"),
                   ("us-gaap:LongTermLoansFromBank",),
                   ("us-gaap:ConvertibleDebtNoncurrent", "us-gaap:ConvertibleLongTermNotesPayable",
                    "us-gaap:ConvertibleSubordinatedDebtNoncurrent"),
                   ("us-gaap:OtherLongTermDebtNoncurrent",),
                   ("us-gaap:LongTermLineOfCredit",),
                   ("us-gaap:NotesPayable", "us-gaap:LongTermNotesPayable"))
INSTRUMENTOS_CP = (("us-gaap:LongTermDebtCurrent",), ("us-gaap:ShortTermBorrowings", "us-gaap:LineOfCredit"),
                   ("us-gaap:CommercialPaper",),
                   ("us-gaap:SeniorNotesCurrent",),
                   ("us-gaap:ConvertibleNotesPayableCurrent", "us-gaap:ConvertibleDebtCurrent"),
                   ("us-gaap:SecuredDebtCurrent",), ("us-gaap:OtherLongTermDebtCurrent",))

# Deuda IFRS en dos partes, para quien no declara ifrs-full:Borrowings o lo declara mal (PROPIOS). El total corriente
# ya incluye el corto plazo, que se suma solo a la porción corriente del largo plazo: PBR lo declara dentro del total
# (2019: 4.469 con 2.206 adentro) y TU aparte de la porción (2025: 3.102 + 920).
IFRS_LP = ("ifrs-full:NoncurrentPortionOfNoncurrentBorrowings", "ifrs-full:NoncurrentBorrowings",
           "ifrs-full:LongtermBorrowings")
IFRS_PARTES = [((IFRS_LP, ("ifrs-full:CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings",)), ()),
               ((IFRS_LP,), (("ifrs-full:CurrentPortionOfNoncurrentBorrowings",
                              "ifrs-full:CurrentPortionOfLongtermBorrowings"),
                             ("ifrs-full:CurrentBorrowings", "ifrs-full:ShorttermBorrowings")))]

# Cada campo es una lista de alternativas (requeridos, opcionales[, bandera]). Cada componente es una tupla de
# etiquetas: vale la primera que tenga dato. Una alternativa vale si están todos sus requeridos, y los opcionales suman
# si están; sin requeridos, vale con cualquiera de sus opcionales. La bandera marca la fila que tomó esa alternativa.
CAMPOS = {
    "ingresos": [((("us-gaap:Revenues", "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
                    "us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax", "us-gaap:SalesRevenueNet",
                    "ifrs-full:Revenue"),), ())],
    "costo_ventas": [((("us-gaap:CostOfRevenue", "us-gaap:CostOfGoodsAndServicesSold", "us-gaap:CostOfGoodsSold",
                        "us-gaap:CostOfServices", "ifrs-full:CostOfSales"),), ())],
    "res_bruto": [((("us-gaap:GrossProfit", "ifrs-full:GrossProfit"),), ())],
    "gastos_op": [((("us-gaap:OperatingExpenses",),), ())],
    "res_operativo": [((("us-gaap:OperatingIncomeLoss", "ifrs-full:ProfitLossFromOperatingActivities"),), ())],
    "res_antes_imp": [((
        ("us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
         "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethod"
         "Investments", "ifrs-full:ProfitLossBeforeTax"),), ())],
    "part_asociadas": [((("us-gaap:IncomeLossFromEquityMethodInvestments",
                          "ifrs-full:ShareOfProfitLossOfAssociatesAndJointVenturesAccountedForUsingEquityMethod"),),
                        ())],
    "impuestos": [((("us-gaap:IncomeTaxExpenseBenefit", "ifrs-full:IncomeTaxExpenseContinuingOperations"),), ())],
    "minoritarios": [((("us-gaap:NetIncomeLossAttributableToNoncontrollingInterest",
                        "ifrs-full:ProfitLossAttributableToNoncontrollingInterests"),), ())],
    "discontinuadas": [((("us-gaap:IncomeLossFromDiscontinuedOperationsNetOfTaxAttributableToReportingEntity",
                          "us-gaap:IncomeLossFromDiscontinuedOperationsNetOfTax",
                          "ifrs-full:ProfitLossFromDiscontinuedOperations"),), ())],
    "res_neto": [((("us-gaap:NetIncomeLoss", "us-gaap:NetIncomeLossAvailableToCommonStockholdersBasic",
                    "ifrs-full:ProfitLossAttributableToOwnersOfParent", "us-gaap:ProfitLoss",
                    "ifrs-full:ProfitLoss"),), ())],
    # Después del impuesto especial (ARCC lo declara desde 2021); antes, el NII antes del impuesto, ~3% más alto
    "nii": [((("us-gaap:InvestmentIncomeOperatingAfterExpenseAndTax", "us-gaap:NetInvestmentIncome"),), ())],
    "div_preferentes": [((("us-gaap:PreferredStockDividendsIncomeStatementImpact",
                           "us-gaap:PreferredStockDividendsAndOtherAdjustments", "us-gaap:DividendsPreferredStock"),),
                         ())],
    "neto_comunes": [((("us-gaap:NetIncomeLossAvailableToCommonStockholdersBasic",),), ())],
    "neto_diluido": [((("us-gaap:NetIncomeLossAvailableToCommonStockholdersDiluted",),), ())],
    "bpa": [((("us-gaap:EarningsPerShareBasic", "us-gaap:EarningsPerShareBasicAndDiluted",
               "ifrs-full:BasicEarningsLossPerShare"),), ())],
    "bpa_diluido": [((("us-gaap:EarningsPerShareDiluted", "us-gaap:EarningsPerShareBasicAndDiluted",
                       "ifrs-full:DilutedEarningsLossPerShare"),), ())],
    "acciones_prom": [((("us-gaap:WeightedAverageNumberOfSharesOutstandingBasic",
                         "us-gaap:WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
                         "ifrs-full:WeightedAverageShares"),), ())],
    "acciones_dil": [((("us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding",
                        "us-gaap:WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
                        "ifrs-full:AdjustedWeightedAverageShares"),), ())],
    "da": [((("us-gaap:DepreciationDepletionAndAmortization", "us-gaap:DepreciationAmortizationAndAccretionNet",
              "us-gaap:DepreciationAndAmortization", "us-gaap:Depreciation",
              "ifrs-full:DepreciationAndAmortisationExpense",
              "ifrs-full:AdjustmentsForDepreciationAndAmortisationExpense"),), ())],
    "intereses": [((("us-gaap:InterestExpense", "us-gaap:InterestExpenseNonoperating", "us-gaap:InterestExpenseDebt",
                     "ifrs-full:FinanceCosts", "ifrs-full:InterestExpense"),), ())],
    "flujo_operativo": [((("us-gaap:NetCashProvidedByUsedInOperatingActivities",
                           "us-gaap:NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
                           "ifrs-full:CashFlowsFromUsedInOperatingActivities",
                           "ifrs-full:CashFlowsFromUsedInOperatingActivitiesContinuingOperations"),), ())],
    "flujo_inversion": [((("us-gaap:NetCashProvidedByUsedInInvestingActivities",
                           "us-gaap:NetCashProvidedByUsedInInvestingActivitiesContinuingOperations",
                           "ifrs-full:CashFlowsFromUsedInInvestingActivities"),), ())],
    "capex": [
        ((("us-gaap:PaymentsToAcquirePropertyPlantAndEquipment", "us-gaap:PaymentsToAcquireProductiveAssets"),), ()),
        ((("ifrs-full:PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
           "ifrs-full:PurchaseOfPropertyPlantAndEquipment"),),
         (("ifrs-full:PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities",),)),
    ],
    "dividendos": [((("us-gaap:PaymentsOfDividendsCommonStock", "us-gaap:PaymentsOfDividends",
                      "ifrs-full:DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities",
                      "ifrs-full:DividendsPaidClassifiedAsFinancingActivities"),), ())],
    "caja": [((("us-gaap:CashAndCashEquivalentsAtCarryingValue",
                "us-gaap:CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
                "ifrs-full:CashAndCashEquivalents"),), ())],
    "deuda": [
        ((("us-gaap:LongTermDebtNoncurrent",), ("us-gaap:DebtCurrent",)), ()),
        ((("us-gaap:LongTermDebtNoncurrent",), ("us-gaap:LongTermDebtCurrent",)),
         (("us-gaap:ShortTermBorrowings",), ("us-gaap:CommercialPaper",))),
        ((("us-gaap:LongTermDebt",),), (("us-gaap:ShortTermBorrowings",), ("us-gaap:CommercialPaper",))),
        ((("us-gaap:LongTermDebtNoncurrent",),), (("us-gaap:ShortTermBorrowings",),)),
        # En IFRS el total va antes que las partes: el total corriente de RIO es la línea de préstamos y otros pasivos
        # financieros, y Borrowings cuadra con el largo plazo + ShorttermBorrowings en los 10 años
        ((("ifrs-full:Borrowings",),), ()),
        *IFRS_PARTES,
        # Con el arrendamiento financiero: AT&T hasta 2018, KHC, AMT, VST
        ((("us-gaap:LongTermDebtAndCapitalLeaseObligations",), ("us-gaap:DebtCurrent",)), ()),
        ((("us-gaap:LongTermDebtAndCapitalLeaseObligations",),
          ("us-gaap:LongTermDebtAndCapitalLeaseObligationsCurrent",)),
         (("us-gaap:ShortTermBorrowings",), ("us-gaap:CommercialPaper",))),
        # Bonos y préstamos, cada uno con su parte corriente: Unilever hasta 2021
        ((("ifrs-full:BondsIssued",),), (("ifrs-full:LoansReceived",),)),
        ((("us-gaap:DebtCurrent",),), INSTRUMENTOS_LP, "deuda_suma"),
        ((), INSTRUMENTOS_LP + INSTRUMENTOS_CP, "deuda_suma"),
    ],
    "patrimonio": [((("us-gaap:StockholdersEquity",
                      "us-gaap:StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
                      "ifrs-full:EquityAttributableToOwnersOfParent", "ifrs-full:Equity"),), ())],
    "activos": [((("us-gaap:Assets", "ifrs-full:Assets"),), ())],
    "acciones": [((("dei:EntityCommonStockSharesOutstanding", "ifrs-full:NumberOfSharesOutstanding",
                    "us-gaap:CommonStockSharesOutstanding", "us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding",
                    "ifrs-full:AdjustedWeightedAverageShares", "ifrs-full:WeightedAverageShares"),), ())],
}

# Etiquetas propias de una empresa, que la API no trae: se leen del XBRL de cada anual. Van antes que las estándar,
# así que si están en el ejercicio, mandan. Se agregan cuando el detector marca "hueco" o la auditoría marca "ruta" o
# "salto" y se identifica la etiqueta. También cambian el orden de las estándar para una empresa (ABEV, AMT, ENB).
PROPIOS = {
    # Dividendos y JCP pagados, con etiqueta propia como CIG. Es la caja del ejercicio: el pago de diciembre de 2025
    # (9.690 en el cuarto trimestre) cae en 2025, que suma 20.464, y 2024 queda en 4.056. La deuda va por partes: en
    # 2020–2022 Borrowings es un saldo que no es su deuda (43.125 contra 2.788 + 983 en 2022)
    "ABEV": {"deuda": IFRS_PARTES,
             "dividendos": [((("ext:DividendsAndInterestPaidOnShareholdersEquity",),), ())]},
    # La deuda va por partes: Borrowings 2020 es 2.310 en una serie de 15.000, y en el resto cuadra con las partes
    "CIG": {
        "deuda": IFRS_PARTES,
        "capex": [((("ext:ContractAssetsDistributionOfGasAndEnergyInfrastructure",),),
                   (("ifrs-full:PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",),
                    ("ifrs-full:PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities",)))],
        "dividendos": [((("ext:InterestOnCapitalAndDividendsPaidClassifiedAsFinancingActivities",),), ())],
        # El resultado operativo consolidado no está etiquetado (solo el de cada participada): sale de bruto − esto,
        # que es neto de otros ingresos operativos y en 2024 da negativo por la venta de activos.
        "gastos_op": [((("ext:TotalOperatingExpenses",),), ())],
    },
    # Desde 2022 la deuda va solo con etiqueta propia (DebtContracts en 2022): préstamos y bonos, corriente y no
    # corriente, sin el arrendamiento (GrossDebt lo suma) ni las debentures participativas. 2025 trae solo las dos
    # partes. Antes, las dos partes de IFRS: ifrs-full:Borrowings suma el arrendamiento en 2021 y 2022 (13.782 contra
    # 12.180 en 2021)
    "VALE": {"deuda": [((("ext:LoansAndBorrowings", "ext:DebtContracts"),), ()),
                       ((("ext:LoansBorrowingsAndNonCurrent",), ("ext:LoansBorrowingsAndCurrent",)), ()),
                       ((("ifrs-full:LongtermBorrowings",),
                         ("ifrs-full:CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings",)), ())]},
    # Sin total: la parte corriente de los préstamos bancarios va con etiqueta propia desde 2020 (antes DebtCurrent o
    # ShortTermBorrowings), y la suma genérica no suma las notas corrientes cuando hay DebtCurrent
    "BABA": {"deuda": [((), (("ext:BankBorrowingsCurrent", "us-gaap:DebtCurrent", "us-gaap:ShortTermBorrowings"),
                             ("us-gaap:SeniorNotesCurrent",), ("us-gaap:LongTermLoansFromBank",),
                             ("us-gaap:SeniorLongTermNotes",), ("us-gaap:ConvertibleDebtNoncurrent",)),
                        "deuda_suma")]},
    # Las dos líneas del balance, en toda la serie. El 10-K 2019 no trae LongTermDebt, y el de 2020 la declara para
    # 2019 en 1,9 M, que no es el total (24.055 M). 2021 y 2022 bajan un 0,6% contra LongTermDebt (43.498 → 43.254)
    "AMT": {"deuda": [((("us-gaap:LongTermDebtAndCapitalLeaseObligations",),
                        ("us-gaap:LongTermDebtAndCapitalLeaseObligationsCurrent",)),
                       (("us-gaap:ShortTermBorrowings",), ("us-gaap:CommercialPaper",)))]},
    # El total, como en el resto de su serie: en 2023 LongTermDebtNoncurrent y LongTermDebtCurrent son un préstamo en
    # euros (460 M CAD, declarado también en 316 M EUR) y suman 921 M contra 80.838 M
    "ENB": {"deuda": [((("us-gaap:LongTermDebt",),),
                       (("us-gaap:ShortTermBorrowings",), ("us-gaap:CommercialPaper",)))]},
    # Los convertibles van en su propia línea del balance, fuera de LongTermDebt (2021: 320,7 M contra 223,2 M sin
    # ellos). Desde 2019 el resto de la deuda lleva etiqueta propia. 2018 va primero, con DebtCurrent (91,1 M): la
    # etiqueta propia le llega del 10-K 2019, y esa ruta toma LongTermDebtCurrent (16,8 M) y suma 80,2 M
    "PLUG": {"deuda": [((("us-gaap:LongTermDebtNoncurrent",), ("us-gaap:DebtCurrent",)),
                        (("us-gaap:ConvertibleLongTermNotesPayable",),)),
                       ((("ext:LongTermDebtNonCurrentExcludingConvertibleNotes",),),
                        (("ext:LongTermDebtCurrentMaturitiesExcludingConvertibleDebt", "us-gaap:LongTermDebtCurrent"),
                         ("us-gaap:ConvertibleLongTermNotesPayable",), ("us-gaap:ConvertibleNotesPayableCurrent",)))]},
    # En 2021 y 2022 las debentures convertibles van en su propia línea, fuera de LongTermDebtNoncurrent (667,6 M en
    # 2021, que suma 880,4 M contra 212,8 M sin ellas); us-gaap:ConvertibleDebt no, porque un filing posterior la
    # declara para 2026. Desde 2023 no hay total: la suma por instrumento va antes que las estándar, porque el
    # LongTermDebtNoncurrent de 2026 es solo el préstamo garantizado (120,4 M de 226,9 M)
    "TLRY": {"deuda": [((("us-gaap:LongTermDebtNoncurrent",),
                         ("ext:ConvertibleDebenturesNoncurrent",)),
                        (("us-gaap:LongTermDebtCurrent",), ("us-gaap:ShortTermBorrowings",))),
                       ((), INSTRUMENTOS_LP + INSTRUMENTOS_CP, "deuda_suma")]},
}

# Marcas de la auditoría revisadas: el dato es correcto y no se vuelven a poner. (symbol, marca): (ejercicios, motivo)
REVISADOS = {
    ("ABEV", "ruta:deuda"): (("2020", "2021", "2022"), "Borrowings es un saldo que no es su deuda: va por partes"),
    ("ABEV", "salto:dividendos"): (("2024",), "caja del ejercicio: el pago de diciembre de 2025 cae en 2025"),
    ("UUUU", "ruta:deuda"): (("2018",), "la otra ruta cuenta dos veces el convertible: 15,9 M y la reclasificación "
                                        "a corriente de un filing posterior (16,4 M)"),
}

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
    ap.add_argument("--guardar", action="store_true", help="upsert de los anuales en valoracion_sec")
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
            print(f"  {symbol}: {len(propias)} anuales", flush=True)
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
    """Una fila por anual con los campos del ejercicio, su origen y las banderas."""
    anuales = _anuales(cik, anios, refrescar)
    facts = _sec_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", f"facts_{cik}.json",
                      refrescar)
    idx, accns = _indice(facts)
    propios = PROPIOS.get(symbol, {})
    for anual in anuales:
        if propios or anual["accn"] not in accns:
            ruta = _xbrl_instancia(cik, anual["accn"])
            for tag, lista in (_hechos_xbrl(ruta, anual) if ruta else {}).items():
                idx.setdefault(tag, []).extend(lista)
    filas = [_fila(symbol, cik, anual, idx, propios) for anual in anuales]
    _saltos(filas)
    return filas


def _valuar(filas, cartera):
    """Capitalización y ratios de cada ejercicio al cierre (fin); agrega la fila "hoy" de cada símbolo.

    El split se mide entre las fechas de presentación: el precio de Yahoo ya viene en la base de acciones de hoy, y lo
    que hay que llevar a esa base son las acciones del anual, que son las de la carátula del día en que se presentó."""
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
        mcap_hoy, p_hoy = _num(mrow["marketCap"]), _num(mrow["lastPrice"])
        ultima = next((f for f in propias if f["acciones"]), None)
        factor_adr = None
        if mcap_hoy and p_hoy and ultima:
            factor_adr = mcap_hoy / (p_hoy * ultima["acciones"])
        for fila in propias:
            fila["precio"] = _al_dia(cierre, fila["fin"])
            fila["fx"] = _fx(fx_df, fila["moneda"], mrow["currency"], fila["fin"])
            fila["fx_prom"] = _fx_promedio(fx_df, fila["moneda"], mrow["currency"], fila["fin"])
            fila["mcap"] = None
            if fila["precio"] and fila["acciones"] and factor_adr:
                k, k_precio = _ajuste_split(splits, fila["presentado"], ultima["presentado"], fila["acciones"],
                                            ultima["acciones"])
                fila["mcap"] = fila["precio"] * k * fila["acciones"] * factor_adr
                if k != 1.0:
                    fila["banderas"] += f" split×{k:.3g}"
                elif k_precio != 1.0:
                    fila["banderas"] += f" split×{k_precio:.3g} sin aplicar"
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
        cab = propias[0]
        print(f"=== {symbol} · {cab['form']} · {cab['moneda']} · CIK {cab['cik']}  (millones de {cab['moneda']})")
        print(f"  {'FY':<8}{'presentado':<12}{'origen':<18}{'Res.neto':>10}{'FCF':>10}{'Dividendos':>11}"
              f"{'P/E':>7}{'P/B':>6}{'FCF y':>7}{'Div y':>7}{'Payout':>7}{'DN/EBITDA':>10}{'ROE':>7}  banderas")
        for f in propias:
            print(f"  {f['fin'][:7]:<8}{f['presentado']:<12}{f['origen']:<18}{_m(f['res_neto']):>10}{_m(f['fcf']):>10}"
                  f"{_m(f['dividendos']):>11}{_x(f['pe'], 1):>7}{_x(f['pb'], 2):>6}{_p(f['fcf_yield']):>7}"
                  f"{_p(f['div_yield']):>7}{_p(f['payout']):>7}{_x(f['dn_ebitda'], 1):>10}{_p(f['roe']):>7}  "
                  f"{f['banderas'].strip()}{' faltan:' + f['faltan'] if f['faltan'] else ''}")

    anuales = [f for f in filas if f["presentado"] != "hoy"]
    completos = [s for s in {f["symbol"] for f in anuales}
                 if sum(1 for f in anuales if f["symbol"] == s and not f["faltan"]) >= anios]
    print(f"\nCon {anios} ejercicios completos ({', '.join(CORE)}): {len(completos)} de {len(cartera)}")
    incompletos = sorted({f["symbol"] for f in anuales} - set(completos))
    for s in incompletos:
        propias = [f for f in anuales if f["symbol"] == s]
        detalle = "; ".join(f"{f['fin'][:4]}: {f['faltan']}" for f in propias if f["faltan"])
        print(f"  {s}: {len(propias)} anuales · {detalle or 'menos anuales que los pedidos'}")
    huecos = [f"{f['symbol']} {f['fin'][:4]}" for f in anuales if "hueco" in f["banderas"]]
    print(f"Hueco en el flujo de inversión (mapear etiquetas propias): {', '.join(huecos) or 'ninguno'}")
    marcadas = sorted((f for f in anuales if f["revisar"]), key=lambda f: (f["symbol"], f["fin"]))
    print(f"Para revisar: {len(marcadas)} ejercicios en {len({f['symbol'] for f in marcadas})} símbolos "
          "(ruta: otra alternativa lee más; salto: se aleja de sus vecinos; nosuma: el balance tiene más deuda)")
    for f in marcadas:
        print(f"  {f['symbol']:<6}{f['fin'][:4]}  {f['revisar']}")
    for (symbol, marca), (ejercicios, motivo) in REVISADOS.items():
        print(f"  revisado, no se marca: {symbol} {marca} {', '.join(ejercicios)}: {motivo}")
    print(f"Sin CIK en la SEC: {', '.join(sin_cik) or 'ninguno'}")
    for s, e in errores.items():
        print(f"Error {s}: {e}")

    print("\nÚltimo ejercicio a la capitalización de hoy (propio | Yahoo)")
    print(f"  {'Symbol':<8}{'P/E':>14}{'P/B':>14}{'FCF y':>16}{'Payout':>16}{'ROE':>16}{'Deuda M':>22}")
    for f in (f for f in filas if f["presentado"] == "hoy"):
        m = cartera[f["symbol"]]
        fcf_y = _num(m["freeCashflow"])
        fcfy_yahoo = fcf_y * f["fx_yahoo"] / f["mcap"] if fcf_y is not None and f["fx_yahoo"] else None
        deuda_y = _num(m["totalDebt"])
        print(f"  {f['symbol']:<8}{_x(f['pe'], 1):>7}|{_x(_num(m['trailingPE']), 1):<6}"
              f"{_x(f['pb'], 2):>7}|{_x(_num(m['priceToBook']), 2):<6}"
              f"{_p(f['fcf_yield']):>8}|{_p(fcfy_yahoo):<7}{_p(f['payout']):>8}|{_p(_num(m['payoutRatio'])):<7}"
              f"{_p(f['roe']):>8}|{_p(_num(m['returnOnEquity'])):<7}"
              f"{_m(f['deuda']):>11}|{_m(deuda_y):<10}")


def _imprimir_resultados(filas, cartera):
    """Estado de resultados de cada símbolo con las líneas de TradingView, ejercicios de izquierda a derecha, en la
    moneda de cotización al promedio de cada ejercicio. Las acciones no se convierten."""
    print('\nEstado de resultados como TradingView ("*" calculado; n/d: la SEC no tiene la línea)')
    for symbol in sorted({f["symbol"] for f in filas}):
        anuales = sorted((f for f in filas if f["symbol"] == symbol and f["presentado"] != "hoy"),
                         key=lambda f: f["fin"])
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
    """Upsert de los anuales en valoracion_sec. `fx` pasa a `fx_fin` y la moneda de cotización sale de market."""
    def a_bd(campo, v):
        if campo in ACCIONES:
            return int(v) if v is not None else None
        if campo == "sic":
            return v  # "" es un dato (sin código: con 10-K, BDC) y no se vuelve NULL
        if isinstance(v, float):
            return _num(v)
        return (v.strip() or None) if isinstance(v, str) else v

    anuales = [f for f in filas if f["presentado"] != "hoy"]
    sin_moneda = sorted(f"{f['symbol']} {f['fin'][:4]}" for f in anuales if not f["moneda"])
    a_guardar = [{c: a_bd(c, v) for c, v in f.items()}
                 | {"fx_fin": _num(f["fx"]), "moneda_cotizacion": cartera[f["symbol"]]["currency"]}
                 for f in anuales if f["moneda"]]
    if sin_moneda:
        print(f"\nvaloracion_sec: sin moneda, no se guardan: {', '.join(sin_moneda)}")
    if not a_guardar:
        return
    if MarketScreen().insert_valoracion_sec(a_guardar):
        print(f"\nvaloracion_sec: {len(a_guardar)} anuales enviados "
              f"({len({f['symbol'] for f in a_guardar})} símbolos)")
    else:
        print("\nvaloracion_sec: no se guardó nada, ver el error del logger Mysql")


def _anuales(cik, n, refrescar):
    """Los últimos n anuales presentados, uno por ejercicio (el primero que se presentó), del más nuevo al más viejo.
    Cada uno lleva el sic de la empresa: "" es sin código, None que submissions no lo trae."""
    sub = _sec_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", f"sub_{cik}.json", refrescar)
    anuales = _anuales_de(sub["filings"]["recent"])
    for archivo in sub["filings"].get("files", []):
        if len({a["fin"] for a in anuales}) >= n:
            break
        anuales += _anuales_de(_sec_json(f"https://data.sec.gov/submissions/{archivo['name']}", archivo["name"],
                                         refrescar))
    por_fin = {}
    for anual in sorted(anuales, key=lambda a: a["presentado"]):
        por_fin.setdefault(anual["fin"], anual)
    return [dict(a, sic=sub.get("sic")) for a in sorted(por_fin.values(), key=lambda a: a["fin"], reverse=True)[:n]]


def _anuales_de(bloque):
    filas = zip(bloque["form"], bloque["accessionNumber"], bloque["filingDate"], bloque["reportDate"])
    return [{"form": form, "accn": accn, "presentado": presentado, "fin": date.fromisoformat(fin)}
            for form, accn, presentado, fin in filas if form in ANUALES and fin]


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
    unidades, origenes, banderas, rutas = {}, set(), [], []
    for campo, alternativas in CAMPOS.items():
        completas = list(_alternativas(idx, propios.get(campo, []) + alternativas, anual, campo in ABSOLUTOS))
        r = completas[0] if completas else None
        fila[campo] = r[0] if r else None
        if r:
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
        if _declara_deuda(idx, anual) or sin_total and _declara_deuda_xbrl(cik, anual):
            fila["deuda"] = None
            banderas.append("deuda_sin_leer")
        elif fila["deuda"] is None:
            fila["deuda"] = 0.0
            banderas.append("sin_deuda")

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
    fila["moneda"] = moneda
    fila["origen"] = "/".join(o for o in ORDEN_ORIGEN if o in origenes)
    fila["faltan"] = ",".join(c for c in CORE if fila[c] is None)
    fila["banderas"] = " ".join(banderas)
    fila["revisar"] = ""
    # Un campo que quedó vacío (otra moneda, deuda_sin_leer) ya tiene su bandera
    for campo, elegida, otra in rutas:
        if fila[campo] is not None:
            _marcar(fila, f"ruta:{campo}", f"{_tv(elegida)} (otra ruta {_tv(otra)})")
    if fila["deuda"] is not None:
        _deuda_no_sumada(fila, cik, anual, idx)
    return fila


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
    """(valor, unidad, origen, bandera) de cada alternativa completa, en el orden de preferencia: vale la primera, y
    las demás sirven a la auditoría (marca "ruta")."""
    for requeridos, opcionales, *bandera in alternativas:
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
        yield total, partes[0][1], max((p[2] for p in partes), key=ORDEN_ORIGEN.index), next(iter(bandera), None)


def _declara_deuda(idx, anual):
    """True si al cierre del ejercicio hay algún saldo en moneda con nombre de deuda y distinto de 0, en cualquier
    taxonomía, la propia de la empresa incluida."""
    for tag, hechos in idx.items():
        if not DEUDA_TAG.search(tag) or NO_DEUDA_TAG.search(tag):
            continue
        for unidad, h in hechos:
            if "start" not in h and len(unidad) == 3 and unidad.isupper() and float(h["val"]) \
                    and _mismo_periodo(h, anual["fin"]):
                return True
    return False


def _declara_deuda_xbrl(cik, anual):
    """_declara_deuda sobre el XBRL del anual con sus hechos con dimensiones: la deuda que se informa solo por
    contraparte o por instrumento (CTRM 2024) no llega a companyfacts ni a los hechos sin dimensiones."""
    ruta = _xbrl_instancia(cik, anual["accn"])
    return ruta is not None and _declara_deuda(_hechos_xbrl(ruta, anual, dimensiones=True), anual)


def _deuda_no_sumada(fila, cik, anual, idx):
    """Marca "nosuma:deuda" si las líneas de deuda del balance suman bastante más que la deuda leída (PLUG 2021: los
    convertibles van en su propia línea, fuera de LongTermDebt). El balance es el rol de cálculo con el pasivo como
    padre, y cada línea vale lo que declara el anual mismo; la etiqueta propia de la empresa, del XBRL del anual."""
    ruta = _calculo_xbrl(cik, anual["accn"])
    roles = _roles_pasivo(ET.parse(ruta).getroot()) if ruta else {}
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


def _roles_pasivo(raiz):
    """{rol: {padre: [(hijo, peso)]}} de los roles de cálculo del linkbase que tienen el pasivo como padre."""
    roles = {}
    for link in raiz.iter():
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
    return {r: a for r, a in roles.items() if (RAICES_BALANCE | PASIVO) & set(a)}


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
    candidatos = []
    for unidad, h in idx.get(tag, ()):
        propio = h["accn"] == anual["accn"]
        if original and not propio:
            continue
        coincide = propio if tag in POR_ACCN else _mismo_periodo(h, anual["fin"])
        if coincide:
            candidatos.append((not propio, h.get("filed", ""), unidad, h))
    if not candidatos:
        return None
    no_propio, _, unidad, h = min(candidatos, key=lambda c: (c[0], c[1]))
    val = float(h["val"])
    if not no_propio and val and tag not in POR_ACCN:
        # Un filing posterior con el mismo valor y el signo contrario corrige un error de etiquetado, no reexpresa:
        # el 20-F 2021 de CIG etiquetó el resultado en -3.751 y los tres siguientes lo declaran +3.751.
        for u, x in idx.get(tag, ()):
            if u == unidad and x["accn"] != h["accn"] and _mismo_periodo(x, anual["fin"]) \
                    and float(x["val"]) == -val:
                return -val, unidad, "api-post"
    return val, unidad, "api-post" if no_propio else h.get("origen", "api")


def _mismo_periodo(h, fin):
    try:
        fin_h = date.fromisoformat(h["end"])
        if abs((fin_h - fin).days) > TOL_FIN:
            return False
        return "start" not in h or 330 <= (fin_h - date.fromisoformat(h["start"])).days <= 400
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
    que se pidan (y entonces sin decir cuáles)."""
    raiz = ET.parse(ruta).getroot()
    contextos, unidades, hechos = {}, {}, {}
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
        hecho = dict(ctx, val=val, accn=anual["accn"], filed=anual["presentado"], origen="xbrl")
        hechos.setdefault(f"{_prefijo(uri)}:{local}", []).append((unidad, hecho))
    return hechos


def _contexto(el, dimensiones):
    """{start, end} o {end} del contexto; None si lleva dimensiones y no se piden."""
    datos = {}
    for sub in el.iter():
        local = sub.tag.rpartition("}")[2]
        if local in ("segment", "scenario") and not dimensiones:
            return None
        if local == "startDate":
            datos["start"] = sub.text.strip()
        elif local in ("endDate", "instant"):
            datos["end"] = sub.text.strip()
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


def _ajuste_split(splits, desde, hasta, acciones, acciones_ult):
    """(factor aplicado, factor del precio) para las acciones del anual. Un split de las acciones ordinarias mueve el
    conteo entre anuales y se aplica; un cambio de la relación ADR/acción, o un spin-off que yfinance registra como
    split, también llega como split del precio, pero las acciones de la SEC no cambian, y no se aplica."""
    tramo = splits[(splits.index > pd.Timestamp(desde)) & (splits.index <= pd.Timestamp(hasta))]
    k = float(tramo[tramo > 0].prod()) if len(tramo) else 1.0
    if k == 1.0:
        return 1.0, 1.0
    salto = acciones_ult / acciones
    return (k if abs(math.log(salto / k)) < abs(math.log(salto)) else 1.0), k


def _ratios(fila, mcap, fx):
    def div(a, b):
        return a / b if a is not None and b else None

    def positivo(x):
        return x if x is not None and x > 0 else None

    def suma(*xs):
        return sum(xs) if all(x is not None for x in xs) else None

    neto, patrimonio = positivo(fila["res_neto"]), positivo(fila["patrimonio"])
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
        "roe": div(fila["res_neto"], patrimonio),
        "ev_ebitda": div(ev, ebitda),
        "ev_ventas": div(ev, ingresos),
        "roic": div(nopat, positivo(capital)),
        "roa": div(fila["res_neto"], positivo(fila["activos"])),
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
