from datetime import timedelta

from app import db, settings


def registrar(telefono, direccion, origen, texto, wa_id=None):
    """Guarda un mensaje. Devuelve False si ya existía (webhook duplicado, mismo wa_id)."""
    with db.tx() as c:
        cur = c.execute(
            """INSERT OR IGNORE INTO mensajes(wa_message_id, telefono, direccion, origen, texto, creado_en)
               VALUES(?,?,?,?,?,?)""",
            (wa_id, telefono, direccion, origen, texto, settings.iso(settings.now())),
        )
        return cur.rowcount == 1


def ultimos(telefono, limite=20):
    """Últimos mensajes del chat, en orden cronológico."""
    with db.conn() as c:
        rows = c.execute(
            "SELECT * FROM mensajes WHERE telefono=? ORDER BY id DESC LIMIT ?", (telefono, limite)
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def dentro_de_ventana(telefono):
    """WhatsApp solo permite texto libre si el cliente escribió en las últimas 24 h."""
    with db.conn() as c:
        r = c.execute(
            "SELECT MAX(creado_en) AS m FROM mensajes WHERE telefono=? AND direccion='entrante'", (telefono,)
        ).fetchone()
    if not r or not r["m"]:
        return False
    return r["m"] >= settings.iso(settings.now() - timedelta(hours=24))
