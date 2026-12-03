"""Agente conversacional para clientes: Claude (Messages API) con herramientas.
El teléfono lo fija el servidor, nunca el modelo."""
import json
import logging
import time
from datetime import datetime

from app import settings
from app.errors import ErrorNegocio
from app.services import control, historial, notify, orders, recibos, scheduling
from app.services import customers
from app.utils import fecha_legible

log = logging.getLogger(__name__)
API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
MAX_TOKENS = 1024
REINTENTAR = {429, 500, 502, 503, 529}
MAX_ITER = 6
HISTORIAL_MSGS = 14
FALLBACK = "Tuve un inconveniente procesando tu mensaje. ¿Puedes intentarlo de nuevo en un momento?"


def _t(nombre, desc, props=None, req=None):
    return {"name": nombre, "description": desc,
            "input_schema": {"type": "object", "properties": props or {}, "required": req or []}}


TOOLS = [
    _t("registrar_cliente", "Registra o actualiza el nombre del cliente que escribe. Una sola vez por cliente.",
       {"nombre": {"type": "string"}}, ["nombre"]),
    _t("agregar_vehiculo", "Registra un vehículo del cliente.",
       {"placa": {"type": "string"}, "marca": {"type": "string"}, "modelo": {"type": "string"},
        "color": {"type": "string"}}, ["placa", "marca", "modelo"]),
    _t("listar_mis_vehiculos", "Lista los vehículos registrados del cliente (con su id)."),
    _t("listar_servicios", "Servicios del taller con código y duración."),
    _t("consultar_disponibilidad", "Horas de inicio libres para un servicio en una fecha.",
       {"servicio": {"type": "string", "description": "código del servicio"},
        "fecha": {"type": "string", "description": "AAAA-MM-DD"}}, ["servicio", "fecha"]),
    _t("agendar_cita", "Agenda una cita. 'inicio' debe ser una hora devuelta por consultar_disponibilidad.",
       {"servicio": {"type": "string"}, "vehiculo_id": {"type": "integer"},
        "inicio": {"type": "string", "description": "AAAA-MM-DD HH:MM"}}, ["servicio", "vehiculo_id", "inicio"]),
    _t("listar_mis_citas", "Citas próximas del cliente."),
    _t("cancelar_cita", "Cancela una cita del cliente.", {"cita_id": {"type": "integer"}}, ["cita_id"]),
    _t("consultar_mis_ordenes", "Órdenes de servicio abiertas del cliente y su estado."),
    _t("enviar_mi_recibo", "Envía al cliente, en PDF por WhatsApp, el recibo de pago de una orden ya pagada. "
       "Sin 'numero' envía el más reciente.",
       {"numero": {"type": "string", "description": "número de orden GD-..., opcional"}}),
    _t("hablar_con_humano", "Pasa el chat a una persona del taller y pausa al bot en este chat."),
]


def _vehiculo_dict(v):
    return {"id": v["id"], "placa": v["placa"], "marca": v["marca"], "modelo": v["modelo"], "color": v["color"]}


def _despachar(nombre, a, tel):
    if nombre == "registrar_cliente":
        c = customers.registrar_cliente(tel, a.get("nombre"))
        return {"ok": True, "cliente": {"nombre": c["nombre"]}}
    if nombre == "listar_servicios":
        return {"servicios": scheduling.listar_servicios()}
    if nombre == "hablar_con_humano":
        c = customers.obtener_por_telefono(tel)
        control.pausar(tel, "Pidió hablar con una persona", minutos=120)
        for adm in settings.ADMIN_PHONES:
            notify.enviar_evento(adm, "admin_humano_solicitado",
                                 {"nombre": (c or {}).get("nombre") or "sin registrar", "telefono": tel})
        return {"ok": True, "mensaje": "Una persona del equipo continuará la conversación"}

    cliente = customers.obtener_por_telefono(tel)
    if not cliente:
        raise ErrorNegocio("El cliente aún no está registrado: pide su nombre y usa registrar_cliente")
    cid = cliente["id"]

    if nombre == "agregar_vehiculo":
        v = customers.agregar_vehiculo(cid, a.get("placa"), a.get("marca", ""), a.get("modelo", ""), a.get("color", ""))
        return {"ok": True, "vehiculo": _vehiculo_dict(v)}
    if nombre == "listar_mis_vehiculos":
        return {"vehiculos": [_vehiculo_dict(v) for v in customers.listar_vehiculos(cid)]}
    if nombre == "consultar_disponibilidad":
        fecha = datetime.strptime(a["fecha"], "%Y-%m-%d").date()
        return scheduling.disponibilidad(a["servicio"], fecha)
    if nombre == "agendar_cita":
        d = scheduling.agendar(cid, int(a["vehiculo_id"]), a["servicio"], datetime.fromisoformat(a["inicio"]))
        return {"ok": True, "cita": {"id": d["cita_id"], "servicio": d["servicio"], "fecha": d["fecha"],
                                     "hora": d["hora"], "vehiculo": d["vehiculo"]}}
    if nombre == "listar_mis_citas":
        return {"citas": [{"id": d["cita_id"], "servicio": d["servicio"], "fecha": d["fecha"], "hora": d["hora"],
                           "vehiculo": d["vehiculo"]} for d in scheduling.listar_citas_cliente(cid)]}
    if nombre == "cancelar_cita":
        d = scheduling.cancelar_cita(int(a["cita_id"]), cliente_id=cid)
        return {"ok": True, "cancelada": {"id": d["cita_id"], "fecha": d["fecha"], "hora": d["hora"]}}
    if nombre == "consultar_mis_ordenes":
        return {"ordenes": [{"numero": o["numero"], "estado": o["estado"], "servicio": o["servicio"],
                             "vehiculo": o["vehiculo"]} for o in orders.listar_del_cliente(cid)]}
    if nombre == "enviar_mi_recibo":
        lista = recibos.recibos_del_cliente(cid)
        if a.get("numero"):
            lista = [d for d in lista if d["numero"] == a["numero"].strip().upper()]
        if not lista:
            raise ErrorNegocio("No hay recibos emitidos para este cliente" + (" con ese número" if a.get("numero") else "")
                               + ". El recibo lo emite el taller al momento del pago.")
        d = lista[0]
        if not recibos.enviar(d):
            raise ErrorNegocio("No se pudo enviar el PDF en este momento")
        return {"ok": True, "enviado": {"numero": d["numero"], "servicio": d["servicio"], "valor": recibos.pesos(d["valor"])}}
    raise ErrorNegocio(f"Herramienta desconocida: {nombre}")


