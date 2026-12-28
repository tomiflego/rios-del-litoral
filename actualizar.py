"""Baja alturas, pronósticos y caudales y escribe datos.js y causas.js, la copia que la web muestra si no logra consultar en vivo.
Uso: python actualizar.py      (solo necesita el paquete requests)
Fuentes: INA (alerta.ina.gob.ar) y Visor Río Paraguay (rio-paraguay.github.io, CC BY 4.0, con datos de DMH y otros)."""
import json, os, sys, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import requests

AQ = os.path.dirname(os.path.abspath(__file__))
B = "https://alerta.ina.gob.ar/a5"
V = "https://rio-paraguay.github.io/data/"
HOY = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)
DESDE = str((HOY - dt.timedelta(days=62)).date())
HASTA = str((HOY + dt.timedelta(days=1)).date())
# De aguas arriba hacia abajo. Un número es la serie del INA; un texto, la estación paraguaya.
PY = ["bahia-negra", "fuerte-olimpo", "isla-margarita", "vallemi", "concepcion", "puerto-antequera", "rosario", "asuncion",
      55, "villeta", "alberdi", 57, "pilar", 58, "humaita", 59]
PR = [9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 33, 34, 35, 36, 37, 38, 40, 41]
NOMBRES = {11: "Eldorado", 33: "San Lorenzo", 57: "Formosa", 59: "Isla del Cerrito", "rosario": "Rosario (Paraguay)"}
PRON = {289: {1540: 19, 1542: 30, 3408: 29, 3412: 34, 3523: 20, 3524: 23, 3526: 24, 3527: 26}, 312: {1525: 55, 3127: 57}}
CAUDAL = [(937, "Yacyretá, caudal que sale", "Paraná, aguas arriba de Corrientes"), (857, "Iguazú", "Afluente del Paraná en Misiones"), (868, "Corrientes", "Paraná, ya con el Paraguay sumado")]


def get(u, **p):
    for k in range(3):
        try:
            r = requests.get(u, params=p, timeout=40)
            r.raise_for_status()
            return r
        except Exception as e:
            err = e
    raise err


def dia(t):  # hora UTC del INA -> día en Argentina
    return str((dt.datetime.fromisoformat(t[:19]) - dt.timedelta(hours=3)).date())


OBS = {}


def cargar():  # una sola consulta al INA para todas las series
    ids = [k for k in PY + PR if isinstance(k, int)] + [c[0] for c in CAUDAL]
    j = get(f"{B}/obs/puntual/observaciones", series_id=",".join(map(str, ids)), timestart=DESDE, timeend=HASTA).json()
    for x in sorted(j, key=lambda x: x["timestart"]):
        if x["valor"] is not None:
            OBS.setdefault(x["series_id"], {})[dia(x["timestart"])] = round(float(x["valor"]), 2)


def obs(i):
    return sorted(OBS.get(i, {}).items())


def resumen(filas):  # historia de las estaciones paraguayas, desde su propio archivo
    v = [(f, float(n)) for f, n in filas]
    am = {}
    for f, n in v:
        y = int(f[:4]) + (int(f[5:7]) >= 9)
        c = am.setdefault(y, [0, -99, ""])
        c[0] += 1
        if n > c[1]:
            c[1:] = [n, f]
    ac = HOY.year + (HOY.month >= 9)
    o = sorted(n for f, n in v if f < str(HOY.year))
    q = [round(o[min(len(o) - 1, int(k / 50 * (len(o) - 1)))], 2) for k in range(51)] if len(o) > 2500 else []
    return dict(d=v[0][0][:4], am=[[y, m, f] for y, (c, m, f) in am.items() if c >= 200 and y < ac], q=q, mes=[])


def puerto(k, hist, est, vis):
    rio = "py" if k in PY else "pr"
    if isinstance(k, int):
        e = est.get(k) or get(f"{B}/obs/puntual/series/{k}").json()["estacion"]
        lo, la = e["geom"]["coordinates"]
        r = dict(id=str(k), n=NOMBRES.get(k, e["nombre"]), rio=rio, la=la, lo=lo, al=e["nivel_alerta"], ev=e["nivel_evacuacion"], ba=e["nivel_aguas_bajas"], o=obs(k), h=hist.get(str(k)))
        if k == 57:
            r["rec"] = [10.73, "1983", "según registros citados por la prensa; la serie del INA empieza en 2006"]
        return r
    e = vis[k]
    f = [x.split(",") for x in get(V + k + ".csv").text.split()[1:]]
    f = [x[:2] for x in f if len(x) > 1 and x[1]]
    return dict(id=k, n=NOMBRES.get(k, e["nombre"]), rio=rio, la=e["lat"], lo=e["lon"], est=e.get("estado"), o=[(a, round(float(b), 2)) for a, b in f if a >= DESDE], h=resumen(f))


def pronostico(c):
    j = get(f"{B}/sim/calibrados/{c}/corridas/last", includeProno="true").json()
    s = {}
    for k in j["series"]:
        if k["series_id"] not in PRON[c]:
            continue
        d = {}
        for x in k["pronosticos"]:
            d.setdefault(dia(x["timestart"]), {})[x["qualifier"]] = round(float(x["valor"]), 2)
        s[str(PRON[c][k["series_id"]])] = dict(e=j["forecast_date"][:10], p=[[f, v.get("main", v.get("medio")), v.get("inferior"), v.get("superior")] for f, v in sorted(d.items())])
    return s


def main():
    hist = json.load(open(os.path.join(AQ, "herramientas", "historia.json"), encoding="utf8"))
    vis = {e["slug"]: e for e in get(V + "estaciones.json").json()["estaciones"]}
    est = {e["id"]: e for e in get(f"{B}/obs/puntual/estaciones", tabla="alturas_prefe").json()}
    cargar()
    fallas = []

    def seguro(f, *a):
        try:
            return f(*a)
        except Exception as e:
            fallas.append(f"{a[0]}: {e!r}"[:120])

    with ThreadPoolExecutor(8) as ex:
        P = [x for x in ex.map(lambda k: seguro(puerto, k, hist, est, vis), PY + PR) if x and x["o"]]
        Q = [dict(id=i, n=n, t=t, o=o) for (i, n, t), o in zip(CAUDAL, ex.map(lambda c: seguro(obs, c[0]), CAUDAL)) if o]
        R = {k: v for r in ex.map(lambda c: seguro(pronostico, c), PRON) if r for k, v in r.items()}
    if len(P) < 35:  # si falla casi todo no se pisa la copia anterior
        sys.exit(f"Solo respondieron {len(P)} puertos: no se cambió datos.js. {fallas}")
    d = dict(generado=HOY.strftime("%Y-%m-%dT%H:%M"), puertos=P, pron=R, caudal=Q, mapaPron=PRON)
    p = os.path.join(AQ, "datos.js")
    with open(p + ".tmp", "w", encoding="utf8") as f:
        f.write("const DATOS=" + json.dumps(d, ensure_ascii=False, separators=(",", ":")) + ";")
    os.replace(p + ".tmp", p)
    print(f"{len(P)} puertos, {len(R)} pronósticos, {len(Q)} caudales, {os.path.getsize(p) // 1024} KB. Último dato: {max(x['o'][-1][0] for x in P)}")
    print("Fallas:", fallas or "ninguna")
    try:  # lluvia, represas y altura estimada; si falla queda la copia anterior
        import causas
        causas.main()
    except Exception as e:
        sys.exit(f"causas.js no se actualizó: {e!r}")


if __name__ == "__main__":
    main()
