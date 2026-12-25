from Modulos_Mysql import BDsystem
from Mysql_13F import Fondos13F
from Mysql_Market import MarketScreen
from Class_DataFrame import (
    set_yf_rate_limited,
    get_yfinance,
    chart_rendimiento_dividendos,
    draw_rentabilidad,
    draw_radar,
    color_senal,
    orden_senal,
    clave_senal,
)
from Modulos_Utilitarios import (
    is_null,
    is_none,
    mask_numero,
    define_FileCache,
    documentar_estructura,
    convierte_ticket_crypto,
    read_json_tmp,
    write_json_tmp,
)
from Class_customer import CustomTreeview
from Class_BrowserBridge import abrir_tradingview
from ConvergIA.ThemeMapper import load_sentiment, load_analysis, voto_tech_alignment
from AppValuations.consenso_score import (
    voto_net_relativo,
    voto_options,
    voto_analistas,
    voto_valuacion,
    voto_cobertura,
    voto_flujo,
    senal_consenso,
    senal_cripto,
    divergencia_cripto,
    UMBRAL_DIVERGENCIA_CRIPTO,
    DIAS_HISTORIA_DIVERGENCIA_CRIPTO,
)
from AppValuations.edgar_13f import SEC_HEADERS as _SEC_HEADERS, historia_13f, sec_tickers as _sec_tickers
from AppValuations.valoracion_radar import (
    valoracion_historial,
    pares_por_grupo,
    valoracion,
    ejes_radar,
    dividendo_maduro,
    monedas_de_balance,
    mediana_ejes,
    cambios_radar,
    avisos_radar,
    area_radar,
    COLUMNAS_EJES,
    UMBRAL_CAMBIO_EJE,
    MIN_PARES,
    literal_dividendo,
)
from Modulos_python import (
    tk,
    ttk,
    Figure,
    FigureCanvasTkAgg,
    W,
    S,
    N,
    datetime,
    timedelta,
    E,
    VERTICAL,
    HORIZONTAL,
    messagebox,
    simpledialog,
    timezone,
    time,
    re,
    requests,
    UserAgent,
    ThreadPoolExecutor,
    threading,
    logging,
    yf,
    math,
    np,
    pd,
    EmptyDataError,
    webbrowser,
)

_logger = logging.getLogger("Screener")


