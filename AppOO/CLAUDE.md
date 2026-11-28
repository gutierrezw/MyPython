# AppOO — Convenciones específicas del proyecto

## ⚙️ Reglas de trabajo

**Ante una duda de cómo trabajar:** `MEMORY.md` (se carga solo en cada sesión) enlaza cada regla de trabajo; abrir
la que aplique antes de decidir. Si dos reglas chocan, preguntar en vez de elegir una.

`FEEDBACK.md` se retiró el 2026-11-28: duplicaba ese índice y había quedado con enlaces a reglas fusionadas o borradas.

---

## Visión de plataforma — principios arquitectónicos

AppOO es una plataforma de automatización de inversiones con visión de evolucionar de herramienta personal a servicio para terceros. La arquitectura debe soportar ese camino sin reescrituras.

### Principios que Claude debe verificar antes de proponer cualquier diseño

1. **Portabilidad**: ¿Este componente corre igual en localhost, en un VPS o en Venezuela con internet inestable? Si no → rediseñar.
2. **Account-first**: Toda lógica y dato debe estar aislado por `account`. Hoy es 1 usuario, mañana pueden ser N clientes.
3. **Resiliencia**: Servicios deben sobrevivir reinicios sin pérdida de estado. Usar `persist=True` en agentes, JSON en `tmp/` para estado crítico.
4. **Broker-agnóstico**: La lógica de negocio no debe acoplarse a IB o Binance directamente. Solo `Class_ApiIBrks` y `Class_ApiBinnace` tocan los brokers. Todo lo demás consume MySQL o DataHub.
5. **Automatización primero**: Si una tarea se hace manualmente más de una vez, debe tener ruta de automatización.
6. **API-first**: Toda funcionalidad nueva debe ser accesible vía API (no solo desde la UI). Habilita terceros, Claude y acceso remoto.

### Lo que NO puede cambiar sin revisión explícita
- IB Gateway corre local (restricción del broker) — no intentar moverlo a cloud sin análisis
- Datos financieros propios nunca en servicios de terceros — MySQL propio siempre
- `account` como parámetro en toda función que toque datos de cartera — sin excepciones

## Screener — columnas scrollables (orden fijo)

El orden de `_COL_DEFS` en `Class_Screener.py` y los valores en `insert_treeview` deben estar **siempre sincronizados** (posición a posición).

Orden acordado (después de las 4 fijas: Symbol, Name, Status, Cart):

| # | Campo DB | Header |
|---|----------|--------|
| 1 | lastPrice | Last |
| 2 | rotacion | Rotación |
| 3 | inst_score | Inst Score |
| 4 | inst_ownership_pct | Inst % |
| 5 | fh_count | **13F Inst** |
| 6 | fh_buy_ratio | 13F Buy% |
| 7 | fh_sell_ratio | 13F Sell% |
| 8 | fh_total_value | 13F Value |
| 9 | volume | Volume |
| 10 | averageVolume | Avg Vol |
| … | … country, sector, industry … | |
| … | grossMargins | Gross M |
| … | ebitdaMargins | EBITDA M |
| … | operatingMargins | **Op M** ← va después de EBITDA M |
| … | inst_top_holder | Top Holder |
| … | website | Website |

**NOTA:** `inst_funds` (Yahoo) eliminado del Screener — datos inconsistentes. Solo usar `fh_count` (EDGAR).

## Nomenclatura homologada (Screener ↔ Consenso)

- El concepto sigue siendo **Consenso**; la etiqueta visible es **"Señal"** (Telegram, Screener, popups y
  panel de decisión). Donde convive con el voto institucional —ventana de cartera— son **`Inst Señal`**
  (voto institucional) y **`App Señal`** (los 7 votos), para que no se lean como lo mismo
- `fh_count` → siempre **"13F Inst"** — única fuente de conteo institucional
- `inst_funds` → NO mostrar en UI (datos Yahoo inconsistentes)
- Ambas pantallas deben usar los mismos nombres de columna para los mismos conceptos

## Consenso popup — columnas fijas

`_FIXED_COLS = ("Symbol", "Div", "Nombre", "13F Inst", "Inst %")`

`13F Inst` usa `fh_count` (pipeline EDGAR propio).

## Precio objetivo — fuente única (2026-11-06)

El número que el panel muestra en la columna **Objetivo** y las columnas `Tgt Mean / Tgt High / Tgt Low`
del Screener salen **de la misma tabla**: `market`. Antes eran dos descargas independientes del mismo
dato de Yahoo — el Screener persistía en `market`, el panel llamaba `ts_yfinance_symbol` y aplicaba su
propia cascada en memoria. Medido sobre las 41 posiciones activas: 31 idénticos, 6 con diferencia bajo
el 1% (momentos de descarga distintos, no fórmulas distintas) y 4 que solo tenía el panel.

`MarketScreen.load_target_prices(account)` (`Modulos_Mysql.py`) devuelve `{symbol: {objetivo, origen}}`
con la cascada `targetMeanPrice → targetHighPrice → targetLowPrice → fiftyTwoWeekHigh`.
`api_vehiculo_iteractive` la carga **una vez por ciclo**, antes del lazo de posiciones.

**No hizo falta columna nueva.** `market` ya tiene `fiftyTwoWeekHigh`, así que la cascada completa
resuelve dentro de la tabla y el origen es derivable: si el valor salió de `targetMean/High/Low` es
`analistas`; si cayó al máximo de 52 semanas es `52w`. Medido: 345 de 1320 símbolos del universo y
3 de la cartera (CTRM, NNDM, PHYS) muestran un 52w, que es historia, no proyección.

**ETF: siempre el máximo de 52 semanas, y siempre de Yahoo.** No es una excepción cosmética —
`audit_portfolio` **borra los ETF de `market`** por diseño (la posición vive en `inversion`/`booktrading`),
así que para un ETF no hay fila que leer. Por eso la regla vive en el panel, el único punto donde el
`quoteType` está en memoria. Caso testigo: TLT, cuya ausencia de `market` parecía un hueco de datos.

**El criterio es `quoteType in _ETF_TYPES` más la lista `_ETF_SYMBOLS`, nunca el nombre**
(cerrado 2026-11-07). Las dos listas viven en `Class_Screener.py` y las comparten el panel, el
Screener y `audit_portfolio` — un solo lugar donde decidir si algo es fondo.

`_ETF_NAME_KEYWORDS` **se eliminó**: incluía `"trust"` y `"fund"`, que sobre `market` marcan **125
filas** — entre ellas los REITs **DLR** (Digital Realty Trust) y **MPT** (Medical Properties Trust),
con cobertura real de analistas, y 7 bancos operativos (NTRS, TRMK, TRST, WASH, WTFC, CTBI, HTB). El
desvío de objetivo sería material: MPT 3,67 → 6,47 y DLR 224,22 → 208,14. El criterio estaba vivo
desde el 2026-05-30 (`1e88496`) y `audit_portfolio` **borraba las tres filas de `market`** en cada
corrida mensual, con su `cusip` y su `fh_count`; el panel las reinsertaba en el ciclo siguiente como
`categoriaActivo='N'` y el pipeline del Screener volvía a poblarlas. Un lazo que churneaba el dato
sin que nada lo reportara.

`_ETF_SYMBOLS = {"PHYS"}` es el override por símbolo para lo que Yahoo tipa mal: reporta PHYS
(Sprott Physical Gold Trust) como `EQUITY`, así que ni `_ETF_TYPES` lo atrapaba ni la cascada lo
sacaba del Screener — figuraba con `fh_count` 764 y entraba al Consenso como si fuera una acción.
El override cierra los tres caminos a la vez: `audit_portfolio` lo borra de `market`,
`dividends_en_market_stock` ya no lo reinserta, y el panel le da el 52w directo.

**Cuarto camino, cerrado el 2026-11-19: el sector.** `update_inversion_stock` tomaba el `sector` de Yahoo
como fuente de verdad en cada ciclo, y Yahoo le pone a PHYS **"Financial Services"**: en *Diversificación
vs Performance Sector* el oro físico figuraba entre PFLT y PSEC. Hoy, si es fondo (el mismo criterio
`_ETF_TYPES` + `_ETF_SYMBOLS`), manda el `inversion.sector` de BD — como ya pasaba con TLT
(`Treasury +20years`), al que Yahoo no le da sector. La estrategia nunca se desvió: PHYS sigue en
`P01 = Oro` y la vista por tipo de activo lo cuenta como Oro.

`inversion.objetivo` queda como **espejo histórico, no como fuente** — lo escribe el panel con el valor
ya resuelto.

### Crypto — el objetivo era el 52w del día del alta, congelado

Lo de arriba es Stock. En Crypto el objetivo vive en `otros_activos.objetivo` y **la fuente nunca
estuvo mal: estaba congelada.** `insert_otros_activos` lo escribe con el `fiftyTwoWeekHigh` de Yahoo
dentro de la rama `if not found` — o sea **una sola vez, en el alta del par** — y ningún camino lo
vuelve a tocar: el único `UPDATE` de la columna en `Modulos_Mysql.py` es ese insert, y las cuatro
llamadas a `update_otros_activos` nunca pasan `objetivo`.

Medido el 2026-11-06 sobre los 12 pares activos: todos traían el máximo vigente el día del alta.
Los dados de alta en 2021 llevaban el pico de ese ciclo —**ADA 3,00 contra un precio de 0,186; DOT
53,00 contra 0,917**— que ningún escenario alcanza, así que el `gypp` del panel (`position *
objetivo - costobase`) era una proyección muerta. Lo que cierra el diagnóstico es el caso inverso:
**FIL (3,88334) e ICP (9,74224) en B0000002 coinciden al decimal con el Yahoo de hoy** — son altas
recientes.

**`fecupdate` no fecha el objetivo.** La mueve el costo: `recalculate_cost_chain` la sella con la
fecha de la última fila de la cadena. ADA tiene `fecupdate` 2026-06-05 con un objetivo de 2021.

**La fuente son las klines de Binance, no Yahoo.** No es preferencia: `POL-USD` y `MATIC-USD`
devuelven `None` en Yahoo (`quoteType` NONE) y el ticker real es **`POL28321-USD`**, que no se
deriva del par. Binance lo resuelve nativo — `POLUSDT` tiene su propia historia post-rename, así que
tampoco arrastra el objetivo de MATIC. Y son las klines **que el panel ya descarga**:
`ServiciosCrypto.sync_objetivo_cartera()` llama `get_yfinance(ticket, vehiculo="Crypto")` sin
`desde`/`hasta`, exactamente como `ts_yfinance_symbol`, así que comparte la entrada de `CacheHut` y
la corrida **no agrega descargas**. Pasar un `desde` propio perdería la caché.

**Se persiste, no se calcula en el panel.** `DashMain.py:250` es el websocket de Crypto: relee
`otros_activos` en cada tick. Un valor que viviera solo en memoria quedaría pisado por el viejo en
el mensaje siguiente y el objetivo oscilaría. Lo refresca `Agente_ObjetivoCrypto` (24h).

**Punto de atención — la ventana se vacía en noviembre.** Los 12 máximos caen entre el 2025-11-06 y
el 2025-11-12: el pico del ciclo está justo en el borde de la ventana. Medido cuánto baja el
objetivo **solo por el paso del tiempo**, sin que el mercado se mueva: a 30 días FIL −57%, ICP −51%,
DOT −32%; a 90 días FIL −67%, ICP −58%, ADA −48%, DOT −50%. Esto invierte la pregunta de la ventana:
**una ventana más corta no endurece el objetivo, lo ablanda** — en tendencia bajista el 52w rodante
persigue al precio hacia abajo. Se eligen 52 semanas igual, por el mismo criterio que el ETF, y se
deja anotado el escalón para que los objetivos más bajos de diciembre no se lean como un defecto.

## Señal — dos ventanas, Stock y Cripto (2026-11-09)

**El Screener estaba atado a una sola `account`, y eso explicaba los dos síntomas a la vez.** Se instanciaba
con la cuenta de Stock y las seis ramas de `MarketScreen.select()` filtraban `WHERE account = '%s'`, así que
las 19 filas de cripto —que viven con su propia cuenta— no entraban nunca en `self.market`: ni al arrancar ni
al marcar **En Cartera**.

Se veían igual por un detalle de precedencia: la rama de búsqueda es
`WHERE account = 'x' AND shortname LIKE 'y' OR symbol = 'z'`, y el `OR` sin paréntesis **anula el filtro de
cuenta**, así que buscar el par por símbolo lo traía. Con la caja vacía el filtro cae a la rama de `tipo` y
devolvía 0 pares. Ese defecto de precedencia **sigue ahí y se deja**: hoy ya no hace falta.

Hoy `select()` y `load_cartera_inst()` aceptan **una cuenta o una lista** (`account IN (...)`) y el Screener
recibe `accounts=[stock, crypto]`. **Ensanchar sólo la lectura es seguro porque el Screener no escribe en
`market`**: los 11 usos de `self.account` son lecturas. `self.account` sigue siendo la cuenta de la pantalla
—salud del pipeline, booktrading, sentimiento—, así que esos tres siguen contando sólo Stock. Medido: la lista
pasa de 1.359 a **1.378** filas y **En Cartera de 38 a 57** (38 Stock + 19 pares).

**La Señal se partió en dos ventanas porque los 8 votos del Consenso se abstienen en un par, no por comodidad.**
`Net`/`Opt`/`Flujo`/`Cob` necesitan los `fh_*` del 13F, `Ana` necesita `analyst_rec`, `Val` no encuentra el par
en el universo de valoración (excluye `X` y `C`; desde el 2026-11-27) y se abstiene, `Mod` lee los CSV del modelo de Stock y `Sent` el sentimiento de Stock. Con `MIN_VOTOS_SENAL = 3`,
`senal_consenso([], 0)` devuelve `— S/D`: los 19 pares tienen `consenso_suma` y `consenso_tag` **NULL** en
`market`. Mezclados en la ventana de Stock serían 19 filas en blanco ordenadas al final por
`_TAG_ORDER.get("— S/D", 99)`, con los contadores del pie sin moverse.

`_show_cripto_cartera()` (botón **Señal Cripto**) muestra lo que cripto sí tiene medido, y ordena por
**posición dentro del rango de 52 semanas** — la dimensión con la que ya se valúa el vehículo, porque el
objetivo de la cartera **es** el máximo de 52 semanas. Las bandas son descriptivas, no un voto:
`◢ PISO ≤20% · ↘ BAJO ≤40% · → MEDIO ≤60% · ↗ ALTO ≤80% · ◤ TECHO >80%`.

Medido el 2026-11-09 sobre los 19 pares: **12 en PISO, 5 en BAJO, 2 en S/D** (CHIPUSDT y AIGENSYNUSDT, sin
perfil en Yahoo). Que casi todo caiga en una banda **no es un defecto de calibración** — es el mismo escalón
de la ventana ya anotado en § "Precio objetivo" § Crypto: el pico del ciclo está saliendo de las 52 semanas,
así que el libro entero cotiza cerca de su mínimo anual. Las bandas siguen discriminando entre sí (POL 17%
contra ZIL 1%).

**Punto de atención — en una stablecoin la banda es ruido.** USDC y FDUSD entran en `BAJO` con un rango anual
de ±0,5% (`Dist Máx` −0,3% y −0,8%): el número es correcto y la banda no significa nada. No se filtran: la
posición existe y debe verse.

`rotacion_tag()` pasó a ser **función de módulo** en `Class_Screener.py` y es el único dueño de los umbrales
de rotación: los consumen el Screener (que lee la fila como tupla con índice) y esta ventana (que la lee como
dict). Antes la lógica vivía dentro del `_rotacion` anidado de `insert_treeview`, inalcanzable desde fuera.

