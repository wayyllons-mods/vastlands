"""FEATURE:coast -- coastal variety for the Vastlands overworld (sea cliffs, cold-region fjords, river deltas).

Self-contained: build_data.py calls
    terrain = coast.apply_terrain(ctx, terrain)      # wraps the offset_terrain expression
    coast.apply_router(ctx, noise_router)            # biome-side continents / erosion / ridges
where ctx exposes build_data's helpers (write, ref, spline, spline_df, add, mul, absf, S, P, NS).
Everything written here lives under vastlands:overworld/coast/* and vastlands:coast_* noises.

Terrain (offset units = blocks / 128; c = continents, r = ridges, T = temperature, e = erosion):
* Cliffs: t1 = min(max(t0, cliff_profile), front). cliff_profile is sea level + K for c > CLIFF_C0 + CLIFF_DC and
  falls ~256 blocks below it seaward of CLIFF_C0, so the visible rise (K blocks, 20..85) is a near-vertical face;
  behind it the cliff top stays flat until the ordinary ramp overtakes it (plateau). `front` (cliff sections only)
  cuts any low land seaward of the face down to a few-block shingle strip (Y63-64.5) and a shore platform sloping
  into the sea, so the face stands at the waterline even where the uncliffed coast is a broad flat. Coastal band
  only (fades out by c = -0.04); K = 0 in river valleys, so rivers keep their mouths (gorges through the cliffs). K = height(cliff noise, + boost in cold
  regions) * river factor (0 in river valleys, so rivers cut gorges) * erosion factor (no cliffs in wetland basins).
* Fjords (cold: T < -0.2..-0.3, on about half of the cold coast, noise coast_fjord): carve-only blend toward fjord_profile. The profile is a nested spline over c and |r|: a
  U-shaped channel around the river line, half-width shrinking from 0.09 |r| (~330 blocks wide) at the mouth to
  0 at c = 0.42 (head), floor Y24 at the mouth rising to Y56 at the head; walls rise ~150 blocks over 0.02 |r|.
  The carve fades with temperature / selection and never raises terrain (rivers stay open).
* Deltas (not cold, not cliff, selected by a low-frequency noise): river mouths get low flats (Y62-66 with
  marsh pools and distributary channels) blended into the land on both sides of the river, a widened channel,
  and a shallow delta front with sand-bar islets offshore.
Biome side (router only; terrain unaffected): continentalness is raised to the inland band on cliff tops (cliff tops
get the normal inland biome; face + shore strip stay in the coast band), into the ocean band inside fjord channels (ocean
biomes in fjords, coast band on the walls) and into the coast band on sand bars. In the coast band erosion is
steered: stony_shore range (< -0.2225) on cliffs / cold rocky coasts, beach range elsewhere; delta flats get
erosion 0.6 (beach on the coast band, swamp/mangrove inland). Weirdness is clamped below the high slice on
stony coasts so stony_shore is actually chosen.
"""

# on/off: COAST in build_data.py (this module is only imported when it is on; off = byte-identical 0.2.0 output)

# ---------------------------------------------------------------- tuning
CLIFF_C0, CLIFF_DC = -0.165, 0.006   # cliff foot / top in continentalness (shoreline is at c ~ -0.17)
CLIFF_FRONT = [(-0.215, 34.0), (-0.18, 54.0), (-0.1665, 63.4), (CLIFF_C0 + 0.0005, 64.5), (CLIFF_C0 + 0.002, 640.0)]  # (c, max Y) seaward of cliffs
CLIFF_T = 0.13                       # cliff noise threshold (share of coastline)
CLIFF_COLD_BOOST = 0.1               # added to the cliff noise in cold regions (rockier cold coasts)
CLIFF_H = [(0.0, 0.0), (0.04, 24.0), (0.2, 50.0), (0.45, 78.0)]  # (noise above threshold, cliff height)
CLIFF_HVAR = 0.25                    # +-25% height variation along cliffs (shorter-wavelength noise)
RIVER_CUT = (0.03, 0.10)             # |ridges|: cliff height 0 inside, full outside (rivers cut gorges)
CLIFF_BAND = (-0.10, -0.04)          # c: cliff profile full up to here, fades out inland (coastal only)
COLD = (-0.30, -0.20)                # temperature: fully cold .. not cold
# fjord: (c, half-width in |r|, floor Y). |r| changes ~5.5e-4 per block near coastal rivers (median), so a
# half-width of 0.09 is ~330 blocks wide; c changes ~2.2e-4 per block, so mouth (-0.17) to head (0.42) is ~2.7 km
# straight-line (longer along the winding river line).
FJORD = [(-0.40, 0.0, None), (-0.30, 0.08, 24.0), (-0.19, 0.09, 24.0), (-0.08, 0.085, 28.0), (0.05, 0.075, 34.0),
         (0.18, 0.06, 42.0), (0.30, 0.045, 50.0), (0.36, 0.03, 56.0), (0.42, 0.0, None)]
