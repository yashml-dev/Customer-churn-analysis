"""Load and run the trained customer churn pipeline."""

from pathlib import Path
from typing import Any

import joblib
import pandas as pd
import streamlit as st


MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "best_model.pkl"
FEATURE_COLUMNS = (
    "gender",
    "SeniorCitizen",
    "Partner",
    "Dependents",
    "tenure",
    "PhoneService",
    "MultipleLines",
    "InternetService",
    "OnlineSecurity",
    "OnlineBackup",
    "DeviceProtection",
    "TechSupport",
    "StreamingTV",
    "StreamingMovies",
    "Contract",
    "PaperlessBilling",
    "PaymentMethod",
    "MonthlyCharges",
    "TotalCharges",
)
NUMERIC_COLUMNS = ("tenure", "MonthlyCharges", "TotalCharges")


@st.cache_resource(show_spinner="Loading the churn prediction model...")
def get_model() -> Any:
    """Load the artifact once per process, regardless of its working directory."""
    if not MODEL_PATH.is_file():
        raise FileNotFoundError(
            f"Trained model not found at {MODEL_PATH}. Ensure models/best_model.pkl "
            "is committed and included in the Streamlit Cloud repository."
        )
    try:
        model = joblib.load(MODEL_PATH)
    except Exception as exc:
        raise RuntimeError(
            f"Could not load the trained model at {MODEL_PATH}. The artifact may "
            "have been created with an incompatible Python or scikit-learn version. "
            "Retrain and export it with the deployment dependency versions."
        ) from exc

    if not callable(getattr(model, "predict", None)):
        raise TypeError(f"Loaded artifact {MODEL_PATH} has no predict method.")
    feature_names = getattr(model, "feature_names_in_", None)
    if feature_names is not None and tuple(feature_names) != FEATURE_COLUMNS:
        raise ValueError(
            "Model feature schema does not match the application. "
            f"Expected {FEATURE_COLUMNS}; found {tuple(feature_names)}."
        )
    return model


def _prepare_input(customer_df: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(customer_df, pd.DataFrame):
        raise TypeError("Customer input must be a pandas DataFrame.")
    missing = [column for column in FEATURE_COLUMNS if column not in customer_df]
    extra = [column for column in customer_df if column not in FEATURE_COLUMNS]
    if missing or extra:
        raise ValueError(
            f"Invalid customer feature schema. Missing columns: {missing or 'none'}; "
            f"unexpected columns: {extra or 'none'}."
        )
    if customer_df.empty:
        raise ValueError("Customer input must contain at least one row.")

    data = customer_df.loc[:, FEATURE_COLUMNS].copy()
    for column in NUMERIC_COLUMNS:
        data[column] = pd.to_numeric(data[column], errors="coerce")
        if data[column].isna().any():
            raise ValueError(f"{column} must contain valid numeric values.")
    if data.isna().any().any():
        columns = data.columns[data.isna().any()].tolist()
        raise ValueError(f"Customer input has missing values in: {columns}.")

    # Training data stores this categorical feature as lowercase yes/no strings.
    if "SeniorCitizen" in data:
        values = data["SeniorCitizen"].astype(str).str.strip().str.lower()
        mapping = {"yes": "yes", "no": "no", "1": "yes", "0": "no"}
        invalid = sorted(set(values) - mapping.keys())
        if invalid:
            raise ValueError(
                "SeniorCitizen must be Yes/No (or 1/0); "
                f"received {invalid}."
            )
        data["SeniorCitizen"] = values.map(mapping)
    return data


def predict_customer(customer_df: pd.DataFrame) -> tuple[Any, list[float] | None]:
    """Return the first prediction and probabilities ordered by model.classes_."""
    data = _prepare_input(customer_df)
    model = get_model()
    prediction = model.predict(data)[0]

    probabilities = None
    predict_proba = getattr(model, "predict_proba", None)
    if callable(predict_proba):
        raw = predict_proba(data)
        if getattr(raw, "ndim", 0) != 2 or raw.shape[0] != len(data):
            raise ValueError("Model returned probabilities with an invalid shape.")
        classes = list(getattr(model, "classes_", ()))
        if len(classes) != raw.shape[1]:
            raise ValueError("Model probability columns do not match its classes.")
        probabilities = [float(value) for value in raw[0]]
    return prediction, probabilities
