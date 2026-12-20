#!/usr/bin/env python3
"""Generates all Vastlands worldgen data from a vanilla data dump, per Minecraft version.

Usage: python3 -I tools/build_data.py --mc 26.3|26.4 [--vanilla /home/claude/vanilla-<mc>/gen] [--out versions/<mc>/resources]
       python3 -I tools/build_data.py --mc all

Every vanilla-derived file is read from the vanilla dump and transformed here, so the
mod can be regenerated for a new Minecraft version by re-dumping vanilla data and
re-running this script. Tuning knobs are collected in the PARAMS block below; they are
shared by all Minecraft versions (the design is identical, only vanilla formats differ).
Per-version differences are handled structurally (copied from that version's vanilla files)
and listed in MC_VERSIONS.
"""
import argparse, copy, json, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
# Supported Minecraft versions: pack formats (from the server jar's version.json) and notes.
#  26.3: data 121, resource 97.1. noise_settings has default_block; density functions use `interpolated`.
#  26.4: data 129, resource 104. default_block removed (the vanilla material rule ends with an explicit stone
#        rule, which we copy); `interpolated` -> `upscale` (copied as-is); new cave biome minecraft:ice_caves
#        (in the hardcoded overworld biome parameter list; its surface rules are reached through the vanilla
#        surface/underground rules we reference); debug_functions labels renamed (copied from vanilla).
MC_VERSIONS = {
    '26.3': {'data_format': 121, 'resource_format': 97},
    '26.4': {'data_format': 129, 'resource_format': 104},
}
ap = argparse.ArgumentParser()
ap.add_argument('--mc', default='all', choices=sorted(MC_VERSIONS) + ['all'])
ap.add_argument('--vanilla', default=None, help='vanilla data dump (default /home/claude/vanilla-<mc>/gen)')
ap.add_argument('--out', default=None, help='output resources dir (default versions/<mc>/resources)')
ap.add_argument('--params', default=None, help='optional JSON file overriding PARAMS')
args = ap.parse_args()
if args.mc == 'all':
    if args.vanilla or args.out:
        sys.exit('--vanilla/--out cannot be combined with --mc all')
    for v in sorted(MC_VERSIONS):
        cmd = [sys.executable, '-I', os.path.abspath(__file__), '--mc', v] + (['--params', args.params] if args.params else [])
        subprocess.run(cmd, check=True)
    sys.exit(0)
MC = args.mc
args.vanilla = args.vanilla or f'/home/claude/vanilla-{MC}/gen'
args.out = args.out or os.path.join(ROOT, 'versions', MC, 'resources')