FJORD_T = 0.0                        # fjord selection noise threshold: about half of the cold river mouths become fjords
FJORD_WALL = 0.02                    # |r| over which the wall climbs from sea level to ~+150
DELTA_T = 0.2                        # delta selection noise threshold (~half of eligible mouths)
# delta fan: (c, half-width of the flats in |r|, blend width beyond it); flats replace the terrain (raise or lower)
DELTA = [(-0.25, 0.0, 0.0), (-0.228, 0.10, 0.06), (-0.19, 0.10, 0.07), (-0.16, 0.08, 0.06), (-0.12, 0.05, 0.05),
         (-0.07, 0.025, 0.035), (-0.04, 0.0, 0.0)]
DELTA_CHAN = [(-0.25, 0.0), (-0.22, 0.03), (-0.17, 0.025), (-0.11, 0.02), (-0.06, 0.0)]  # main channel half-width
BARS_C = [(-0.285, 0.0), (-0.265, 1.0), (-0.235, 1.0), (-0.222, 0.0)]  # bar belt just beyond the fan front
BARS_R = 0.16


def _noise(ctx, name, octave, amps):
    ctx.write(f'{ctx.NS}/worldgen/noise/coast_{name}.json',
              {'base_octave': octave, 'octave_count': len(amps), 'base_amplitude': 1.0, 'amplitude_modifiers': amps})
    # hscale (build_data PARAMS): coast noises sampled at (x, z) / hscale like every other horizontal structure;
    # the shapes themselves are in router units (continentalness / |ridges|) and scale with the router noises
    return {'type': 'minecraft:noise', 'noise': f'{ctx.NS}:coast_{name}', 'xz_scale': 1.0 / ctx.P.get('hscale', 1.0), 'y_scale': 0.0}


def _clamp(x, lo, hi): return {'type': 'minecraft:clamp', 'input': x, 'min': lo, 'max': hi}
def _min(a, b): return {'type': 'minecraft:min', 'left': a, 'right': b}
def _max(a, b): return {'type': 'minecraft:max', 'left': a, 'right': b}
def _lerp(a, x, y): return {'type': 'minecraft:lerp', 'alpha': a, 'first': x, 'second': y}


def _flat(ctx, coord, pts):
    """numeric spline with zero end derivatives"""
    return ctx.spline(coord, pts, flat_ends=True)


def _nested(ctx, coord, rows):
    """spline over `coord` whose point values are spline objects (or numbers); derivatives 0"""
    return {'type': 'minecraft:spline', 'spline': ctx.spline(coord, rows, derivs=[0.0] * len(rows))}