### `crypto_positioning` — la fecha es el día de Binance (UTC), y el taker llega un día atrás (2026-11-15)

**`fecha` estaba corrida un día.** `fetch_positioning` convertía el `timestamp` con la hora local: las
00:00 UTC son las 21:00 de la víspera, así que el día 14 de Binance se guardaba como 13. Era parejo en
las cuatro series —no las desalineaba entre sí— pero no coincidía con las klines del mismo día. Hoy
convierte en UTC; las 648 filas existentes se corrieron un día con un `UPDATE ... ORDER BY fecha DESC`
(el orden evita chocar con `uq_crypto_pos`).

**`taker_ratio` vacío en la fila más nueva no es un fallo.** `ls_cuentas`, `ls_top_pos` y
`open_interest` son una foto y Binance publica la del día en curso; el taker es volumen acumulado y
solo sale con el día cerrado. Se completa solo con el upsert del día siguiente. Quien lo consuma lee
el **último día cerrado**, no la última fila.

### La Señal cripto compara cada par contra su propia historia (2026-11-15)

**La divergencia cruda medía el tamaño del par, no su posicionamiento.** Con el umbral 0,50 sobre
`ls_top_pos − ls_cuentas`, medido sobre 30 días y 15 pares: correlación con `marketCap` **−0,64**,
negativa los 30 días. Las grandes casi nunca votaban positivo (BNB, XRP, SOL 0%) y las chicas casi nunca
negativo; lo movía `ls_cuentas` (+0,60 contra tamaño), no las cuentas grandes (−0,15), y el logaritmo
no lo corregía (−0,63). El voto era casi una constante por par.

Hoy `divergencia_cripto(symbol, serie)` (`consenso_score.py`) devuelve la divergencia del último día
**en desvíos contra la media de los días previos del mismo par**, y `senal_cripto` vota con
`UMBRAL_DIVERGENCIA_CRIPTO = 1,5`. Medido con la función real sobre 272 observaciones: la correlación
con `marketCap` baja a **+0,09** y vota el **29%** (antes 51%). Es el único dueño de la medida: la usan
`sync_positioning_cartera` (que persiste en `market`) y la ventana Señal Cripto.

- **`S/D` con menos de 14 días previos** (`MIN_DIAS_DIVERGENCIA_CRIPTO`): un par nuevo no vota hasta
  tener media propia.
- **La historia se lee de `crypto_positioning`, no de la descarga**, con ventana de 90 días
  (`DIAS_HISTORIA_DIVERGENCIA_CRIPTO`). La tabla suma un día por día, así que la media se afirma sola
  hasta ese tope y después rueda. Si el insert del día falla, la Señal **no se sella**.
- **Las stablecoins no emiten Señal** (`STABLECOINS_CRIPTO`): quedan `S/D` y `consenso_tag` NULL.
  USDCUSDT figuraba como `↗ TENDENCIA`. La fila sigue viéndose en la ventana.

**Puntos de atención.** La muestra es corta: 16 días medibles; alcanza para ver que el sesgo de tamaño
desaparece, **no** para saber si la Señal predice. Y sale cargada a la baja (22% negativos, 7%
positivos): cuando el libro entero se mueve junto, la historia propia lo lee como par por par.
`UNANIME`/`CONSENSO`/`SALIDA` siguen sin emitirse: un solo eje.

## Moneda de los datos de Yahoo — regla transversal (2026-11-23)

**Un cociente vale solo si el numerador y el denominador están en la misma moneda y en la misma unidad.**
Yahoo no declara la moneda de cada campo. Solo trae dos referencias: `currency` es la moneda de cotización y
`financialCurrency` la de los estados contables. En un emisor extranjero las dos conviven en la misma fila de
`market`.

| Campo | En qué moneda viene |
|---|---|
| `lastPrice`, `marketCap`, `dividendRate` | Cotización (USD por ADR) |
| `freeCashflow`, `totalDebt`, `trailingAnnualDividendRate` | Balance (`financialCurrency`). En algunos ADR (BP, DEO, HSBC, BHP) el trailing además es **por acción ordinaria** |
| `forwardEps`, `trailingEps` y los ratios que los usan (`forwardPE`, `priceToBook`) | No declarada: el `forwardEps` de ENIC es 539 veces su trailing |

El detalle está en `Doc/plan-valoracion.md` § 0.5.

**Medido el 2026-11-23** sobre la cuenta de Stock, sin `X` ni `C`:

- 1.200 filas son USD/USD.
- **70 tienen el balance en otra moneda, repartidas en 15 monedas.**
- 84 no traen `financialCurrency`.
- En cartera hay 12 con balance en 5 monedas:
  - CAD: ENB, SNDL, TU
  - BRL: ABEV, CIG, PBR, TIMB, VALE
  - EUR: NOMD, UL
  - CNY: BABA
  - GBP: RELX
- El cociente `trailingAnnualDividendRate / dividendRate` **reproduce el tipo de cambio**: CAD 1,43 contra un 1/fx de
  1,43; GBP 0,76 contra 0,76. Esa diferencia no es ruido: es la moneda.

Reglas:

- **Un total del balance contra el precio o contra `marketCap`** se convierte con `{moneda}USD=X` o no se compara. El
  patrón ya existe en `Class_customer.py:2888`.
- **Un dato del balance expresado por acción no se arregla con el tipo de cambio.** Además de la moneda carga la
  relación ADR/acción, y Yahoo no la informa. En su lugar se usa el total contra `marketCap`, o un dato que ya esté en
  la moneda de cotización: `dividendRate` o la historia de dividendos de yfinance.
- **Un `financialCurrency` vacío se trata como misma moneda.** Son 84 filas y ninguna está en cartera.

Inventario de los lugares que la rompen o la rozan:

| Lugar | Qué hace | Estado |
|---|---|---|
| `sync_dividend_status_screener` (`Class_Screener.py:3372`) y `rendimiento_dividends` (`Class_customer.py:3083`) | Ponían `trailingAnnualDividendRate / precio` como último año de la serie. Con esa serie escriben `categoriaActivo`: el primero en ex-cartera, el segundo en cartera | **Cerrado 2026-11-23.** Los dos llaman a `valoracion_historial`. Ver el detalle debajo de la tabla |
| Gráfico de dividendos del Screener (`Class_Screener.py:1263`) y del popup de cartera | Calculaba el mismo cociente, pero solo para mostrar | **Cerrado 2026-11-23.** Dibuja la serie y la banda de `valoracion_historial` |
| `valoracion_radar` (prueba del FCF en la trampa, eje Salud) | Hasta el 2026-11-25 tenía la guarda `_misma_moneda`, que con monedas distintas apagaba el componente. Hoy `_en_cotizacion` convierte `freeCashflow` y `totalDebt` con `fx_balance`, que `sync_valoracion_semanal` baja con `tipos_de_cambio` (`Class_Screener.py`). Sin tasa, el componente no entra; nunca se usa 1 | **Cerrado 2026-11-25** (Decisión 7 del plan). El respaldo del trailing para `dividendRate` sigue exigiendo misma moneda, porque es un dato por acción |
| Columnas `Free CF` / `Total Debt` / `Ann Div $` del Screener | Muestran el dato en la moneda del balance, junto a `Fin Cur` | Correcto: no divide |
| `forwardPE` / `priceToBook` de Yahoo | Heredan la unidad del EPS o del valor libro | **Cerrado 2026-11-25: se deja así** (Decisión 4 del plan). ENIC es el único error de unidad medido. Las otras 41 filas fuera de rango tienen un trailing deprimido o inflado, y la guarda que se probó creaba 6 trampas falsas |
| `detalle_dividendos` (`DashMain.py`) | Calcula con `dividendRate`; el trailing solo actúa como filtro | Correcto |

**Detalle de la primera fila.** Sobre los 53 pagadores extranjeros, **45** tienen el trailing fuera de [0,8 ; 1,25]
veces el `dividendRate`. De esos 45, 30 están clasificados `I` y 15 `S`.

- En cartera: ABEV, CIG, PBR, VALE, ENB, TU, BABA y RELX. En ex-cartera: BTI.
- CIG figura con un rendimiento de 70% contra un 8,5% real. De ahí sale el `+1` del `Val` viejo de su Señal.
- Lo cierra la etapa 3 del plan de valoración, que arma la serie con `serie_rendimiento_anual` en la moneda de
  cotización.

**Cerrado el 2026-11-23, adelantando la etapa 3.** `serie_rendimiento_anual` se había comiteado en la etapa 1 sin
llamadores, así que era una cuarta copia de la serie: las dos de arriba, el gráfico y `dividends_rendimiento.py`.
Hoy hay un solo armado, `valoracion_historial(info, datos)` (`AppValuations/valoracion_radar.py`), y lo usan los
cuatro lugares: la categoría de cartera, la de ex-cartera, el gráfico del Screener y el del popup de cartera.
`dividends_rendimiento.py` se borró porque nadie lo importaba.

- **El año en curso** es el dividendo de 12 meses del historial sobre el último cierre, en la moneda de cotización.
- **La media** es la de los años completos. Antes entraba el año en curso, que es justo el valor que se compara.
- **La categoría** es la de `valoracion()["categoria"]`. Si la traza tiene menos de 3 años completos o el dividendo
  no es coherente, devuelve `None` y se conserva la categoría vigente.
- **El gráfico** dibuja la media y la banda de ±10% del voto. Antes dibujaba la media ± un desvío de la serie, una
  banda que nada usaba.

Medido sobre los 62 símbolos con `encartera` Y o N:

- **9 cambian** entre `I` y `S`:
  - De `I` a `S`: BABA, CCI, CIG, O, SWK y VALE.
  - De `S` a `I`: B, GOLD y RELX.
- 4 conservan la categoría vigente:
  - ABEV y TIMB, por dividendo incoherente.
  - NOMD y ABX, por traza corta.
- **CIG** pasa de `I` a `S`: rinde 7,6% contra una media de 17%. El 70% era el trailing en BRL.

La base se reescribe en la corrida siguiente de cada camino: la cartera en cada ciclo del panel, la ex-cartera por la
rotación de `categoria_update`.

---

## Universo de `market` — acciones comunes con dividendo maduro (2026-11-23)

**`market` guarda acciones comunes que pagan dividendo maduro, más lo que está en cartera aunque no pague.** No
entran preferentes, fondos cerrados, OTC ni ETF. Lo aplican dos caminos con la misma función,
`_motivo_fuera_de_universo(symbol, sec)` (`Class_Screener.py`):

- **A la entrada:** `sync_market` evalúa cada símbolo nuevo antes de insertarlo.
- **A lo que ya está:** `cleanup_market`, que corre `Agente_CleanupMarket` (7 días, `ventana=(0, 6)`). Hasta hoy
  `cleanup_market` no tenía llamador automático, solo el `__main__` y los scripts de `AppTest/`.

**Nunca sale lo que tiene `encartera = 'Y'`.** La ex-cartera (`'N'`) sí queda sujeta a la regla.

| Motivo | Cómo se decide |
|---|---|
| deslistado | Falta en una descarga **completa** de NASDAQ (filas ≥ total declarado) **y** Yahoo no lo cotiza: no lo devuelve, no trae `regularMarketPrice` o su `regularMarketTime` tiene más de 7 días. NASDAQ solo da falsos positivos: CFR, BIPC, UTZ, LXFR y MERC cotizan y no figuran en su lista. Con una descarga de NASDAQ incompleta no se borra ningún deslistado |
| `otc` | `exchange == "OTC"` en `company_tickers_exchange.json` de la SEC |
| `etf` | `quoteType in _ETF_TYPES` o `_ETF_SYMBOLS`: el mismo criterio que el panel y `audit_portfolio` |
| `sin_sector` | Yahoo no le da sector. Son las preferentes: NASDAQ las lista sin "-" (BPOPM, FITBO), así que el filtro por símbolo no las atrapa |
| `no_maduro` | `dividendo_maduro(traza)` (`AppValuations/valoracion_radar.py`): menos de `MIN_ANIOS_DIVIDENDO` (3) años completos, o dejó de pagar |
| `fondo_cerrado` | Presenta N-CSR en EDGAR (el feed atom de `browse-edgar`, que también trae N-CSRS). Las BDC presentan 10-K, así que se quedan |

**La madurez se decide con una descarga nueva, nunca con `market.trazaDividends`.** La traza de la BD queda vieja
cuando Yahoo no trae dividendos, porque `sync_dividend_status_screener` no la reescribe. Ejemplos: TLK, ITRN, HPP
y UNIT terminan en 2021. Con esa traza se habrían borrado símbolos que pagan. La traza se arma con
`get_yfinance` + `valoracion_historial`, el mismo armado que la categoría.

**"Sigue pagando" mira también el año anterior.** El historial de yfinance de HMC, MUFG, KT y CEPU no trae los
pagos de 2026, así que el dividendo de 12 meses sale 0 aunque la empresa pague. Por eso `dividendo_maduro` acepta
lo pagado el año anterior.

Desde el 2026-11-23 los años sin pago del final de la traza entran con 0. Antes, quien dejó de pagar en 2023
tenía la traza 2019..2023 y 2026: el año anterior figuraba con pago y pasaba por maduro.

**Quien empezó a pagar hace poco queda afuera hasta cumplir 3 años, y se decidió así a propósito.** Caso testigo:
NOMD paga desde febrero de 2024, así que tiene 2 años completos y recién califica el 2027-01-01. Hoy no sale porque
está en cartera. Se descartó bajar el umbral del universo a 2 años: `market` es para dividendo maduro. El rechazo no
es permanente, porque `_EXCLUIDOS_DIAS` lo reevalúa a los 30 días y el símbolo entra solo al completar los 3 años.

**Una descarga vacía no decide nada.** Si Yahoo no devuelve el símbolo, no trae `quoteType` o trae la serie vacía
con `dividendRate > 0`, el motivo es `""` y la fila se conserva. Es la misma regla que `categoriaActivo`.

**Memoria de rechazados:** `tmp/market_excluidos.json`, con forma `{symbol: {motivo, fecha}}`. `sync_market` no
vuelve a evaluar durante 30 días un símbolo rechazado (`_EXCLUIDOS_DIAS`); sin eso bajaría Yahoo todos los días
para los mismos símbolos. Los deslistados no se anotan ahí: el archivo distingue "salió del universo" de
"dejó de cotizar", que la validación del plan de valoración no puede tratar igual (`plan-valoracion.md` § 9.3).

**SEC:** User-Agent genérico (`_SEC_HEADERS`) y 0,11 s entre llamadas, por debajo del límite de 10 por segundo.
Si el padrón de la SEC no baja, `sync_market` no inserta nada esa corrida y `cleanup_market` no evalúa `otc` ni
`fondo_cerrado`, que necesita el cik del padrón.

**Medido el 2026-11-23 sobre la cuenta <cuenta_ib>**, antes de la primera corrida:

- 1.027 filas sujetas a la regla y 45 fuera de su alcance (cartera, `X`, `C`).
- 72 sin sector en la BD; Yahoo lo confirma en 32.
- 2 OTC: GLBZ y TAIT.
- 147 fondos cerrados después de las otras exclusiones.
- Unos 55 deslistados.
- CEPU, HMC, KT y MUFG se salvan por la regla del año anterior.

El conteo final sale en la línea `CleanupMarket:` de `agentes.log`.

**Punto de atención — `Agente_CleanupMarketNoScore` es otro agente y no se tocó.** Borra las filas sin
`inst_score` ni `fh_count`, y probablemente es la causa de que 118 REIT maduros de NASDAQ no estén en `market`:
BACKLOG 110.

---

## Autonomía del usuario

