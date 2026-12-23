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

## Screener y Consenso — columnas y nombres

- **La lista y el orden de las columnas los decide solo `_COL_DEFS` (`Class_Screener.py`).** `insert_treeview` arma
  la fila recorriendo `self.ctree`, así que una columna nueva entra en `_COL_DEFS` y, si no es texto, también en
  `por_formato`; si no es un campo de `market`, en `derivadas`. Hasta el 2026-11-29 la fila era una tupla escrita a
  mano que había que mantener alineada posición a posición. Qué es cada columna institucional, en
  `20-Proyecto/spec-consenso.md` § "Columnas institucionales".
- **Orden acordado:** después de las 4 fijas (Symbol, Name, Status, Cart) van `Last`, `Rotación` y el bloque
  institucional, que abre con `Inst Score`, `Inst %` y `13F Inst`. `Op M` va después de `EBITDA M`.
- **El concepto sigue siendo Consenso; la etiqueta visible es "Señal"** (Telegram, Screener, popups y panel de
  decisión). Donde convive con el voto institucional —ventana de cartera— son **`Inst Señal`** (voto institucional)
  y **`App Señal`** (los 7 votos), para que no se lean como lo mismo.
- **`fh_count` se muestra siempre como "13F Inst"** y es la única fuente de conteo institucional (pipeline EDGAR
  propio). `inst_funds` (Yahoo) no se muestra en la UI: sus datos son inconsistentes.
- **Las dos pantallas usan los mismos nombres de columna para los mismos conceptos.** Las columnas fijas del popup
  Señal son el `_FIXED_COLS` de `_show_institucionales_cartera`.
- **`Val Div` es la valoración por dividendo** (`▲ +23%`, `▼`, `=`, `⚠`; vacío si no paga o la traza es corta). Va
  después de `Div %` en el Screener y en Candidatos YouTube, y después de `Div` en Señal Stock. Un solo armado:
  `literal_dividendo`, el mismo del título del gráfico de dividendos; el Screener y la Señal lo calculan al abrir
  con `val_div_tag(row)`, sin pares, desde la fila de `market`. Detalle: `20-Proyecto/plan-valoracion.md`
  § "El gráfico".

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
  Recorre las dos cuentas de Binance (`_pares_por_cuenta`): Crypto con sus pares activos de `inversion` y BotCrypto,
  que no escribe en `inversion`, con sus filas de `otros_activos`.
- **Punto de atención:** los máximos del ciclo cripto son de noviembre de 2025. Al salir de la ventana el objetivo baja
  solo por el paso del tiempo, y no es un defecto.

## Señal — dos ventanas, Stock y Cripto

Mediciones, casos y el motivo de cada regla: `20-Proyecto/ref-consenso.md` § 7b.

- **El Screener lee las dos cuentas.** `MarketScreen.select()` y `load_cartera_inst()` aceptan una cuenta o una lista
  (`account IN (...)`), y el Screener recibe `accounts=[stock, crypto]`. Es seguro porque el Screener no escribe en
  `market`. `self.account` sigue siendo la cuenta de la pantalla: la salud del pipeline, el booktrading y el
  sentimiento cuentan solo Stock.
- **Defecto conocido que se deja:** la rama de búsqueda de `select()` arma
  `WHERE account = 'x' AND shortname LIKE 'y' OR symbol = 'z'`, y el `OR` sin paréntesis anula el filtro de cuenta.
  Hoy no hace falta corregirlo.
- **La Señal son dos ventanas porque los 8 votos del Consenso se abstienen en un par cripto.** Con
  `MIN_VOTOS_SENAL = 3` el par queda `— S/D`, con `consenso_suma` y `consenso_tag` NULL en `market`.
- **Señal Cripto** (`_show_cripto_cartera()`) ordena por la posición dentro del rango de 52 semanas, porque el objetivo
  de la cartera es ese máximo. Las bandas son descriptivas, no un voto:
  `◢ PISO ≤20% · ↘ BAJO ≤40% · → MEDIO ≤60% · ↗ ALTO ≤80% · ◤ TECHO >80%`. En una stablecoin la banda es ruido, pero
  la fila no se filtra: la posición existe y debe verse.
- **`rotacion_tag()` es función de módulo en `Class_Screener.py`** y el único dueño de los umbrales de rotación. La
  usan el Screener, que lee la fila como tupla, y la ventana cripto, que la lee como dict.
- **`crypto_positioning.fecha` es el día de Binance, en UTC.** Un `taker_ratio` vacío en la fila más nueva no es un
  fallo: es volumen acumulado y sale con el día cerrado. Quien lo consuma lee el último día cerrado, no la última fila.
- **La Señal cripto compara cada par contra su propia historia.** `divergencia_cripto(symbol, serie)`
  (`consenso_score.py`) devuelve la divergencia `ls_top_pos − ls_cuentas` del último día, en desvíos contra la media
  de los días previos del mismo par, y `senal_cripto` vota con `UMBRAL_DIVERGENCIA_CRIPTO = 1,5`. Es el único dueño
  de la medida: la usan `sync_positioning_cartera`, que persiste en `market`, y la ventana Señal Cripto.
  - Con menos de 14 días previos (`MIN_DIAS_DIVERGENCIA_CRIPTO`) el par queda `S/D`.
  - La historia se lee de `crypto_positioning`, no de la descarga, con ventana de 90 días
    (`DIAS_HISTORIA_DIVERGENCIA_CRIPTO`). Si el insert del día falla, la Señal no se sella.
  - Las stablecoins (`STABLECOINS_CRIPTO`) no emiten Señal: quedan `S/D` y `consenso_tag` NULL.
  - `UNANIME`, `CONSENSO` y `SALIDA` no se emiten: hay un solo eje.
- **Punto de atención:** la muestra es corta. Alcanza para ver que el sesgo de tamaño desapareció, no para saber si la
  Señal predice.

## Moneda de los datos de Yahoo — regla transversal

Mediciones, inventario de los lugares que la tocaban y cómo se cerró cada uno: `20-Proyecto/plan-valoracion.md`
§ 0.5 y § 0.6.

**Un cociente vale solo si el numerador y el denominador están en la misma moneda y en la misma unidad.**
Yahoo no declara la moneda de cada campo. Solo trae dos referencias: `currency` es la moneda de cotización y
`financialCurrency` la de los estados contables. En un emisor extranjero las dos conviven en la misma fila de
`market`.