# ----------------------------------------------------------------------------------
# PARAMS (all heights in blocks; "s" units are (height-63.5)/128 as in vanilla offset)
# ----------------------------------------------------------------------------------
PARAMS = {
    'min_y': -64, 'height': 704, 'sea_level': 63,
    'cloud_height': 330.33,
    # horizontal scale factors relative to vanilla (vanilla xz_scale is 0.25). Bigger climate scales =
    # bigger biomes (far fewer tiny biome patches); ridges are scaled most so river valleys are broad.
    'scale_continents': 2.5, 'scale_erosion': 4.0, 'scale_ridges': 8.0,
    'scale_temperature': 1.25, 'scale_vegetation': 1.25,
    # domain warp: vanilla warp amplitude (in noise units) with a 4x longer wavelength
    'shift_scale': 1.0, 'shift_octave_shift': -2,
    # continentalness = detail*w + mega*w + rift term, then bias remap (raw -> raw - bias above -0.6)
    'cont_bias': 0.015,
    'detail_weight': 0.32, 'mega_weight': 0.1, 'mega_octave': -10, 'mega_second': 0.5, 'mega_scale': 3.6,
    'rift_octave': -10, 'rift_second': 0.4, 'rift_scale': 4.5, 'rift_weight': 2.9, 'rift_center': 0.175, 'rift_two': True,
    # remap of raw values below -0.6 (mushroom islands stay rare): (raw, biased) pairs
    # low-tail remap of raw continentalness (rift/mega mixing narrows the raw range, so stretch the
    # deepest ~0.15% below -1.05 to keep mushroom fields, and ~20% below -0.455 for deep oceans)
    'cont_low': [(-1.0, -1.3), (-0.735, -1.05), (-0.62, -0.75), (-0.45, -0.42)], 'coast_raw': -0.22,
    # inland uplift A(c) in blocks: list of (continentalness, blocks)
    'uplift': [(-0.17, 0.0), (-0.135, 14.0), (-0.08, 55.0), (0.0, 100.0), (0.12, 125.0), (0.3, 135.0), (1.0, 140.0)],
    # river valley: uplift suppressed for |ridges| < valley_floor, full at valley_top
    'valley_floor': 0.021, 'valley_top': 0.36,
    # erosion where uplift is fully kept (mountains are never cut by valleys)
    'valley_erosion_full': -0.5, 'valley_erosion_cut': -0.35,
    # wetland basins at high erosion (swamps etc. sit lower)
    'basin_erosion_start': 0.45, 'basin_erosion_full': 0.63, 'basin_keep': 0.5,
    # relief amplification of the vanilla offset (vanilla height -> new height)
    'relief': [(40.0, 40.0), (70.0, 70.0), (80.0, 84.0), (90.0, 102.0), (110.0, 155.0), (150.0, 290.0), (200.0, 470.0), (250.0, 580.0)],
    'relief_tail_slope': 0.8,
    'jaggedness_mul': 1.7, 'factor_mul': 1.3,
    # ocean deepening D(c) in blocks
    'ocean_deepen': [(-1.1, 0.0), (-1.05, -38.0), (-1.0, -52.0), (-0.85, -50.0), (-0.6, -46.0), (-0.455, -40.0),
                     (-0.3, -32.0), (-0.19, -9.0), (-0.16, 0.0)],
    'trench_depth': -22.0, 'trench_halfwidth': 0.09,
    # lower bound on ocean deepening + trench offset (blocks): keeps the solid floor above the lava aquifer (>= Y-48)
    'ocean_floor_clamp': -60.0,
    # biome-side weirdness remap: |ridges| <= river_band_raw maps to vanilla river band 0.05
    'river_band_raw': 0.0225,
    # biome variant (weirdness sign) scale; 0 = use terrain ridge sign
    'variant_scale': 1.5,
    'biome_erosion_jitter': 0.6, 'biome_erosion_scale': 1.3,
    # top slide (vanilla 240..256)
    'top_slide': (600, 624),
    # biome depth: terrain offset clamped to this height so cave biomes keep vanilla-like Y ranges;
    # bias pushes cave biomes ~13 blocks further below the surface (no cave biomes leaking to the surface)
    'biome_depth_cap_y': 120.0, 'biome_depth_bias': -0.1,
    # taller caves: cheese / cave-layer y_scale (vanilla 0.6667 / 8.0)
    'cheese_y_scale': 0.5, 'cave_layer_y_scale': 6.0,
    # high-altitude ore supplements (vastlands only, via ore_vein material rules)
    'high_ores': True,
}
if args.params:
    PARAMS.update(json.load(open(args.params)))
P = PARAMS

VAN = os.path.join(args.vanilla, 'data', 'minecraft')
OUT = os.path.abspath(args.out)
DATA = os.path.join(OUT, 'data')
NS = 'vastlands'
TOP = P['min_y'] + P['height']  # 640 (exclusive)


def vload(rel):
    with open(os.path.join(VAN, rel)) as f:
        return json.load(f)


written = []
for sub in ('vastlands', 'minecraft'):
    shutil.rmtree(os.path.join(DATA, sub), ignore_errors=True)


