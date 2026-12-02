from Modulos_python import (
    os,
    pd,
    joblib,
    json,
    logging,
    warnings,
    np,
    UndefinedMetricWarning,
    RandomForestClassifier,
    train_test_split,
    StratifiedKFold,
    cross_val_score,
    classification_report,
    f1_score,
    roc_auc_score,
)
from Modulos_Mysql import RepositorioOportunidadesBuySell, BDsystem, MarketScreen
from Modulos_Utilitarios import define_FileCache

# Parámetros por defecto del modelo
DEFAULT_PARAMS_SELL = {
    # Parámetros del RandomForest
    "n_estimators": 100,
    "max_depth": 10,
    "min_samples_split": 5,
    "random_state": 42,
    # Parámetros de entrenamiento
    "n_folds": 5,
    "test_size": 0.3,
    # Umbrales de predicción
    "umbral_sell": 0.65,  # Confianza mínima para recomendar venta
    "umbral_observacion": 0.35,  # Por debajo de este umbral se descarta
}

# Parámetros por defecto del modelo Buy
DEFAULT_PARAMS_BUY = {
    # Parámetros del RandomForest
    "n_estimators": 100,
    "max_depth": 10,
    "min_samples_split": 5,
    "random_state": 42,
    # Parámetros de entrenamiento
    "n_folds": 5,
    "test_size": 0.3,
    # Umbrales de predicción
    "umbral_buy": 0.65,  # Confianza mínima para recomendar compra
    "umbral_observacion": 0.35,  # Por debajo de este umbral se descarta
}


