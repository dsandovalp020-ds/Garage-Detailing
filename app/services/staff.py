"""Comandos de WhatsApp para el equipo (técnicos y administración). Determinísticos: no pasan por el LLM."""
import logging
from datetime import date, datetime

from app import db, settings
from app.errors import ErrorNegocio
from app.services import control, historial, orders, recibos, scheduling
from app.services.common import nombre_servicio
from app.utils import hora_legible, normalize_phone

log = logging.getLogger(__name__)

AYUDA_TECNICO = (
    "Comandos:\n"
    "/ordenes — tus órdenes abiertas\n"
    "/estado GD-... proceso|calidad|listo [nota]\n"
    "/agenda [AAAA-MM-DD] — tus citas"
)
AYUDA_ADMIN = (
    AYUDA_TECNICO.replace("tus órdenes", "órdenes").replace("tus citas", "citas de todos")
    + "\n/recibir CITA_ID — crea la orden de una cita"
    "\n/nueva PLACA SERVICIO [tecnico_id] — orden sin cita"
    "\n/asignar GD-... tecnico_id"
    "\n/recibo GD-... VALOR [medio] — envía el recibo PDF al cliente"
    "\n/pausar TEL|todos [minutos] · /reanudar TEL|todos"
    "\n/bloquear TEL [motivo] · /desbloquear TEL"
    "\n/historial TEL [n] · /control"
)


def _rol(tel):
    if tel in settings.ADMIN_PHONES:
        return "admin", None
    with db.conn() as c:
        t = c.execute("SELECT * FROM tecnicos WHERE telefono=? AND activo=1", (tel,)).fetchone()
    return ("tecnico", dict(t)) if t else (None, None)


def _linea_orden(o):
    return f"{o['numero']} · {o['estado']} · {o['servicio']} · {o['vehiculo']} · {o['tecnico'] or 'sin técnico'}"


def _cmd_ayuda(rol, tec, args):
    return AYUDA_ADMIN if rol == "admin" else AYUDA_TECNICO


def _cmd_ordenes(rol, tec, args):
    lista = orders.listar_abiertas(tec["id"] if rol == "tecnico" else None)
    return "\n".join(_linea_orden(o) for o in lista) or "No hay órdenes abiertas."


def _cmd_estado(rol, tec, args):
    if len(args) < 2:
        return "Uso: /estado GD-AAAAMMDD-001 proceso|calidad|listo|entregado|cancelada [nota]"
    numero = args[0].upper()
    o = orders.obtener(numero)
    if not o:
        raise ErrorNegocio(f"No existe la orden {numero}")
    if rol == "tecnico" and o["tecnico_id"] != tec["id"]:
        raise ErrorNegocio("Esa orden no está asignada a ti")
    estado, ini_nota = orders.normalizar_estado(args[1]), 2
    if estado is None and len(args) > 2:
        estado, ini_nota = orders.normalizar_estado(" ".join(args[1:3])), 3
    actor = f"tecnico:{tec['id']}" if rol == "tecnico" else "admin"
    o = orders.cambiar_estado(numero, estado or args[1], actor, " ".join(args[ini_nota:]))
    return f"✅ {o['numero']} ahora está en {o['estado']}."


def _cmd_agenda(rol, tec, args):
    fecha = datetime.strptime(args[0], "%Y-%m-%d").date() if args else settings.now().date()
    citas = scheduling.agenda_dia(fecha, tec["id"] if rol == "tecnico" else None)
    if not citas:
        return f"Sin citas el {fecha.isoformat()}."
    return "\n".join(
        f"#{c['id']} {hora_legible(datetime.fromisoformat(c['inicio']))} · {c['servicio']} · {c['vehiculo']} · "
        f"{c['cliente']}" + (f" · {c['tecnico']}" if rol == "admin" else "") for c in citas)


def _cmd_recibir(rol, tec, args):
    if len(args) != 1 or not args[0].isdigit():
        return "Uso: /recibir CITA_ID"
    o = orders.crear_orden(cita_id=int(args[0]), actor="admin")
    return f"✅ Orden {o['numero']} creada ({o['servicio']}, {o['vehiculo']}, {o['tecnico'] or 'sin técnico'})."


def _cmd_nueva(rol, tec, args):
    if len(args) < 2:
        return "Uso: /nueva PLACA SERVICIO [tecnico_id]. Servicios: " + ", ".join(s["codigo"] for s in settings.SERVICIOS)
    tecnico = int(args[2]) if len(args) > 2 and args[2].isdigit() else None
    o = orders.crear_orden(placa=args[0], servicio=args[1], tecnico_id=tecnico, actor="admin")
    return f"✅ Orden {o['numero']} creada ({o['servicio']}, {o['vehiculo']}, {o['tecnico'] or 'sin técnico'})."


def _cmd_asignar(rol, tec, args):
    if len(args) != 2 or not args[1].isdigit():
        return "Uso: /asignar GD-... tecnico_id"
    o = orders.asignar_tecnico(args[0], int(args[1]), "admin")
    return f"✅ {o['numero']} asignada a {o['tecnico']}."


