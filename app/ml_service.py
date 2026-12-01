"""Integración de artefactos reales de Los Linos.

Solo cargar archivos joblib locales y de procedencia confiable. joblib ejecuta
pickle durante la deserialización. Requiere scikit-learn==1.6.1 del entrenamiento.
No reentrena, no simula resultados ni aplica SMOTE durante la inferencia.
"""
from __future__ import annotations

import importlib.metadata as metadata
from pathlib import Path
from threading import Lock
from time import perf_counter

MODEL_VERSION = "Ensemble_Stacking_v1.1_HE2_corregida"
MODEL_DB_VERSION = "Stacking_v1.1_HE2"
EXPECTED_KEYS = {"version_modelo", "preprocesador", "nombres_columnas", "modelo_stacking", "fondo_shap", "umbrales"}
REQUIRED_SKLEARN = "1.6.1"
EXPECTED_RAW = [
    "antiguedad_meses", "linea_credito_max_soles", "cantidad_panes_ciclo",
    "monto_credito_soles", "saldo_pendiente_previo_soles", "dias_atraso_previos",
    "ratio_linea_utilizada", "pagos_incompletos_ult3m", "tarifa_unitaria_soles",
    "es_temporada_escolar", "es_fin_semana_o_feriado", "estacion_anio",
    "segmento_b2b", "vuelta_reparto", "modalidad_cobro",
]
DISPLAY_NAMES = {
    "antiguedad_meses": "Antigüedad del cliente (meses)",
    "linea_credito_max_soles": "Línea de crédito (S/)",
    "cantidad_panes_ciclo": "Cantidad de panes del pedido",
    "monto_credito_soles": "Monto del pedido (S/)",
    "saldo_pendiente_previo_soles": "Saldo pendiente previo (S/)",
    "dias_atraso_previos": "Días de atraso previos",
    "ratio_linea_utilizada": "Proporción de línea utilizada",
    "pagos_incompletos_ult3m": "Pagos incompletos últimos 3 meses",
    "tarifa_unitaria_soles": "Tarifa por pan (S/)",
    "es_temporada_escolar": "Temporada escolar",
    "es_fin_semana_o_feriado": "Fin de semana o feriado",
    "estacion_anio_Otono": "Estación: otoño",
    "estacion_anio_Primavera": "Estación: primavera",
    "estacion_anio_Verano": "Estación: verano",
    "segmento_b2b_Colegio": "Segmento: colegio",
    "segmento_b2b_Fabrica": "Segmento: fábrica",
    "segmento_b2b_Jugueria": "Segmento: juguería",
    "vuelta_reparto_2da_Vuelta": "Segunda vuelta de reparto",
    "vuelta_reparto_3ra_Vuelta": "Tercera vuelta de reparto",
    "vuelta_reparto_Turno_Colegios": "Turno colegios",
    "modalidad_cobro_Diario_Yape": "Cobro diario por Yape",
    "modalidad_cobro_Mensual_Boleta": "Cobro mensual por boleta",
    "modalidad_cobro_Semanal_Sabado_Yape": "Cobro semanal por Yape",
}

# Las 15 variables originales producen 23 columnas tras codificación categórica.
# El factor SHAP corresponde a la COLUMNA TRANSFORMADA (no a un efecto causal
# de la categoría en el cliente); el indicador puede valer 0 incluso si figura
# entre los cinco aportes principales.
CATEGORICAL_RAW = ("estacion_anio", "segmento_b2b", "vuelta_reparto", "modalidad_cobro")


def feature_origin(transformed_name: str) -> tuple[str, bool]:
    """Devuelve (variable cruda, es indicador one-hot); falla si no hay correspondencia."""
    if transformed_name in EXPECTED_RAW and transformed_name not in CATEGORICAL_RAW:
        return transformed_name, False
    for raw in CATEGORICAL_RAW:
        if transformed_name.startswith(raw + "_") and transformed_name in DISPLAY_NAMES:
            return raw, True
    raise ValueError(f"La columna transformada carece de origen conocido: {transformed_name}")


class ModelUnavailable(RuntimeError):
    """El modelo real no se puede ejecutar; nunca reemplazarlo por datos falsos."""


