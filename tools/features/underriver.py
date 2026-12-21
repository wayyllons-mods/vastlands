"""Vastlands feature: underground rivers + deep lava tunnels (density functions + aquifer config only).

Self-contained: build_data.py calls `build(...)` once (marked `# FEATURE:underriver`), then passes the
final-density tree and the noise-settings `aquifers` object through the two returned wrappers.
Nothing here edits shared code; every file written lives under vastlands:underriver* / overworld/underriver/*.

How it works
------------
River channel (2D path, Y-banded tube):
  P(x,z)  = low-frequency noise (domain-warped for meanders); the channel follows the zero-contours of P,
            which form long, continuous, winding lines.
  r       = |P| * K(x,z)  (~ horizontal distance from the channel centre in half-widths; K varies along
            the path so some reaches are wide/lake-like and others narrow)
  shape   = r^2 + ((y - yc(x,z)) / hh(x,z))^2 + roughness ;  carve = (shape - 1) * strength + gate
  The tube is carved where carve < 0. final_density = min(<vanilla cave stack>, carve) + beardifier, so
  structures (beardifier) still win. yc ~ 58..66 around sea level, hh 3..7 (6..14 blocks tall).
  gate = penalty from the terrain height estimate h = 128 * (1 + overworld/offset): rivers only run under
  land with h >~ 90 and fade out over h 92..74, so they open only where real terrain (3D noise / valleys)
  dips into the tube; never under the sea floor.
Water: the aquifer's `fluid_level_floodedness` is overridden to 1.0 (=> "fully flooded" => the global sea
  level, Y63) for aquifer cells whose centre is in the river band (Y 40..86) and within `river_zone_blocks` of
  a channel centre line, and `exclusion` is forced off there (deep-dark style exclusion would leave the channel dry under
  mountains). So carved air in and around the channel fills with water up to Y62 and air above; vanilla
  aquifer pressure barriers seal it from neighbouring cells with other fluid levels.
Lava tunnels: same construction at Y ~-58..-48 (narrower, rarer: a rarity noise gates ~1/3 of the path).
  Below Y-54 the global fluid picker already places lava in carved air (lava floor); above it the aquifer
  cells in the lava zone are forced empty (floodedness -1) so the tunnel roof is air, not water.
"""
import copy

# ---------------------------------------------------------------------------------- tuning knobs
DEFAULTS = {
    # --- river
    'river': True,
    'river_octave': -12, 'river_amps': [1.0, 0.45, 0.2],      # path noise (zero-contours = channel lines)
    'river_warp_octave': -8, 'river_warp': 130.0,                # meander warp (blocks)
    'river_near': 0.08,                                         # |P| beyond which the gradient is not evaluated
    'river_hw': [(-0.5, 4.5), (0.5, 10.0)],                     # half-width (blocks) vs shape noise
    'river_yc': 60.0, 'river_yc_amp': 6.0,                      # tube centre Y = yc + amp * noise
    'river_hh': [(-0.5, 4.0), (0.5, 8.0)],                      # half-height vs noise
    'river_band': (40, 88),                                     # Y band evaluated (outside = solid)
    'river_gate_h': (74.0, 94.0),                               # terrain-height fade (off below, on above)
    'river_zone_blocks': 22.0, 'river_zone_band': (40, 86),           # aquifer override zone (half-widths, Y of cell centre)
    # --- lava
    'lava': True,
    'lava_octave': -11, 'lava_amps': [1.0, 0.4],
    'lava_warp_octave': -7, 'lava_warp': 40.0,
    'lava_near': 0.08,
    'lava_hw': [(-0.6, 3.0), (0.6, 5.0)],
    'lava_yc': -54.5, 'lava_yc_amp': 1.0,
    'lava_hh': [(-0.5, 4.0), (0.5, 6.0)],
    'lava_band': (-64, -36),
    'lava_rarity_octave': -11, 'lava_rarity': (0.05, 0.2),      # present where rarity noise > ~0.1 (~1/3)
    'lava_gate_h': (20.0, 40.0),                                # not under deep ocean / trench floors
    'lava_zone_blocks': 14.0, 'lava_zone_band': (-64, -30),
    # --- shared
    'strength': 0.35, 'roughness': 0.25, 'fd_step': 4.0, 'cell_y': 4,
    # global horizontal scale (build_data PARAMS 'hscale'): path/warp/shape noises sampled at (x, z) / hscale (the warp
    # amplitudes above are hscale-1 blocks), half-widths x hscale; heights, wall roughness and aquifer zones unchanged
    'hscale': 1.0,
}


def _noise(name, xz=1.0, y=0.0, sx=None, sz=None):
    d = {'type': 'minecraft:noise', 'noise': name, 'xz_scale': xz, 'y_scale': y}
    if sx is not None: d['shift_x'] = sx
    if sz is not None: d['shift_z'] = sz
    return d


