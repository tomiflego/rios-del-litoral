"""Arma causas.js: lluvia por cuenca, represas, agua que llega y altura estimada. Lo llama actualizar.py; también corre solo: python causas.py
Fuentes: NASA POWER (lluvia), Open-Meteo (días que faltan y pronóstico), ONS de Brasil (represas), INA (caudales y alturas), Visor Río Paraguay (alturas).
La altura estimada es un cálculo propio y grueso: no es un pronóstico oficial."""
import csv, io, json, os, sys, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import requests

AQ = os.path.dirname(os.path.abspath(__file__))
HOY = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)).date()
DD = lambda n: HOY - dt.timedelta(days=n)
ND = 100  # días que se bajan
INA = [857, 936, 937, 868, 904, 906, 6697, 36859, 9, 14, 19, 20, 55, 57, 58]
VIS = ["asuncion", "concepcion", "vallemi"]
REP = ["PORTO PRIMAVERA", "ROSANA", "ITAIPU", "SALTO CAXIAS", "BAIXO IGUACU"]
AV = []


def get(u, k=3, **a):
    for i in range(k):
        try:
            r = requests.get(u, timeout=60, **a)
            r.raise_for_status()
            return r
        except Exception as e:
            err = e
            time.sleep(1 + i)
    raise err


def media(x):
    x = [v for v in x if v is not None]
    return sum(x) / len(x) if x else None


def lluvia(B):
    """mm por día y por cuenca. Devuelve {cuenca: {fecha: mm}}, el último día de la NASA y la lluvia prevista."""
    al = [(i, p) for i, c in B["cuencas"].items() for p in c["pts"]]

    def nasa(a):
        j = get("https://power.larc.nasa.gov/api/temporal/daily/point", params=dict(parameters="PRECTOTCORR", community="AG", longitude=a[1][0], latitude=a[1][1], start=f"{DD(ND):%Y%m%d}", end=f"{HOY:%Y%m%d}", format="JSON"))
        return {f"{k[:4]}-{k[4:6]}-{k[6:]}": (v if v > -900 else None) for k, v in j.json()["properties"]["parameter"]["PRECTOTCORR"].items()}

    with ThreadPoolExecutor(6) as ex:
        R = list(ex.map(nasa, al))
    S = {}
    for i in B["cuencas"]:
        q = [r for (n, _), r in zip(al, R) if n == i]
        S[i] = {f: media([r.get(f) for r in q]) for f in q[0] if sum(r.get(f) is not None for r in q) >= .7 * len(q)}
    fin = min(max(s) for s in S.values())
    S = {i: {f: v for f, v in s.items() if f <= fin} for i, s in S.items()}
    F = {}
    try:
        j = get("https://api.open-meteo.com/v1/forecast", params=dict(latitude=",".join(str(p[1]) for _, p in al), longitude=",".join(str(p[0]) for _, p in al), daily="precipitation_sum", past_days=10, forecast_days=11, timezone="America/Argentina/Buenos_Aires")).json()
        for i in B["cuencas"]:
            q = [dict(zip(r["daily"]["time"], r["daily"]["precipitation_sum"])) for (n, _), r in zip(al, j) if n == i]
            for f in q[0]:
                v = media([r[f] for r in q])
                if v is None:
                    continue
                if fin < f < str(HOY):
                    S[i][f] = v
                elif f >= str(HOY):
                    F.setdefault(i, {})[f] = v
    except Exception as e:
        AV.append(f"Open-Meteo: {e!r}"[:120])
    return S, fin, F


def ventana(h, a, b):
    """Suma histórica de lluvia entre las mismas fechas, un valor por año (1991 a 2025)."""
    o = []
    for y in range(1991, 2026):
        d = y - b.year
        try:
            i, k = (a.replace(year=a.year + d) - dt.date(1991, 1, 1)).days, (b.replace(year=y) - dt.date(1991, 1, 1)).days
        except ValueError:
            i, k = (a.replace(year=a.year + d, day=28) - dt.date(1991, 1, 1)).days, (b.replace(year=y, day=28) - dt.date(1991, 1, 1)).days
        if i >= 0 and k < len(h):
            o.append(sum(h[i:k + 1]) / 10)
    return o


