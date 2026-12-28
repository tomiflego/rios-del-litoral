"""Arma causas_base.json: puntos y lluvia histórica de cada cuenca, valores normales de caudal y represas, y los coeficientes con que se estima la altura.
Se corrió el 28/12/2026. No hace falta volver a correrlo para actualizar la web: eso lo hace actualizar.py.
Uso: python causas_base.py CARPETA_DE_DATOS     (necesita pandas, geopandas; los datos se bajan de NASA POWER, ONS e INA)"""
import sys, os, json, numpy as np, pandas as pd, geopandas as gp
s = sys.argv[1]; AQ = os.path.dirname(os.path.abspath(__file__))
L = pd.read_pickle(s+"/llu.pkl"); Q = pd.read_pickle(s+"/ina_q.pkl"); O = pd.read_pickle(s+"/ons.pkl"); H = pd.read_pickle(s+"/alt.pkl"); C = json.load(open(s+"/cuen.json"))
ID = {"Alto Paraná norte":"norte","Paranapanema, Ivaí y Piquirí":"ivai","Iguazú":"igu","Misiones y este de Paraguay":"mis","Pantanal (Paraguay alto)":"pant","Bermejo":"ber","Pilcomayo alto":"pil","Paraguay medio":"pym"}
NL = {"norte":"Alto Paraná norte","ivai":"Paranapanema, Ivaí y Piquirí","igu":"Iguazú","mis":"Misiones y este de Paraguay","pant":"Alto Paraguay (Pantanal)","ber":"Bermejo","pil":"Alto Pilcomayo","pym":"Paraguay medio"}
L = L.rename(columns=ID); cu = {}
for c in C:
    i = ID[c["n"]]; cu[i] = dict(n=NL[i], km2=round(c["km2"],-2), pts=c["pts"], h=[int(round(v*10)) for v in L.loc["1991":"2025", i].fillna(0)])
mes = lambda q: [round(float(q[q.index.month==m].mean()),2) for m in range(1,13)]
R = {n: O[O.nom_reservatorio==n].drop_duplicates("f",keep="last").set_index("f").sort_index() for n in O.nom_reservatorio.unique()}
NO = {n: mes(R[n].val_vazaodefluente.loc["2014":"2025"]) for n in ("ITAIPU","PORTO PRIMAVERA","ROSANA","BAIXO IGUACU","SALTO CAXIAS","JUPIA","I. SOLTEIRA")}
NQ = {str(c): mes(Q[c].loc["2014":"2025"]) for c in (857,936,937,868,904,906,6697)}
NH = {str(k): mes(H[k].loc["2014":"2025"]) for k in H}
V = pd.read_csv(s+"/ons_res.csv").drop_duplicates("nom_reservatorio").set_index("nom_reservatorio")
VO = {n: [round(float(V.val_volmax[n])), round(float(V.val_volutiltot[n]))] for n in R if n in V.index and V.val_volutiltot[n]>300}
# tiempos de viaje: retardo con mayor correlación entre cambios de 3 días
X = pd.DataFrame(index=pd.date_range("2014-01-01","2026-12-27")); g = lambda a: a.reindex(X.index).interpolate(limit=3)
lag = lambda a,b: max((g(a).diff(3).corr(g(b).diff(3).shift(-k)),k) for k in range(0,16))
I, P = R["ITAIPU"], R["PORTO PRIMAVERA"]
for n,a,b in (("PP->Itaipu in",P.val_vazaodefluente,I.val_vazaoafluente),("Rosana->Itaipu in",R["ROSANA"].val_vazaodefluente,I.val_vazaoafluente),("Itaipu->Yac in",I.val_vazaodefluente,Q[936]),("Iguazu->Yac in",Q[857],Q[936]),("Itaipu->H19",I.val_vazaodefluente,H[19]),("Yac out->H19",Q[937],H[19]),("Formosa->H19",H[57],H[19]),("Pilc->Formosa",H[55],H[57]),("Asuncion->Formosa",H["asuncion"],H[57]),("Concepcion->Asuncion",H["concepcion"],H["asuncion"]),("Formosa->Pto Bermejo",H[57],H[58])): print(n,[round(float(v),2) for v in lag(a,b)])
q = pd.DataFrame({"q":Q[868],"h":H[19]}).dropna().loc["2023":]; z = q[q.h>6.5]; print("m por 1000 m3/s, h>6.5:", np.polyfit(z.q/1000,z.h,1), "todo", np.polyfit(q.q/1000,q.h,1), len(z))
m = pd.concat([Q[937].shift(4)+Q[906].shift(1),H[19]],axis=1,keys=["s","h"]).dropna().loc["2020":]; m=m[m.h>6]; pend=np.polyfit(m.s/1000,m.h,1); print("m por 1000 m3/s de Yac+Formosa, h>6",pend,len(m))
# modelo: cambio de altura a k días = combinación lineal de alturas, caudales y lluvia ya caída
g1 = lambda a: g(a); X["ita"]=g(I.val_vazaodefluente)/1e4; X["pp"]=g(P.val_vazaodefluente)/1e4
for a,b in (("igu",857),("yin",936),("yout",937)): X[a]=g(Q[b])/1e4
for k in H: X[f"h{k}"]=g(H[k])
for i in L:
    x=g(L[i]); X[i+"_3"]=x.rolling(3).sum()/100; X[i+"_10"]=x.shift(3).rolling(7).sum()/100; X[i+"_30"]=x.shift(10).rolling(20).sum()/100
