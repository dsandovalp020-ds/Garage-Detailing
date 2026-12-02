from datetime import date, datetime, time, timedelta

from app import db, settings
from app.errors import ErrorNegocio
from app.services import notify
from app.services.common import nombre_servicio, primer_nombre, vehiculo_txt
from app.utils import fecha_legible, hora_legible

DIAS_KEY = ["lun", "mar", "mie", "jue", "vie", "sab", "dom"]


def listar_servicios():
    return [dict(s) for s in settings.SERVICIOS]


def buscar_servicio(texto):
    t = (texto or "").strip().lower()
    for s in settings.SERVICIOS:
        if t in (s["codigo"].lower(), s["nombre"].lower()):
            return s
    raise ErrorNegocio(f"El servicio '{texto}' no existe. Disponibles: "
                       + ", ".join(s["codigo"] for s in settings.SERVICIOS))


def _horario(d):
    h = settings.TALLER["horario"].get(DIAS_KEY[d.weekday()])
    if not h:
        return None
    return (datetime.combine(d, time.fromisoformat(h[0])), datetime.combine(d, time.fromisoformat(h[1])))


def _tecnicos_libres(c, ini, fin):
    ocupados = {r["tecnico_id"] for r in c.execute(
        "SELECT tecnico_id FROM citas WHERE estado='programada' AND inicio < ? AND fin > ?",
        (settings.iso(fin), settings.iso(ini)))}
    return [r["id"] for r in c.execute("SELECT id FROM tecnicos WHERE activo=1 ORDER BY id")
            if r["id"] not in ocupados]


def disponibilidad(servicio, fecha, limite=16):
    s = buscar_servicio(servicio)
    dur = timedelta(minutes=s["duracion_min"])
    res = {"servicio": s["codigo"], "duracion_min": s["duracion_min"], "fecha": fecha.isoformat(), "horas": []}
    h = _horario(fecha)
    if not h:
        res["cerrado"] = True
        return res
    apertura, cierre = h
    paso = timedelta(minutes=settings.TALLER["paso_min"])
    minimo = settings.now() + timedelta(minutes=settings.TALLER["anticipacion_min"])
    horas = []
    with db.conn() as c:
        t = apertura
        while t + dur <= cierre:
            if t >= minimo and _tecnicos_libres(c, t, t + dur):
                horas.append(t.strftime("%H:%M"))
            t += paso
    res["horas"] = horas[:limite]
    if len(horas) > limite:
        res["hay_mas_horas"] = True
    return res


def datos_cita(c, cita_id):
    r = c.execute(
        """SELECT ci.*, cl.nombre AS cliente, cl.telefono AS cliente_tel,
                  v.placa, v.marca, v.modelo, t.nombre AS tecnico, t.telefono AS tecnico_tel
           FROM citas ci JOIN clientes cl ON cl.id=ci.cliente_id
           JOIN vehiculos v ON v.id=ci.vehiculo_id JOIN tecnicos t ON t.id=ci.tecnico_id
           WHERE ci.id=?""", (cita_id,)).fetchone()
    if not r:
        return None
    ini = datetime.fromisoformat(r["inicio"])
    d = dict(r)
    d.update(cita_id=r["id"], servicio_codigo=r["servicio"], servicio=nombre_servicio(r["servicio"]),
             nombre=primer_nombre(r["cliente"]), fecha=fecha_legible(ini), hora=hora_legible(ini),
             vehiculo=vehiculo_txt(r))
    return d


