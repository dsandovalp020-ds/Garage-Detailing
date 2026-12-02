"""Orquestación de un mensaje entrante: dedupe → bloqueo → comandos de equipo → pausa → agente."""
import logging

from app.services import agent, control, historial, notify, staff
from app.utils import normalize_phone

log = logging.getLogger(__name__)
SOLO_TEXTO = "Por ahora solo puedo leer mensajes de texto. ¿Me cuentas por escrito en qué te ayudo?"
ERROR_GENERAL = "Tuve un inconveniente procesando tu mensaje. Un asesor lo revisará pronto."


def extraer_mensajes(payload):
    """Aplana el payload de WhatsApp Cloud API a una lista de mensajes entrantes."""
    salida = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            v = change.get("value", {})
            nombres = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in v.get("contacts", [])}
            for m in v.get("messages", []):
                salida.append({
                    "telefono": m.get("from"), "tipo": m.get("type"),
                    "texto": (m.get("text") or {}).get("body"), "wa_id": m.get("id"),
                    "nombre_perfil": nombres.get(m.get("from")),
                })
    return salida


def procesar_mensaje(telefono, tipo, texto, wa_id, nombre_perfil=None):
    tel = normalize_phone(telefono)
    if not tel:
        return
    es_texto = tipo == "text" and bool(texto)
    if not historial.registrar(tel, "entrante", "cliente", texto if es_texto else f"[{tipo}]", wa_id):
        return  # webhook duplicado
    if control.esta_bloqueado(tel):
        return
    if not es_texto:
        if not control.esta_pausado(tel):
            notify.enviar_texto(tel, SOLO_TEXTO, origen="bot")
        return
    respuesta = staff.manejar(tel, texto)
    if respuesta is not None:
        notify.enviar_texto(tel, respuesta, origen="staff")
        return
    if control.esta_pausado(tel):
        return
    try:
        respuesta = agent.responder(tel, texto, nombre_perfil)
    except Exception:
        log.exception("Falló el agente para %s", tel)
        respuesta = ERROR_GENERAL
    notify.enviar_texto(tel, respuesta, origen="bot")
