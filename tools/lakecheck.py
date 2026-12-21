#!/usr/bin/env python3
"""lakecheck.py <region-dir> [min_area=900] : in-game lake analysis from region files.
Lake cells = columns whose top non-plant block is water/ice with surface > Y70. Per lake >= min_area m2:
surface range, frozen share, depth, biome, bed blocks, low-shore count, flowing water nearby. Global: floating
water (water above air) above Y70, flowing-water blocks within 3 blocks of lakes."""
import sys, collections
sys.path.insert(0, '/home/claude/rt/bin')
import numpy as np
import mca

reg = sys.argv[1]; MINA = int(sys.argv[2]) if len(sys.argv) > 2 else 900
W = mca.World()
SKIPW = ('air', 'leaves', 'vine', 'short_grass', 'tall_grass', 'fern', 'flower', 'tulip', 'poppy', 'dandelion', 'orchid',
         'allium', 'bluet', 'daisy', 'cornflower', 'lily_of', 'rose', 'lilac', 'peony', 'bush', 'sapling', 'snow[', 'firefly',
         'leaf_litter', 'wildflowers', 'dry_', 'mushroom', 'sugar_cane', 'sweet_berry', 'pumpkin', 'cactus', 'dead_bush', 'eyeblossom', 'moss_carpet', 'pale_hanging')
cols = {}   # (x,z) -> (surf, top_name, depth, bed, biome, frozen)
land = {}   # (x,z) -> top solid y+1
flowing = []; floating = []
chunks = 0
def skip(n):
    return (any(s in n for s in SKIPW) and 'grass_block' not in n) or n == 'minecraft:snow'
cache = {}
def arr(fn):
    k = (fn, len(W.names))
    if k not in cache:
        cache[k] = np.array([fn(n) for n in W.names], bool)
    return cache[k]
isw = lambda n: n.startswith('minecraft:water')
for ch in W.chunks(reg):
    chunks += 1
    b = ch.blocks; H = b.shape[0]
    SK = arr(skip); WA = arr(isw); AIR = arr(lambda n: n in ('minecraft:air', 'minecraft:cave_air'))
    FLOW = arr(lambda n: n.startswith('minecraft:water[') and n != 'minecraft:water[level=0]')
    WET = arr(lambda n: isw(n) or n in ('minecraft:ice', 'minecraft:seagrass', 'minecraft:tall_seagrass', 'minecraft:kelp', 'minecraft:kelp_plant'))
    solid = ~SK[b]
    rev = solid[::-1]
    has = rev.any(axis=0)
    topi = H - 1 - rev.argmax(axis=0)
    y0 = max(1, 70 - ch.miny)
    wa = WA[b]
    fl = wa[y0:] & AIR[b[y0 - 1:-1]]
    for yi, z, x in zip(*np.nonzero(fl)):
        floating.append((ch.x * 16 + x, yi + y0 + ch.miny, ch.z * 16 + z))
    fw = FLOW[b[y0:]]
    for yi, z, x in zip(*np.nonzero(fw)):
        flowing.append((ch.x * 16 + x, yi + y0 + ch.miny, ch.z * 16 + z))
    wet = WET[b]
    for z in range(16):
        for x in range(16):
            if not has[z, x]: continue
            t = topi[z, x]; n = W.names[b[t, z, x]]; y = t + ch.miny
            X, Z = ch.x * 16 + x, ch.z * 16 + z
            if (isw(n) or n == 'minecraft:ice') and y + 1 > 70:
                yi = t
                while yi >= 0 and wet[yi, z, x]: yi -= 1
                bed = W.names[b[yi, z, x]] if yi >= 0 else '?'
                sec = y >> 4; bio = '?'
                if sec in ch.biomes:
                    bio = ch.biomes[sec][((y >> 2) & 3) * 16 + ((z >> 2) & 3) * 4 + ((x >> 2) & 3)]
                cols[(X, Z)] = (y + 1, n, t - yi, bed, bio, n == 'minecraft:ice')
            else:
                land[(X, Z)] = y + 1
print(f'chunks {chunks}, lake-surface columns {len(cols)}, floating-water blocks {len(floating)}, flowing-water blocks >Y70 {len(flowing)}')
# components
seen = set(); lakes = []
for k in cols:
    if k in seen: continue
    st = [k]; seen.add(k); comp = []
    while st:
        c = st.pop(); comp.append(c)
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nb = (c[0] + dx, c[1] + dz)
            if nb in cols and nb not in seen: seen.add(nb); st.append(nb)
    lakes.append(comp)
lakes.sort(key=len, reverse=True)
flowxyz = collections.defaultdict(list)
for x, y, z in flowing: flowxyz[(x, z)].append(y)
big = [c for c in lakes if len(c) >= MINA]
print(f'lake components: {len(lakes)} total, {len(big)} >= {MINA} m2')
tot = collections.Counter()
for comp in big:
    S = [cols[c][0] for c in comp]; fr = sum(cols[c][5] for c in comp) / len(comp)
    dep = max(cols[c][2] for c in comp)
    beds = collections.Counter(cols[c][3].split('[')[0].replace('minecraft:', '') for c in comp)
    bios = collections.Counter(cols[c][4].replace('minecraft:', '') for c in comp)
    cs = set(comp); low = 0; shore = collections.Counter(); unk = 0
    near_flow = set()
    for c in comp:
        smax = cols[c][0]
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nb = (c[0] + dx, c[1] + dz)
            if nb in cs: continue
            if nb in land:
                if land[nb] < smax: low += 1
            elif nb not in cols: unk += 1
    for c in comp:
        for dx in range(-3, 4):
            for dz in range(-3, 4):
                for fy in flowxyz.get((c[0] + dx, c[1] + dz), ()):
                    if min(S) - 25 <= fy <= max(S) + 3: near_flow.add((c[0] + dx, fy, c[1] + dz))
    xs = [c[0] for c in comp]; zs = [c[1] for c in comp]
    edge = unk > 0
    print(f'lake @({sum(xs)//len(xs)},{sum(zs)//len(zs)}) area {len(comp)} bbox {max(xs)-min(xs)+1}x{max(zs)-min(zs)+1} surface {min(S)}..{max(S)} '
          f'frozen {fr:.0%} maxdepth {dep} lowshore {low} flow(<=3) {len(near_flow)} {"CLIPPED " if edge else ""}biome {dict(bios.most_common(2))} bed {dict(beds.most_common(4))}')
    tot['lakes'] += 1; tot['flat'] += (max(S) - min(S) <= 1); tot['low'] += low; tot['flow'] += len(near_flow)
print('summary', dict(tot))
fl = collections.Counter((x // 16, z // 16) for x, y, z in floating)
print('floating water by chunk (top 8):', fl.most_common(8))
lakecells = {c: cols[c][0] for comp in big for c in comp}
def nearlake(x, y, z, r=24):
    for dx in range(-r, r + 1, 2):
        for dz in range(-r, r + 1, 2):
            s_ = lakecells.get((x + dx, z + dz))
            if s_ is not None and s_ - 30 <= y <= s_ + 3: return True
    return False
print('floating water near lakes (<=24 blocks, y in [L-30, L+3]):', sum(nearlake(*f) for f in floating), 'of', len(floating))
print('surface-level flowing water near lakes:', sum(nearlake(*f, r=6) for f in flowing))
if len(sys.argv) > 3:
    pts = [f for f in flowing if nearlake(*f, r=6)]
    for f in pts[::max(1, len(pts) // 12)]:
        x, y, z = f
        print(f, 'under-lake' if (x, z) in lakecells else ('land top %s' % land.get((x, z))))
