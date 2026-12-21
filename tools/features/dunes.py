"""FEATURE:dunes - wind-aligned sand dunes in desert biomes (terrain only).

Self-contained: build_data.py calls `build(...)` once (see the `# FEATURE:dunes` hook) and adds the returned
density function (offset units, i.e. blocks/128) to `offset_terrain`. Everything this feature writes lives under
`vastlands:overworld/dunes/*` (density functions) and `vastlands:dune_*` (noises).

Shape: transverse dunes. Crest lines are perpendicular to a prevailing wind direction (`wind_deg`, measured from +x
towards +z). The dune phase is `kx*x + kz*z + warp`, where `kx*x` / `kz*z` come from REPEAT-tiled x/z gradients
(65536-block tiles whose phase jump is a whole number of cycles, so there are no seams and float precision stays
bounded) and `warp` (two noises) bends the crests (gentle direction change, local crest spacing ~45..130 blocks).
frac(phase) feeds an asymmetric profile spline: long gentle windward (stoss) slope, short steep lee (slip) face,
flat interdune troughs. Height = 6..20 blocks from a crest-height noise, times the desert mask.

Desert mask: density functions cannot read biomes, so the mask is built from the same router values the biome
source uses (vanilla OverworldBiomeBuilder, temperature index 4 = hot):
  desert <=> temperature >= 0.55 and not river and
             ((continentalness < 0.03 and erosion >= -0.2225)   # coast/near-inland; mid/far inland = badlands
              or erosion >= 0.05)                               # erosion index >= 4 is desert everywhere
  minus erosion index 5 (0.45..0.55: windswept savanna for weirdness > 0).
Every factor is a ramp that is 0 on the biome boundary and reaches 1 a little inside the desert, so relief fades out
before the biome edge. Extra fades: shoreline (continentalness), rivers (|ridges|).
"""

import math

# ------------------------------------------------------------------ tuning
PARAMS = {
    'wind_deg': 20.0,            # wind blows towards this direction (deg from +x/east towards +z/south)
    'period': 75.0,              # base crest spacing (blocks); warp makes local spacing vary
    'tile': 65536,               # gradient tile (blocks); phase jump per tile is rounded to whole cycles
    'height_mid': 13.0, 'height_amp': 9.0, 'height_min': 6.0, 'height_max': 20.0,  # crest height (blocks)
    # noises: (base_octave, amplitudes, xz_scale) ; values used as phase offsets (cycles) or height modulation
    'warp_big': (-10, [1.0, 0.5], 1.0), 'warp_big_amp': 1.6,     # ~1-2k block bends: direction/spacing variation
    'warp_small': (-8, [1.0, 0.5], 1.0), 'warp_small_amp': 0.5,  # ~250 block sinuosity of crests
    'height_noise': (-8, [1.0, 0.6], 1.0),                        # crest height along the crests (segments)
    # profile over one cycle: (phase, relative height); trough flat, stoss 0.12..0.72, lee 0.72..0.97
    'profile': [(0.0, 0.0), (0.10, 0.0), (0.42, 0.45), (0.66, 0.93), (0.72, 1.0), (0.78, 0.9), (0.90, 0.28), (0.97, 0.0), (1.0, 0.0)],
    # mask ramps (router value where relief is 0 -> where it is full)
    'temp': (0.55, 0.61),
    'cont_inland': (0.03, 0.0),          # badlands start at continentalness 0.03 (for erosion < 0.05)
    'ero_low': (-0.2225, -0.19),         # below: badlands/peaks/stony shore
    'ero_any': (0.05, 0.08),             # erosion >= 0.05: desert at any continentalness
    'ero_ws': (0.42, 0.45, 0.55, 0.58),  # windswept-savanna erosion slice (fade out, back in)
    'shore': (-0.17, -0.14),             # continentalness: no dunes on beaches / in the sea (shoreline ~-0.165)
    'river': (0.0225, 0.06),             # |terrain ridges|: river biome band is |r| < 0.0225
    'low_ground': (65.0, 76.0),          # pre-dune terrain height (Y): no dunes at sea level (coasts, river valleys, oases)
    'hscale': 1.0,                       # global horizontal scale (build_data PARAMS 'hscale'): crest spacing and
                                         # noise wavelengths x hscale, heights unchanged
}


def _ramp(coord, a, b):
    """spline: 0 at coord=a, 1 at coord=b (either direction), flat outside."""
    lo, hi = (a, b) if a < b else (b, a)
    v0, v1 = (0.0, 1.0) if a < b else (1.0, 0.0)
    return {'type': 'minecraft:spline', 'spline': {'coordinate': coord, 'points': [
        {'location': float(lo), 'value': v0, 'derivative': 0.0},
        {'location': float(hi), 'value': v1, 'derivative': 0.0}]}}


def _pchip(xs, ys):
    n = len(xs)
    d = [(ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]) for i in range(n - 1)]
    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0:
            w1 = 2 * (xs[i + 1] - xs[i]) + (xs[i] - xs[i - 1])
            w2 = (xs[i + 1] - xs[i]) + 2 * (xs[i] - xs[i - 1])
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    return m


def _add(a, b): return {'type': 'minecraft:add', 'left': a, 'right': b}
def _mul(a, b): return {'type': 'minecraft:mul', 'left': a, 'right': b}
def _min(a, b): return {'type': 'minecraft:min', 'left': a, 'right': b}
def _max(a, b): return {'type': 'minecraft:max', 'left': a, 'right': b}


