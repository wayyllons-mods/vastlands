import csv,sys,numpy as np
from scipy import ndimage
D=sys.argv[1]; step=int(sys.argv[2]) if len(sys.argv)>2 else 32
rows=list(csv.DictReader(open(D+'/grid.csv'))); n=int(len(rows)**0.5)
B=np.array([r['biome'] for r in rows]).reshape(n,n)
edge=lambda b: any(k in b for k in ('river','beach','shore','ocean'))
areas=[]
for b in set(B.flat):
    if edge(b): continue
    lab,num=ndimage.label(B==b); s=ndimage.sum(np.ones_like(lab),lab,range(1,num+1)); areas+=list(s)
a=np.array(areas)*step*step; o=np.sort(a); cw=np.cumsum(o)/o.sum()
print(D.split('/')[-1],'aw-median land patch km2',round(o[np.searchsorted(cw,0.5)]/1e6,3))