def _build_net_percentiles(cartera_rows):
    nets = sorted(
        [
            float(r.get("fh_buy_ratio") or 0.0) - float(r.get("fh_sell_ratio") or 0.0)
            for r in cartera_rows
            if r.get("fh_count")
        ]
    )
    if len(nets) < 3:
        return 0.2, 0.5
    n = len(nets)
    return nets[n // 3], nets[(2 * n) // 3]


def _build_flujo_percentiles(cartera_rows):
    vals = sorted(
        [
            max(
                -1.0,
                min(1.0, ((r.get("new_entrants") or 0) - (r.get("full_exits") or 0)) / max(r.get("fh_count") or 1, 1)),
            )
            for r in cartera_rows
            if r.get("fh_count")
        ]
    )
    if len(vals) < 3:
        return -0.1, 0.1
    n = len(vals)
    return vals[n // 3], vals[(2 * n) // 3]




_ETF_TYPES = {"ETF", "MUTUALFUND", "TRUST", "INDEX", "MONEYMARKET"}
# Simbolos que Yahoo reporta como quoteType='EQUITY' pero son fondo/trust. Override por
# simbolo, no por nombre: el criterio por nombre ('trust', 'fund') marca 125 filas de market,
# entre ellas REITs con analistas (DLR, MPT) y 7 bancos operativos (NTRS, TRMK, WASH...)
_ETF_SYMBOLS = {"PHYS"}

# Filtros BETA y MARKET CAP del panel del Screener: valor del botón -> rango [desde, hasta)
_RANGOS_BETA = {"Low": (-math.inf, 0.5), "Medium": (0.5, 1.5), "High": (1.5, math.inf)}
_RANGOS_MARKET_CAP = {
    "Mega": (200e9, math.inf),
    "Large": (10e9, 200e9),
    "Medium": (2e9, 10e9),
    "Small": (300e6, 2e9),
    "Micro": (50e6, 300e6),
    "Nano": (-math.inf, 50e6),
}

# Columna Cart: una ex-cartera marcada para no recomprar (market.reingreso = 'N') se ve distinta de las demás 'N'
_CART_NO_REINGRESO = "✗"


def rotacion_tag(categoria, volume, market_cap, float_shares, shares_outstanding):
    """Banda de rotacion del volumen. Unico dueno de los umbrales: los consumen el Screener y la
    ventana de Senal Cripto, que leen la fila con estructuras distintas (tupla con indice y dict).

    En cripto el volumen de Yahoo viene en USD, no en unidades, asi que el divisor es el marketCap
    y no el supply: dividir USD por unidades daba BTC 831 -> "EXTREMA" fijo. El ratio resultante es
    exactamente el volume24HrMarketCapPercent del propio info. Los umbrales tambien son propios:
    los 17 pares medidos el 2026-11-08 caen entre 0,0111 (BTC) y 0,2441 (FDUSD), o sea los 17 en
    "BAJA" con el corte 0,3 de las acciones.
    """
    if categoria == "C":
        divisor, cortes = market_cap, (0.20, 0.10, 0.04)
    else:
        divisor, cortes = float_shares or shares_outstanding, (3.0, 1.0, 0.3)
    try:
        divisor = float(divisor)
        volume = float(volume)
    except (TypeError, ValueError):
        return ""
    if not divisor or not volume:
        return ""
    ratio = volume / divisor
    if ratio >= cortes[0]:
        return "⚡ EXTREMA"
    if ratio >= cortes[1]:
        return "↑↑ ALTA"
    if ratio >= cortes[2]:
        return "↑ MEDIA"
    return "— BAJA"


def val_div_tag(row):
    """Literal Val Div de una fila de market (dict): la valoración por dividendo con la traza guardada y el precio de
    la fila, sin pares ni descarga. La usan el Screener y la ventana Señal Stock. Vacío en fondos y pares cripto."""
    if not row or row.get("categoriaActivo") in ("X", "C"):
        return ""
    v = valoracion(row)
    return literal_dividendo(v["desvio"], v["trampa"])


def bind_tv_web_menu(
    tree, win, colors=None, col_symbol="#1", get_url=None, on_analisis=None, extras=None, on_historia=None
):
    """Agrega menú contextual TradingView/Web/Análisis al hacer click en columna Symbol de un Treeview.

    Args:
        tree: ttk.Treeview al que se aplica el binding.
        win: ventana padre (para cerrar menú al clickear afuera).
        colors: dict con 'bgcolor' y 'cgcolor' (opcional).
        col_symbol: columna que activa el menú (default '#1').
        get_url: callable(symbol) → url str | None (opcional).
        on_analisis: callable(symbol) → None (opcional). Si se pasa, agrega opción "Análisis".
        extras: callable(symbol) → [(texto, accion)] (opcional). Opciones que dependen del símbolo, al pie.
        on_historia: callable(symbol) → None (opcional). Si se pasa, agrega opción "Historia".
    """
    bgcolor = (colors or {}).get("bgcolor", "black")
    cgcolor = (colors or {}).get("cgcolor", "DarkCyan")

    def _on_click(event):
        if tree.identify_region(event.x, event.y) != "cell":
            return
        if tree.identify_column(event.x) != col_symbol:
            return
        item = tree.identify_row(event.y)
        if not item:
            return
        tree.selection_set(item)
        values = tree.item(item, "values")
        symbol = str(values[0]).strip() if values else item
        if not symbol:
            return

        menu = tk.Toplevel(win)
        menu.overrideredirect(True)
        menu.configure(bg=bgcolor)
        menu.attributes("-topmost", True)

        btn_cfg = dict(
            bg=bgcolor,
            fg="white",
            activebackground="#2a5298",
            activeforeground="white",
            relief=tk.FLAT,
            anchor="w",
            font=("Arial", 10),
            width=15,
            pady=2,
            cursor="hand2",
        )

        tk.Label(menu, text=f"  {symbol}", bg=bgcolor, fg=cgcolor, font=("Arial", 10, "bold"), anchor="w").pack(
            fill=tk.X
        )
        tk.Frame(menu, bg="white", height=1).pack(fill=tk.X, padx=2)
        tk.Button(
            menu,
            text="TradingView",
            command=lambda: (menu.destroy(), abrir_tradingview(symbol, vehiculo="Stock")),
            **btn_cfg,
        ).pack(fill=tk.X, padx=1, pady=(0, 1))

        def _web(sym=symbol):
            menu.destroy()
            url = get_url(sym) if get_url else None
            if not url:
                try:
                    url = yf.Ticker(sym).info.get("website") or ""
                except Exception:
                    pass
            if url:
                webbrowser.open(str(url))

        tk.Frame(menu, bg="white", height=1).pack(fill=tk.X, padx=2)
        tk.Button(menu, text="Web", command=_web, **btn_cfg).pack(fill=tk.X, padx=1, pady=(0, 1))

        fijas = [(t, a) for t, a in (("Análisis", on_analisis), ("Historia", on_historia)) if a]
        for texto, accion in fijas + (extras(symbol) if extras else []):
            tk.Frame(menu, bg="white", height=1).pack(fill=tk.X, padx=2)
            tk.Button(
                menu,
                text=texto,
                command=lambda a=accion, sym=symbol: (menu.destroy(), a(sym)),
                **{**btn_cfg, "width": max(15, len(texto))},
            ).pack(fill=tk.X, padx=1, pady=(0, 1))

        menu.geometry(f"+{win.winfo_pointerx() + 5}+{win.winfo_pointery()}")
        menu.update_idletasks()
        menu.grab_set()

        def _on_menu_click(e, m=menu):
            if m.winfo_exists() and not (0 <= e.x <= m.winfo_width() and 0 <= e.y <= m.winfo_height()):
                m.destroy()

        menu.bind("<Button-1>", _on_menu_click, add="+")
        menu.bind("<Escape>", lambda e: menu.destroy())

    tree.bind("<Button-1>", _on_click)


class Screener(tk.Frame):
    def __init__(self, master=None, account=None, colors=None, accounts=None):
        super().__init__(master)
        self.root = ttk.Frame(master, padding=(1, 1, 1, 1), style="B.TFrame")
        self.account = account
        # Universo visible del Screener. self.account sigue siendo la cuenta de la pantalla
        # (salud, booktrading, sentimiento); accounts solo ensancha la lectura de market para
        # que los pares cripto -- que viven en otra cuenta -- entren en la lista y en "En Cartera".
        self.accounts = [a for a in (accounts or [account]) if a]
        self.colors = colors
        self.config(bg="black")
        self.s_country = None
        self.s_sector = None
        self.s_tipo = "Dividends"
        self.s_beta = None
        self.s_market = None
        self.s_entry = None
        self.s_encartera = False
        self.s_excartera = False
        self.tree = None
        self.panel = None
        self.options = None
        self.wi20 = None
        self.root.pack(side=tk.LEFT)
        self.market = None
        self._inst_win = None
        self._cripto_win = None
        self._radar_win = None
        self._historia_win = None
        self._cand_win = None
        self._exp_win = None
        self._analisis_win = None
        self.ix = []
        self.ctree = []  # poblado en widgets_screener vía _COL_DEFS
        self.ctree_widget = None  # instancia CustomTreeview

        # Accesos MySql ----------------------------------------------------------------------------------------------
        self.ScMarket = MarketScreen()

        self.start()

    # Start Screener
    def start(self):
        # carga de datos e insert treeview
        self.market, self.ix = self.ScMarket.select(
            account=self.accounts,
            tipo=self.s_tipo,
            country=self.s_country,
            sector=self.s_sector,
            name=self.s_entry,
            symbol=self.s_entry,
        )

        self.widgets_screener()
        self.update_screener()

    def widgets_screener(self):

        def sort_treeview(tree, col, reverse):
            xlis = [(tree.set(k, col), k) for k in tree.get_children("")]
            xlis.sort(reverse=reverse)

            # Reordenar los elementos en el treeview
            for index, (val, k) in enumerate(xlis):
                tree.move(k, "", index)

            tree.heading(col, text=col, command=lambda: sort_treeview(tree, col, not reverse))
            i = 0
            for item in tree.get_children():
                xtag = "even" if i % 2 == 0 else "odd"
                tree.item(item, tags=(xtag,))
                i += 1

        def get_select(*args):
            self.s_tipo = tipo.get()
            self.s_beta = beta.get()
            self.s_entry = entry.get()
            self.s_market = mkt_c.get()
            self.s_encartera = encartera_var.get()
            self.s_excartera = excartera_var.get()

            # mutuamente excluyentes: el último activado desactiva el otro
            if self.s_encartera and self.s_excartera:
                if encartera_var.get():
                    self.s_excartera = False
                    excartera_var.set(False)
                else:
                    self.s_encartera = False
                    encartera_var.set(False)

            self.s_beta = self.s_beta if not is_null(self.s_beta) else None
            self.s_entry = self.s_entry if not is_null(self.s_entry) else None
            self.s_market = self.s_market if not is_null(self.s_market) else None

        def update_window(tipo):

            if tipo == "reset":
                self.s_country = None
                self.s_sector = None
                self.s_tipo = "Dividends"
                self.s_beta = None
                self.s_market = None
                self.s_entry = None
                self.s_encartera = False
                self.s_excartera = False
                encartera_var.set(False)
                excartera_var.set(False)
                beta.set("")
                mkt_c.set("")

            self.after(1, self.filtra_seleccion)

        def country_select(event):
            try:
                seleccion = event.widget.curselection()
                if seleccion:
                    indice = seleccion[0]
                    self.s_country = event.widget.get(indice)
            except Exception as e:
                messagebox.showerror("Error", str(e))

        def sector_select(event):
            try:
                seleccion = event.widget.curselection()
                if seleccion:
                    indice = seleccion[0]
                    self.s_sector = event.widget.get(indice)
            except Exception as e:
                messagebox.showerror("Error", str(e))

        try:

            self.win = ttk.Frame(self.root, padding=(5, 5, 5, 5), style="B.TFrame")
            self.panel = ttk.Frame(self.win, padding=(5, 5, 5, 5), style="B.TFrame")
            self.options = ttk.Frame(self.win, padding=(5, 5, 5, 5), style="C.TFrame")
            self.win.pack(fill=tk.BOTH)
            self.options.pack(side=tk.RIGHT, fill=tk.Y)  # options PRIMERO → se reserva espacio derecho
            self.panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)  # panel llena lo restante

            # --- CustomTreeview con columnas fijas ---
            _FIXED = ["symbol", "shortName", "categoriaActivo", "encartera"]
            _COL_DEFS = [
                # (db_field, header, width, anchor)
                ("symbol", "Symbol", 70, "w"),
                ("shortName", "Name", 200, "w"),
                ("categoriaActivo", "Status", 45, "center"),
                ("encartera", "Cart", 35, "center"),
                ("lastPrice", "Last", 70, "e"),
                ("rotacion", "Rotación", 80, "center"),
                ("inst_score", "Inst Score", 75, "e"),
                ("inst_ownership_pct", "Inst %", 65, "e"),
                ("fh_count", "13F Inst", 65, "e"),
                ("fh_buy_ratio", "13F Buy%", 65, "e"),
                ("fh_sell_ratio", "13F Sell%", 65, "e"),
                ("fh_call_shares", "CALL", 70, "e"),
                ("fh_put_shares", "PUT", 70, "e"),
                ("delta_call_shares", "ΔCall", 75, "e"),
                ("delta_put_shares", "ΔPut", 75, "e"),
                ("new_entrants", "+Nuevos", 60, "e"),
                ("full_exits", "-Salidas", 65, "e"),
                ("fh_total_value", "13F Value", 90, "e"),
                ("volume", "Volume", 80, "e"),
                ("averageVolume", "Avg Vol", 80, "e"),
                ("country", "Country", 100, "w"),
                ("sector", "Sector", 120, "w"),
                ("industry", "Industry", 160, "w"),
                ("currency", "Cur", 35, "center"),
                ("previousClose", "Prev", 70, "e"),
                ("open", "Open", 70, "e"),
                ("fiftyTwoWeekHigh", "52W H", 70, "e"),
                ("fiftyTwoWeekLow", "52W L", 70, "e"),
                ("fiftyDayAverage", "50D Avg", 70, "e"),
                ("twoHundredDayAverage", "200D Avg", 70, "e"),
                ("_50d_vs_price", "50D %", 65, "e"),
                ("_200d_vs_price", "200D %", 65, "e"),
                ("marketCap", "Mkt Cap", 85, "e"),
                ("beta", "Beta", 55, "e"),
                ("trailingPE", "P/E", 60, "e"),
                ("forwardPE", "Fwd P/E", 65, "e"),
                ("priceToBook", "P/B", 55, "e"),
                ("pegRatio", "PEG", 55, "e"),
                ("trailingPegRatio", "T-PEG", 55, "e"),
                ("trailingEps", "EPS", 60, "e"),
                ("forwardEps", "Fwd EPS", 65, "e"),
                ("dividendRate", "Div $", 65, "e"),
                ("dividendYield", "Div %", 65, "e"),
                ("valDiv", "Val Div", 70, "e"),
                ("exDividendDate", "ExDiv", 75, "w"),
                ("payoutRatio", "Payout", 65, "e"),
                ("fiveYearAvgDividendYield", "5Y Yield", 65, "e"),
                ("trailingAnnualDividendRate", "Ann Div $", 70, "e"),
                ("trailingAnnualDividendYield", "Ann Div %", 70, "e"),
                ("lastDividendValue", "Last Div", 65, "e"),
                ("nextDividend", "Next Div", 65, "e"),
                ("ttmDividends", "TTM Div", 65, "e"),
                ("targetHighPrice", "Tgt High", 70, "e"),
                ("targetLowPrice", "Tgt Low", 70, "e"),
                ("targetMeanPrice", "Tgt Mean", 70, "e"),
                ("returnOnEquity", "ROE", 60, "e"),
                ("returnOnAssets", "ROA", 60, "e"),
                ("earningsGrowth", "E Growth", 70, "e"),
                ("revenueGrowth", "R Growth", 70, "e"),
                ("freeCashflow", "Free CF", 80, "e"),
                ("grossMargins", "Gross M", 65, "e"),
                ("ebitdaMargins", "EBITDA M", 70, "e"),
                ("operatingMargins", "Op M", 60, "e"),
                ("inst_top_holder", "Top Holder", 160, "w"),
                ("totalDebt", "Total Debt", 85, "e"),
                ("lastFiscalYearEnd", "FY End", 75, "w"),
                ("firstTradeDateEpochUtc", "IPO", 75, "w"),
                ("financialCurrency", "Fin Cur", 55, "center"),
                ("website", "Website", 200, "w"),
            ]
            self.ctree = [c[0] for c in _COL_DEFS]
            col_align = {col_id: {"anchor": anc, "width": w} for col_id, _, w, anc in _COL_DEFS}

            # Prevenir que self.panel se expanda por las columnas del treeview (3500px+)
            self.panel.pack_propagate(False)

            # Frame contenedor en grid dentro de self.panel
            tree_frame = ttk.Frame(self.panel, style="B.TFrame")
            tree_frame.grid(column=0, row=6, columnspan=3, rowspan=4, sticky=(N, S, E, W))
            self.panel.columnconfigure(0, weight=1)  # tree_frame llena el ancho del panel

            self.ctree_widget = CustomTreeview(
                master=tree_frame,
                columns=self.ctree,
                fixed_columns=_FIXED,
                show_vscroll=True,
                show_hscroll=True,
                sort_columns=True,
                height=27,
                column_alignments=col_align,
                show_headings=True,
            )

            # Los tk.Frame internos de CustomTreeview no heredan ttk styles — forzar bg negro
            self.ctree_widget.master.configure(bg="black")
            self.ctree_widget.heard.configure(bg="black")
            self.ctree_widget.right.configure(bg="black")

            # Sobrescribir heading text y anchor (CustomTreeview pone text=col_id por defecto)
            # También fijar stretch=NO para que el scrollbar horizontal funcione
            for col_id, col_text, col_width, col_anchor in _COL_DEFS:
                _t = self.ctree_widget.tree_fixed if col_id in _FIXED else self.ctree_widget.tree_scroll
                _t.heading(col_id, text=col_text, anchor=col_anchor)
                _t.column(
                    col_id,
                    width=col_width,
                    minwidth=max(30, col_width // 2),
                    stretch=tk.NO,
                )

            def _on_fixed_select(event):
                sel = self.ctree_widget.tree_fixed.selection()
                if sel:
                    self.ctree_widget.tree_scroll.selection_set(sel)
                    self.ctree_widget.tree_scroll.see(sel[0])

            def _on_scroll_click(event):
                row = self.ctree_widget.tree_scroll.identify_row(event.y)
                if not row:
                    return
                self.ctree_widget.tree_scroll.selection_set(row)
                self.ctree_widget.tree_fixed.selection_set(row)
                self.ctree_widget.tree_fixed.see(row)

            self.ctree_widget.tree_fixed.bind("<<TreeviewSelect>>", _on_fixed_select)
            self.ctree_widget.tree_scroll.bind("<ButtonRelease-1>", _on_scroll_click)

            def _open_website(event):
                tree = event.widget
                col = tree.identify_column(event.x)
                col_id = tree.column(col, "id") if col else ""
                if col_id != "website":
                    return
                sel = tree.selection()
                if not sel:
                    return
                iid = sel[0]
                fixed_vals = self.ctree_widget.tree_fixed.item(iid, "values")
                if not fixed_vals:
                    return
                symbol = fixed_vals[0]
                url = next(
                    (
                        row[self.ix.index("website")]
                        for row in self.market
                        if row[self.ix.index("symbol")] == symbol and self.ix.count("website")
                    ),
                    None,
                )
                if url and str(url).startswith("http"):
                    webbrowser.open(str(url))

            self.ctree_widget.tree_scroll.bind("<Double-1>", _open_website)

            bind_tv_web_menu(
                self.ctree_widget.tree_fixed,
                self.root,
                colors=self.colors,
                on_analisis=self._analisis_for_symbol,
                extras=self._reingreso_opciones,
                on_historia=self._show_historia,
            )

            # set position of all above objects by pack panel
            imagen_tk = BDsystem.select_image(idd=200, size=(32, 32))

            entry = ttk.Entry(
                self.panel,
                width=58,
                justify="left",
                font=("Arial", 22),
                style="C.TButton",
            )
            search = tk.Button(
                self.panel,
                image=imagen_tk,
                bg=self.colors["bgcolor"],
                relief=tk.FLAT,
                command=self.filtra_seleccion,
            )
            search.imagen = imagen_tk
            entry.grid(column=1, row=0, columnspan=3, pady=5)
            search.grid(column=0, row=0, sticky=E, pady=5)
            entry.bind("<KeyRelease>", get_select)

            self.insert_treeview()

            # Windows 2 (right)
            self.wi20 = ttk.Frame(self.options, padding=(5, 5, 5, 5), style="C.TFrame")
            self.wi20.grid(column=0, row=20, padx=0, pady=10, sticky=(N, S, E, W))
            apply = tk.Button(
                self.wi20,
                text="Apply",
                width=6,
                bg="gray",
                fg="white",
                command=lambda: update_window("apply"),
            )
            reset = tk.Button(
                self.wi20,
                text="Reset",
                width=6,
                bg="gray",
                fg="white",
                command=lambda: update_window("reset"),
            )

            # filtro tipo de activo rnb1
            tipo = tk.StringVar()
            tipo.set(self.s_tipo)
            tipo.trace("w", get_select)
            encartera_var = tk.BooleanVar()
            encartera_var.set(self.s_encartera)
            encartera_var.trace("w", get_select)
            excartera_var = tk.BooleanVar()
            excartera_var.set(self.s_excartera)
            excartera_var.trace("w", get_select)
            tp1 = ttk.Label(self.options, text="TIPO DE ACTIVO ::", style="C.TLabel")
            tp2 = ttk.Radiobutton(
                self.options,
                text="Stock Dividends",
                variable=tipo,
                value="Dividends",
                style="C.TRadiobutton",
            )
            tp3 = ttk.Radiobutton(
                self.options,
                text="Stock Trend",
                variable=tipo,
                value="Trend",
                style="C.TRadiobutton",
            )
            tp5 = ttk.Checkbutton(
                self.options,
                text="En Cartera",
                variable=encartera_var,
                style="C.TRadiobutton",
            )
            tp6 = ttk.Checkbutton(
                self.options,
                text="Ex Cartera",
                variable=excartera_var,
                style="C.TRadiobutton",
            )

            tp1.grid(column=0, row=0, sticky=W, pady=1)
            tp2.grid(column=0, row=1, sticky=W, padx=10)
            tp3.grid(column=0, row=2, sticky=W, padx=10)
            tp5.grid(column=0, row=3, sticky=W, padx=10)
            tp6.grid(column=0, row=4, sticky=W, padx=10)

            # filtro Beta de activo rnb2
            beta = tk.StringVar()
            beta.set(self.s_beta or "")
            beta.trace("w", get_select)
            bt1 = ttk.Label(self.options, text="BETA ::", style="C.TLabel")
            bt2 = ttk.Radiobutton(
                self.options,
                text="Low (<0.5)",
                variable=beta,
                value="Low",
                style="C.TRadiobutton",
            )
            bt3 = ttk.Radiobutton(
                self.options,
                text="Medium (0.5-1.5)",
                variable=beta,
                value="Medium",
                style="C.TRadiobutton",
            )
            bt4 = ttk.Radiobutton(
                self.options,
                text="High (>1.5)",
                variable=beta,
                value="High",
                style="C.TRadiobutton",
            )

            bt1.grid(column=0, row=5, sticky=W, pady=10)
            bt2.grid(column=0, row=6, sticky=W, padx=10)
            bt3.grid(column=0, row=7, sticky=W, padx=10)
            bt4.grid(column=0, row=8, sticky=W, padx=10)

            # filtro Market CAP de activo rnb3
            mkt_c = tk.StringVar()
            mkt_c.set(self.s_market or "")
            mkt_c.trace("w", get_select)
            mt1 = ttk.Label(self.options, text="MARKET CAP ::", style="C.TLabel")
            mt2 = ttk.Radiobutton(
                self.options,
                text="Mega (>$200B)",
                variable=mkt_c,
                value="Mega",
                style="C.TRadiobutton",
            )
            mt3 = ttk.Radiobutton(
                self.options,
                text="Large ($10B-$200B)",
                variable=mkt_c,
                value="Large",
                style="C.TRadiobutton",
            )
            mt4 = ttk.Radiobutton(
                self.options,
                text="Medium ($2B-$10B)",
                variable=mkt_c,
                value="Medium",
                style="C.TRadiobutton",
            )
            mt5 = ttk.Radiobutton(
                self.options,
                text="Small ($300M-$2B)",
                variable=mkt_c,
                value="Small",
                style="C.TRadiobutton",
            )
            mt6 = ttk.Radiobutton(
                self.options,
                text="Micro ($50M-$300M)",
                variable=mkt_c,
                value="Micro",
                style="C.TRadiobutton",
            )
            mt7 = ttk.Radiobutton(
                self.options,
                text="Nano (<$50M)",
                variable=mkt_c,
                value="Nano",
                style="C.TRadiobutton",
            )

            mt1.grid(column=0, row=9, sticky=W, pady=10)
            mt2.grid(column=0, row=10, sticky=W, padx=10)
            mt3.grid(column=0, row=11, sticky=W, padx=10)
            mt4.grid(column=0, row=12, sticky=W, padx=10)
            mt5.grid(column=0, row=13, sticky=W, padx=10)
            mt6.grid(column=0, row=14, sticky=W, padx=10)
            mt7.grid(column=0, row=15, sticky=W, padx=10)

            # filtro sector rnb4
            st1 = ttk.Label(self.options, text="SECTOR ::", style="C.TLabel")
            sector = tk.Listbox(self.options, width=24, height=5)
            sector.bind("<<ListboxSelect>>", sector_select)
            s_scroll = ttk.Scrollbar(self.options, orient=tk.VERTICAL, command=sector.yview)
            sector.config(yscrollcommand=s_scroll.set)
            st1.grid(column=0, row=16, sticky=W, pady=10)
            sector.grid(column=0, row=17, sticky=W, padx=10)
            s_scroll.grid(column=1, row=17, sticky=(W, N + S))

            d_sector, d_country = self.sector_country()
            sector.insert(tk.END, "None")
            for keys in d_sector:
                sector.insert(tk.END, keys)

            # filtro country rnb5
            ct1 = ttk.Label(self.options, text="COUNTRY ::", style="C.TLabel")
            country = tk.Listbox(self.options, width=24, height=5)
            country.bind("<<ListboxSelect>>", country_select)
            c_scroll = ttk.Scrollbar(self.options, orient=tk.VERTICAL, command=country.yview)
            country.config(yscrollcommand=c_scroll.set)

            country.insert(tk.END, "None")
            for keys in d_country:
                country.insert(tk.END, keys)

            ct1.grid(column=0, row=18, sticky=W, pady=10)
            country.grid(column=0, row=19, sticky=W, padx=10)
            c_scroll.grid(column=1, row=19, sticky=(W, N + S))

            apply.grid(column=0, row=20, sticky=E, padx=20, pady=20)
            reset.grid(column=1, row=20, sticky=E, columnspa=2, pady=20)

            btn_line = ttk.Frame(self.panel, style="B.TFrame")
            btn_line.grid(column=0, row=10, columnspan=3, sticky=tk.EW, padx=8, pady=(6, 4))

            btn_frame = tk.Frame(btn_line, bg="black")
            health_frame = tk.Frame(btn_line, bg="black")
            btn_frame.pack(side=tk.LEFT)
            health_frame.pack(side=tk.RIGHT, padx=10)

            ttk.Button(
                btn_frame,
                text="Señal Stock",
                width=12,
                command=self._show_institucionales_cartera,
            ).pack(side=tk.LEFT, padx=(0, 6), pady=5)

            ttk.Button(
                btn_frame,
                text="Señal Cripto",
                width=12,
                command=self._show_cripto_cartera,
            ).pack(side=tk.LEFT, padx=(0, 6), pady=5)

            ttk.Button(
                btn_frame,
                text="Radar",
                width=8,
                command=self._show_radar_cartera,
            ).pack(side=tk.LEFT, padx=(0, 6), pady=5)

            ttk.Button(
                btn_frame,
                text="Candidatos",
                width=10,
                command=self._show_youtube_candidatos,
            ).pack(side=tk.LEFT, padx=(0, 6), pady=5)


            ttk.Button(
                btn_frame,
                text="Modelo",
                width=10,
                command=lambda: documentar_estructura("Screener", self, self.colors),
            ).pack(side=tk.LEFT, padx=(0, 6), pady=5)

            ttk.Button(
                btn_frame,
                text="Canales YT",
                width=10,
                command=self._show_youtube_canales,
            ).pack(side=tk.LEFT, padx=(0, 6), pady=5)

            # Status bar — health check pipeline 13F (derecha)
            self._health_labels = {}
            for key, texto in (
                ("pendientes", "📋 pendientes"),
                ("por_renovar", "🔄 por renovar"),
                ("inconsistencias", "⚠ inconsistencias"),
            ):
                lbl = tk.Label(
                    health_frame,
                    text=f"— {texto}",
                    bg="black",
                    fg="#555555",
                    font=("Arial", 8),
                )
                lbl.pack(side=tk.RIGHT, padx=6)
                self._health_labels[key] = lbl

            self.after(200, self._refresh_screener_health)
        except Exception as e:
            _logger.error("widgets_screener(): {}".format(e))

    def update_screener(self):

        self.filtra_seleccion()

        self.after(9000000, self.update_screener)

    def sector_country(self) -> list:
        s_datos, c_datos = list(), list()
        for keys in self.market:
            if not is_null(keys[self.ix.index("sector")]):
                if keys[self.ix.index("sector")] not in s_datos:
                    s_datos.append(keys[self.ix.index("sector")])

            if not is_none(keys[self.ix.index("country")]):
                if keys[self.ix.index("country")] not in c_datos:
                    c_datos.append(keys[self.ix.index("country")])

        return s_datos, c_datos

    # carga datos en treeview()
    def insert_treeview(self):
        ix = self.ix

        def _g(key):
            try:
                v = keys[ix.index(key)]
                return v if not is_none(v) else None
            except (ValueError, IndexError):
                return None

        def _price(v):
            return f"{v:.2f}" if v is not None else ""

        def _pct(v):
            return f"{v:.1%}" if v is not None else ""

        def _yield(v):
            # dividendYield almacenado como porcentaje (7.44 = 7.44%), no decimal
            return f"{float(v):.1f}%" if v is not None else ""

        def _sma_pct(price, sma):
            try:
                p, s = float(price), float(sma)
                return f"{(p - s) / s * 100:+.1f}%" if s else ""
            except (TypeError, ValueError):
                return ""

        def _shares_m(v):
            return f"{float(v) / 1_000_000:.1f}M" if v and float(v) > 0 else ""

        def _delta_m(v):
            if v is None:
                return ""
            f = float(v) / 1_000_000
            return f"{f:+.1f}M" if f != 0 else ""

        def _big(v):
            return mask_numero(v or 0) if v is not None else ""

        def _date(v):
            try:
                return f"{v:%y-%b-%d}" if v else ""
            except:
                return str(v) if v else ""

        def _rotacion(row_keys):
            def _col(nombre):
                return row_keys[ix.index(nombre)] if nombre in ix else None

            return rotacion_tag(
                _col("categoriaActivo") or "",
                _col("volume"),
                _col("marketCap"),
                _col("floatShares"),
                _col("sharesOutstanding"),
            )

        def _texto(v):
            return v or ""

        def _conteo(v):
            return str(v) if v else ""

        def _ownership(v):
            # puede pasar de 1 por desfase float/holdings: se acota a 100%
            return _pct(min(v, 1.0) if v else None)

        # La fila sale de self.ctree (_COL_DEFS): una columna nueva solo necesita su formato aquí si no es texto
        por_formato = {
            _price: ("lastPrice", "inst_score", "previousClose", "open", "fiftyTwoWeekHigh", "fiftyTwoWeekLow",
                     "fiftyDayAverage", "twoHundredDayAverage", "beta", "trailingPE", "forwardPE", "priceToBook",
                     "pegRatio", "trailingPegRatio", "trailingEps", "forwardEps", "dividendRate",
                     "fiveYearAvgDividendYield", "trailingAnnualDividendRate", "lastDividendValue", "nextDividend",
                     "ttmDividends", "targetHighPrice", "targetLowPrice", "targetMeanPrice"),
            _pct: ("fh_buy_ratio", "fh_sell_ratio", "payoutRatio", "returnOnEquity", "returnOnAssets",
                   "earningsGrowth", "revenueGrowth", "grossMargins", "ebitdaMargins", "operatingMargins"),
            _yield: ("dividendYield", "trailingAnnualDividendYield"),
            _big: ("fh_total_value", "volume", "averageVolume", "marketCap", "freeCashflow", "totalDebt"),
            _date: ("exDividendDate", "lastFiscalYearEnd", "firstTradeDateEpochUtc"),
            _shares_m: ("fh_call_shares", "fh_put_shares"),
            _delta_m: ("delta_call_shares", "delta_put_shares"),
            _conteo: ("fh_count", "new_entrants", "full_exits"),
            _ownership: ("inst_ownership_pct",),
        }
        formato = {campo: fmt for fmt, campos in por_formato.items() for campo in campos}
        # columnas que se calculan con la fila entera: no son un campo de market o leen más de uno
        derivadas = {
            "encartera": lambda: _CART_NO_REINGRESO if _g("reingreso") == "N" else _texto(_g("encartera")),
            "rotacion": lambda: _rotacion(keys),
            "valDiv": lambda: val_div_tag(dict(zip(ix, keys))),
            "_50d_vs_price": lambda: _sma_pct(_g("lastPrice"), _g("fiftyDayAverage")),
            "_200d_vs_price": lambda: _sma_pct(_g("lastPrice"), _g("twoHundredDayAverage")),
        }

        for keys in self.market:
            self.ctree_widget.insert_row(
                values=tuple(
                    derivadas[c]() if c in derivadas else formato.get(c, _texto)(_g(c)) for c in self.ctree
                )
            )

    # elimina datos de treeview()
    def delete_items_treeview(self):
        self.ctree_widget.delete_row()

    # controla que se muestren los datos seleccionados en el screener
    def filtra_seleccion(self):
        def _en_rango(campo, rangos, clave):
            # sin botón elegido no filtra; una fila sin dato no entra en ningún rango
            if clave not in rangos:
                return
            desde, hasta = rangos[clave]
            idx = self.ix.index(campo)
            self.market = [row for row in self.market if row[idx] is not None and desde <= float(row[idx]) < hasta]

        self.market, self.ix = self.ScMarket.select(
            account=self.accounts,
            tipo=self.s_tipo,
            country=self.s_country,
            sector=self.s_sector,
            name=self.s_entry,
            symbol=self.s_entry,
        )

        if self.s_encartera:
            ec_idx = self.ix.index("encartera")
            self.market = [row for row in self.market if row[ec_idx] == "Y"]

        if self.s_excartera:
            ec_idx = self.ix.index("encartera")
            sym_idx = self.ix.index("symbol")
            bt_syms = self.ScMarket.load_booktrading_symbols(self.account)
            self.market = [row for row in self.market if row[ec_idx] != "Y" and row[sym_idx] in bt_syms]

        _en_rango("beta", _RANGOS_BETA, self.s_beta)
        _en_rango("marketCap", _RANGOS_MARKET_CAP, self.s_market)

        self.delete_items_treeview()
        self.insert_treeview()

    def _refresh_screener_health(self):
        def _color_count(n, warn=10):
            if n == 0:
                return "#00FF88", "0"
            return ("#FFA500" if n < warn else "#FF6060"), str(n)

        def _fetch():
            try:
                h = Fondos13F().load_screener_health(self.account)
                inconsistencias = h["fh_sin_symbol"] + h["market_sin_cusip"]
                self.after(0, lambda: _apply(h, inconsistencias))
            except Exception as e:
                _logger.warning(f"_refresh_screener_health: {e}")

        def _apply(h, inconsistencias):
            c, v = _color_count(h["pendientes"])
            self._health_labels["pendientes"].config(text=f"📋 {v} pendientes", fg=c)
            c, v = _color_count(h["por_renovar"], warn=50)
            self._health_labels["por_renovar"].config(text=f"🔄 {v} por renovar", fg=c)
            c, v = _color_count(inconsistencias)
            self._health_labels["inconsistencias"].config(text=f"⚠ {v} inconsistencias", fg=c)

        threading.Thread(target=_fetch, daemon=True).start()

    def _analisis_for_symbol(self, sym):
        row_data = next((r for r in (self.market or []) if self.ix and r[self.ix.index("symbol")] == sym), None)
        if row_data and self.ix:
            short_name = row_data[self.ix.index("shortName")] if "shortName" in self.ix else sym
            categ = row_data[self.ix.index("categoriaActivo")] if "categoriaActivo" in self.ix else ""
        else:
            short_name = sym
            categ = ""
        self._show_analisis_popup(sym, short_name, categ)

    def _reingreso_opciones(self, sym):
        if not self.ix or "reingreso" not in self.ix:
            return []
        fila = next((r for r in (self.market or []) if r[self.ix.index("symbol")] == sym), None)
        if fila is None:
            return []
        if fila[self.ix.index("reingreso")] == "N":
            return [("Permitir recompra", self._reingreso_quitar)]
        if fila[self.ix.index("encartera")] == "N":
            return [("No recomprar…", self._reingreso_poner)]
        return []

    def _reingreso_poner(self, sym):
        motivo = simpledialog.askstring("No recomprar", f"Motivo para no recomprar {sym}:", parent=self.root)
        if not motivo or not motivo.strip():
            return
        self._reingreso_set(sym, motivo.strip())

    def _reingreso_quitar(self, sym):
        if messagebox.askyesno("Permitir recompra", f"¿Quitar la marca de no recompra de {sym}?", parent=self.root):
            self._reingreso_set(sym, None)

    def _reingreso_set(self, sym, motivo):
        i_sym = self.ix.index("symbol")
        pos, fila = next(((i, r) for i, r in enumerate(self.market) if r[i_sym] == sym), (None, None))
        if fila is None:
            return
        n = self.ScMarket.set_reingreso(fila[self.ix.index("account")], sym, motivo)
        if not n:
            messagebox.showerror("No recomprar", f"No se pudo guardar la marca de {sym}.", parent=self.root)
            return
        nueva = list(fila)
        nueva[self.ix.index("reingreso")] = "N" if motivo else None
        nueva[self.ix.index("reingreso_motivo")] = motivo[:120] if motivo else None
        self.market[pos] = tuple(nueva)
        tree = self.ctree_widget.tree_fixed
        iid = next((i for i in tree.get_children() if tree.set(i, "symbol") == sym), None)
        if iid:
            tree.set(iid, "encartera", _CART_NO_REINGRESO if motivo else fila[self.ix.index("encartera")])
        estado = f"marcada para no recomprar: {motivo}" if motivo else "puede volver a comprarse"
        messagebox.showinfo("No recomprar", f"{sym} {estado}", parent=self.root)

    def _show_analisis_popup(self, symbol, shortName, categoriaActivo):
        if self._analisis_win is not None and self._analisis_win.winfo_exists():
            self._analisis_win.destroy()

        _DIV_CATS = ("I", "N", "S")
        tiene_div = categoriaActivo in _DIV_CATS

        cchart = self.colors.get("cchart", {})
        cgcolor = self.colors.get("cgcolor", "black")

        win = tk.Toplevel(self)
        win.title(f"Análisis {symbol}")
        win.configure(bg=cgcolor)
        win.resizable(False, False)
        win.attributes("-toolwindow", 1)
        self._analisis_win = win
        win.protocol("WM_DELETE_WINDOW", lambda: (win.destroy(), setattr(self, "_analisis_win", None)))

        win_width = 1080 if tiene_div else 760
        win_height = 380 if tiene_div else 260
        try:
            screen_w = win.winfo_screenwidth()
            px = min(self.winfo_rootx() + 950, screen_w - win_width - 10)
            py = self.winfo_rooty() + 60
        except Exception:
            px, py = 950, 60

        win.geometry(f"{win_width}x{win_height}+{px}+{py}")
        if tiene_div:
            fg = Figure(figsize=(6.8, 3.4), dpi=100, layout="tight")
        else:
            fg = Figure(figsize=(4.3, 2.3), dpi=100, layout="tight")

        fg.set_facecolor(cgcolor)

        # Layout: info izquierda + gráfico derecha
        main_frm = tk.Frame(win, bg=cgcolor)
        main_frm.pack(fill=tk.BOTH, expand=True)

        info_frm = tk.Frame(main_frm, bg=cgcolor, width=210)
        info_frm.pack(side=tk.LEFT, fill=tk.Y, padx=(6, 0), pady=4)
        info_frm.pack_propagate(False)

        chart_frm = tk.Frame(main_frm, bg=cgcolor)
        chart_frm.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        cv = FigureCanvasTkAgg(fg, master=chart_frm)
        cv.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        # Panel de info: datos estáticos desde self.market
        row_data = next((r for r in (self.market or []) if self.ix and r[self.ix.index("symbol")] == symbol), None)
        mkt_row = dict(zip(self.ix, row_data)) if (row_data and self.ix) else {}

        tag = mkt_row.get("consenso_tag") or ""
        suma = mkt_row.get("consenso_suma")
        consenso_lbl = f"{tag} ({int(suma):+d})" if (tag and suma is not None) else (tag or "—")
        inst_score_lbl = f"{mkt_row.get('inst_score') or 0:.2f}"

        _info_vals = {}

        def _info_row(key, val="—", color="white"):
            row = tk.Frame(info_frm, bg=cgcolor)
            row.pack(anchor="w", fill="x", padx=4, pady=1)
            tk.Label(row, text=f"{key}:", bg=cgcolor, fg="#888888", font=("Arial", 7, "bold"), anchor="w", width=10).pack(side=tk.LEFT)
            lv = tk.Label(row, text=val, bg=cgcolor, fg=color, font=("Arial", 8), anchor="w")
            lv.pack(side=tk.LEFT)
            _info_vals[key] = lv

        _info_row("Precio")
        _info_row("Growth 5y")
        _info_row("APR")
        _info_row("Div Yield")
        _info_row("Div Rate")
        _info_row("P/E")
        _info_row("Beta")
        # Divisor con guiones — ancho fijo
        tk.Label(info_frm, text="-" * 28, bg=cgcolor, fg="#555555", font=("Courier", 7, "bold")).pack(anchor="w", fill="x", padx=4, pady=2)
        _info_row("Inst Score", inst_score_lbl)
        _info_row("Señal", consenso_lbl, color="#00cc88")

        tk.Button(
            info_frm, text="Cancel", bg="#444444", fg="white", font=("Arial", 8),
            relief="flat", cursor="hand2",
            command=lambda: (win.destroy(), setattr(self, "_analisis_win", None)),
        ).pack(side=tk.BOTTOM, fill="x", padx=4, pady=5)

        def _safe_render(fn):
            if win.winfo_exists():
                win.after(0, fn)

        def _update_info_panel(activo_dict, datos):
            def _do():
                if not win.winfo_exists():
                    return
                inicial = float(datos["Close"].iloc[0]) if datos is not None and not datos.empty else 0
                final = float(datos["Close"].iloc[-1]) if datos is not None and not datos.empty else 0
                years = max(len(datos) / 252, 1) if datos is not None and not datos.empty else 1
                growth = (final - inicial) / inicial if inicial else 0
                apr = (1 + growth) ** (1 / years) - 1
                _info_vals["Precio"].config(text=f"{inicial:.2f}  →  {final:.2f}")
                _info_vals["Growth 5y"].config(text=f"{growth:+.1%}")
                _info_vals["APR"].config(text=f"{apr:+.1%}")

                # Para Cripto/FCI: mostrar métricas de volatilidad/riesgo en lugar de dividendos/P/E
                es_cripto_fci = categoriaActivo not in _DIV_CATS

                if es_cripto_fci:
                    if datos is None or datos.empty or "Close" not in datos.columns:
                        # Sin datos disponibles para Cripto (ej: símbolos Binance no en Yahoo Finance)
                        _info_vals["Div Yield"].config(text="—")
                        _info_vals["Div Rate"].config(text="—")
                        _info_vals["P/E"].config(text="—")
                        _info_vals["Beta"].config(text="—")
                    else:
                        # Volatilidad anualizada
                        pct_change = datos["Close"].pct_change().dropna()
                        volatility = pct_change.std() * np.sqrt(252) if len(pct_change) > 1 else 0
                        _info_vals["Div Yield"].config(text=f"{volatility:+.1%}")

                        # Sharpe ratio (asumiendo risk-free rate = 0)
                        sharpe = (pct_change.mean() * 252) / (pct_change.std() * np.sqrt(252)) if pct_change.std() > 0 else 0
                        _info_vals["Div Rate"].config(text=f"{sharpe:+.2f}")

                        # Max drawdown
                        cumulative = (1 + pct_change).cumprod()
                        running_max = cumulative.expanding().max()
                        drawdown = (cumulative - running_max) / running_max
                        max_dd = drawdown.min() if len(drawdown) > 0 else 0
                        _info_vals["P/E"].config(text=f"{max_dd:+.1%}")

                        # Profit factor (gains/losses ratio)
                        gains = pct_change[pct_change > 0].sum()
                        losses = abs(pct_change[pct_change < 0].sum())
                        profit_factor = gains / losses if losses > 0 else 0
                        _info_vals["Beta"].config(text=f"{profit_factor:+.2f}")
                else:
                    # Stock con dividendos: mostrar datos de mercado
                    _info_vals["Div Yield"].config(text=f"{(activo_dict or {}).get('dividendYield') or 0:.2f}%")
                    _info_vals["Div Rate"].config(text=f"{(activo_dict or {}).get('dividendRate') or 0:.2f}")
                    _info_vals["P/E"].config(text=f"{(activo_dict or {}).get('trailingPE') or 0:.1f}")
                    _info_vals["Beta"].config(text=f"{(activo_dict or {}).get('beta') or 0:.2f}")
            _safe_render(_do)

        def _fetch():
            try:
                if tiene_div:
                    activo, datos = get_yfinance(ticket=symbol, vehiculo="Stock")
                    _update_info_panel(activo, datos)
                    # Lo decide el historial, no el trailing de Yahoo: viene en 0 para empresas que pagan (BDX, ERIC)
                    if datos is not None and "Dividends" in datos:
                        y_datos, val = valoracion_historial(activo or {}, datos)
                        if not y_datos.empty:
                            dlabl = {
                                "symbol": symbol,
                                "buy": "Zona buy",
                                "sell": "Zona sell",
                                "legend": "outside upper left",
                            }
                            asset = {"ticket": symbol, "name": shortName or symbol, "aspect": 0.25, "valoracion": val}
                            _safe_render(
                                lambda: (
                                    chart_rendimiento_dividendos(
                                        fg=fg, datos=y_datos, dlabl=dlabl, asset=asset, cchart=cchart
                                    ),
                                    cv.draw(),
                                )
                            )
                            return
                    # fallback: sin datos de dividendos → rentabilidad
                    veh = "Crypto" if "usdt" in symbol.lower() else "hist"
                    _, hist = get_yfinance(ticket=symbol, vehiculo=veh)
                    _safe_render(lambda h=hist: draw_rentabilidad(fg=fg, cv=cv, datos=h, symbol=symbol, cchart=cchart, cgcolor=cgcolor))
                else:
                    # Calcular desde/hasta para Diaria_CNV
                    now = datetime.now()
                    desde = (now - timedelta(days=365*5)).date()
                    hasta = now.date()

                    # Detectar vehiculo según tipo: Crypto/Fondo/BBVA/Santander
                    tipo = mkt_row.get("tipo", "").lower()
                    if "usdt" in symbol.lower():
                        veh = "Crypto"
                    elif tipo == "fondo" or "bbva" in symbol.lower():
                        veh = "BBVA.ARS"
                    elif "sant" in symbol.lower():
                        veh = "SANT.ARS"
                    else:
                        veh = "hist"

                    _, hist = get_yfinance(ticket=symbol, vehiculo=veh, desde=desde, hasta=hasta)
                    _update_info_panel({}, hist)
                    # Mostrar gráfico rentabilidad para Cripto, BBVA, Fondos y otros sin dividendos
                    _safe_render(lambda h=hist: draw_rentabilidad(fg=fg, cv=cv, datos=h, symbol=symbol, cchart=cchart, cgcolor=cgcolor))
            except Exception as e:
                _logger.warning(f"_show_analisis_popup({symbol}): {e}")

        threading.Thread(target=_fetch, daemon=True).start()

    def _show_youtube_candidatos(self):
        if self._cand_win is not None and self._cand_win.winfo_exists():
            self._cand_win.lift()
            return

        win = tk.Toplevel(self)
        win.title("Candidatos YouTube")
        win.configure(bg="black")
        self._cand_win = win
        win.update_idletasks()
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        w, h = 1660, 520
        win.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

        _COLS = (
            "Symbol",
            "Empresa",
            "País",
            "Veces",
            "Conf",
            "Precio",
            "Div $",
            "Div %",
            "Val Div",
            "Mkt Cap",
            "Sector",
            "Canales",
            "Desde",
            "En Market",
            "Cartera",
        )
        _WIDTHS = (70, 150, 55, 75, 50, 70, 65, 65, 70, 70, 130, 150, 85, 70, 55)
        _I_PAIS, _I_SECTOR, _I_CANALES = _COLS.index("País"), _COLS.index("Sector"), _COLS.index("Canales")

        _sort_state = {}
        _all_rows = []
        _websites = {}

        # ── Layout principal: tree (izq) + panel filtros (der) ───────────
        main = tk.Frame(win, bg="black")
        main.pack(fill=tk.BOTH, expand=True, padx=10, pady=(10, 4))

        # Tree frame
        frame = tk.Frame(main, bg="black")
        frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        tree = ttk.Treeview(frame, columns=_COLS, show="headings", selectmode="browse")
        for col, w in zip(_COLS, _WIDTHS):
            tree.column(col, width=w, anchor=tk.CENTER)
        tree.column("Symbol", anchor=tk.W)
        tree.column("Empresa", anchor=tk.W)
        tree.column("País", anchor=tk.W)
        tree.column("Sector", anchor=tk.W)
        tree.column("Canales", anchor=tk.W)
        tree.tag_configure("en_market", foreground="#888888")
        tree.tag_configure("en_cartera", foreground="#00cc88")

        def _sort_col(col):
            asc = not _sort_state.get(col, False)
            _sort_state[col] = asc
            _NUMERIC = {"Veces", "Conf", "Precio", "Div $", "Div %", "Mkt Cap"}

            def _key(iid):
                val = tree.set(iid, col)
                if col == "Val Div":
                    # ordena por el desvío ("▲ +23%"); la ⚠ sola y el vacío quedan al final
                    try:
                        return float(val.split()[-1].replace("%", ""))
                    except (ValueError, IndexError):
                        return float("-inf")
                if col in _NUMERIC:
                    try:
                        val = val.replace("$", "").replace("%", "").replace(",", "")
                        return float(val.replace("B", "e9").replace("M", "e6"))
                    except ValueError:
                        return -1
                return val.lower()

            items = sorted(tree.get_children(), key=_key, reverse=not asc)
            for i, iid in enumerate(items):
                tree.move(iid, "", i)
            for c in _COLS:
                arrow = (" ↑" if asc else " ↓") if c == col else ""
                tree.heading(c, text=c + arrow, command=lambda c=c: _sort_col(c))

        for col in _COLS:
            tree.heading(col, text=col, command=lambda c=col: _sort_col(c))

        vsb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
        hsb = ttk.Scrollbar(frame, orient=tk.HORIZONTAL, command=tree.xview)
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")

        # Panel filtros (derecha)
        options = ttk.Frame(main, style="C.TFrame", padding=(5, 5, 5, 5))
        options.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))

        lb_pais = lb_sector = lb_canal = None

        def _make_listbox(parent, label, height=5):
            ttk.Label(parent, text=label, style="C.TLabel").grid(sticky="w", pady=(8, 2))
            frm = ttk.Frame(parent, style="C.TFrame")
            frm.grid(sticky="ew")
            lb = tk.Listbox(frm, width=22, height=height, exportselection=False)
            sb = ttk.Scrollbar(frm, orient=tk.VERTICAL, command=lb.yview)
            lb.config(yscrollcommand=sb.set)
            lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            sb.pack(side=tk.RIGHT, fill=tk.Y)
            return lb

        lb_pais = _make_listbox(options, "PAÍS ::", height=5)
        lb_sector = _make_listbox(options, "SECTOR ::", height=5)
        lb_canal = _make_listbox(options, "CANAL ::", height=5)

        btn_opt = ttk.Frame(options, style="C.TFrame")
        btn_opt.grid(sticky="ew", pady=10)
        tk.Button(btn_opt, text="Apply", width=7, bg="gray", fg="white", command=lambda: _apply_filters()).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        tk.Button(
            btn_opt,
            text="Reset",
            width=7,
            bg="gray",
            fg="white",
            command=lambda: [
                lb_pais.selection_clear(0, tk.END),
                lb_sector.selection_clear(0, tk.END),
                lb_canal.selection_clear(0, tk.END),
                _apply_filters(),
            ],
        ).pack(side=tk.LEFT)

        # ── Bottom bar ────────────────────────────────────────────────────
        btn_frame = tk.Frame(win, bg="black")
        btn_frame.pack(fill=tk.X, padx=10, pady=(0, 8))

        status_lbl = tk.Label(btn_frame, text="", bg="black", fg="#aaaaaa", font=("Courier", 9))
        status_lbl.pack(side=tk.RIGHT, padx=8)

        def _apply_filters():
            sel_pais = {lb_pais.get(i) for i in lb_pais.curselection()}
            sel_sector = {lb_sector.get(i) for i in lb_sector.curselection()}
            sel_canal = {lb_canal.get(i) for i in lb_canal.curselection()}
            for iid in tree.get_children():
                tree.delete(iid)
            shown = 0
            for vals, tag in _all_rows:
                if sel_pais and vals[_I_PAIS] not in sel_pais:
                    continue
                if sel_sector and vals[_I_SECTOR] not in sel_sector:
                    continue
                if sel_canal and not any(c.strip() in sel_canal for c in (vals[_I_CANALES] or "").split(",")):
                    continue
                tree.insert("", tk.END, iid=vals[0], values=vals, tags=(tag,) if tag else ())
                shown += 1
            status_lbl.config(text=f"{shown} de {len(_all_rows)} pendientes")

        def _refresh():
            nonlocal _all_rows
            _websites.clear()
            _all_rows = []
            rows = MarketScreen().load_youtube_candidatos("pending")
            paises, sectores, canales = set(), set(), set()
            for r in rows:
                mc = r.get("market_cap") or 0
                mc_str = f"${mc/1e9:.1f}B" if mc >= 1e9 else f"${mc/1e6:.0f}M"
                en_market = bool(r.get("en_market"))
                en_cartera = r.get("en_cartera") == "Y"
                tag = "en_cartera" if en_cartera else ("en_market" if en_market else "")
                price = r.get("lastPrice")
                price_str = f"{price:,.2f}" if price else ""
                # mismo formato que Div $ y Div % del Screener; vacío es sin dato, 0 es "no paga" medido
                div_rate, div_yield = r.get("dividendRate"), r.get("dividendYield")
                div_rate_str = f"{div_rate:.2f}" if div_rate is not None else ""
                div_yield_str = f"{float(div_yield):.1f}%" if div_yield is not None else ""
                # el mismo literal del título del gráfico de dividendos
                val_div_str = literal_dividendo(r.get("val_desvio"), r.get("val_trampa"))
                if r.get("website"):
                    _websites[r["symbol"]] = r["website"]
                pais_val = r.get("country") or ""
                sector_val = r.get("sector") or ""
                canales_val = r.get("canales") or ""
                if pais_val:
                    paises.add(pais_val)
                if sector_val:
                    sectores.add(sector_val)
                for c in canales_val.split(","):
                    c = c.strip()
                    if c:
                        canales.add(c)
                _all_rows.append(
                    (
                        (
                            r["symbol"],
                            r.get("company_name") or "",
                            pais_val,
                            r["apariciones"],
                            f"{r['confidence']:.2f}",
                            price_str,
                            div_rate_str,
                            div_yield_str,
                            val_div_str,
                            mc_str,
                            sector_val,
                            canales_val,
                            str(r.get("primera_vez") or "")[:10],
                            "Si" if en_market else "No",
                            "Si" if en_cartera else "No",
                        ),
                        tag,
                    )
                )

            for lb, opciones in ((lb_pais, sorted(paises)), (lb_sector, sorted(sectores)), (lb_canal, sorted(canales))):
                lb.delete(0, tk.END)
                for item in opciones:
                    lb.insert(tk.END, item)

            _apply_filters()

        bind_tv_web_menu(
            tree,
            win,
            colors=self.colors,
            get_url=lambda sym: _websites.get(sym),
            on_analisis=self._analisis_for_symbol,
            on_historia=self._show_historia,
        )

        ttk.Button(btn_frame, text="Refresh", width=10, command=_refresh).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btn_frame, text="Cancel", width=10, command=win.destroy).pack(side=tk.LEFT)

        _refresh()

    def _show_youtube_canales(self):
        win = tk.Toplevel(self)
        win.title("Mantenimiento — Canales YouTube")
        win.configure(bg="black")
        win.resizable(False, False)
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        w, h = 960, 380
        win.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

        bgcolor = (self.colors or {}).get("bgcolor", "black")
        cgcolor = (self.colors or {}).get("cgcolor", "DarkCyan")
        entry_bg = "#1a1a2e"

        _COLS = ("ID", "Canal", "Channel ID", "URL", "Activo", "Score", "Detecciones", "Validados", "Último Scan")
        _WIDTHS = (35, 140, 200, 180, 50, 50, 85, 75, 120)

        frame = tk.Frame(win, bg="black")
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(10, 4))

        tree = ttk.Treeview(frame, columns=_COLS, show="headings", selectmode="browse")
        for col, cw in zip(_COLS, _WIDTHS):
            tree.column(col, width=cw, anchor=tk.CENTER)
        tree.column("Canal", anchor=tk.W)
        tree.column("URL", anchor=tk.W)
        for col in _COLS:
            tree.heading(col, text=col)
        tree.tag_configure("inactivo", foreground="#555555")

        vsb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.LEFT, fill=tk.Y)

        def _refresh():
            for row in tree.get_children():
                tree.delete(row)
            for r in MarketScreen().load_youtube_canales_all():
                last = str(r.get("last_scan") or "")[:16]
                tag = "" if r.get("active") else "inactivo"
                tree.insert(
                    "",
                    tk.END,
                    iid=str(r["id"]),
                    values=(
                        r["id"],
                        r["canal"],
                        r["channel_id"],
                        r.get("url") or "",
                        "Sí" if r.get("active") else "No",
                        r.get("score", 50),
                        r.get("detecciones", 0),
                        r.get("validados", 0),
                        last,
                    ),
                    tags=(tag,) if tag else (),
                )

        def _get_selected_id():
            sel = tree.selection()
            return int(sel[0]) if sel else None

        def _open_editor(data=None):
            ed = tk.Toplevel(win)
            ed.title("Agregar canal" if data is None else "Editar canal")
            ed.configure(bg=bgcolor)
            ed.resizable(False, False)
            ew, eh = 560, 280
            ed.geometry(f"{ew}x{eh}+{(sw - ew) // 2}+{(sh - eh) // 2}")

            fields = [
                ("Canal (nombre)", "canal", data.get("canal", "") if data else ""),
                ("Channel ID (UC...)", "channel_id", data.get("channel_id", "") if data else ""),
                ("URL", "url", data.get("url", "") if data else ""),
            ]
            entries = {}
            for label, key, val in fields:
                row = tk.Frame(ed, bg=bgcolor)
                row.pack(fill=tk.X, padx=16, pady=5)
                tk.Label(row, text=label, width=18, anchor="w", bg=bgcolor, fg="white").pack(side=tk.LEFT)
                e = tk.Entry(row, bg=entry_bg, fg="white", insertbackground="white", width=40)
                e.insert(0, val)
                e.pack(side=tk.LEFT)
                entries[key] = e
                if key == "channel_id":
                    tk.Label(
                        row,
                        text='  Buscá "channelId" o "externalId" en el código fuente de la página',
                        fg="#888888",
                        bg=bgcolor,
                        font=("Arial", 8),
                    ).pack(side=tk.LEFT)

            row_act = tk.Frame(ed, bg=bgcolor)
            row_act.pack(fill=tk.X, padx=16, pady=5)
            tk.Label(row_act, text="Activo", width=20, anchor="w", bg=bgcolor, fg="white").pack(side=tk.LEFT)
            var_active = tk.IntVar(value=int(data.get("active", 1)) if data else 1)
            tk.Checkbutton(
                row_act, variable=var_active, bg=bgcolor, fg="white", activebackground=bgcolor, selectcolor=bgcolor
            ).pack(side=tk.LEFT)

            row_score = tk.Frame(ed, bg=bgcolor)
            row_score.pack(fill=tk.X, padx=16, pady=5)
            tk.Label(row_score, text="Score (0-100)", width=20, anchor="w", bg=bgcolor, fg="white").pack(side=tk.LEFT)
            var_score = tk.IntVar(value=int(data.get("score", 50)) if data else 50)
            tk.Spinbox(
                row_score,
                from_=0,
                to=100,
                textvariable=var_score,
                bg=entry_bg,
                fg="white",
                width=6,
                insertbackground="white",
            ).pack(side=tk.LEFT)

            def _guardar():
                canal = entries["canal"].get().strip()
                channel_id = entries["channel_id"].get().strip()
                url = entries["url"].get().strip()
                if not canal or not channel_id:
                    messagebox.showwarning("Faltan datos", "Canal y Channel ID son obligatorios.", parent=ed)
                    return
                market = MarketScreen()
                if data is None:
                    ok = market.insert_youtube_canal(canal, channel_id, url, var_active.get(), var_score.get())
                else:
                    ok = market.update_youtube_canal(
                        data["id"], canal, channel_id, url, var_active.get(), var_score.get()
                    )
                if ok:
                    ed.destroy()
                    _refresh()
                else:
                    messagebox.showerror("Error", "No se pudo guardar.", parent=ed)

            btn = tk.Frame(ed, bg=bgcolor)
            btn.pack(fill=tk.X, padx=16, pady=(12, 8))
            ttk.Button(btn, text="Guardar", width=10, command=_guardar).pack(side=tk.LEFT, padx=(0, 6))
            ttk.Button(btn, text="Cancel", width=10, command=ed.destroy).pack(side=tk.LEFT)

        def _on_agregar():
            _open_editor(data=None)

        def _on_editar(event=None):
            sel_id = _get_selected_id()
            if sel_id is None:
                return
            rows = MarketScreen().load_youtube_canales_all()
            data = next((r for r in rows if r["id"] == sel_id), None)
            if data:
                _open_editor(data)

        def _on_eliminar():
            sel_id = _get_selected_id()
            if sel_id is None:
                messagebox.showwarning("Sin selección", "Seleccione un canal primero.", parent=win)
                return
            canal_name = tree.set(str(sel_id), "Canal")
            if messagebox.askyesno("Confirmar", f"¿Eliminar canal '{canal_name}'?", parent=win):
                if MarketScreen().delete_youtube_canal(sel_id):
                    _refresh()
                else:
                    messagebox.showerror("Error", "No se pudo eliminar.", parent=win)

        tree.bind("<Double-1>", _on_editar)

        btn_frame = tk.Frame(win, bg="black")
        btn_frame.pack(fill=tk.X, padx=10, pady=(0, 8))
        ttk.Button(btn_frame, text="Agregar", width=10, command=_on_agregar).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btn_frame, text="Eliminar", width=10, command=_on_eliminar).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btn_frame, text="Cancel", width=10, command=win.destroy).pack(side=tk.LEFT)

        _refresh()

    def _show_consenso_explicado(self, symbol):
        if self._exp_win is not None and self._exp_win.winfo_exists():
            self._exp_win.destroy()
        self._exp_win = None
        cartera = self.ScMarket.load_cartera_inst(self.account)
        row = next((r for r in cartera if r["symbol"] == symbol), None)
        if not row:
            return

        ctx = contexto_consenso(self.account, cartera)
        votos = votos_consenso(row, ctx)

        buy_r = float(row.get("fh_buy_ratio") or 0.0)
        sell_r = float(row.get("fh_sell_ratio") or 0.0)
        call_s = row.get("fh_call_shares") or 0
        put_s = row.get("fh_put_shares") or 0
        fh_count = row.get("fh_count") or 0
        new_ent = row.get("new_entrants") or 0
        exits = row.get("full_exits") or 0
        rec = (row.get("analyst_rec") or "").lower().replace(" ", "_")
        n_ana = row.get("analyst_count") or 0

        v_net, v_opt, v_flujo = votos["Net"], votos["Opt"], votos["Flujo"]
        v_ana, v_val, v_cob, v_sent = votos["Ana"], votos["Val"], votos["Cob"], votos["Sent"]
        ia_signal = {1: "BUY", -1: "SELL"}.get(votos["Mod"], "—")

        def _rank(val, p33, p67):
            if val >= p67:
                return "top 33%"
            if val >= p33:
                return "mid 33%"
            return "bot 33%"

        if fh_count:
            net = buy_r - sell_r
            d_net = f"Buy {buy_r:.1%}  Sell {sell_r:.1%}  →  {_rank(net, ctx['p33_net'], ctx['p67_net'])}"
        else:
            d_net = "sin fondos 13F"

        total_opts = call_s + put_s
        if total_opts > 0:
            ratio = call_s / total_opts
            d_opt = f"CALL {call_s/1e6:.1f}M  PUT {put_s/1e6:.1f}M  →  ratio {ratio:.0%}"
        else:
            d_opt = "sin opciones registradas"

        if fh_count:
            fn = max(-1.0, min(1.0, (new_ent - exits) / fh_count))
            d_flujo = f"+{new_ent} nuevos  −{exits} salidas  →  {_rank(fn, ctx['p33_flujo'], ctx['p67_flujo'])}"
        else:
            d_flujo = "sin datos de flujo"

        rec_lbl = rec.replace("_", " ") if rec else "—"
        d_ana = f"{rec_lbl}  ({n_ana} analistas)" if rec else "sin recomendación"

        _METODO = {
            "dividendo": "yield vs su media",
            "pb_industria": "P/B vs industria",
            "pe_forward": "P/E fwd vs sector",
            "pe_trailing": "P/E trail vs sector",
        }
        fila_val = ctx["valoracion"].get(symbol)
        if not fila_val:
            d_val = "ETF/fondo o fuera del universo  →  abstiene"
        else:
            val = valoracion(fila_val, ctx["pares"])
            motivos = f"  ({', '.join(val['motivos'])})" if val["motivos"] else ""
            if val["metodo"]:
                d_val = f"{_METODO[val['metodo']]}  desvío {val['desvio']:+.0%}{motivos}"
            else:
                d_val = f"sin método  →  abstiene{motivos}"
        if fh_count:
            level_cob = "≥20" if fh_count >= 20 else ("≥5" if fh_count >= 5 else "<5")
            d_cob = f"{fh_count} fondos 13F  ({level_cob})"
        else:
            d_cob = "sin datos 13F  →  abstiene"

        if symbol in (ctx["analysis"] or {}):
            patron = ctx["analysis"][symbol].get("patron", "neutro")
            d_sent = f"patron: {patron}"
        elif symbol in (ctx["sentiment"] or {}):
            d_sent = f"sentimiento: {ctx['sentiment'][symbol]:+d}"
        else:
            d_sent = "sin datos de sentimiento"

        _VOTO_COLOR = {1: "#00FF88", 0: "#888888", -1: "#FF6060", None: "#444444"}
        _VOTO_LABEL = {1: " +1", 0: "  0", -1: " −1", None: "  —"}
        _TAG_DISPLAY = {
            "UNANIME": "★ UNÁNIME",
            "CONSENSO": "▲ CONSENSO",
            "TENDENCIA": "↗ TENDENCIA",
            "NEUTRO": "→ NEUTRO",
            "ALERTA": "↘ ALERTA",
            "SALIDA": "▼ SALIDA",
            "S/D": "— S/D",
        }
        _TAG_COLOR = {
            "UNANIME": "#FFD700",
            "CONSENSO": "#00FF88",
            "TENDENCIA": "cyan",
            "NEUTRO": "#888888",
            "ALERTA": "#FFA500",
            "SALIDA": "#FF6060",
        }

        tag, suma, n_activos = senal_votos(votos)

        # (fuente, detalle, regla, voto, es_ia)
        filas = [
            ("1. NET (13F)", d_net, "buy% − sell%  →  ranking top/mid/bot 33% sobre toda la cartera", v_net, False),
            ("2. OPTIONS(13F)", d_opt, "CALL / (CALL+PUT):  ≥60% → +1   ≥40% → 0   <40% → −1", v_opt, False),
            (
                "3. FLUJO (13F)",
                d_flujo,
                "(nuevos − salidas) / total fondos  →  ranking top/mid/bot 33%",
                v_flujo,
                False,
            ),
            ("4. ANALISTAS(YF)", d_ana, "strong_buy / buy → +1     hold → 0     sell / strong_sell → −1", v_ana, False),
            (
                "5. VALUACION",
                d_val,
                "desvío > +10% → +1 (barata)   ±10% o trampa → 0   < −10% → −1 (cara)   sin método → abstiene",
                v_val,
                False,
            ),
            (
                "6. COBERTURA",
                d_cob,
                "fondos 13F que reportan el activo:  ≥20 → +1   ≥5 → 0   <5 → −1   sin dato → abstiene",
                v_cob,
                False,
            ),
            (
                "7. SENTIMIENTO",
                d_sent,
                "patron diario ConvergIA:  acumulacion → +1     neutro → 0     distribucion → −1",
                v_sent,
                False,
            ),
            (
                "— IA SIGNAL",
                ia_signal,
                "solo display — señal técnica CSV, excluida del cálculo de consenso",
                None,
                True,
            ),
        ]

        tag_color = _TAG_COLOR.get(tag, "white")
        tag_label = _TAG_DISPLAY.get(tag, tag)

        win = tk.Toplevel(self)
        self._exp_win = win
        win.protocol("WM_DELETE_WINDOW", lambda: (win.destroy(), setattr(self, "_exp_win", None)))
        win.title(f"Señal — {symbol}")
        win.configure(bg="#0d1117")
        win.resizable(True, False)

        # Encabezado compacto: ticker  |  señal  |  score
        hdr = tk.Frame(win, bg="#0d1117")
        hdr.pack(fill=tk.X, padx=14, pady=(10, 2))
        tk.Label(
            hdr,
            text=f"Desglose Señal — {symbol}",
            bg="#0d1117",
            fg="cyan",
            font=("Arial", 11, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)
        tk.Label(
            hdr,
            text=f"   {tag_label}",
            bg="#0d1117",
            fg=tag_color,
            font=("Arial", 10, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)
        tk.Label(
            hdr,
            text=f"   score = {suma:+d} / {n_activos}",
            bg="#0d1117",
            fg="#888888",
            font=("Consolas", 9),
            anchor="w",
        ).pack(side=tk.LEFT)

        tk.Frame(win, bg="#333333", height=1).pack(fill=tk.X, padx=14, pady=(4, 2))

        tf = tk.Frame(win, bg="#0d1117")
        tf.pack(fill=tk.X, padx=14, pady=(0, 6))

        # Cabecera columnas
        for col, (txt, w, anchor) in enumerate(
            [
                ("FUENTE", 15, "w"),
                ("DETALLE", 40, "w"),
                ("REGLA", 90, "w"),
                ("VOTO", 5, "center"),
            ]
        ):
            tk.Label(
                tf,
                text=txt,
                bg="#1a1a2e",
                fg="#888888",
                font=("Consolas", 8, "bold"),
                width=w,
                anchor=anchor,
                padx=4,
            ).grid(row=0, column=col, padx=1, pady=(0, 2), sticky="ew")

        for r_idx, (fuente, detalle, regla, voto, es_ia) in enumerate(filas, start=1):
            row_bg = "#111822" if r_idx % 2 else "#0d1117"
            voto_color = "#555555" if es_ia else _VOTO_COLOR.get(voto, "#444444")
            voto_txt = "  —" if es_ia else _VOTO_LABEL.get(voto, "  —")
            fg_det = "#555555" if es_ia else "#cccccc"
            fg_reg = "#5a5a5a" if es_ia else "#9aa4b2"

            tk.Label(
                tf,
                text=fuente,
                bg=row_bg,
                fg="white",
                font=("Consolas", 9),
                width=15,
                anchor="w",
                padx=4,
            ).grid(row=r_idx, column=0, padx=1, pady=1, sticky="ew")
            tk.Label(
                tf,
                text=detalle,
                bg=row_bg,
                fg=fg_det,
                font=("Consolas", 9),
                width=40,
                anchor="w",
                padx=4,
            ).grid(row=r_idx, column=1, padx=1, pady=1, sticky="ew")
            tk.Label(
                tf,
                text=regla,
                bg=row_bg,
                fg=fg_reg,
                font=("Consolas", 8),
                width=90,
                anchor="w",
                padx=4,
            ).grid(row=r_idx, column=2, padx=1, pady=1, sticky="ew")
            tk.Label(
                tf,
                text=voto_txt,
                bg=row_bg,
                fg=voto_color,
                font=("Consolas", 9, "bold"),
                width=5,
                anchor="center",
            ).grid(row=r_idx, column=3, padx=1, pady=1, sticky="ew")

        ttk.Button(win, text="Cancel", width=10, command=win.destroy).pack(pady=(2, 8))

    def _show_institucionales_cartera(self):
        if self._inst_win is not None and self._inst_win.winfo_exists():
            self._inst_win.lift()
            return

        _TAG_ORDER = {
            "UNANIME": 0,
            "CONSENSO": 1,
            "TENDENCIA": 2,
            "NEUTRO": 3,
            "ALERTA": 4,
            "SALIDA": 5,
        }

        def _senal_inst(inst_score, fh_buy_ratio, fh_count):
            score = inst_score or 0.0
            buy_r = fh_buy_ratio or 0.0
            count = fh_count or 0
            if score >= 0.4 and buy_r >= 0.5 and count >= 20:
                return "ACOMPAÑAR"
            elif score >= 0.25 or count >= 10:
                return "MANTENER"
            else:
                return "REVISAR"

        def _float_ratio(row):
            float_shares = row.get("floatShares") or 0
            vol = row.get("volume") or 0
            if float_shares <= 0 or vol <= 0:
                return None
            return vol / float_shares

        def _senal_float(ratio):
            if ratio is None:
                return ""
            if ratio >= 3.0:
                return "⚡ EXTREMA"
            if ratio >= 1.0:
                return "↑↑ ALTA"
            if ratio >= 0.3:
                return "↑ MEDIA"
            return "— BAJA"

        def _senal_analyst(rec):
            mapa = {
                "strong_buy": "▲▲ FUERTE",
                "buy": "▲ COMPRAR",
                "hold": "→ MANTENER",
                "sell": "▼ VENDER",
                "strong_sell": "▼▼ FUERTE",
            }
            return mapa.get((rec or "").lower().replace(" ", "_"), "")

        _TAG_DISPLAY = {
            "UNANIME": "★ UNÁNIME",
            "CONSENSO": "▲ CONSENSO",
            "TENDENCIA": "↗ TENDENCIA",
            "NEUTRO": "→ NEUTRO",
            "ALERTA": "↘ ALERTA",
            "SALIDA": "▼ SALIDA",
            "S/D": "— S/D",
        }

        def _filtrar(clave):
            # Un clic en un contador deja solo esa Señal; otro clic en la misma, o en "Todas", las muestra todas
            filtro["clave"] = None if clave == filtro["clave"] else clave
            visibles = [f for f in filas if filtro["clave"] in (None, f["tag"])]
            # insert_row() y no insert() directo en cada arbol: es el unico camino que llena
            # CustomTreeview._id_map, de donde sync_fixed_selection/sync_scroll_selection sacan
            # el iid gemelo. Sin el mapa la linea de seleccion queda suelta entre las dos mitades.
            ct.delete_row()
            for f in visibles:
                ct.insert_row(values=f["values"], tag=f["tag"])
            if filtro["clave"] is None:
                hdr.config(text=f"Señales — Stock en Cartera ({len(filas)} activos)")
            else:
                hdr.config(text=f"Señales — Stock en Cartera ({len(visibles)} de {len(filas)} activos)")
            for k, lbl in contador_lbl.items():
                lbl.config(bg="#333333" if k == filtro["clave"] else "#111111")

        cartera = self.ScMarket.load_cartera_inst(self.account)
        ctx = contexto_consenso(self.account, cartera)

        # Construir filas y ordenar por prioridad de consenso
        filas = []
        for row in cartera:
            sym = row["symbol"]
            fh_buy_ratio = float(row.get("fh_buy_ratio") or 0.0)
            fh_sell_ratio = float(row.get("fh_sell_ratio") or 0.0)
            rec = (row.get("analyst_rec") or "").lower().replace(" ", "_")
            categ = row.get("categoriaActivo") or ""
            senal_inst = _senal_inst(row.get("inst_score"), fh_buy_ratio, row.get("fh_count"))
            _senal = _senal_analyst(rec)
            _n_ana = str(row["analyst_count"]) if row.get("analyst_count") else ""
            senal_ana = f"{_senal:<10}  {_n_ana:>3}" if _senal and _n_ana else _senal
            votos = votos_consenso(row, ctx)
            modelo = {1: "▲ COMPRAR", -1: "▼ VENDER"}.get(votos["Mod"], "—")
            ratio = _float_ratio(row)
            float_str = _senal_float(ratio)
            inst_val = min(row["inst_ownership_pct"], 1.0) if row.get("inst_ownership_pct") else None
            inst_pct = f"{inst_val:.1%}" if inst_val else ""
            inst_score_str = f"{float(row['inst_score']):.2f}" if row.get("inst_score") else ""
            buy_r_str = f"{fh_buy_ratio:.1%}" if fh_buy_ratio else ""
            sell_r_str = f"{fh_sell_ratio:.1%}" if fh_sell_ratio else ""
            n_inst = str(row["fh_count"]) if row.get("fh_count") else ""
            nombre = (row.get("shortName") or "")[:35]

            tag, _suma, _n = senal_votos(votos)
            _etiq = _TAG_DISPLAY.get(tag, tag)
            consenso = f"{_etiq:<12}  {_suma:+d}/{_n}" if _n else _etiq

            _call_sh = row.get("fh_call_shares") or 0
            _put_sh = row.get("fh_put_shares") or 0
            calls_str = f"{float(_call_sh) / 1_000_000:.1f}M" if _call_sh else ""
            puts_str = f"{float(_put_sh) / 1_000_000:.1f}M" if _put_sh else ""
            _d_call = row.get("delta_call_shares")
            _d_put = row.get("delta_put_shares")
            d_call_str = f"{float(_d_call) / 1_000_000:+.1f}M" if _d_call is not None and _d_call != 0 else ""
            d_put_str = f"{float(_d_put) / 1_000_000:+.1f}M" if _d_put is not None and _d_put != 0 else ""
            new_ent_str = str(row["new_entrants"]) if row.get("new_entrants") else ""
            full_ex_str = str(row["full_exits"]) if row.get("full_exits") else ""
            _fh_c = row.get("fh_count") or 0
            _fn = (
                max(-1.0, min(1.0, ((row.get("new_entrants") or 0) - (row.get("full_exits") or 0)) / max(_fh_c, 1)))
                if _fh_c
                else None
            )
            flujo_str = f"{_fn:+.2f}" if _fn is not None else ""
            _sent = votos.get("Sent", 0)
            sent_str = f"{_sent:+d}" if _sent else "0"
            filas.append(
                {
                    "values": (
                        sym,
                        categ,
                        val_div_tag(ctx["valoracion"].get(sym)),
                        nombre,
                        f"{float(row['lastPrice']):.2f}" if row.get("lastPrice") else "",
                        inst_score_str,
                        inst_pct,
                        n_inst,
                        buy_r_str,
                        sell_r_str,
                        calls_str,
                        puts_str,
                        d_call_str,
                        d_put_str,
                        new_ent_str,
                        full_ex_str,
                        flujo_str,
                        float_str,
                        senal_inst,
                        senal_ana,
                        modelo,
                        sent_str,
                        consenso,
                        row.get("website") or "",
                    ),
                    # La clave pelada ("TENDENCIA") y no la etiqueta de senal_consenso ("↗ TENDENCIA"):
                    # con la etiqueta, el orden, los contadores, el color y el filtro no encontraban nada
                    "tag": clave_senal(tag),
                    "categ": categ,
                }
            )

        filas.sort(key=lambda r: _TAG_ORDER.get(r["tag"], 99))

        # Contadores por categoría de alineación
        contadores = {}
        for f in filas:
            contadores[f["tag"]] = contadores.get(f["tag"], 0) + 1

        win = tk.Toplevel(self)
        self._inst_win = win
        win.protocol(
            "WM_DELETE_WINDOW",
            lambda: (win.destroy(), setattr(self, "_inst_win", None)),
        )
        win.title("Señales — Stock en Cartera")
        win.configure(bg="black")
        win.geometry(f"1265x530+{650}+{400}")

        hdr = tk.Label(
            win,
            text=f"Señales — Stock en Cartera ({len(filas)} activos)",
            bg="black",
            fg="cyan",
            font=("Arial", 11, "bold"),
        )
        hdr.pack(pady=(8, 4))

        _FIXED_COLS = ("Symbol", "Div", "Val Div", "Nombre", "Last", "Inst Score", "Inst %", "13F Inst")
        _COL_DEFS = (
            ("Symbol", 65, "w"),
            ("Div", 38, "center"),
            ("Val Div", 65, "e"),
            ("Nombre", 200, "w"),
            ("Last", 65, "e"),
            ("Inst Score", 75, "e"),
            ("Inst %", 65, "e"),
            ("13F Inst", 55, "e"),
            ("13F Buy%", 70, "e"),
            ("13F Sell%", 70, "e"),
            ("CALL", 60, "e"),
            ("PUT", 60, "e"),
            ("ΔCall", 70, "e"),
            ("ΔPut", 70, "e"),
            ("+Nuevos", 60, "e"),
            ("-Salidas", 65, "e"),
            ("Flujo", 55, "center"),
            ("Rotación", 80, "center"),
            ("Inst Señal", 100, "w"),
            ("Analistas", 140, "w"),
            ("IA Signal", 90, "center"),
            ("Sent", 45, "center"),
            ("App Señal", 160, "w"),
            ("Website", 200, "w"),
        )
        all_cols = tuple(d[0] for d in _COL_DEFS)
        col_align = {d[0]: {"anchor": d[2], "width": d[1]} for d in _COL_DEFS}

        frame = tk.Frame(win, bg="black")
        frame.pack(fill=tk.X, padx=8, pady=4)

        ct = CustomTreeview(
            master=frame,
            columns=all_cols,
            fixed_columns=_FIXED_COLS,
            sort_columns=True,
            height=20,
            column_alignments=col_align,
        )
        ct.master.config(bg="black")
        ct.heard.config(bg="black")
        ct.right.config(bg="black")

        for tag, color in (
            ("UNANIME", "#FFD700"),
            ("CONSENSO", "#00FF88"),
            ("TENDENCIA", "cyan"),
            ("NEUTRO", "#888888"),
            ("ALERTA", "#FFA500"),
            ("SALIDA", "#FF6060"),
        ):
            ct.tree_fixed.tag_configure(tag, foreground=color)
            ct.tree_scroll.tag_configure(tag, foreground=color)

        def _open_website_consenso(event):
            tree = event.widget
            col = tree.identify_column(event.x)
            col_id = tree.column(col, "id") if col else ""
            if col_id != "Website":
                return
            sel = tree.selection()
            if not sel:
                return
            iid = sel[0]
            scroll_vals = ct.tree_scroll.item(iid, "values")
            scroll_cols = [d[0] for d in _COL_DEFS if d[0] not in _FIXED_COLS]
            idx = scroll_cols.index("Website") if "Website" in scroll_cols else -1
            if idx >= 0 and idx < len(scroll_vals):
                url = scroll_vals[idx]
                if url and str(url).startswith("http"):
                    webbrowser.open(str(url))

        ct.tree_scroll.bind("<Double-1>", _open_website_consenso)
        bind_tv_web_menu(
            ct.tree_fixed,
            win,
            colors=self.colors,
            on_analisis=self._analisis_for_symbol,
            on_historia=self._show_historia,
        )

        def _open_consenso_explicado(event):
            tree = event.widget
            if tree.identify_region(event.x, event.y) != "cell":
                return
            col = tree.identify_column(event.x)
            col_id = tree.column(col, "id") if col else ""
            if col_id == "Website":
                return
            sel = ct.tree_fixed.selection()
            if not sel:
                return
            vals = ct.tree_fixed.item(sel[0], "values")
            sym = str(vals[0]).strip() if vals else ""
            if not sym:
                return
            self._show_consenso_explicado(sym)

        ct.tree_fixed.bind("<Double-1>", _open_consenso_explicado)
        ct.tree_scroll.bind("<Double-1>", _open_consenso_explicado, add="+")

        # Barra resumen
        resumen_frame = tk.Frame(win, bg="#111111")
        resumen_frame.pack(fill=tk.X, padx=8, pady=(2, 6))
        etiquetas = [
            ("UNANIME", "★ UNÁNIME", "#FFD700"),
            ("CONSENSO", "▲ CONSENSO", "#00FF88"),
            ("TENDENCIA", "↗ TENDENCIA", "cyan"),
            ("NEUTRO", "→ NEUTRO", "#888888"),
            ("ALERTA", "↘ ALERTA", "#FFA500"),
            ("SALIDA", "▼ SALIDA", "#FF6060"),
        ]
        filtro = {"clave": None}
        contador_lbl = {}
        lbl_todas = tk.Label(
            resumen_frame,
            text=f"Todas: {len(filas)}",
            bg="#111111",
            fg="white",
            font=("Arial", 9),
            cursor="hand2",
        )
        lbl_todas.pack(side=tk.LEFT, padx=10, pady=2)
        lbl_todas.bind("<Button-1>", lambda _e: _filtrar(None) if filtro["clave"] else None)
        for key, label, color in etiquetas:
            n = contadores.get(key, 0)
            lbl = tk.Label(
                resumen_frame,
                text=f"{label}: {n}",
                bg="#111111",
                fg=color,
                font=("Arial", 9),
                cursor="hand2",
            )
            lbl.pack(side=tk.LEFT, padx=10, pady=2)
            lbl.bind("<Button-1>", lambda _e, k=key: _filtrar(k))
            contador_lbl[key] = lbl
        _filtrar(None)

        ttk.Button(
            resumen_frame,
            text="Cancel",
            width=10,
            command=lambda: (win.destroy(), setattr(self, "_inst_win", None)),
        ).pack(side=tk.RIGHT, padx=8, pady=2)

    def _show_cripto_cartera(self):
        """Ventana de Senal para los pares cripto. Separada de la de Stock a proposito: los 8 votos
        del Consenso son 13F, analistas y dividendos, y para un par los 8 se abstienen -- mezclarlos
        en la ventana de Stock serian filas en blanco ordenadas al final. Lo que si tiene dato medido
        es la posicion dentro del rango de 52 semanas, la dimension con la que se valua cripto: el
        objetivo de la cartera es el maximo de 52 semanas (ver CLAUDE.md).
        """
        if self._cripto_win is not None and self._cripto_win.winfo_exists():
            self._cripto_win.lift()
            return

        _TAG_ORDER = {"PISO": 0, "BAJO": 1, "MEDIO": 2, "ALTO": 3, "TECHO": 4}
        _TAG_DISPLAY = {
            "PISO": "◢ PISO",
            "BAJO": "↘ BAJO",
            "MEDIO": "→ MEDIO",
            "ALTO": "↗ ALTO",
            "TECHO": "◤ TECHO",
            "S/D": "— S/D",
        }
        # Los mismos colores que la ventana de Stock: la escala de lectura es la misma aunque el voto
        # no. Las etiquetas las devuelve senal_cripto() ya formateadas -- es la misma cadena que
        # guarda market.consenso_tag, asi que la ventana y Telegram no pueden divergir.
        _SENAL_COLOR = (
            ("↗ TENDENCIA", "cyan"),
            ("→ NEUTRO", "#888888"),
            ("↘ ALERTA", "#FFA500"),
            ("— S/D", "#555555"),
        )
        _TAG_COLOR = (
            ("PISO", "#00D4FF"),
            ("BAJO", "#00FF88"),
            ("MEDIO", "#888888"),
            ("ALTO", "#FFA500"),
            ("TECHO", "#FF6060"),
            ("S/D", "#555555"),
        )

        def _flt(val):
            try:
                return float(val)
            except (TypeError, ValueError):
                return None

        def _precio(val):
            # Un par puede valer 0,00049817: con 2 decimales fijos media cartera se veria en 0
            v = _flt(val)
            if v is None:
                return ""
            if abs(v) >= 1:
                return f"{v:,.2f}"
            if abs(v) >= 0.01:
                return f"{v:.4f}"
            return f"{v:.8f}"

        def _mag(val):
            v = _flt(val)
            if v is None or v == 0:
                return ""
            for corte, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
                if abs(v) >= corte:
                    return f"{v / corte:,.2f}{suf}"
            return f"{v:,.0f}"

        def _pct(val, signo=False):
            v = _flt(val)
            if v is None:
                return ""
            return f"{v:+.1%}" if signo else f"{v:.1%}"

        def _regimen(series):
            # Lo que taker y open interest si dicen: hacia donde va el libro entero. Se cuenta, no se
            # promedia -- un par con open interest chico no debe pesar igual que BTC en una media.
            oi_baja, tk_baja, medidos = 0, 0, 0
            for serie in series.values():
                oi = [f["open_interest"] for f in serie if f["open_interest"] is not None]
                tk = [f["taker_ratio"] for f in serie if f["taker_ratio"] is not None]
                if len(oi) < 8 or len(tk) < 3:
                    continue
                medidos += 1
                if sum(oi[-7:]) / 7 < sum(oi) / len(oi):
                    oi_baja += 1
                if tk[-1] < sum(tk[:-1]) / (len(tk) - 1):
                    tk_baja += 1
            return medidos, oi_baja, tk_baja

        def _rango_52s(last, maximo, minimo):
            # Donde esta el precio dentro del ano: 0 = minimo, 1 = maximo. Es descriptivo, no un
            # voto -- no hay 13F ni analistas que opinen sobre un par.
            if last is None or maximo is None or minimo is None or maximo <= minimo:
                return None, "S/D"
            pos = max(0.0, min(1.0, (last - minimo) / (maximo - minimo)))
            if pos <= 0.20:
                return pos, "PISO"
            if pos <= 0.40:
                return pos, "BAJO"
            if pos <= 0.60:
                return pos, "MEDIO"
            if pos <= 0.80:
                return pos, "ALTO"
            return pos, "TECHO"

        cartera = self.ScMarket.load_cartera_inst(self.accounts, categoria="C", orden="marketCap DESC")
        # Una sola consulta para toda la ventana, no una por par: Binance solo expone 31 dias de estas
        # series y por eso las persiste Agente_CryptoPositioning -- aca se lee de crypto_positioning.
        # La ventana larga es la de la Senal; el regimen sigue leyendo el ultimo mes.
        series = self.ScMarket.load_positioning([r["symbol"] for r in cartera],
                                                dias=DIAS_HISTORIA_DIVERGENCIA_CRIPTO)
        medidos, oi_baja, tk_baja = _regimen({sym: serie[-30:] for sym, serie in series.items()})

        filas = []
        for row in cartera:
            last = _flt(row.get("lastPrice"))
            maximo = _flt(row.get("fiftyTwoWeekHigh"))
            minimo = _flt(row.get("fiftyTwoWeekLow"))
            circ = _flt(row.get("floatShares"))
            total = _flt(row.get("sharesOutstanding"))
            pos, tag = _rango_52s(last, maximo, minimo)
            dist = (last / maximo - 1) if last and maximo else None
            pct_circ = (circ / total) if circ and total else None
            rango = f"{_TAG_DISPLAY[tag]:<9}  {pos:.0%}" if pos is not None else _TAG_DISPLAY[tag]
            # El unico insumo de futuros con signos mezclados entre pares: las cuentas grandes contra
            # la masa. Taker y open interest apuntan igual en 16-18 de los 18 pares (regimen, no
            # discriminacion por par), asi que no votan -- se informan como regimen en el encabezado.
            # La medida, el umbral y la etiqueta no viven aca: los decide consenso_score.
            div = divergencia_cripto(row["symbol"], series.get(row["symbol"]))
            senal, voto, _n = senal_cripto(div)
            filas.append(
                {
                    "values": (
                        row["symbol"],
                        (row.get("shortName") or "")[:30],
                        _precio(last),
                        senal,
                        f"{div:+.2f}" if div is not None else "",
                        _mag(row.get("marketCap")),
                        rotacion_tag(
                            "C",
                            row.get("volume"),
                            row.get("marketCap"),
                            row.get("floatShares"),
                            row.get("sharesOutstanding"),
                        ),
                        _mag(row.get("volume")),
                        _mag(row.get("averageVolume")),
                        _mag(circ),
                        _mag(total),
                        _pct(pct_circ),
                        _precio(maximo),
                        _precio(minimo),
                        _pct(dist, signo=True),
                        rango,
                    ),
                    "tag": senal,
                    "rango_tag": tag,
                    "voto": voto,
                }
            )

        # La fila se colorea por Senal, igual que en Stock -- ttk.Treeview colorea por fila y no por
        # celda, asi que el color va al dato que manda. El rango de 52 semanas queda como texto y
        # ordena dentro de cada grupo de Senal.
        filas.sort(key=lambda r: (-r["voto"], _TAG_ORDER.get(r["rango_tag"], 99), r["values"][0]))
        contadores, cont_senal = {}, {}
        for f in filas:
            contadores[f["rango_tag"]] = contadores.get(f["rango_tag"], 0) + 1
            cont_senal[f["tag"]] = cont_senal.get(f["tag"], 0) + 1

        win = tk.Toplevel(self)
        self._cripto_win = win
        win.protocol(
            "WM_DELETE_WINDOW",
            lambda: (win.destroy(), setattr(self, "_cripto_win", None)),
        )
        win.title("Señales — Cripto")
        win.configure(bg="black")
        win.geometry(f"1140x520+{650}+{400}")

        tk.Label(
            win,
            text=f"Señales — Cripto ({len(filas)} pares)   ·   el Consenso 13F/analistas no aplica a cripto",
            bg="black",
            fg="cyan",
            font=("Arial", 11, "bold"),
        ).pack(pady=(8, 2))

        if medidos:
            regimen = (f"régimen del libro ({medidos} pares medidos):   open interest cayendo en "
                       f"{oi_baja}   ·   taker bajo su media en {tk_baja}")
        else:
            regimen = "régimen del libro: sin serie persistida — corre Agente_CryptoPositioning"
        tk.Label(win, text=regimen, bg="black", fg="#999999", font=("Arial", 9)).pack(pady=(0, 4))

        _FIXED_COLS = ("Symbol", "Nombre", "Last")
        _COL_DEFS = (
            ("Symbol", 95, "w"),
            ("Nombre", 165, "w"),
            ("Last", 95, "e"),
            ("Señal", 100, "center"),
            ("Diverg", 65, "e"),
            ("Market Cap", 90, "e"),
            ("Rotación", 85, "center"),
            ("Vol 24h USD", 95, "e"),
            ("Vol Prom", 90, "e"),
            ("Supply Circ", 95, "e"),
            ("Supply Total", 95, "e"),
            ("% Circ", 65, "e"),
            ("Máx 52s (Obj)", 100, "e"),
            ("Mín 52s", 95, "e"),
            ("Dist Máx", 75, "e"),
            ("Rango 52s", 130, "w"),
        )
        all_cols = tuple(d[0] for d in _COL_DEFS)
        col_align = {d[0]: {"anchor": d[2], "width": d[1]} for d in _COL_DEFS}

        # El pie se empaqueta ANTES del treeview y con side=BOTTOM: pack reparte en orden de
        # llamada, asi que el ultimo widget es el que se recorta si falta alto. Con el pie primero
        # los contadores y el Cancel tienen su franja asegurada, no dependen de la geometria.
        resumen_frame = tk.Frame(win, bg="#111111")
        resumen_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=(2, 6))
        for key, color in _TAG_COLOR:
            tk.Label(
                resumen_frame,
                text=f"{_TAG_DISPLAY[key]}: {contadores.get(key, 0)}",
                bg="#111111",
                fg=color,
                font=("Arial", 9),
            ).pack(side=tk.LEFT, padx=10, pady=2)

        ttk.Button(
            resumen_frame,
            text="Cancel",
            width=10,
            command=lambda: (win.destroy(), setattr(self, "_cripto_win", None)),
        ).pack(side=tk.RIGHT, padx=8, pady=2)

        senal_frame = tk.Frame(win, bg="#111111")
        senal_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=(2, 0))
        tk.Label(senal_frame, text=f"Señal (umbral {UMBRAL_DIVERGENCIA_CRIPTO:.1f} desvíos):", bg="#111111",
                 fg="#777777", font=("Arial", 9)).pack(side=tk.LEFT, padx=(10, 4), pady=2)
        for key, color in _SENAL_COLOR:
            tk.Label(
                senal_frame,
                text=f"{key}: {cont_senal.get(key, 0)}",
                bg="#111111",
                fg=color,
                font=("Arial", 9),
            ).pack(side=tk.LEFT, padx=10, pady=2)

        frame = tk.Frame(win, bg="black")
        frame.pack(fill=tk.X, padx=8, pady=4)

        ct = CustomTreeview(
            master=frame,
            columns=all_cols,
            fixed_columns=_FIXED_COLS,
            sort_columns=True,
            height=19,
            column_alignments=col_align,
        )
        ct.master.config(bg="black")
        ct.heard.config(bg="black")
        ct.right.config(bg="black")

        for tag, color in _SENAL_COLOR:
            ct.tree_fixed.tag_configure(tag, foreground=color)
            ct.tree_scroll.tag_configure(tag, foreground=color)

        # insert_row() y no insert() directo: es el unico camino que llena CustomTreeview._id_map,
        # de donde sale el iid gemelo para sincronizar la seleccion entre las dos mitades.
        for f in filas:
            ct.insert_row(values=f["values"], tag=f["tag"])

        bind_tv_web_menu(ct.tree_fixed, win, colors=self.colors)

    def _show_historia(self, sym):
        """Historia de un símbolo: el 13F por trimestre (`fund_holdings`) y las fotos semanales de la empresa
        (`valoracion_historia`). Solo lee. El gráfico pone Buy% y Sell% de los últimos trimestres contra la cantidad
        de fondos, para ver de un vistazo si el símbolo gana o pierde interés institucional."""
        def _flt(val):
            try:
                return float(val)
            except (TypeError, ValueError):
                return None

        def _mag(val, signo=False):
            v = _flt(val)
            if v is None:
                return ""
            s = "+" if signo and v > 0 else ""
            for corte, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
                if abs(v) >= corte:
                    return f"{s}{v / corte:,.2f}{suf}"
            return f"{s}{v:,.0f}"

        def _pct(val, signo=False):
            v = _flt(val)
            if v is None:
                return ""
            return f"{v:+.1%}" if signo else f"{v:.1%}"

        def _fmt(val, tipo):
            v = _flt(val)
            if val is None or (tipo != str and v is None):
                return ""
            if tipo == "pct":
                return _pct(min(v, 1.0) if v > 0 else v)
            if tipo == "mag":
                return _mag(v)
            if tipo == "ent":
                return f"{v:,.0f}"
            if tipo == "num":
                return f"{v:,.2f}"
            return str(val)

        def _cerrar():
            win.destroy()
            self._historia_win = None

        def _mostrar_fondos(_event=None):
            sel = ct_q.tree_fixed.selection()
            if not sel:
                return
            q = por_trimestre.get(ct_q.tree_fixed.item(sel[0], "values")[0])
            if not q:
                return
            ct_f.delete_row()
            lbl_fondos.config(
                text=f"Fondos que se movieron en {q['trimestre']}: {len(q['detalle'])}   ·   "
                f"mantienen {q['Mantienen']} (no se listan)"
            )
            for d in q["detalle"]:
                delta_pct = d["delta"] / d["antes"] if d["delta"] is not None and d["antes"] else None
                ct_f.insert_row(
                    values=(
                        (nombres.get(d["fund_id"]) or str(d["fund_id"]))[:50],
                        d["movimiento"],
                        _mag(d["antes"]),
                        _mag(d["ahora"]),
                        _mag(d["delta"], signo=True),
                        _pct(delta_pct, signo=True),
                    ),
                    tag=d["movimiento"],
                )
            x_sel = x_por_trimestre.get(q["trimestre"])
            marca.set_visible(x_sel is not None)
            if x_sel is not None:
                marca.set_xdata([x_sel, x_sel])
            canvas_q.draw_idle()

        _MOV_COLOR = (
            ("Entran", "#00FF88"),
            ("Suben", "#00D4FF"),
            ("Mantienen", "#888888"),
            ("Bajan", "#FFA500"),
            ("Salen", "#FF6060"),
            ("Sin 13F ant", "#777777"),
            ("Sin 13F", "#777777"),
        )
        _TRIMESTRES_GRAFICO = 8
        _COLS_EMPRESA = (
            ("fecha", "Fecha", 90, "center", str),
            ("precio", "Precio", 75, "e", "num"),
            ("consenso_tag", "Señal", 110, "center", str),
            ("categoriaActivo", "Cat", 45, "center", str),
            ("inst_score", "Inst Score", 75, "e", "num"),
            ("fh_count", "13F Inst", 70, "e", "ent"),
            ("inst_ownership_pct", "Inst %", 65, "e", "pct"),
            ("fh_buy_ratio", "13F Buy%", 75, "e", "pct"),
            ("fh_sell_ratio", "13F Sell%", 75, "e", "pct"),
            ("new_entrants", "Nuevos", 65, "e", "ent"),
            ("full_exits", "Salidas", 65, "e", "ent"),
            ("fh_call_shares", "Calls", 75, "e", "mag"),
            ("fh_put_shares", "Puts", 75, "e", "mag"),
            ("insider_ownership_pct", "Insider %", 75, "e", "pct"),
            ("analyst_rec", "Analistas", 85, "center", str),
            ("analyst_mean", "Ana Media", 75, "e", "num"),
            ("analyst_count", "Ana N", 55, "e", "ent"),
            ("targetMeanPrice", "Tgt Mean", 75, "e", "num"),
            ("targetHighPrice", "Tgt High", 75, "e", "num"),
            ("targetLowPrice", "Tgt Low", 75, "e", "num"),
            ("grossMargins", "Gross M", 70, "e", "pct"),
            ("ebitdaMargins", "EBITDA M", 75, "e", "pct"),
            ("operatingMargins", "Op M", 65, "e", "pct"),
            ("inst_top_holder", "Top Holder", 200, "w", str),
        )

        if self._historia_win is not None and self._historia_win.winfo_exists():
            self._historia_win.destroy()

        cruda = Fondos13F().load_historia_13f(sym)
        nombres = cruda.get("nombres", {})
        trimestres = historia_13f(cruda.get("filas", []), cruda.get("presencia", []))
        por_trimestre = {q["trimestre"]: q for q in trimestres}
        fotos = self.ScMarket.load_radar(
            self.account, symbol=sym, fotos=520, columnas=tuple(c[0] for c in _COLS_EMPRESA)
        )
        fila = next((r for r in (self.market or []) if self.ix and r[self.ix.index("symbol")] == sym), None)
        hoy = {c: fila[self.ix.index(c)] if fila and c in self.ix else None
               for c in ("shortName", "fh_count", "fh_buy_ratio", "fh_sell_ratio")}

        win = tk.Toplevel(self)
        self._historia_win = win
        win.protocol("WM_DELETE_WINDOW", _cerrar)
        win.title(f"Historia — {sym}")
        win.configure(bg="black")
        win.geometry("1400x800+300+150")

        tk.Label(
            win,
            text=f"Historia — {sym}   {(hoy['shortName'] or '')[:40]}",
            bg="black",
            fg="cyan",
            font=("Arial", 11, "bold"),
        ).pack(pady=(8, 2))
        tk.Label(
            win,
            text=f"Hoy en market (fondos con 13F del período vigente contra su 13F anterior):   "
            f"13F Inst {_fmt(hoy['fh_count'], 'ent') or '—'}   ·   13F Buy% {_pct(hoy['fh_buy_ratio']) or '—'}"
            f"   ·   13F Sell% {_pct(hoy['fh_sell_ratio']) or '—'}",
            bg="black",
            fg="#999999",
            font=("Arial", 9),
        ).pack(pady=(0, 4))

        # El pie primero y con side=BOTTOM, como en Señal Cripto: si falta alto se recorta una tabla, no el Cancel.
        pie = tk.Frame(win, bg="#111111")
        pie.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=(2, 6))
        for mov, color in _MOV_COLOR:
            tk.Label(pie, text=mov, bg="#111111", fg=color, font=("Arial", 9)).pack(side=tk.LEFT, padx=6, pady=2)
        ttk.Button(pie, text="Cancel", width=10, command=_cerrar).pack(side=tk.RIGHT, padx=8, pady=2)
        tk.Label(
            win,
            text="Trimestre = el de presentación del 13F, que informa la tenencia del trimestre anterior.\n"
            "Buy%/Sell% corr = (Entran + Suben) y (Bajan + Salen) sobre Entran + Suben + Mantienen + Bajan + Salen.   "
            "Los dos Sin 13F no cuentan: el fondo no tiene 13F cargado en uno de los dos trimestres.",
            bg="black",
            fg="#777777",
            font=("Arial", 8),
            justify=tk.LEFT,
        ).pack(side=tk.BOTTOM, fill=tk.X, padx=10)

        cols_q = (
            ("Trimestre", 80, "center"),
            ("Fondos", 60, "e"),
            ("Acciones", 85, "e"),
            ("Δ Acc", 85, "e"),
            ("Entran", 60, "e"),
            ("Suben", 60, "e"),
            ("Mantienen", 75, "e"),
            ("Bajan", 60, "e"),
            ("Salen", 60, "e"),
            ("Sin 13F ant", 85, "e"),
            ("Sin 13F", 65, "e"),
            ("Buy% corr", 75, "e"),
            ("Sell% corr", 85, "e"),
        )
        texto_13f = "13F por trimestre (fund_holdings)"
        if not cruda:
            texto_13f += "   ·   no se pudo leer la BD"
        elif not trimestres:
            texto_13f += "   ·   sin filas del 13F para este símbolo"
        # Las dos primeras tablas a la izquierda, con el mismo ancho, y el gráfico a la derecha. Cada tabla queda con
        # su ancho natural: CustomTreeview estira el marco de la barra vertical y la despega si le sobra ancho
        cuerpo = tk.Frame(win, bg="black")
        cuerpo.pack(fill=tk.X, padx=8)
        izq = tk.Frame(cuerpo, bg="black")
        izq.pack(side=tk.LEFT, anchor="n")
        der = tk.Frame(cuerpo, bg="black")
        der.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(10, 0))
        tk.Label(izq, text=texto_13f, bg="black", fg="white", font=("Arial", 9, "bold")).pack(anchor="w", padx=2)
        frame_q = tk.Frame(izq, bg="black")
        frame_q.pack(anchor="w", pady=(0, 4))
        ct_q = CustomTreeview(
            master=frame_q,
            columns=tuple(c[0] for c in cols_q),
            fixed_columns=("Trimestre",),
            height=6,
            column_alignments={c[0]: {"anchor": c[2], "width": c[1]} for c in cols_q},
        )
        for q in trimestres:
            ct_q.insert_row(
                values=(
                    q["trimestre"],
                    q["fondos"],
                    _mag(q["acciones"]),
                    _mag(q["delta_acciones"], signo=True),
                    q["Entran"],
                    q["Suben"],
                    q["Mantienen"],
                    q["Bajan"],
                    q["Salen"],
                    q["Sin 13F ant"],
                    q["Sin 13F"],
                    _pct(q["buy_corr"]),
                    _pct(q["sell_corr"]),
                )
            )

        lbl_fondos = tk.Label(izq, text="", bg="black", fg="white", font=("Arial", 9, "bold"))
        lbl_fondos.pack(anchor="w", padx=2)
        cols_f = (
            ("Fondo", 425, "w"),
            ("Movimiento", 100, "center"),
            ("Acc antes", 110, "e"),
            ("Acc ahora", 110, "e"),
            ("Δ Acc", 110, "e"),
            ("Δ%", 80, "e"),
        )
        frame_f = tk.Frame(izq, bg="black")
        frame_f.pack(anchor="w", pady=(0, 4))
        ct_f = CustomTreeview(
            master=frame_f,
            columns=tuple(c[0] for c in cols_f),
            fixed_columns=("Fondo", "Movimiento"),
            sort_columns=True,
            height=10,
            column_alignments={c[0]: {"anchor": c[2], "width": c[1]} for c in cols_f},
        )
        for mov, color in _MOV_COLOR:
            ct_f.tag_configure(mov, foreground=color)

        # Buy% y Sell% en el eje izquierdo y los fondos en barras en el derecho: las líneas van delante de las barras.
        # Mismo estilo que los gráficos de Gestión: título y leyenda dentro de la figura, sin marco arriba ni abajo
        serie = trimestres[:_TRIMESTRES_GRAFICO][::-1]
        x_por_trimestre = {q["trimestre"]: i for i, q in enumerate(serie)}
        cchart = self.colors["cchart"]
        fig_q = Figure(figsize=(4.1, 3.0), dpi=100, layout="constrained")
        fig_q.set_facecolor(self.colors["bgcolor"])
        ax_pct = fig_q.add_subplot()
        ax_fondos = ax_pct.twinx()
        ax_pct.set_zorder(ax_fondos.get_zorder() + 1)
        ax_pct.patch.set_visible(False)
        ax_fondos.patch.set_visible(True)
        ax_fondos.set_facecolor(cchart["fondo"])
        eje_x = range(len(serie))
        ax_fondos.bar(eje_x, [q["fondos"] for q in serie], width=0.5, color=cchart["plot5"], alpha=0.7, label="Fondos")
        for clave, nombre, color in (("buy_corr", "Buy% corr", cchart["plot11"]),
                                     ("sell_corr", "Sell% corr", cchart["plot31"])):
            ax_pct.plot(eje_x, [np.nan if q[clave] is None else q[clave] * 100 for q in serie], color=color,
                        marker="o", markersize=3, linewidth=1, ls="--", alpha=0.9, label=nombre)
        ax_pct.set_ylim(0, 100)
        ax_pct.set_yticks(range(0, 101, 20))
        ax_pct.set_yticklabels([f"{v}%" for v in range(0, 101, 20)])
        ax_pct.grid(True, color=cchart["texto"], linewidth=0.1)
        ax_pct.set_xlim(-0.5, len(serie) - 0.5)
        ax_pct.set_xticks(list(eje_x))
        ax_pct.set_xticklabels([q["trimestre"] for q in serie], rotation=30, ha="right")
        ax_pct.set_ylabel("Buy% / Sell%", fontsize=6, color=cchart["asy"])
        ax_pct.tick_params(labelsize=6, colors=cchart["asy"])
        ax_fondos.set_ylabel("Fondos", fontsize=6, color=cchart["plot0"])
        ax_fondos.tick_params(labelsize=6, colors=cchart["plot0"])
        for eje in (ax_pct, ax_fondos):
            eje.spines[["top", "bottom"]].set_visible(False)
        ax_pct.spines["left"].set_color(cchart["asy"])
        ax_fondos.spines["right"].set_color(cchart["plot0"])
        h_pct, l_pct = ax_pct.get_legend_handles_labels()
        h_fondos, l_fondos = ax_fondos.get_legend_handles_labels()
        fig_q.legend(h_pct + h_fondos, l_pct + l_fondos, loc="outside upper right", fontsize=5)
        fig_q.suptitle(f"Buy% y Sell% corr contra fondos\núltimos {len(serie)} trimestres", x=0.03, ha="left",
                       fontsize="smaller", color=cchart["titulo"])
        marca = ax_pct.axvline(0, color=cchart["plot0"], linewidth=1, linestyle=":", visible=False)
        canvas_q = FigureCanvasTkAgg(fig_q, master=der)
        canvas_q.draw()
        canvas_q.get_tk_widget().pack(expand=True)

        texto_emp =f"Empresa por foto semanal (valoracion_historia): {len(fotos)} fotos"
        if fotos and all(f.get("inst_top_holder") is None and f.get("analyst_count") is None for f in fotos):
            texto_emp += "   ·   las columnas nuevas se llenan desde la foto del 2026-11-30"
        tk.Label(win, text=texto_emp, bg="black", fg="white", font=("Arial", 9, "bold")).pack(anchor="w", padx=10)
        frame_e = tk.Frame(win, bg="black")
        frame_e.pack(fill=tk.X, padx=8, pady=(0, 4))
        ct_e = CustomTreeview(
            master=frame_e,
            columns=tuple(c[1] for c in _COLS_EMPRESA),
            fixed_columns=("Fecha",),
            height=8,
            column_alignments={c[1]: {"anchor": c[3], "width": c[2]} for c in _COLS_EMPRESA},
        )
        for foto in fotos:
            ct_e.insert_row(values=tuple(_fmt(foto.get(c[0]), c[4]) for c in _COLS_EMPRESA))

        for ct in (ct_q, ct_f, ct_e):
            ct.master.config(bg="black")
            ct.heard.config(bg="black")
            ct.right.config(bg="black")

        ct_q.tree_fixed.bind("<<TreeviewSelect>>", _mostrar_fondos, add="+")
        primeros = ct_q.tree_fixed.get_children()
        if primeros:
            ct_q.tree_fixed.selection_set(primeros[0])

    def _show_radar_cartera(self):
        def _mover(event):
            symbol = por_ax.get(event.inaxes)
            if symbol is None:
                _ocultar(event)
                return
            if tip["symbol"] != symbol:
                tip["symbol"] = symbol
                tip["texto"].config(text=textos[symbol])
            x, y = win.winfo_pointerxy()
            tip["win"].geometry(f"+{x + 16}+{y + 12}")
            tip["win"].deiconify()
            tip["win"].lift()

        def _ocultar(_event):
            tip["symbol"] = None
            tip["win"].withdraw()

        def _clic(event):
            symbol = por_ax.get(event.inaxes)
            if symbol is not None and event.button == 1:
                _ocultar(event)
                self._radar_detalle(win, por_symbol[symbol], pares)

        def _cerrar():
            win.destroy()
            self._radar_win = None

        def _filtrar(clave):
            # Un clic en un contador deja solo esa Señal (o solo los que tienen aviso); otro clic en el mismo,
            # o en "Todas", los muestra todos. Igual que la ventana Señal
            if clave is None and filtro["clave"] is None:
                return
            filtro["clave"] = None if clave == filtro["clave"] else clave
            _mostrar()

        def _mostrar():
            visibles = [
                s for s in orden
                if filtro["clave"] is None
                or (filtro["clave"] == "aviso" and avisos[s])
                or (por_symbol[s][0]["consenso_tag"] or "— S/D") == filtro["clave"]
            ]
            filas_grilla = max(1, math.ceil(len(visibles) / columnas))
            fig.clear()
            fig.subplots_adjust(left=0.02, right=0.98, top=0.93, bottom=0.03, wspace=0.45, hspace=0.55)
            por_ax.clear()
            for i, s in enumerate(visibles):
                fila = por_symbol[s][0]
                color = color_senal(fila["consenso_tag"])
                ax = fig.add_subplot(filas_grilla, columnas, i + 1, projection="polar")
                ax.set_facecolor("#111111")
                draw_radar(ax, fila, color, etiquetas=False)
                ax.set_title(s + (" ⚠" if avisos[s] else ""), color=color, fontsize=8, pad=3)
                por_ax[ax] = s
            # El alto de la figura crece con las filas y el lienzo hace scroll: los radares no se achican
            alto = 140 * filas_grilla
            scroll.itemconfig(item, height=alto)
            scroll.configure(scrollregion=(0, 0, 0, alto))
            scroll.yview_moveto(0)
            canvas.draw_idle()
            cuantos = f"{len(orden)}" if filtro["clave"] is None else f"{len(visibles)} de {len(orden)}"
            hdr.config(text=f"Radar de valoración — cartera Stock ({cuantos} símbolos)   ·   foto {fecha:%d/%m/%Y}")
            for k, lbl in contador_lbl.items():
                lbl.config(bg="#333333" if k == filtro["clave"] else "#111111")

        if self._radar_win is not None and self._radar_win.winfo_exists():
            self._radar_win.lift()
            return

        historia = self.ScMarket.load_radar(self.account, fotos=12)
        if not historia:
            messagebox.showinfo(
                "Radar", "No hay foto de valoración de la cartera: la escribe Agente_ValoracionSemanal.", parent=self
            )
            return

        # load_radar ordena por símbolo y fecha DESC: la primera fila de cada símbolo es su última foto
        por_symbol = {}
        for fila in historia:
            por_symbol.setdefault(fila["symbol"], []).append(fila)
        # Los pares de la mediana salen de la última foto del universo, la misma que dibuja cada radar
        pares = pares_por_grupo(self.ScMarket.load_radar(self.account, universo=True), COLUMNAS_EJES)
        orden = sorted(
            por_symbol,
            key=lambda s: (orden_senal(por_symbol[s][0]["consenso_tag"]), -area_radar(por_symbol[s][0]), s),
        )

        # Los valores van solo en el tooltip: la grilla no lleva números (plan-valoracion.md § 7)
        textos, avisos, contadores = {}, {}, {}
        for s in orden:
            fila = por_symbol[s][0]
            tag = fila["consenso_tag"] or "— S/D"
            contadores[tag] = contadores.get(tag, 0) + 1
            avisos[s] = avisos_radar(por_symbol[s])
            lineas = [f"{s}   {tag}"]
            for c in COLUMNAS_EJES:
                valor = "s/d" if fila[c] is None else f"{fila[c]:.2f}"
                lineas.append(f"{c[4:].capitalize():<10}{valor:>6}")
            lineas.append(f"Área {area_radar(fila):.2f}   ·   foto {fila['fecha']:%d/%m/%Y}")
            lineas += [f"⚠ {a}" for a in avisos[s]]
            textos[s] = "\n".join(lineas)

        columnas = 10
        fecha = max(f["fecha"] for f in historia)
        filtro = {"clave": None}
        contador_lbl = {}

        win = tk.Toplevel(self)
        self._radar_win = win
        win.protocol("WM_DELETE_WINDOW", _cerrar)
        win.title("Radar — cartera Stock")
        win.configure(bg="black")
        win.geometry(f"1240x{min(140 * math.ceil(len(orden) / columnas) + 190, 900)}+{120}+{60}")

        hdr = tk.Label(win, bg="black", fg="cyan", font=("Arial", 11, "bold"))
        hdr.pack(pady=(8, 2))
        tk.Label(
            win,
            text=(
                "Ejes en sentido horario desde arriba: " + " · ".join(c[4:].capitalize() for c in COLUMNAS_EJES)
                + "   ·   debajo: la Señal y su suma, en su color   ·   "
                "orden: Señal y, dentro de cada una, el área   ·   ⚠ aviso   ·   clic: detalle"
            ),
            bg="black",
            fg="#999999",
            font=("Arial", 9),
        ).pack(pady=(0, 4))

        pie = tk.Frame(win, bg="#111111")
        pie.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=(2, 6))
        lbl_todas = tk.Label(
            pie, text=f"Todas: {len(orden)}", bg="#111111", fg="white", font=("Arial", 9), cursor="hand2"
        )
        lbl_todas.pack(side=tk.LEFT, padx=10, pady=2)
        lbl_todas.bind("<Button-1>", lambda _e: _filtrar(None))
        for tag, cantidad in contadores.items():
            contador_lbl[tag] = tk.Label(
                pie, text=f"{tag}: {cantidad}", bg="#111111", fg=color_senal(tag), font=("Arial", 9), cursor="hand2"
            )
        contador_lbl["aviso"] = tk.Label(
            pie, text=f"⚠ con aviso: {sum(1 for s in orden if avisos[s])}", bg="#111111", fg="#FFA500",
            font=("Arial", 9), cursor="hand2",
        )
        for clave, lbl in contador_lbl.items():
            lbl.pack(side=tk.LEFT, padx=10, pady=2)
            lbl.bind("<Button-1>", lambda _e, k=clave: _filtrar(k))
        ttk.Button(pie, text="Cancel", width=10, command=_cerrar).pack(side=tk.RIGHT, padx=8, pady=2)

        barra = ttk.Scrollbar(win, orient="vertical")
        barra.pack(side=tk.RIGHT, fill=tk.Y)
        scroll = tk.Canvas(win, bg="black", highlightthickness=0, yscrollcommand=barra.set)
        scroll.pack(fill=tk.BOTH, expand=True, padx=(8, 0))
        barra.config(command=scroll.yview)
        fig = Figure(figsize=(12.2, 1.4), dpi=100, facecolor="black")
        por_ax = {}
        canvas = FigureCanvasTkAgg(fig, master=scroll)
        item = scroll.create_window((0, 0), window=canvas.get_tk_widget(), anchor="nw", width=1200)
        # El ancho de la figura sigue al de la ventana; el alto lo fija _mostrar() según las filas
        scroll.bind("<Configure>", lambda e: scroll.itemconfig(item, width=e.width))
        win.bind("<MouseWheel>", lambda e: scroll.yview_scroll(-e.delta // 120, "units"), add="+")
        _mostrar()

        tip = {"symbol": None, "win": tk.Toplevel(win)}
        tip["win"].withdraw()
        tip["win"].overrideredirect(True)
        tip["texto"] = tk.Label(
            tip["win"], bg="#222222", fg="white", font=("Consolas", 9), justify=tk.LEFT, padx=6, pady=4
        )
        tip["texto"].pack()
        canvas.mpl_connect("motion_notify_event", _mover)
        canvas.mpl_connect("figure_leave_event", _ocultar)
        canvas.mpl_connect("button_press_event", _clic)

    def _radar_detalle(self, parent, filas, pares):
        fila = filas[0]
        color = color_senal(fila["consenso_tag"])
        mediana = mediana_ejes(pares, fila["sector"], fila["industry"])
        cambios = cambios_radar(filas)
        avisos = avisos_radar(filas)
        nombres = {c: c[4:].capitalize() for c in COLUMNAS_EJES}

        win = tk.Toplevel(parent)
        win.title(f"Radar — {fila['symbol']}")
        win.configure(bg="black")
        win.geometry(f"1060x660+{180}+{100}")
        tk.Label(
            win,
            text=f"{fila['symbol']}   ·   {fila['consenso_tag'] or '— S/D'}   ·   foto {fila['fecha']:%d/%m/%Y}",
            bg="black",
            fg=color,
            font=("Arial", 11, "bold"),
        ).pack(pady=(8, 2))
        if all(v is None for v in mediana.values()):
            referencia = f"Sin mediana de pares: su grupo tiene menos de {MIN_PARES} símbolos con dato"
        elif fila["sector"] == "Financial Services":
            referencia = (f"Punteado blanco: mediana de su industria ({fila['industry']}), o del sector si la "
                          f"industria tiene menos de {MIN_PARES} pares")
        else:
            referencia = f"Punteado blanco: mediana de su sector ({fila['sector']})"
        tk.Label(win, text=referencia, bg="black", fg="#999999", font=("Arial", 9)).pack(pady=(0, 4))

        # El pie primero y con side=BOTTOM: así el Cancel y los avisos no se recortan si falta alto
        pie = tk.Frame(win, bg="#111111")
        pie.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=(0, 6))
        ttk.Button(pie, text="Cancel", width=10, command=win.destroy).pack(side=tk.RIGHT, padx=8, pady=2)
        info = tk.Frame(win, bg="#111111")
        info.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=(2, 0))
        if cambios is None:
            texto = "Sin historia: hace falta una segunda foto semanal para ver qué cambió y cómo se mueven los ejes"
        elif not cambios:
            texto = f"Qué cambió: ningún eje se movió más de {UMBRAL_CAMBIO_EJE} desde la foto anterior"
        else:
            texto = "Qué cambió: " + "   ·   ".join(
                f"{nombres[c]} {antes:.2f} → {ahora:.2f}" for c, antes, ahora in cambios
            )
        tk.Label(info, text=texto, bg="#111111", fg="white", font=("Arial", 9)).pack(anchor=tk.W, padx=10, pady=2)
        tk.Label(
            info, text="Avisos (no generan órdenes):" if avisos else "Avisos: ninguno", bg="#111111", fg="#777777",
            font=("Arial", 9),
        ).pack(anchor=tk.W, padx=10, pady=(2, 0))
        for aviso in avisos:
            tk.Label(info, text=f"⚠ {aviso}", bg="#111111", fg="#FFA500", font=("Arial", 9, "bold")).pack(
                anchor=tk.W, padx=24, pady=1
            )

        fig = Figure(figsize=(10.4, 4.9), dpi=100, facecolor="black")
        if len(filas) >= 2:
            gs = fig.add_gridspec(1, 2, width_ratios=[2, 3], wspace=0.3, bottom=0.2)
            ax = fig.add_subplot(gs[0], projection="polar")
        else:
            ax = fig.add_subplot(1, 1, 1, projection="polar")
        ax.set_facecolor("#111111")
        draw_radar(ax, fila, color, referencia=mediana, fontsize=9)

        if len(filas) >= 2:
            serie = filas[::-1]
            x = range(len(serie))
            axh = fig.add_subplot(gs[1])
            axh.set_facecolor("#111111")
            for c, color_eje in zip(COLUMNAS_EJES, ("#4FC3F7", "#81C784", "#FFB74D", "#E57373", "#BA68C8")):
                axh.plot(x, [np.nan if f[c] is None else f[c] for f in serie], color=color_eje, marker="o",
                         markersize=3, linewidth=1.2, label=nombres[c])
            axh.set_ylim(0, 1.02)
            axh.set_xticks(list(x))
            axh.set_xticklabels([f"{f['fecha']:%d/%m}" for f in serie], fontsize=7, color="#cccccc")
            axh.tick_params(axis="y", labelsize=7, colors="#cccccc")
            for lado in axh.spines.values():
                lado.set_color("gray")
            axh.set_title(f"Ejes y precio en las últimas {len(serie)} fotos", color="white", fontsize=9)
            eje_precio = axh.twinx()
            eje_precio.plot(x, [np.nan if f["precio"] is None else f["precio"] for f in serie], color="#BBBBBB",
                            linestyle="--", linewidth=1.0, label="Precio")
            eje_precio.tick_params(axis="y", labelsize=7, colors="#999999")
            h_ejes, l_ejes = axh.get_legend_handles_labels()
            h_precio, l_precio = eje_precio.get_legend_handles_labels()
            axh.legend(h_ejes + h_precio, l_ejes + l_precio, fontsize=7, loc="upper center",
                       bbox_to_anchor=(0.5, -0.1), ncol=6, facecolor="#111111", edgecolor="gray", labelcolor="white")

        canvas = FigureCanvasTkAgg(fig, master=win)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=8)