def write(rel, obj):
    path = os.path.join(DATA, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        json.dump(obj, f, indent=2)
        f.write('\n')
    written.append(rel)


def S(h):
    """block height -> offset-spline units"""
    return (h - 63.5) / 128.0


# ---------------------------------------------------------------- spline helpers
def pchip(xs, ys):
    """Fritsch-Carlson monotone derivatives."""
    n = len(xs)
    d = [(ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]) for i in range(n - 1)]
    m = [0.0] * n
    m[0] = d[0] if n > 1 else 0.0
    m[-1] = d[-1] if n > 1 else 0.0
    for i in range(1, n - 1):
        if d[i - 1] * d[i] <= 0:
            m[i] = 0.0
        else:
            w1 = 2 * (xs[i + 1] - xs[i]) + (xs[i] - xs[i - 1])
            w2 = (xs[i + 1] - xs[i]) + 2 * (xs[i] - xs[i - 1])
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    return m


def spline(coord, pts, derivs=None, end_slopes=None, flat_ends=False):
    """pts: list of (location, value-or-nested-spline). Numeric-only lists get pchip derivatives."""
    xs = [p[0] for p in pts]
    numeric = all(isinstance(p[1], (int, float)) for p in pts)
    if derivs is None:
        if numeric:
            derivs = pchip(xs, [p[1] for p in pts])
            if flat_ends:
                derivs[0] = derivs[-1] = 0.0
            if end_slopes:
                if end_slopes[0] is not None: derivs[0] = end_slopes[0]
                if end_slopes[1] is not None: derivs[-1] = end_slopes[1]
        else:
            derivs = [0.0] * len(pts)
    out = []
    for (x, v), d in zip(pts, derivs):
        out.append({'location': float(x), 'value': v if not isinstance(v, (int, float)) else float(v), 'derivative': float(d)})
    return {'coordinate': coord, 'points': out}


def spline_df(coord, pts, **kw):
    return {'type': 'minecraft:spline', 'spline': spline(coord, pts, **kw)}


def add(a, b): return {'type': 'minecraft:add', 'left': a, 'right': b}
def mul(a, b): return {'type': 'minecraft:mul', 'left': a, 'right': b}
def cache(a): return {'type': 'minecraft:cache', 'input': a}
def absf(a): return {'type': 'minecraft:abs', 'input': a}
def ygrad(y0, v0, y1, v1):
    return {'type': 'minecraft:gradient', 'axis': 'y', 'from_coordinate': y0, 'from_value': v0, 'to_coordinate': y1, 'to_value': v1}


def ref(name): return f'{NS}:overworld/{name}'


def replace_refs(obj, mapping):
    if isinstance(obj, str):
        return mapping.get(obj, obj)
    if isinstance(obj, list):
        return [replace_refs(x, mapping) for x in obj]
    if isinstance(obj, dict):
        return {k: replace_refs(v, mapping) for k, v in obj.items()}
    return obj


def walk(obj, fn):
    """post-order transform of dicts"""
    if isinstance(obj, list):
        return [walk(x, fn) for x in obj]
    if isinstance(obj, dict):
        return fn({k: walk(v, fn) for k, v in obj.items()})
    return obj


# Depth gradient: same slope as vanilla (3 per 384 blocks = 1/128), extended to the new top.
GRAD = ygrad(P['min_y'], 1.5, TOP, 1.5 - (TOP - P['min_y']) / 128.0)

REFMAP = {
    'minecraft:overworld/continents': ref('continents'),
    'minecraft:overworld/erosion': ref('erosion'),
    'minecraft:overworld/ridges': ref('ridges'),
    'minecraft:overworld/ridges_folded': ref('ridges_folded'),
    'minecraft:overworld/offset': ref('offset'),
    'minecraft:overworld/factor': ref('factor'),
    'minecraft:overworld/jaggedness': ref('jaggedness'),
    'minecraft:overworld/depth': ref('depth'),
    'minecraft:overworld/sloped_cheese': ref('sloped_cheese'),
    'minecraft:overworld/caves/noodle': ref('caves/noodle'),
    'minecraft:overworld/preliminary_surface_level': ref('preliminary_surface_level'),
    'minecraft:overworld/chunk_surface_level': ref('chunk_surface_level'),
    'minecraft:overworld/final_density': ref('final_density'),
    'minecraft:overworld/temperature': ref('temperature'),
    'minecraft:overworld/vegetation': ref('vegetation'),
}


