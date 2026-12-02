import logging
from datetime import timedelta

from app import db, settings
from app.services import control, notify
from app.services.scheduling import datos_cita

log = logging.getLogger(__name__)
MAX_INTENTOS = 3
REINTENTO_MIN = 10


def procesar_pendientes(limite=50):
    """Envía los recordatorios vencidos. Pensado para correr cada minuto."""
    if control.pausa_global_activa():
        return {"retenidos_por_pausa_global": True}
    ahora = settings.now()
    cont = {"enviados": 0, "cancelados": 0, "fallidos": 0}
    with db.conn() as c:
        pendientes = [dict(r) for r in c.execute(
            "SELECT * FROM recordatorios WHERE estado='pendiente' AND enviar_en <= ? ORDER BY enviar_en LIMIT ?",
            (settings.iso(ahora), limite))]
    for r in pendientes:
        with db.conn() as c:
            d = datos_cita(c, r["cita_id"])
        if not d or d["estado"] != "programada" or d["inicio"] <= settings.iso(ahora) or control.esta_bloqueado(d["cliente_tel"]):
            _marcar(r["id"], "cancelado")
            cont["cancelados"] += 1
            continue
        if notify.enviar_evento(d["cliente_tel"], r["tipo"], d, origen="sistema"):
            _marcar(r["id"], "enviado", enviado_en=settings.iso(ahora))
            cont["enviados"] += 1
        else:
            _fallo(r, ahora)
            cont["fallidos"] += 1
    return cont


def _marcar(rid, estado, enviado_en=None):
    with db.tx() as c:
        c.execute("UPDATE recordatorios SET estado=?, enviado_en=? WHERE id=?", (estado, enviado_en, rid))


def _fallo(r, ahora):
    intentos = r["intentos"] + 1
    with db.tx() as c:
        if intentos >= MAX_INTENTOS:
            c.execute("UPDATE recordatorios SET estado='error', intentos=?, error='no se pudo enviar' WHERE id=?",
                      (intentos, r["id"]))
            log.error("Recordatorio %s descartado tras %s intentos", r["id"], intentos)
        else:
            c.execute("UPDATE recordatorios SET intentos=?, enviar_en=? WHERE id=?",
                      (intentos, settings.iso(ahora + timedelta(minutes=REINTENTO_MIN)), r["id"]))