def apply_terrain(ctx, terrain):
    S, add, mul, ref = ctx.S, ctx.add, ctx.mul, ctx.ref
    W = lambda n, o: ctx.write(ctx.DF + 'coast/' + n + '.json', o)
    R = lambda n: ref('coast/' + n)
    c, ar = ref('continents'), ctx.absf(ref('ridges'))

    # ---- shared masks
    W('cold', ctx.cache(ctx.spline_df(ref('temperature'), [(COLD[0], 1.0), (COLD[1], 0.0)], flat_ends=True)))
    W('cliff_sel', ctx.cache(add(_noise(ctx, 'cliff', -11, [1.0, 0.5]), mul(R('cold'), CLIFF_COLD_BOOST))))
    # 0..1 "this coast section is a cliff section" (no river factor)
    W('cliff_on', ctx.cache(ctx.spline_df(R('cliff_sel'), [(CLIFF_T, 0.0), (CLIFF_T + 0.06, 1.0)], flat_ends=True)))
    hvar = add(1.0, mul(_noise(ctx, 'cliff_height', -9, [1.0]), CLIFF_HVAR))
    height = ctx.spline_df(R('cliff_sel'), [(CLIFF_T + a, h / 128.0) for a, h in CLIFF_H], flat_ends=True)
    river = ctx.spline_df(ar, [(RIVER_CUT[0], 0.0), (RIVER_CUT[1], 1.0)], flat_ends=True)
    eros = ctx.spline_df(ref('erosion'), [(0.3, 1.0), (0.5, 0.0)], flat_ends=True)
    band = ctx.spline_df(c, [(CLIFF_BAND[0], 1.0), (CLIFF_BAND[1], 0.0)], flat_ends=True)
    W('cliff_k', ctx.cache(mul(mul(mul(height, hvar), mul(river, eros)), band)))   # cliff height (offset units)

    # ---- cliffs
    W('base', ctx.cache(terrain))
    step = ctx.spline_df(c, [(CLIFF_C0, 0.0), (CLIFF_C0 + CLIFF_DC, 1.0)], flat_ends=True)
    big = 2.0
    k_on = _clamp(mul(R('cliff_k'), 128.0 / 8.0), 0.0, 1.0)
    profile = add(add(S(63.0) - 2 * big, R('cliff_k')), add(mul(step, big), mul(k_on, big)))
    # wave-cut front: seaward of a cliff the land is cut down to a narrow shingle strip and a sloping shore platform
    front = add(ctx.spline_df(c, [(ci, S(y)) for ci, y in CLIFF_FRONT], flat_ends=True), mul(add(1.0, mul(k_on, -1.0)), 6.0))
    W('t_cliff', ctx.cache(_min(_max(R('base'), profile), front)))

    # ---- fjords: carve a U-shaped channel around the river line
    rows = []
    for ci, hw, fy in FJORD:
        if not hw:
            rows.append((ci, 6.0))
            continue
        rows.append((ci, ctx.spline(ar, [(0.0, S(fy)), (hw * 0.55, S(fy)), (hw, S(61.0)),
                                         (hw + FJORD_WALL, S(215.0)), (hw + FJORD_WALL * 3, S(640.0))], flat_ends=True)))
    # carve-only blend by coldness (partial carve at the edge of cold regions; never raises, so rivers stay open)
    fj = _nested(ctx, c, rows)
    fsel = ctx.spline_df(_noise(ctx, 'fjord', -11, [1.0, 0.5]), [(FJORD_T, 0.0), (FJORD_T + 0.08, 1.0)], flat_ends=True)
    W('fjord_on', ctx.cache(mul(R('cold'), fsel)))
    W('t_fjord', ctx.cache(add(R('t_cliff'), mul(R('fjord_on'), mul(_max(add(R('t_cliff'), mul(fj, -1.0)), 0.0), -1.0)))))
    # 1 in fjord channels + walls (for the biome side: stony walls)
    zrows = [(ci, ctx.spline(ar, [(0.0, 1.0), (hw + FJORD_WALL * 2, 1.0), (hw + FJORD_WALL * 3, 0.0)], flat_ends=True) if hw else 0.0)
             for ci, hw, fy in FJORD]
    W('fjord_zone', ctx.cache(mul(_nested(ctx, c, zrows), R('fjord_on'))))

    # ---- deltas: a fan of low flats around the river line from the lower valley out into the sea (replaces the
    # terrain: lowers valley sides, builds land seaward), with lagoons, distributary channels, a main channel and
    # sand bars beyond the fan front
    notcold = add(1.0, mul(R('cold'), -1.0))
    notcliff = add(1.0, mul(R('cliff_on'), -1.0))
    dsel = ctx.spline_df(_noise(ctx, 'delta', -11, [1.0, 0.5]), [(DELTA_T, 0.0), (DELTA_T + 0.08, 1.0)], flat_ends=True)
    W('delta_on', ctx.cache(mul(mul(notcold, notcliff), dsel)))
    frows = [(ci, ctx.spline(ar, [(0.0, 1.0), (hf, 1.0), (hf + bl, 0.0)], flat_ends=True) if hf else 0.0) for ci, hf, bl in DELTA]
    W('delta_flats', ctx.cache(mul(_nested(ctx, c, frows), R('delta_on'))))
    flats = add(S(62.3), mul(_noise(ctx, 'flat', -6, [1.0, 0.5]), 2.2 / 128.0))
    dist = ctx.spline_df(ctx.absf(_noise(ctx, 'dist', -7, [1.0])), [(0.0, S(57.5)), (0.03, S(57.5)), (0.055, S(75.0))], flat_ends=True)
    crows = [(ci, ctx.spline(ar, [(0.0, S(55.0)), (hc, S(55.0)), (hc + 0.008, S(75.0))], flat_ends=True) if hc else S(75.0))
             for ci, hc in DELTA_CHAN]
    flats = _min(_min(flats, dist), _nested(ctx, c, crows))
    # landward of the shoreline the flats only lower the land (rivers keep their water); seaward they also build land
    W('delta_flats_lvl', ctx.cache(flats))
    seaward = ctx.spline_df(c, [(-0.18, 1.0), (-0.168, 0.0)], flat_ends=True)
    t, fl = R('t_fjord'), R('delta_flats_lvl')
    lower = mul(R('delta_flats'), _max(add(t, mul(fl, -1.0)), 0.0))
    raise_ = mul(mul(R('delta_flats'), seaward), _max(add(fl, mul(t, -1.0)), 0.0))
    W('t_delta', ctx.cache(add(add(t, mul(lower, -1.0)), raise_)))
    # sand bars: raise-only toward a bar surface (islets on the ridge lines of the bar noise, ~Y56 between them)
    brow = ctx.spline(ar, [(0.0, 1.0), (BARS_R * 0.6, 1.0), (BARS_R, 0.0)], flat_ends=True)
    W('bars_w', ctx.cache(mul(_nested(ctx, c, [(ci, brow if v else 0.0) for ci, v in BARS_C]), R('delta_on'))))
    W('bar_n', ctx.cache(ctx.absf(_noise(ctx, 'bar', -7, [1.0, 0.5]))))
    bars = ctx.spline_df(R('bar_n'), [(0.0, S(63.5)), (0.025, S(62.0)), (0.05, S(58.0)), (0.12, S(53.0))], flat_ends=True)
    return add(R('t_delta'), mul(R('bars_w'), _max(add(bars, mul(R('t_delta'), -1.0)), 0.0)))