class RealMLService:
    def __init__(self, directory: Path):
        self.directory = directory
        self._lock = Lock()
        self._loaded = None
        self._explainer = None

    def status(self) -> dict:
        paths = (self.directory / "preprocesador_OE1.joblib",
                 self.directory / "modelo_stacking_shap_los_linos_v1.joblib")
        found = all(p.is_file() for p in paths)
        installed = metadata.version("scikit-learn") if metadata.packages_distributions().get("sklearn") else None
        if not installed:
            try: installed = metadata.version("scikit-learn")
            except metadata.PackageNotFoundError: installed = "no instalado"
        compatible = installed == REQUIRED_SKLEARN
        return {
            "artefactos_presentes": found,
            "scikit_learn_instalado": installed,
            "scikit_learn_requerido": REQUIRED_SKLEARN,
            "entorno_compatible": compatible,
            "modelo_cargado": self._loaded is not None,
            "model_mode": "production_joblib" if self._loaded is not None else "not_ready",
            "mensaje": "Listo para cargar los artefactos reales." if found and compatible else
              "Instala las dependencias de requirements-ml.txt." if found else
              "Faltan archivos .joblib en artifacts/.",
        }

    def _load(self):
        if self._loaded is not None:
            return self._loaded
        status = self.status()
        if not status["artefactos_presentes"]:
            raise ModelUnavailable("No están los dos artefactos .joblib originales.")
        if not status["entorno_compatible"]:
            raise ModelUnavailable(f"El modelo requiere scikit-learn {REQUIRED_SKLEARN}, "
                f"pero este entorno usa {status['scikit_learn_instalado']}. Instala requirements-ml.txt.")
        # CatBoost 1.2.8 / scikit-learn 1.6.1: adaptación reproducida del cuaderno.
        import joblib
        import numpy as np
        from sklearn.base import BaseEstimator
        from sklearn.utils._tags import ClassifierTags
        from catboost import CatBoostClassifier
        if hasattr(BaseEstimator, "__sklearn_tags__") and not hasattr(CatBoostClassifier, "__sklearn_tags__"):
            def _tags_catboost(self):
                tags = BaseEstimator.__sklearn_tags__(self)
                tags.estimator_type = "classifier"
                tags.classifier_tags = ClassifierTags()
                return tags
            CatBoostClassifier.__sklearn_tags__ = _tags_catboost
        try:
            with self._lock:
                if self._loaded is None:
                    # No deserializar rutas recibidas por una petición HTTP.
                    other = joblib.load(self.directory / "preprocesador_OE1.joblib")
                    artifact = joblib.load(self.directory / "modelo_stacking_shap_los_linos_v1.joblib")
                    if not isinstance(artifact, dict) or set(artifact) != EXPECTED_KEYS:
                        raise ModelUnavailable("El artefacto no tiene las seis claves esperadas.")
                    if artifact["version_modelo"] != MODEL_VERSION:
                        raise ModelUnavailable("La versión del modelo no coincide con el Cuaderno 2.")
                    if list(artifact["preprocesador"].feature_names_in_) != EXPECTED_RAW:
                        raise ModelUnavailable("El preprocesador no acepta las 15 variables esperadas.")
                    if list(other.feature_names_in_) != EXPECTED_RAW:
                        raise ModelUnavailable("El preprocesador separado no acepta las 15 variables esperadas.")
                    transformed_names = list(artifact["nombres_columnas"])
                    from .oe1_contract import CATEGORIAS_OE1, TRANSFORMED_COLUMNS
                    if tuple(transformed_names) != TRANSFORMED_COLUMNS:
                        raise ModelUnavailable("El ORDEN de las 23 columnas difiere del Cuaderno 1 y 2 (OE1/HE2).")
                    for preprocessor in (other, artifact["preprocesador"]):
                        try:
                            onehot = preprocessor.named_steps["codificador"].named_transformers_["cat"]
                            for (_, expected), observed in zip(CATEGORIAS_OE1.items(), onehot.categories_):
                                if tuple(observed) != expected:
                                    raise ModelUnavailable("El orden de categorias OneHotEncoder difiere de OE1.")
                        except (AttributeError, KeyError, TypeError) as exc:
                            raise ModelUnavailable("No se pudo inspeccionar el codificador entrenado OE1.") from exc
                    if (len(transformed_names) != 23 or len(set(transformed_names)) != 23
                            or set(transformed_names) != set(DISPLAY_NAMES)):
                        raise ModelUnavailable("Las 23 columnas transformadas no coinciden con el esquema del modelo verificado.")
                    try:
                        for name in transformed_names:
                            feature_origin(name)
                    except ValueError as exc:
                        raise ModelUnavailable(str(exc)) from exc
                    background = artifact["fondo_shap"]
                    if background.shape[1] != 23 or background.shape[0] != 100:
                        raise ModelUnavailable("El fondo SHAP difiere del esperado (100 x 23).")
                    if not np.isfinite(background.to_numpy(dtype=float)).all():
                        raise ModelUnavailable("El fondo SHAP contiene valores inválidos.")
                    self._loaded = artifact
        except ModelUnavailable:
            raise
        except Exception as exc:
            raise ModelUnavailable(f"No se pudo abrir el modelo con sus dependencias: {type(exc).__name__}: {exc}") from exc
        return self._loaded

    def predict(self, raw: dict) -> dict:
        """Ejecuta modelo REAL y SHAP LOCAL; no admite predicciones simuladas.

        OneHotEncoder(handle_unknown="ignore") permite categorias desconocidas
        sin fallar. Rechazamos esa entrada antes de deserializar o inferir.
        Turno_Colegios se admite aqui para la reproduccion HISTORICA;
        las evaluaciones operativas lo bloquean en credit_features.py.
        """
        from .oe1_contract import validate_categories
        if not isinstance(raw, dict) or set(raw) != set(EXPECTED_RAW):
            raise ModelUnavailable("El vector debe contener exactamente las 15 variables OE1.")
        problemas = validate_categories(raw, operational=False)
        if problemas:
            raise ModelUnavailable("Categorías incompatibles con OE1: " + " ".join(problemas))
        import numpy as np
        import pandas as pd
        import shap
        artifact = self._load()
        frame = pd.DataFrame([{col: raw[col] for col in EXPECTED_RAW}], columns=EXPECTED_RAW)
        start = perf_counter()
        try:
            transformed = artifact["preprocesador"].transform(frame)
            numeric = pd.DataFrame(np.asarray(transformed, dtype=float),
                                   columns=artifact["nombres_columnas"])
            if numeric.shape != (1, 23) or not np.isfinite(numeric.to_numpy()).all():
                raise ModelUnavailable("La transformación no produjo 23 variables numéricas válidas.")
            model = artifact["modelo_stacking"]
            probability = float(model.predict_proba(numeric)[:, 1][0])
            if not np.isfinite(probability) or not 0 <= probability <= 1:
                raise ModelUnavailable("La probabilidad del modelo es inválida.")
            if self._explainer is None:
                with self._lock:
                    if self._explainer is None:
                        def f_prob(data):
                            data = np.asarray(data, dtype=float).reshape(-1, 23)
                            return np.asarray(model.predict_proba(
                                pd.DataFrame(data, columns=artifact["nombres_columnas"]))[:, 1], dtype=float)
                        self._explainer = shap.KernelExplainer(f_prob, artifact["fondo_shap"], link="identity")
            # No entrenar ni balancear al predecir. nsamples coincide con Cuaderno 3.
            with self._lock:
                shap_values = np.asarray(self._explainer.shap_values(numeric, nsamples=120,
                                                                     l1_reg=0.0), dtype=float).reshape(-1)
            if len(shap_values) != 23:
                raise ModelUnavailable("SHAP no devolvió 23 contribuciones.")
            base = float(np.asarray(self._explainer.expected_value).reshape(-1)[0])
            error = abs((base + float(shap_values.sum())) - probability)
            if error > 0.001:
                raise ModelUnavailable(f"Error de aditividad SHAP ({error:.6f}) superior al límite 0.001.")
            threshold = artifact["umbrales"]
            category = "Bajo" if probability < threshold["bajo"] else "Medio" if probability < threshold["alto"] else "Alto"
            top = np.argsort(-np.abs(shap_values))[:5]
            explanations = []
            for index in top:
                feature = artifact["nombres_columnas"][int(index)]
                contribution = float(shap_values[index])
                source_name, is_indicator = feature_origin(feature)
                transformed_value = float(numeric.iloc[0, int(index)])
                display_value = raw[source_name] if is_indicator else raw.get(feature, transformed_value)
                explanations.append({"feature": feature, "etiqueta": DISPLAY_NAMES.get(feature, feature),
                    "variable_origen": source_name, "es_indicador": is_indicator,
                    "valor_entrada": display_value, "valor_transformado": transformed_value,
                    "shap_contribution": round(contribution, 6),
                    "direction": "aumenta_riesgo" if contribution > 0 else "reduce_riesgo" if contribution < 0 else "sin_aporte"})
            return {"model_version": artifact["version_modelo"], "codigo_version_db": MODEL_DB_VERSION,
                "risk_probability": probability, "risk_category": category,
                "applied_threshold": float(threshold["decision"]), "model_mode": "production_joblib",
                "requiere_autorizacion_propietario": category == "Alto",
                "latencia_ms": round((perf_counter()-start)*1000, 1),
                "auditoria_shap": {"valor_esperado": base, "suma_contribuciones": float(shap_values.sum()),
                    "reconstruccion": base+float(shap_values.sum()), "error_aditividad": error},
                "top_contributing_factors": explanations,
                "todos_aportes": {artifact["nombres_columnas"][i]: round(float(x), 8) for i,x in enumerate(shap_values)}}
        except ModelUnavailable:
            raise
        except Exception as exc:
            raise ModelUnavailable(f"Falló la inferencia real: {type(exc).__name__}: {exc}") from exc