def apply(write, ns, ref, router, terrain, params=None, keep=None):
    """Writes the dune density functions/noises and returns `terrain` + dune relief (offset units).

    write(rel_path, obj): build_data's writer; ns: namespace; ref(name) -> '<ns>:overworld/<name>';
    router: dict of the router inputs the biome source uses: temperature, continents, erosion (the biome-side
    erosion), ridges (terrain ridges; |ridges| sets the river band); terrain: the terrain offset without dunes
    (offset units; height ~ 63.5 + 128 * terrain), stored as `dunes/base_terrain` and also used for the low-ground fade.
    keep: optional 0..1 density function multiplied into the mask (0.3.0 merge: build_data's `water_keep`, 0 near
    lake/pond shores, so dunes never rise inside or right next to a lake or pond).
    """
    P = dict(PARAMS)
    if params:
        P.update(params)
    D = f'{ns}/worldgen/density_function/overworld/dunes/'
    dref = lambda n: ref('dunes/' + n)

    def noise(name, spec):
        oct_, amps, scale = spec
        write(f'{ns}/worldgen/noise/dune_{name}.json', {'base_octave': oct_, 'octave_count': len(amps),
              'base_amplitude': 1.0, 'amplitude_modifiers': amps})
        return {'type': 'minecraft:noise', 'noise': f'{ns}:dune_{name}', 'xz_scale': scale / P['hscale'], 'y_scale': 0.0}

    # --- mask (0..1), from the biome-source router values
    T, C, E, R = router['temperature'], router['continents'], router['erosion'], router['ridges']
    m_temp = _ramp(T, *P['temp'])
    m_low = _min(_ramp(C, *P['cont_inland']), _ramp(E, *P['ero_low']))
    m_region = _max(m_low, _ramp(E, *P['ero_any']))
    a, b, c, d = P['ero_ws']
    m_ws = {'type': 'minecraft:spline', 'spline': {'coordinate': E, 'points': [
        {'location': a, 'value': 1.0, 'derivative': 0.0}, {'location': b, 'value': 0.0, 'derivative': 0.0},
        {'location': c, 'value': 0.0, 'derivative': 0.0}, {'location': d, 'value': 1.0, 'derivative': 0.0}]}}
    m_shore = _ramp(C, *P['shore'])
    m_river = _ramp({'type': 'minecraft:abs', 'input': R}, *P['river'])
    write(D + 'base_terrain.json', {'type': 'minecraft:cache', 'input': terrain})
    lo, hi = P['low_ground']
    m_low_ground = _ramp(dref('base_terrain'), (lo - 63.5) / 128.0, (hi - 63.5) / 128.0)
    # range_choice skips the mask outside hot climates (most of the world)
    mask = _mul(_mul(_mul(m_temp, m_shore), _mul(m_region, m_ws)), _mul(m_river, m_low_ground))
    if keep is not None:
        mask = _mul(mask, keep)
    write(D + 'mask.json', {'type': 'minecraft:cache', 'input': {'type': 'minecraft:range_choice', 'input': T,
          'min_inclusive': float(P['temp'][0]), 'max_exclusive': 1.0e6, 'when_in_range': mask, 'when_out_of_range': 0.0}})

    # --- phase (cycles): seamless tiled gradients along the wind direction + warp
    th = math.radians(P['wind_deg'])
    L = P['tile']
    period = P['period'] * P['hscale']
    cx = round(L * math.cos(th) / period)   # whole cycles per tile -> no seam at tile edges
    cz = round(L * math.sin(th) / period)
    gx = {'type': 'minecraft:gradient', 'axis': 'x', 'tiling': 'repeat', 'from_coordinate': 0, 'to_coordinate': L,
          'from_value': 0.0, 'to_value': float(cx)}
    gz = {'type': 'minecraft:gradient', 'axis': 'z', 'tiling': 'repeat', 'from_coordinate': 0, 'to_coordinate': L,
          'from_value': 0.0, 'to_value': float(cz)}
    warp = _add(_mul(noise('warp_big', P['warp_big']), P['warp_big_amp']),
                _mul(noise('warp_small', P['warp_small']), P['warp_small_amp']))
    phase = _add(_add(gx, gz), warp)
    write(D + 'phase.json', phase)
    frac = {'type': 'minecraft:sub', 'left': dref('phase'), 'right': {'type': 'minecraft:floor', 'input': dref('phase')}}

    xs = [p[0] for p in P['profile']]; ys = [p[1] for p in P['profile']]
    der = _pchip(xs, ys)
    profile = {'type': 'minecraft:spline', 'spline': {'coordinate': frac, 'points': [
        {'location': float(x), 'value': float(y), 'derivative': float(m)} for x, y, m in zip(xs, ys, der)]}}

    hn = noise('height', P['height_noise'])
    height = {'type': 'minecraft:clamp', 'min': P['height_min'], 'max': P['height_max'],
              'input': _add(P['height_mid'], _mul(hn, P['height_amp']))}
    # offset units (blocks / 128)
    relief = _mul(_mul(profile, _mul(height, 1.0 / 128.0)), dref('mask'))
    out = {'type': 'minecraft:range_choice', 'input': dref('mask'), 'min_inclusive': 1.0e-4, 'max_exclusive': 1.0e6,
           'when_in_range': relief, 'when_out_of_range': 0.0}
    write(D + 'relief.json', {'type': 'minecraft:cache', 'input': out})
    # height in blocks, for the harness probe (not used by the generator)
    write(D + 'relief_blocks.json', _mul(dref('relief'), 128.0))
    return _add(dref('base_terrain'), dref('relief'))