_SEC_NCSR_URL = (
    "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={:010d}&type=N-CSR"
    "&dateb=&owner=include&count=10&output=atom"
)
_EXCLUIDOS_JSON = "market_excluidos.json"
_EXCLUIDOS_DIAS = 30
_QUOTE_URL = "https://query1.finance.yahoo.com/v7/finance/quote"
# sync_market: un símbolo nuevo es candidato desde 1B de capitalización (debajo hay pocos fondos 13F por empresa y el
# voto institucional queda flojo) y cada corrida evalúa a lo sumo 100, los más grandes primero: cada evaluación baja
# la historia de Yahoo, y los 715 pagadores medidos el 2026-12-12 en una sola corrida terminan en 429 (BACKLOG 112)
_PISO_CAPITALIZACION = 1e9
_TOPE_EVALUADOS = 100
# Acciones comunes que la regla de _es_preferente marcaría: de cinco letras, con la L de quinta y otro ticker de la
# misma emisora que es el comienzo del suyo. GOOGL es la única medida en NASDAQ (2026-12-12)
_COMUNES_SYMBOLS = {"GOOGL"}


def _nasdaq_fetch():
    """Filas del screener de NASDAQ y el total que declara: está completa si trae tantas filas como el total.
    Las filas salen de `download=true`, que las trae todas en una consulta, con la capitalización que sync_market usa
    de piso. La descarga no declara el total, que sale de una consulta de una fila."""
    ua = UserAgent()
    headers = {"User-Agent": ua.random, "Accept": "application/json"}
    base_url = "https://api.nasdaq.com/api/screener/stocks"
    resp = requests.get(f"{base_url}?tableonly=true&limit=1&offset=0", headers=headers, timeout=30)
    resp.raise_for_status()
    total = int(resp.json().get("data", {}).get("totalrecords") or 0)
    resp = requests.get(f"{base_url}?download=true", headers=headers, timeout=60)
    resp.raise_for_status()
    return resp.json().get("data", {}).get("rows") or [], total


