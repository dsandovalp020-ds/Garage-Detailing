from app import db, settings
from app.errors import ErrorNegocio
from app.services import notify
from app.services.common import nombre_servicio, primer_nombre, vehiculo_txt
from app.services.customers import normalizar_placa
from app.services.scheduling import buscar_servicio

ESTADOS = ["recibido", "en_proceso", "control_calidad", "listo", "entregado", "cancelada"]
TRANSICIONES = {
    "recibido": {"en_proceso", "cancelada"},
    "en_proceso": {"control_calidad", "cancelada"},
    "control_calidad": {"listo", "en_proceso"},
    "listo": {"entregado", "en_proceso"},
    "entregado": set(),
    "cancelada": set(),
}
ALIAS = {
    "recibido": "recibido", "proceso": "en_proceso", "en_proceso": "en_proceso", "en proceso": "en_proceso",
    "calidad": "control_calidad", "control": "control_calidad", "control_calidad": "control_calidad",
    "control calidad": "control_calidad", "listo": "listo", "terminado": "listo",
    "entregado": "entregado", "entregar": "entregado", "cancelada": "cancelada", "cancelar": "cancelada",
}
AVISAN_AL_CLIENTE = {"en_proceso": "cliente_orden_en_proceso", "listo": "cliente_orden_lista"}


def normalizar_estado(texto):
    return ALIAS.get((texto or "").strip().lower())


def _fila(c, numero):
    r = c.execute(
        """SELECT o.*, cl.nombre AS cliente, cl.telefono AS cliente_tel,
                  v.placa, v.marca, v.modelo, t.nombre AS tecnico, t.telefono AS tecnico_tel
           FROM ordenes o JOIN clientes cl ON cl.id=o.cliente_id JOIN vehiculos v ON v.id=o.vehiculo_id
           LEFT JOIN tecnicos t ON t.id=o.tecnico_id WHERE o.numero=?""", (numero.upper(),)).fetchone()
    if not r:
        return None
    d = dict(r)
    d.update(servicio_codigo=r["servicio"], servicio=nombre_servicio(r["servicio"]),
             nombre=primer_nombre(r["cliente"]), vehiculo=vehiculo_txt(r))
    return d


def obtener(numero):
    with db.conn() as c:
        return _fila(c, numero)


def _siguiente_numero(c):
    prefijo = f"GD-{settings.now():%Y%m%d}-"
    n = c.execute("SELECT COUNT(*) n FROM ordenes WHERE numero LIKE ?", (prefijo + "%",)).fetchone()["n"]
    return f"{prefijo}{n + 1:03d}"


def _tecnico_activo(c, tecnico_id):
    t = c.execute("SELECT * FROM tecnicos WHERE id=? AND activo=1", (tecnico_id,)).fetchone()
    if not t:
        raise ErrorNegocio(f"El técnico {tecnico_id} no existe o está inactivo")
    return t