- **Nunca ejecutar scripts ni procesos largos en background sin que el usuario lo pida.**
- Siempre entregar el comando listo y dejar que el usuario decida cuándo correrlo.
- El usuario quiere mantener control y aprender del proceso.

## Panel Debugging — Class_SystemStatus.py

El tab "Debugging" en `self.debugging` debe ser **siempre interactivo**: el usuario puede cambiar niveles de logger en tiempo real desde la UI sin reiniciar la app.

Patrón implementado en `debugging_system()`:

| Acción | Comportamiento |
|--------|----------------|
| Doble-click en fila | Toggle rápido WARNING ↔ ERROR |
| Clic derecho | Menú completo: DEBUG / INFO / WARNING / ERROR / CRITICAL |
| Botón "Reset All → WARNING" | Regresa todos los loggers a WARNING |

- Colores por nivel: DEBUG=azul, INFO=verde, WARNING=naranja, ERROR=rojo, CRITICAL=rojo oscuro
- Los cambios se aplican a `DataHub.logger[key].setLevel(...)` en tiempo real
- La fuente de verdad es siempre `DataHub.logger` (dict registrado en `Class_debugging.py`)

**Persistencia entre sesiones:**
- Cada cambio de nivel llama `_save_levels()` → escribe `tmp/logger_levels.json` con `write_json_tmp`
- `Debugging.__init__()` llama `_apply_saved_levels()` al final → lee el JSON y sobreescribe defaults
- Si el JSON no existe (primera vez) → `read_json_tmp` devuelve `{}` y se usan los defaults sin error

**Objetivo de uso:** elevar loggers ruidosos a ERROR para que no ensucien el log rotativo; bajar a DEBUG para diagnóstico puntual.

## Patrón para agregar un nuevo agente

Un agente vive en `Class_AgentManager.py` (si es infraestructura/lento) o en `Class_DashBot.py` (si es trading/mercado).

### Checklist — 3 pasos mínimos

**1. Lógica de negocio** → en la clase dueña del dominio (no en el agente).

**2. Método agente** — con `desc` y `nivel` en el decorador para auto-registro:
```python
@wait_rate(86400, persist=True, desc="Descripción corta (intervalo)", nivel=1)
def Agente_NombreNuevo(self):
    try:
        result = self.ClaseDominio.metodo_logica()
        self._log_infra.warning(f"Agente_NombreNuevo: {result}")
    except Exception as e:
        self._log_infra.error(f"Agente_NombreNuevo(): {e}")
```
`desc` + `nivel` → `wait_rate` auto-registra en `AGENTES_SCHEDULE`. **No tocar `Modulos_Utilitarios.py`.**

**3. Si es en AgentManager** → agregar a `register_threads()`:
```python
("Agente_NombreNuevo", self.Agente_NombreNuevo, 300),
```

**4. Logger** (si emite logs propios) → registrar en `Class_debugging.py` junto a los otros loggers. Máximo 3 o 4
agentes por logger, agrupados por dominio (`Stock`, `EDGAR`, `Institucion`…): al ver `Agente.EDGAR ERROR` se sabe
qué pipeline falló.

### La traza de un agente no puede vivir en el log común

El log principal **se borra cada dos días**: `handled_CacheLogger_name()` alterna `dashmain_log_even` /
`dashmain_log_old` y **elimina el otro al instanciar `Debugging`**. Un agente de 24 h deja rastro un día
y desaparece, así que el log común no sirve para ver si viene corriendo.

Los 7 loggers `Agente.*` (`Stock`, `Crypto`, `IA`, `Infra`, `Performa`, `EDGAR`, `Institucion`) van por eso
a **`agentes.log`** vía `_logger_a_su_archivo`, que rota por tamaño y queda fuera de la alternancia.

**El tamaño se eligió por lo que alguien va a leer, no por espacio en disco:** `2_500_000` con
`backup_count=1`. Medido sobre los logs reales (190 b/línea en `agentes_venta.log`, 102 en
`dashmain_log_even`), 2,5 MB son **13.000 a 24.000 líneas** — del orden de 6 meses a la tasa actual. El
default de `_logger_a_su_archivo` (5 MB × 10) daría 240.000 líneas de backup que nadie va a abrir: la
serie larga vive en la BD, y el log solo responde *¿corrió y qué escribió?*, que se lee en el archivo
vivo. El único backup existe para no perder la línea justo cuando rota. Es el mismo mecanismo que ya comparten Preservation y GainsCapture en `agentes_venta.log`;
el formato incluye `%(name)s`, así que las líneas de los 7 se distinguen en una sola línea de tiempo.
`propagate=False` los saca del archivo común, y el nivel se sigue manejando desde el panel Debugging.

**Lo que destapó el caso:** `Agente_CryptoPositioning` corrió el 2026-11-09 a las 11:11 y su línea de
resultado **no estaba en ningún archivo**, aunque `dashmain_log_even` cubría las 19 h siguientes sin
rotar (48 KB contra 10 MB de `maxBytes`). Sin esa línea no se puede afirmar que esa corrida escribió
las filas que hay en BD — y `crypto_positioning` no tiene columna de inserción para verificarlo.

**Punto de atención — el `rowcount` de un upsert no es "filas escritas".** Un `executemany` con
`ON DUPLICATE KEY UPDATE` cuenta **1 por insert y 2 por update**: reescribir los 31 días de 18 pares
devuelve **1116 para 558 filas**. Un agente que loguee ese número está reportando una estadística sin
significado único. `sync_positioning_cartera` informa `len(filas)` —lo enviado— y usa el retorno del
insert solo para lo único que distingue: **0 con filas no vacías es un fallo de BD** (`error_bd`).

### Lo que hace `wait_rate` automáticamente
- `persist=True` → sobrevive reinicios (guarda último run en `../tmp/agents_schedule.json`)
- `desc` presente → se auto-registra en `AGENTES_SCHEDULE` al importar el módulo
- Sin `desc` → no aparece en el panel de schedule (invisible)
- `ventana=(desde, hasta)` → restringe la ejecución a esa franja horaria
- Si el agente ya tiene entrada estática en `AGENTES_SCHEDULE` (`Modulos_Utilitarios.py`), esa entrada manda: el
  decorador solo registra nombres que no están, así que su `desc` se ignora. Caso `Agente_ExtractosWatcher`: su
  decorador va sin `desc` y el panel muestra la de la entrada estática

### Franja horaria: usar `ventana`, nunca una guarda dentro del agente

Si un agente solo debe correr de madrugada, va en el decorador:

```python
@wait_rate(2592000, persist=True, ventana=(0, 6), desc="...", nivel=2)
def Agente_Nocturno(self):
    ...
```

**No** poner `if not (0 <= datetime.now().hour < 6): return` dentro del método. El decorador
marca `last_run` apenas invoca la función, así que un `return` temprano **consume el turno sin
hacer trabajo** y reinicia el reloj del intervalo. Con intervalos largos el agente puede no
correr nunca: el rescate `_overdue` mide `intervalo * 1.5`, umbral inalcanzable si cada intento
devuelve el contador a cero. Corregido 2026-08-22 en los 6 agentes que tenían ese patrón.

`ventana` se evalúa **antes** de llamar a la función y no toca `last_run` — el turno queda
pendiente. `forced` y `_overdue` se saltan la ventana a propósito.

---

## Base de datos — MySQL 8.x (schema: bdinv)

### Configuración optimizada (my.ini — aplicada 2026-03-30)
```ini
innodb_buffer_pool_size         = 2G
innodb_buffer_pool_instances    = 2
innodb_log_file_size            = 512M
innodb_flush_log_at_trx_commit  = 2
join_buffer_size                = 4M
sort_buffer_size                = 4M
tmp_table_size                  = 256M
max_heap_table_size             = 256M
slow_query_log                  = ON
long_query_time                 = 1
log_queries_not_using_indexes   = ON
```

### Tipos de columna — la convención es `float`

Medido sobre `AppTest/hijo_estructura.sql`: **111 columnas `float`** contra 10 `decimal`. Toda columna
numérica nueva va en `float` salvo motivo escrito; el resto de la tabla manda sobre cualquier criterio
teórico de precisión.

**Un `MODIFY COLUMN` copia el tipo de `SHOW CREATE TABLE`, nunca lo infiere.** MySQL no permite cambiar
solo el comentario de una columna: `MODIFY` obliga a repetir la definición entera, así que un tipo
adivinado **convierte los datos en silencio**. Caso real del 2026-09-21: para ponerle el `COMMENT` a
`inversion.deuda` se emitió `DECIMAL(18,8) NOT NULL` sobre una columna que era `float` nullable →
7 warnings 1265 (redondeo en la 8ª decimal de las 114 filas) y la columna con un tipo distinto al del
resto de la tabla. El valor no se dañó de forma material, pero el `ALTER` de reversión no estaba
planificado. La secuencia correcta es: `SHOW CREATE TABLE` primero, copiar la definición literal,
agregarle el `COMMENT`, y recién entonces ejecutar.

### Índices críticos (creados o verificados 2026-03-30)
| Tabla | Índice | Columnas | Motivo |
|-------|--------|----------|--------|
| booktrading | idx_hash_id | hash_id | Búsqueda por hash — sin índice era full scan de 3K filas |
| oportunidadesbuysell | idx_hash_id | hash_id | Igual que booktrading |
| trazaplan | idx_idcuenta | idcuenta | Filtro frecuente sin índice |
| fund_holdings | idx_cusip | cusip | Crítico — sin índice: 782K filas, 18 min por query |
| fund_holdings | idx_fund_date | fund_id, report_date | Filtro combinado frecuente |
| fund_holdings | idx_report_date | report_date | Filtro por fecha solo |
| market | idx_symbol | symbol | Tabla sin índices secundarios |
| market | idx_cusip | cusip | JOIN frecuente con fund_holdings |
| market | uq_market_account_symbol | account, symbol (**UNIQUE**) | Nada impedía dos filas del mismo símbolo — caso FIRY, 2026-11-07. Reemplaza al `idx_market_account_symbol` no único |
| funds | idx_cik | cik | Tabla sin índices secundarios |
| funds | uq_funds_cik | cik (**UNIQUE**) | `bulk_insert_edgar_funds` emitía `INSERT IGNORE` sin nada que ignorar — 22 copias de cada fondo, 2026-11-07 |
| diaria_cnv | idx_fecha_cod | fecha, codCAFCI | Filtro compuesto |
| performa_inversion | idx_idcuenta_vehiculo | idcuenta, vehiculo | Filtro compuesto |
| order_trader | idx_account_symbol | account, symbol | Filtro compuesto |

**`market` admitía dos filas del mismo símbolo, y la duplicada quedaba invisible** (2026-11-07).
Medido: FIRY era el único caso sobre 1.360 filas — ids 1466 y 1807, idénticas salvo `cusip`,
`sharesOutstanding`, `floatShares` y `lastDividendValue`, que solo traía la vieja.

**La columna `account` es original de la tabla; lo que faltaba era pasarla.** `insert()` arma la lista
de columnas desde `upd`, así que un llamador que no la incluya produce una fila con `account` NULL
aunque la columna exista desde el día uno. No es un agujero nuevo: en el snapshot más viejo del repo
(`68c45a6`, 2025-10-26) el insert de `dividends_en_market_stock` ya iba sin `account`. Una fila sin
cuenta es invisible para `load_symbols(account)` y `select(account=...)`, así que la fase 1 del
Screener la inserta de nuevo.

**Hay un segundo camino y no se puede decidir cuál disparó.** `select()` devuelve `[], []` cuando
falla, y `update_tabla_market` lee eso como "no existe" → inserta: un error transitorio de BD durante
el `select` genera la fila duplicada sin dejar rastro. El orden de los ids favorece este segundo
camino — la fila **vieja** (1466) es la que tiene `cusip` y `floatShares`, que los escriben caminos
filtrados por `account`; si la huérfana hubiera nacido primero, esos datos habrían caído en la nueva.

Nada lo impedía en ningún caso: el índice `(account, symbol)` existía pero **no era único**. Eso es
lo que cubre las dos vías.

Y quedaba invisible porque `update()` **sin `account` arma `WHERE symbol=%s`**, que pisa las dos
filas: por eso las dos traían el mismo `timestamp` al microsegundo y el mismo `inst_score`. El
duplicado no se notaba porque algo lo mantenía sincronizado.

Hoy `insert()` recibe `account` y `dividends_en_market_stock` lo pasa en el insert y en el update.
Se conserva la fila **con `cusip`** — sin cusip la posición 13F se descarta al cargar.

**El segundo camino quedó cerrado el 2026-11-07, y no con "update primero, insert si no actualizó":
`update()` tenía la misma confusión.** Devolvía `False` tanto si la fila no existía como si la BD
falló, así que mover la decisión sin separar los dos casos solo movía el defecto de método. Hoy
`update()` devuelve **`True` / `False` / `None` en error** y `update_tabla_market` corta en `None`
sin insertar nada.

La existencia la decide el **rowcount del UPDATE**, no un `SELECT` previo: `update()` siempre escribe
`timestamp` con `datetime.now()`, así que **rowcount ≥ 1 cuando la fila existe** → rowcount 0 solo
puede ser "no existe". El `select()` desapareció del camino, que ahora hace **una consulta menos por
símbolo**.

Devolver `None` es seguro porque de los 8 llamadores de `update()` **solo `Class_InstitucionalScore.py:141`
lee el retorno** (`if ok: updated += 1`), y `None` es falsy exactamente como el viejo `False`. El
contrato `[], []` de `select()` **se dejó intacto a propósito**: tiene 11 llamadores y hacerlo `raise`
o devolver `None, None` los rompe a todos. Lo que sí cambió es que los tres `except` de `MarketScreen`
pasaron de `print()` a `_logger.error`, así que un fallo de BD deja rastro en el log rotativo
(el logger `Mysql` está en ERROR, que es justo el nivel que llega).

**`funds` tenía 188.823 filas basura: el `INSERT IGNORE` no tenía nada que ignorar** (2026-11-07).
`bulk_insert_edgar_funds` reinserta el padrón EDGAR completo en cada corrida de `sync_edgar_funds`
—mensual— y la tabla no tenía clave única, así que acumuló **22 copias de cada uno de los 8.992
fondos**: 197.815 filas, un solo nombre por cik (reinserción pura, no renames).

No corrompía nada. `get_fund_id_by_cik` hace `SELECT id FROM funds WHERE cik = %s` + `fetchone()` sin
`ORDER BY`, y en la práctica devolvía siempre el `id` más bajo: los 7.887 `fund_id` que usa
`fund_holdings` eran **todos** el `MIN(id)` de su cik, así que el borrado quedó sin huérfanos.
Saneado a 8.992 filas y cerrado con `uq_funds_cik`, que es el arreglo de código — el `INSERT IGNORE`
ya estaba bien escrito, le faltaba contra qué colisionar.

**`sys_objeto` ids 8 y 9 eran el mismo blob de icono** (60.797 bytes, `usamodulo='globales.py'`).
Borrado el 9. Inocuo, se registra para no volver a investigarlo.

### Columnas con semántica propia

