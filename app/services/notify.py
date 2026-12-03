"""Envío de WhatsApp (Cloud API). Sin credenciales corre en modo dry-run: solo registra en el log."""
import logging

from app import settings
from app.services import control, historial
from app.utils import normalize_phone

log = logging.getLogger(__name__)
_sender = None  # inyectable en pruebas: fn(telefono, texto, template) -> (ok, error)


def set_sender(fn):
    global _sender
    _sender = fn


def modo():
    return "configurado" if settings.WHATSAPP_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID else "dry-run"


def _default_sender(telefono, texto, template=None):
    if modo() == "dry-run":
        log.warning("[DRY-RUN WhatsApp] -> %s: %s", telefono, texto)
        return True, None
    import requests

    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    if template:
        payload = {
            "messaging_product": "whatsapp", "to": telefono, "type": "template",
            "template": {
                "name": template["name"],
                "language": {"code": settings.WHATSAPP_TEMPLATE_LANG},
                "components": [{"type": "body",
                                "parameters": [{"type": "text", "text": p} for p in template["params"]]}],
            },
        }
    else:
        payload = {"messaging_product": "whatsapp", "to": telefono, "type": "text",
                   "text": {"body": texto, "preview_url": False}}
    try:
        r = requests.post(url, json=payload, timeout=15,
                          headers={"Authorization": f"Bearer {settings.WHATSAPP_TOKEN}"})
    except requests.RequestException as e:
        return False, str(e)
    return (True, None) if r.status_code == 200 else (False, f"{r.status_code} {r.text[:300]}")


def _enviar(tel, texto, template):
    return (_sender or _default_sender)(tel, texto, template)


def enviar_texto(telefono, texto, origen="bot"):
    tel = normalize_phone(telefono)
    if not tel or control.esta_bloqueado(tel):
        return False
    ok, err = _enviar(tel, texto, None)
    if ok:
        historial.registrar(tel, "saliente", origen, texto)
    else:
        log.error("Falló el envío a %s: %s", tel, err)
    return ok


_doc_sender = None  # inyectable en pruebas: fn(telefono, contenido, nombre, caption) -> (ok, error)


def set_doc_sender(fn):
    global _doc_sender
    _doc_sender = fn


def _default_doc_sender(telefono, contenido, nombre, caption):
    if modo() == "dry-run":
        log.warning("[DRY-RUN WhatsApp] -> %s: documento %s (%d bytes)", telefono, nombre, len(contenido))
        return True, None
    import requests

    base = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{settings.WHATSAPP_PHONE_NUMBER_ID}"
    auth = {"Authorization": f"Bearer {settings.WHATSAPP_TOKEN}"}
    try:
        r = requests.post(f"{base}/media", headers=auth, timeout=30,
                          data={"messaging_product": "whatsapp", "type": "application/pdf"},
                          files={"file": (nombre, contenido, "application/pdf")})
        if r.status_code != 200:
            return False, f"subida {r.status_code} {r.text[:300]}"
        media_id = r.json()["id"]
        r = requests.post(f"{base}/messages", headers=auth, timeout=15, json={
            "messaging_product": "whatsapp", "to": telefono, "type": "document",
            "document": {"id": media_id, "filename": nombre, "caption": caption}})
    except (requests.RequestException, ValueError, KeyError) as e:
        return False, str(e)
    return (True, None) if r.status_code == 200 else (False, f"{r.status_code} {r.text[:300]}")


def enviar_documento(telefono, contenido, nombre, caption="", origen="sistema"):
    """Envía un PDF. Es mensaje libre: WhatsApp solo lo entrega si el cliente escribió en las últimas 24 h."""
    tel = normalize_phone(telefono)
    if not tel or control.esta_bloqueado(tel):
        return False
    ok, err = (_doc_sender or _default_doc_sender)(tel, contenido, nombre, caption)
    if ok:
        historial.registrar(tel, "saliente", origen, f"[PDF {nombre}] {caption}")
    else:
        log.error("Falló el envío del documento %s a %s: %s", nombre, tel, err)
    return ok


class _Seguro(dict):
    def __missing__(self, k):
        return ""


def enviar_evento(telefono, tipo, datos, origen="sistema"):
    """Envía una plantilla. Dentro de la ventana de 24 h va como texto; fuera, como plantilla de Meta
    (si el campo "meta" de plantillas.json tiene el nombre de una plantilla aprobada)."""
    tel = normalize_phone(telefono)
    if not tel:
        log.info("Evento %s sin teléfono de destino; no se envía", tipo)
        return False
    if control.esta_bloqueado(tel):
        return False
    p = settings.PLANTILLAS[tipo]
    texto = p["texto"].format_map(_Seguro(datos))
    template = None
    if p.get("meta") and not historial.dentro_de_ventana(tel):
        template = {"name": p["meta"], "params": [str(datos.get(k) or "-") for k in p.get("params", [])]}
    ok, err = _enviar(tel, texto, template)
    if ok:
        historial.registrar(tel, "saliente", origen, texto)
    else:
        log.error("Falló el evento %s a %s: %s", tipo, tel, err)
    return ok
