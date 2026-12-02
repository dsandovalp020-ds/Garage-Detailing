import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

try:  # desarrollo local
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from app.utils import normalize_phone

BASE_DIR = Path(__file__).resolve().parent
CONFIG_DIR = BASE_DIR / "config"


def _json(nombre):
    with open(CONFIG_DIR / nombre, encoding="utf-8") as f:
        return json.load(f)


def _env(nombre, defecto=""):
    return os.environ.get(nombre, defecto).strip()


DB_PATH = _env("DB_PATH", "/data/garage.db")

WHATSAPP_TOKEN = _env("WHATSAPP_TOKEN")
WHATSAPP_PHONE_NUMBER_ID = _env("WHATSAPP_PHONE_NUMBER_ID")
WHATSAPP_VERIFY_TOKEN = _env("WHATSAPP_VERIFY_TOKEN")
WHATSAPP_APP_SECRET = _env("WHATSAPP_APP_SECRET")
WHATSAPP_API_VERSION = _env("WHATSAPP_API_VERSION", "v21.0")
WHATSAPP_TEMPLATE_LANG = _env("WHATSAPP_TEMPLATE_LANG", "es")

ANTHROPIC_API_KEY = _env("ANTHROPIC_API_KEY")
ANTHROPIC_MODEL = _env("ANTHROPIC_MODEL", "claude-sonnet-5-5")

ADMIN_PHONES = [normalize_phone(p) for p in _env("ADMIN_PHONES").split(",") if p.strip()]
REMINDER_INTERVAL_SECONDS = int(_env("REMINDER_INTERVAL_SECONDS", "60"))

TALLER = _json("taller.json")
SERVICIOS = _json("servicios.json")
PLANTILLAS = _json("plantillas.json")
TECNICOS = _json("technicians.json")
TZ = ZoneInfo(TALLER["zona_horaria"])


def now():
    """Hora local del taller, sin tzinfo (así se guarda todo en la base)."""
    return datetime.now(TZ).replace(tzinfo=None, microsecond=0)


def iso(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")