def _sec_fondo_cerrado(cik):
    """True si el emisor presenta N-CSR (fondo cerrado; una BDC presenta 10-K), False si no, None si falló."""
    time.sleep(0.11)
    try:
        resp = requests.get(_SEC_NCSR_URL.format(int(cik)), headers=_SEC_HEADERS, timeout=15)
        resp.raise_for_status()
        return "<entry>" in resp.text
    except Exception:
        return None


def _excluidos_vigentes():
    """Símbolos rechazados hace menos de _EXCLUIDOS_DIAS: sync_market no los vuelve a evaluar hasta entonces."""
    limite = (datetime.now() - timedelta(days=_EXCLUIDOS_DIAS)).strftime("%Y-%m-%d")
    return {s for s, d in read_json_tmp(_EXCLUIDOS_JSON).items() if d.get("fecha", "") >= limite}


def _registrar_excluidos(nuevos):
    if not nuevos:
        return
    hoy = datetime.now().strftime("%Y-%m-%d")
    data = read_json_tmp(_EXCLUIDOS_JSON)
    data.update({s: {"motivo": m, "fecha": hoy} for s, m in nuevos.items()})
    write_json_tmp(_EXCLUIDOS_JSON, data)


def _es_preferente(symbol, cik, sec):
    """True si el símbolo es una preferente o nota de NASDAQ: cinco letras y la misma emisora (cik de la SEC) tiene un
    ticker más corto que es el comienzo del suyo, como AGNCL de AGNC. Yahoo les da el sector de la emisora, así que
    sin_sector no las saca (BACKLOG 119). La quinta letra A, B o K es otra clase de acción común (CENTA, METCB,
    LILAK) y no entra; las comunes con otra letra van en _COMUNES_SYMBOLS."""
    if not cik or len(symbol) != 5 or symbol[4] in "ABK" or symbol in _COMUNES_SYMBOLS:
        return False
    return any(sec.get(symbol[:k], (None, None))[0] == cik for k in range(1, 5))