def fix_y_dependence(d):
    """Retarget vanilla Y-dependent gradients / ranges to the taller world."""
    if d.get('type') == 'minecraft:gradient' and d.get('axis') == 'y':
        fc, tc = d['from_coordinate'], d['to_coordinate']
        if (fc, tc, d['from_value'], d['to_value']) == (-64, 320, 1.5, -1.5):
            return copy.deepcopy(GRAD)
        if (fc, tc) == (240, 256):  # top slide
            d = dict(d); d['from_coordinate'], d['to_coordinate'] = P['top_slide']; return d
    if d.get('type') == 'minecraft:range_choice' and d.get('input') == 'minecraft:y' and d.get('max_exclusive') == 321.0:
        d = dict(d); d['max_exclusive'] = float(TOP + 1); return d
    if d.get('type') == 'minecraft:clamp' and d.get('max') == 320.0 and d.get('min') == -40.0:
        d = dict(d); d['max'] = float(TOP); return d
    return d


# ================================================================ noises
def noise_copy(src, dst, octave_shift=0):
    n = vload(f'worldgen/noise/{src}.json')
    n['base_octave'] += octave_shift
    write(f'{NS}/worldgen/noise/{dst}.json', n)

for nm in ['continentalness', 'erosion', 'ridge', 'temperature', 'vegetation']:
    noise_copy(nm, nm)
noise_copy('offset', 'shift', P['shift_octave_shift'])  # longer-wavelength domain warp (amplitude in noise units unchanged)
for nm, oc in [('ore_coal_high', -3), ('ore_iron_high', -3), ('ore_emerald_high', -2)]:
    write(f'{NS}/worldgen/noise/{nm}.json', {'base_octave': oc, 'octave_count': 2, 'base_amplitude': 1.0, 'amplitude_modifiers': [1.0, 0.5]})

# ================================================================ density functions
DF = f'{NS}/worldgen/density_function/overworld/'

write(DF + 'shift_x.json', cache(mul({'type': 'minecraft:shift_a', 'noise': f'{NS}:shift'}, P['shift_scale'])))
write(DF + 'shift_z.json', cache(mul({'type': 'minecraft:shift_b', 'noise': f'{NS}:shift'}, P['shift_scale'])))


def climate_noise(noise, scale):
    return {'type': 'minecraft:noise', 'noise': f'{NS}:{noise}', 'shift_x': ref('shift_x'), 'shift_z': ref('shift_z'),
            'xz_scale': 0.25 / scale, 'y_scale': 0.0}

# continentalness = detail noise (vanilla octaves, scaled) + a very-low-frequency "continent" noise that
# groups land into distinct landmasses separated by connected oceans
write(f'{NS}/worldgen/noise/continents_mega.json', {'base_octave': P['mega_octave'], 'octave_count': 2,
      'base_amplitude': 1.0, 'amplitude_modifiers': [1.0, P['mega_second']]})
write(f'{NS}/worldgen/noise/continents_rift.json', {'base_octave': P['rift_octave'], 'octave_count': 2,
      'base_amplitude': 1.0, 'amplitude_modifiers': [1.0, P['rift_second']]})
# "rift" term: |noise| is small along the noise's zero-contours, which form a connected network;
# subtracting it there carves ocean channels that split land into separate continents.
write(DF + 'continents_detail.json', climate_noise('continentalness', P['scale_continents']))
write(DF + 'continents_mega.json', climate_noise('continents_mega', P['mega_scale']))
if P['rift_two']:
    write(f'{NS}/worldgen/noise/continents_rift2.json', {'base_octave': P['rift_octave'], 'octave_count': 2,
          'base_amplitude': 1.0, 'amplitude_modifiers': [1.0, P['rift_second']]})
    write(DF + 'continents_rift.json', {'type': 'minecraft:min', 'left': absf(climate_noise('continents_rift', P['rift_scale'])),
          'right': absf(climate_noise('continents_rift2', P['rift_scale']))})