| Tabla | Columna | Qué significa |
|-------|---------|---------------|
| market | `timestamp` | Última modificación de la fila **por cualquier motivo** (precio incluido). No sirve para saber cuándo se recalculó algo puntual |
| market | `inst_update` | Última corrida de `sync_13f_scores` que escribió la fila. **Columna muerta hasta el 2026-11-07** — existía en la BD y ningún código la tocaba. Solo se sella cuando hay dato real; los `skipped` quedan en NULL |
| market | `inst_ownership_pct` | % del float en manos institucionales, **de Yahoo** (`heldPercentInstitutions`). Dueño único: `sync_institutional`. Puede pasar de 1 por desfase float/holdings — la UI lo acota a 100% |
| market | `inst_score` | Score institucional compuesto. Dueño único: `sync_13f_scores`. **No tiene techo** — el término `log(fh_count)` solo ya vale 1,68 con 4.482 fondos |
| market | `categoriaActivo` | Mezcla dos cosas en una columna: **cómo se valúa** (`I`/`S`/`N`, por dividendos) y **qué es el activo** (`X` ETF/fondo, `C` par cripto). `char(4) NOT NULL` — **NULL es imposible**, y el `insert` escribe `'N'` cuando el llamador la omite (`C` creada 2026-11-08). `I`/`S` sale de `valoracion_historial`: el rendimiento de 12 meses contra la media de los años completos (desde 2026-11-23) |
| market | `categoria_update` | Última vez que se recalculó `categoriaActivo` (creada 2026-08-25) |
| fund_filings | `processed` | `0` en cola, `1` cargado en `fund_holdings`, **`2` no cargable — no reintentar**: el XML no está en disco o el fondo no está registrado. Sin el 2 el filing se recorre en cada corrida sin avanzar nunca, porque `sync_fund_filings` solo reintenta la accession más reciente de cada fondo. Medido 2026-11-06: **4.152 filings atascados** así (creada la semántica 2026-11-07) |
| order_trader | `sync_broker` | Si podemos creerle a la fila — **independiente de `status`** (creada 2026-08-29) |
| symbol_decision_history | `veces` / `primera_vez` | Repeticiones consecutivas colapsadas en la fila y arranque de esa corrida — `timestamp` es la última (creadas 2026-08-31) |
| diaria_performance | `Dividends` | Dividendo devengado en **fecha ex**, no cobrado. No cuadra contra el extracto IB del mismo mes |
| trazaplan | `costobase` | **Columna muerta** — se inserta en 0 y nada la actualiza. El costo base real es `tinversion` |
| symbol_decision_history | `dedup_key` | Parte estable de la decisión. **NULL = evento único, nunca se agrupa** (creada 2026-08-31) |
| incidencias | `dedup_key` / `veces` / `primera_vez` | Mismo mecanismo que `symbol_decision_history`, aplicado a las alertas. **`leida` es el borde del grupo** (creadas 2026-09-06) |
| incidencias | `notificado` | Último envío real a Telegram — el reloj de `renotify`, **independiente de la agrupación**: la fila sigue siendo una. **NULL = silencio infinito → notifica** (creada 2026-11-04) |
| fin_categories | `expense_class` | Clase del gasto: `fixed` + `variable` = costo de vida base del número de libertad financiera, `extraordinary` se promedia aparte. **NULL si la categoría no es gasto** (creada 2026-09-13) |
| fin_transactions | `billing_date` | Cierre del resumen que cobra la fila. Los KPIs agrupan por `COALESCE(billing_date, date)`, nunca por `date` sola. **NULL = la fecha del movimiento ya es la del cobro** (creada 2026-09-16) |
| fin_accounts | `tracked_since` | Desde cuándo la cuenta cuenta en el histórico de Finanzas: antes de esa fecha un mes vacío no es hueco de carga. **Default 2026-01-01 = piso del módulo**, no la apertura de la cuenta (creada 2026-09-16) |
| inversion | `conid` | Listado de IB (bolsa) donde **la cuenta** operó el ticker; se conserva tras la baja. **No es "el" conid del ticker**: el mismo ticker cotiza en varias bolsas (ENB en NYSE y TSE) |
| inversion | `deuda` | Deuda de **Binance para esa posición** (`debit USDT`). Stock y FCI escriben 0, así que `SUM(deuda)` **no es la deuda de la cartera** |
| ib_flex_trades | `exec_id` | execID de TWS — el **único** identificador que cruza contra `booktrading.idtrans`, y solo desde **2024-04-02** (creada 2026-09-21) |
| booktrading | `basico` | Costo medio de la posición **después** de ese hecho, calculado **solo con datos del libro**: el divisor es su propio `stock` y el total del que se descuenta es `basico * stock` de la fila anterior. El costo del broker no entra (corregido 2026-10-29). Solo lo consume Crypto manual; Stock lee el costo de IB |
| booktrading | `sell` | Cuánto del lote ya se consumió. **`cantidad - sell` es lo vivo solo si `activa = 'Y'`** — toda query que lea la columna filtra por `activa` (corregido 2026-10-30) |
| market | `consenso_suma` | Suma de los votos activos del Consenso. **NULL = no se emitió Señal** (menos de `MIN_VOTOS_SENAL = 3` votos con dato, tag `— S/D`). Un 0 ahí entraría al modelo Buy vía `load_consenso_features` como una Señal neutral **medida** (semántica 2026-11-07). **También es NULL en todo el universo** (`encartera` NULL): `refresh_consenso_tags` solo calcula la Señal de la cartera y la ex-cartera (Y y N desde 2026-11-23) |
| market | `encartera` | Si **esa cuenta** tiene posición viva del símbolo. La sube a `'Y'` `dividends_en_market_stock`; la baja a `'N'` `update_inversion`. **NULL = símbolo del universo que nunca estuvo en cartera** — 1.298 de 1.359 filas (semántica 2026-11-08) |
| market | `reingreso` | **`'N'` = ex-cartera que no queremos de vuelta**: `select_candidatos_ia` no la propone. **NULL = puede volver.** La pone siempre una persona, desde el menú de la columna Symbol del Screener (`set_reingreso`), y solo sobre `encartera = 'N'`. Recomprar la borra: `dividends_en_market_stock` la limpia en cada ciclo para lo que está en cartera (creada 2026-11-22, en uso desde 2026-11-23) |
| market | `reingreso_motivo` / `reingreso_update` | Por qué se puso la marca, escrito por quien la puso, y cuándo se puso **o se quitó**. Al quitarla el motivo vuelve a NULL y la fecha queda sellada (creadas 2026-11-22) |
| market | `sharesOutstanding` / `floatShares` | En Stock son acciones emitidas y float; en cripto (`categoriaActivo='C'`) son el `totalSupply` y el `circulatingSupply` del par. Se **reutiliza** la columna en vez de crear una de supply: es el mismo concepto de unidades existentes (semántica 2026-11-08) |
| market | `volume` / `averageVolume` | `bigint`, no `float`: son conteos como el supply y `float` es exacto solo hasta 2^24 — **28 filas de `volume` y 25 de `averageVolume` lo pasaban** (peor caso INTC 173.770.300 → ...304). **En cripto el volumen de Yahoo viene en USD, no en unidades** (semántica 2026-11-08) |
| market | `lastPrice` | En Stock sale de `currentPrice` de Yahoo; en cripto de `regularMarketPrice`, porque **`currentPrice` no existe en el `info` de un par** y leerlo habría escrito 0 (semántica 2026-11-08) |
| valoracion_historia | `consenso_tag` / `consenso_suma` | **Copia** de `market` el día de la foto, no un cálculo. Existe para `encartera` Y y N; **NULL en el resto del universo**, que no tiene Señal calculada (semántica 2026-11-23) |
| valoracion_historia | `eje_dividendo` | **0 = no paga**, es una nota medida. **NULL = sin dato**. No se promedian como lo mismo (semántica 2026-11-23). En la primera foto el 0 lo decidía el trailing de Yahoo, que viene en 0 para empresas que pagan: 194 filas en 0, y al menos 126 eran falta de dato o pagaban. **Desde el 2026-11-23 lo decide el historial** (`_paga_dividendo`, ver `categoriaActivo`) |
| valoracion_historia | `val_cobertura` | Cobertura del dividendo por ganancia o flujo. **NULL si es infinita** (nada lo cubre: la trampa queda en `val_motivos`) **o si no se mide** (sector exento, sin dividendo) (semántica 2026-11-23) |
| valoracion_historia | `trailingAnnualDividendRate` | `DEFAULT NULL`, **no el `'0'` de `market`**: en la foto un 0 significa "no paga" y "sin dato" queda NULL (semántica 2026-11-23) |
| valoracion_historia | `fx_balance` | Tipo de cambio `financialCurrency → currency` con que la foto convirtió `freeCashflow` y `totalDebt`. Lo baja `tipos_de_cambio` una vez por corrida. **NULL = misma moneda o sin tasa**: en los dos casos el componente no se convirtió (creada 2026-11-25) |
| valoracion_historia | `inst_ownership_pct` / `fh_buy_ratio` / `fh_sell_ratio` / `fh_total_value` / `new_entrants` / `full_exits` | **Copia** de `market` el día de la foto, como `inst_score` y `fh_count`. Es la única historia de los valores del 13F: `market` los pisa en cada corrida. Cada foto lleva **la regla del 13F vigente ese día**, así que un cambio de regla deja una fecha de corte. `fh_total_value` viene multiplicado por 1.000 hasta que se arregle `parse_13f_xml` (creadas 2026-11-28) |
| valoracion_historia | `fh_call_shares` / `fh_put_shares` / `delta_call_shares` / `delta_put_shares` / `insider_ownership_pct` / `inst_top_holder` / `inst_top_holder_shares` / `sharesOutstanding` / `analyst_rec` / `analyst_mean` / `analyst_count` / `targetHighPrice` / `targetLowPrice` / `grossMargins` / `ebitdaMargins` / `categoriaActivo` | **Copia** de `market` el día de la foto, igual que las de arriba: opciones del 13F, propiedad, analistas, márgenes y categoría. La lista vive en `_COLS_HISTORIA_EMPRESA` (`Modulos_Mysql.py`), compartida por la lectura y el insert. **Criterio: se guarda lo que no se puede volver a bajar**; precio, volumen y dividendos se reconstruyen desde Yahoo y no entran. Las cantidades de acciones van en `bigint`, como `volume` en `market` (creadas 2026-11-28) |

**`encartera` no se bajaba en el cierre normal de una posición, y el criterio de baja era el valor,
no las unidades** (2026-11-08). `update_inversion` tiene **dos** caminos de baja y hacían cosas
distintas:

| Camino | Cuándo se dispara | Bajaba `market.encartera` |
|---|---|---|
| `baja()` | el broker **deja de reportar** el símbolo — el cierre normal | **no** |
| el umbral dentro de `update()` | el broker sigue reportándolo con valor chico | sí |

Al vender toda la posición IB y Binance dejan de reportar el símbolo, así que entra por `baja()`:
el camino que no tocaba `market`. `audit_portfolio` tampoco la baja —solo borra ETF y deslistados,
y actualiza nombre y cusip—, así que **ningún código cubría el cierre normal**. Las 14 filas de
Stock que hoy están correctas en `'N'` vienen del **saneamiento manual del 2026-08-08**, no del
código. Hoy `baja()` emite el `UPDATE` de `market`.

**Y el umbral era `mrkprice * position < 5.0`, que confunde tres cosas distintas.** Da de baja una
posición viva cuando el precio no llegó —`mrkprice` en 0 produce valor 0, que es `< 5`—, y una
compra de menos de 5 USD nace de baja en el ciclo siguiente, porque el `insert` del mismo método
escribe `iactiva='Y'` sin mirar el umbral. Hoy el criterio es `position == 0`.

Medido antes del cambio: **ninguna** posición viva estaba bajo 5 USD en los tres vehículos —la más
chica de toda la cartera es CGPTUSDT con 32,09 USD y la más chica de Stock 61,80—, así que el
cambio no mueve ningún estado hoy. Las 55 filas bajo el umbral ya estaban en `iactiva='N'` y 54
valen exactamente 0. El efecto es hacia adelante.

**El dust queda vivo a propósito.** Un residuo de 0,1 unidad valiendo centavos ahora se ve como
posición abierta en vez de desaparecer: la posición existe y es mejor que se vea.

**Y el dust vivo heredaba el precio de otra fila** (2026-11-19). `update_inversion_crypto` copiaba
`mrkprice`/`open`/`dgyp` de `self.positions` vía `buscar_ticker`, pero `self.positions` solo carga
posiciones con `costobase > 5` y `buscar_ticker` sin coincidencia devuelve la **última** fila del orden en
pantalla. Con BTC último por dGyP, 7 tokens de polvo quedaron a 63.781 USD: +90K de UnP&L ficticio en el
KPI *UnP&L vs Capital* y en *Diversificación vs Activos*. Hoy, sin coincidencia, el precio sale de
`ticker_24hr`; sin par USDT, queda el costo medio, como en el alta. `buscar_ticker` sigue devolviendo la
última fila cuando `found` es False: quien lo llame tiene que mirar `found`.

**`inst_ownership_pct` e `inst_score` tenían dos escritores cada una, y ganaba el que corría último**
(2026-11-07). `sync_institutional` (Yahoo, 24h) y `sync_13f_scores` (13F, 24h) escribían las dos columnas
con significados distintos: `inst_ownership_pct` era el `heldPercentInstitutions` de Yahoo (0–1) o el ratio
propio `fh_total_shares / floatShares` (sin techo), e `inst_score` era el porcentaje de Yahoo o la fórmula
de 4 términos. Medido antes del arreglo: 1.152 filas con el ratio 13F, 133 con el porcentaje de Yahoo.

**El ratio propio se eliminó porque el numerador está mal, no el divisor.** El 13F agregado duplica
acciones —co-filers y custodios reportan las mismas— y no se puede deduplicar desde los filings. Medido:
GS sumaba 566,6M de acciones entre 3.375 fondos contra ~295M existentes → ratio **1,92** contra el
**0,765** real de Yahoo; PEO daba **18,95** contra 0,386. No es antigüedad de los filings (3.314 de los
3.375 fondos de GS filearon en 2026, aportan 566,3M de los 566,6M) ni duplicados de carga (0 filas
duplicadas en `fund_holdings`). Con el `floatShares` correcto de Yahoo —298.213.315— el ratio queda en
1,90: igual de absurdo.

Hoy `sync_13f_scores` **lee** `inst_ownership_pct` de la fila para su término del 40% y no la escribe;
`sync_institutional` dejó de escribir `inst_score`. Efecto: el score baja en los 46 símbolos donde el
ratio pasaba de 100%. **El orden importa** — `sync_institutional` primero, `sync_13f_scores` después,
o el 40% calcula en cero.

**Y el orden no estaba garantizado por nada: hoy se verifica** (2026-11-10). Los dos son
`@wait_rate(86400)` independientes, pero **`Agente_13FScores` lleva `ventana=(0, 6)` y el de ownership
no**, así que la hora del ownership deriva cada día y tarde o temprano cae dentro de esa franja. Medido
el 2026-11-07: `inst_update` quedó en 09:30 y `market.timestamp` en 14:04 → **1.172 de 1.294 scores**
calculados contra el ownership del día anterior, sin que ninguna columna diga contra qué versión del
otro dato se calculó.

**La marca de “última corrida de ownership” ya existía: es el `last_run` que `wait_rate(persist=True)`
escribe en `tmp/agents_schedule.json`.** No hizo falta columna nueva. `sync_13f_scores` lee
`Agente_InstitucionalScore` de ese JSON y mide la antigüedad:

| Antigüedad del ownership | Qué hace |
|---|---|
| ≤ `_OWNERSHIP_FRESCO_H` (24 h) | calcula normal — el dato es de este ciclo |
| 24 h a `_OWNERSHIP_TOPE_H` (48 h) | **difiere: no escribe nada** y loguea a WARNING. El turno se pierde |
| > 48 h | **calcula igual** y loguea a ERROR, con la nota `OWNERSHIP VENCIDO` en el log del agente |