def estadistica(h, mm, a, b):
    o = ventana(h, a, b)
    m = sum(o) / len(o)
    s = (sum((x - m) ** 2 for x in o) / (len(o) - 1)) ** .5
    return dict(mm=round(mm), n=round(m), s=round(s), pct=round(mm / m * 100), z=round((mm - m) / s, 1), r=sum(x > mm for x in o) + 1, de=len(o) + 1)


def represas():
    """Represas de Brasil: ONS. Se baja solo el final del archivo del año."""
    X = {}
    for y in ([HOY.year - 1] if HOY.timetuple().tm_yday < ND else []) + [HOY.year]:
        u = f"https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/dados_hidrologicos_di/DADOS_HIDROLOGICOS_RES_{y}.csv"
        try:
            n = int(requests.head(u, timeout=30).headers["Content-Length"])
            cab = get(u, headers={"Range": "bytes=0-3000"}).content.decode("utf-8-sig", "replace").splitlines()[0]
            t = get(u, headers={"Range": f"bytes={max(0, n - 3_600_000)}-{n - 1}"}).content.decode("utf-8", "replace").split("\n", 1)[1]
        except Exception as e:
            if y == HOY.year and HOY.timetuple().tm_yday > 5:
                raise
            AV.append(f"ONS {y}: {e!r}"[:120])
            continue
        for r in csv.DictReader(io.StringIO(cab + "\n" + t), delimiter=";"):
            r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
            f = r["din_instante"][:10]
            if f >= str(DD(ND)):
                g = lambda k: float(r[k]) if r.get(k) not in (None, "", "nan") else None
                X.setdefault(r["nom_reservatorio"], {})[f] = [g("val_vazaoafluente"), g("val_vazaodefluente"), g("val_vazaovertida"), g("val_volumeutilcon")]
    return X


def ina():
    o = {}
    for x in get("https://alerta.ina.gob.ar/a5/obs/puntual/observaciones", params=dict(series_id=",".join(map(str, INA)), timestart=str(DD(ND)), timeend=str(HOY + dt.timedelta(days=1)))).json():
        if x["valor"] is not None:
            f = str((dt.datetime.fromisoformat(x["timestart"][:19]) - dt.timedelta(hours=3)).date())
            o.setdefault(x["series_id"], {}).setdefault(f, []).append(float(x["valor"]))
    return {str(k): {f: sum(v) / len(v) for f, v in s.items() if f <= str(HOY)} for k, s in o.items()}


def visor(k):
    f = [x.split(",") for x in get(f"https://rio-paraguay.github.io/data/{k}.csv").text.split()[1:]]
    return {x[0]: float(x[1]) for x in f if len(x) > 1 and x[1] and x[0] >= str(DD(ND))}


def ina_formosa():
    """Pronóstico del INA para Puerto Formosa: {fecha: m}. Si falla, queda solo el cálculo propio."""
    try:
        j = get("https://alerta.ina.gob.ar/a5/sim/calibrados/312/corridas/last", params=dict(includeProno="true")).json()
        if j["forecast_date"][:10] < str(DD(2)):
            raise ValueError("corrida vieja: " + j["forecast_date"][:10])
        return {x["timestart"][:10]: float(x["valor"]) for z in j["series"] if z["series_id"] == 3127 for x in z["pronosticos"] if x["qualifier"] == "main"}
    except Exception as e:
        AV.append(f"INA Formosa: {e!r}"[:120])
        return {}


def relleno(s, f, n=3):
    """Valor del día f; si falta, interpola o repite el último, hasta n días."""
    d = dt.date.fromisoformat(f)
    v = lambda k: s.get(str(d + dt.timedelta(days=k)))
    if v(0) is not None:
        return v(0)
    a = next((k for k in range(1, n + 1) if v(-k) is not None), None)
    b = next((k for k in range(1, n + 1) if v(k) is not None), None)
    if a and b:
        return v(-a) + (v(b) - v(-a)) * a / (a + b)
    return v(-a) if a else None