| Campo | En qué moneda viene |
|---|---|
| `lastPrice`, `marketCap`, `dividendRate` | Cotización (USD por ADR) |
| `freeCashflow`, `totalDebt`, `trailingAnnualDividendRate` | Balance (`financialCurrency`). En algunos ADR (BP, DEO, HSBC, BHP) el trailing además es **por acción ordinaria** |
| `forwardEps`, `trailingEps` y los ratios que los usan (`forwardPE`, `priceToBook`) | No declarada: el `forwardEps` de ENIC es 539 veces su trailing |

Reglas:

- **Un total del balance contra el precio o contra `marketCap`** se convierte con `{moneda}USD=X` o no se compara.
  `tipos_de_cambio` (`Class_Screener.py`) baja las tasas y `_en_cotizacion` (`valoracion_radar.py`) convierte con
  `fx_balance`. Sin tasa el componente no entra: un tipo de cambio faltante nunca se trata como 1.
- **Un dato del balance expresado por acción no se arregla con el tipo de cambio.** Además de la moneda carga la
  relación ADR/acción, y Yahoo no la informa. En su lugar se usa el total contra `marketCap`, o un dato que ya esté en
  la moneda de cotización: `dividendRate` o la historia de dividendos de yfinance.
- **Un `financialCurrency` vacío se trata como misma moneda.**
- **El rendimiento por dividendo tiene un solo armado:** `valoracion_historial(info, datos)`
  (`AppValuations/valoracion_radar.py`), que usan la categoría de cartera y de ex-cartera y los gráficos del Screener y
  del popup. El año en curso es el dividendo de 12 meses del historial sobre el último cierre; nunca
  `trailingAnnualDividendRate / precio`.
- **`forwardPE` y `priceToBook` se usan como vienen** (Decisión 4 del plan): ENIC es el único error de unidad medido.

---

## Universo de `market` — acciones comunes con dividendo maduro

Mediciones y casos: `20-Proyecto/spec-consenso.md` § "Limpieza".

**`market` guarda acciones comunes que pagan dividendo maduro, más lo que está en cartera aunque no pague.** No
entran preferentes, fondos cerrados, OTC ni ETF. Lo aplican dos caminos con la misma función,
`_motivo_fuera_de_universo(symbol, sec)` (`Class_Screener.py`):

- **A la entrada:** `sync_market` evalúa cada símbolo nuevo antes de insertarlo. Es candidato lo que supera
  `_PISO_CAPITALIZACION` (1B, la capitalización de NASDAQ) y Yahoo da como `EQUITY` con dividendo; cada corrida
  evalúa los `_TOPE_EVALUADOS` (100) más grandes. Hasta el 2026-12-12 el candidato lo decidía el nombre (REIT o
  "Trust") y nunca entraba otro pagador (BACKLOG 112).
- **A lo que ya está:** `cleanup_market`, que corre `Agente_CleanupMarket` (7 días, `ventana=(0, 6)`).

**Nunca sale lo que tiene `encartera = 'Y'`.** La ex-cartera (`'N'`) sí queda sujeta a la regla, y también los
fondos `X` fuera de cartera: hasta el 2026-12-08 la limpieza los salteaba sin motivo (BACKLOG 119).

| Motivo | Cómo se decide |
|---|---|
| deslistado | Falta en una descarga **completa** de NASDAQ (filas ≥ total declarado) **y** Yahoo no lo cotiza: no lo devuelve, no trae `regularMarketPrice` o su `regularMarketTime` tiene más de 7 días, **y** su historia de precios (`yf.download`) no tiene barras en esos 7 días: el quote omite símbolos que operan (MERC). Con una descarga de NASDAQ incompleta, o una historia que no responde, no se borra ningún deslistado |
| `otc` | `exchange == "OTC"` en `company_tickers_exchange.json` de la SEC |
| `preferente` | `_es_preferente`: cinco letras y la misma emisora (cik de la SEC) tiene un ticker más corto que es el comienzo del suyo (AGNCL de AGNC). Yahoo les da el sector de la emisora, así que `sin_sector` no las saca. La quinta letra A, B o K es otra clase de común y no cuenta; una común con otra letra va en `_COMUNES_SYMBOLS` (GOOGL). Las que llevan "-" o "^" las borra la Phase 0 con el mismo motivo |
| `etf` | `quoteType in _ETF_TYPES` o `_ETF_SYMBOLS`: el mismo criterio que el panel y `audit_portfolio` |
| `sin_sector` | Yahoo no le da sector. Así caen las preferentes, que NASDAQ lista sin "-" (BPOPM, FITBO) |
| `no_maduro` | `dividendo_maduro(traza)` (`AppValuations/valoracion_radar.py`): menos de `MIN_ANIOS_DIVIDENDO` (3) años completos, o dejó de pagar |
| `fondo_cerrado` | Presenta N-CSR en EDGAR (el feed atom de `browse-edgar`, que también trae N-CSRS). Las BDC presentan 10-K, así que se quedan |

- **La madurez se decide con una descarga nueva** (`get_yfinance` + `valoracion_historial`, el mismo armado que la
  categoría), **nunca con `market.trazaDividends`**: la traza de la BD queda vieja cuando Yahoo no trae dividendos,
  porque `sync_dividend_status_screener` no la reescribe.
- **"Sigue pagando" mira también el año anterior**, porque el historial de yfinance a veces no trae los pagos del año
  en curso. Los años sin pago del final de la traza entran con 0.
- **Quien empezó a pagar hace poco queda afuera hasta cumplir 3 años, a propósito:** `market` es para dividendo
  maduro. El rechazo no es permanente: `_EXCLUIDOS_DIAS` lo reevalúa a los 30 días.
- **Una descarga vacía no decide nada.** Si Yahoo no devuelve el símbolo, no trae `quoteType` o trae la serie vacía
  con `dividendRate > 0`, el motivo es `""` y la fila se conserva. Es la misma regla que `categoriaActivo`.
- **Memoria de rechazados:** `tmp/market_excluidos.json`, con forma `{symbol: {motivo, fecha}}`. `sync_market` no
  vuelve a evaluar durante 30 días un símbolo rechazado (`_EXCLUIDOS_DIAS`); sin eso bajaría Yahoo todos los días
  para los mismos símbolos. Los deslistados no se anotan ahí: el archivo distingue "salió del universo" de "dejó de
  cotizar", que la validación del plan de valoración no puede tratar igual (`plan-valoracion.md` § 9.3).
- **Toda salida queda en `market_salidas`** (cuenta, símbolo, día, motivo y último precio). La copia
  `MarketScreen.delete(..., motivo=...)` en la misma transacción que el borrado: si no puede registrarla, no borra.
  La escriben las tres fases de borrado de `cleanup_market` y el deslistado de `audit_portfolio`. El ETF en cartera
  que borra `audit_portfolio` no, porque nunca fue del universo. Es lo que la validación de § 9.3 cuenta como
  pérdida (BACKLOG 119, 2026-12-12).