**El tope de 48 h no es prudencia genérica: sin él 37 símbolos quedan sin score para siempre.** De los
**1.185** con `fh_count > 0`, **37 tienen `inst_ownership_pct` NULL o 0** porque Yahoo no se lo
devuelve nunca — AL con 524 fondos, SEE 509, NSA 446, TGNA 388. Diferir sin techo los deja fuera de
forma permanente, que es peor que el desfase que la guarda arregla: hoy esos 37 sí tienen score, con
el término del 40% en cero (AL = 1,2836).

**El diferimiento cuesta 24 h, no menos** — la `ventana=(0, 6)` le da al score una sola oportunidad
por día. El costo es bajo igual: un `inst_score` NULL se lee como `0.0` (`Class_Screener.py:1965`,
`inst_score or 0.0`) y **no entra a los 7 votos del Consenso**; solo apaga el `Inst Señal` de la
ventana de cartera. Un día sin score no inyecta un voto falso.

**Si el JSON no se encuentra, no difiere.** `read_json_tmp` devuelve `{}` ante cualquier error, así
que `ts_own` queda en 0 y la guarda no se aplica — ante la duda se calcula, nunca se bloquea el
pipeline por no poder leer una marca. Verificado: con el cwd de la app el JSON trae las 41 claves y
`Agente_InstitucionalScore` = 2026-11-09 18:06 (18,7 h → calcula).

`floatShares` sigue descargándose para la Rotación del Screener, pero **ya no es divisor de nada**: está
poblado en solo 30 de 1.361 filas de `market` y 1.241 caen al `sharesOutstanding`.

**`categoria_update` — por qué existe.** `Agente_DividendStatusScreener` ordenaba los ex-cartera por
`lastPrice DESC` con `LIMIT 150`, así que repetía siempre los mismos 150 símbolos más caros y dejaba
~1170 sin recalcular nunca. Caso testigo: `C` (Citigroup) quedó en `'I'` con la traza congelada en
2024 (precio 57.67) mientras cotizaba a 132.95, donde corresponde `'S'`. Ahora la selección ordena por
`categoria_update ASC` (NULL primero) y el agente corre cada 3 días → los ~1320 ex-cartera rotan
completos en ~27 días. La sellan los dos caminos que escriben categoría:
`sync_dividend_status_screener()` (ex-cartera) y `dividends_en_market_stock()` (en cartera).
El comentario de la columna en MySQL repite este motivo — `SHOW FULL COLUMNS FROM market`.

**Regla: una descarga vacía nunca degrada `categoriaActivo`.** Ambos caminos reescribían la categoría
en cada corrida y bajaban a `'N'` cuando Yahoo no devolvía dividendos, mandando activos `'I'`/`'S'` al
universo de GainsCapture (que solo debe tomar `'N'`). Hoy la categoría solo se escribe si hay dato
real; si no lo hay se conserva la vigente y solo se asigna `'N'` a símbolos que aún no tienen ninguna.
Que no pague sí escribe `'N'`: es un hallazgo, no un fallo de descarga. Hasta el 2026-11-23 lo decidía
`trailing_annual == 0`; ver la reversión abajo.
La fecha, en cambio, se sella **siempre** — un símbolo que falla debe irse al final de la cola o los
fallos repetidos bloquean la rotación.

Desde el 2026-11-23 la misma regla cubre una valoración que no decide. Si la traza es corta o el dividendo es
incoherente, `valoracion()` devuelve `categoria` `None`, y eso se trata igual que una descarga vacía: se conserva la
vigente.

**Revertido el 2026-11-23: el `trailing_annual == 0` de Yahoo no es un hallazgo.** Yahoo devuelve `0.0` escrito
para empresas que pagan: BDX, con `dividendRate` 4,24, y ERIC, con 0,32. ASH lo devuelve en 0 de forma
intermitente. Con esa regla había **56 ex-cartera que pagan clasificadas `'N'`**, ninguna en cartera. Detalle y
lugares en `Doc/plan-valoracion.md` § 9.3.

**Cerrado el mismo día: si paga lo decide el historial.** `_paga_dividendo(traza, dividendRate)`
(`AppValuations/valoracion_radar.py`) es el único criterio. Lo usan la categoría (`valoracion()`) y el eje Dividendo
de la foto semanal:

| Historial | `dividendRate` | Resultado |
|---|---|---|
| Sigue pagando: 12 meses, este año o el anterior (`_sigue_pagando`) | cualquiera | paga |
| Sin pagos recientes | vacío o 0 | `'N'` y eje 0 |
| Sin pagos recientes | > 0 | no decide: se conserva la vigente y el eje queda NULL |
| Sin traza | — | no decide |

El trailing ya no decide si paga en ningún camino. Se sigue guardando en su columna, y en la prueba de cobertura
entra como dividendo de respaldo cuando falta `dividendRate` y las monedas coinciden.

Para que el criterio funcionara hubo que cambiar tres cosas más:

- **La traza no tenía los años sin pago del final.** `serie_rendimiento_anual` agrupa por año los pagos que hay. Por
  eso quien dejó de pagar en 2023 tenía el año anterior con pago y "sigue pagando" daba True. Hoy los años hasta el
  anterior entran con 0. Los huecos del medio ya entraban en 0.
- **La traza vacía se guarda cuando decide `'N'`.** La foto semanal lee de `market` sin descargar: sin traza el eje
  quedaría NULL en vez de 0.
- **El lazo de cartera de `DashMain` exigía `dividendYield`.** Yahoo lo omite en quien no paga, así que esas
  posiciones nunca recibían categoría ni traza. Hoy exige `quoteType`. Medido antes del cambio: 15 posiciones de
  Stock sin traza y con trailing 0.

El efecto aparece en la corrida siguiente de cada camino: la cartera en el ciclo del panel, la ex-cartera con la
rotación de `categoria_update` (unos 27 días). Hasta que les llegue la rotación, las 63 filas del universo sin traza
y con trailing 0 pasan del eje 0 a NULL.

**`categoriaActivo = 'C'` — un par cripto necesita marca propia porque el default es la peor casilla**
(2026-11-08). La etapa 4 de [[plan-market-crypto]] le da fila en `market` a los 12 pares de cartera, y
la columna es `char(4) NOT NULL`: no hay "sin categoría". Lo que había que evitar es el default —
`MarketScreen.insert` escribe `'N'` cuando la categoría no viene en `upd` (`Modulos_Mysql.py:2068`), y
`'N'` es justo la categoría que consume GainsCapture, así que el par nacía en la peor casilla posible.
`'C'` sigue el criterio **ya vigente** de `'X'` para ETF: la columna mezcla tipo de activo con
valuación desde antes, no es un criterio nuevo.

**Los filtros son listas negras, así que `'C'` no excluye nada por sí sola** — hay que agregarla query
por query. Tres la necesitaban y tres no:

| Query | Decisión |
|---|---|
| `select_screener_ex_cartera` | **se agregó** — alimenta `Agente_DividendStatusScreener`, que le calcularía una categoría de dividendos al par y **pisaría la `'C'`** |
| `load_symbols_needing_fundamentals` | **se agregó** — cripto no tiene `country`/`sector`/`industry` en Yahoo, así que se seleccionaría en cada corrida y nunca completaría |
| `select_top_marketcap` | **se agregó** — competiría con las acciones en el mismo ranking de marketCap |
| `load_cartera_inst` | se deja, y ahora **se pide la `'C'` a propósito**: es la fuente de la ventana Señal Cripto. Hasta el 2026-11-09 se documentó acá como `load_consenso_cartera`, **un método que no existe** |
| `select_candidatos_ia` | se deja — exige `consenso_suma >= n`, que en cripto es NULL |
| dict de rotación/ownership | se deja — inocuo |

**La Rotación de cripto no puede dividir por el supply: el volumen de Yahoo está en USD.** Es el mismo número
que `volume24Hr`, y `volume / marketCap` es exactamente el `volume24HrMarketCapPercent` del propio `info`
(verificado en BTC). Dividir USD por unidades daba BTC **831** → `⚡ EXTREMA` permanente. Por eso
`rotacion_tag()` tiene rama propia que divide por `marketCap`, **y los umbrales también son propios**: los 17
pares medibles del
2026-11-08 caen entre **0,0111 (BTC) y 0,2441 (FDUSD)**, o sea los 17 en `— BAJA` con el corte 0,3 de las
acciones. Los cortes `0,20 / 0,10 / 0,04` reparten 2/3/3/9.

Dos de los 19 pares **no tienen perfil en Yahoo**: `CHIPUSDT` (`quoteType` NONE, 0 de 10 campos) y
`AIGENSYNUSDT` (404, `Quote not found for symbol: AIGENSYN-USD`). El `.get()` sin default más el salto de
`None` los deja **NULL, no 0** — una descarga vacía no degrada el dato. **Punto de atención:**
`audit_portfolio` **borra de `market`** las filas cuyo `quoteType` es falsy o `"NONE"`; hoy corre con la
cuenta de Stock, así que los pares de `B0000001` quedan fuera de su alcance, pero la exposición es real si
alguna vez corre con una cuenta de cripto.

`_get_pendientes_query`, `_DIV_CATS` (`Class_Screener.py:1070`) y el gate del gráfico de dividendos
del popup (`Class_customer.py:5167`) **no se tocaron**: los tres matchean por lista blanca
(`'X'` o `I`/`S`/`N`), así que `'C'` queda afuera sola — y eso es lo correcto en los tres casos.

**`trazaplan.costobase` no se usa — el costo base del paso es `tinversion`.** `insert_trazaplan()`
la escribe literalmente en `0` y ningún camino la actualiza después; los valores que traen las filas
viejas vienen de un camino que ya no existe (meta 5 y meta 6 comparten el mismo 43984.9). El dato vivo
lo escribe `update_plan()` en `tinversion`.

Importa porque dos consumidores la usaban como "¿esta fila tiene datos?": la tabla del plan
(`Class_gestion.py`) y `chart_trazaplan()`. Con eso el paso en `Ejecucion` —el año fiscal en curso—
se veía vacío y sin barra en el gráfico **los doce meses**, aunque `update_plan()` le estuviera
acumulando el extracto en cada cierre. Corregido 2026-09-02: ambos filtran por `tinversion`.

No se borró la columna: las filas `Cumplido` históricas la traen con dato y nadie verificó qué
significaba ese número. Se marca muerta y no se lee.

**`order_trader.sync_broker` — status dice qué contestó el broker, sync_broker si le llegamos a preguntar.**
Son dos preguntas distintas y estaban en una sola columna. `status` traduce al broker
(`Submitted`/`Filled`/`CANCELED`); `sync_broker` dice si la fila refleja algo confirmado.

| Valor | Qué pasó | Cómo lo trata el gate |
|---|---|---|
| `OK` | El broker devolvió `id_order` — la fila es fiable | Según `status`, como siempre |
| `SIN_CONFIRMAR` | La orden salió pero el broker no devolvió `id_order` | **Cuenta como comprometida**, sin mirar `status` |
| `HUERFANA` | Se buscó en el broker y no apareció tras el plazo de gracia | Deja de contar |

Existe por el gate cruzado H5. `qty_comprometida_sell()` suma las SELL vivas de `order_trader` antes
de que Preservation o GainsCapture emitan, así que la tabla tiene que ser el censo completo de lo
comprometido. No lo era: el camino `[STATE-PRESERVED]` de `_preservation_run_vehiculo()` manda el STOP
a IB **antes** de escribir la fila, y cuando el `order_id` no volvía no escribía nada. El STOP quedaba
vivo en el broker e invisible para el sistema — un fantasma que el gate no veía y contra el que
GainsCapture podía vender las mismas acciones.

No se resolvió con `status` para no mezclar dos semánticas: un `status` inventado ("PENDIENTE") mentiría
sobre lo que dijo el broker, que es justamente lo único que `status` debe decir.

`SIN_CONFIRMAR` cuenta como comprometida a propósito: ante la duda el gate bloquea de más, nunca de
menos — perder una venta es barato, comprometer acciones que no existen es lo que H5 existe para evitar.
`resolve_unconfirmed_orders()` (`Modulos_Mysql.py`, llamada desde `Agente_SyncOrders` cada 300s) la
resuelve contra el broker del vehículo. No puede cruzar por `clientOrderId` — ese es el dato que falta,
y por eso `sync_orders_from_ib()` nunca la encuentra —, así que cruza por símbolo y precio de disparo,
igual que el reintento `[RETRY-OK]`. Tras una hora sin aparecer la marca `HUERFANA`: el broker publica
la orden apenas la acepta, así que no estar significa que nunca entró **o** que ya se ejecutó. Los dos
casos no se distinguen sin consultar ejecuciones y para el gate dan lo mismo — en ninguno quedan
acciones comprometidas hacia adelante. Se loguea a ERROR porque el segundo caso sí importa para la
auditoría.

**Corregido el 2026-09-07 — antes solo servía a Stock.** Se documentaba que el método "resuelve contra
IB" y que el disparo se reconstruía desde `price` como `stop * 0.99`. Las dos cosas dejaron de valer:

- Consultaba `ib_client.get_preservation_stops()` en duro y se lo llamaba **solo desde la rama IB** de
  `Agente_SyncOrders`, con la `account` de Stock. Una fila de Crypto ni siquiera entraba en el
  `SELECT`: no se confirmaba, no llegaba a `HUERFANA`, y el símbolo quedaba comprometido de forma
  permanente para Preservation y para GainsCapture. Hoy `Class_ApiBinnace` implementa el mismo
  `get_preservation_stops()` que IB —{symbol, order_id, stop_price, status}— y el método recibe
  `client` y `vehiculo`, sin saber contra qué broker cruza.
- La reconstrucción `price / 0.99` daba por hecha una holgura fija. Con `stop_limit_pct` configurable
  por vehículo (`parameters.preservation`) el cálculo queda mal apenas se afina el parámetro, y mal
  hacia atrás para las filas ya escritas. El disparo sale ahora de `json_detalle.resultado.stop_final`,
  que es el valor exacto que se envió; las filas viejas sin ese dato caen al cálculo anterior. La
  tolerancia pasó a relativa (0,5%) — un margen fijo de centavos no significa lo mismo en una acción
  de 700 que en una cripto de 0,0004.

El comentario de la columna en MySQL repite este motivo — `SHOW FULL COLUMNS FROM order_trader`.

**`diaria_performance.Dividends` es devengo en fecha ex, el extracto IB es caja.** Los dos números
son correctos y no cuadran entre sí: comparar el mes contra el mes da ~40% de desvío y parece un
agujero de datos. Medido sobre julio 2026 — ex-dividendos de julio **123,56**, pago IB de julio
**204,41**; ex-dividendos de **junio** **209,14** contra ese mismo pago: **2,3%**. El desfasaje es el
lag ex-date→payment, típicamente el mes siguiente.

La fecha ex es la que corresponde acá: yfinance la devuelve así y es donde cae el precio. Acreditar el
dividendo en fecha de pago dejaría la serie con un pozo sin contrapartida el día ex y un salto
injustificado semanas después — el retorno total del período quedaría igual, pero ninguno de los dos
días diría la verdad.

**No se reconcilia contra el extracto sin desplazar el mes.** Una purga y reconstrucción completa del
tramo (`AppTest/run_rebuild_diaria_cartera.py`, `accion="cartera"`) devolvió exactamente los mismos
123,56: no había nada roto que arreglar. El residuo de 4,73 sobre el mes desplazado queda sin
atribuir — candidatos: retención en origen de los ADR (TU, BABA, ABEV, PBR) o un ex-date de junio que
paga en agosto. Se cierra con el detalle por símbolo del extracto, no con más reconstrucciones.

