#!/usr/bin/env python3
"""icecaves.py <region-dir> : blocks inside minecraft:ice_caves biome cells (4x4x4 quarts) of generated chunks.
Reports quart Y distribution, open-air share, ice-band share, decorations per air block, lava/bedrock contacts."""
import sys, collections
sys.path.insert(0, '/home/claude/rt/bin')
import numpy as np, mca
W = mca.World()
ys = []; cnt = collections.Counter(); chunks = 0; qn = 0; lava_q = 0; bedrock_q = 0; lava_adj = 0
for ch in W.chunks(sys.argv[1]):
    has = False
    for sy, bl in ch.biomes.items():
        for i, b in enumerate(bl):
            if b != 'minecraft:ice_caves': continue
            has = True; qn += 1
            qy, qz, qx = i // 16, (i // 4) % 4, i % 4
            y0 = sy * 16 + qy * 4
            ys.append(y0)
            yi = y0 - ch.miny
            blk = ch.blocks[yi:yi + 4, qz * 4:qz * 4 + 4, qx * 4:qx * 4 + 4]
            names = [W.names[v] for v in blk.ravel()]
            c = collections.Counter(n.split('[')[0] for n in names)
            cnt.update(c)
            if any('lava' in n for n in c): lava_q += 1
            if 'minecraft:bedrock' in c: bedrock_q += 1
            # lava directly below the quart
            if yi > 0:
                below = ch.blocks[yi - 1, qz * 4:qz * 4 + 4, qx * 4:qx * 4 + 4]
                lava_adj += sum('lava' in W.names[v] for v in below.ravel())
    chunks += has
tot = sum(cnt.values())
air = cnt['minecraft:air'] + cnt['minecraft:cave_air']
band = cnt['minecraft:packed_ice'] + cnt['minecraft:calcite']
deco = {k: v for k, v in cnt.items() if any(t in k for t in ('icicle', 'crystal', 'snow', 'brittle', 'blue_ice', 'frost'))}
ys.sort()
q = lambda p: ys[min(len(ys) - 1, int(p * len(ys)))]
print(f'chunks with ice_caves {chunks}, quarts {qn}, Y p5/p50/p95 {q(0.05)}/{q(0.5)}/{q(0.95)} min {ys[0]} max {ys[-1]}')
print(f'open air {air / tot:.1%}  packed_ice+calcite {band / tot:.1%}  water {cnt["minecraft:water"] / tot:.2%}  lava quarts {lava_q} lava-below blocks {lava_adj}  bedrock quarts {bedrock_q}')
print(f'decorations {sum(deco.values())} = {sum(deco.values()) / max(1, air):.3f} per air block: {deco}')
print('top blocks:', [(k.replace("minecraft:", ""), round(v / tot, 3)) for k, v in cnt.most_common(10)])