def apply_router(ctx, router):
    """Biome-side continents / erosion / weirdness consistent with the coast terrain (terrain is unaffected)."""
    add, mul, ref = ctx.add, ctx.mul, ctx.ref
    W = lambda n, o: ctx.write(ctx.DF + 'coast/' + n + '.json', o)
    R = lambda n: ref('coast/' + n)
    c, ar = ref('continents'), ctx.absf(ref('ridges'))
    # cliff tops -> inland band (face + shore strip stay in the coast band); rivers through cliffs untouched (k ~ 0)
    mcl = _clamp(mul(R('cliff_k'), 128.0 / 12.0), 0.0, 1.0)
    W('cliff_bw', ctx.cache(mcl))
    top = ctx.spline_df(c, [(CLIFF_C0 + CLIFF_DC * 0.6, 0.0), (CLIFF_C0 + CLIFF_DC * 0.8, 1.0)], flat_ends=True)  # face top
    bc = add(c, mul(mul(R('cliff_bw'), top), _max(add(-0.105, mul(c, -1.0)), 0.0)))
    # fjord channel centre -> ocean band (ocean biome, structures); channel margins + walls -> coast band (stony)
    rows = []
    for ci, hw, fy in FJORD:
        if not hw:
            rows.append((ci, 3.0))
            continue
        rows.append((ci, ctx.spline(ar, [(0.0, -0.3), (hw * 0.45, -0.3), (hw * 0.6, -0.17), (hw + FJORD_WALL * 0.3, -0.16),
                                         (hw + FJORD_WALL * 1.5, -0.12), (hw + FJORD_WALL * 3, 3.0)], flat_ends=True)))
    fjb = add(_nested(ctx, c, rows), mul(add(1.0, mul(R('fjord_on'), -1.0)), 6.0))
    bc = _min(bc, fjb)
    # delta fan land and sand-bar islets -> coast band (beach)
    isl = ctx.spline_df(R('bar_n'), [(0.0, 2.815), (0.02, 2.815), (0.03, 0.0)], flat_ends=True)
    bars_on = _clamp(add(mul(R('bars_w'), 2.0), -1.0), 0.0, 1.0)
    fan_on = {'type': 'minecraft:range_choice', 'input': R('delta_flats'), 'min_inclusive': 0.5, 'max_exclusive': 10.0,
              'when_in_range': -0.185, 'when_out_of_range': -3.0}
    bc = _max(_max(bc, add(-3.0, mul(bars_on, isl))), fan_on)
    W('biome_continents', ctx.cache(bc))
    bcr = R('biome_continents')

    e0 = router['erosion']
    stony = _max(R('cliff_bw'), R('fjord_zone'))
    e_def = {'type': 'minecraft:range_choice', 'input': e0, 'min_inclusive': -0.375, 'max_exclusive': -0.2225,
             'when_in_range': -0.2, 'when_out_of_range': e0}
    e_coast = _lerp(stony, e_def, _min(e0, -0.26))
    dw = _max(R('delta_flats'), R('bars_w'))
    sw = lambda m, v, other: {'type': 'minecraft:range_choice', 'input': m, 'min_inclusive': 0.5, 'max_exclusive': 10.0,
                              'when_in_range': v, 'when_out_of_range': other}
    # delta: beach-range erosion (e[4]) on the coast band, swamp-range (e[6]) on inland flats; sharp switches so no
    # intermediate (windswept) erosion slices appear
    W('biome_erosion', {'type': 'minecraft:range_choice', 'input': bcr, 'min_inclusive': -0.2, 'max_exclusive': -0.105,
                        'when_in_range': sw(dw, 0.3, e_coast), 'when_out_of_range': sw(R('delta_flats'), 0.6, e0)})
    w0 = router['ridges']
    W('biome_ridges', {'type': 'minecraft:range_choice', 'input': bcr, 'min_inclusive': -0.2, 'max_exclusive': -0.105,
                       'when_in_range': _lerp(stony, w0, _clamp(w0, -0.39, 0.39)), 'when_out_of_range': w0})
    router['continents'] = bcr
    router['erosion'] = R('biome_erosion')
    router['ridges'] = R('biome_ridges')