def ejecutar_herramienta(nombre, args, telefono):
    try:
        return _despachar(nombre, args or {}, telefono)
    except ErrorNegocio as e:
        return {"error": str(e)}
    except (KeyError, ValueError, TypeError) as e:
        log.warning("Argumentos inválidos para %s: %r (%s)", nombre, args, e)
        return {"error": f"Argumentos inválidos para {nombre}"}
    except Exception:
        log.exception("Error en herramienta %s", nombre)
        return {"error": "Error interno"}


def _sistema(tel, nombre_perfil):
    base = (settings.BASE_DIR / "prompts" / "garage_master_prompt.txt").read_text(encoding="utf-8")
    ahora = settings.now()
    cliente = customers.obtener_por_telefono(tel)
    if cliente:
        vs = ", ".join(f"id {v['id']}: {v['marca']} {v['modelo']} {v['placa']}"
                       for v in customers.listar_vehiculos(cliente["id"])) or "ninguno registrado"
        estado = f"Cliente registrado: {cliente['nombre']}. Vehículos: {vs}."
    else:
        estado = "Cliente NO registrado." + (f" Nombre en su perfil de WhatsApp: {nombre_perfil}." if nombre_perfil else "")
    return f"{base}\n\nAhora: {fecha_legible(ahora)} {ahora:%Y-%m-%d %H:%M} (hora del taller).\n{estado}"


def llamar_claude(system, messages, tools):
    """POST a la Messages API con reintentos ante 429/5xx/529. Devuelve el JSON de la respuesta."""
    import requests

    if not settings.ANTHROPIC_API_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY no configurada")
    headers = {"x-api-key": settings.ANTHROPIC_API_KEY, "anthropic-version": API_VERSION,
               "content-type": "application/json"}
    cuerpo = {"model": settings.ANTHROPIC_MODEL, "max_tokens": MAX_TOKENS, "system": system,
              "messages": messages, "tools": tools}
    for intento in range(3):
        try:
            r = requests.post(API_URL, headers=headers, json=cuerpo, timeout=45)
        except requests.RequestException:
            if intento == 2:
                raise
            time.sleep(2 ** intento)
            continue
        if r.status_code in REINTENTAR and intento < 2:
            time.sleep(2 ** intento)
            continue
        if r.status_code != 200:
            raise RuntimeError(f"Claude API {r.status_code}: {r.text[:300]}")
        return r.json()


def _historial_para_claude(telefono, texto):
    """La API exige turnos que alternen y que el primero sea 'user': se fusionan mensajes seguidos del
    mismo lado y se descartan salientes iniciales (p. ej. un recordatorio que abre el historial)."""
    msgs = []
    for m in historial.ultimos(telefono, HISTORIAL_MSGS):
        contenido = (m["texto"] or "").strip()
        if not contenido:
            continue
        rol = "user" if m["direccion"] == "entrante" else "assistant"
        if msgs and msgs[-1]["role"] == rol:
            msgs[-1]["content"] += "\n" + contenido
        else:
            msgs.append({"role": rol, "content": contenido})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    if not msgs or msgs[-1]["role"] != "user":
        msgs.append({"role": "user", "content": texto})
    return msgs


def _texto(bloques):
    return "\n".join(b.get("text", "") for b in bloques if b.get("type") == "text").strip()


def responder(telefono, texto, nombre_perfil=None, llm=None):
    """El mensaje entrante ya está en el historial, así que entra como último mensaje 'user'.
    llm(system, messages, tools) -> JSON de la Messages API (inyectable en pruebas)."""
    llm = llm or llamar_claude
    system = _sistema(telefono, nombre_perfil)
    messages = _historial_para_claude(telefono, texto)
    for _ in range(MAX_ITER):
        resp = llm(system, messages, TOOLS)
        bloques = resp.get("content") or []
        usos = [b for b in bloques if b.get("type") == "tool_use"]
        if not usos:
            return _texto(bloques) or FALLBACK
        messages.append({"role": "assistant", "content": bloques})
        resultados = []
        for u in usos:
            res = ejecutar_herramienta(u["name"], u.get("input") or {}, telefono)
            r = {"type": "tool_result", "tool_use_id": u["id"], "content": json.dumps(res, ensure_ascii=False)}
            if "error" in res:
                r["is_error"] = True
            resultados.append(r)
        messages.append({"role": "user", "content": resultados})  # solo tool_result, sin texto antes
    return FALLBACK