else:
    write(DF + 'continents_rift.json', absf(climate_noise('continents_rift', P['rift_scale'])))
rift = mul(add(ref('continents_rift'), -P['rift_center']), P['rift_weight'])
write(DF + 'continents_raw.json', cache(add(add(mul(ref('continents_detail'), P['detail_weight']),
      mul(ref('continents_mega'), P['mega_weight'])), rift)))
B = P['cont_bias']
write(DF + 'continents.json', cache(spline_df(ref('continents_raw'), list(P['cont_low']) + [
    (P['coast_raw'], P['coast_raw'] - B), (1.5, 1.5 - B)])))
write(DF + 'erosion.json', cache(climate_noise('erosion', P['scale_erosion'])))
write(DF + 'ridges.json', cache(climate_noise('ridge', P['scale_ridges'])))
write(DF + 'ridges_folded.json', replace_refs(vload('worldgen/density_function/overworld/ridges_folded.json'), REFMAP))
write(DF + 'temperature.json', climate_noise('temperature', P['scale_temperature']))
write(DF + 'vegetation.json', climate_noise('vegetation', P['scale_vegetation']))

# biome-side weirdness: widen the river band (|w|<0.05) to |ridges| < river_band_raw
rb = P['river_band_raw']
bw_pts = [(-1.2, -1.2), (-1.0, -1.0), (-0.3, -0.2666), (-rb, -0.05), (0.0, 0.0), (rb, 0.05), (0.3, 0.2666), (1.0, 1.0), (1.2, 1.2)]
if P['biome_erosion_jitter']:
    # Biome-only erosion: identical to terrain erosion in mountains (< -0.375) and wetlands (> 0.45),
    # but in the ordinary-land middle band a faster noise is mixed in so plains/forest-type slices
    # are not stretched 4x like the terrain erosion.
    noise_copy('erosion', 'erosion_detail')
    # The result is clamped inside the band so mountain / windswept / swamp slices never appear on
    # terrain that was not shaped for them.
    k = P['biome_erosion_jitter']
    jit = {'type': 'minecraft:clamp', 'min': -0.37, 'max': 0.445,
           'input': add(ref('erosion'), mul(climate_noise('erosion_detail', P['biome_erosion_scale']), k))}
    write(DF + 'biome_erosion.json', {'type': 'minecraft:range_choice', 'input': ref('erosion'),
          'min_inclusive': -0.375, 'max_exclusive': 0.45, 'when_in_range': jit, 'when_out_of_range': ref('erosion')})
if P['variant_scale']:
    # Biome-only weirdness: magnitude follows the terrain ridges (river band, valley/peak slices stay
    # consistent with the terrain), but the sign - which only picks vanilla's biome *variants* - comes
    # from a faster noise so variant regions are not stretched 8x like the terrain ridges.
    noise_copy('ridge', 'variant')
    write(DF + 'biome_variant_sign.json', {'type': 'minecraft:range_choice',
          'input': climate_noise('variant', P['variant_scale']), 'min_inclusive': -1000000.0, 'max_exclusive': 0.0,
          'when_in_range': -1.0, 'when_out_of_range': 1.0})
    write(DF + 'biome_ridges.json', mul(absf(spline_df(ref('ridges'), bw_pts)), ref('biome_variant_sign')))
else:
    write(DF + 'biome_ridges.json', spline_df(ref('ridges'), bw_pts))

# vanilla shape splines with our coordinates
van_offset = vload('worldgen/density_function/overworld/offset.json')


def find_spline(d):
    if isinstance(d, dict):
        if d.get('type') == 'minecraft:spline':
            return d
        for v in d.values():
            r = find_spline(v)
            if r: return r
    return None

write(DF + 'offset_vanilla.json', cache(replace_refs(find_spline(van_offset), REFMAP)))

