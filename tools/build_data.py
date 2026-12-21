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
    '26.4': {'data_format': 129, 'resource_format': 104, 'ice_caves': True},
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
    # GLOBAL HORIZONTAL SCALE (0.4.0): every horizontal length of the Vastlands overworld is multiplied by this
    # (continents, basins, climate/biome zones, valleys, domain warp, lakes, ponds, dunes, coast features, underground
    # rivers). Implemented as "new world(x, z) = hscale-1.0 world(x / hscale, z / hscale)": all xz noise scales and
    # warp sampling are multiplied by 1/hscale, block lengths below are multiplied by hscale where they are used
    # (all length values in this block are the hscale = 1.0 values, i.e. 0.3.0), and per-block gradients by 1/hscale.
    # Values in router units (continentalness, ridges, erosion thresholds) scale by themselves. Not scaled: vertical
    # sizes, vanilla 3D noise / caves / jaggedness detail, and aquifer-mechanics margins (16x12x16 aquifer cells).
    # hscale = 1.0 together with the 0.3.0 values of the keys marked (0.4.0 ...) below reproduces the 0.3.0 data byte for byte.
    'hscale': 0.8,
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
    # (0.4.0 slope retune after hscale 0.8: valley_top 0.36 -> 0.38; valley cuts are the largest slope source)
    'valley_floor': 0.021, 'valley_top': 0.38,
    # erosion where uplift is fully kept (mountains are never cut by valleys)
    'valley_erosion_full': -0.5, 'valley_erosion_cut': -0.35,
    # wetland basins at high erosion (swamps etc. sit lower)
    'basin_erosion_start': 0.45, 'basin_erosion_full': 0.63, 'basin_keep': 0.5,
    # relief amplification of the vanilla offset (vanilla height -> new height)
    # (0.4.0 slope retune: 0.3.0 was 80->84, 90->102, 110->155, 150->290, 200->470, 250->580; hills amplified less)
    'relief': [(40.0, 40.0), (70.0, 70.0), (80.0, 82.0), (90.0, 97.0), (110.0, 138.0), (150.0, 262.0), (200.0, 452.0), (250.0, 568.0)],
    'relief_tail_slope': 0.8,
    # (0.4.0 slope retune: 1.7 / 1.3 in 0.3.0; less 3D-noise roughness and peak jaggedness)
    'jaggedness_mul': 1.4, 'factor_mul': 1.6,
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
    # 26.4 ice caves (see biome_depth): footprint = temperature/continentalness/humidity below these; lift in depth units
    'ice_cave_temperature': -0.2, 'ice_cave_continents': -0.15, 'ice_cave_humidity': 0.68, 'ice_cave_weirdness_min': -0.6,
    'ice_cave_lift': 0.1, 'ice_cave_min_y': -48,
    # taller caves: cheese / cave-layer y_scale (vanilla 0.6667 / 8.0)
    'cheese_y_scale': 0.5, 'cave_layer_y_scale': 6.0,
    # high-altitude ore supplements (vastlands only, via ore_vein material rules)
    'high_ores': True,
    # high-altitude lakes (see build_lakes / DESIGN.md "Lakes"); lengths in blocks
    'lakes': True,
    'lake_cell': 768,                 # one candidate lake per lake_cell x lake_cell cell
    'lake_chance': 0.9,               # share of cells with a candidate lake (before terrain checks)
    'lake_hash_scale': 0.375,         # dyadic (exact in float), see geom()
    'lake_radius': (16.0, 130.0),     # radius range (skewed to small lakes)
    'lake_elongation': 0.35,          # max extra length of the major axis (x1.35)
    'lake_shore_wobble': 0.28,        # shoreline irregularity (fraction of radius)
    'lake_depth': (3.0, 14.0),        # max water depth range (scaled with radius, +-20% random)
    'lake_max_depth': 20.0,           # lake beds are never deeper than this (natural hollows are filled up)
    'lake_rim_margin': 4.0,           # lake level is this far below the lowest of 5 terrain samples
    'lake_level_range': (90.0, 470.0),
    'lake_center_cut_max': 18.0,      # reject lakes whose centre would be carved deeper than this (slopes)
    'lake_bank_slope': (0.3, 0.02),   # bank height above the water: k1*t + k2*t^2 (t = blocks from shore)
    'lake_dam_slope': 1.0,            # outer slope of the small embankment where the ground is below the rim
    'lake_dam_reach': 16.0,           # ... which ends this far outside the active zone (never spreads into valleys)
    'lake_dam_top': 4.0, 'pond_dam_top': 4.0,  # embankment top above L (0.3.0: = rim margin, 4 / 2)
    'dam_hold': 14.0,                 # (0.4.0, lakes + ponds) embankment top held this much further out (aquifer reach)
    'lake_zone_active': 14.0,         # aquifer cells with the lake level: up to this far outside the shore
    'lake_zone_spread': 60.0,         # (cell-corner test) aquifer spread forced high inside 1.25R + this
    'lake_zone_surface': 90.0,        # aquifer surface_level = lake level (+ bank) inside 1.25R + this
    'lake_zone_dry': 100.0,           # no other aquifer water inside 1.25R + this
    'lake_aquifer_depth': 32.0,       # aquifer cells down to L - this get the lake level (covers the deepest water)
    'lake_smooth_zone': (20.0, 50.0), # 3D noise and jaggedness fade back in between these distances from shore
    'lake_seal_depth': 40.0,          # no noise caves from L - this up to the surface (below the aquifer cells above) ...
    'lake_biome_inset': -3.0,         # river biome from this far inside the shoreline
    'lake_seal_zone': 40.0,           # ... within this distance of the shore (fades over ~4 blocks; 0.3.0: 30, 0.4.0 covers the berm)
    'lake_rim_dist': 14.0,            # rim samples this far outside 1.25 R (x elongation)
    'lake_coast_margin': True,
    'lake_share_far': True,
    # SCALE-DEPENDENT: typical change of continentalness / |ridges| per block near coasts and rivers, used to turn
    # a lake/pond extent (blocks) into router-value margins for the coast/river clearance tests. They scale with
    # 1/scale_continents and 1/scale_ridges (re-derive them if the horizontal scales change)
    'water_c_per_block': 2.5e-4, 'water_r_per_block': 6e-4, 'water_river_r_per_block': 5.5e-4,           # rim samples reuse the centre's domain warp and continent mega/rift terms (cheaper)
    # small ponds (0.3.0): same mechanism as lakes on a finer grid (pond_cell divides lake_cell); lake cells take
    # precedence (no pond whose zone could touch a valid lake's zone); keys as for lakes
    'ponds': True,
    'pond_cell': 192,                 # one candidate pond per pond_cell x pond_cell cell (must divide lake_cell)
    'pond_chance': 0.95, 'pond_hash_scale': 0.40625,
    'pond_radius': (7.0, 15.0), 'pond_elongation': 0.25, 'pond_shore_wobble': 0.25,
    'pond_depth': (2.0, 5.0), 'pond_max_depth': 6.0, 'pond_rim_margin': 2.0, 'pond_level_range': (70.0, 470.0),
    'pond_center_cut_max': 7.0, 'pond_bank_slope': (0.3, 0.03), 'pond_dam_slope': 1.0, 'pond_dam_reach': 8.0,
    'pond_zone_active': 14.0,         # aquifer cells with the pond level: up to this far outside the shore
    'pond_box_west': 52.0, 'pond_box_east': 24.0,  # zone box beyond B (west side: aquifer surface footprint)
    'pond_aquifer_depth': 16.0, 'pond_smooth_zone': (28.0, 40.0),  # (0.4.0: was (8, 24); no 3D noise on the dam_hold berm)
    'pond_seal_depth': 16.0, 'pond_seal_zone': 36.0,  # (0.4.0: seal zone 16 -> 36, covers the berm)
   
    'pond_rim_dist': 10.0, 'pond_coast_margin': True,
    'pond_river_r': 0.05,             # |ridges| at the pond centre above this + ~5.5e-4 per block of pond extent (rivers)
}
if args.params:
    PARAMS.update(json.load(open(args.params)))
