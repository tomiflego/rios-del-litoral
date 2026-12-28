import json,sys,requests
from shapely.geometry import LineString,shape,box
from shapely.ops import linemerge,unary_union
s,w=sys.argv[1:3]; BX=box(-62.5,-35.2,-52.8,-19.2); G={}
def way(n): return [LineString([(p["lon"],p["lat"]) for p in e["geometry"]]) for e in json.load(open(f"{s}/geo_{n}.json"))["elements"] if len(e.get("geometry",[]))>1]
def out(g,tol,mn=.05):
    m=g if g.geom_type in("LineString","Polygon") else linemerge(g) if "Line" in g.geom_type else g; m=[m] if m.geom_type in("LineString","Polygon") else list(m.geoms)
    r=[]
    for x in m:
        if x.length<mn: continue
        c=x.simplify(tol).coords if x.geom_type=="LineString" else x.simplify(tol).exterior.coords; r.append([[round(a,3),round(b,3)] for a,b in c])
    return r
try:
    r=requests.post("https://overpass-api.de/api/interpreter",data={"data":'[out:json][timeout:50];(way["waterway"="river"]["name"~"^(Río Paraná de las Palmas|Río Paraná Guazú|Río Iguazú|Rio Iguaçu)$"](-34.6,-59.8,-25.2,-53.9););out geom;'},timeout=55,headers={"User-Agent":"geo-research"}).json(); json.dump(r,open(s+"/geo_ot.json","w"))
except Exception as e: print("otros",repr(e)[:80]); json.dump({"elements":[]},open(s+"/geo_ot.json","w"))
G["py"]=out(unary_union(way("py")),.006); G["pr"]=out(unary_union(way("pr")),.006); G["ot"]=out(unary_union(way("ot")),.006) if way("ot") else []
G["pais"]=[]
for f in json.load(open(s+"/geo_pais.json"))["features"]:
    n=f["properties"]["ADM0_A3"]
    if n in("ARG","PRY","BRA","URY","BOL"):
        g=shape(f["geometry"]).buffer(0).intersection(BX); g=[g] if g.geom_type=="Polygon" else list(g.geoms); G["pais"].append([n,[p for x in g if x.area>.05 for p in out(x,.015)]])
pv=[shape(f["geometry"]) for f in json.load(open(s+"/geo_prov.json"))["features"] if f["properties"].get("ADM0_A3")=="ARG" and f.get("geometry")]
G["prov"]=out(unary_union([x.intersection(BX) for x in pv if x.intersects(BX)]),.02,.1)
t="const GEO="+json.dumps(G,separators=(",",":"))+";"; open(w+"/mapa.js","w").write(t); print({k:len(v) for k,v in G.items()},len(t)//1024,"KB")
v=json.load(open(s+"/w_vis.json",encoding="utf8")); [print({k:e.get(k) for k in("slug","nivel","cambio_dia_cm","estado","ultima_fecha","max_m","max_fecha","lat","lon","desde")}) for e in v["estaciones"]]
r=requests.get("https://rio-paraguay.github.io/data/asuncion.csv",timeout=30); print("csv",r.status_code,r.headers.get("access-control-allow-origin"),len(r.text),repr(r.text[:120]),repr(r.text[-120:]))
q=requests.get("https://alerta.ina.gob.ar/a5/obs/puntual/series/24",timeout=30).json(); print(q["estacion"]["nombre"],q["estacion"]["geom"]["coordinates"],q["estacion"]["nivel_alerta"],q["estacion"]["nivel_evacuacion"],q["estacion"]["tabla"])
for i in (20,): q=requests.get(f"https://alerta.ina.gob.ar/a5/obs/puntual/series/{i}",timeout=30).json(); print(q["estacion"]["geom"]["coordinates"])
P=json.load(open(s+"/pr_289.json")); print([(k["series_id"],[(x["timestart"][:10],x["qualifier"],x["valor"]) for x in k["pronosticos"]]) for k in P["series"]][:2])
r=requests.get("https://alerta.ina.gob.ar/a5/obs/puntual/series/24/observaciones",params=dict(timestart="1900-01-01",timeend="2026-12-29"),timeout=40).json(); json.dump([(x["timestart"][:16],x["valor"]) for x in r if x["valor"] is not None],open(s+"/h_24.json","w")); print("reconquista",len(r),r[-1]["timestart"],r[-1]["valor"])