# relief amplification H(s_v)
rel = P['relief']
xs = [S(a) for a, b in rel]; ys = [S(b) for a, b in rel]
d = pchip(xs, ys); d[0] = 1.0; d[-1] = P['relief_tail_slope']
H = {'type': 'minecraft:spline', 'spline': spline(ref('offset_vanilla'), list(zip(xs, ys)), derivs=d)}

# uplift A(c) * V(e, |r|)
up = P['uplift']
A = spline_df(ref('continents'), [(c, h / 128.0) for c, h in up], flat_ends=True)
ar = absf(ref('ridges'))
vf, vt = P['valley_floor'], P['valley_top']
def Vr(scale):
    return spline(ar, [(0.0, 0.0), (vf, 0.0), (vt, scale), (1.0, scale)], derivs=[0, 0, 0, 0])
V = {'type': 'minecraft:spline', 'spline': spline(ref('erosion'), [
    (P['valley_erosion_full'], 1.0), (P['valley_erosion_cut'], Vr(1.0)),
    (P['basin_erosion_start'], Vr(1.0)), (P['basin_erosion_full'], Vr(P['basin_keep']))], derivs=[0, 0, 0, 0])}
uplift = mul(A, V)

# ocean deepening D(c) + trenches along ridge zero-lines in deep ocean
od = P['ocean_deepen']
D = spline_df(ref('continents'), [(c, h / 128.0) for c, h in od], flat_ends=True)
th = P['trench_halfwidth']
trench_r = spline(ar, [(0.0, P['trench_depth'] / 128.0), (th, 0.0)], derivs=[0, 0])
T = {'type': 'minecraft:spline', 'spline': spline(ref('continents'), [(-1.06, 0.0), (-1.0, trench_r), (-0.62, trench_r), (-0.5, 0.0)], derivs=[0, 0, 0, 0])}

DT = {'type': 'minecraft:max', 'left': add(D, T), 'right': P['ocean_floor_clamp'] / 128.0}
terrain = add(H, add(uplift, DT))
write(DF + 'offset_terrain.json', cache(terrain))
write(DF + 'offset.json', cache({'type': 'minecraft:lerp', 'alpha': {'type': 'minecraft:blend_alpha'},
                                 'first': {'type': 'minecraft:blend_offset'},
                                 'second': add(-0.50375, ref('offset_terrain'))}))

fac = replace_refs(vload('worldgen/density_function/overworld/factor.json'), REFMAP)
if P['factor_mul'] != 1.0:
    fac['input']['second'] = mul(fac['input']['second'], P['factor_mul'])
write(DF + 'factor.json', fac)
jag = replace_refs(vload('worldgen/density_function/overworld/jaggedness.json'), REFMAP)
jag['input']['second'] = mul(jag['input']['second'], P['jaggedness_mul'])
write(DF + 'jaggedness.json', jag)

write(DF + 'depth.json', add(copy.deepcopy(GRAD), ref('offset')))
cap = -0.50375 + S(P['biome_depth_cap_y'])
write(DF + 'biome_depth.json', add(copy.deepcopy(GRAD), add({'type': 'minecraft:min', 'left': ref('offset'), 'right': cap}, P['biome_depth_bias'])))

for nm in ['sloped_cheese', 'preliminary_surface_level', 'chunk_surface_level', 'caves/noodle']:
    o = vload(f'worldgen/density_function/overworld/{nm}.json')
    o = walk(o, fix_y_dependence)
    write(DF + nm + '.json', replace_refs(o, REFMAP))

fd = vload('worldgen/density_function/overworld/final_density.json')
fd = walk(fd, fix_y_dependence)
def taller_caves(d):
    if d.get('type') == 'minecraft:noise' and d.get('noise') == 'minecraft:cave_cheese':
        d = dict(d); d['y_scale'] = P['cheese_y_scale']
    if d.get('type') == 'minecraft:noise' and d.get('noise') == 'minecraft:cave_layer':
        d = dict(d); d['y_scale'] = P['cave_layer_y_scale']
    return d
fd = walk(fd, taller_caves)
write(DF + 'final_density.json', replace_refs(fd, REFMAP))