def normal(m, f):
    """Normal para la fecha, interpolando entre los promedios de cada mes."""
    d = dt.date.fromisoformat(str(f))
    x = (d.day - 15) / 30
    i, j = d.month - 1, (d.month - 1 + (11 if x < 0 else 1)) % 12
    return m[i] * (1 - abs(x)) + m[j] * abs(x)


def alturas(B, S, X, Q, F):
    """Altura a 1, 3 y 5 días con los coeficientes de causas_base.json. Más lejos no se publica: el error crece mucho.
    En Formosa se promedia con el pronóstico del INA."""
    ser = {"ita": {f: v[1] for f, v in X["ITAIPU"].items()}, "pp": {f: v[1] for f, v in X["PORTO PRIMAVERA"].items()}, "igu": Q["857"], "yin": Q["936"], "yout": Q["937"]}
    esc = {k: 1e4 for k in ser}
    ser.update({"h" + k: v for k, v in Q.items()})

    def var(n, f, z):
        atras = lambda k: str(dt.date.fromisoformat(f) - dt.timedelta(days=k))
        for c, op in (("@", lambda a, k: var(a, atras(k), z)), ("~", lambda a, k: var(a, f, z) - var(a, atras(k), z))):
            if c in n:
                a, k = n.split(c)
                return op(a, int(k))
        if "_" in n:
            i, k = n.split("_")
            a, b = {"3": (0, 3), "10": (3, 10), "30": (10, 30)}[k]
            return sum(z.get(i, {}).get(atras(q), 0) for q in range(a, b)) / 100
        v = relleno(ser[n], f)
        if v is None:
            raise ValueError(f"falta {n} del {f}")
        return v / esc.get(n, 1)

    ll = {**S.get("pym", {}), **F.get("pym", {})}

    def lluvia_pym(n, f, k):
        """Lluvia en el Paraguay medio: caída en los últimos 10 días (ll) o prevista hasta un día antes de la fecha estimada (fu)."""
        d = dt.date.fromisoformat(f)
        return sum(ll.get(str(d + dt.timedelta(days=q)), 0) for q in (range(-9, 1) if n == "ll" else range(1, max(1, k - 1) + 1))) / 100

    o = {}
    for t, m in B["modelo"].items():
        try:
            f = max(Q[t])
            h = Q[t][f]
            r, p = [], 0
            if h > m.get("alto", {}).get("desde", 99):  # Formosa con el río alto: ajuste con las crecidas de 2006 a 2026
                m = m["alto"]
            otro = ina_formosa() if t == "57" else {}
            for k, c in m["k"].items():
                if int(k) > 5:
                    continue
                x = [lluvia_pym(n, f, int(k)) if n in ("ll", "fu") else var(n, f, S) for n in m["v"]]
                p = max(p, c["p"])
                d, v = str(dt.date.fromisoformat(f) + dt.timedelta(days=int(k))), h + c["c"] + sum(a * b for a, b in zip(c["b"], x))
                if d in otro:
                    v = (v + otro[d]) / 2
                r.append([d, round(v, 2), p, c["e"], c["q"], c["ev"], c["evq"]])
            o[t] = dict(f=f, h=round(h, 2), p=r, ina=bool(otro))
        except Exception as e:
            AV.append(f"altura {t}: {e!r}"[:120])
    return o