def _motivo_fuera_de_universo(symbol, sec):
    """Por qué el símbolo no pertenece a market, que es de acciones comunes con dividendo maduro.
    None = pertenece; "" = sin dato para decidir, se conserva (una descarga vacía no decide nada)."""
    cik, exchange = sec.get(symbol, (None, None))
    if exchange == "OTC":
        return "otc"
    if _es_preferente(symbol, cik, sec):
        return "preferente"
    try:
        result = get_yfinance(ticket=symbol, vehiculo="Stock")
        if result is None:
            return ""
        info, datos = result
        qt = (info.get("quoteType") or "").upper()
        if not qt or qt == "NONE":
            return ""
        if qt in _ETF_TYPES or symbol in _ETF_SYMBOLS:
            return "etf"
        if not info.get("sector"):
            return "sin_sector"
        if datos is None or datos.empty or "Dividends" not in datos:
            return ""
        y_datos, _ = valoracion_historial(info, datos)
    except Exception as e:
        _logger.warning(f"_motivo_fuera_de_universo({symbol}): {e}")
        return ""
    maduro = dividendo_maduro(y_datos)
    if maduro is None:
        # Sin pagos en el historial: si Yahoo declara dividendo, el historial vino incompleto
        return "" if (info.get("dividendRate") or 0) > 0 else "no_maduro"
    if not maduro:
        return "no_maduro"
    if cik and _sec_fondo_cerrado(cik):
        return "fondo_cerrado"
    return None