# ================================================================ material rules
surf = vload('worldgen/material_rule/overworld/surface.json')
YMAP = {97: 190, 74: 165, 256: 450}  # wooded-badlands coarse dirt, badlands sand/terracotta line, orange cap
def remap_y(d):
    if d.get('type') == 'minecraft:y_above' and 'absolute' in d.get('anchor', {}):
        y = d['anchor']['absolute']
        if y in YMAP:
            d = dict(d); d['anchor'] = {'absolute': YMAP[y]}
    return d
write(f'{NS}/worldgen/material_rule/overworld/surface.json', walk(surf, remap_y))

MOUNTAIN_BIOMES = ['minecraft:windswept_hills', 'minecraft:windswept_gravelly_hills', 'minecraft:windswept_forest',
                   'minecraft:meadow', 'minecraft:grove', 'minecraft:snowy_slopes', 'minecraft:frozen_peaks',
                   'minecraft:jagged_peaks', 'minecraft:stony_peaks', 'minecraft:cherry_grove']


def high_ore(noise, ylo, yfull, yhi, thr, prob, richness, block):
    """ore_vein rule placing small noise blobs of `block` in stone between ylo..yhi (faded in over ylo..yfull)."""
    blob = {'type': 'minecraft:noise', 'noise': f'{NS}:{noise}', 'xz_scale': 1.0, 'y_scale': 1.0}
    fade = ygrad(ylo, 0.0, yfull, prob)
    dens = {'type': 'minecraft:range_choice', 'input': 'minecraft:y', 'min_inclusive': float(ylo), 'max_exclusive': float(yhi),
            'when_in_range': {'type': 'minecraft:range_choice', 'input': blob, 'min_inclusive': thr, 'max_exclusive': 1000000.0,
                              'when_in_range': fade, 'when_out_of_range': 0.0},
            'when_out_of_range': 0.0}
    return {'type': 'minecraft:ore_vein', 'ore_block': block, 'raw_ore_block': block, 'filler_block': 'minecraft:stone',
            'raw_ore_chance': 0.0, 'density': dens, 'richness': richness, 'filler_gap': -1.0}

# Top-level sequence = vanilla's, with the surface rule re-pointed and the high-altitude ores inserted just
# before the underground rule (26.4 adds a trailing stone rule, replacing noise_settings.default_block).
van_seq = vload('worldgen/material_rule/overworld.json')['sequence']
SURF_COND = {'type': 'minecraft:condition', 'if_true': {'type': 'minecraft:above_preliminary_surface'},
             'then_run': 'minecraft:overworld/surface'}
assert SURF_COND in van_seq and 'minecraft:overworld/underground' in van_seq, 'unexpected vanilla overworld material rule'
ui = van_seq.index('minecraft:overworld/underground')
seq = [dict(SURF_COND, then_run=f'{NS}:overworld/surface') if r == SURF_COND else r for r in van_seq[:ui]]
tail = van_seq[ui:]
if P['high_ores']:
    write(f'{NS}/worldgen/material_rule/overworld/high_coal.json',
          high_ore('ore_coal_high', 200, 300, TOP, 0.62, 0.55, 0.55, 'minecraft:coal_ore'))
    write(f'{NS}/worldgen/material_rule/overworld/high_iron.json',
          high_ore('ore_iron_high', 300, 400, TOP, 0.66, 0.5, 0.5, 'minecraft:iron_ore'))
    write(f'{NS}/worldgen/material_rule/overworld/high_emerald.json',
          {'type': 'minecraft:condition', 'if_true': {'type': 'minecraft:biome', 'biome_is': MOUNTAIN_BIOMES},
           'then_run': high_ore('ore_emerald_high', 380, 460, TOP, 0.80, 0.35, 0.35, 'minecraft:emerald_ore')})
    seq += [f'{NS}:overworld/high_emerald', f'{NS}:overworld/high_iron', f'{NS}:overworld/high_coal']
seq += tail
write(f'{NS}/worldgen/material_rule/overworld.json', {'type': 'minecraft:sequence', 'sequence': seq})

