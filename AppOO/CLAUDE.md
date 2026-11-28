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

## Precio objetivo — fuente única

Mediciones, casos y el motivo de cada regla: `20-Proyecto/ref-precio-objetivo.md`.

- **Stock:** la columna Objetivo del panel y `Tgt Mean / Tgt High / Tgt Low` del Screener salen de `market`.
  `MarketScreen.load_target_prices(account)` aplica la cascada `targetMeanPrice → targetHighPrice → targetLowPrice →
  fiftyTwoWeekHigh`, y `api_vehiculo_iteractive` la carga una vez por ciclo. Si cae al 52w, el origen es `52w`: es
  historia, no proyección.
- **ETF: siempre el máximo de 52 semanas de Yahoo**, y lo decide el panel: `audit_portfolio` borra los ETF de
  `market`, así que no hay fila que leer.
- **Qué es un fondo lo deciden `quoteType in _ETF_TYPES` y `_ETF_SYMBOLS` (`Class_Screener.py`), nunca el nombre.**
  Lo comparten el panel, el Screener, `audit_portfolio` y el sector de `update_inversion_stock`. `_ETF_SYMBOLS` es el
  override para lo que Yahoo tipa mal (PHYS). El criterio por nombre ("trust", "fund") marcaba REITs y bancos.
- `inversion.objetivo` es espejo histórico, no fuente: lo escribe el panel con el valor ya resuelto.
- **Crypto:** `otros_activos.objetivo` es el máximo de 52 semanas de las klines de Binance, no de Yahoo (`POL-USD` no
  resuelve). Lo persiste `Agente_ObjetivoCrypto` (24 h) con `ServiciosCrypto.sync_objetivo_cartera()`, que comparte la
  caché del panel: no pasarle `desde`. Va a la BD porque el websocket de Crypto relee `otros_activos` en cada tick.
- **Punto de atención:** los máximos del ciclo cripto son de noviembre de 2025. Al salir de la ventana el objetivo baja
  solo por el paso del tiempo, y no es un defecto.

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
de la ventana ya anotado en `20-Proyecto/ref-precio-objetivo.md` § Crypto: el pico del ciclo está saliendo de las 52 semanas,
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

**Reglas que salen de los casos.** Mediciones, casos y reversiones: `20-Proyecto/ref-bd-columnas.md`.

- **`market.encartera`:** la bajan los dos caminos de baja de `update_inversion`: `baja()`, cuando el broker deja de
  reportar el símbolo, y `update()`. El criterio es `position == 0`, no el valor: el dust queda vivo a propósito.
  `buscar_ticker` sin coincidencia devuelve la última fila, así que quien lo llama mira `found`.
- **`market.inst_ownership_pct` / `inst_score`:** un escritor por columna. `sync_institutional` (Yahoo) escribe el
  ownership; `sync_13f_scores` lo lee para su término del 40% y escribe solo el score. El ratio propio del 13F no se
  usa: el agregado duplica acciones. La frescura del ownership es el `last_run` de `Agente_InstitucionalScore` en
  `tmp/agents_schedule.json`: hasta 24 h calcula, de 24 a 48 h difiere sin escribir, pasadas 48 h calcula y loguea
  ERROR. Si el JSON no se lee, no difiere.
- **`market.categoriaActivo`:** una descarga vacía o una valoración que no decide nunca la degrada: se conserva la
  vigente, y `'N'` solo se asigna a quien no tiene ninguna. Si paga lo decide `_paga_dividendo(traza, dividendRate)`,
  nunca el trailing de Yahoo. `categoria_update` se sella siempre, aunque falle, para que la rotación avance.
- **`categoriaActivo = 'C'`:** los filtros por categoría son listas negras, así que `'C'` se agrega query por query.
  La Rotación de cripto divide por `marketCap`, porque el volumen de Yahoo viene en USD, y tiene umbrales propios.