def _add(a, b): return {'type': 'minecraft:add', 'left': a, 'right': b}
def _mul(a, b): return {'type': 'minecraft:mul', 'left': a, 'right': b}
def _min(a, b): return {'type': 'minecraft:min', 'left': a, 'right': b}
def _abs(a): return {'type': 'minecraft:abs', 'input': a}
def _sq(a): return {'type': 'minecraft:square', 'input': a}
def _cache(a): return {'type': 'minecraft:cache', 'input': a}
def _rc(inp, lo, hi, yes, no):
    return {'type': 'minecraft:range_choice', 'input': inp, 'min_inclusive': float(lo), 'max_exclusive': float(hi),
            'when_in_range': yes, 'when_out_of_range': no}


def _lin_spline(coord, pts):
    """piecewise-linear spline (derivatives = segment slopes, flat ends)"""
    out = []
    for i, (x, v) in enumerate(pts):
        if 0 < i < len(pts) - 1:
            d = 0.5 * ((pts[i + 1][1] - v) / (pts[i + 1][0] - x) + (v - pts[i - 1][1]) / (x - pts[i - 1][0]))
        else:
            d = 0.0
        out.append({'location': float(x), 'value': float(v), 'derivative': float(d)})
    return {'type': 'minecraft:spline', 'spline': {'coordinate': coord, 'points': out}}


def _find_interp(obj):
    """first interpolation node of the vanilla noodle function (26.3 `interpolated`, 26.4 `upscale`)"""
    if isinstance(obj, dict):
        if obj.get('type') in ('minecraft:interpolated', 'minecraft:upscale'):
            return obj
        for v in obj.values():
            r = _find_interp(v)
            if r: return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_interp(v)
            if r: return r
    return None


class Result:
    def __init__(self, carve_ref, river_zone, lava_zone, Q):
        self.carve_ref, self.river_zone, self.lava_zone, self.Q = carve_ref, river_zone, lava_zone, Q

    def wrap_final_density(self, fd):
        """fd = add(<caves/terrain stack>, beardifier) -> add(min(<stack>, carve), beardifier)"""
        assert fd.get('type') == 'minecraft:add' and fd['right'] == {'type': 'minecraft:beardifier'}, \
            'underriver: unexpected final_density shape'
        fd = dict(fd)
        fd['left'] = _min(fd['left'], self.carve_ref)
        return fd

    def wrap_aquifers(self, aq):
        """Overrides fluid_level_floodedness (river zone -> 1 = sea level; lava zone -> -1 = empty) and
        exclusion (river zone -> -1 = never excluded). Wraps whatever is there, so other features composing
        on the same fields keep working outside these zones."""
        Q = self.Q
        aq = dict(aq)
        fl, ex = aq['fluid_level_floodedness'], aq['exclusion']
        if self.river_zone is not None:
            lo, hi = Q['river_zone_band']
            zone = lambda yes, no: _rc('minecraft:y', lo, hi, _rc(self.river_zone, 0.0, Q['river_zone_blocks'] ** 2, yes, no), no)
            fl = zone(1.0, fl)
            ex = zone(-1.0, ex)
        if self.lava_zone is not None:
            lo, hi = Q['lava_zone_band']
            fl = _rc('minecraft:y', lo, hi, _rc(self.lava_zone, 0.0, Q['lava_zone_blocks'] ** 2, -1.0, fl), fl)
        aq['fluid_level_floodedness'] = fl
        aq['exclusion'] = ex
        return aq