class _ModeloOportunidades:
    """Lo común a los modelos Buy y Sell: entrenamiento, persistencia y predicción sobre el CSV de oportunidades.

    Cada subclase declara los atributos de clase de abajo y `_features_externas(account)`, que devuelve
    `(features, columnas)` para `enriquecer_con_features`.
    """

    modelo_name = None
    DEFAULT_PARAMS = None
    TIPO = None  # Tipo de oportunidad en la BD y etiqueta positiva del modelo
    ETIQUETA_NEGATIVA = None
    CLAVE_UMBRAL = None
    SUBTIPO = None
    COL_HASH = None  # Columna del CSV que entra al hash_id como opción
    CAMPOS_DETALLE = {}  # Campos de json_detalle que pasan al dataset, con su valor si faltan
    SCALAR_FEATURES = ()  # Features que no dependen del timeframe
    COLS_OBLIGATORIAS = ()  # Una predicción con NaN en estas columnas se descarta

    def __init__(self):
        self.modelo = None
        self.metrics = None
        self.params = self.DEFAULT_PARAMS.copy()
        self.logger = logging.getLogger("ClassMoodeloIA")

        # Cargar parámetros desde BD si existen
        self._cargar_params_bd()

        # Accesos MySql
        self.ReOportunidades = RepositorioOportunidadesBuySell()

    def convertir_dataset_entrenamiento(self, datos):
        """
        Convierte lista de (rows, columns) desde RepositorioOportunidades a DataFrame usable para entrenamiento IA.
        """
        filas, columnas = datos  # descomprimir (registros, nombres de columnas)
        registros = []

        for fila in filas:
            row_dict = dict(zip(columnas, fila))

            # Elimina columnas innecesarias para el modelo
            keys_delete = ["id", "tipo", "subtipo", "origen", "timestamp", "fecha", "estado", "nota", "enviada"]
            for key in keys_delete:
                row_dict.pop(key, None)

            json_detalle = row_dict.get("json_detalle")
            if not json_detalle:
                continue

            try:
                detalle = json.loads(json_detalle)
                row_dict["datos_tecnicos"] = detalle.get("indicadores", {})
                for campo, defecto in self.CAMPOS_DETALLE.items():
                    row_dict[campo] = detalle.get(campo, defecto)

                registros.append(row_dict)

            except Exception as e:
                print(f"convertir_dataset_entrenamiento(): {e}")

        return pd.DataFrame(registros)

    def enriquecer_con_features(self, df, features: dict, columnas: tuple):
        """Agrega columnas al df a partir de {symbol: {columna: valor}}.
        Símbolos sin datos en features quedan en 0."""
        for col in columnas:
            df[col] = df["symbol"].map(lambda s, c=col: features.get(s, {}).get(c, 0.0))
        return df

    def aplanar_datos_tecnicos(self, df):
        """Extrae indicadores diarios, semanales y mensuales de la columna 'datos_tecnicos'"""
        try:
            registros = []
            timeframes = {"diaria": "_d", "semanal": "_w", "mensual": "_m"}
            timeMaxMin = {"diaria": "13_semanas", "semanal": "26_semanas", "mensual": "52_semanas"}

            for _, rows in df.iterrows():
                plano = {}
                fila = (
                    json.loads(rows["datos_tecnicos"])
                    if isinstance(rows["datos_tecnicos"], str)
                    else rows["datos_tecnicos"]
                )

                if not isinstance(fila, dict):
                    registros.append(plano)
                    continue

                for tf, sufijo in timeframes.items():
                    fuente = fila.get(tf, {})

                    plano[f"rsi{sufijo}"] = fuente.get("rsi")
                    plano[f"macd{sufijo}"] = fuente.get("macd")
                    plano[f"Close{sufijo}"] = fuente.get("precio_calculo")
                    plano[f"atr{sufijo}"] = fuente.get("atr")
                    plano[f"atr_pct{sufijo}"] = fuente.get("atr_pct")

                    # construye string para extraer Maximos y Minimos
                    smax = timeMaxMin[tf] + "_max"
                    smin = timeMaxMin[tf] + "_min"

                    # EMAs largos
                    emas_largos = fuente.get("ema(20,50,100,200)", {})
                    for k, v in emas_largos.items():
                        plano[f"{k}{sufijo}"] = v

                    # EMAs cortos
                    emas_cortos = fuente.get("ema(09,21,055,144)", {})
                    for k, v in emas_cortos.items():
                        plano[f"{k}{sufijo}"] = v

                    # Fibonacci
                    fibo = fuente.get("retroceso_fibonacci", {})
                    plano[f"fibo_longico{sufijo}"] = fibo.get("longico")

                    # Máximos y mínimos
                    plano[f"{smax}_{sufijo}"] = fuente.get(smax, 0)
                    plano[f"{smin}_{sufijo}"] = fuente.get(smin, 0)

                    # Rango porcentual: posición del precio dentro del rango max-min
                    vmax = plano.get(f"{smax}_{sufijo}", 0)
                    vmin = plano.get(f"{smin}_{sufijo}", 0)
                    close = plano.get(f"Close{sufijo}", 0)
                    rango = vmax - vmin
                    clave = {"diaria": "rango_13w_pct", "semanal": "rango_26w_pct", "mensual": "rango_52w_pct"}[tf]
                    plano[clave] = round((close - vmin) / rango, 4) if rango > 0 else None

                registros.append(plano)

            df_tecnico = pd.DataFrame(registros)
            return pd.concat([df.drop(columns=["datos_tecnicos"]), df_tecnico], axis=1)
        except Exception as e:
            print(f"aplanar_datos_tecnicos(): Error: {e}")
            return None

    def cargar_datos(self, df, usar_timeframes=["d"], umbral_columnas=0.5):
        """
        Prepara los datos de entrenamiento.
        usar_timeframes: lista con sufijos ['d', 'w', 'm'] para incluir diaria, semanal, mensual
                         Por defecto solo usa diaria ['d'] ya que es el más común
        """
        # Todas las features disponibles por timeframe
        base_features = [
            "rsi",
            "macd",
            "Close",
            "atr",
            "atr_pct",
            "EMA020",
            "EMA050",
            "EMA100",
            "EMA200",
            "EMA009",
            "EMA021",
            "EMA055",
            "EMA144",
            "fibo_longico",
        ]
        other_features = [
            "13_semanas_max_d",
            "13_semanas_min_d",
            "26_semanas_max_w",
            "26_semanas_min_w",
            "52_semanas_max_m",
            "52_semanas_min_m",
            "rango_13w_pct",
            "rango_26w_pct",
            "rango_52w_pct",
        ]

        # 1. Generar lista de columnas técnicas como antes (basado en usar_timeframes)
        columnas = [f"{col}_{suf}" for suf in usar_timeframes for col in base_features]

        # 2. Agregar features escalares (no dependen de timeframe)
        columnas.extend(self.SCALAR_FEATURES)

        # 3. contactena otras caracteriscas (solo las que coincidan con timeframes)
        for feat in other_features:
            if any(f"_{tf}" in feat for tf in usar_timeframes):
                columnas.append(feat)

        # 3. Verificamos cuáles existen en el DataFrame
        columnas = [c for c in columnas if c in df.columns]

        if not columnas:
            print(f"cargar_datos(): No se encontraron columnas válidas. Columnas en df: {list(df.columns)}")
            raise ValueError("No hay columnas válidas para entrenar el modelo")

        # 4. Eliminar columnas con demasiados NaN
        min_validos = int(len(df) * umbral_columnas)
        df = df.dropna(thresh=min_validos, axis=1)

        # 5. Ahora eliminar filas que tengan NaN en las columnas restantes importantes
        columnas_validas = [col for col in columnas if col in df.columns]

        if not columnas_validas:
            print("cargar_datos(): Todas las columnas fueron eliminadas por NaN")
            raise ValueError("No hay columnas válidas después de filtrar NaN")

        df = df.dropna(subset=columnas_validas + ["recomendado"])

        # 6. Solo los que han sido aprobados o rechazados
        df = df[df["recomendado"].isin([1, -1])]

        if df.empty:
            print("cargar_datos(): No quedan filas después del filtrado")
            raise ValueError("No hay datos para entrenar después del filtrado")

        # 7. Etiqueta binaria
        df["etiqueta"] = df["recomendado"].apply(lambda x: self.TIPO if x == 1 else self.ETIQUETA_NEGATIVA)

        return df[columnas_validas], df["etiqueta"]

    def entrenar_modelo(self, df):
        """
        Entrena el modelo usando validación cruzada estratificada.
        Los parámetros se cargan desde self.params (BD o defaults).
        """
        try:
            X, y = self.cargar_datos(df)
            warnings.filterwarnings("ignore", category=UndefinedMetricWarning)

            # Parámetros desde configuración
            n_folds = self.params.get("n_folds", 5)
            n_estimators = self.params.get("n_estimators", 100)
            max_depth = self.params.get("max_depth", 10)
            min_samples_split = self.params.get("min_samples_split", 5)
            random_state = self.params.get("random_state", 42)
            test_size = self.params.get("test_size", 0.3)

            # Validación cruzada estratificada con balanceo de clases
            cv = StratifiedKFold(n_splits=n_folds, shuffle=True, random_state=random_state)
            modelo = RandomForestClassifier(
                n_estimators=n_estimators,
                max_depth=max_depth,
                min_samples_split=min_samples_split,
                class_weight="balanced",
                random_state=random_state,
            )

            # Calcular métricas con cross-validation
            cv_accuracy = cross_val_score(modelo, X, y, cv=cv, scoring="accuracy")
            cv_f1 = cross_val_score(modelo, X, y, cv=cv, scoring="f1_weighted")
            cv_precision = cross_val_score(modelo, X, y, cv=cv, scoring="precision_weighted")
            cv_recall = cross_val_score(modelo, X, y, cv=cv, scoring="recall_weighted")
            cv_roc_auc = cross_val_score(modelo, X, y, cv=cv, scoring="roc_auc")

            # Entrenar modelo final con todos los datos
            X_train, X_test, y_train, y_test = train_test_split(
                X, y, test_size=test_size, stratify=y, random_state=random_state
            )
            modelo.fit(X_train, y_train)

            self.modelo = modelo
            self.feature_names = X.columns.tolist()

            # Calcular balance de clases
            class_counts = y.value_counts()
            n_aprobadas = class_counts.get(self.TIPO, 0)
            n_rechazadas = class_counts.get(self.ETIQUETA_NEGATIVA, 0)
            balance_ratio = (
                min(n_aprobadas, n_rechazadas) / max(n_aprobadas, n_rechazadas)
                if max(n_aprobadas, n_rechazadas) > 0
                else 0
            )

            # Guardar métricas de validación cruzada y parámetros usados
            self.metrics = {
                "precision": np.mean(cv_precision),
                "precision_std": np.std(cv_precision),
                "recall": np.mean(cv_recall),
                "recall_std": np.std(cv_recall),
                "f1_score": np.mean(cv_f1),
                "f1_std": np.std(cv_f1),
                "accuracy": np.mean(cv_accuracy),
                "accuracy_std": np.std(cv_accuracy),
                "roc_auc": np.mean(cv_roc_auc),
                "roc_auc_std": np.std(cv_roc_auc),
                "n_folds": n_folds,
                "n_samples": len(X),
                "n_aprobadas": int(n_aprobadas),
                "n_rechazadas": int(n_rechazadas),
                "balance_ratio": float(balance_ratio),
                # Parámetros del modelo usados
                "params": {
                    "n_estimators": n_estimators,
                    "max_depth": max_depth,
                    "min_samples_split": min_samples_split,
                    "test_size": test_size,
                },
            }

            # Calcular métricas adicionales en test set
            self.metricas_de_clases(X, y, y_test, X_test)

        except Exception as e:
            print(f"entrenar_modelo(): {e}")

    def metricas_de_clases(self, X, y, y_test, X_test):
        """Agrega métricas del test set al diccionario de métricas existente"""
        # Predicciones finales
        y_pred = self.modelo.predict(X_test)

        # Calcular métricas del test set
        report = classification_report(y_test, y_pred, output_dict=True)
        f1_macro = f1_score(y_test, y_pred, average="macro")
        # La columna 1 es la correcta aquí: roc_auc_score toma como positiva la clase mayor (classes_[1])
        y_proba = self.modelo.predict_proba(X_test)[:, 1]
        roc_auc = roc_auc_score(y_test, y_proba)

        # Agregar métricas del test set (complementan las de CV)
        if self.metrics is None:
            self.metrics = {}
        self.metrics["test_precision"] = report.get("weighted avg", {}).get("precision", 0)
        self.metrics["test_recall"] = report.get("weighted avg", {}).get("recall", 0)
        self.metrics["test_f1"] = report.get("weighted avg", {}).get("f1-score", 0)
        self.metrics["test_accuracy"] = report.get("accuracy", 0)
        self.metrics["f1_macro"] = f1_macro
        self.metrics["test_roc_auc"] = roc_auc

        # Feature importance (top 10)
        self.calcular_feature_importance()

    def calcular_feature_importance(self):
        """Calcula y guarda la importancia de las features del modelo"""
        if self.modelo is None or not hasattr(self.modelo, "feature_importances_"):
            return

        importances = self.modelo.feature_importances_
        feature_names = self.modelo.feature_names_in_

        # Ordenar por importancia descendente
        indices = np.argsort(importances)[::-1]

        # Guardar top 10 features más importantes
        top_features = []
        for i in range(min(10, len(indices))):
            idx = indices[i]
            top_features.append({"feature": feature_names[idx], "importance": float(importances[idx])})

        if self.metrics is None:
            self.metrics = {}
        self.metrics["feature_importance"] = top_features

    def predecir_modelo(self, df):
        """
        Realiza predicciones sobre nuevos datos.
        Clasifica según umbrales:
        - confianza >= umbral del tipo (CLAVE_UMBRAL): recomendar
        - confianza >= umbral_observacion: observación
        - confianza < umbral_observacion: descartar
        """

        def clasificar(conf, umbral, umbral_obs):
            if conf >= umbral:
                return self.TIPO
            elif conf >= umbral_obs:
                return "observacion"
            return "descartar"

        try:
            if self.modelo is None:
                print("predecir_modelo(): Modelo no entrenado o cargado.")
                return None

            ausentes = [col for col in self.modelo.feature_names_in_ if col not in df.columns]
            for col in ausentes:
                df[col] = 0.0
            if ausentes:
                self.logger.debug(
                    f"predecir_modelo({self.modelo_name}): features ausentes rellenadas con 0.0 -> {ausentes}"
                )

            X_nuevo = df[self.modelo.feature_names_in_].copy()
            X_nuevo = X_nuevo.fillna(0)

            predicciones = self.modelo.predict(X_nuevo)
            probabilidades = self.modelo.predict_proba(X_nuevo)

            df_resultado = df.copy()
            df_resultado["prediccion"] = predicciones
            # La probabilidad de TIPO: classes_ va en orden alfabético y en Buy ('buy', 'wait') la columna 1 es wait
            df_resultado["confianza"] = probabilidades[:, list(self.modelo.classes_).index(self.TIPO)]

            # Umbrales desde parámetros
            umbral = self.params.get(self.CLAVE_UMBRAL, 0.65)
            umbral_obs = self.params.get("umbral_observacion", 0.35)

            df_resultado["clasificacion"] = df_resultado["confianza"].apply(
                lambda c: clasificar(c, umbral, umbral_obs)
            )

            if self.COLS_OBLIGATORIAS:
                df_resultado = df_resultado.dropna(subset=list(self.COLS_OBLIGATORIAS))

            return df_resultado
        except Exception as e:
            print(f"predecir_modelo(): {e}")
            return None

    def predecir_oportunidades(self, df_csv, account, columnas_map):
        """Camino unico de prediccion sobre el CSV de oportunidades.

        hash_id -> rename -> aplanar -> features externas -> modelo -> merge por hash_id.
        Lo usan el agente y el panel: cualquier atajo vuelve a separar los dos numeros.
        Devuelve df_csv con las columnas confianza y clasificacion, o None.
        """
        try:
            if self.modelo is None:
                return None

            df = df_csv.copy()
            df["hash_id"] = df.apply(
                lambda row: self.ReOportunidades.generar_hash_id(
                    row.get("account"),
                    row.get("Symbol"),
                    row.get(self.COL_HASH),
                    row.get("Fecha"),
                    self.TIPO,
                    self.SUBTIPO,
                    row.get("Recomendado"),
                ),
                axis=1,
            )

            df_plano = self.aplanar_datos_tecnicos(df.rename(columns=columnas_map))
            if df_plano is None or df_plano.empty:
                self.logger.warning("predecir_oportunidades(): df aplanado vacio")
                return None

            features, columnas = self._features_externas(account)
            df_plano = self.enriquecer_con_features(df_plano, features, columnas)

            resultado = self.predecir_modelo(df_plano)
            if resultado is None or resultado.empty:
                self.logger.warning("predecir_oportunidades(): resultado prediccion vacio")
                return None

            return df.merge(resultado[["hash_id", "confianza", "clasificacion"]], on="hash_id", how="inner")
        except Exception as e:
            self.logger.error(f"predecir_oportunidades(): {e}")
            return None

    def save_modelo(self, file="modelo_ia"):
        """Guarda el modelo y sus métricas usando define_FileCache"""
        path_modelo = define_FileCache(f"{file}.pkl")
        path_metrics = define_FileCache(f"{file}_metrics.pkl")
        joblib.dump(self.modelo, path_modelo)
        if self.metrics:
            joblib.dump(self.metrics, path_metrics)

    def load_modelo(self, file="modelo_ia"):
        """Carga el modelo y métricas; solo recarga si el archivo cambió (cache mtime)."""
        path_modelo = define_FileCache(f"{file}.pkl")
        path_metrics = define_FileCache(f"{file}_metrics.pkl")
        try:
            mtime = os.path.getmtime(path_modelo)
        except OSError:
            self.modelo = None
            self.metrics = None
            return
        if getattr(self, "_modelo_mtime", None) == mtime:
            return
        self._modelo_mtime = mtime
        try:
            self.modelo = joblib.load(path_modelo)
        except FileNotFoundError:
            self.modelo = None
        try:
            self.metrics = joblib.load(path_metrics)
        except FileNotFoundError:
            self.metrics = None

    def _cargar_params_bd(self):
        """Carga parámetros del modelo desde tabla modelos_ia."""
        try:
            modelo_data = BDsystem.get_modelo_ia(self.modelo_name)
            if modelo_data and modelo_data.get("paramts"):
                params_bd = json.loads(modelo_data["paramts"].decode("utf-8"))
                # Actualizar solo los parámetros que existan en BD
                for key, value in params_bd.items():
                    if key in self.params:
                        self.params[key] = value
        except Exception as e:
            print(f"_cargar_params_bd(): Usando parámetros por defecto. Error: {e}")