def agendar(cliente_id, vehiculo_id, servicio, inicio):
    s = buscar_servicio(servicio)
    inicio = inicio.replace(second=0, microsecond=0)
    fin = inicio + timedelta(minutes=s["duracion_min"])
    ahora = settings.now()
    anticipacion = settings.TALLER["anticipacion_min"]
    if inicio < ahora + timedelta(minutes=anticipacion):
        raise ErrorNegocio(f"Esa hora ya no está disponible (se agenda con al menos {anticipacion} min de anticipación)")
    h = _horario(inicio.date())
    if not h:
        raise ErrorNegocio("El taller no atiende ese día")
    apertura, cierre = h
    if inicio < apertura or fin > cierre or ((inicio - apertura).total_seconds() / 60) % settings.TALLER["paso_min"]:
        raise ErrorNegocio("Hora fuera de horario o no válida. Usa una de las horas de consultar_disponibilidad")
    with db.tx() as c:
        if not c.execute("SELECT 1 FROM vehiculos WHERE id=? AND cliente_id=?", (vehiculo_id, cliente_id)).fetchone():
            raise ErrorNegocio("Ese vehículo no está registrado para este cliente")
        if c.execute("SELECT 1 FROM citas WHERE vehiculo_id=? AND estado='programada' AND inicio < ? AND fin > ?",
                     (vehiculo_id, settings.iso(fin), settings.iso(inicio))).fetchone():
            raise ErrorNegocio("Ese vehículo ya tiene una cita en ese horario")
        libres = _tecnicos_libres(c, inicio, fin)
        if not libres:
            raise ErrorNegocio("No hay técnicos disponibles a esa hora")
        carga = {r["tecnico_id"]: r["n"] for r in c.execute(
            "SELECT tecnico_id, COUNT(*) n FROM citas WHERE estado='programada' AND substr(inicio,1,10)=? GROUP BY tecnico_id",
            (inicio.strftime("%Y-%m-%d"),))}
        tecnico_id = min(libres, key=lambda t: (carga.get(t, 0), t))  # el menos cargado ese día
        cita_id = c.execute(
            """INSERT INTO citas(cliente_id, vehiculo_id, tecnico_id, servicio, inicio, fin, creado_en)
               VALUES(?,?,?,?,?,?,?)""",
            (cliente_id, vehiculo_id, tecnico_id, s["codigo"], settings.iso(inicio), settings.iso(fin),
             settings.iso(ahora))).lastrowid
        for tipo, minutos in settings.TALLER["recordatorios"]:
            cuando = inicio - timedelta(minutes=minutos)
            if cuando > ahora:  # si la cita queda más cerca que el recordatorio, ese recordatorio se omite
                c.execute("INSERT INTO recordatorios(cita_id, tipo, enviar_en) VALUES(?,?,?)",
                          (cita_id, tipo, settings.iso(cuando)))
        datos = datos_cita(c, cita_id)
    notify.enviar_evento(datos["tecnico_tel"], "tecnico_cita_nueva", datos)
    return datos


def cancelar_cita(cita_id, cliente_id=None):
    with db.tx() as c:
        cita = c.execute("SELECT * FROM citas WHERE id=?", (cita_id,)).fetchone()
        if not cita or (cliente_id is not None and cita["cliente_id"] != cliente_id):
            raise ErrorNegocio("No encontré esa cita")
        if cita["estado"] != "programada":
            raise ErrorNegocio(f"La cita ya está {cita['estado']}")
        c.execute("UPDATE citas SET estado='cancelada' WHERE id=?", (cita_id,))
        c.execute("UPDATE recordatorios SET estado='cancelado' WHERE cita_id=? AND estado='pendiente'", (cita_id,))
        datos = datos_cita(c, cita_id)
    notify.enviar_evento(datos["tecnico_tel"], "tecnico_cita_cancelada", datos)
    return datos


def listar_citas_cliente(cliente_id):
    with db.conn() as c:
        ids = [r["id"] for r in c.execute(
            "SELECT id FROM citas WHERE cliente_id=? AND estado='programada' AND inicio >= ? ORDER BY inicio",
            (cliente_id, settings.iso(settings.now())))]
        return [datos_cita(c, i) for i in ids]


def agenda_dia(fecha, tecnico_id=None):
    ini, fin = f"{fecha.isoformat()} 00:00:00", f"{fecha.isoformat()} 23:59:59"
    with db.conn() as c:
        q = "SELECT id FROM citas WHERE estado='programada' AND inicio BETWEEN ? AND ?"
        args = [ini, fin]
        if tecnico_id:
            q += " AND tecnico_id=?"
            args.append(tecnico_id)
        ids = [r["id"] for r in c.execute(q + " ORDER BY inicio", args)]
        return [datos_cita(c, i) for i in ids]