- **Yahoo se consulta solo por la sesión de yfinance** (`yf.data.YfData()`), que resuelve cookie y crumb. Hasta el
  2026-12-01 `cleanup_market` pedía el crumb con una sesión `requests` propia, Yahoo le contestaba 429 y la limpieza
  abortaba sin evaluar nada (BACKLOG 109). Si no contesta ningún lote, la corrida no sigue y el panel de APIs muestra
  Yahoo bloqueado.
- **SEC:** User-Agent genérico (`SEC_HEADERS`, en `AppValuations/edgar_13f.py` junto al padrón `sec_tickers()`) y
  0,11 s entre llamadas, por debajo del límite de 10 por segundo. Si el padrón de la SEC no baja, `sync_market` no
  inserta nada esa corrida y `cleanup_market` no evalúa `otc` ni `fondo_cerrado`, que necesita el cik del padrón.
- El conteo de cada corrida y el detalle por símbolo (`deslistados`, `conservados`, `fuera_detalle`) salen en la
  línea `CleanupMarket:` de `agentes.log`. Las líneas por símbolo del logger `Screener` no llegan: está en ERROR.

**`Agente_CleanupMarketNoScore` se borró el 2026-12-08 sin haber corrido nunca:** desde que nació (`edad5ed`,
2026-08-02) no estaba en `register_threads()`. No es la causa de los 118 REIT que faltan en `market` (BACKLOG 110).

---

## Autonomía del usuario

- **Nunca ejecutar scripts ni procesos largos en background sin que el usuario lo pida.**
- Siempre entregar el comando listo y dejar que el usuario decida cuándo correrlo.
- El usuario quiere mantener control y aprender del proceso.

## Panel Debugging — Class_SystemStatus.py

- **El tab Debugging (`debugging_system()`) cambia el nivel de cualquier logger en vivo, sin reiniciar la app.**
  Doble clic alterna WARNING ↔ ERROR, el clic derecho ofrece los cinco niveles y "Reset All → WARNING" vuelve todos
  a WARNING. Sirve para subir a ERROR un logger ruidoso y bajar a DEBUG uno que se está diagnosticando.
- **La fuente de verdad es `DataHub.logger`**, el dict que arma `Class_debugging.py`: el panel lista sus claves y
  aplica el nivel sobre ese logger.
- **El nivel elegido sobrevive al reinicio.** Cada cambio se guarda en la clave `logger_levels` de
  `tmp/ui_state.json`, y `Debugging.__init__()` la aplica al final, sobre los defaults. Sin la clave quedan los
  defaults. Hasta el 2026-07-10 se guardaba en `tmp/logger_levels.json`.

## Patrón para agregar un nuevo agente

Un agente vive en `Class_AgentManager.py` si es infraestructura o lento, y en `Class_DashBot.py` si es trading o
mercado.

### Checklist

**1. Lógica de negocio** → en la clase dueña del dominio, nunca en el agente.

**2. Método agente**, con `desc` y `nivel` en el decorador:
```python
@wait_rate(86400, persist=True, desc="Descripción corta (intervalo)", nivel=1)
def Agente_NombreNuevo(self):
    try:
        result = self.ClaseDominio.metodo_logica()
        self._log_infra.warning(f"Agente_NombreNuevo: {result}")
    except Exception as e:
        self._log_infra.error(f"Agente_NombreNuevo(): {e}")
```
`desc` + `nivel` lo registran solo en `AGENTES_SCHEDULE`. **No tocar `Modulos_Utilitarios.py`.**

**3. Si es en AgentManager** → agregarlo a `register_threads()`:
```python
("Agente_NombreNuevo", self.Agente_NombreNuevo, 300),
```

**4. Logger**, si emite logs propios → registrarlo en `Class_debugging.py`. Máximo 3 o 4 agentes por logger,
agrupados por dominio (`Stock`, `EDGAR`, `Institucion`…): al ver `Agente.EDGAR ERROR` se sabe qué pipeline falló.

### La traza de un agente va a `agentes.log`, no al log común

- **El log común se borra cada dos días:** `handled_CacheLogger_name()` alterna `dashmain_log_even` /
  `dashmain_log_old` y elimina el otro al instanciar `Debugging`. Un agente de 24 h deja rastro un solo día.
- **Los 7 loggers `Agente.*`** (`Stock`, `Crypto`, `IA`, `Infra`, `Performa`, `EDGAR`, `Institucion`) escriben en
  `agentes.log` vía `_logger_a_su_archivo`, que rota por tamaño y queda fuera de la alternancia. `propagate=False`
  los saca del archivo común, el formato lleva `%(name)s` y el nivel se sigue manejando desde el panel Debugging.
  Es el mismo mecanismo de Preservation y GainsCapture en `agentes_venta.log`.
- **El tamaño es `2_500_000` con `backup_count=1`**, elegido por lo que alguien va a leer: 13.000 a 24.000 líneas,
  unos 6 meses. La serie larga vive en la BD; el log solo responde *¿corrió y qué escribió?*. El backup existe para
  no perder la línea justo cuando rota.
- Caso que lo destapó: la línea de resultado de `Agente_CryptoPositioning` del 2026-11-09 a las 11:11 no estaba en
  ningún archivo.
- **El `rowcount` de un upsert no es "filas escritas":** con `ON DUPLICATE KEY UPDATE` cuenta 1 por insert y 2 por
  update (1116 para 558 filas). El agente informa lo enviado, `len(filas)`, y usa el retorno solo para detectar el
  fallo: 0 con filas no vacías es `error_bd`. Así lo hace `sync_positioning_cartera`.

### Lo que hace `wait_rate` automáticamente

- `persist=True` → sobrevive reinicios: guarda el último run en `../tmp/agents_schedule.json`.
- **Un agente cuyo resultado vive solo en memoria (`DataHub`) va sin `persist`:** con `persist` el reinicio respeta
  el último run y el valor queda en su default hasta que vence el intervalo. Caso `Agente_CryptoBeta` (2026-12-07):
  el panel mostraba el %Mrg/Risk con el β 1,5 por defecto hasta que alguien abría Análisis. `Agente_StockBeta` salió
  de `persist` el mismo día. El β de cada cartera tiene un solo cálculo, que usan el agente y Análisis:
  `ServiciosCrypto.beta_cartera()` y `MarketScreen.beta_cartera(account)`.
- `desc` presente → se registra en `AGENTES_SCHEDULE` al importar el módulo. Sin `desc` no aparece en el panel de
  schedule.