def _safe_float(val):
    try:
        f = float(val) if val is not None else None
        return None if f is not None and (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return None


def _safe_date(val):
    if val is None:
        return None
    try:
        if isinstance(val, (int, float)):
            return datetime.fromtimestamp(val, tz=timezone.utc).date()
        return str(val)[:10]
    except Exception:
        return None


def sync_market(account):
    """
    Sincroniza la tabla market en 2 fases:
      Phase 1 — NASDAQ : descubre símbolos nuevos (INSERT mínimo). Es candidato lo que supera _PISO_CAPITALIZACION
                y Yahoo da como acción común con dividendo; de esos se evalúan los _TOPE_EVALUADOS más grandes, y
                solo entra lo que _motivo_fuera_de_universo acepta. Un rechazo no se reevalúa por _EXCLUIDOS_DIAS
      Phase 2 — yfinance: actualiza precio, mercado y fundamentales por símbolo (paralelo)
    Reemplaza HTTP directo + crumb por yf.Ticker().info — más robusto ante cambios de Yahoo.
    Hasta el 2026-12-12 el candidato lo decidía el nombre (sector inmobiliario, REIT o "Trust"), y el resto de
    las empresas con dividendo nunca entraba (BACKLOG 112).
    """

    # ── Phase 1: NASDAQ discovery ────────────────────────────────────────────
    def _pagadores(symbols):
        """Los que el quote de Yahoo da como acción común con dividendo. Un lote que falla se omite: sus símbolos
        vuelven a ser candidatos en la próxima corrida."""
        yahoo = yf.data.YfData()
        pagan = set()
        for i in range(0, len(symbols), 250):
            time.sleep(1.0)
            try:
                resp = yahoo.get(_QUOTE_URL, params={"symbols": ",".join(symbols[i : i + 250])}, timeout=15)
                resp.raise_for_status()
                for s in resp.json().get("quoteResponse", {}).get("result", []):
                    dividendo = max(
                        _safe_float(s.get("dividendRate")) or 0, _safe_float(s.get("trailingAnnualDividendRate")) or 0
                    )
                    if (s.get("quoteType") or "").upper() == "EQUITY" and dividendo > 0:
                        pagan.add(s.get("symbol", "").strip())
            except Exception as e:
                _logger.warning(f"sync_market: lote de Yahoo omitido ({e}) — {len(symbols[i : i + 250])} símbolos")
        return pagan

    # ── Phase 2: yfinance por símbolo ────────────────────────────────────────
    def _fetch_symbol_data(symbol):
        time.sleep(0.3)
        try:
            info = yf.Ticker(symbol.replace("^", "-")).info
            if not info:
                return symbol, [], []
            campos = [
                "shortName",
                "lastPrice",
                "previousClose",
                "open",
                "volume",
                "marketCap",
                "currency",
                "averageVolume",
                "fiftyTwoWeekHigh",
                "fiftyTwoWeekLow",
                "fiftyDayAverage",
                "twoHundredDayAverage",
                "trailingPE",
                "forwardPE",
                "trailingEps",
                "beta",
                "sector",
                "industry",
                "country",
                "dividendRate",
                "dividendYield",
                "exDividendDate",
                "payoutRatio",
                "fiveYearAvgDividendYield",
                "trailingAnnualDividendRate",
                "trailingAnnualDividendYield",
                "pegRatio",
                "priceToBook",
                "forwardEps",
                "trailingPegRatio",
                "lastFiscalYearEnd",
                "firstTradeDateEpochUtc",
                "targetHighPrice",
                "targetLowPrice",
                "targetMeanPrice",
                "returnOnAssets",
                "returnOnEquity",
                "earningsGrowth",
                "revenueGrowth",
                "freeCashflow",
                "grossMargins",
                "ebitdaMargins",
                "operatingMargins",
                "financialCurrency",
                "website",
            ]
            valores = [
                str(info.get("shortName") or "")[:60],
                _safe_float(info.get("currentPrice") or info.get("regularMarketPrice")),
                _safe_float(info.get("previousClose")),
                _safe_float(info.get("open")),
                _safe_float(info.get("volume")),
                _safe_float(info.get("marketCap")),
                str(info.get("currency") or "")[:6],
                _safe_float(info.get("averageVolume")),
                _safe_float(info.get("fiftyTwoWeekHigh")),
                _safe_float(info.get("fiftyTwoWeekLow")),
                _safe_float(info.get("fiftyDayAverage")),
                _safe_float(info.get("twoHundredDayAverage")),
                _safe_float(info.get("trailingPE")),
                _safe_float(info.get("forwardPE")),
                _safe_float(info.get("trailingEps")),
                _safe_float(info.get("beta")),
                str(info.get("sector") or "")[:50],
                str(info.get("industry") or "")[:80],
                str(info.get("country") or "")[:50],
                _safe_float(info.get("dividendRate")),
                _safe_float(info.get("dividendYield")),
                _safe_date(info.get("exDividendDate")),
                _safe_float(info.get("payoutRatio")),
                _safe_float(info.get("fiveYearAvgDividendYield")),
                _safe_float(info.get("trailingAnnualDividendRate")),
                _safe_float(info.get("trailingAnnualDividendYield")),
                _safe_float(info.get("pegRatio")),
                _safe_float(info.get("priceToBook")),
                _safe_float(info.get("forwardEps")),
                _safe_float(info.get("trailingPegRatio")),
                _safe_date(info.get("lastFiscalYearEnd")),
                _safe_date(info.get("firstTradeDateEpochUtc")),
                _safe_float(info.get("targetHighPrice")),
                _safe_float(info.get("targetLowPrice")),
                _safe_float(info.get("targetMeanPrice")),
                _safe_float(info.get("returnOnAssets")),
                _safe_float(info.get("returnOnEquity")),
                _safe_float(info.get("earningsGrowth")),
                _safe_float(info.get("revenueGrowth")),
                _safe_float(info.get("freeCashflow")),
                _safe_float(info.get("grossMargins")),
                _safe_float(info.get("ebitdaMargins")),
                _safe_float(info.get("operatingMargins")),
                str(info.get("financialCurrency") or "")[:6],
                str(info.get("website") or "")[:200],
            ]
            return symbol, campos, valores
        except Exception:
            return symbol, [], []

    # ── Ejecución ────────────────────────────────────────────────────────────
    market = MarketScreen()
    existing = market.load_symbols(account=account)

    # Phase 1: NASDAQ — solo INSERT símbolos nuevos que pertenecen al universo
    rows, _ = _nasdaq_fetch()
    sec = _sec_tickers()
    excluidos = _excluidos_vigentes()
    capitalizacion = {}
    for row in rows:
        symbol = (row.get("symbol", "") or "").strip()
        # Filtrar preferreds, warrants, rights, units (símbolo con guión/acento: ABR-D, ABR^D, AHT-F, GPMT^A, etc.)
        if not symbol or "-" in symbol or "^" in symbol or symbol in existing or symbol in excluidos:
            continue
        cap = _safe_float(row.get("marketCap")) or 0
        if cap >= _PISO_CAPITALIZACION:
            capitalizacion[symbol] = cap
    # Sin el padrón de la SEC no se puede descartar OTC ni fondo cerrado: los candidatos esperan a mañana
    candidatos = sorted(capitalizacion, key=capitalizacion.get, reverse=True) if sec else []
    pagan = _pagadores(candidatos) if candidatos else set()
    pagadores = [s for s in candidatos if s in pagan]
    insertados, rechazados = 0, {}
    for symbol in pagadores[:_TOPE_EVALUADOS]:
        motivo = _motivo_fuera_de_universo(symbol, sec)
        if motivo is not None:
            if motivo:
                rechazados[symbol] = motivo
            continue
        market.insert(upd=["account", "tipo"], val=[account, "Dividends"], symbol=symbol)
        existing[symbol] = "N"
        insertados += 1
    _registrar_excluidos(rechazados)

    # Phase 2: yfinance — todos los símbolos activos, paralelo
    active_symbols = [s for s, cat in existing.items() if cat not in ("X",)]
    data_ok = 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        futures = {ex.submit(_fetch_symbol_data, sym): sym for sym in active_symbols}
        for future in futures:
            symbol, campos, valores = future.result()
            if campos:
                market.update(upd=campos, val=valores, symbol=symbol)
                data_ok += 1

    sector_ok = market.sync_market_to_inversion(account)

    return {
        "descargados": len(rows),
        "candidatos": len(candidatos),
        "pagadores": len(pagadores),
        "insertados": insertados,
        "rechazados": len(rechazados),
        "actualizados": data_ok,
        "sector_sync": sector_ok,
    }


def cleanup_market(account):
    """
    Valida y completa todos los símbolos de la tabla market contra Yahoo Finance. Nada en cartera (encartera='Y')
    se elimina.
    - Actualiza campos de quote (precio, mercado) para símbolos devueltos por Yahoo.
    - Elimina deslistados: fuera de una descarga COMPLETA de NASDAQ y sin cotización vigente en Yahoo (no devuelto,
      sin precio o sin operar hace más de 7 días). NASDAQ solo no alcanza: CFR cotiza y no figura.
      Antes de borrar lo confirma la historia de precios: el quote omite símbolos que operan (MERC, 2026-12-01).
    - Elimina lo que _motivo_fuera_de_universo rechaza (preferentes, OTC, ETF, fondos cerrados, no maduros) y lo
      anota para que sync_market no lo reinserte por _EXCLUIDOS_DIAS.
    - Cada borrado deja su fila en market_salidas, con el motivo y el último precio; si no se puede registrar, no borra.
    - Devuelve el detalle por símbolo (deslistados, conservados, fuera_detalle), que el agente escribe en agentes.log.
    - Completa campos vacíos (country, shortName) con datos de Yahoo Fundamentals.
    - Batches que fallan (429 u otro error) se omiten sin eliminar nada; si no contesta ninguno, no sigue.
    Yahoo se consulta por la sesión de yfinance (YfData), que resuelve cookie y crumb. Hasta el 2026-12-01 pedía el
    crumb por su cuenta, Yahoo le contestaba 429 y la limpieza abortaba sin evaluar nada.
    """
    _FUND_URL = "https://query2.finance.yahoo.com/v10/finance/quoteSummary/{}"
    _FUND_MODULES = "summaryDetail,defaultKeyStatistics,financialData,assetProfile"

    def _chunks(lst, n):
        for i in range(0, len(lst), n):
            yield lst[i : i + n]

    def _operan_en_historia(symbols, control):
        """Los que tienen precio en los últimos 7 días según la historia de Yahoo. None si la historia no responde,
        y eso lo dice el control: un símbolo que el quote acaba de dar por vigente."""
        if not control:
            return None
        try:
            df = yf.download(
                " ".join(symbols + [control]), period="1mo", threads=False, progress=False, auto_adjust=True
            )
            cierres = df["Close"]
        except Exception as e:
            _logger.warning(f"cleanup_market: historia de precios no disponible ({e})")
            return None
        desde = (datetime.now() - timedelta(days=7)).date()
        operan = set()
        for sym in cierres.columns:
            serie = cierres[sym].dropna()
            if not serie.empty and serie.index[-1].date() >= desde:
                operan.add(sym)
        return operan if control in operan else None

    def _map_quote(s):
        campos = [
            "shortName",
            "lastPrice",
            "previousClose",
            "open",
            "volume",
            "marketCap",
            "currency",
            "averageVolume",
            "fiftyTwoWeekHigh",
            "fiftyTwoWeekLow",
            "fiftyDayAverage",
            "twoHundredDayAverage",
            "trailingPE",
            "forwardPE",
            "trailingEps",
            "beta",
        ]
        valores = [
            str(s.get("shortName") or "")[:60],
            _safe_float(s.get("regularMarketPrice")),
            _safe_float(s.get("regularMarketPreviousClose")),
            _safe_float(s.get("regularMarketOpen")),
            _safe_float(s.get("regularMarketVolume")),
            _safe_float(s.get("marketCap")),
            str(s.get("currency") or "")[:6],
            _safe_float(s.get("averageDailyVolume3Month")),
            _safe_float(s.get("fiftyTwoWeekHigh")),
            _safe_float(s.get("fiftyTwoWeekLow")),
            _safe_float(s.get("fiftyDayAverage")),
            _safe_float(s.get("twoHundredDayAverage")),
            _safe_float(s.get("trailingPE")),
            _safe_float(s.get("forwardPE")),
            _safe_float(s.get("epsTrailingTwelveMonths")),
            _safe_float(s.get("beta")),
        ]
        return campos, valores

    def _fetch_fundamentals(symbol):
        time.sleep(0.5)
        try:
            resp = _yahoo.get(_FUND_URL.format(symbol), params={"modules": _FUND_MODULES}, timeout=15)
            resp.raise_for_status()
            data = resp.json().get("quoteSummary", {}).get("result", [{}])[0]
            sd = data.get("summaryDetail", {})
            ks = data.get("defaultKeyStatistics", {})
            fd = data.get("financialData", {})
            ap = data.get("assetProfile", {})
            campos = [
                "sector",
                "industry",
                "country",
                "dividendRate",
                "dividendYield",
                "exDividendDate",
                "payoutRatio",
                "fiveYearAvgDividendYield",
                "trailingAnnualDividendRate",
                "trailingAnnualDividendYield",
                "pegRatio",
                "priceToBook",
                "forwardEps",
                "trailingPegRatio",
                "lastFiscalYearEnd",
                "firstTradeDateEpochUtc",
                "targetHighPrice",
                "targetLowPrice",
                "targetMeanPrice",
                "returnOnAssets",
                "returnOnEquity",
                "earningsGrowth",
                "revenueGrowth",
                "freeCashflow",
                "grossMargins",
                "ebitdaMargins",
                "operatingMargins",
                "financialCurrency",
                "website",
                "analyst_rec",
                "analyst_mean",
                "analyst_count",
                "sharesOutstanding",
                "floatShares",
            ]
            valores = [
                str(ap.get("sector") or "")[:50],
                str(ap.get("industry") or "")[:80],
                str(ap.get("country") or "")[:50],
                _safe_float(sd.get("dividendRate", {}).get("raw")),
                _safe_float(sd.get("dividendYield", {}).get("raw")),
                _safe_date(sd.get("exDividendDate", {}).get("raw")),
                _safe_float(sd.get("payoutRatio", {}).get("raw")),
                _safe_float(sd.get("fiveYearAvgDividendYield", {}).get("raw")),
                _safe_float(sd.get("trailingAnnualDividendRate", {}).get("raw")),
                _safe_float(sd.get("trailingAnnualDividendYield", {}).get("raw")),
                _safe_float(ks.get("pegRatio", {}).get("raw")),
                _safe_float(ks.get("priceToBook", {}).get("raw")),
                _safe_float(ks.get("forwardEps", {}).get("raw")),
                _safe_float(ks.get("trailingPegRatio", {}).get("raw")),
                _safe_date(ks.get("lastFiscalYearEnd", {}).get("raw")),
                _safe_date(ks.get("firstTradeDateEpochUtc", {}).get("raw")),
                _safe_float(fd.get("targetHighPrice", {}).get("raw")),
                _safe_float(fd.get("targetLowPrice", {}).get("raw")),
                _safe_float(fd.get("targetMeanPrice", {}).get("raw")),
                _safe_float(fd.get("returnOnAssets", {}).get("raw")),
                _safe_float(fd.get("returnOnEquity", {}).get("raw")),
                _safe_float(fd.get("earningsGrowth", {}).get("raw")),
                _safe_float(fd.get("revenueGrowth", {}).get("raw")),
                _safe_float(fd.get("freeCashflow", {}).get("raw")),
                _safe_float(fd.get("grossMargins", {}).get("raw")),
                _safe_float(fd.get("ebitdaMargins", {}).get("raw")),
                _safe_float(fd.get("operatingMargins", {}).get("raw")),
                str(fd.get("financialCurrency") or "")[:6],
                str(ap.get("website") or "")[:200],
                str(fd.get("recommendationKey") or "")[:20] or None,
                _safe_float(fd.get("recommendationMean", {}).get("raw")),
                (
                    int(fd["numberOfAnalystOpinions"]["raw"])
                    if fd.get("numberOfAnalystOpinions", {}).get("raw")
                    else None
                ),
                (int(ks["sharesOutstanding"]["raw"]) if ks.get("sharesOutstanding", {}).get("raw") else None),
                (int(ks["floatShares"]["raw"]) if ks.get("floatShares", {}).get("raw") else None),
            ]
            return campos, valores
        except Exception:
            return [], []

    _yahoo = yf.data.YfData()
    market = MarketScreen()
    rows, ix = market.select(account=account, tipo="Dividends") or ([], [])
    existing = {}
    for row in rows or []:
        d = dict(zip(ix, row))
        existing[d["symbol"]] = {
            "categoriaActivo": d.get("categoriaActivo"),
            "encartera": d.get("encartera"),
        }
    all_symbols = list(existing.keys())

    nasdaq = None
    try:
        filas_nasdaq, total_nasdaq = _nasdaq_fetch()
        if total_nasdaq and len(filas_nasdaq) >= total_nasdaq:
            nasdaq = {(f.get("symbol") or "").strip() for f in filas_nasdaq}
    except Exception as e:
        _logger.warning(f"cleanup_market: NASDAQ no disponible ({e})")
    if nasdaq is None:
        _logger.warning("cleanup_market: descarga de NASDAQ incompleta — no se elimina ningún deslistado")

    # ── Phase 0: Eliminar preferreds/warrants/rights ya existentes ────────────
    preferreds_eliminados = 0
    preferreds_huerfanos = []  # preferreds sin lastPrice (huérfanos)

    for sym in list(all_symbols):
        if "-" in sym or "^" in sym:
            if existing[sym].get("encartera") != "Y":
                # Detectar huérfanos (sin lastPrice)
                rows, ix = market.select(account=account, symbol=sym)
                if rows:
                    d = dict(zip(ix, rows[0]))
                    if d.get("lastPrice") is None:
                        preferreds_huerfanos.append(sym)

                if market.delete(symbol=sym, account=account, motivo="preferente"):
                    existing.pop(sym)
                    all_symbols.remove(sym)
                    preferreds_eliminados += 1
                    _logger.warning(f"cleanup_market: preferred eliminado {sym}")

    # ── Phase 1: Quote — actualizar precios y detectar no encontrados ─────────
    not_found = []
    batches_ok = 0
    quote_ok = 0
    control = None
    operado_desde = time.time() - 7 * 86400

    for batch in _chunks(all_symbols, 250):
        time.sleep(1.0)
        try:
            resp = _yahoo.get(_QUOTE_URL, params={"symbols": ",".join(batch)}, timeout=15)
            if not resp.ok:
                _logger.warning(
                    f"cleanup_market batch skip HTTP {resp.status_code} — no se procesan {len(batch)} símbolos"
                )
                continue
            result = resp.json().get("quoteResponse", {}).get("result", [])
            returned = {s["symbol"] for s in result}
            batches_ok += 1
            # Actualizar todos los devueltos (incluye encartera sin dividendos)
            for s in result:
                sym = s.get("symbol", "").strip()
                if not sym:
                    continue
                operado = (s.get("regularMarketTime") or 0) >= operado_desde
                vigente = _safe_float(s.get("regularMarketPrice")) and operado
                if not vigente and existing.get(sym, {}).get("encartera") != "Y":
                    not_found.append(sym)
                    continue
                if vigente:
                    control = control or sym
                campos, valores = _map_quote(s)
                qt = (s.get("quoteType") or "").upper()
                if (qt in _ETF_TYPES or sym in _ETF_SYMBOLS) and existing.get(sym, {}).get("categoriaActivo") == "N":
                    campos = list(campos) + ["categoriaActivo"]
                    valores = list(valores) + ["X"]
                market.update(upd=campos, val=valores, symbol=sym)
                quote_ok += 1
            # Detectar no encontrados en este batch
            for sym in batch:
                if sym not in returned and existing.get(sym, {}).get("encartera") != "Y":
                    not_found.append(sym)
        except Exception as e:
            _logger.warning(f"cleanup_market batch skip ({e}) — no se procesan {len(batch)} símbolos")
            continue

    if all_symbols and not batches_ok:
        set_yf_rate_limited(600)  # el panel de APIs muestra Yahoo bloqueado
        _logger.error("cleanup_market: Yahoo no devolvió ningún lote — abortando")
        return {
            "total": len(all_symbols),
            "batches_ok": 0,
            "quote_actualizados": 0,
            "eliminados": 0,
            "renombrados": 0,
            "preferreds_eliminados": preferreds_eliminados,
            "preferreds_huerfanos": preferreds_huerfanos,
            "fuera_de_universo": {},
            "fund_completados": 0,
        }

    # ── Phase 2: Detectar renombres y eliminar no encontrados ────────────────
    # El quote omite símbolos que operan (MERC, 2026-12-01): la historia de precios confirma el deslistado
    candidatos = [s for s in not_found if nasdaq is not None and s not in nasdaq]
    operan = _operan_en_historia(candidatos, control) if candidatos else set()
    if operan is None:
        _logger.warning("cleanup_market: la historia de precios no responde — no se elimina ningún deslistado")
    deslistados = []
    conservados = []
    renombrados = 0
    for sym in not_found:
        new_sym = None
        try:
            time.sleep(0.3)
            r = _yahoo.get(_QUOTE_URL, params={"symbols": sym}, timeout=10)
            if r.ok:
                items = r.json().get("quoteResponse", {}).get("result", [])
                if items and items[0].get("symbol", "").upper() != sym.upper():
                    new_sym = items[0]["symbol"].strip()
        except Exception:
            pass
        if new_sym and new_sym not in existing:
            rows = market.rename_symbol(old_symbol=sym, new_symbol=new_sym, account=account)
            _logger.warning(f"cleanup_market: renombrado {sym} → {new_sym} {rows}")
            existing[new_sym] = existing.pop(sym)
            renombrados += 1
        elif sym in candidatos and operan is not None and sym in operan:
            conservados.append(sym)
            _logger.warning(f"cleanup_market: conservado {sym} — el quote no lo da vigente, pero operó esta semana")
        elif sym in candidatos and operan is not None:
            if market.delete(symbol=sym, account=account, motivo="deslistado"):
                existing.pop(sym, None)
                deslistados.append(sym)
                _logger.warning(f"cleanup_market: eliminado {sym} (deslistado)")

    # ── Phase 3: Universo — preferentes, OTC, ETF, fondos cerrados y no maduros, salvo cartera ───────
    # Los fondos X fuera de cartera también salen (BACKLOG 119); los pares C son de la cuenta Crypto
    sec = _sec_tickers()
    fuera = {}
    for sym, d in list(existing.items()):
        if d.get("encartera") == "Y" or d.get("categoriaActivo") == "C":
            continue
        motivo = _motivo_fuera_de_universo(sym, sec)
        if motivo and market.delete(symbol=sym, account=account, motivo=motivo):
            fuera[sym] = motivo
            _logger.warning(f"cleanup_market: eliminado {sym} ({motivo})")
    _registrar_excluidos(fuera)

    # ── Phase 4: Fundamentals — cualquier campo fundamental ausente ──────────────
    needs_fund = market.load_symbols_needing_fundamentals(account)
    fund_ok = 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        futures = {ex.submit(_fetch_fundamentals, sym): sym for sym in needs_fund}
        for future, symbol in futures.items():
            campos, valores = future.result()
            if campos:
                market.update(upd=campos, val=valores, symbol=symbol)
                fund_ok += 1

    return {
        "total": len(all_symbols),
        "batches_ok": batches_ok,
        "quote_actualizados": quote_ok,
        "eliminados": len(deslistados),
        "renombrados": renombrados,
        "preferreds_eliminados": preferreds_eliminados,
        "preferreds_huerfanos": preferreds_huerfanos,
        "fuera_de_universo": {m: list(fuera.values()).count(m) for m in set(fuera.values())},
        "fund_completados": fund_ok,
        # El detalle por símbolo llega a agentes.log en la línea del agente: el logger Screener está en ERROR
        "deslistados": deslistados,
        "conservados": conservados,
        "fuera_detalle": fuera,
    }


def _resolve_cusip_from_edgar(symbol, short_name):
    """
    Busca el CUSIP de un símbolo en EDGAR.
    Estrategia 1: lookup CIK por ticker en company_tickers.json.
    Estrategia 2: full-text search por nombre en efts.sec.gov (q=).
    Luego descarga submissions API → header SGM o primeros 64KB del doc principal.
    Retorna el CUSIP (str 9 chars) o None si no lo encuentra.
    """
    _HEADERS = {"User-Agent": "AppOO research@appoo.com"}
    _CUSIP_RE = re.compile(r"CUSIP[^0-9A-Z]{0,15}([0-9A-Z]{9})", re.I)

    # 1. Resolver CIK
    cik = None
    try:
        r = requests.get("https://www.sec.gov/files/company_tickers.json", headers=_HEADERS, timeout=15)
        for entry in r.json().values():
            if entry.get("ticker", "").upper() == symbol.upper():
                cik = int(entry["cik_str"])
                break
    except Exception as e:
        _logger.warning(f"_resolve_cusip_from_edgar({symbol}): company_tickers: {e}")

    if not cik and short_name:
        try:
            r = requests.get(
                "https://efts.sec.gov/LATEST/search-index",
                params={
                    "q": f'"{short_name}"',
                    "forms": "10-K,20-F,40-F",
                    "dateRange": "custom",
                    "startdt": "2022-01-01",
                },
                headers=_HEADERS,
                timeout=15,
            )
            hits = r.json().get("hits", {}).get("hits", [])
            for hit in hits[:3]:
                ciks = hit.get("_source", {}).get("ciks", [])
                if ciks:
                    cik = int(ciks[0])
                    break
        except Exception as e:
            _logger.warning(f"_resolve_cusip_from_edgar({symbol}): efts search: {e}")

    if not cik:
        return None

    # 2. Obtener filings via submissions API
    try:
        r = requests.get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", headers=_HEADERS, timeout=15)
        subs = r.json()
        recent = subs.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        accns = recent.get("accessionNumber", [])
        docs = recent.get("primaryDocument", [])

        for form, accn, doc in zip(forms, accns, docs):
            if form not in ("10-K", "20-F", "40-F"):
                continue
            acc_clean = accn.replace("-", "")

            hdr_url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc_clean}/{accn}.hdr.sgml"
            r2 = requests.get(hdr_url, headers=_HEADERS, timeout=10)
            if r2.ok:
                m = _CUSIP_RE.search(r2.text)
                if m:
                    return m.group(1).upper()

            doc_url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc_clean}/{doc}"
            r3 = requests.get(doc_url, headers=_HEADERS, stream=True, timeout=20)
            if r3.ok:
                raw = b""
                for chunk in r3.iter_content(8192):
                    raw += chunk
                    if len(raw) >= 65536:
                        break
                r3.close()
                m = _CUSIP_RE.search(raw.decode("utf-8", errors="ignore"))
                if m:
                    return m.group(1).upper()

            time.sleep(0.4)
            break  # solo el filing más reciente

    except Exception as e:
        _logger.warning(f"_resolve_cusip_from_edgar({symbol}): submissions: {e}")

    return None