P = PARAMS
HS = float(P['hscale'])   # horizontal scale (see PARAMS 'hscale')
HF = 1.0 / HS             # xz noise-frequency factor
if HS != 1.0:
    # lake / pond cells: both multiples of 16 (aquifer spread grid, x>>4) and pond cells nest in lake cells, so the
    # lake cell is rounded to a multiple of 16 * (lake/pond ratio); the presence chance compensates the rounding so
    # candidates per km2 follow 1/hscale^2
    _ratio = P['lake_cell'] // P['pond_cell']
    _q = 16 * _ratio
    _lc = _q * max(1, round(P['lake_cell'] * HS / _q))
    _area = (P['lake_cell'] * HS / _lc) ** 2
    P['lake_chance'] = min(1.0, P['lake_chance'] / _area)
    P['pond_chance'] = min(1.0, P['pond_chance'] / _area)
    P['lake_cell'], P['pond_cell'] = _lc, _lc // _ratio
    for _k in ('lake_radius', 'pond_radius'):
        P[_k] = tuple(v * HS for v in P[_k])
    for _k in ('lake_rim_dist', 'pond_rim_dist'):
        P[_k] = P[_k] * HS
    for _k in ('water_c_per_block', 'water_r_per_block', 'water_river_r_per_block'):
        P[_k] = P[_k] * HF

VAN = os.path.join(args.vanilla, 'data', 'minecraft')
OUT = os.path.abspath(args.out)
DATA = os.path.join(OUT, 'data')
NS = 'vastlands'
TOP = P['min_y'] + P['height']  # 640 (exclusive)


def vload(rel):
    with open(os.path.join(VAN, rel)) as f:
        return json.load(f)


written = []
OBJ = {}  # rel path -> object, for cloning density-function chains (lakes)
for sub in ('vastlands', 'minecraft'):
    shutil.rmtree(os.path.join(DATA, sub), ignore_errors=True)


