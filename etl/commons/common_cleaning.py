"""Normalizacion de texto usada por los loaders de INDEC."""

import re
import unicodedata
from typing import Optional

import pandas as pd


def fix_spanish_encoding(text: Optional[str]) -> Optional[str]:
    """Corrige el defecto de encoding donde la N con virgulilla aparece como D (CADUELAS -> CANUELAS)."""
    if text is None or pd.isna(text):
        return text

    text_str = str(text)
    if "\u00d0" in text_str:
        return text_str.replace("\u00d0", "\u00d1")
    return text_str


def normalize_text(value: Optional[str]) -> Optional[str]:
    """Normaliza a mayusculas, sin acentos ni caracteres especiales, para matchear nombres entre shapefiles."""
    if value is None:
        return None

    text = str(value).strip().upper()
    text = unicodedata.normalize("NFD", text)
    text = "".join(char for char in text if unicodedata.category(char) != "Mn")
    text = re.sub(r"[^A-Z0-9 ]", " ", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()