def build(write, ns, offset_ref, vanilla_noodle, overrides=None):
    """write(rel_path, obj): build_data's writer. ns: 'vastlands'. offset_ref: id of the terrain offset DF.
    vanilla_noodle: vanilla caves/noodle.json of this MC version (to copy its interpolation node format)."""
    Q = dict(DEFAULTS)
    Q.update(overrides or {})
    NZ = f'{ns}/worldgen/noise/'
    DF = f'{ns}/worldgen/density_function/overworld/underriver/'
    R = lambda n: f'{ns}:overworld/underriver/{n}'
    N = lambda n: f'{ns}:underriver_{n}'
    tmpl = _find_interp(vanilla_noodle)
    assert tmpl, 'underriver: no interpolation node in vanilla noodle'

    def interp(inp):
        # same node format as the vanilla noodle (4x8x4 cells), but 4-block vertical cells: the tubes are only
        # 6..14 blocks tall, and linear interpolation over 8-block cells would flatten them away
        d = copy.deepcopy(tmpl); d['input'] = inp
        if d['type'] == 'minecraft:upscale':
            d['y'] = dict(d['y'], cell_size=Q['cell_y'])
        else:
            d['cell_size_y'] = Q['cell_y']
        return d

    def noise_def(name, octave, amps):
        write(NZ + f'underriver_{name}.json', {'base_octave': octave, 'octave_count': len(amps), 'base_amplitude': 1.0,
                                               'amplitude_modifiers': list(amps)} if len(amps) > 1 else
              {'base_octave': octave, 'base_amplitude': 1.0})

    def h_gate(lo, hi):
        # terrain height estimate h = 128 * (1 + offset); penalty 2 below lo, 0 above hi
        return _lin_spline(offset_ref, [(lo / 128.0 - 1.0, 2.0), (hi / 128.0 - 1.0, 0.0)])

    noise_def('rough', -4, [1.0, 0.5])   # wall roughness (~16-block wavelength, |n| <~ 1)

    def tube(kind):
        """returns (carve DF inside its Y band, horizontal-distance^2 ref (blocks^2))"""
        noise_def(f'{kind}_path', Q[f'{kind}_octave'], Q[f'{kind}_amps'])
        noise_def(f'{kind}_warp_a', Q[f'{kind}_warp_octave'], [1.0, 0.5])
        noise_def(f'{kind}_warp_b', Q[f'{kind}_warp_octave'], [1.0, 0.5])
        noise_def(f'{kind}_shape', Q[f'{kind}_octave'] + 2, [1.0, 0.5])   # width / height modulation
        noise_def(f'{kind}_level', Q[f'{kind}_octave'] + 3, [1.0])
        w, e = Q[f'{kind}_warp'], float(Q['fd_step'])
        F = 1.0 / Q['hscale']

        def path(dx, dz):
            # path noise at (x+dx, z+dz), domain-warped (warp evaluated at the offset point too); all at (x, z) / hscale
            if F == 1.0:
                wa = _noise(N(f'{kind}_warp_a'), sx=dx or None, sz=dz or None)
                wb = _noise(N(f'{kind}_warp_b'), sx=dx or None, sz=dz or None)
                return _noise(N(f'{kind}_path'), sx=_add(_mul(wa, w), dx), sz=_add(_mul(wb, w), dz))
            wa = _noise(N(f'{kind}_warp_a'), xz=F, sx=(dx * F) or None, sz=(dz * F) or None)
            wb = _noise(N(f'{kind}_warp_b'), xz=F, sx=(dx * F) or None, sz=(dz * F) or None)
            return _noise(N(f'{kind}_path'), xz=F, sx=_add(_mul(wa, w * F), dx * F), sz=_add(_mul(wb, w * F), dz * F))
        # distance^2 to the zero-contour ~= P^2 / |grad P|^2 (gradient by forward differences over fd_step blocks)
        write(DF + f'{kind}_p.json', _cache(path(0.0, 0.0)))
        p0 = R(f'{kind}_p')
        gx = _add(path(e, 0.0), _mul(p0, -1.0))
        gz = _add(path(0.0, e), _mul(p0, -1.0))
        g2 = _add(_add(_sq(gx), _sq(gz)), 1e-12)
        dist2 = {'type': 'minecraft:div', 'left': _mul(_sq(p0), e * e), 'right': g2}
        # only evaluate the gradient near a contour: |P| above `near` is always far from the channel
        write(DF + f'{kind}_dist2.json', _cache(_rc(_abs(p0), 0.0, Q[f'{kind}_near'], dist2, 1.0e6)))
        hs = Q['hscale']
        hw = _lin_spline(_noise(N(f'{kind}_shape'), xz=F), [(x, 1.0 / (h * h * hs * hs)) for x, h in Q[f'{kind}_hw']])
        yc = _add(Q[f'{kind}_yc'], _mul(_noise(N(f'{kind}_level'), xz=F), Q[f'{kind}_yc_amp']))
        hinv = _lin_spline(_noise(N(f'{kind}_shape'), xz=0.7 * F), [(x, 1.0 / h) for x, h in Q[f'{kind}_hh']])
        write(DF + f'{kind}_r2.json', _cache(_mul(R(f'{kind}_dist2'), hw)))
        write(DF + f'{kind}_yc.json', _cache(yc))
        write(DF + f'{kind}_hinv.json', _cache(hinv))
        dy = _mul(_add('minecraft:y', _mul(R(f'{kind}_yc'), -1.0)), R(f'{kind}_hinv'))
        rough = _mul(_noise(N('rough'), xz=1.0, y=1.0), Q['roughness'])
        shape = _add(_add(R(f'{kind}_r2'), _sq(dy)), rough)
        gate = h_gate(*Q[f'{kind}_gate_h'])
        if kind == 'lava':
            noise_def('lava_rarity', Q['lava_rarity_octave'], [1.0])
            lo, hi = Q['lava_rarity']
            gate = _add(gate, _lin_spline(_noise(N('lava_rarity'), xz=F), [(lo, 2.0), (hi, 0.0)]))
        write(DF + f'{kind}_gate.json', _cache(gate))
        # closed gate (>= 1.9) skips the whole tube computation
        carve = _rc(R(f'{kind}_gate'), -1.0, 1.9, _add(_mul(_add(shape, -1.0), Q['strength']), R(f'{kind}_gate')), 1.0)
        return carve, R(f'{kind}_dist2')

    inner = 1.0
    river_zone = lava_zone = None
    if Q['lava']:
        c, lava_zone = tube('lava')
        inner = _rc('minecraft:y', *Q['lava_band'], c, inner)
    if Q['river']:
        c, river_zone = tube('river')
        inner = _rc('minecraft:y', *Q['river_band'], c, inner)
    write(DF + 'carve.json', interp(inner))
    return Result(R('carve'), river_zone, lava_zone, Q)
