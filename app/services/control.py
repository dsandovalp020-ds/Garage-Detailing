"""Bloqueo, pausa e historial de control.

- Bloqueado: el número se ignora por completo (no se responde ni se le envía nada).
- Pausado (por chat): el bot no responde (atiende una persona), pero recordatorios y avisos siguen.
- Pausa global ('*'): el bot no responde a nadie y los recordatorios quedan retenidos hasta reanudar.
Las pausas pueden tener vencimiento; las vencidas se ignoran.
"""
from datetime import timedelta

from app import db, settings
from app.utils import normalize_phone

GLOBAL = "*"


def bloquear(telefono, motivo=""):
    with db.tx() as c:
        c.execute(
            "INSERT OR REPLACE INTO bloqueados(telefono, motivo, creado_en) VALUES(?,?,?)",
            (normalize_phone(telefono), motivo, settings.iso(settings.now())),
        )


def desbloquear(telefono):
    with db.tx() as c:
        return c.execute("DELETE FROM bloqueados WHERE telefono=?", (normalize_phone(telefono),)).rowcount > 0


def esta_bloqueado(telefono):
    with db.conn() as c:
        return c.execute("SELECT 1 FROM bloqueados WHERE telefono=?", (normalize_phone(telefono),)).fetchone() is not None


def pausar(telefono=None, motivo="", minutos=None):
    clave = normalize_phone(telefono) if telefono else GLOBAL
    ahora = settings.now()
    hasta = settings.iso(ahora + timedelta(minutes=minutos)) if minutos else None
    with db.tx() as c:
        c.execute(
            "INSERT OR REPLACE INTO pausas(telefono, motivo, hasta, creado_en) VALUES(?,?,?,?)",
            (clave, motivo, hasta, settings.iso(ahora)),
        )


def reanudar(telefono=None):
    clave = normalize_phone(telefono) if telefono else GLOBAL
    with db.tx() as c:
        return c.execute("DELETE FROM pausas WHERE telefono=?", (clave,)).rowcount > 0


def _activa(c, claves):
    marcas = ",".join("?" * len(claves))
    return c.execute(
        f"SELECT 1 FROM pausas WHERE telefono IN ({marcas}) AND (hasta IS NULL OR hasta > ?)",
        (*claves, settings.iso(settings.now())),
    ).fetchone() is not None


def esta_pausado(telefono):
    with db.conn() as c:
        return _activa(c, (normalize_phone(telefono), GLOBAL))


def pausa_global_activa():
    with db.conn() as c:
        return _activa(c, (GLOBAL,))


def estado():
    with db.conn() as c:
        bloqueados = [dict(r) for r in c.execute("SELECT * FROM bloqueados ORDER BY creado_en")]
        pausas = [dict(r) for r in c.execute(
            "SELECT * FROM pausas WHERE hasta IS NULL OR hasta > ? ORDER BY creado_en",
            (settings.iso(settings.now()),))]
    return {"bloqueados": bloqueados, "pausas": pausas}