al={19:6.5,20:6,57:7.8,55:5.35}; M={}
def col(n):  # "x@2" = valor de hace 2 días; "x~3" = cambio en 3 días
    if "@" in n: a,k=n.split("@"); return X[a].shift(int(k))
    if "~" in n: a,k=n.split("~"); return X[a]-X[a].shift(int(k))
    return X[n]
def aj(F,y,w):
    m,sd=F.mean(),F.std(); A=((F-m)/sd).values; mu=np.average(y,weights=w); B=np.linalg.solve((A*w[:,None]).T@A+30*np.eye(A.shape[1]),(A*w[:,None]).T@(y-mu).values)/sd.values; return float(mu-(m.values*B).sum()),B
for t in al:
    h=f"h{t}"; N=[h,h+"~1",h+"~3"]
    if t in(19,20): N+=["yout","yout@2","yin","ita","ita@2","igu","igu@2","pp","h57","h57~3"]; ll=["ivai","igu","mis","pym"]
    else: a=(["h55"] if t==57 else [])+["hasuncion","hconcepcion","hvallemi","h19"]; N+=a+[q+"~3" for q in a]; ll=["pym","pant","mis"]
    N+=[a+"_"+n for a in ll for n in("3","10","30")]; F=pd.DataFrame({n:col(n) for n in N}); M[str(t)]=dict(v=N,k={})
    yr=(X.index+pd.Timedelta(days=122)).year
    for k in (1,3,5,7,10):
        y=X[h].shift(-k)-X[h]; ok=F.notna().all(axis=1)&y.notna(); W=1+2*(X[h]>al[t]-1.5).values.astype(float); e=pd.Series(np.nan,X.index)
        for a in sorted(set(yr[ok])):
            tr=np.asarray(ok&(yr!=a)); te=np.asarray(ok&(yr==a)); c,B=aj(F[tr],y[tr],W[tr]); e[te]=c+F[te].values@B-y[te].values
        c,B=aj(F[ok],y[ok],W[ok.values]); hi=(X[h]>al[t]-1)&e.notna(); ev=X.index>="2026-11-20"
        M[str(t)]["k"][k]=dict(c=round(c,5),b=[float(f"{v:.5g}") for v in B],e=round(float(e[hi].abs().mean()),2),p=round(float(max(e[hi].abs().quantile(.8),e[ev].abs().quantile(.8))),2),q=round(float(y[hi].abs().mean()),2),ev=round(float(e[ev].abs().mean()),2),evq=round(float(y[ev].abs().mean()),2),n=int(hi.sum()))
        print(t,k,{a:b for a,b in M[str(t)]["k"][k].items() if a not in"cb"})
G=gp.read_file(s+"/cuen.gpkg"); geo={}
T=G.set_geometry(G.geometry.simplify_coverage(.06) if hasattr(G.geometry,"simplify_coverage") else G.simplify(.05))
for n,q in zip(T.n,T.geometry):
    ps=[p for p in (q.geoms if q.geom_type=="MultiPolygon" else [q]) if p.area>.05]; r=max(ps,key=lambda p:p.area).representative_point(); geo[ID[n]]=dict(p=[[[round(a,2),round(b,2)] for a,b in p.exterior.coords] for p in ps],c=[round(r.x,2),round(r.y,2)])
json.dump(dict(cuencas=cu,geo=geo,caudal=NQ,represa=NO,altura=NH,vol=VO,modelo=M,pend=round(float(pend[0]),4)),open(AQ+"/causas_base.json","w",encoding="utf8"),ensure_ascii=False,separators=(",",":")); print(os.path.getsize(AQ+"/causas_base.json")//1024,"KB","geo",len(json.dumps(geo))//1024, {k:v for k,v in VO.items()})
print({n:[round(float(((R[n].val_vazaoafluente-R[n].val_vazaodefluente).loc["2026-11-20":]).sum()*86400/1e9),2),round(float(R[n].val_vazaoafluente.loc["2026-11-20":].sum()*86400/1e9),1)] for n in NO},"Yac",((Q[936]-Q[937]).loc["2026-11-20":].sum()*86400/1e9))