**`symbol_decision_history.veces` — la tabla contaba turnos del agente, no hechos.** En modo
`SUPERVISADO` GainsCapture propone y espera autorización, así que repite la misma recomendación
en cada turno: 16 de las 64 filas acumuladas eran "vender clase 100%" sobre ADAUSDT del mismo
día. Consolidando, quedaron **9 filas**.

`dedup_key` la arma el que llama con la parte estable de la decisión (`accion|escenario`,
`stop|urgencia`) porque el `mensaje` trae el ROI del momento y la prosa de Claude, que cambian
siempre. Los tags de acción real (`ENVIADA`, `FILLED`, `EXIT`, `CANCELLED`) no la pasan: cada
orden es un hecho único.

Una corrida se cierra cuando cambia la decisión **o cuando aparece una orden nueva en
`order_trader`, la haya emitido el agente o no** — BTG se vendió a mano el 25/08 mientras el
agente seguía recomendando vender, y sin ese corte la fecha "hasta" se estira por encima de una
decisión ya tomada. Los comentarios de las columnas en MySQL repiten este motivo.

**`incidencias` — el panel de Alertas estaba inutilizado, no solo ruidoso.** Medido el 2026-09-06:
1870 filas, **1794 pendientes**, ~30 por día. `⚠️ IB Gateway caído — reconectando en 30s` sola era
**1238 (66%)**. Como `get_incidencias` lee `LIMIT 200`, **181 de las 200 filas visibles eran esa
línea**: se veían 5 hechos distintos y ~1594 incidencias pendientes no se renderizaban nunca.
Consolidando quedaron **72 pendientes** — 6 agrupadas y 66 hechos únicos que antes estaban tapados.

`dedup_key` la arma el emisor con la parte estable del hecho (`ib_gateway_down`, `ntp_drift`,
`fci_blocked`). El `msg` no sirve de clave: lleva el dato del momento —los ms de deriva NTP iban en
el texto y habrían generado 30+ grupos para un solo hecho—, así que el mensaje que se conserva es el
**último**, no el primero: qué banco está bloqueado hoy dice más que cuál lo estaba en julio.

**`leida = 0` es la condición de agrupamiento, y por eso `leida` es el borde del grupo.** Marcar la
fila leída cierra la corrida: la próxima aparición abre fila nueva y **vuelve a notificar por
Telegram**. Es lo que hace que "leída" signifique *ya me hice cargo* y no *no me lo muestres más*.
Mientras la fila sigue pendiente, la repetición suma en `veces` y **no se reenvía a Telegram** —
`add_alert()` corta antes de encolar; el estado ya está reportado. **Matizado el 2026-11-04:** eso
vale mientras el emisor no pase `renotify`, que sigue siendo el default; con `renotify` el aviso
vuelve a salir pasado el plazo y sin abrir fila nueva (ver abajo).

El único punto de entrada es `DataHub.add_alert()` → `BDsystem.insert_incidencia()`, que devuelve
`(id, veces, notificar)`. Un hecho único —una orden, un repago— va sin clave y nunca se agrupa.

**`add_alert(registrar=False)` manda el mensaje y no deja fila** (2026-09-22). Es para reescribir en
el chat un hecho **ya registrado** cuyo texto cambió — el refresco de una propuesta de GainsCapture,
que reemite el precio del momento. `dedup_key` no sirve para eso: agrupa bien en la tabla pero corta
el envío cuando `veces > 1`, que es justamente lo que hay que actualizar. Consecuencia a tener
presente al contar filas: un mensaje del chat puede no tener incidencia propia.

**`renotify` separa notificar de agrupar** (2026-11-04). El agrupamiento arregló el panel y dejó muda
la alerta: `ib_sso_expired` quedó pendiente desde el 2026-10-23 y acumuló **862 caídas con un solo
aviso**; `ib_gateway_down` 516 desde el 08-09; `fci_blocked` 1195 desde el 24-07. Reiniciar la app no
reabre el canal — el reenvío del arranque busca `enviado_tg=0` y esas filas ya estaban en 1 —, así
que el silencio sobrevivía a todo menos a marcarlas leídas a mano. Para un estado que va y vuelve
*"ya te avisé"* no es la pregunta; la pregunta es *"¿hace cuánto?"*.

Con `renotify=<segundos>` la repetición sigue siendo **una sola fila** y sigue sumando en `veces`,
pero vuelve a salir por Telegram si el último envío real fue hace más de ese plazo. El plazo se mide
contra `notificado`, que vive en la BD: a diferencia del throttle en memoria que tenía `DashMain.py`
—eliminado en el mismo commit— **sobrevive al reinicio**. `notificado IS NULL` cuenta como silencio
infinito y notifica: ante la duda se avisa de más, nunca de menos. Lo mide `TIMESTAMPDIFF` **dentro
de MySQL**, no restando `datetime.now()` — el servicio corría en UTC−4 (Venezuela) con Windows ya en
UTC−3, así que mezclar relojes regalaba 3600 s exactos y `renotify=3600` habría renotificado siempre.
El desfase se cerró el mismo día (`SET PERSIST time_zone='-03:00'`, desvío 3600,9 s → 0,4 s), pero la
regla queda: **el que sella la fecha y el que la mide tienen que ser el mismo reloj.**

**Y habilitó `dedup_key` donde antes no se podía poner.** La propuesta de GainsCapture se emitía sin
clave a propósito: agrupar cortaba el envío y el usuario tiene que poder autorizarla. Con `renotify`
esa objeción desaparece — FIRY había abierto **41 filas** entre el 22-09 y el 03-11 por re-evaluarse
~1 vez por día, todas el mismo hecho.

**`inversion.divisa` / `inversion.factor_cambio` — son el recibo, no el pendiente.** La tabla
`inversion` guarda **siempre USD**, para todos los vehículos. Los KPI del panel (Total dGyP, Total
Inversión, UnP&L, Deuda) suman entre vehículos sin mirar la moneda, así que un vehículo que
escribiera en moneda nativa contaminaría el consolidado sin que nada lo detecte.

`divisa` y `factor_cambio` registran la conversión **ya aplicada** — sirven para reconstruir el valor
nativo cuando la UI lo necesita (la pestaña Ars multiplica por `factor_cambio` para mostrar pesos).
**No** son "lo que falta aplicar": multiplicar de nuevo al consumir duplica la conversión.

La conversión vive en `posicion_a_usd()` (`Modulos_Utilitarios.py`), que cada `struct_positions_*`
llama antes de devolver la posición. Antes cada vehículo dividía por su factor a mano — BBVA.ARS lo
hacía bien, pero nada obligaba a que un vehículo nuevo se acordara. `factor_cambio = 0` marca una
fila que quedó en moneda nativa por falta de tasa (queda loggeada, no pasa silenciosa).

**`inversion.dgyp` es siempre el total diario de la posición** (corregido 2026-08-26). Hasta ese
día BBVA.ARS escribía el delta **por unidad** — `struct_positions_fci()` hacía `mrkprice - open` sin
multiplicar por `position` — mientras Stock y Crypto escribían el total. Con eso `SUM(dgyp)` →
`total_ganancia_dia` de `get_totales_inversiones()` sumaba dólares con dólares-por-cuotaparte y no
significaba nada; el consumidor es `Class_Analisis.py:1411`. El panel KPI no se veía afectado porque
usa `DataHub.manager_GyP[vehiculo]["dGyP"]` y el camino ARS multiplicaba por `position` en
`change_a_ARS()` antes de publicarlo.

Hoy `struct_positions_fci()` devuelve `(mrkprice - open) * position` y `change_a_ARS()` acumula
`keys["dgyp"]` directo. Efecto visible: la cabecera de la pestaña Ars muestra el dGyP total en pesos,
no la suma de deltas por cuotaparte. Las filas viejas se corrigen solas — `update_FCI_en_positions()`
reconstruye la posición en cada ciclo.

**El `dgyp` del panel de Stock tenía tres escritores con tres fórmulas, y dos se pisaban cada 60 s**
(2026-11-10). El síntoma era que el número daba saltos grandes y casi nunca coincidía con la app móvil
de IB:

| Escritor | Fórmula (al diagnosticar) | Referencia |
|---|---|---|
| websocket `procesa_stock` (`DashMain.py:424`) | `change * stock` | **campo 82 de IB** = last − cierre anterior |
| `update_inversion_stock` (`DashMain.py:1561`) | `(mrkprice − open) * position` | **`open` del día, de Yahoo** |
| fallback sin auth (`DashMain.py:3014`) | `(last − xopen) * qty` | el `open` que dejó el último escritor |

**La cifra de la app móvil es el campo 82** — IB lo llama *Change* y es contra el **cierre anterior**.
El camino de portfolio usa el **`open` del día**, así que difiere en el **gap de apertura × cantidad**;
y ese `open` sale de `yf_activo.get("open", 0)` vía `CacheHut`, que puede traer el de un día previo.

Lo que destapó el caso fue `bdb57a9` — el arreglo de la cantidad congelada tras una compra. La línea
1561 ya existía, pero su `p` sólo iba a la BD; el commit agregó la llamada a
`update_symbol_en_positions`, que **escribe 13 campos, no sólo la cantidad**. Con eso cada ciclo de
`api_vehiculo_iteractive` pisaba el panel con la fórmula 2 y cada tick lo devolvía a la 1: el panel
alternaba entre dos números distintos. No rompió el dGyP — le conectó al panel una segunda fórmula que
ya estaba mal.

Hoy `update_symbol_en_positions(struct, solo_portfolio=False)` separa los dos dueños. Con
`solo_portfolio=True` —el único llamador que lo pasa es el camino de portfolio— los campos de precio
(`mrkprice`, `open`, `dgyp`) **quedan en manos del websocket** y no se pisan; `mktvalue`,
`unrealizedpnl` y `retorno` **sí se recalculan**, con el precio que ya tiene la fila, para que una
compra mueva el valor sin esperar un tick. El `mrkprice` del portfolio entra sólo como respaldo
(`position.get("mrkprice") or struct["mrkprice"]`), para la fila que todavía no recibió ningún tick.
Es la regla que ya estaba escrita en el comentario del propio websocket: *la cantidad y el costo son
datos de portfolio, no de precio*.

El KPI del panel se arregla con esto: `header_panel()` suma `position["dgyp"]` de `self.positions`
hacia `DataHub.manager_GyP[vehiculo]["dGyP"]`.

**Y el `inversion.dgyp` de la BD pasó a medirse contra el cierre anterior, el mismo día.** La fórmula 2
es la que persiste la columna, así que `SUM(dgyp)` → `total_ganancia_dia` de `get_totales_inversiones()`
**no era el P&L diario de IB**: le sobraba o le faltaba el gap de apertura. Medido sobre las 41
posiciones de Stock antes del cambio: el guardado era **−248,62**, que coincide **exacto** con el
recálculo contra el `open` —un solo escritor, coherente—, mientras contra `previousClose` daba
**−385,40**: **136,78 USD** de desvío. El caso más grande es VALE, **−3,71** contra **−35,64**.

El dato ya estaba en memoria: `yf_activo` trae `previousClose` y `get_dividends_yfinance` ya lo leía,
así que el cambio **no agrega descargas ni consultas**. La cascada es `previousClose → open` porque un
0 se lee como *no se movió hoy*, que es peor que la base menos exacta — medido: **3 posiciones**
(XIFR, MPT, BTG) tenían el `open` en 0 y por eso su `dgyp` guardado era **0,00 siempre**.
`p["open"]` conserva su significado; lo único que cambió es la base del `dgyp`.

**Reversión anotada — la reserva que frenaba el cambio era falsa.** Se dejó escrito que movía "un
número que se compara contra histórico". No hay tal histórico: `inversion` tiene **114 filas y 114
tickets distintos, 0 duplicados**, y el `timestamp` de todas estaba a minutos de la medición — es la
**fila viva** de cada posición, reescrita en cada ciclo. La serie diaria vive en `diaria_performance`.

**Punto de atención — el fallback sin auth sigue en la base vieja.** `DashMain.py:3028` lee
`position.get("open", 0)` de la fila en memoria y `inversion` no tiene columna de cierre anterior. Solo
corre cuando IB no está autenticado; no se tocó. Scripts de la medición:
`AppTest/diag_inversion_dgyp.py` y `AppTest/diag_dgyp_gap.py`.

**Matizado el 2026-11-20 — el respaldo lo decide el socket, no la sesión.** El precio de Stock tiene dos
caminos: con el socket de IB vivo lo pone cada mensaje (`procesa_stock`); sin él, `ib_offline_sync` baja
yfinance cada 5 min y `update_widget` lo aplica cada segundo. El que elegía entre los dos era
`IClient.authenticated`, que **solo `create_session()` pone en True y nada vuelve a False** (el tickle
corre sobre otra instancia de `IB()`). Arrancar sin IB funcionaba; **una caída de IB durante el día
dejaba el panel congelado** sin pasar nunca a yfinance. Hoy los dos puntos (`schedule_ib_offline_sync` y
`update_widget`) miran `DataHub.ws_stock_connected`, que baja al terminar `websocket_loop` — y el watchdog
lo termina tras 5 min sin `smd+` con el mercado abierto. El resultado del respaldo sale por
`IBroks_Client` con los símbolos sin precio: por `ClassMyOrders` (en ERROR) no llegaba a ningún log, y el
11-20 no se pudo saber si había corrido.

**Corregido el 2026-11-23 — `solo_portfolio` no cubrió el dividendo, que también tenía dos escritores con
unidades distintas.** La columna *Dividendos* del panel es el **total anual de la posición**: acciones ×
dividendo anual por acción. El websocket lo manda así (`amount_div * stock`), pero el camino de portfolio
pasaba `p["dividendo"]`, que es **por acción** (`dividendRate`). Desde `bdb57a9` cada ciclo de 60 s lo
escribía en el panel, y `b647c72` protegió `mrkprice`/`open`/`dgyp`, no el dividendo. Efecto: la columna
alternaba entre las dos unidades, y **sin socket quedaba fija en la de por acción** (CCI 4,25, DLR 4,88, MPT
0,36, BTG 0,08), que parecía un dividendo desaparecido. Desde el 11-20, con el respaldo de yfinance, eso es
todo el tiempo que IB está caído. Hoy el llamador pasa `pos["dividendo"] * pos["position"]`.

`p["dividendo"]` **sigue siendo por acción a propósito**: lo leen `amount_div` (que el websocket multiplica)
y `update_inversion`, que en Stock persiste `dividendo * position` (`Modulos_Mysql.py:4507`). Pasarlo al total
en origen duplicaría la multiplicación en los dos.

**Corregido el 2026-11-24 — el dividendo de un ETF dependía de un precio de Yahoo que puede no venir.** En un ETF,
`get_dividends_yfinance` calcula `previousClose * dividendYield`. El `info` que `ts_yfinance_symbol` guarda en
caché toda la sesión puede venir sin campos de precio. En la corrida de las 00:37 del 2026-11-24, 10 de las 41
posiciones de Stock venían sin `open`, `previousClose` ni `exDividendDate`, pero con `quoteType`, `dividendYield`
y `dividendRate`: BABA, T, SNDL, SWK, CIG, TLT, BBAI, MPT, BTG y RIO. Las acciones no perdieron el dividendo,
porque lo toman de `dividendRate`. TLT sí, porque el ETF es el único caso que lo calcula con el precio. Su fila de
`inversion` quedó con `dividendo` en 0. Hoy, si falta `previousClose`, se usa el `mktPrice` de IB, que está
siempre y viene en la misma moneda.

- **El cálculo del ETF no cambió.** Es el mismo desde `DashMainV9_ia.py`: el trailing solo filtra a las acciones,
  nunca entró en el ETF.
- **El trailing tampoco sirve como respaldo para TLT.** Yahoo informa 2,152, mientras que el historial de 12 meses
  suma unos 3,9 y yield × precio da 3,877.