- Si el agente ya tiene entrada estática en `AGENTES_SCHEDULE` (`Modulos_Utilitarios.py`), esa entrada manda y la
  `desc` del decorador se ignora. Caso `Agente_ExtractosWatcher`: su decorador va sin `desc`.
- `ventana=(desde, hasta)` → restringe la ejecución a esa franja horaria.

### Franja horaria: usar `ventana`, nunca una guarda dentro del agente

```python
@wait_rate(2592000, persist=True, ventana=(0, 6), desc="...", nivel=2)
def Agente_Nocturno(self):
    ...
```

- `ventana` se evalúa **antes** de llamar a la función y no toca `last_run`: el turno queda pendiente. `forced` y
  `_overdue` se saltan la ventana a propósito.
- **No** poner `if not (0 <= datetime.now().hour < 6): return` dentro del método. Todo retorno del agente sella
  `last_run`, así que el `return` temprano consume el turno sin trabajar y reinicia el reloj. Con intervalos largos
  el agente no corre nunca: el rescate `_overdue` mide `intervalo * 1.5`, y el contador vuelve a cero antes de
  llegar. Corregido el 2026-08-22 en 6 agentes.

---

## Base de datos — MySQL 8.x (schema: bdinv)

### Tipos de columna

- **Toda columna numérica nueva va en `float`** salvo motivo escrito. Es la convención de la BD: 111 columnas `float`
  contra 10 `decimal` en `AppTest/hijo_estructura.sql`. El resto de la tabla manda sobre cualquier criterio teórico
  de precisión.
- **Un `MODIFY COLUMN` copia el tipo de `SHOW CREATE TABLE`, nunca lo infiere.** MySQL no cambia solo el comentario:
  `MODIFY` repite la definición entera, y un tipo adivinado convierte los datos en silencio. La secuencia es
  `SHOW CREATE TABLE`, copiar la definición literal, agregarle el `COMMENT` y recién entonces ejecutar. Caso
  `inversion.deuda` (2026-09-21) en `20-Proyecto/ref-bd-columnas.md`.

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

Reglas que salen de los dos índices únicos. Los casos (el duplicado de FIRY en `market`, las 22 copias de cada fondo
en `funds`) están en `20-Proyecto/ref-bd-columnas.md` § "Índices únicos".

- **Un `INSERT IGNORE` necesita una clave única contra la que chocar.** Sin ella inserta todo: `funds` reinsertaba el
  padrón EDGAR entero en cada corrida.
- **`MarketScreen.insert()` recibe `account`.** Arma la lista de columnas desde `upd`, así que sin `account` la fila
  nace con `account` NULL, invisible para `load_symbols(account)` y `select(account=...)`.
- **`update()` devuelve `True`, `False` o `None`.** `False` es "la fila no existe" y `None` es fallo de BD. La
  existencia la decide el rowcount: `update()` siempre escribe `timestamp`, así que rowcount 0 solo puede ser "no
  existe". Quien inserta cuando no actualizó corta en `None`, como `update_tabla_market` (`DashMain.py`).
- **`update()` sin `account` arma `WHERE symbol=%s`** y pisa la fila de todas las cuentas.
- **`select()` devuelve `[], []` tanto si no hay filas como si falló.** El contrato se deja así a propósito, porque
  cambiarlo rompe a todos sus llamadores: nunca leerlo como "no existe" para decidir un insert.

### Columnas con semántica propia

Qué significa cada columna y la regla que sale de eso. El caso que lo destapó, lo medido, las fechas y las
reversiones, con la tabla de una línea por columna: `20-Proyecto/ref-bd-columnas.md`.

**`market`**

- **`timestamp` es la última modificación por cualquier motivo, precio incluido.** Para saber cuándo se recalculó
  algo están `inst_update` (corrida de `sync_13f_scores` con dato real; los `skipped` quedan NULL) y
  `categoria_update`.
- **`encartera`:** posición viva de esa cuenta. `'Y'` la pone `dividends_en_market_stock`; `'N'`, los dos caminos de
  baja de `update_inversion` (`baja()` y `update()`), con `position == 0`: el dust queda vivo a propósito. NULL es
  que nunca estuvo en cartera. Una `'N'` sin operaciones en `booktrading` es un ticker que cambió de empresa y
  vuelve a NULL en cada ciclo de Stock (`baja_excartera_sin_operaciones`, con alerta). `buscar_ticker` sin coincidencia devuelve la última fila: quien lo llama mira `found`.
- **`reingreso = 'N'`:** ex-cartera que no queremos de vuelta; `select_candidatos_ia` no la propone y
  `Agente_ReentryScanner` no la avisa. Ese agente avisa por Telegram la ex-cartera con Señal ≥ 3, ganancia realizada,
  precio bajo el costo de compra y sector no saturado (`RebalanceEngine.sector_saturado`). La pone una
  persona con `set_reingreso` (menú de Symbol del Screener), solo sobre `encartera = 'N'`, y recomprar la borra. Al
  quitarla, `reingreso_motivo` vuelve a NULL y `reingreso_update` queda sellada. En la columna Cart del Screener se
  ve `✗` en vez de `N`.
- **`inst_ownership_pct` / `inst_score`, un escritor por columna:** `sync_institutional` escribe el ownership de Yahoo
  (puede pasar de 1; la UI lo acota a 100%) y `sync_13f_scores` lo lee para su término del 40% y escribe solo el
  score. El ratio propio del 13F no se usa: el agregado duplica acciones. La frescura del
  ownership es el `last_run` de `Agente_InstitucionalScore`: hasta 24 h calcula, de 24 a 48 h difiere sin escribir,
  pasadas 48 h calcula y loguea ERROR. Si `tmp/agents_schedule.json` no se lee, no difiere.
- **`inst_score` va de −0,2 a 1 desde el 2026-12-23** y en la práctica de −0,15 a 0,71. El ownership entra como
  percentil dentro del grupo de `sec_form`, porque un ADR tiene la mayor parte de sus acciones fuera de los fondos
  que presentan 13F (BP: 14% contra 90% de mediana en 10-K). El conteo entra como `log(fh_count)` sobre el log del
  mayor de la corrida. Hasta ese día no tenía techo: el máximo era 2,30.
  Un símbolo sin 13F (sin cusip) no lo escribe la corrida: el score que tenga queda viejo. Ese día se pasaron a NULL
  los 30 que traían la escala anterior; el respaldo es `market_inst_score_bk_20261223`.