def write(rel, obj):
    path = os.path.join(DATA, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        json.dump(obj, f, indent=2)
        f.write('\n')
    written.append(rel)
    OBJ[rel] = obj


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
def floor_(a): return {'type': 'minecraft:floor', 'input': a}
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

def abs_coord(axis):
    """exact block coordinate for |c| < 16M (sum of clamped 1M-wide gradients; values are limited to +-1e6)"""
    parts = []
    for k in range(16):
        parts.append({'type': 'minecraft:gradient', 'axis': axis, 'from_coordinate': k * 1000000,
                      'to_coordinate': (k + 1) * 1000000, 'from_value': 0.0, 'to_value': 1000000.0})
        parts.append({'type': 'minecraft:gradient', 'axis': axis, 'from_coordinate': -k * 1000000,
                      'to_coordinate': -(k + 1) * 1000000, 'from_value': 0.0, 'to_value': -1000000.0})
    out = parts[0]
    for p_ in parts[1:]:
        out = add(out, p_)
    return out


if HS == 1.0:
    write(DF + 'shift_x.json', cache(mul({'type': 'minecraft:shift_a', 'noise': f'{NS}:shift'}, P['shift_scale'])))
    write(DF + 'shift_z.json', cache(mul({'type': 'minecraft:shift_b', 'noise': f'{NS}:shift'}, P['shift_scale'])))
else:
    # vanilla shift_a(x, z) = 4 * offset(x/4, 0, z/4), shift_b(x, z) = 4 * offset(z/4, x/4, 0), here sampled at
    # (x, z) / hscale: plain noise functions (shift_b needs the swapped axes: exact block coordinates as shifts)
    _sF = 0.25 * HF
    write(DF + 'shift_ax.json', cache(floor_(add(abs_coord('x'), 0.5))))
    write(DF + 'shift_az.json', cache(floor_(add(abs_coord('z'), 0.5))))
    write(DF + 'shift_x.json', cache(mul({'type': 'minecraft:noise', 'noise': f'{NS}:shift', 'xz_scale': _sF, 'y_scale': 0.0},
                                         4.0 * P['shift_scale'])))
    write(DF + 'shift_z.json', cache(mul({'type': 'minecraft:noise', 'noise': f'{NS}:shift', 'xz_scale': 0.0, 'y_scale': 0.0,
                                          'shift_x': mul(ref('shift_az'), _sF), 'shift_y': mul(ref('shift_ax'), _sF),
                                          'shift_z': 0.0}, 4.0 * P['shift_scale'])))


def climate_noise(noise, scale):
    return {'type': 'minecraft:noise', 'noise': f'{NS}:{noise}', 'shift_x': ref('shift_x'), 'shift_z': ref('shift_z'),
            'xz_scale': 0.25 / (scale * HS), 'y_scale': 0.0}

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

# ================================================================ high-altitude lakes and small ponds
# Flat-surfaced freshwater lakes in the uplands, made by the noise stage + aquifer (see DESIGN.md "Lakes").
# The plane is cut into lake cells (lake_cell blocks square). Per cell, pseudo-random constants (presence,
# radius, jitter, orientation, elongation, depth) come from a noise sampled at the cell centre (noise `shift_x`
# = distance to the centre). The lake level L is constant per cell: the terrain height is evaluated at the lake
# centre and four rim points by clones of the terrain density chain re-pointed at those points (domain warp
# included), L = floor(min(...)) - lake_rim_margin. The terrain is carved into a bowl below L and held at >= L
# around it (bank / small embankment), 3D noise is faded out near the lake, and the aquifer is told
# (surface_level = L, floodedness, spread) to fill the bowl with water exactly up to L.
# Ponds (0.3.0) are the same construction on a finer grid (pond_cell, which divides lake_cell) with small
# radii/depths and their own density functions under overworld/pond/*; lakes take precedence.
def num(v): return float(v)
def sub(a, b): return {'type': 'minecraft:sub', 'left': a, 'right': b}
def mn(a, b): return {'type': 'minecraft:min', 'left': a, 'right': b}
def mx(a, b): return {'type': 'minecraft:max', 'left': a, 'right': b}
def sq(a): return {'type': 'minecraft:square', 'input': a}
def sqrt_(a): return {'type': 'minecraft:sqrt', 'input': {'type': 'minecraft:max', 'left': a, 'right': 0.0}}
def clampf(a, lo, hi): return {'type': 'minecraft:clamp', 'input': a, 'min': num(lo), 'max': num(hi)}
def choose(inp, lo, hi, a, b):
    return {'type': 'minecraft:range_choice', 'input': inp, 'min_inclusive': num(lo), 'max_exclusive': num(hi),
            'when_in_range': a, 'when_out_of_range': b}
def ind(inp, lo, hi): return choose(inp, lo, hi, 1.0, 0.0)
BIG = 1000000.0
WKIND = ['lake']  # which water body build_water() is writing ('lake' or 'pond')


def lname(n):  # resource paths must be lower case: R -> _r, invE -> inv_e
    return ''.join('_' + ch.lower() if ch.isupper() else ch for ch in n)
def lref(n, kind=None): return ref((kind or WKIND[0]) + '/' + lname(n))
def lwrite(n, obj): write(DF + WKIND[0] + '/' + lname(n) + '.json', obj)


def _find_interp(o):
    if isinstance(o, dict):
        if o.get('type') in ('minecraft:interpolated', 'minecraft:upscale'):
            return o
        for v in o.values():
            r = _find_interp(v)
            if r: return r
    elif isinstance(o, list):
        for v in o:
            r = _find_interp(v)
            if r: return r
    return None


def interp(inp):
    """vanilla 4x8x4 cell interpolation node (26.3 `interpolated`, 26.4 `upscale`, copied from the vanilla noodle):
    the input is only evaluated at cell corners. Used for the per-block lake/pond terms in final_density so their
    per-column inputs (terrain clones) are not evaluated for all 256 columns of a chunk."""
    d = copy.deepcopy(_find_interp(vload('worldgen/density_function/overworld/caves/noodle.json')))
    d['input'] = inp
    return d


def cell_const(inp):
    """per-cell constants (lake/pond level, validity, centre height). (An 8-block interpolation grid for these was
    tried in the 0.3.0 merge and was slower in game; plain cache.)"""
    return cache(inp)


def build_water(kind):
    """Writes overworld/<kind>/* (kind 'lake' or 'pond'; parameters P['<kind>_*']); aquifer composition below."""
    WKIND[0] = kind
    Q = lambda k: P[f'{kind}_{k}']
    C = Q('cell')
    write(f'{NS}/worldgen/noise/{kind}_hash.json', {'base_octave': 0, 'octave_count': 1, 'base_amplitude': 1.0, 'amplitude_modifiers': [1.0]})
    if kind == 'lake':
        # shoreline wobble (~50-100 block features)
        write(f'{NS}/worldgen/noise/lake_shore.json', {'base_octave': -6, 'octave_count': 2, 'base_amplitude': 1.0, 'amplitude_modifiers': [1.0, 0.5]})
    else:
        # ponds: ~10-25 block features
        write(f'{NS}/worldgen/noise/pond_shore.json', {'base_octave': -4, 'octave_count': 2, 'base_amplitude': 1.0, 'amplitude_modifiers': [1.0, 0.5]})

    # ---- cell geometry, in block context (k=1) and in aquifer-spread context (k=16: the aquifer samples
    # fluid_level_spread at (x>>4, y/40, z>>4), so coordinates are scaled back up by 16 there)
    def geom(k, tag):
        for ax in 'xz':
            # position relative to the cell centre, in blocks: (k*c mod C) - C/2
            # rounded to whole blocks: the float gradient carries ~1e-3 jitter, and every per-cell constant below
            # must come out bit-identical in every column of the cell (0.3.0 merge fix; with a dyadic hash_scale the
            # hash-noise input is then exact, and so are the clone sample points)
            lwrite(f'{tag}l{ax}', floor_(add({'type': 'minecraft:gradient', 'axis': ax, 'tiling': 'repeat', 'from_coordinate': 0,
                                   'to_coordinate': C // k, 'from_value': -C / 2, 'to_value': C / 2}, 0.5)))
        sh = Q('hash_scale')
        def u(i):
            # pseudo-random constant per cell, ~uniform in [0,1): frac of a scaled noise sampled at the cell centre
            n_ = {'type': 'minecraft:noise', 'noise': f'{NS}:{kind}_hash', 'xz_scale': sh * k, 'y_scale': 0.0,
                  'shift_x': add(mul(lref(f'{tag}lx'), -sh), 1000.0 * i + 0.5),
                  'shift_z': add(mul(lref(f'{tag}lz'), -sh), 700.0 * i + 0.25)}
            # triangle wave of the scaled noise (continuous in v): the noise input is rebuilt per column from float
            # gradients, so v carries ~1e-3 jitter; a plain frac(v) jumped by 1 wherever v sat near an integer,
            # splitting a lake/pond into two halves with different constants (0.3.0 merge fix)
            v = mul(add(n_, 1.0), 23.0)
            return cache(mul(absf(sub(sub(v, floor_(v)), 0.5)), 2.0))
        for i, nm in enumerate(['up', 'ur', 'ujx', 'ujz', 'uo', 'ue', 'ud']):
            lwrite(f'{tag}{nm}', u(i))
        lwrite(f'{tag}present', cache(ind(lref(f'{tag}up'), 0.0, Q('chance'))))
        r0, r1 = Q('radius')
        rs = [(0.0, r0), (0.5, r0 + 0.25 * (r1 - r0)), (0.8, r0 + 0.64 * (r1 - r0)), (1.0, r1)] if kind == 'lake' else \
             [(0.0, r0), (0.5, r0 + 0.33 * (r1 - r0)), (0.8, r0 + 0.67 * (r1 - r0)), (1.0, r1)]
        e = Q('elongation')
        lwrite(f'{tag}E', cache(add(1.0, mul(lref(f'{tag}ue'), e))))
        lwrite(f'{tag}invE', cache(spline_df(lref(f'{tag}ue'), [(t / 4, 1.0 / (1 + e * t / 4)) for t in range(5)])))
        Rd = spline_df(lref(f'{tag}ur'), rs)
        if kind == 'pond':
            # the pond's zone box (below) must fit its cell: B = E (R + zone_active) / (1 - wobble) <= rmax_b. With
            # smaller cells (hscale < 1) the largest / most elongated candidates would not fit and would be dropped;
            # their radius is capped instead (keeps the pond count per cell; only binds where needed)
            rmax_b = (C - 16.0 - Q('box_west') - Q('box_east')) / 2.0 * (1.0 - Q('shore_wobble')) * 0.99
            if rmax_b / (1.0 + e) - Q('zone_active') < r1:
                Rd = mn(Rd, sub(mul(lref(f'{tag}invE'), rmax_b), Q('zone_active')))
        lwrite(f'{tag}R', cache(Rd))
        # cos/sin of a random angle in [0, pi)
        import math
        lwrite(f'{tag}ca', cache(spline_df(lref(f'{tag}uo'), [(t / 8, math.cos(math.pi * t / 8)) for t in range(9)],
                                           derivs=[-math.pi * math.sin(math.pi * t / 8) for t in range(9)])))
        lwrite(f'{tag}sa', cache(spline_df(lref(f'{tag}uo'), [(t / 8, math.sin(math.pi * t / 8)) for t in range(9)],
                                           derivs=[math.pi * math.cos(math.pi * t / 8) for t in range(9)])))
        # jitter of the centre, limited so the whole zone stays inside its cell
        if kind == 'lake':
            zone = Q('zone_dry')
            jmax = mx(sub(C / 2 - 8.0, mul(lref(f'{tag}E'), add(mul(lref(f'{tag}R'), 1.25), zone))), 0.0)
            lwrite(f'{tag}jx', cache(floor_(add(mul(sub(mul(lref(f'{tag}ujx'), 2.0), 1.0), jmax), 0.5))))
            lwrite(f'{tag}jz', cache(floor_(add(mul(sub(mul(lref(f'{tag}ujz'), 2.0), 1.0), jmax), 0.5))))
        else:
            # ponds: axis-aligned zone boxes around the centre (see pond zones below), B = outer radius of the
            # active aquifer cells (water outline incl. elongation + wobble, plus zone_active). The boxes reach
            # 48 blocks further west (the aquifer samples surface levels up to 48 blocks west of a cell).
            lwrite(f'{tag}B', cache(mul(mul(lref(f'{tag}E'), add(lref(f'{tag}R'), Q('zone_active'))), 1.0 / (1.0 - Q('shore_wobble')))))
            Bx = lref(f'{tag}B'); h_ = C / 2 - 8.0; zw, ze = Q('box_west'), Q('box_east')
            lo, hi = add(-h_ + zw, Bx), sub(h_ - ze, Bx)
            lwrite(f'{tag}fits', cache(ind(sub(hi, lo), 0.0, BIG)))
            lwrite(f'{tag}jx', cache(floor_(add(add(lo, mul(lref(f'{tag}ujx'), mx(sub(hi, lo), 0.0))), 0.5))))
            lwrite(f'{tag}jz', cache(floor_(add(mul(sub(mul(lref(f'{tag}ujz'), 2.0), 1.0), mx(sub(h_ - ze, Bx), 0.0)), 0.5))))
        lwrite(f'{tag}dx', cache(sub(lref(f'{tag}lx'), lref(f'{tag}jx'))))
        lwrite(f'{tag}dz', cache(sub(lref(f'{tag}lz'), lref(f'{tag}jz'))))
        along = add(mul(lref(f'{tag}ca'), lref(f'{tag}dx')), mul(lref(f'{tag}sa'), lref(f'{tag}dz')))
        across = sub(mul(lref(f'{tag}ca'), lref(f'{tag}dz')), mul(lref(f'{tag}sa'), lref(f'{tag}dx')))
        lwrite(f'{tag}rho', cache(sqrt_(add(sq(mul(along, lref(f'{tag}invE'))), sq(mul(across, lref(f'{tag}E')))))))
        # zone distance (no shore wobble): <0 inside 1.25 R
        lwrite(f'{tag}tzone', cache(sub(lref(f'{tag}rho'), mul(lref(f'{tag}R'), 1.25))))
    geom(1, '')
    geom(16, 'c_')

    # ---- terrain height at the centre and 4 rim points: clones of the terrain chain. The clones use the land
    # terrain before coast shaping (offset_terrain_land); water bodies that could reach cliffs/deltas/fjords are
    # rejected below, and the carving is applied relative to the actual (coast-shaped) terrain.
    chain = ['continents_detail', 'continents_mega', 'continents_rift', 'continents_raw', 'continents', 'erosion',
             'ridges', 'ridges_folded', 'offset_vanilla', 'offset_terrain_land']
    X, Z = abs_coord('x'), abs_coord('z')
    lwrite('ax', cache(floor_(add(X, 0.5)))); lwrite('az', cache(floor_(add(Z, 0.5))))
    lwrite('ds', cache(floor_(add(mul(mul(lref('E'), lref('R')), 1.25), Q('rim_dist') + 0.5))))
    pts = [('p0', 0, 0), ('p1', 1, 0), ('p2', -1, 0), ('p3', 0, 1), ('p4', 0, -1)]
    if kind == 'pond':
        # ponds: centre + 2 rim points; the -x/-z rim heights are mirrored (2 h0 - h), i.e. a planar slope estimate
        # plus the one-sided drop (cheaper: 3 terrain clones instead of 5)
        pts = [('p0', 0, 0), ('p1', 1, 0), ('p3', 0, 1)]
    for pn, ox, oz in pts:
        # Δ = sample point - current column, in blocks
        dX = sub(mul(lref('ds'), float(ox)), lref('dx')) if ox else mul(lref('dx'), -1.0)
        dZ = sub(mul(lref('ds'), float(oz)), lref('dz')) if oz else mul(lref('dz'), -1.0)
        lwrite(f'{pn}_dx', cache(dX)); lwrite(f'{pn}_dz', cache(dZ))
        DX, DZ = lref(f'{pn}_dx'), lref(f'{pn}_dz')
        ss = P['shift_scale']
        # vanilla shift_a(x,z) = 4*offset(x/4, 0, z/4); shift_b(x,z) = 4*offset(z/4, x/4, 0); evaluated at the point
        # (with hscale: sampled at (x, z) / hscale, as shift_x / shift_z)
        sF = 0.25 * HF
        wx = mul({'type': 'minecraft:noise', 'noise': f'{NS}:shift', 'xz_scale': sF, 'y_scale': 0.0,
                  'shift_x': mul(DX, sF), 'shift_z': mul(DZ, sF)}, 4.0 * ss)
        wz = mul({'type': 'minecraft:noise', 'noise': f'{NS}:shift', 'xz_scale': sF, 'y_scale': 0.0,
                  'shift_x': mul(add(sub(lref('az'), lref('ax')), DZ), sF),
                  'shift_y': mul(add(lref('ax'), DX), sF),
                  'shift_z': mul(lref('az'), -sF)}, 4.0 * ss)
        # ponds (rim points <= ~60 blocks from the centre): the domain warp and the very-low-frequency continent
        # terms (mega, rift) are taken at the centre for all 5 points (cheaper; still constant per cell)
        shared = (kind == 'pond' or P.get('lake_share_far')) and pn != 'p0'
        wp = 'p0' if shared else pn
        if not shared:
            lwrite(f'{pn}_wx', cache(wx)); lwrite(f'{pn}_wz', cache(wz))
        rmap = {ref(c): lref(f'{pn}_{c}') for c in chain}
        if shared:
            rmap.update({ref(c): lref(f'p0_{c}') for c in ('continents_mega', 'continents_rift')})

        def repoint(d, wp=wp, DX=DX, DZ=DZ):
            if d.get('type') == 'minecraft:noise' and d.get('shift_x') == ref('shift_x'):
                d = dict(d)
                s_ = d['xz_scale']
                d['shift_x'] = add(lref(f'{wp}_wx'), mul(DX, s_))
                d['shift_z'] = add(lref(f'{wp}_wz'), mul(DZ, s_))
            return d
        cl = [c for c in chain if not (shared and c in ('continents_mega', 'continents_rift'))]
        cl += (['temperature'] if pn == 'p0' and COAST and Q('coast_margin') else [])
        for c in cl:
            o = OBJ[DF + c + '.json']
            o = walk(replace_refs(copy.deepcopy(o), rmap), repoint)
            lwrite(f'{pn}_{c}', o)
        lwrite(f'{pn}_h', cache(add(63.5, mul(lref(f'{pn}_offset_terrain_land'), 128.0))))
    if kind == 'pond':
        # terrain height at the pond centre in the aquifer-spread context (coordinates = block / 16, see geom(16)):
        # a clone of the chain with noise scales x16; used to limit the forced spread to the Y bands near the pond
        DX, DZ = mul(lref('c_dx'), -1.0), mul(lref('c_dz'), -1.0)
        ss = P['shift_scale']
        sF = 0.25 * HF
        lwrite('cp0_wx', cache(mul({'type': 'minecraft:noise', 'noise': f'{NS}:shift', 'xz_scale': 16.0 * sF, 'y_scale': 0.0,
                                    'shift_x': mul(DX, sF), 'shift_z': mul(DZ, sF)}, 4.0 * ss)))
        lwrite('cp0_wz', cache(mul({'type': 'minecraft:noise', 'noise': f'{NS}:shift', 'xz_scale': 16.0 * sF, 'y_scale': 0.0,
                                    'shift_x': mul(add(mul(sub(lref('az'), lref('ax')), 16.0), DZ), sF),
                                    'shift_y': mul(add(mul(lref('ax'), 16.0), DX), sF),
                                    'shift_z': mul(lref('az'), -16.0 * sF)}, 4.0 * ss)))
        rmap = {ref(c): lref(f'cp0_{c}') for c in chain}

        def repoint16(d, DX=DX, DZ=DZ):
            if d.get('type') == 'minecraft:noise' and d.get('shift_x') == ref('shift_x'):
                d = dict(d)
                s_ = d['xz_scale']
                d['xz_scale'] = s_ * 16.0
                d['shift_x'] = add(lref('cp0_wx'), mul(DX, s_))
                d['shift_z'] = add(lref('cp0_wz'), mul(DZ, s_))
            else:
                assert d.get('type') != 'minecraft:noise', d
            return d
        for c in chain:
            lwrite(f'cp0_{c}', walk(replace_refs(copy.deepcopy(OBJ[DF + c + '.json']), rmap), repoint16))
        lwrite('cp0_h', cache(add(63.5, mul(lref('cp0_offset_terrain_land'), 128.0))))
    hmin = lref('p0_h')
    for pn, _, _ in pts[1:]:
        hmin = mn(hmin, lref(f'{pn}_h'))
        if kind == 'pond':
            hmin = mn(hmin, sub(mul(lref('p0_h'), 2.0), lref(f'{pn}_h')))
    lwrite('L', cell_const(floor_(sub(hmin, Q('rim_margin')))))
    lwrite('p0_hc', cell_const(lref('p0_h')))
    ylo, yhi = Q('level_range')
    valid = mul(mul(lref('present'), ind(lref('L'), ylo, yhi)),
                ind(sub(lref('p0_h'), lref('L')), -BIG, Q('center_cut_max')))
    # dbg_*: individual acceptance tests, for the harness probe only (not referenced by the generator)
    lwrite('dbg_level', ind(lref('L'), ylo, yhi)); lwrite('dbg_cut', ind(sub(lref('p0_h'), lref('L')), -BIG, Q('center_cut_max')))
    # extent of the terrain change around the centre (blocks), for the clearance tests below
    ext = add(lref('ds'), 20.0 * HS)
    if COAST and Q('coast_margin'):
        # FEATURE:coast clearance: no water body where coast shaping could reach it. Coast band (cliffs, deltas)
        # ends at continentalness -0.04; fjords are cold (T < -0.2), selected by coast_fjord > 0 and reach
        # |ridges| < 0.15 up to c = 0.42. Gradients near coasts ~2.5e-4 (c) and ~6e-4 (|r|) per block.
        _hb = (lambda v: v) if HF == 1.0 else (lambda v: mul(v, HF))   # block offset -> noise units
        cfj = {'type': 'minecraft:noise', 'noise': f'{NS}:coast_fjord', 'xz_scale': HF, 'y_scale': 0.0,
               'shift_x': _hb(lref('p0_dx')), 'shift_z': _hb(lref('p0_dz'))}
        c0, r0_ = lref('p0_continents'), absf(lref('p0_ridges'))
        # inside the coast band only where neither a cliff nor a delta can form: cliff selection noise (+ cold
        # boost) below its threshold and delta selection noise below its threshold (or cold), with a margin for the
        # noise change across the extent (both noises are ~2k-block features)
        def cnoise(nm):
            return {'type': 'minecraft:noise', 'noise': f'{NS}:coast_{nm}', 'xz_scale': HF, 'y_scale': 0.0,
                    'shift_x': _hb(lref('p0_dx')), 'shift_z': _hb(lref('p0_dz'))}
        marg = mul(ext, 2e-4 * HF)
        cold_p0 = ind(lref('p0_temperature'), -BIG, coast.COLD[1] + 0.03)
        cliff_free = ind(add(add(cnoise('cliff'), mul(cold_p0, coast.CLIFF_COLD_BOOST)), marg), -BIG, coast.CLIFF_T)
        delta_free = clampf(add(ind(lref('p0_temperature'), -BIG, coast.COLD[0] - 0.03),
                                ind(add(cnoise('delta'), marg), -BIG, coast.DELTA_T)), 0.0, 1.0)
        coast_ok = clampf(add(ind(sub(c0, mul(ext, P['water_c_per_block'])), -0.04, BIG),
                              mul(ind(sub(c0, mul(ext, P['water_c_per_block'])), -0.15, BIG), mul(cliff_free, delta_free))), 0.0, 1.0)
        fj_far = add(ind(sub(c0, mul(ext, P['water_c_per_block'])), 0.42, BIG), ind(sub(r0_, mul(ext, P['water_r_per_block'])), 0.15, BIG))
        fjord_ok = choose(lref('p0_temperature'), -BIG, -0.17, choose(cfj, -0.03, BIG, clampf(fj_far, 0.0, 1.0), 1.0), 1.0)
        valid = mul(valid, mul(coast_ok, fjord_ok))
        lwrite('dbg_coast', mul(coast_ok, fjord_ok))
    if kind == 'pond':
        valid = mul(valid, lref('fits'))
        # no pond near a river (|ridges| small along river lines)
        valid = mul(valid, ind(sub(absf(lref('p0_ridges')), mul(ext, P['water_river_r_per_block'])), Q('river_r'), BIG))
        lwrite('dbg_river', ind(sub(absf(lref('p0_ridges')), mul(ext, P['water_river_r_per_block'])), Q('river_r'), BIG))
    if kind == 'pond' and P['lakes']:
        # lakes take precedence: the pond's whole zone must stay clear of a valid lake's zone. Pond cells nest in
        # lake cells, so the lake geometry seen at this column is the one of the pond's lake cell.
        ox_, oz_ = sub(lref('dx', 'lake'), lref('dx')), sub(lref('dz', 'lake'), lref('dz'))  # pond centre - lake centre
        al = add(mul(lref('ca', 'lake'), ox_), mul(lref('sa', 'lake'), oz_))
        ac = sub(mul(lref('ca', 'lake'), oz_), mul(lref('sa', 'lake'), ox_))
        rho_l = sqrt_(add(sq(mul(al, lref('inv_e', 'lake'))), sq(mul(ac, lref('E', 'lake')))))
        # pond zone boxes lie within sqrt(2) * (B + box_west) of the centre; they must stay clear of the lake's active
        # aquifer cells plus their surface footprint (shore + zone_active + 64; rho <= E * distance)
        pond_ext = sqrt_(add(sq(add(lref('B'), Q('box_west'))), sq(add(lref('B'), Q('box_east')))))
        clear = sub(sub(rho_l, mul(lref('R', 'lake'), 1.0 / (1.0 - P['lake_shore_wobble']))),
                    add(P['lake_zone_active'] + 64.0, mul(pond_ext, lref('E', 'lake'))))
        lake_ok = choose(lref('valid', 'lake'), 0.5, 2.0, ind(clear, 0.0, BIG), 1.0)
        valid = mul(valid, lake_ok)
        lwrite('dbg_lake', lake_ok)
    lwrite('valid', cell_const(valid))

    # ---- shape at this column
    lwrite('shore', {'type': 'minecraft:noise', 'noise': f'{NS}:{kind}_shore', 'xz_scale': HF, 'y_scale': 0.0})
    lwrite('rhow', cache(mul(lref('rho'), add(1.0, mul(lref('shore'), Q('shore_wobble'))))))
    lwrite('t', cache(sub(lref('rhow'), lref('R'))))            # blocks outside the shoreline (<0: in the water)
    d0, d1 = Q('depth')
    if kind == 'lake':
        depth = mul(clampf(add(2.5, mul(lref('R'), 0.1 * HF)), d0, d1), add(0.8, mul(lref('ud'), 0.4)))
    else:  # (depths follow the radius at hscale 1, i.e. R / hscale: vertical sizes are not scaled)
        depth = clampf(mul(add(1.5, mul(lref('R'), 0.22 * HF)), add(0.8, mul(lref('ud'), 0.4))), d0, d1)
    r2 = sq(mul(lref('rhow'), {'type': 'minecraft:reciprocal', 'input': lref('R')}))
    k1, k2 = Q('bank_slope')
    tpos = mx(lref('t'), 0.0)
    # bowl profile: lakes parabolic; ponds flat-bottomed (full depth inside r < 0.6) so small ponds survive the
    # 4-block horizontal / 8-block vertical interpolation of the noise stage
    prof = sub(1.0, r2) if kind == 'lake' else mn(mul(sub(1.0, r2), 1.6), 1.0)
    bowl = choose(lref('t'), -BIG, 0.0, mul(mul(depth, -1.0), prof), add(mul(tpos, k1), mul(sq(tpos), k2)))
    rim, ma = Q('rim_margin'), Q('zone_active')
    # embankment: flat top (bank profile, at most `rim` above L) out to zone_active + dam_hold, then dam_slope down;
    # dam_hold (0.4.0) covers the reach of the active aquifer cells' random locations beyond zone_active, so no
    # block outside the bank can take the water level from an active cell (pond-level spills on downhill sides)
    mh = ma + P.get('dam_hold', 0.0)
    dam = choose(lref('t'), -BIG, 0.0, -BIG,
                 choose(lref('t'), 0.0, mh + Q('dam_reach'),
                        mn(mul(tpos, k1), sub(Q('dam_top'), mul(mx(sub(lref('t'), mh), 0.0), Q('dam_slope')))), -BIG))
    h0 = add(63.5, mul(ref('offset_terrain_base'), 128.0))
    bedmin = choose(lref('t'), -BIG, 0.0, sub(lref('L'), Q('max_depth')), -BIG)  # only under the water
    newh = mx(mx(mn(h0, add(lref('L'), bowl)), add(lref('L'), dam)), bedmin)
    # `near`: cheap per-column gate (candidate present and within reach of its shore) tested before `valid`, so
    # point samplers (biome source, aquifer, surface) only evaluate the terrain clones near a candidate lake/pond
    reach = max(mh + Q('dam_reach'), Q('smooth_zone')[1], Q('seal_zone')) + 2.0
    lwrite('near', cache(choose(lref('present'), 0.5, 2.0, ind(lref('t'), -BIG, reach), 0.0)))
    def gated(v, other):
        return choose(lref('near'), 0.5, 2.0, choose(lref('valid'), 0.5, 2.0, v, other), other)
    lwrite('delta', cache(gated(sub(newh, h0), 0.0)))
    # cave seal: no noise caves in the bed / banks between L - seal_depth and the designed surface,
    # within seal_zone blocks of the shore (keeps cave openings from breaching the rim below the water level;
    # also applied after the underground-river carve, so river tunnels cannot breach a bed either)
    sd, sz = Q('seal_depth'), Q('seal_zone')
    surf_h = add(h0, lref('delta'))
    # interpolated (cell corners only, see interp); the surface ramp is gentle (0.1/block) so linear
    # interpolation over 8-block cells keeps the top of the seal within ~1-2 blocks of the designed surface
    seal = mn(mn(mul(sub(sz, lref('t')), 0.1), mul(sub('minecraft:y', sub(lref('L'), sd)), 0.1)),
              mn(mul(sub(surf_h, 'minecraft:y'), 0.1), 0.4))
    lwrite('seal', interp(gated(seal, -1.0)))
    if kind == 'pond':
        # explicit (non-interpolated) bowl: the noise stage interpolates final_density over 8-block vertical cells
        # and terrain density is quartered above the surface, which lifts a few-block-deep bowl by up to ~3 blocks
        # (small ponds came out dry); air from the designed bed up to L + 3 inside the shoreline
        # (2D inputs interpolated from cell corners: in-bowl indicator, L, designed surface; exact in Y)
        lwrite('bowl_i', interp(choose(lref('t'), -BIG, 0.0, gated(1.0, 0.0), 0.0)))
        lwrite('l_i', interp(lref('L')))
        lwrite('surf_i', interp(cache(surf_h)))
        lwrite('carve', choose(lref('bowl_i'), 0.5, 2.0, choose(sub('minecraft:y', lref('l_i')), -BIG, 3.0,
                                                                mul(sub(lref('surf_i'), 'minecraft:y'), 0.2), 1.0), 1.0))
    if kind == 'lake':
        # biome: lake water surfaces get weirdness 0 (vanilla's river band), so lakes are river / frozen river biome
        # (fish, seagrass, no village starts on the water) where vanilla would put a river in a valley there
        lwrite('biome_ridges', choose(mul(lref('present'), ind(lref('tzone'), -BIG, 0.0)), 0.5, 2.0,
                                      choose(lref('t'), -BIG, P['lake_biome_inset'],
                                             choose(lref('valid'), 0.5, 2.0, 0.0, ref('biome_ridges')), ref('biome_ridges')),
                                      ref('biome_ridges')))
    # 3D-noise / jaggedness fade near the water (1 = untouched)
    f0, f1 = Q('smooth_zone')
    lwrite('keep', cache(gated(spline_df(lref('t'), [(f0, 0.0), (f1, 1.0)], flat_ends=True), 1.0)))

    # ---- aquifer inputs (Aquifer.NoiseBasedAquifer: a partially flooded aquifer cell gets the level
    # min(lowest surface_level over a ~64x32 block footprint, cell middle + 10 * spread); floodedness in (0.4, 0.8)
    # = partially flooded, < 0.4 = dry). `outer` values outside this kind's zones.
    # nested range_choice: in sampleValue mode (how the aquifer reads these) only the taken branch is evaluated,
    # so the cheap per-cell tests (presence, distance) come first and the terrain clones are only sampled near water
    if kind == 'lake':
        zone_s = mul(lref('present'), ind(lref('tzone'), -BIG, Q('zone_surface')))
        lwrite('surface', add(lref('L'), clampf(mul(tpos, 0.5), 0.0, 30.0)))
        lwrite('zone_s', cache(zone_s))
        zone_d = mul(lref('present'), ind(lref('tzone'), -BIG, Q('zone_dry')))
        lwrite('zone_d', cache(zone_d))
        lwrite('spread_zone', mul(lref('c_present'), ind(lref('c_tzone'), -BIG, Q('zone_spread'))))
    else:
        # ponds: one box (x from -(B + box_west) to B + box_east, z +-(B + box_east)) holds the surface level at L
        # (flat, so every active cell's 13-point footprint minimum is exactly L) and is 'dry' outside the active
        # cells; the forced spread covers the 16-block grid squares of the active cells (|dx|,|dz| <= B + 12 from
        # the square centre) but only in the 40-block spread bands near the pond (centre height h: the level is
        # within h-7..h-2, active cells down to L - aquifer_depth); 'dry' covers those bands too (Y >= h - 80), so
        # deeper aquifers under ponds stay vanilla.
        zw, ze = Q('box_west'), Q('box_east')
        def box(dx_, dz_, w_, e_):
            return choose(sub(dx_, mul(lref('B'), -1.0)), -w_, BIG, choose(sub(dx_, lref('B')), -BIG, e_,
                          choose(sub(absf(dz_), lref('B')), -BIG, e_, 1.0, 0.0), 0.0), 0.0)
        lwrite('box', cache(box(lref('dx'), lref('dz'), zw, ze)))
        lwrite('surface', add(lref('L'), 0.0))
        lwrite('zone_s', choose(lref('present'), 0.5, 2.0, lref('box'), 0.0))
        lwrite('zone_d', choose(lref('present'), 0.5, 2.0, choose(lref('box'), 0.5, 2.0,
                                ind(sub('minecraft:y', lref('p0_hc')), -80.0, BIG) if P.get('pond_zone_band', True) else 1.0, 0.0), 0.0))
        cbox = choose(sub(absf(add(lref('c_dx'), 8.0)), lref('c_B')), -BIG, 12.0,
                      choose(sub(absf(add(lref('c_dz'), 8.0)), lref('c_B')), -BIG, 12.0, 1.0, 0.0), 0.0)
        lwrite('spread_zone', choose(lref('c_present'), 0.5, 2.0, choose(cbox, 0.5, 2.0,
                                     ind(sub(mul('minecraft:y', 40.0), lref('cp0_h')), -77.0, 23.0), 0.0), 0.0))
    return Q


def water_active(kind, dry):
    """floodedness inside kind's dry zone: lake level in the active cells, `dry` elsewhere"""
    WKIND[0] = kind
    Q = lambda k: P[f'{kind}_{k}']
    return choose(lref('t'), -BIG, Q('zone_active'),
                  choose(lref('valid'), 0.5, 2.0,
                         choose(sub('minecraft:y', lref('L')), -Q('aquifer_depth'), BIG, 0.6, dry), dry), dry)


DT = {'type': 'minecraft:max', 'left': add(D, T), 'right': P['ocean_floor_clamp'] / 128.0}
terrain = add(H, add(uplift, DT))

# ---------------------------------------------------------------- feature composition (0.3.0)
# terrain:      land (base) -> coast (cliffs/fjords/deltas) -> lakes + ponds (carving relative to the coast-shaped
#               terrain; levels from clones of the land terrain, placement clear of coast shaping) -> dunes (relief
#               faded out near lakes/ponds and on low ground, which then includes lake/pond banks and deltas)
# final_density: caves -> underground-river carve (min) -> lake/pond seal (max) -> + beardifier
# aquifers:     vanilla -> underground rivers (floodedness/exclusion) -> lakes/ponds (their zones take precedence,
#               except that the river override still applies inside their dry zones below the active cells)
# router:       lakes (weirdness) -> coast.apply_router last
COAST = P.get('coast', True)  # FEATURE:coast on/off -- coastal variety: sea cliffs, cold-region fjords, river deltas (tools/features/coast.py)
DUNES = P.get('dunes', True)  # FEATURE:dunes on/off -- desert dune relief (tools/features/dunes.py)
UNDERRIVER = P.get('underriver_on', True)  # FEATURE:underriver on/off -- underground rivers + lava tunnels (tools/features/underriver.py)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, 'features'))
write(DF + 'offset_terrain_land.json', cache(terrain))
terrain = ref('offset_terrain_land')
# FEATURE:coast begin
if COAST:
    import coast
    COAST_CTX = argparse.Namespace(write=write, ref=ref, spline=spline, spline_df=spline_df, add=add, mul=mul, absf=absf,
                                   cache=cache, S=S, P=P, NS=NS, DF=DF)
    terrain = coast.apply_terrain(COAST_CTX, terrain)
# FEATURE:coast end
# FEATURE:underriver begin (built here so lakes/ponds can wrap its aquifer override)
if UNDERRIVER:
    from features import underriver
    UR = underriver.build(write, NS, ref('offset'), vload('worldgen/density_function/overworld/caves/noodle.json'),
                          dict(P.get('underriver') or {}, hscale=HS))
# FEATURE:underriver end


def ur_fl(f):
    """underground-river floodedness wrap (identity when the feature is off)"""
    return UR.wrap_aquifers({'fluid_level_floodedness': f, 'exclusion': 0.0})['fluid_level_floodedness'] if UNDERRIVER else f


WATER = [k for k in ('lake', 'pond') if P[k + 's']]
if WATER:
    write(DF + 'offset_terrain_base.json', cache(terrain))
    for k in WATER:
        build_water(k)
    terrain = add(ref('offset_terrain_base'), mul(lref('delta', 'lake'), 1.0 / 128.0)) if 'lake' in WATER else ref('offset_terrain_base')
    if 'pond' in WATER:
        terrain = add(terrain, mul(lref('delta', 'pond'), 1.0 / 128.0))
    keep = lref('keep', WATER[0])
    for k in WATER[1:]:
        keep = mn(keep, lref('keep', k))
    write(DF + 'water_keep.json', cache(keep))
# FEATURE:dunes begin
if DUNES:
    import importlib.util
    _spec = importlib.util.spec_from_file_location('vl_dunes', os.path.join(HERE, 'features', 'dunes.py'))
    _dunes = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(_dunes)
    # mask inputs = what the biome source sees (coast-steered continents/erosion when FEATURE:coast is on)
    terrain = _dunes.apply(write, NS, ref, {
        'temperature': ref('temperature'),
        'continents': ref('coast/biome_continents') if COAST else ref('continents'), 'ridges': ref('ridges'),
        'erosion': ref('coast/biome_erosion') if COAST else (ref('biome_erosion') if P['biome_erosion_jitter'] else ref('erosion'))},
        terrain, params={'hscale': HS}, keep=ref('water_keep') if WATER else None)
# FEATURE:dunes end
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
bd = add(copy.deepcopy(GRAD), add({'type': 'minecraft:min', 'left': ref('offset'), 'right': cap}, P['biome_depth_bias']))
if MC_VERSIONS[MC].get('ice_caves'):
    # 26.4 ice caves (cold ocean/coast columns, depth 0.2..0.9; as the nearest cave biome they fill most cool oceans):
    # inside their climate footprint (cool, ocean/coast, not humid = no lush caves, weirdness > -0.6 = no sulfur caves) the -0.1 biome-depth
    # bias is cancelled (band moves ~13 blocks up, still >= ~25 blocks below the sea floor nominally), and below
    # Y ice_cave_min_y the band is pushed to depth 1.0 (underground ocean biome) so ice caves never reach the lava
    # aquifer (Y-54) or bedrock. Depths >= 0.85 (deep dark etc.) and everything outside the footprint are unchanged.
    write(DF + 'biome_depth_base.json', bd)
    B_ = 1000000.0
    def ch(inp, lo, hi, a_, b_):
        return {'type': 'minecraft:range_choice', 'input': inp, 'min_inclusive': float(lo), 'max_exclusive': float(hi),
                'when_in_range': a_, 'when_out_of_range': b_}
    d0 = ref('biome_depth_base')
    gate = mul(mul(ch(ref('temperature'), -B_, P['ice_cave_temperature'], 1.0, 0.0), ch(ref('continents'), -B_, P['ice_cave_continents'], 1.0, 0.0)),
               mul(ch(ref('vegetation'), -B_, P['ice_cave_humidity'], 1.0, 0.0), ch(ref('biome_ridges'), P['ice_cave_weirdness_min'], B_, 1.0, 0.0)))
    lifted = ch('minecraft:y', -B_, P['ice_cave_min_y'], ch(d0, -B_, 0.95, 1.0, d0), ch(d0, -B_, 0.85, add(d0, P['ice_cave_lift']), d0))
    bd = ch(gate, 0.5, 2.0, lifted, d0)
write(DF + 'biome_depth.json', bd)

for nm in ['sloped_cheese', 'preliminary_surface_level', 'chunk_surface_level', 'caves/noodle']:
    o = vload(f'worldgen/density_function/overworld/{nm}.json')
    o = walk(o, fix_y_dependence)
    o = replace_refs(o, REFMAP)
    if nm == 'sloped_cheese' and WATER:
        # lakes/ponds: fade the 3D noise and jaggedness out near shores so banks hold the water level exactly
        o = replace_refs(o, {'minecraft:overworld/base_3d_noise': mul('minecraft:overworld/base_3d_noise', ref('water_keep')),
                             ref('jaggedness'): mul(ref('jaggedness'), ref('water_keep'))})
    write(DF + nm + '.json', o)

fd = vload('worldgen/density_function/overworld/final_density.json')
fd = walk(fd, fix_y_dependence)
def taller_caves(d):
    if d.get('type') == 'minecraft:noise' and d.get('noise') == 'minecraft:cave_cheese':
        d = dict(d); d['y_scale'] = P['cheese_y_scale']
    if d.get('type') == 'minecraft:noise' and d.get('noise') == 'minecraft:cave_layer':
        d = dict(d); d['y_scale'] = P['cave_layer_y_scale']
    return d
fd = walk(fd, taller_caves)
fd = replace_refs(fd, REFMAP)
if UNDERRIVER:  # FEATURE:underriver -- river/lava tunnel carve (min) inside the beardifier add
    fd = UR.wrap_final_density(fd)
if WATER:
    # lakes/ponds: solid shell around beds/banks (see lake/seal), applied after the underground-river carve so
    # tunnels cannot breach a bed; beardifier stays outside
    assert fd['type'] == 'minecraft:add' and fd['right'] == {'type': 'minecraft:beardifier'}
    if 'pond' in WATER:
        fd['left'] = mn(fd['left'], lref('carve', 'pond'))
    for k in WATER:
        fd['left'] = mx(fd['left'], lref('seal', k))
write(DF + 'final_density.json', fd)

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
    'ridges': ref('lake/biome_ridges') if P['lakes'] else ref('biome_ridges'),
    'temperature': ref('temperature'),
    'vegetation': ref('vegetation'),
}
if COAST:  # FEATURE:coast -- biome-side continents/erosion/ridges matching cliffs, fjords and deltas (last on the router)
    coast.apply_router(COAST_CTX, ns['noise_router'])
ns['aquifers'] = replace_refs(ns['aquifers'], REFMAP)
aq = ns['aquifers']
VFL, VSP, VSURF = aq['fluid_level_floodedness'], aq['fluid_level_spread'], aq['surface_level']
if UNDERRIVER:  # FEATURE:underriver -- river zone: exclusion off (floodedness: ur_fl below)
    aq['exclusion'] = UR.wrap_aquifers({'fluid_level_floodedness': 0.0, 'exclusion': aq['exclusion']})['exclusion']
# floodedness: vanilla wrapped by the underground-river override; inside a lake/pond zone the water body decides
# (level L in its active cells, 'dry' = vanilla capped below 0.4 elsewhere, with the river override re-applied to
# that cap so tunnels below the water body keep their sea-level water). Valid ponds never overlap valid lake zones;
# a present but invalid pond falls back to the lake chain inside lake zones and to 'dry' elsewhere (its spread is
# forced high, so vanilla partially flooded cells there would fill up to the surface).
DRY = ur_fl(mn(VFL, 0.39))
fl = ur_fl(VFL)
surf_ = VSURF
spread = VSP
if 'lake' in WATER:
    WKIND[0] = 'lake'
    lake_fl = choose(lref('zone_d'), 0.5, 2.0, water_active('lake', DRY), fl)
    lwrite('aq_floodedness', lake_fl); fl = lref('aq_floodedness')
    lwrite('aq_surface', choose(lref('zone_s'), 0.5, 2.0, choose(lref('valid'), 0.5, 2.0, lref('surface'), surf_), surf_))
    surf_ = lref('aq_surface')
    spread = choose(lref('spread_zone'), 0.5, 2.0, 30.0, spread)
if 'pond' in WATER:
    inv_p = choose(lref('zone_d', 'lake'), 0.5, 2.0, fl, DRY) if 'lake' in WATER else DRY
    WKIND[0] = 'pond'
    lwrite('aq_floodedness', choose(lref('zone_d'), 0.5, 2.0, choose(lref('valid'), 0.5, 2.0, water_active('pond', DRY), inv_p), fl))
    fl = lref('aq_floodedness')
    lwrite('aq_surface', choose(lref('zone_s'), 0.5, 2.0, choose(lref('valid'), 0.5, 2.0, lref('surface'), surf_), surf_))
    surf_ = lref('aq_surface')
    spread = choose(lref('spread_zone'), 0.5, 2.0, 30.0, spread)
if WATER:
    write(DF + 'water_aq_spread.json', spread)
    spread = ref('water_aq_spread')
aq['fluid_level_floodedness'], aq['surface_level'], aq['fluid_level_spread'] = fl, surf_, spread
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
