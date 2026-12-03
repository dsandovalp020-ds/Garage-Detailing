import sqlite3
from contextlib import contextmanager
from pathlib import Path

from app import settings
from app.utils import normalize_phone

SCHEMA = Path(__file__).resolve().parent.parent / "database" / "schema.sql"


def _connect():
    Path(settings.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(settings.DB_PATH, timeout=15, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA busy_timeout=15000")
    return c


@contextmanager
def conn():
    """Conexión de lectura (autocommit)."""
    c = _connect()
    try:
        yield c
    finally:
        c.close()


@contextmanager
def tx():
    """Transacción de escritura: BEGIN IMMEDIATE serializa escritores (evita dobles reservas)."""
    c = _connect()
    try:
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.execute("COMMIT")
    except BaseException:
        if c.in_transaction:
            c.execute("ROLLBACK")
        raise
    finally:
        c.close()


def init_db():
    c = _connect()
    try:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA.read_text(encoding="utf-8"))
        _migrar(c)
    finally:
        c.close()
    sync_tecnicos()


# Columnas añadidas después de crear la base en producción (CREATE TABLE IF NOT EXISTS no las agrega).
MIGRACIONES = {"ordenes": [("valor", "INTEGER"), ("medio_pago", "TEXT"), ("pagado_en", "TEXT")]}


def _migrar(c):
    for tabla, columnas in MIGRACIONES.items():
        existentes = {r["name"] for r in c.execute(f"PRAGMA table_info({tabla})")}
        for nombre, tipo in columnas:
            if nombre not in existentes:
                c.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}")


def sync_tecnicos():
    """technicians.json es la fuente de verdad. Sin teléfono => inactivo (no se le agenda ni se le puede avisar)."""
    with tx() as c:
        for t in settings.TECNICOS:
            tel = normalize_phone(t.get("telefono", ""))
            activo = 1 if t.get("activo", bool(tel)) else 0
            c.execute(
                """INSERT INTO tecnicos(id, nombre, telefono, activo) VALUES(?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET nombre=excluded.nombre,
                   telefono=excluded.telefono, activo=excluded.activo""",
                (t["id"], t["nombre"], tel, activo),
            )