- **`sec_form`:** formulario anual del emisor en la SEC (`10-K`, `20-F`, `40-F`), el último de los cuatro
  trimestres del índice de EDGAR que ya baja `sync_edgar_funds`. Separa los grupos del percentil de ownership.
  NULL es sin dato (cik nuevo sin anual todavía, como XOM) y se mide en el grupo `10-K`; un formulario que no
  aparece en la corrida no pisa el guardado.
- **`consenso_suma` NULL es "no se emitió Señal":** menos de `MIN_VOTOS_SENAL` votos con dato (`— S/D`), o fuera de
  la cartera y la ex-cartera, que es lo único que calcula `refresh_consenso_tags`. Un 0 entraría al modelo Buy
  (`load_consenso_features`) como una Señal neutral medida.
- **`categoriaActivo` mezcla cómo se valúa (`I`/`S`/`N`) y qué es el activo (`X` fondo, `C` par cripto).** Es
  `NOT NULL`: el `insert` escribe `'N'` si el llamador la omite. `I`/`S` sale de `valoracion_historial`, y si paga lo
  decide `_paga_dividendo(traza, dividendRate)`, nunca el trailing de Yahoo. Una descarga vacía o una valoración que
  no decide nunca la degrada; `'N'` solo se asigna a quien no tiene ninguna. `categoria_update` se sella siempre,
  aunque falle, para que la rotación avance.
- **`'C'` se agrega query por query:** los filtros por categoría son listas negras. En un par, `lastPrice` sale de
  `regularMarketPrice`, `sharesOutstanding` y `floatShares` son el supply total y el circulante, y el volumen viene en
  USD: la Rotación de cripto divide por `marketCap` y tiene umbrales propios.
- **Los conteos van en `bigint`** (`volume`, `averageVolume`, las acciones de `valoracion_historia`): `float` es
  exacto solo hasta 2^24.

**`valoracion_historia`**

- **Lo que viene de `market` es copia del día de la foto, no un cálculo.** La lista es `_COLS_HISTORIA_EMPRESA`
  (`Mysql_Market.py`), compartida por la lectura y el insert: entra lo que no se puede volver a bajar; precio,
  volumen y dividendos se reconstruyen desde Yahoo. Cada foto lleva la regla del 13F de ese día.
- **Un 0 medido y un NULL sin dato no se promedian como lo mismo:** `eje_dividendo` 0 es "no paga" según el
  historial; `trailingAnnualDividendRate` es `DEFAULT NULL`, no el `'0'` de `market`; `val_cobertura` NULL es
  cobertura infinita (la trampa queda en `val_motivos`) o no medida; `fx_balance` NULL es misma moneda o sin tasa, y
  en los dos casos el componente no se convirtió.
- **`radar_version` dice con qué fuente se calcularon los ejes:** 1 = Yahoo, 2 = estados de la SEC. Sin ella la serie
  de cada eje cambia de definición el día de la migración y nada lo marca. Todas las filas son 1 hasta que el paso 6
  de `10-Memoria/idea-valoracion-sec.md` migre el primer eje.

**`valoracion_sec`**

- **Una fila por símbolo y período** (`uq_valoracion_sec(symbol, fin)`), con los importes en la moneda de los estados
  (`moneda`). Con `form` 10-K, 20-F o 40-F es el anual; con 10-Q, los 12 meses que cierran en ese 10-Q (anual +
  acumulado del año − acumulado del año anterior), nunca el trimestre suelto. Cada corrida calcula solo el último 10-Q y
  la fila anterior queda: corriendo una vez entre dos 10-Q, cada uno deja la suya desde el 2026-12-16. Quien presenta
  20-F o 40-F tiene solo anuales. Precio, `mcap` y múltiplos se miden al cierre del período (`fin`), con `fx_fin`, como
  los publica TradingView. `mcap` es el cierre de Yahoo, con sus splits deshechos salvo un cambio de la relación
  ADR/acción de quien presenta 20-F o 40-F, por las acciones de la SEC. Solo en 20-F o 40-F va además por el factor
  ADR de hoy (capitalización / precio de una sola consulta a Yahoo, sobre las acciones de la fila más reciente): en
  10-K, Yahoo cuenta solo la clase que cotiza. Si la empresa declara las acciones por ADS
  (`dei:EntityListingDepositoryReceiptRatio`) y cambiaron sin un split de Yahoo, el precio no lo trae y la fila va
  también por ese cambio hasta la de referencia, con `adr×` en `banderas` (BABA 2019, de 1 a 8). `acciones` es la
  carátula; si solo trae cada clase, la suma de las clases (SMR, LUNR). `presentado` es desde cuándo la foto semanal
  puede usar ese período. Una reexpresión pisa la fila: lo que se vio queda en la foto semanal.
- **`sic` vacío es un dato:** sin código y con `form` 10-K es una BDC; NULL es "no leído". `nii` se llena solo en una
  BDC, porque los aseguradores usan la misma etiqueta para su resultado de inversiones.
- **Hoy la escribe solo `AppTest/poc_valoracion_sec.py --guardar`**, con la cartera de Stock. `faltan` lista lo que
  la SEC no trajo y `banderas` marca `hueco`, `moneda:campo` y `ebit_aprox`.
- **`ruta:campo`, `salto:campo` y `nosuma:deuda` en `banderas` son la auditoría, no un defecto confirmado:** otra
  alternativa del campo lee más de un 20%, el ejercicio se aleja 3 veces de sus dos vecinos, o las líneas de deuda
  del balance del anual (su linkbase de cálculo) pasan la deuda leída en más de un 20% y en más del 1% de los
  activos. Lo revisado y correcto va en `revisados` y deja de marcarse; el arreglo va en las etiquetas (`comunes` o
  `propios`), nunca a mano en la fila. Las tres están en `AppTest/etiquetas_valoracion_sec.json`, con el motivo de
  cada una: un caso nuevo no toca el programa.
- **`deuda` 0 es medido: no tiene deuda** (`sin_deuda`). NULL con `deuda_sin_leer` es que declara un saldo de deuda
  que el mapeo no leyó; NULL sin bandera, que no se leyó el balance. `deuda_suma` es deuda sumada por instrumento,
  porque no declara un total, y puede quedar corta. Un saldo propio con nombre de deuda que no lo es (el pasivo por
  warrants de NNDM) va en `no_es_deuda` de sus `propios` y deja de impedir el 0. La deuda que se declara solo por
  instrumento, con dimensión y sin total, se lee en los `propios` con `etiqueta#Eje`, la suma entre los miembros del
  eje (las notas y la titulización de PFLT, en `CreditFacilityAxis`).