def main():
    B = json.load(open(os.path.join(AQ, "herramientas", "causas_base.json"), encoding="utf8"))
    with ThreadPoolExecutor(4) as ex:
        a, b, c, d = ex.submit(lluvia, B), ex.submit(represas), ex.submit(ina), {k: ex.submit(visor, k) for k in VIS}
        (S, fin, F), X, Q = a.result(), b.result(), c.result()
        Q.update({k: v.result() for k, v in d.items()})
    ayer = dt.date.fromisoformat(max(max(s) for s in S.values()))
    PER = [["30 días", ayer - dt.timedelta(days=29), ayer], ["60 días", ayer - dt.timedelta(days=59), ayer], ["90 días", ayer - dt.timedelta(days=89), ayer]]
    cu = {}
    for i, k in B["cuencas"].items():
        s = S[i]
        suma = lambda a, b: sum(v for f, v in s.items() if str(a) <= f <= str(b))
        e = [estadistica(k["h"], suma(a, b), a, b) for _, a, b in PER]
        ac = []
        for n in range(0, 90, 3):  # lluvia acumulada: este año y lo habitual (percentiles 10, 50 y 90)
            a, b = PER[2][1], PER[2][1] + dt.timedelta(days=n + 2)
            o = sorted(ventana(k["h"], a, b))
            ac.append([str(b), round(suma(a, b)), *(round(o[int(q * (len(o) - 1))]) for q in (.1, .5, .9))])
        pr = F.get(i, {})
        g = sorted(pr)[:7]
        cu[i] = dict(n=k["n"], km2=k["km2"], e=e, ac=ac, pr=[round(sum(pr[f] for f in g)), round(media(ventana(k["h"], dt.date.fromisoformat(g[0]), dt.date.fromisoformat(g[-1]))))] if len(g) == 7 else None, g=B["geo"][i])
    # represas
    des = str(DD(60))
    km3 = lambda x: sum(x) * 86400 / 1e9
    rp = []
    for n in REP:
        x = {f: v for f, v in X[n].items() if v[0] is not None and v[1] is not None and f >= des}
        u = max(x)
        rp.append(dict(id=n, u=u, o=[[f, *(round(q or 0) for q in x[f][:3])] for f in sorted(x)], n=round(normal(B["represa"][n], u)), vol=B["vol"].get(n), ent=round(km3([v[0] for v in x.values()]), 1), ret=round(km3([v[0] - v[1] for v in x.values()]), 2)))
    y = sorted(set(Q["936"]) & set(Q["937"]))
    y = [f for f in y if f >= des]
    rp.append(dict(id="YACYRETA", u=y[-1], o=[[f, round(Q["936"][f]), round(Q["937"][f]), None] for f in y], n=round(normal(B["caudal"]["937"], y[-1])), vol=None, ent=round(km3([Q["936"][f] for f in y]), 1), ret=round(km3([Q["936"][f] - Q["937"][f] for f in y]), 2)))
    # reserva de los embalses grandes, aguas arriba de Itaipú y en el Iguazú
    ig = {"G. B. MUNHOZ", "SEGREDO", "SALTO SANTIAGO", "SALTO OSORIO", "GOV JAYME CANET JR"}
    res = []
    for nom, fl in (("Norte (Grande, Paranaíba, Tietê y Paranapanema)", lambda n: n not in ig), ("Iguazú", lambda n: n in ig)):
        t = u = a = 0
        for n, (vm, vu) in B["vol"].items():
            if n in ("ITAIPU", "PORTO PRIMAVERA", "ROSANA", "JUPIA") or not fl(n) or n not in X:
                continue
            z = [v[3] for f, v in sorted(X[n].items()) if v[3] is not None and 0 <= v[3] <= 110]
            m = [v[3] for f, v in sorted(X[n].items()) if v[3] is not None and 0 <= v[3] <= 110 and f <= str(DD(31))]
            if z:
                t += vu
                u += vu * min(100, z[-1]) / 100
                a += vu * min(100, (m or z)[-1]) / 100
        res.append([nom, round(t / 1000, 1), round(u / 1000, 1), round(a / 1000, 1)])
    # Ilha Solteira y Três Irmãos, unidos por un canal, justo arriba de Porto Primavera: agua que largaron o guardaron en 15 días
    def cambio(n):
        z = {f: v[3] for f, v in X[n].items() if v[3] is not None and 0 <= v[3] <= 110}
        u = max(z)
        a = max(f for f in z if f <= str(dt.date.fromisoformat(u) - dt.timedelta(days=15)))
        return (z[u] - z[a]) / 100 * B["vol"][n][1] / 1000
    ilha = round(sum(cambio(n) for n in ("I. SOLTEIRA", "TRÊS IRMÃOS")), 1)
    print("Ilha Solteira y Três Irmãos, km3 en 15 días:", ilha)
    # agua que llega a Corrientes, según de dónde viene y con el tiempo de viaje de cada tramo
    dia = lambda f, n: str(dt.date.fromisoformat(f) - dt.timedelta(days=n))
    ita, pp, ros = ({f: v[1] for f, v in X[n].items() if v[1] is not None} for n in ("ITAIPU", "PORTO PRIMAVERA", "ROSANA"))
    ap = []
    for n in range(60, -8, -1):
        f = str(DD(n))
        try:
            i, g, p = relleno(ita, dia(f, 4), 1), relleno(Q["857"], dia(f, 4), 1), relleno(pp, dia(f, 6), 1)
            yi, fo = relleno(Q["936"], dia(f, 3), 1), relleno(Q["906"], dia(f, 1), 1)
            if None in (i, g, p, yi, fo):
                continue
            p = min(p, i)
            ap.append([f, round(p), round(i - p), round(g), round(max(0, yi - i - g)), round(fo)])
        except (KeyError, TypeError):
            continue
    f = ap[-1][0]
    N = [normal(B["represa"]["PORTO PRIMAVERA"], f), 0, normal(B["caudal"]["857"], f), 0, normal(B["caudal"]["906"], f)]
    N[1] = normal(B["represa"]["ITAIPU"], f) - N[0]
    N[3] = max(0, normal(B["caudal"]["936"], f) - N[0] - N[1] - N[2])
    # estaciones del camino
    cam = []
    for k, n, rio, un, ds in [("concepcion", "Concepción", "Paraguay", "m", "h"), ("asuncion", "Asunción", "Paraguay", "m", "h"), ("55", "Puerto Pilcomayo", "Paraguay", "m", "h"), ("57", "Formosa", "Paraguay", "m", "h"), ("58", "Puerto Bermejo", "Paraguay", "m", "h"), ("36859", "Pozo Sarmiento", "Bermejo", "m", None), ("6697", "El Colorado", "Bermejo", "m", "q"), ("9", "Puerto Iguazú", "Paraná", "m", "h"), ("19", "Corrientes", "Paraná", "m", "h"), ("20", "Barranqueras", "Paraná", "m", "h")]:
        s = Q.get(k) or {}
        if not s:
            continue
        u = max(s)
        nn = B["altura"].get(k) if ds == "h" else B["caudal"].get(k) if ds == "q" else None
        cam.append([n, rio, u, round(s[u], 2), round(normal(nn, u), 2) if nn else None, round((s[u] - s[dia(u, 7)]) * 100) if dia(u, 7) in s else None])
    d = dict(generado=(dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M"), nasa=fin, per=[[n, str(a), str(b)] for n, a, b in PER], cuencas=cu, represas=rp, reserva=res, ilha=ilha, aportes=ap, apnorm=[round(x) for x in N], qcor=[[f, round(v)] for f, v in sorted(Q["868"].items()) if f >= des], camino=cam, altura=alturas(B, S, X, Q, F), prev={t: [[f, round(v, 2)] for f, v in sorted(Q[t].items()) if f >= str(DD(30))] for t in B["modelo"]})
    p = os.path.join(AQ, "causas.js")
    with open(p + ".tmp", "w", encoding="utf8") as f:
        f.write("const CAUSAS=" + json.dumps(d, ensure_ascii=False, separators=(",", ":")) + ";")
    os.replace(p + ".tmp", p)
    print(f"causas.js: {len(cu)} cuencas, {len(rp)} represas, {len(ap)} días de aportes, {len(d['altura'])} alturas estimadas, {os.path.getsize(p) // 1024} KB. Lluvia NASA hasta {fin}. Avisos: {AV or 'ninguno'}")
    return d


if __name__ == "__main__":
    main()