class ModeloOportunidadesSell(_ModeloOportunidades):
    modelo_name = "modelo_sellv01"
    DEFAULT_PARAMS = DEFAULT_PARAMS_SELL
    TIPO = "sell"
    ETIQUETA_NEGATIVA = "hold"
    CLAVE_UMBRAL = "umbral_sell"
    SUBTIPO = "gain"
    COL_HASH = "Opcion"
    CAMPOS_DETALLE = {"profit": None, "roi": None}
    COLS_SENTIMIENTO = ("sentiment_score", "sentiment_3d_avg", "sentiment_7d_avg", "sentiment_patron")
    # ROI como feature importante para decisiones de venta
    SCALAR_FEATURES = ("roi",) + COLS_SENTIMIENTO
    COLS_OBLIGATORIAS = ("roi",)

    # Ordena tareas para el entrenamiento del modelo de Sell
    def run_entraminetoSell(self):
        datos = self.ReOportunidades.obtener_por_tipo(tipo="sell")
        if datos[0]:
            df = self.convertir_dataset_entrenamiento(datos)
            df = self.aplanar_datos_tecnicos(df)
            self.entrenar_modelo(df)
            self.save_modelo(file=self.modelo_name)

    def _features_externas(self, account):
        return MarketScreen().load_sentiment_features(account), self.COLS_SENTIMIENTO