# ================================================================ noise settings
ns = vload('worldgen/noise_settings/overworld.json')
ns['noise'] = {'min_y': P['min_y'], 'height': P['height']}
ns['sea_level'] = P['sea_level']
ns['material_rule'] = f'{NS}:overworld'
ns['noise_router'] = {
    'chunk_surface_level': ref('chunk_surface_level'),
    'continents': ref('continents'),
    'depth': ref('biome_depth'),
    'erosion': ref('biome_erosion') if P['biome_erosion_jitter'] else ref('erosion'),
    'final_density': ref('final_density'),
    'ridges': ref('biome_ridges'),
    'temperature': ref('temperature'),
    'vegetation': ref('vegetation'),
}
ns['aquifers'] = replace_refs(ns['aquifers'], REFMAP)
# debug labels are taken from the vanilla entries for the same functions (26.3 "N", 26.4 "Final Density", ...)
van_label = {d['function']: d['label'] for d in ns['debug_functions'] if isinstance(d['function'], str)}
ns['debug_functions'] = [{'label': van_label[f'minecraft:overworld/{n}'], 'function': ref(n)} for n in
                         ['final_density', 'continents', 'erosion', 'ridges', 'depth', 'preliminary_surface_level']]
spawn_map = {'minecraft:overworld/continents': ref('continents'), 'minecraft:overworld/erosion': ref('erosion'),
             'minecraft:overworld/ridges': ref('ridges'), 'minecraft:overworld/temperature': ref('temperature'),
             'minecraft:overworld/vegetation': ref('vegetation')}
ns['spawn_target'] = [{spawn_map[k]: v for k, v in t.items()} for t in ns['spawn_target']]
write(f'{NS}/worldgen/noise_settings/overworld.json', ns)

# ================================================================ dimension type
dt = vload('dimension_type/overworld.json')
dt['min_y'] = P['min_y']; dt['height'] = P['height']; dt['logical_height'] = P['height']
dt['attributes']['minecraft:visual/cloud_height'] = P['cloud_height']
write(f'{NS}/dimension_type/overworld.json', dt)

# ================================================================ world presets
normal = vload('worldgen/world_preset/normal.json')
write(f'{NS}/worldgen/world_preset/vanilla.json', normal)  # untouched vanilla "Default"
vast = copy.deepcopy(normal)
ow = vast['dimensions']['minecraft:overworld']
ow['type'] = f'{NS}:overworld'
ow['generator']['settings'] = f'{NS}:overworld'
write(f'{NS}/worldgen/world_preset/vastlands.json', vast)          # explicit alias
write('minecraft/worldgen/world_preset/normal.json', vast)          # OVERRIDE: Vastlands becomes the default
write('minecraft/tags/worldgen/world_preset/normal.json', {'replace': False, 'values': [f'{NS}:vanilla']})

# ================================================================ lang (assets alongside data/)
lang = {'generator.minecraft.normal': 'Vastlands', 'generator.vastlands.vanilla': 'Vanilla Default',
        'generator.vastlands.vastlands': 'Vastlands'}
lp = os.path.join(OUT, 'assets', NS, 'lang', 'en_us.json')
os.makedirs(os.path.dirname(lp), exist_ok=True)
json.dump(lang, open(lp, 'w'), indent=2)

# ================================================================ pack.mcmeta (this jar's Minecraft version only)
# One pack.mcmeta serves both the data pack and the resource pack (lang) of the mod; the range spans this
# version's resource and data formats. Loader metadata restricts each jar to its own Minecraft version.
fmt = MC_VERSIONS[MC]
with open(os.path.join(OUT, 'pack.mcmeta'), 'w') as f:
    json.dump({'pack': {'description': 'Vastlands: bigger oceans, wider rivers, higher terrain',
                        'min_format': fmt['resource_format'], 'max_format': fmt['data_format']}}, f, indent=2)
    f.write('\n')

print(f'[{MC}] wrote {len(written)} data files under {DATA}')