def crear_orden(*, cita_id=None, placa=None, servicio=None, tecnico_id=None, notas="", actor="staff"):
    ahora = settings.iso(settings.now())
    with db.tx() as c:
        if cita_id:
            cita = c.execute("SELECT * FROM citas WHERE id=?", (cita_id,)).fetchone()
            if not cita:
                raise ErrorNegocio("No existe esa cita")
            if cita["estado"] != "programada":
                raise ErrorNegocio(f"La cita está {cita['estado']}")
            cliente_id, vehiculo_id = cita["cliente_id"], cita["vehiculo_id"]
            servicio_cod, tecnico = cita["servicio"], cita["tecnico_id"]
        else:
            veh = c.execute("SELECT * FROM vehiculos WHERE placa=?", (normalizar_placa(placa),)).fetchall()
            if not veh:
                raise ErrorNegocio("No hay un vehículo registrado con esa placa; el cliente debe registrarlo por WhatsApp")
            if len(veh) > 1:
                raise ErrorNegocio("Hay más de un vehículo con esa placa; usa /recibir con la cita")
            cliente_id, vehiculo_id = veh[0]["cliente_id"], veh[0]["id"]
            servicio_cod = buscar_servicio(servicio)["codigo"]
            tecnico = tecnico_id
            if tecnico:
                _tecnico_activo(c, tecnico)
        numero = _siguiente_numero(c)
        orden_id = c.execute(
            """INSERT INTO ordenes(numero, cita_id, cliente_id, vehiculo_id, tecnico_id, servicio, notas, creado_en, actualizado_en)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (numero, cita_id, cliente_id, vehiculo_id, tecnico, servicio_cod, notas, ahora, ahora)).lastrowid
        c.execute("INSERT INTO historial_estados(orden_id, estado_anterior, estado_nuevo, actor, nota, creado_en) VALUES(?,?,?,?,?,?)",
                  (orden_id, None, "recibido", actor, "Orden creada", ahora))
        if cita_id:
            c.execute("UPDATE citas SET estado='atendida' WHERE id=?", (cita_id,))
            c.execute("UPDATE recordatorios SET estado='cancelado' WHERE cita_id=? AND estado='pendiente'", (cita_id,))
        datos = _fila(c, numero)
    notify.enviar_evento(datos["cliente_tel"], "cliente_orden_recibida", datos)
    if datos["tecnico_id"]:
        notify.enviar_evento(datos["tecnico_tel"], "tecnico_orden_asignada", datos)
    return datos


def cambiar_estado(numero, estado, actor, nota=""):
    nuevo = normalizar_estado(estado)
    if not nuevo:
        raise ErrorNegocio("Estado no válido. Usa: proceso, calidad, listo, entregado o cancelada")
    ahora = settings.iso(settings.now())
    with db.tx() as c:
        o = c.execute("SELECT * FROM ordenes WHERE numero=?", (numero.upper(),)).fetchone()
        if not o:
            raise ErrorNegocio(f"No existe la orden {numero}")
        if nuevo == o["estado"]:
            raise ErrorNegocio(f"La orden ya está en {nuevo}")
        if nuevo not in TRANSICIONES[o["estado"]]:
            permitidos = ", ".join(sorted(TRANSICIONES[o["estado"]])) or "ninguno (estado final)"
            raise ErrorNegocio(f"No se puede pasar de {o['estado']} a {nuevo}. Permitidos: {permitidos}")
        c.execute("UPDATE ordenes SET estado=?, actualizado_en=? WHERE id=?", (nuevo, ahora, o["id"]))
        c.execute("INSERT INTO historial_estados(orden_id, estado_anterior, estado_nuevo, actor, nota, creado_en) VALUES(?,?,?,?,?,?)",
                  (o["id"], o["estado"], nuevo, actor, nota, ahora))
        datos = _fila(c, numero)
    if nuevo in AVISAN_AL_CLIENTE:
        notify.enviar_evento(datos["cliente_tel"], AVISAN_AL_CLIENTE[nuevo], datos)
    return datos


def asignar_tecnico(numero, tecnico_id, actor):
    ahora = settings.iso(settings.now())
    with db.tx() as c:
        o = c.execute("SELECT * FROM ordenes WHERE numero=?", (numero.upper(),)).fetchone()
        if not o:
            raise ErrorNegocio(f"No existe la orden {numero}")
        if o["estado"] in ("entregado", "cancelada"):
            raise ErrorNegocio("La orden ya está cerrada")
        t = _tecnico_activo(c, tecnico_id)
        c.execute("UPDATE ordenes SET tecnico_id=?, actualizado_en=? WHERE id=?", (tecnico_id, ahora, o["id"]))
        c.execute("INSERT INTO historial_estados(orden_id, estado_anterior, estado_nuevo, actor, nota, creado_en) VALUES(?,?,?,?,?,?)",
                  (o["id"], o["estado"], o["estado"], actor, f"Asignada a {t['nombre']}", ahora))
        datos = _fila(c, numero)
    notify.enviar_evento(datos["tecnico_tel"], "tecnico_orden_asignada", datos)
    return datos


def listar_abiertas(tecnico_id=None):
    q = "SELECT numero FROM ordenes WHERE estado NOT IN ('entregado','cancelada')"
    args = []
    if tecnico_id:
        q += " AND tecnico_id=?"
        args.append(tecnico_id)
    with db.conn() as c:
        return [_fila(c, r["numero"]) for r in c.execute(q + " ORDER BY id", args)]


def listar_del_cliente(cliente_id):
    with db.conn() as c:
        nums = [r["numero"] for r in c.execute(
            "SELECT numero FROM ordenes WHERE cliente_id=? AND estado NOT IN ('entregado','cancelada') ORDER BY id",
            (cliente_id,))]
        return [_fila(c, n) for n in nums]


def historial_orden(numero):
    with db.conn() as c:
        return [dict(r) for r in c.execute(
            """SELECT h.* FROM historial_estados h JOIN ordenes o ON o.id=h.orden_id
               WHERE o.numero=? ORDER BY h.id""", (numero.upper(),))]