- **`trazaplan.costobase`:** columna muerta. El costo base del paso es `tinversion`.
- **`order_trader.sync_broker`:** `status` dice qué contestó el broker; `sync_broker`, si la fila es fiable.
  `SIN_CONFIRMAR` cuenta como comprometida para el gate H5. `resolve_unconfirmed_orders(client, vehiculo)` la cruza
  por símbolo y disparo (`json_detalle.resultado.stop_final`, tolerancia 0,5%) y a la hora la marca `HUERFANA`.
- **`diaria_performance.Dividends`:** devengo en fecha ex. Contra el extracto de IB se compara con el mes desplazado.
- **`dedup_key`** (`symbol_decision_history`, `incidencias`): la parte estable del hecho, nunca el mensaje. Sin clave
  es un hecho único y no se agrupa.
- **`incidencias`:** el único punto de entrada es `DataHub.add_alert()` → `BDsystem.insert_incidencia()`. `leida`
  cierra el grupo, `registrar=False` manda sin dejar fila y `renotify` reenvía pasado el plazo. El plazo lo mide
  `TIMESTAMPDIFF` dentro de MySQL: quien sella la fecha y quien la mide usan el mismo reloj.
- **`inversion` guarda siempre USD.** La conversión vive en `posicion_a_usd()`; `divisa` y `factor_cambio` registran
  la ya aplicada, no la pendiente.
- **`inversion.dgyp`:** total diario de la posición contra `previousClose`, con `open` de respaldo. En el panel de
  Stock el precio (`mrkprice`, `open`, `dgyp`) es del websocket: el camino de portfolio llama
  `update_symbol_en_positions(..., solo_portfolio=True)`. El dividendo del panel es el total anual de la posición, y
  `p["dividendo"]` sigue siendo por acción. Lo calcula `TickerInfo.dividendo_yfinance` en los dos caminos; en un ETF,
  sin `previousClose`, usa el `mktPrice` de IB. El respaldo de yfinance lo decide `DataHub.ws_stock_connected`.
- **`inversion.conid`:** el listado donde operó esa cuenta; `select_inversion()` filtra por `account`. En FCI es el
  `codCAFCI`.
- **`inversion.deuda`:** solo la deuda de Binance por posición. La consolidada es `DataHub.manager_GyP[v]["Debit"]`.
- **`ib_flex_trades.exec_id`:** cruza contra `booktrading.idtrans` desde el 2024-04-02. IB llama
  `exists_bt_trade_by_idtrans` sin `symbol`; Binance, con `symbol`, porque numera por par.
- **`fin_*`:** todo consumidor que agrupe por período usa `FinanceScreen._SQL_FECHA`. El grupo de una categoría lo
  decide `category_type`, y su clase de gasto, `expense_class`.
- **`booktrading.basico`:** el libro descuenta del libro: `(nw_producto - importe) / resto`. La deduplicación va por
  `idtrans` con `symbol` (Stock, ETF y Crypto), nunca por hash, que incluye `fechahora`. `recalculate_cost_chain`
  sella también `otros_activos.avgcost`.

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
| Cualquier columna de la tabla "Columnas con semántica propia" | esa sección en este archivo + `20-Proyecto/ref-bd-columnas.md` |
| `add_alert`, `insert_incidencia`, tab Alertas | sección "Columnas con semántica propia" en este archivo + `20-Proyecto/ref-bd-columnas.md` § incidencias |
| `load_target_prices`, `api_vehiculo_iteractive`, columna Objetivo | `20-Proyecto/ref-precio-objetivo.md` + sección "Precio objetivo" en este archivo |
| `update_symbol_en_positions`, `procesa_stock`, `dividendo_yfinance`, `ib_offline_sync`, el dGyP y el dividendo del panel | `inversion.dgyp` en "Columnas con semántica propia" + `20-Proyecto/ref-bd-columnas.md` § `inversion.dgyp` |
| `sync_objetivo_cartera`, `Agente_ObjetivoCrypto`, `otros_activos.objetivo` | `20-Proyecto/ref-precio-objetivo.md` § Crypto + sección "Precio objetivo" en este archivo |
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