class ModeloOportunidadesBuy(_ModeloOportunidades):
    """
    Modelo IA para detectar oportunidades de compra.
    Enfocado en identificar activos con precio deprimido usando RSI, EMAs y otros indicadores.
    """

    modelo_name = "modelo_buyv01"
    DEFAULT_PARAMS = DEFAULT_PARAMS_BUY
    TIPO = "buy"
    ETIQUETA_NEGATIVA = "wait"
    CLAVE_UMBRAL = "umbral_buy"
    SUBTIPO = "rebalanceo"
    COL_HASH = "vehiculo"
    CAMPOS_DETALLE = {"ganancia_precio": 0, "ganancia_inversion": 0, "dividend_yield": 0, "score": 0}
    COLS_CONSENSO = ("consenso_suma", "inst_score", "fh_buy_ratio")
    # Features específicas para Buy (precio deprimido)
    SCALAR_FEATURES = ("ganancia_precio", "ganancia_inversion", "dividend_yield", "score") + COLS_CONSENSO

    def run_entrenamientoBuy(self):
        """Ejecuta el entrenamiento del modelo Buy."""
        datos = self.ReOportunidades.obtener_por_tipo(tipo="buy")
        if datos[0]:
            df = self.convertir_dataset_entrenamiento(datos)
            df = self.aplanar_datos_tecnicos(df)
            self.entrenar_modelo(df)
            self.save_modelo(file=self.modelo_name)

    def _features_externas(self, account):
        return MarketScreen().load_consenso_features(account), self.COLS_CONSENSO


if __name__ == "__main__":
    AiSell = ModeloOportunidadesSell()
    AiSell.run_entraminetoSell()