def _cmd_recibo(rol, tec, args):
    if not args:
        return "Uso: /recibo GD-... VALOR [medio de pago]. Ej: /recibo GD-20261203-001 180000 nequi"
    valor = recibos.parsear_valor(args[1]) if len(args) > 1 else None
    if len(args) > 1 and valor is None:
        return "⚠️ Valor no válido. Ej: /recibo GD-20261203-001 180000 nequi"
    d, enviado = recibos.emitir(args[0], valor, " ".join(args[2:]))
    total = recibos.pesos(d["valor"])
    if enviado:
        return f"🧾 Recibo {d['numero']} por {total} enviado en PDF a {d['cliente'] or d['cliente_tel']}."
    return (f"🧾 Recibo {d['numero']} por {total} registrado, pero WhatsApp no lo entregó: el cliente debe haber "
            f"escrito en las últimas 24 h. Cuando escriba, puede pedir su recibo y el bot se lo envía.")


def _cmd_pausar(rol, tec, args):
    if not args:
        return "Uso: /pausar TEL [minutos] o /pausar todos [minutos]"
    minutos = int(args[1]) if len(args) > 1 and args[1].isdigit() else None
    if args[0].lower() == "todos":
        control.pausar(None, "pausa global", minutos)
        return "⏸️ Bot en pausa para TODOS los chats; recordatorios retenidos" + (f" por {minutos} min." if minutos else ". Usa /reanudar todos.")
    tel = normalize_phone(args[0])
    control.pausar(tel, "pausa manual", minutos)
    return f"⏸️ Chat {tel} en pausa" + (f" por {minutos} min." if minutos else ". Usa /reanudar para reactivarlo.")


def _cmd_reanudar(rol, tec, args):
    if not args:
        return "Uso: /reanudar TEL o /reanudar todos"
    destino = None if args[0].lower() == "todos" else args[0]
    return "▶️ Reanudado." if control.reanudar(destino) else "No había pausa activa para ese destino."


def _cmd_bloquear(rol, tec, args):
    if not args:
        return "Uso: /bloquear TEL [motivo]"
    control.bloquear(args[0], " ".join(args[1:]))
    return f"🚫 {normalize_phone(args[0])} bloqueado: no se le responde ni se le envía nada."


def _cmd_desbloquear(rol, tec, args):
    if not args:
        return "Uso: /desbloquear TEL"
    return "✅ Desbloqueado." if control.desbloquear(args[0]) else "Ese número no estaba bloqueado."


def _cmd_historial(rol, tec, args):
    if not args:
        return "Uso: /historial TEL [n]"
    n = int(args[1]) if len(args) > 1 and args[1].isdigit() else 10
    msgs = historial.ultimos(normalize_phone(args[0]), min(n, 30))
    if not msgs:
        return "Sin mensajes para ese número."
    return "\n".join(f"{m['creado_en'][5:16]} {'→' if m['direccion'] == 'saliente' else '←'} [{m['origen']}] {(m['texto'] or '')[:160]}"
                     for m in msgs)


def _cmd_control(rol, tec, args):
    e = control.estado()
    b = ", ".join(x["telefono"] for x in e["bloqueados"]) or "ninguno"
    p = ", ".join(f"{x['telefono']}" + (f" (hasta {x['hasta'][5:16]})" if x["hasta"] else "") for x in e["pausas"]) or "ninguna"
    return f"Bloqueados: {b}\nPausas: {p}"


COMANDOS = {
    "/ayuda": _cmd_ayuda, "/ordenes": _cmd_ordenes, "/estado": _cmd_estado, "/agenda": _cmd_agenda,
    "/recibir": _cmd_recibir, "/nueva": _cmd_nueva, "/asignar": _cmd_asignar, "/recibo": _cmd_recibo,
    "/pausar": _cmd_pausar,
    "/reanudar": _cmd_reanudar, "/bloquear": _cmd_bloquear, "/desbloquear": _cmd_desbloquear,
    "/historial": _cmd_historial, "/control": _cmd_control,
}
SOLO_ADMIN = {"/recibir", "/nueva", "/asignar", "/recibo", "/pausar", "/reanudar", "/bloquear", "/desbloquear",
              "/historial", "/control"}


def manejar(telefono, texto):
    """Devuelve la respuesta si el mensaje es un comando de un miembro del equipo; None si no aplica."""
    t = (texto or "").strip()
    if not t.startswith("/"):
        return None
    rol, tec = _rol(telefono)
    if not rol:
        return None
    partes = t.split()
    cmd, args = partes[0].lower(), partes[1:]
    if cmd not in COMANDOS:
        return "Comando no reconocido. Escribe /ayuda"
    if cmd in SOLO_ADMIN and rol != "admin":
        return "Ese comando es solo para administración."
    try:
        return COMANDOS[cmd](rol, tec, args)
    except ErrorNegocio as e:
        return f"⚠️ {e}"
    except ValueError:
        return "⚠️ Revisa el formato del comando (escribe /ayuda)."
    except Exception:
        log.exception("Error en comando %s", cmd)
        return "⚠️ Error interno ejecutando el comando."
