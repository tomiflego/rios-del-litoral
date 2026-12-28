"""Arma historia.json (una sola vez): extremos, máximos anuales y valores típicos por puerto, con toda la serie del INA."""
import sys,json,pandas as pd,numpy as np,warnings; warnings.filterwarnings("ignore")
s,w=sys.argv[1:3]; O={}
for i in [9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,33,34,35,36,37,38,40,41,55,57,58,59]:
    j=json.load(open(f"{s}/h_{i}.json")); q=pd.Series([float(v) for _,v in j],pd.to_datetime([t for t,_ in j],format="mixed").tz_localize(None)).sort_index()
    d=q.resample("D").max(); m=d.rolling(9,center=True,min_periods=3).median(); d=d.where((d-m).abs()<=(4 if i<13 else 1.2)).dropna()
    hy=d.index.year+(d.index.month>=9); g=d.groupby(hy); A=pd.DataFrame(dict(n=g.count(),mx=g.max(),f=g.idxmax())); A=A[(A.n>=200)|(A.index==2027)]
    r=d["1991":"2025"]; T=A.sort_values("mx",ascending=False).head(6)
    O[i]=dict(d=str(d.index[0])[:4],am=[[int(k),round(float(v),2),str(f)[:10]] for k,v,f in zip(A.index,A.mx,A.f) if k<2027],q=[round(float(x),2) for x in np.percentile(r,range(0,101,2))] if len(r)>2500 else [],mes=[[round(float(x),2) for x in np.percentile(r[r.index.month==k],(10,50,90))] for k in range(1,13)] if len(r)>2500 else [])
    print(i,len(A),[(round(float(v),2),str(f)[:10]) for v,f in zip(T.mx,T.f)])
json.dump(O,open(w+"/herramientas/historia.json","w"),separators=(",",":"))