def audit_portfolio(account):
    """
    Audita activos en cartera (encartera='Y') contra Yahoo Finance y EDGAR.
    - Delistado (sin datos Yahoo): delisted=1 en booktrading + delete en market.
    - Nombre cambió: actualiza shortName en market.
    - Sin precio (datos parciales): solo log, sin acción.
    - CUSIP faltante: resuelve via EDGAR 13F y actualiza market.
    Retorna dict con contadores.
    """
    market = MarketScreen()
    cartera = market.load_cartera_symbols(account)

    delistados = 0
    nombres_upd = 0
    sin_precio = 0
    cusips_upd = 0
    etfs_upd = 0
    errores = 0

    for row in cartera:
        sym = row["symbol"]
        nombre_db = row.get("shortName") or ""

        try:
            info = yf.Ticker(convierte_ticket_crypto(sym)).info
            qt = (info.get("quoteType") or "").upper()
            nombre_yf = (info.get("shortName") or info.get("longName") or "").strip()
            precio_yf = info.get("regularMarketPrice") or info.get("previousClose")

            # ETF/fondo → eliminar de market (posición vive en inversion/booktrading)
            # PHYS y similares: Yahoo devuelve quoteType='EQUITY' → override por simbolo
            if qt in _ETF_TYPES or sym in _ETF_SYMBOLS:
                market.delete(sym, account)
                etfs_upd += 1
                _logger.warning(f"audit_portfolio: ETF/trust eliminado {sym} qt={qt} nombre={nombre_yf!r}")
                continue

            if not qt or qt == "NONE":
                # Sin datos Yahoo → delistado: eliminar de market + marcar booktrading
                market.mark_booktrading_delisted(sym, account)
                market.delete(sym, account, motivo="deslistado")
                delistados += 1
                _logger.warning(f"audit_portfolio: delistado {sym} — eliminado market + booktrading marcado")

            elif not precio_yf:
                sin_precio += 1
                _logger.warning(f"audit_portfolio: sin precio {sym}  qt={qt}")

            elif nombre_yf and nombre_db and nombre_yf[:25] != nombre_db[:25]:
                market.update(upd=["shortName"], val=[nombre_yf], symbol=sym, account=account)
                nombres_upd += 1
                _logger.warning(f"audit_portfolio: nombre actualizado {sym}  '{nombre_db}' → '{nombre_yf}'")

            # CUSIP faltante → resolver via EDGAR
            if not row.get("cusip"):
                cusip = _resolve_cusip_from_edgar(sym, nombre_yf or nombre_db)
                if cusip:
                    Fondos13F().update_market_cusip(sym, account, cusip)
                    cusips_upd += 1
                    _logger.warning(f"audit_portfolio: cusip resuelto {sym} → {cusip}")

        except Exception as e:
            errores += 1
            _logger.error(f"audit_portfolio({sym}): {e}")

        time.sleep(1.5)

    return {
        "total": len(cartera),
        "delistados": delistados,
        "nombres_upd": nombres_upd,
        "cusips_upd": cusips_upd,
        "etfs_upd": etfs_upd,
        "sin_precio": sin_precio,
        "errores": errores,
    }


