"""Minimal evaluator for Minecraft 26.3 density-function splines (for design inspection)."""
import json
V='/home/claude/vanilla-26.3/gen/data/minecraft/worldgen/density_function/'
def load(name): return json.load(open(V+name+'.json'))
def ev_spline(sp, coords):
    if isinstance(sp,(int,float)): return float(sp)
    c=sp['coordinate']; x=coords[c] if isinstance(c,str) else coords[json.dumps(c,sort_keys=True)]
    pts=sp['points']; locs=[p['location'] for p in pts]
    n=len(pts)
    i=-1
    for k,l in enumerate(locs):
        if x>=l: i=k
    if i<0:
        v=ev_spline(pts[0]['value'],coords); d=pts[0]['derivative']; return v+d*(x-locs[0]) if d else v
    if i==n-1:
        v=ev_spline(pts[-1]['value'],coords); d=pts[-1]['derivative']; return v+d*(x-locs[-1]) if d else v
    x1,x2=locs[i],locs[i+1]; t=(x-x1)/(x2-x1)
    y1=ev_spline(pts[i]['value'],coords); y2=ev_spline(pts[i+1]['value'],coords)
    d1,d2=pts[i]['derivative'],pts[i+1]['derivative']
    a=d1*(x2-x1)-(y2-y1); b=-d2*(x2-x1)+(y2-y1)
    return y1+t*(y2-y1)+t*(1-t)*(a+t*(b-a))
def find_spline(d):
    if isinstance(d,dict):
        if d.get('type')=='minecraft:spline': return d['spline']
        for v in d.values():
            r=find_spline(v)
            if r: return r
    return None