- **Sin IB el dividendo ya no depende de la BD.** En modo Offline el ciclo de portfolio no corre y el arranque
  carga `inversion.dividendo`, así que un 0 guardado quedaba en pantalla hasta que volviera IB. El cálculo pasó a
  `TickerInfo.dividendo_yfinance` (`Class_customer.py`), y lo usan los dos caminos: el ciclo de portfolio y
  `ib_offline_sync`, que cada 5 minutos ya bajaba el precio y el `info` de Yahoo. Sin IB usa el precio que acaba de
  bajar, y si el `info` no trae `quoteType` conserva el valor de la BD. El cálculo offline queda en memoria, igual
  que el precio; la BD la escribe el ciclo con IB.
- **La ventana *Diversificación vs Performance Sector* no se arregla con esto.** Lee de `market`, y
  `audit_portfolio` borra los ETF de esa tabla, así que TLT siempre salió en 0 ahí.

**`inversion.conid` es el mercado donde operó la cuenta, no una propiedad del ticker** (2026-09-16). La
compra de un símbolo fuera de cartera tomaba el primer resultado de la búsqueda de IB, que es difusa y no
trae `currency`: ENB salió en Toronto (TSE, en CAD) antes que en NYSE, y BIL devolvía BHP antes que el ETF.
El filtro anterior por `currency == "USD"` nunca coincidía por eso mismo. Hoy la compra lista los mercados
con el ticker exacto (`IB.get_listings()`, EE.UU. primero) y el usuario elige; el `conid` guardado para esa
cuenta va primero, marcado "— ya operado" (`_conid_guardado()` en `Class_customer.py`), aunque IB ya no lo
liste con ese ticker (MPW hoy es MPT). Por eso `select_inversion()` filtra por `account` cuando la recibe:
sin cuenta devolvía la fila de cualquier cuenta. La orden (`place_OrderStock`) usa el mismo `conid` guardado
antes de ir a buscar a IB.

**Matizado el 2026-10-14 — en FCI `conid` es el `codCAFCI`.** Las 16 filas `BBVA.ARS` lo traen poblado y 15
coinciden con `otros_activos.idcrypto`; no hay bolsa ni listado de por medio. Importa porque el padrón CNV
**renombra fondos manteniendo el código**: cafci 816 fue `FBA Renta Fija Plus - Clase A` hasta el 2026-06-08
y `FBA Renta Fija Pesos Plus I - Clase A` desde el 2026-06-09. El nombre es inestable por diseño del padrón,
el código es la identidad. `booktrading` no tiene columna equivalente — ahí el fondo se identifica por
`simbolo`, el nombre que manda el banco, así que un rename parte la cadena de costo en dos símbolos y nada
lo detecta. Detalle en `10-Memoria/state-bbva-ars.md`.

**`inversion.deuda` es el `debit USDT` de esa posición en Binance — no la deuda de la cartera** (2026-09-21). La
escribe `update_inversion()` desde `keys["deuda"]`, y el único camino que le pone algo distinto de 0 es el de Crypto
(`on_message_binance_websocket()` y el ciclo de posiciones, ambos en `DashMain.py`). El de Stock
(`api_vehiculo_iteractive()`) escribe `0` y FCI también, así que **el margen de IB no figura en ninguna fila**.

Importa porque `SUM(deuda)` parece la deuda total y no lo es: el bloque PROGRESO de Finanzas restaba esos 411 USD
cuando la deuda real era 6.900 (IB 6.462 + Binance 410), inflando el capital propio en ~6.500. La deuda consolidada
se lee de `DataHub.manager_GyP[vehiculo]["Debit"]`, la fuente de la barra `Deuda Total`, que `kpi_snapshot` persiste
cada 30s en `stock_debit` y `crypto_debit` para que el valor sobreviva a que el broker esté fuera de línea.

**`ib_flex_trades.exec_id` — `transaction_id` y `exec_id` son dos numeraciones de IB para el mismo trade, y
solo una cruza.** `booktrading.idtrans` guarda el execID de TWS (`0000febb.5f50b86f.01.01`); el Flex además
trae su `TransactionID` (11 dígitos), que no deriva del otro. Medido 2026-09-21 sobre los 7 CSV: por
`transaction_id` cruzan **4 filas de 1813**, por `exec_id` **971**.

El corte es **2024-04-02 12:27**: antes de esa fecha la app inventaba un número de 9 dígitos, así que las
754 filas de 2020-2023 no tienen contra qué cruzar y dependen del match difuso. Abril 2024 es el único mes
mezclado.

**El cruce no filtra por símbolo ni divisa** (`exists_bt_trade_by_idtrans`): el execID ya identifica la
ejecución y agregarlos solo resta — cuenta+idtrans cruza 971, sumando símbolo 883, sumando divisa 877. Las 94
que se pierden son los renames (SKLZ, MPW, GOEV, NEP, SUP) y VRLA, que cotiza en EUR y el libro guarda en USD.

**Matizado el 2026-10-10 — el metodo acepta `symbol` opcional.** Binance numera el tradeId **por par**, no por
cuenta: sin el filtro el tradeId de un par puede chocar con el de otro y descartar un trade real. La medicion de
arriba sigue valiendo para IB, que lo llama sin `symbol` porque su execID es global.

La tabla entera se convirtió a `utf8mb4_0900_ai_ci` en el mismo trabajo: estaba en `utf8mb4_unicode_ci` y
**todo** JOIN contra booktrading moría con error 1267, no solo el de `exec_id`. Detalle en
`10-Memoria/ref-ib-reconcile.md`.

**`fin_categories` — el grupo lo decide `category_type`, la clase `expense_class`.** `category_type`
(`expense` / `income` / `transfer` / `investment`) es lo que leen los KPIs de Finanzas (`_SQL_GRUPO`); las
transferencias no cuentan ni como ingreso ni como gasto. La columna `type` se borró el 2026-09-13: nada la
leía y la clave única `(name, type)` permitía dos categorías con el mismo nombre — hoy `uq_cat_name (name)`.
`parent_id` sigue existiendo pero está en NULL en todas: el mapa es plano a propósito.

`expense_class` existe para el número de libertad financiera: el costo de vida base es `fixed` + `variable`;
`extraordinary` (tecnología, viajes, mantenimiento, cancelación de préstamo) no es un gasto de todos los meses
y se promedia aparte. El mapa vigente y el motivo de cada fusión están en `20-Proyecto/spec-finanzas.md`
§ "Mapa de categorías". El comentario de la columna en MySQL repite la regla.

**`fin_transactions.billing_date` — la cuota se cobra en el resumen donde aparece, no en el mes de la compra.**
Sin esto un plan de 6 cuotas cae entero en un solo mes: el gasto de ese mes queda inflado y los siguientes vacíos.
**No se resuelve moviendo `date`**: `uq_tx` es `(account_id, date, amount, raw_description)`, así que reescribirla
puede colisionar con otra cuota del mismo plan, pierde la fecha real de la compra y una reimportación del resumen
vuelve a insertar con la fecha vieja. La sella `_set_billing_dates()` (`Class_Finance.py`) al cerrar el import.
Todo consumidor nuevo de `fin_transactions` que agrupe por período debe usar `FinanceScreen._SQL_FECHA`; la excepción
deliberada es `get_coverage()`, que mide cuándo se cargó movimiento real. Motivo completo y medición en
`20-Proyecto/spec-finanzas.md` § "Fase 1 — registro de lo hecho", paso 1.5.

**`booktrading.basico` — una venta cambia el costo medio, y hasta el 2026-10-10 lo copiaba.** La rama de
venta de `insert_booktrading` hacía `basico = costo_avg`, el promedio **previo** a la venta, mientras el
costo de los lotes consumidos (`importe`, de `maximiza_ganancias_corto_plazo`) solo alimentaba
`gprealizadas`. El error es acumulativo: la compra siguiente arranca de `basico * stock`. Detalle y medición en
`10-Memoria/ref-booktrading-dos-caminos.md`.

**Rectificado el 2026-10-29 — el divisor del broker se revirtió, y sí afectaba a Stock.** El arreglo del 10-10
dejó `(position * costo_avg - importe) / resto` y se documentó acá que el divisor era la posición del broker a
propósito y que no afectaba a Stock. Las dos cosas quedaron mal: `position * costo_avg` es literalmente
`costobase * factor_cambio`, el total de IB, mientras `importe` lo calcula el libro consumiendo **sus lotes más
baratos**, así que el resto no cerraba contra la suma de los lotes abiertos. Medido en FIRY (Stock): el `basico`
corría **37,57 USD por debajo** de sus propios 23 lotes y una venta de 45 unidades lo subió a 18,7038, por
encima del lote vivo más caro. Hoy es `(nw_producto - importe) / resto` con `resto = ustock + cantidad` — el
libro descuenta del libro. Lo que **sí** se conserva del 10-10 es descontar `importe` en vez de copiar el
promedio previo. El bloque `select_inversion` del método se eliminó: sin esa fórmula no tenía consumidor.

**La deduplicación de `insert_booktrading` pasó a `idtrans`** en el mismo trabajo. El hash no frena los
duplicados reales: FIRY entró dos veces con el execID `00010193.680a8fca.01.01` (97 contra 96 del broker) y las
dos filas traen el **mismo `hash_id`** `91ca7cc397feb1216ccf070a3028c8d4` — igual que ADAUSDT con el tradeId
`488521576` (ids 970 y 984). Con el hash repetido en BD, el camino que las insertó no lo validó o no pasó por
`insert_booktrading`; queda **sin determinar**. Y donde sí pasa, el hash es inestable: incluye `fechahora`, así
que el mismo trade reenviado con la hora corrida genera otro hash (174 de 188 trades de Binance el 10-10). El
guard se limita a `("Stock", "ETF", "Crypto")` y **va con `symbol`**: ARS y VES reúsan el número de 20 dígitos
del banco (15 y 1 grupos repetidos con fecha, cantidad y precio distintos) y Crypto trae `idtrans` correlativos
`1..21` de cargas manuales repetidos entre pares.

Dos tramos mas del mismo hecho, cerrados el 2026-10-10:

- **`recalculate_cost_chain` sella `otros_activos.avgcost`.** El panel de Crypto lee el costo base de ahi, asi
  que reescribir solo el libro deja la cadena corregida y la pantalla con el valor viejo. Sella la fecha de la
  **ultima fila de la cadena**, no la del recalculo — la posicion que ese costo describe. Por eso el
  `update_otros_activos` del final de `insert_booktrading` ya no se repite cuando el camino retroactivo sello:
  la retrocederia a la del movimiento insertado, que es justamente una vieja.
- **`sync_trades` valida la existencia por `idtrans`, no por hash.** `get_hash_booktrading` incluye `fechahora`,
  que sale de `datetime.fromtimestamp()` — hora local del equipo —, asi que una fila escrita bajo otro huso
  genera otro hash para el mismo trade y la deduplicacion no la reconoce nunca. Medido: un `desde=2026-01-01`
  reinserto los 188 trades de 2026 de los 12 pares con la fechahora corrida una hora exacta; de esos 188,
  **174 ya existian por (cuenta, simbolo, idtrans) y 14 eran reales**. `DashMain.py:801` (websocket) sigue
  validando por hash — mismo riesgo, no tocado porque es el camino en vivo.

### Monitoreo del schema
`MyNode/server-api/lib/schemaHealth.js` es la única implementación: índices sin uso, full scans y buffer pool. La
usan los MCP `get_schema_health` / `get_slow_queries` y la tarea "Reporte Semanal MySQL" del Task Scheduler (lunes
8:00, `server-api/scripts/trigger-schema-health.ps1`), que deja el reporte en el Report Center.

Reemplazó a `SchemasSQL/mysql_index_analyzer.py`, que ya no está en el repo, y al reporte por Gmail de
`mysql-weekly-report`, retirado el 2026-07-12 porque duplicaba las consultas de `schemaHealth.js`.

---

## Diaria — un símbolo sin precio del día aporta su fila igual (2026-11-11)

**El `costo_base` de `performa_inversion` no bajaba por ventas: bajaba porque faltaban símbolos.**
Es la **suma de los símbolos que tienen fila en `diaria_performance` ese día**, así que un símbolo que
no aporta fila se lleva su costo del total. Medido en Stock: el 11-02 y el 11-03 había **28 de 41
símbolos** y el costo caía de 63.571 a **47.002 — 16.246 USD** que ninguna operación explica.

`detalle_book` tenía **dos salidas** que descartaban el símbolo completo, y las dos están antes de la
rama por categoría, así que valen para los cuatro vehículos:

| Salida | Cuándo se dispara |
|---|---|
| cuarentena (`cache_health.quarantine`, 24 h) | el símbolo acumuló purgas de caché — no usar un precio corrupto es correcto |
| `datos is None or datos.empty` | Yahoo no devuelve nada para la ventana pedida |

**Arreglar sólo la cuarentena dejaba la mitad del agujero abierto.** Hoy las dos registran el símbolo
en `pendientes` y `carry_forward()` le escribe su fila al cierre del recorrido: **cantidad y costo del
booktrading, el último `AdjClose` conocido de `diaria_performance`, `gyp_dia` 0**. Las fechas son las
que escribieron los símbolos sanos (`fechas_escritas`), filtradas a las **posteriores** a la última
fila del símbolo — los huecos interiores son trabajo de una reconstrucción, no de la corrida diaria.

**El costo declarado es que ese día el símbolo queda planchado** (retorno 0). Es mucho más barato que
borrarle 16.246 USD al `costo_base`, que es el número contra el que se lee el histórico.

**La fila del deslistado no se duplica:** el camino de descarga vacía registra el pendiente sólo si
`sym_hasta == f_hasta`; la rama `sym_hasta != f_hasta` sigue escribiendo su `-1.0` de pérdida total.
**Y si todos los símbolos están en cuarentena no se escribe nada** — sin un símbolo sano no hay forma
de saber qué días fueron de mercado.

**El comentario del código decía que `Agente_PerformaValidator` repara el hueco. No lo repara:**
loguea y llama `CacheHut.add_bypass(sym)`, **no escribe ninguna fila**, y `diaria_app` no reconstruye
hacia atrás. Ese comentario es lo que hizo que el defecto pasara sin verse.

Medido tras reconstruir octubre y noviembre (`AppTest/run_rebuild_diaria_cartera.py --desde
2026-10-01`): **41 símbolos todos los días** y el costo continuo. El caso en vivo fue **PBR**, en
cuarentena desde 0,6 h antes de la corrida: aportó sus **29 filas** con su último cierre (20,87) en
vez de desaparecer del 10-01 al 11-10.

**Punto de atención — el valor queda congelado mientras la cuarentena se renueve.** El costo es
correcto, el `value` no se mueve. A PBR la renueva `Agente_PerformaValidator` por un `ratio=2.44x`
que sus propios números no dan (22 unidades a 20,87 contra 431,59 de costo da 1,06), así que el 2,44
viene de otra fila. Frente aparte — `AppTest/diag_performa_cuarentena.py`.

### El validador compara precio, no valor (2026-11-15)

**`performa_inversion` de Stock quedó congelada en el 11-06 por una compra, no por un dato roto.**
`validate_performa` marcaba como precio corrupto todo `value / value_ayer` fuera de `[0,1 ; 2,0]`. El
09-11 se compraron 14 LUNR (18 → 32 unidades) y el valor pasó de 188,46 a 385,28: **ratio 2,04 con el
precio sano** (12,04 / 10,47 = 1,15).