def _load_csv_signals():
    def _read(filename):
        try:
            path = define_FileCache(name=f"{filename}.CSV")
            df = pd.read_csv(path, header=0, sep=",", encoding="utf-8", index_col=False)
            df.columns = df.columns.str.strip()
            return set(df["Symbol"].dropna().str.strip().tolist()) if "Symbol" in df.columns else set()
        except (EmptyDataError, FileNotFoundError):
            return set()
        except Exception:
            return set()

    return _read("csv_datosIA_buy"), _read("csv_datosIA_sell")


def contexto_consenso(account, cartera):
    """Lo que los votos miden contra toda la cartera, leido una vez por pasada (no por simbolo).

    El voto Val compara contra el universo de valoracion, no contra la cartera: `valoracion` lee las filas por simbolo
    y las medianas de sus pares. El tipo de cambio del balance es el de la ultima foto semanal; no se baja aca, que
    corre cada 5 min (Doc/plan-valoracion.md § 6)."""
    p33_net, p67_net = _build_net_percentiles(cartera)
    p33_flujo, p67_flujo = _build_flujo_percentiles(cartera)
    syms_buy, syms_sell = _load_csv_signals()
    universo = MarketScreen().load_universo_valoracion(account)
    return {
        "p33_net": p33_net,
        "p67_net": p67_net,
        "p33_flujo": p33_flujo,
        "p67_flujo": p67_flujo,
        "syms_buy": syms_buy,
        "syms_sell": syms_sell,
        "sentiment": load_sentiment(account),
        "analysis": load_analysis(account),
        "valoracion": {r["symbol"]: r for r in universo},
        "pares": pares_por_grupo(universo),
    }


def votos_consenso(row, ctx):
    """Los votos del Consenso Stock de un simbolo. Fuente unica: el Desglose, la ventana Señales y
    refresh_consenso_tags (lo que leen TV, Telegram y DashBot) votan con esta funcion. Antes eran tres
    copias y la persistida no tenia Sent: TV mostraba otra señal que el Screener."""
    sym = row["symbol"]
    fh_count = row.get("fh_count")
    return {
        "Net": voto_net_relativo(
            float(row.get("fh_buy_ratio") or 0.0),
            float(row.get("fh_sell_ratio") or 0.0),
            ctx["p33_net"],
            ctx["p67_net"],
            fh_count,
        ),
        "Opt": voto_options(row.get("fh_call_shares"), row.get("fh_put_shares")),
        "Flujo": voto_flujo(
            row.get("new_entrants"), row.get("full_exits"), fh_count, ctx["p33_flujo"], ctx["p67_flujo"]
        ),
        "Ana": voto_analistas(row.get("analyst_rec")),
        "Mod": 1 if sym in ctx["syms_buy"] else (-1 if sym in ctx["syms_sell"] else 0),
        "Val": voto_valuacion(ctx["valoracion"].get(sym), ctx["pares"]),
        "Cob": voto_cobertura(fh_count),
        "Sent": voto_tech_alignment(sym, ctx["sentiment"], ctx["analysis"]),
    }


def senal_votos(votos):
    """(etiqueta, suma, n) del Consenso. Mod se muestra pero no vota; un None se abstiene."""
    activos = [v for k, v in votos.items() if k != "Mod" and v is not None]
    return senal_consenso(activos, sum(activos))


def refresh_consenso_tags(account):
    """Recalcula consenso_tag y consenso_suma (votos de votos_consenso) para la cartera y la ex-cartera
    y los persiste en market. Llamado por Agente_ConsensoCache cada 5 min."""
    mkt = MarketScreen()
    cartera = mkt.load_cartera_inst(account)
    if not cartera:
        return {"actualizados": 0, "total": 0}

    # La ex-cartera es lo unico que un camino autonomo puede recomprar (plan-valoracion § 5b): necesita
    # Senal propia. Los percentiles se miden solo contra la cartera, para que no muevan la de las posiciones.
    ctx = contexto_consenso(account, cartera)
    filas = cartera + mkt.load_cartera_inst(account, encartera="N")
    actualizados = 0
    for row in filas:
        sym = row["symbol"]
        tag, suma, _ = senal_votos(votos_consenso(row, ctx))
        _suma_persist = None if tag == "— S/D" else int(suma)
        mkt.update(upd=["consenso_tag", "consenso_suma"], val=[tag, _suma_persist], symbol=sym, account=account)
        actualizados += 1

    return {"actualizados": actualizados, "total": len(filas)}


def sync_prices(account):
    """Actualiza lastPrice y volume en market + last_price en youtube_candidatos (2x/día).
    Una sola llamada batch yf.download para todos los símbolos — sin duplicar esfuerzo.
    Screener, Consenso y Candidatos quedan actualizados automáticamente."""
    market = MarketScreen()

    market_syms = set(market.load_symbols(account).keys())
    yt_syms = set(market.load_youtube_candidatos_symbols())
    all_syms = market_syms | yt_syms

    if not all_syms:
        return {"updated": 0, "errors": 0, "market": 0, "candidatos": 0}

    tickers_str = " ".join(s.replace("^", "-") for s in sorted(all_syms))
    try:
        df = yf.download(tickers_str, period="2d", threads=False, progress=False, auto_adjust=True)
    except Exception as e:
        _logger.error(f"sync_prices yf.download: {e}")
        return {"updated": 0, "errors": len(all_syms), "market": 0, "candidatos": 0}

    if df.empty:
        return {"updated": 0, "errors": 0, "market": 0, "candidatos": 0}

    prices = {}
    is_multi = isinstance(df.columns, pd.MultiIndex)
    for sym in all_syms:
        sym_yf = sym.replace("^", "-")
        try:
            if is_multi:
                close_series = df["Close"][sym_yf].dropna()
                vol_series = df["Volume"][sym_yf].dropna() if "Volume" in df.columns.get_level_values(0) else None
            else:
                close_series = df["Close"].dropna()
                vol_series = df["Volume"].dropna() if "Volume" in df.columns else None
            if close_series.empty:
                continue
            price = float(close_series.iloc[-1])
            vol = int(vol_series.iloc[-1]) if vol_series is not None and not vol_series.empty else None
            if price > 0:
                prices[sym] = {"price": price, "volume": vol}
        except (KeyError, IndexError):
            pass

    market_rows = [(sym, account, d["price"], d.get("volume")) for sym, d in prices.items() if sym in market_syms]
    yt_only = {sym: d["price"] for sym, d in prices.items() if sym in yt_syms and sym not in market_syms}

    updated_market = market.update_prices_batch(market_rows)
    updated_yt = market.update_youtube_prices(yt_only)

    errors = len(all_syms) - len(prices)
    return {
        "updated": len(prices),
        "errors": errors,
        "market": updated_market,
        "candidatos": updated_yt,
    }


def sync_dividend_status_screener(account: str, limit: int = 150) -> dict:
    """Actualiza categoriaActivo en market para símbolos ex-cartera del Screener (sin plot)."""
    market = MarketScreen()
    symbols = market.select_screener_ex_cartera(account, limit=limit)
    categorias_actuales = market.load_symbols(account)
    processed, errors = 0, 0

    for symbol in symbols:
        try:
            result = get_yfinance(ticket=symbol, vehiculo="Stock")
            if result is None:
                continue
            activo, datos = result
            trailing_annual = activo.get("trailingAnnualDividendRate") or 0
            qt = (activo.get("quoteType") or "").upper()

            if qt in _ETF_TYPES or symbol in _ETF_SYMBOLS:
                categoria, traza, meses_str = "X", None, ""
            elif not qt or "Dividends" not in datos or datos.empty:
                # La descarga vino vacia: no hay nada que actualizar.
                # Escribir 'N' aca degradaba 'I'/'S' y mandaba el activo al universo de GainsCapture.
                categoria, traza, meses_str = None, None, ""
            else:
                try:
                    # Si paga lo decide el historial, no el trailing de Yahoo: viene en 0 para empresas que pagan
                    # (BDX, ERIC). None = la valoracion no decide (traza corta, dividendo incoherente o historial
                    # vacio con dividendRate): se conserva la vigente
                    y_datos, val = valoracion_historial(activo, datos)
                    categoria = val["categoria"]
                    pagos = datos[datos["Dividends"] != 0]
                    anterior = pagos[pagos.index.year == pd.Timestamp.now().year - 1]
                    meses_str = ", ".join(anterior.index.strftime("%B"))
                    # La traza vacia se guarda cuando decide 'N': la foto semanal lee de market sin descargar
                    traza = y_datos.to_json(orient="split") if not y_datos.empty or categoria == "N" else None
                except Exception as inner_e:
                    _logger.warning(f"sync_dividend_status_screener dividend calc ({symbol}): {inner_e}")
                    categoria, traza, meses_str = None, None, ""

            # Sin categoria calculada se conserva la vigente; solo se asigna 'N' si no tiene ninguna
            if categoria is None and not categorias_actuales.get(symbol):
                categoria = "N"

            # categoria_update se sella igual aunque no haya dato: el simbolo ya fue intentado y
            # debe irse al final de la cola, si no los fallos repetidos bloquean la rotacion
            columnas = ["categoria_update", "trailingAnnualDividendRate", "dividendYield", "previousClose"]
            values = [
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                trailing_annual,
                activo.get("dividendYield") or 0,
                activo.get("previousClose") or 0,
            ]
            if categoria:
                columnas.append("categoriaActivo")
                values.append(categoria)
            if traza:
                columnas.append("trazaDividends")
                values.append(traza)
            if meses_str:
                columnas.append("monthDividendsPay")
                values.append(meses_str)
            market.update(upd=columnas, val=values, symbol=symbol, account=account)
            processed += 1
        except Exception as e:
            _logger.error(f"sync_dividend_status_screener({symbol}): {e}")
            errors += 1

    sincronizados = market.sync_market_to_inversion(account)

    return {"processed": processed, "errors": errors, "total": len(symbols), "sync_inversion": sincronizados}


def tipos_de_cambio(pares):
    """{(desde, hacia): tasa} con el último cierre de `{desde}{hacia}=X` en Yahoo, en una sola descarga. Un par que no
    baja queda fuera: quien lo consume lo lee como "sin tipo de cambio" y no compara, nunca como 1."""
    if not pares:
        return {}
    tickers = {f"{desde}{hacia}=X": (desde, hacia) for desde, hacia in pares}
    try:
        df = yf.download(" ".join(sorted(tickers)), period="5d", threads=False, progress=False, auto_adjust=True)
    except Exception as e:
        _logger.error(f"tipos_de_cambio yf.download: {e}")
        return {}
    if df.empty:
        return {}
    tasas = {}
    is_multi = isinstance(df.columns, pd.MultiIndex)
    for ticker, par in tickers.items():
        try:
            serie = (df["Close"][ticker] if is_multi else df["Close"]).dropna()
        except KeyError:
            continue
        if not serie.empty and float(serie.iloc[-1]) > 0:
            tasas[par] = float(serie.iloc[-1])
    return tasas


def sync_valoracion_semanal(account: str) -> dict:
    """Foto semanal de valoración en valoracion_historia: los 5 ejes, el voto y sus insumos crudos, de todo Stock.

    Sale de `market` (la traza de dividendos incluida). Lo único que se baja son los tipos de cambio del balance, en una
    descarga por corrida: sin ellos el FCF y la deuda de un emisor extranjero no se comparan contra marketCap. La Señal
    se copia de `market`: existe para encartera Y/N y queda NULL en el resto del universo (Doc/plan-valoracion.md § 5).
    También copia lo que `market` pisa en cada corrida y no se puede volver a bajar (13F con calls y puts, propiedad,
    analistas, márgenes y categoría; la lista es `_COLS_HISTORIA_EMPRESA`): esta foto es la única historia que queda.
    """
    market = MarketScreen()
    universo = market.load_universo_valoracion(account)
    monedas = monedas_de_balance(universo)
    fx = tipos_de_cambio(monedas)
    for row in universo:
        row["fx_balance"] = fx.get((row.get("financialCurrency"), row.get("currency")))
    pares = pares_por_grupo(universo)
    fecha = datetime.now().date()
    filas, errors = [], 0

    for row in universo:
        try:
            val = valoracion(row, pares)
            ejes = ejes_radar(row, val, pares)
            cobertura = val["cobertura"]
            filas.append(
                dict(
                    row,
                    **{f"eje_{eje}": nota for eje, nota in ejes.items()},
                    account=account,
                    fecha=fecha,
                    precio=row["lastPrice"],
                    val_metodo=val["metodo"],
                    val_desvio=val["desvio"],
                    val_voto=val["voto"],
                    val_media=val["media"],
                    # inf = ni la ganancia ni el flujo cubren el dividendo; la trampa queda en val_motivos
                    val_cobertura=cobertura if cobertura is not None and math.isfinite(cobertura) else None,
                    val_motivos=", ".join(val["motivos"]) or None,
                )
            )
        except Exception as e:
            _logger.error(f"sync_valoracion_semanal({row.get('symbol')}): {e}")
            errors += 1

    escritas = market.insert_valoracion_historia(filas)
    return {
        "enviadas": len(filas),
        "errors": errors,
        "total": len(universo),
        "fx": f"{len(fx)}/{len(monedas)}",
        "error_bd": bool(filas) and not escritas,
    }


if __name__ == "__main__":
    print("Iniciando cleanup_market ...")
    result = cleanup_market(account=BDsystem.get_sesion_by_vehiculo("Stock")["idcuenta"])
    print(f"  total símbolos      : {result['total']}")
    print(f"  batches exitosos    : {result['batches_ok']}")
    print(f"  quote actualizados  : {result['quote_actualizados']}")
    print(f"  eliminados          : {result['eliminados']}")
    print(f"  fund completados    : {result['fund_completados']}")
    print("cleanup_market completado.")