- **`pe`, `payout`, `roe` y `roa` van con operaciones continuas** (`res_neto − discontinuadas`, NULL leído como 0)
  desde el 2026-12-23, como Yahoo y TradingView: la venta de un negocio no mueve el ratio de ese año (SWK 2022: P/E
  10,8 con el neto, 67,6 con continuas). Los 12 meses toman sus tres partes de la misma alternativa de etiquetas.
- **`payout` es en caja:** dividendos pagados / resultado de operaciones continuas. Contra TradingView se compara con
  su payout de 12 meses, que también es en caja. El anual de TradingView es dividendo por acción / BPA y no coincide
  cuando un pago se corre de año (ABEV 2024: 28% contra 60%).

**13F, órdenes y alertas**

- **`fund_filings.processed`:** `0` en cola, `1` cargado, `2` no cargable y no se reintenta (sin XML en disco o
  fondo no registrado). Sin el 2 el filing se recorre en cada corrida sin avanzar.
- **`fund_holdings.value` está en USD.** La SEC pide el valor en dólares desde los filings del 2023-01-03 y en miles
  antes, así que `parse_13f_xml` recibe `filing_date` y multiplica por 1.000 solo los anteriores.
- **`fund_holdings.shares` es la suma de los renglones del XML** por cusip y `option_type`: un fondo reparte la
  tenencia en varias `infoTable`. Hasta el 2026-12-22 quedaba el último renglón.
- **Un cusip que `sync_13f_holdings` aprende entra con su historia:** el paso 1c relee los XML en disco con
  `registros_historia_13f` antes de cargar la corrida. Sin eso cada fondo que lo tiene se lee como nuevo (RIO
  marcaba 89% de compras el 2026-12-22).
- **`fh_count`, `fh_buy_ratio`, `fh_sell_ratio`, `new_entrants` y `full_exits` cuentan solo el fondo cuyo último
  13F es del período vigente** (`_ventanas_13f`, `Mysql_13F.py`: plazo de 45 días) y lo comparan con su 13F
  anterior. Sin 13F anterior, o sin filas del símbolo hasta esa fecha, el fondo cuenta en `fh_count` y no en la
  base. La presencia se mide en `fund_holdings`; la columna `operation` no entra en los conteos.
- **`order_trader.sync_broker`:** si la fila es fiable, independiente de `status`, que es lo que contestó el broker.
  `SIN_CONFIRMAR` cuenta como comprometida para el gate H5. `resolve_unconfirmed_orders(client, account, vehiculo)`
  la cruza por símbolo y disparo (`json_detalle.resultado.stop_final`, tolerancia 0,5%) y a la hora la marca
  `HUERFANA`.
- **`dedup_key`** (`symbol_decision_history`, `incidencias`): la parte estable del hecho, nunca el mensaje; NULL es un
  hecho único que no se agrupa. `veces` y `primera_vez` colapsan las repeticiones consecutivas en la fila.
- **`incidencias`:** entra solo por `DataHub.add_alert()` → `BDsystem.insert_incidencia()`. `leida` cierra el grupo,
  `registrar=False` manda sin dejar fila y `renotify` reenvía pasado el plazo. El reloj es `notificado`, el último
  envío real (NULL notifica), y el plazo lo mide `TIMESTAMPDIFF` dentro de MySQL: quien sella y quien mide usan el
  mismo reloj.

**Cartera y libro**

- **`inversion` guarda siempre USD.** La conversión vive en `posicion_a_usd()`; `divisa` y `factor_cambio` registran
  la ya aplicada, no la pendiente.
- **`inversion.dgyp`:** total diario de la posición contra `previousClose`, con `open` de respaldo. En el panel de
  Stock el precio (`mrkprice`, `open`, `dgyp`) es del websocket: el camino de portfolio llama
  `update_symbol_en_positions(..., solo_portfolio=True)`. El dividendo del panel es el total anual de la posición, y
  `p["dividendo"]` sigue siendo por acción. Lo calcula `TickerInfo.dividendo_yfinance` en los dos caminos; en un ETF,
  sin `previousClose`, usa el `mktPrice` de IB. El respaldo de yfinance lo decide `DataHub.ws_stock_connected`.
- **`inversion.conid`:** el listado donde operó esa cuenta, no "el" conid del ticker, que cotiza en varias bolsas;
  `select_inversion()` filtra por `account`. En FCI es el `codCAFCI`.
- **`inversion.deuda`:** solo la deuda de Binance por posición, así que `SUM(deuda)` no es la de la cartera. La
  consolidada es `DataHub.manager_GyP[v]["Debit"]`.
- **`booktrading.basico`:** costo medio después del hecho, solo con el libro: `(nw_producto - importe) / resto`. Lo
  consume Crypto manual; Stock lee el costo de IB. `recalculate_cost_chain` sella también `otros_activos.avgcost`. La
  deduplicación va por `idtrans` con `symbol`, nunca por hash, que incluye `fechahora`.
- **`booktrading.sell`:** `cantidad - sell` es lo vivo solo si `activa = 'Y'`; toda query que lea la columna filtra
  por `activa`.
- **`ib_flex_trades.exec_id`:** lo único que cruza contra `booktrading.idtrans`, desde el 2024-04-02. IB llama
  `exists_bt_trade_by_idtrans` sin `symbol`; Binance, con `symbol`, porque numera por par.
- **`booktrading.idtrans` en ARS/VES (P2P):** el `orderNumber` de la orden desde el 2026-12-06, y con eso entran al
  guard por `idtrans` de `insert_booktrading`. Antes era el `advNo` del anuncio, que se repite entre compras
  distintas: un `idtrans` repetido en una fila vieja de ARS/VES no es un duplicado.
- **`diaria_performance.Dividends`:** devengo en fecha ex. Contra el extracto de IB se compara con el mes desplazado.
- **`trazaplan.costobase`:** columna muerta. El costo base del paso es `tinversion`.

**Finanzas**

- **Todo consumidor que agrupe por período usa `FinanceScreen._SQL_FECHA`**, `COALESCE(billing_date, date)`:
  `billing_date` es el cierre del resumen que cobra la fila, y NULL si la fecha del movimiento ya es la del cobro.
- **`fin_categories`:** el grupo lo decide `category_type`, y la clase de gasto, `expense_class`: `fixed` +
  `variable` son el costo de vida base, `extraordinary` se promedia aparte, NULL si no es gasto.
- **`fin_accounts.tracked_since`:** antes de esa fecha un mes vacío no es hueco de carga. El default 2026-01-01 es el
  piso del módulo, no la apertura de la cuenta.

### Monitoreo del schema
`MyNode/server-api/lib/schemaHealth.js` es la única implementación: índices sin uso, full scans y buffer pool. La
usan los MCP `get_schema_health` / `get_slow_queries` y la tarea "Reporte Semanal MySQL" del Task Scheduler (lunes
8:00, `server-api/scripts/trigger-schema-health.ps1`), que deja el reporte en el Report Center.

