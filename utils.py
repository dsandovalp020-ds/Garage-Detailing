import os
import re

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def normalize_phone(raw, country_code=None):
    """Solo dígitos. Un celular colombiano de 10 dígitos (3xx...) recibe el indicativo."""
    cc = country_code or os.environ.get("DEFAULT_COUNTRY_CODE", "57")
    d = re.sub(r"\D", "", raw or "")
    if len(d) == 10 and d.startswith("3"):
        return cc + d
    return d


def fecha_legible(dt):
    return f"{DIAS[dt.weekday()]} {dt:%d/%m}"


def hora_legible(dt):
    h = dt.hour % 12 or 12
    return f"{h}:{dt.minute:02d} {'a. m.' if dt.hour < 12 else 'p. m.'}"
