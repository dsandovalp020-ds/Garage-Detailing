from app import settings


def nombre_servicio(codigo):
    for s in settings.SERVICIOS:
        if s["codigo"] == codigo:
            return s["nombre"]
    return codigo


def vehiculo_txt(r):
    base = " ".join(x for x in (r["marca"], r["modelo"]) if x)
    return f"{base} ({r['placa']})".strip()


def primer_nombre(nombre):
    return ((nombre or "").split() or ["cliente"])[0]