Reemplazó a `SchemasSQL/mysql_index_analyzer.py`, que ya no está en el repo, y al reporte por Gmail de
`mysql-weekly-report`, retirado el 2026-07-12 porque duplicaba las consultas de `schemaHealth.js`.

---

## Diaria y gráfico de performance

Mediciones, casos y reversiones: `20-Proyecto/ref-diaria-performa.md`.

- **Un símbolo sin precio del día aporta su fila igual.** El `costo_base` de `performa_inversion` es la suma de los
  símbolos con fila en `diaria_performance` ese día: el que falta se lleva su costo. Las dos salidas de
  `detalle_book`, la cuarentena y la descarga vacía, registran el símbolo en `pendientes` con todas sus filas del
  libro. `carry_forward()` le escribe cada fecha con la cantidad y el costo de la fila vigente ese día, la ganancia
  y la comisión de sus movimientos y el último `AdjClose` conocido. Pasado el último movimiento, sigue solo si queda
  posición abierta. Escribe solo fechas posteriores a su última fila, y nada si todos los símbolos están en
  cuarentena. Hasta el 2026-12-07 tomaba solo la última fila, y una reconstrucción copiaba hacia atrás la cantidad
  y el costo del final (PBR, BACKLOG 116).
- **El validador compara precio, no valor.** `validate_performa` divide por `cantidad`, y el chequeo de costo compara
  solo días en que la cantidad no cambió (`LAG(cantidad)`): una compra o una venta mueven de verdad el valor y el
  costo medio.
- **Un hueco interior no lo rellena nadie.** La diaria escribe solo fechas posteriores a la última fila del símbolo.
  Ante un hueco el validador no purga: lo loguea a ERROR con el comando que lo repara,
  `AppTest/run_rebuild_diaria_cartera.py --desde <fecha>`.
- **La diaria del día D se escribe en D+2.** `diaria_app` toma, para cada símbolo con posición, el movimiento vigente
  en su última fila de la diaria y todos los posteriores. `detalle_book` descarta los movimientos posteriores a
  `f_hasta`, así que una reconstrucción no escribe el día de la corrida.
- **El `p_referencia` mide el índice entre dos fechas seguidas de la diaria**, nunca su retorno diario unido por
  fecha. Así el movimiento de un día con cotización y sin diaria entra en la fila siguiente. En FCI son los feriados
  argentinos, en los que ARS=X cotiza. Un solo armado: `_retorno_indice_en_fechas` (`Modulos_Comunes.py`), que usan
  `crea_dataframe_performa_Index` y `actualiza_performa_inversion`. Una fecha posterior a la última cotización queda
  NaN y el escritor la reintenta. Hasta el 2026-12-12 se perdía ese movimiento; ese día se recalculó la historia de
  FCI con `AppTest/run_corrige_p_referencia.py`, porque el escritor no reescribe lo guardado.
- **El gráfico de performance es espejo de `performa_inversion`**, nunca un recálculo desde `diaria_performance`.
  `performa_asset` lee `select_performa_inversion(account, vehiculo)` y arma `value + dividends + gyp_dia`. El índice
  sale de `p_referencia`, sin descarga de Yahoo.
- **`Agente_PerformaValidator` valida cada vehículo con su cuenta** (`get_sesion_by_vehiculo`). Hasta el 2026-12-07
  la pasada Crypto usaba la cuenta de Stock y la diaria de Crypto no se validaba (BACKLOG 108).
- **La performa de los últimos 30 días se corrige sola si la diaria cambia.** `proceso_update_performance`, en cada
  ciclo y en todos los vehículos, compara el `costo_base` guardado con la suma de la diaria del mismo día, que por
  construcción son iguales (tolerancia 1%). Desde el primer día distinto borra la performa
  (`purgar_desde(..., diaria=False)`) y la reescribe en la misma pasada. No borra sin el índice de referencia, y sin
  borrado no retrocede: `performa_inversion` no tiene clave única por fecha. Las diferencias de más de 30 días no se
  reconstruyen, por decisión del usuario (BACKLOG 115).
- **En FCI el escritor no depende de que entre diaria.** `schedule_diaria_performace` lo llama cuando entran filas y
  una vez por día por cuenta, como `schedule_diario` en Stock. Hasta el 2026-12-09 lo llamaba solo si el ciclo
  insertaba filas, y la performa de BBVA quedó parada del 10-15 al 12-04 con la diaria al día. Los fallos de la
  cadena del escritor loguean ERROR en `DiariaPerforma` y `Mysql`.
- **Abierto:** el valor de un símbolo en cuarentena queda congelado mientras la cuarentena se renueve.
- **Cerrado el 2026-12-07:** un símbolo en cuarentena el día de una venta ya no pierde su `gprealizadas`, porque
  `carry_forward` suma la ganancia y la comisión de los movimientos de cada fecha. Y la consulta de `diaria_app` ya
  no suma la posición con el movimiento del mes, que sacaba a un símbolo vivo (BACKLOG 114).

---

## Procedimiento de release

Pasos, assets y notas del release: `20-Proyecto/ref-release.md`. Se lee entero antes de taggear.

- **`version.py` (`VERSION`, `RELEASE_DATE`) se actualiza y se comitea antes del tag.**
- **`fin_banks` no entra en ningún dump de datos del hijo** (el paso `[4/4]` de `export_hijo.bat` y
  `03_data_referencia.sql` de `build_setup_hijo.bat`); su estructura sí. Guarda el login de los bancos, el repo es
  público y `mysqldump` no puede excluir columnas. Un `hijo_datos.sql` generado antes del 2026-11-29 no se sube: se
  regenera.
- **Toda tabla creada desde el último release entra en el `mysqldump` del paso `[3/4]` de `export_hijo.bat`.** La
  lista se escribe a mano, así que una tabla nueva no entra sola. **En pausa desde el 2026-12-05, con la versión
  hijo:** la lista no se mantiene y, al retomar, se compara contra `SHOW TABLES`
  (`20-Proyecto/ref-instalacion-hijo.md` § "Pausada el 2026-12-05 — cómo retomar"). La regla de `fin_banks` sigue.

---

## Obsidian — flujo de co-work