El lazo no tenía salida porque el dato siempre volvía igual: la diaria reescribía LUNR, el validador
lo borraba a la hora, **borraba `performa_inversion` de Stock desde el 09-11** y devolvía
`diaria_Stock` al 08-11. A las 3 purgas, cuarentena de 24 h; al vencer, de nuevo.

Hoy las tres detecciones dividen por `cantidad`: valor y extremas de Crypto comparan
`value / cantidad`, y el costo compara `costo_base / cantidad`. Medido sobre el último año, las
detecciones bajan en Stock de 17 a 5 (valor) y de 9 a 3 (costo); en Crypto de 3 a 0 y en BotCrypto de
61 a 0 — eran operaciones, no precios.

**Punto de atención — el chequeo de `costo_base` sobre `performa_inversion` sigue por total.** Es el
agregado del vehículo y no tiene cantidad que dividir; solo dispararía si una operación duplica el
costo de toda la cartera. Y la purga sigue sin dejar línea en ningún log: el caso se reconstruyó desde
`cache_health` y `booktrading`.

**Corregido el 2026-11-20 — el costo por unidad tampoco es estable en un día con operación.** Dividir por
`cantidad` arregló la compra pero no la venta: una venta consume lotes y el costo medio de lo que queda
cambia de verdad. FIRY vendió 105 de 112 el 11-18 y le quedaron los 7 lotes de 2021-22: **15,45 → 96,96
por acción, ratio 6,28**, el mismo costo que reporta IB. Fue el mismo lazo de arriba —purga, cuarentena,
`performa_inversion` de Stock cortada en el 11-18— y además, en cuarentena, `carry_forward` le escribió
`gyp_dia` 0: **la ganancia realizada de la venta (380,37 USD) no aparecía en la diaria**.

Hoy el chequeo de costo compara **solo días en que la cantidad no cambió** (`LAG(cantidad)`): con la
cantidad quieta, un costo unitario que salta 2x sí es un dato roto. Medido sobre el último año en Stock:
las 4 detecciones eran todas cambios de cantidad —el split inverso de TLRY (780 → 78), WKHS y dos ventas
de FIRY— y con el filtro quedan **0**. Crypto y BotCrypto ya estaban en 0.

**Punto de atención — sigue abierto que un símbolo en cuarentena el día de una venta pierde su
`gprealizadas`:** `carry_forward` escribe `gyp_dia` 0 por diseño. Con este arreglo FIRY no entra en
cuarentena, pero el agujero existe para cualquier otra causa de cuarentena.

### Un hueco interior no lo rellena nadie: el validador lo reporta y no purga (2026-11-25)

**`performa_inversion` de Stock quedó cortada en el 11-13 durante 11 días, y esta vez no hubo ningún precio
roto.** `validate_performa` encontraba huecos interiores en la diaria: PHYS y TLT el 11-16 y el 11-17, y CRNT y
FMC el 11-23. Ante un hueco hacía lo mismo que ante un precio corrupto: cada hora borraba la performa de Stock
desde el 11-16 y retrocedía `diaria_Stock`. `schedule_diario`, cada 3 horas, la volvía a escribir, y a la hora
siguiente el validador la borraba otra vez.

**Revertido: el código decía que el retroceso del schedule regeneraba el hueco, y no es así.**
`read_csv_insert_diaria` y `carry_forward` escriben solo fechas posteriores a la última fila del símbolo, así que
un hueco interior no se rellena nunca. Hoy un hueco:

- no borra la performa ni retrocede el schedule;
- no suma purgas para la cuarentena;
- se loguea a ERROR en el log del agente, con el comando que lo repara:
  `AppTest/run_rebuild_diaria_cartera.py --desde <fecha>`.

**El hueco lo abría la consulta `diaria_app`.** La diaria del día D se escribe en D+2: `f_hasta` es ayer y el
`end` de `yf.download` es exclusivo. La consulta tomaba el último movimiento de cada símbolo y los del mes, así
que una compra del día D arrancaba el símbolo en D. El día D-1 todavía no estaba escrito y quedaba como hueco
interior. Hoy la consulta agrega, para cada símbolo con posición, **el movimiento vigente en su última fila de la
diaria y todos los posteriores**. Un símbolo sin diaria no cambia.

**El mismo cambio cierra unidades fantasma.** El filtro de la consulta suma la fila de la posición con la del
movimiento cuando las dos tienen la misma `fechahora`. Una venta mayor que lo que queda da una suma ≤ 0, y pasados
10 días se descartaba. Si el símbolo tenía otra compra en el mes, arrancaba en esa compra y la diaria escribía la
cantidad previa a la venta:

- **SANT0001 / Super Ahorro Plus**: 1.407,12 unidades del 11-12 al 11-24 contra las 0,0075 que quedaron tras la
  venta del 11-03.
- **FIRY** habría entrado con 112 unidades en vez de 7 desde el 11-28: la venta del 11-18 deja 7 y el mes tiene
  las compras del 11-04 y el 11-16.

Medido con la función real contra la consulta vieja, en las 5 cuentas:

- **<cuenta_ib>**: los 46 símbolos se mantienen. Solo cambia el arranque de GOEVQ, que es inocuo porque está
  deslistado y va por la rama de stock 0.
- **SANT0001**: Super Ahorro Plus suma la venta del 11-03.
- **Las demás cuentas**: sin cambios.

**Punto de atención: la suma del filtro sigue ahí.** Si la única fila del mes de un símbolo es esa venta, el
símbolo sale entero de la consulta hasta que cambia el mes, y su costo desaparece del `costo_base`. No se
corrigió: va al BACKLOG.

**La reconstrucción escribía el día de la corrida.** `detalle_book` no recortaba el libro, y con `accion="cartera"`
—el camino de `AppTest/run_rebuild_diaria_cartera.py` y de `Batch_reproceso_insert_performan.py`— recibe el libro
entero. Una compra del mismo día abría una fila de hoy: tras la reconstrucción del 11-25, CHPT y WKHS quedaron con
fila del 11-25, y la diaria siguiente no les habría escrito el 11-24, porque escribe solo fechas posteriores a la
última fila. Las dos filas se borraron a mano. Importa porque es el comando que recomienda el ERROR del validador.
Hoy `detalle_book` descarta los movimientos posteriores a `f_hasta`. En `diaria_app` no cambia nada, porque la
consulta ya recorta.

## Gráfico de performance — la fuente es `performa_inversion`, no un recálculo (2026-11-11)

**Reversión de `9986292` (2026-03-08), que cambió la fuente sin declarar motivo.** Ese commit hizo
que la rama Stock/Crypto de `performa_asset` recalculara la serie leyendo `diaria_performance` fila
por fila en vez de leer `performa_inversion`, la tabla que ya guarda el cierre diario del vehículo.

Dos consecuencias, las dos del mismo tipo: **el gráfico dejaba de ser un espejo de la tabla.**
Dibujaba días que `performa_inversion` no tenía —porque los recalculaba al vuelo— y, al revés, una
tabla congelada **no se veía**: el gráfico seguía saliendo lindo mientras la serie persistida estaba
detenida. Es justo lo que tapó los huecos de cobertura que arregla la sección anterior.

Hoy lee `select_performa_inversion(account, vehiculo)`, agrupa por `fechaclose` y arma
`value Portafolio = value + dividends + gyp_dia` —el mismo agregado que `crea_dataframe_diaria`, el
valor del día incluye lo devengado, no sólo el valor de mercado—. El TWR real sigue igual
(`select_bbva_ars_cashflows`, saltos de `|daily_twr| > 0,50` anulados).

**El índice también sale de la tabla.** `cum_index` se deriva de `p_referencia`, que ya está
persistida, en vez de `crea_dataframe_index`: el gráfico **ya no depende de una descarga de Yahoo
para dibujarse**.

`select_performa_inversion` sumó `gyp_dia, dividends` **al final** del SELECT a propósito:
`calcular_tir` lee ese mismo resultado **por nombre de columna**, así que agregar al final no mueve
nada de lo que ya leía.

---

## Procedimiento de release

Antes de taggear un release, siempre actualizar `version.py`:

```python
VERSION = "10.x.x"
RELEASE_DATE = "YYYY-MM-DD"
```

Luego el flujo completo:
1. Actualizar `version.py` → commit
2. `git tag -a vX.X.X -m "vX.X.X — descripción"`
3. `git push && git push --tags`
4. `gh release create vX.X.X --title "AppOO vX.X.X" --notes "..." --repo gutierrezw/MyPython`
5. `buildExe.bat` → genera el binario
6. `AppTest\export_hijo.bat` → empaqueta versión hijo (genera `deploy\setup_hijo\` y `deploy\AppOO_hijo\`)
7. `gh release upload vX.X.X <archivos> --repo gutierrezw/MyPython --clobber`

### Contenido obligatorio de cada release

**GitHub release notes** deben incluir (con los ajustes de la versión actual):
- Sección `### Novedades` — cambios de esta versión
- Sección `## Instalacion — Version Hijo` — pasos completos: MySQL, BD, profiles, credenciales, Binance, TradingView

**Assets a subir** (generados por `export_hijo.bat`):
- `AppOO_hijo.zip`
- `README.txt` (actualizar URL y sección Novedades antes de correr export_hijo.bat)
- `hijo_estructura.sql`
- `hijo_datos.sql`
- `config_import.json.template`
- `run_binance_import.py`
- `tv_panel.js`

**`AppTest\README.txt`** — actualizar antes de cada release:
- URL del release (sección 0)
- Sección `NOVEDADES vX.X.X` al pie

**Tablas nuevas** — si se creó alguna tabla nueva en el release, verificar que esté incluida
en el `mysqldump` de `export_hijo.bat` (paso `[3/4] Exportando estructura BD`).

---

## Obsidian — flujo de co-work

Vault: `C:\Users\InversionesWildaga\Documents\MyObsidian\AppOO\`
- `10-Memoria/` → junction a `.claude/.../memory/` (mismos archivos que Claude lee/escribe)
- `20-Proyecto/` → junction a `AppOO/Doc/`

### Checklist al INICIAR sesión

Claude debe ejecutar estos pasos antes de responder al primer mensaje de trabajo:

1. Leer `00-Home.md` → verificar estado actual de módulos y links relevantes
2. Leer `10-Memoria/MEMORY.md` → ya cargado como contexto automático, confirmar que es coherente con lo anterior
3. Antes de editar un repo que puede tener otra sesión Claude trabajando en paralelo (AppOO, vault Obsidian, `MyNode/server-api`) → correr `git log -3` / `git status` en ese repo primero. Si hay commits recientes que esta sesión no generó, revisar qué cambió antes de seguir editando — evita duplicar trabajo o pisar cambios. Repetir el chequeo cada vez que la sesión pasa a tocar un repo distinto, no solo al inicio. Caso real: 2026-07-12, una sesión VS Code comiteó cambios de OAuth junto con la implementación de `get_schema_health`/`get_slow_queries` que esta sesión acababa de escribir en `MyNode/server-api` — sin pérdida, pero por casualidad de timing, no por chequeo previo.

### Checklist al COMITEAR

Se ejecuta en **cada `git commit`**, no al final de la sesión — una sesión puede tener
varios commits y el último no es más importante que el primero.

1. **¿El commit cambia el comportamiento descrito en algún doc?** → actualizar el doc en el
   MISMO commit lógico (ver mapa abajo). Un doc que describe código que ya no existe es peor
   que no tener doc: las decisiones de subir a PROD se leen desde ahí.
2. ¿Quedó algún acuerdo de UI/columnas sin registrar?
3. ¿Hay ideas o decisiones relevantes para guardar en memoria?
4. ¿Todos los cambios de código tienen su contraparte en datos (header + valor en mismo orden)?
5. ¿Se documentaron nuevos índices o cambios en la BD?
6. Si `00-Home.md` quedó desactualizado → actualizarlo (módulos nuevos, estado cambiado)

**Regla de oro del punto 1:** si un hallazgo previo quedó registrado como *resuelto* y este
commit lo revierte o lo cambia de enfoque, **anotar la reversión con el motivo**, no borrar la
entrada. Sin eso, la próxima lectura parece una regresión.

#### Mapa código → doc

Si el commit toca el código de la izquierda, revisar el doc de la derecha antes de cerrar:

| Código | Doc a revisar |
|---|---|
| `_gains_capture_run`, `maximiza_sell_lotes`, `lotesGain*` | `20-Proyecto/design-gains-capture.md` |
| `_preservation_run_vehiculo`, `preservation_*` | `20-Proyecto/design-preservation.md` |
| `readCSV_sell`, `get_top_sell`, `csv_OptionSales_write`, `oportunidades_*` | `20-Proyecto/ref-oportunidades.md` |
| `DataHub` (class vars, config, `gains_config`) | `20-Proyecto/ref-datahub.md` |
| `Class_Screener`, consenso, votos | `20-Proyecto/ref-consenso.md` + tabla de columnas en este archivo |
| `Class_tradingBot`, `Class_BotCryptoUI` | `20-Proyecto/spec-botcrypto.md` |
| `Class_IA_modelos`, `scalar_features`, etiquetado IA | `20-Proyecto/ref-modelos-ia.md` |
| `ConvergIA/Scanner_Sentimiento`, `Interprete_Sentimiento`, `ThemeMapper` | `20-Proyecto/design-sentimiento.md` |
| Agentes nuevos / `AGENTES_SCHEDULE` | sección "Patrón para agregar un nuevo agente" en este archivo |
| `add_alert`, `insert_incidencia`, tab Alertas | sección "Columnas con semántica propia" en este archivo |
| `load_target_prices`, `api_vehiculo_iteractive`, columna Objetivo | sección "Precio objetivo — fuente única" en este archivo |
| `update_symbol_en_positions`, `procesa_stock`, `dividendo_yfinance`, `ib_offline_sync`, el dGyP y el dividendo del panel | bloque `inversion.dgyp` en "Columnas con semántica propia" |
| `sync_objetivo_cartera`, `Agente_ObjetivoCrypto`, `otros_activos.objetivo` | sección "Precio objetivo — fuente única" § Crypto, en este archivo |
| `detalle_book`, `carry_forward`, la cuarentena de la diaria | sección "Diaria — un símbolo sin precio del día aporta su fila igual" en este archivo |
| `performa_asset`, `select_performa_inversion`, el gráfico de performance | sección "Gráfico de performance — la fuente es `performa_inversion`" en este archivo |
| `FinanceScreen`, `Class_Finance`, tablas `fin_*` | `20-Proyecto/spec-finanzas.md` (§0: objetivos, etapas, regla de KPIs, mapa de categorías) |
| `Class_AsesorIA`, `Chatbot` (vistas, `_enviar`) | `20-Proyecto/design-agente-ia.md` § "Asistente de Inversión (Chat)" |
| `trailingAnnualDividendRate`, `freeCashflow`, `totalDebt`, o cualquier cociente contra `lastPrice`/`marketCap` | sección "Moneda de los datos de Yahoo" en este archivo |
| `valoracion_radar`, `sync_valoracion_semanal`, `Agente_ValoracionSemanal`, tabla `valoracion_historia` | `20-Proyecto/plan-valoracion.md` (Estado, § 5 y § 9) |
| `sync_market`, `cleanup_market`, `_motivo_fuera_de_universo`, `dividendo_maduro`, `Agente_CleanupMarket` | sección "Universo de `market`" en este archivo + `20-Proyecto/spec-consenso.md` § "Limpieza" |
| Cualquier hallazgo de la revisión Opus (H1–H10) | `30-Gestion/resultado-revision-opus-preservation-gainscapture.md` + `30-Gestion/BACKLOG.md` |

Los docs viven en `AppOO/Doc/` (= `20-Proyecto/` del vault vía junction) y se comitean en el
repo del vault, aparte del commit de código. Que sean dos repos no los hace dos tareas.