Vault: `C:\Users\InversionesWildaga\Documents\MyObsidian\AppOO\`. `10-Memoria/` es junction a la memoria de Claude
(`.claude/.../memory/`, los mismos archivos que Claude lee y escribe) y `20-Proyecto/` a `AppOO/Doc/`. Los docs se
comitean en el repo del vault, aparte del commit de código: que sean dos repos no los hace dos tareas.

### Checklist al INICIAR sesión

Antes de responder al primer mensaje de trabajo:

1. Leer `00-Home.md`: estado de los módulos y links relevantes.
2. Confirmar que `MEMORY.md`, que se carga solo, es coherente con eso.
3. **Antes de editar un repo que puede tener otra sesión en paralelo** (AppOO, el vault, `MyNode/server-api`), correr
   `git status` y `git log -3`. Si hay commits que esta sesión no generó, revisar qué cambiaron antes de seguir: evita
   duplicar trabajo o pisar cambios. El chequeo se repite cada vez que la sesión pasa a otro repo.

### Checklist al COMITEAR

Se ejecuta en **cada `git commit`**, no al final de la sesión: el último commit no vale más que el primero.

1. **¿El commit cambia el comportamiento que describe un doc?** El doc se actualiza en el mismo commit lógico, según
   el mapa de abajo. Un doc que describe código que ya no existe es peor que no tener doc: las decisiones de subir a
   PROD se leen desde ahí.
2. **¿Revierte o cambia de enfoque algo registrado como resuelto?** Se anota la reversión con el motivo y la entrada
   no se borra. Sin eso, la próxima lectura parece una regresión.
3. ¿Quedó sin registrar un acuerdo de UI o de columnas, un índice nuevo o un cambio de la BD?
4. ¿Una tabla de UI con el encabezado y la fila armados por separado los dejó en el mismo orden?
5. ¿Hay una decisión que guardar en la memoria?
6. ¿`00-Home.md` quedó desactualizado: módulo nuevo, estado cambiado?

#### Mapa código → doc

Si el commit toca el código de la izquierda, revisar el doc de la derecha antes de cerrar:

| Código | Doc a revisar |
|---|---|
| `_gains_capture_run`, `maximiza_sell_lotes`, `lotesGain*` | `20-Proyecto/design-gains-capture.md` |
| `_preservation_run_vehiculo`, `preservation_*` | `20-Proyecto/design-preservation.md` |
| `readCSV_sell`, `get_top_sell`, `csv_OptionSales_write`, `oportunidades_*` | `20-Proyecto/ref-oportunidades.md` |
| `DataHub` (class vars, config, `gains_config`) | `20-Proyecto/ref-datahub.md` |
| `Class_Screener`, consenso, votos | `20-Proyecto/ref-consenso.md` + sección "Screener y Consenso" en este archivo |
| `Class_BotCryptoUI` (`TradingBotSpot`, `BotManager`) | `20-Proyecto/spec-botcrypto.md` |
| `Class_IA_modelos`, `scalar_features`, etiquetado IA | `20-Proyecto/ref-modelos-ia.md` |
| `ConvergIA/Scanner_Sentimiento`, `Interprete_Sentimiento`, `ThemeMapper` | `20-Proyecto/design-sentimiento.md` |
| Agentes nuevos / `AGENTES_SCHEDULE` | sección "Patrón para agregar un nuevo agente" en este archivo |
| Cualquier columna de "Columnas con semántica propia" | esa sección en este archivo + `20-Proyecto/ref-bd-columnas.md` |
| `MarketScreen.insert` / `update` / `select`, índices de la BD | sección "Base de datos" en este archivo + `20-Proyecto/ref-bd-columnas.md` § "Índices únicos" |
| `add_alert`, `insert_incidencia`, tab Alertas | sección "Columnas con semántica propia" en este archivo + `20-Proyecto/ref-bd-columnas.md` § incidencias |
| `load_target_prices`, `api_vehiculo_iteractive`, columna Objetivo | `20-Proyecto/ref-precio-objetivo.md` + sección "Precio objetivo" en este archivo |
| `update_symbol_en_positions`, `procesa_stock`, `dividendo_yfinance`, `ib_offline_sync`, el dGyP y el dividendo del panel | `inversion.dgyp` en "Columnas con semántica propia" + `20-Proyecto/ref-bd-columnas.md` § `inversion.dgyp` |
| `sync_objetivo_cartera`, `Agente_ObjetivoCrypto`, `otros_activos.objetivo` | `20-Proyecto/ref-precio-objetivo.md` § Crypto + sección "Precio objetivo" en este archivo |
| `detalle_book`, `carry_forward`, `diaria_app`, `validate_performa`, `proceso_update_performance`, `_retorno_indice_en_fechas`, la cuarentena de la diaria | `20-Proyecto/ref-diaria-performa.md` + sección "Diaria y gráfico de performance" en este archivo |
| `performa_asset`, `select_performa_inversion`, el gráfico de performance | `20-Proyecto/ref-diaria-performa.md` § "Gráfico de performance" + sección "Diaria y gráfico de performance" en este archivo |
| `FinanceScreen`, `Class_Finance`, tablas `fin_*` | `20-Proyecto/spec-finanzas.md` (§0: objetivos, etapas, regla de KPIs, mapa de categorías) |
| `Class_AsesorIA`, `Chatbot` (vistas, `_enviar`) | `20-Proyecto/design-agente-ia.md` § "Asistente de Inversión (Chat)" |
| `trailingAnnualDividendRate`, `freeCashflow`, `totalDebt`, o cualquier cociente contra `lastPrice`/`marketCap` | sección "Moneda de los datos de Yahoo" en este archivo + `20-Proyecto/plan-valoracion.md` § 0.5 y § 0.6 |
| `valoracion_radar`, `sync_valoracion_semanal`, `Agente_ValoracionSemanal`, tabla `valoracion_historia` | `20-Proyecto/plan-valoracion.md` (Estado, § 5 y § 9) |
| `poc_valoracion_sec.py`, `etiquetas_valoracion_sec.json`, `insert_valoracion_sec`, tabla `valoracion_sec`, `valoracion_historia.radar_version` | `10-Memoria/idea-valoracion-sec.md` + "Columnas con semántica propia" en este archivo |
| `sync_market`, `cleanup_market`, `_motivo_fuera_de_universo`, `dividendo_maduro`, `Agente_CleanupMarket`, `MarketScreen.delete`, `market_salidas` | sección "Universo de `market`" en este archivo + `20-Proyecto/spec-consenso.md` § "Limpieza" |
| `version.py`, `buildExe.bat`, `AppTest/export_hijo.bat`, `AppTest/build_setup_hijo.bat` | `20-Proyecto/ref-release.md` + sección "Procedimiento de release" en este archivo |
| Cualquier hallazgo de la revisión Opus (H1–H10) | `30-Gestion/resultado-revision-opus-preservation-gainscapture.md` + `30-Gestion/BACKLOG.md` |
