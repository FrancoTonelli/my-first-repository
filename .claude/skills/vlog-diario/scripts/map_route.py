#!/usr/bin/env python3
"""Animated travel map (1920x1080, 30 fps): each leg of the trip is drawn as a line that a vehicle icon follows
(ferry, bus, longtail boat, plane, van, walk), with places popping in as they are reached and the camera zooming
between views. Coastlines come from the `global-land-mask` package (~1 km land/sea grid, smoothed).

usage: /opt/vlog-venv/bin/python -I map_route.py SPEC.json OUT.mp4
SPEC = {
  "seconds": 9.0,
  "views": {"wide": [lat, lon, lat_span], "zoom": [lat, lon, lat_span]},
  "places": [{"name": "Koh Tao", "lat": 10.09, "lon": 99.83, "side": "right", "views": ["wide"]}, ...],
  "context": [{"name": "Golfo de Tailandia", "lat": 9.3, "lon": 100.6, "views": ["wide"]}, ...],   # faint labels
  "legs": [{"mode": "ferry", "label": "Ferry · Koh Tao → Surat Thani", "view": "wide", "share": 0.3,
            "path": [[lat, lon], ...]}, ...],
  "hold": 0.12,   # share of the time at the end with everything still
  "extra_land": [{"lat": 7.97, "lon": 98.807, "rx_km": 0.5, "ry_km": 0.4, "rot": 20}]   # islands the ~1 km grid misses
}
A leg with "done": true is already drawn when the clip starts (to show the trip so far, one clip per stop).
Each leg starts with the camera moving to its view (if it changed). Places appear when the line reaches them."""
import json, math, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy import ndimage
from global_land_mask import globe

W, H, FPS = 1920, 1080, 30
FONT = '/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf'
FONT_M = '/usr/share/fonts/opentype/inter/InterDisplay-Medium.otf'
SEA_TOP, SEA_BOT = np.array([22, 92, 128]), np.array([12, 58, 88])
SHALLOW = np.array([70, 160, 178])
LAND, LAND_DARK = np.array([236, 224, 196]), np.array([206, 190, 152])
COAST = np.array([255, 255, 255])
MODE_COLOR = {'ferry': (64, 200, 235), 'bus': (255, 146, 54), 'longtail': (255, 214, 64), 'plane': (240, 240, 240),
              'van': (140, 220, 120), 'walk': (255, 255, 255)}

spec = json.load(open(sys.argv[1])); OUT = sys.argv[2]
N = int(round(spec['seconds'] * FPS))

# ---- land grid for the whole region (pre-smoothed in cell space so the coast is organic when zoomed)
lats = [v[0] for v in spec['views'].values()]; lons = [v[1] for v in spec['views'].values()]
span = max(v[2] for v in spec['views'].values())
la0, la1 = min(lats) - span, max(lats) + span
lo0, lo1 = min(lons) - span * 2.2, max(lons) + span * 2.2
r0, r1 = sorted([int(globe.lat_to_index(np.array([la1]))[0]), int(globe.lat_to_index(np.array([la0]))[0])])
c0, c1 = sorted([int(globe.lon_to_index(np.array([lo0]))[0]), int(globe.lon_to_index(np.array([lo1]))[0])])
grid = (~globe._mask[r0:r1 + 1, c0:c1 + 1]).astype(np.float32)   # _mask es True en el mar
glat, glon = globe._lat[r0:r1 + 1], globe._lon[c0:c1 + 1]
land_s = ndimage.gaussian_filter(grid, 0.6)
halo_s = ndimage.gaussian_filter(grid, 5.0)
shade_s = ndimage.gaussian_filter(grid, 2.5)

def cell(lat, lon):
    r = (lat - glat[0]) / (glat[-1] - glat[0]) * (len(glat) - 1)
    c = (lon - glon[0]) / (glon[-1] - glon[0]) * (len(glon) - 1)
    return r, c

def ease(x):
    x = min(1.0, max(0.0, x)); return x * x * (3 - 2 * x)

def ease_out_back(x):
    x = min(1.0, max(0.0, x)); c = 1.6; return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2

# ---- timeline: legs share the time; a view change eats the first 35% of its leg
legs = spec['legs']; hold = spec.get('hold', 0.1)
tot = sum(l['share'] for l in legs if not l.get('done')) or 1.0; t = 0.0
for l in legs:
    if l.get('done'): l['t0'] = l['t1'] = -1.0; continue      # ya recorrido: dibujado desde el principio
    l['t0'] = t; l['t1'] = t + l['share'] / tot * (1 - hold); t = l['t1']
views = spec['views']
def camera(u):
    prev = views[legs[0]['view']]
    for k, l in enumerate(legs):
        v = views[l['view']]
        if u < l['t0']: return prev
        if l['view'] != (legs[k - 1]['view'] if k else l['view']):
            z1 = l['t0'] + 0.35 * (l['t1'] - l['t0'])
            if u < z1:
                e = ease((u - l['t0']) / (z1 - l['t0']))
                # zoom in log space so it feels constant
                s = math.exp(math.log(prev[2]) * (1 - e) + math.log(v[2]) * e)
                return [prev[0] * (1 - e) + v[0] * e, prev[1] * (1 - e) + v[1] * e, s]
        prev = v
    return prev

def leg_progress(l, u):
    a = l['t0']
    if k_changes_view(l): a = l['t0'] + 0.35 * (l['t1'] - l['t0'])
    return ease((u - a) / (l['t1'] - a))

def k_changes_view(l):
    k = legs.index(l)
    return k > 0 and legs[k - 1]['view'] != l['view']

# smooth paths (Catmull-Rom) and arc-length tables in local km-ish units
def smooth(pts, n=24):
    P = np.array(pts, float)
    if len(P) < 3: return np.linspace(P[0], P[-1], n * 2)
    P = np.vstack([P[0], P, P[-1]]); out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for s in np.linspace(0, 1, n, endpoint=False):
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * s + (2 * p0 - 5 * p1 + 4 * p2 - p3) * s * s + (-p0 + 3 * p1 - 3 * p2 + p3) * s ** 3))
    out.append(P[-2]); return np.array(out)
for l in legs:
    l['pts'] = smooth(l['path'])
    d = np.r_[0, np.cumsum(np.hypot(np.diff(l['pts'][:, 0]), np.diff(l['pts'][:, 1]) * math.cos(math.radians(l['pts'][0, 0]))))]
    l['arc'] = d / d[-1]

def along(l, p):
    i = np.searchsorted(l['arc'], p)
    i = min(max(i, 1), len(l['arc']) - 1); a0, a1 = l['arc'][i - 1], l['arc'][i]
    f = 0 if a1 == a0 else (p - a0) / (a1 - a0)
    return l['pts'][i - 1] * (1 - f) + l['pts'][i] * f, i

def project(cam):
    clat, clon, s = cam; k = H / s; cosl = math.cos(math.radians(clat))
    return lambda lat, lon: ((lon - clon) * cosl * k + W / 2, (clat - lat) * k + H / 2)

# ---- static pixel grids
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
sea = (SEA_TOP[None, None] * (1 - yy[..., None] / H) + SEA_BOT[None, None] * (yy[..., None] / H)).astype(np.float32)
vign = (1 - 0.28 * (((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)[..., None] / 2).astype(np.float32)

def base_map(cam):
    clat, clon, s = cam; k = H / s; cosl = math.cos(math.radians(clat))
    lat = clat - (yy - H / 2) / k; lon = clon + (xx - W / 2) / (k * cosl)
    r, c = cell(lat, lon)
    L = ndimage.map_coordinates(land_s, [r, c], order=1, mode='nearest')
    Hh = ndimage.map_coordinates(halo_s, [r, c], order=1, mode='nearest')
    Sh = ndimage.map_coordinates(shade_s, [r, c], order=1, mode='nearest')
    for e in spec.get('extra_land', []):     # islas chicas que la grilla de ~1 km no tiene: elipses suaves
        dy = (lat - e['lat']) * 111.0; dx = (lon - e['lon']) * 111.0 * math.cos(math.radians(e['lat']))
        a = math.radians(e.get('rot', 0)); u_ = dx * math.cos(a) + dy * math.sin(a); v_ = -dx * math.sin(a) + dy * math.cos(a)
        v = np.exp(-((u_ / e['rx_km']) ** 2 + (v_ / e['ry_km']) ** 2) * 0.7).astype(np.float32)
        L = np.maximum(L, v); Sh = np.maximum(Sh, v * 0.9); Hh = np.maximum(Hh, np.exp(-((u_ / (e['rx_km'] * 3)) ** 2 + (v_ / (e['ry_km'] * 3)) ** 2)).astype(np.float32) * 0.35)
    px_cell = k / 120.0                                   # pixels per grid cell
    edge = max(0.6, 1.2 / max(px_cell, 0.2))             # anti-aliased coast in value units
    a = np.clip((L - 0.5) / (edge * 0.12) + 0.5, 0, 1)[..., None]
    sh = np.clip(Hh * 3, 0, 1)[..., None] * 0.55
    img = sea * (1 - sh) + SHALLOW * sh
    land = LAND_DARK * (1 - Sh[..., None]) + LAND * Sh[..., None]
    land = LAND * 0.55 + land * 0.45 + 0
    img = img * (1 - a) + land * a
    ring = np.clip(1 - np.abs(L - 0.5) / (edge * 0.12 + 0.04), 0, 1)[..., None] * 0.55
    img = img * (1 - ring) + COAST * ring
    img = img * vign
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))

# ---- vehicle icons (white silhouettes, drawn at 4x and reduced)
def icon(mode, size=64):
    S = size * 4; im = Image.new('L', (S, S), 0); d = ImageDraw.Draw(im)
    if mode == 'ferry':
        d.polygon([(S*.10, S*.58), (S*.90, S*.58), (S*.78, S*.78), (S*.22, S*.78)], fill=255)
        d.rectangle([S*.28, S*.40, S*.70, S*.58], fill=255)
        d.rectangle([S*.40, S*.26, S*.58, S*.40], fill=255)
        for x in (.33, .45, .57): d.rectangle([S*x, S*.45, S*(x+.07), S*.52], fill=0)
    elif mode == 'bus':
        d.rounded_rectangle([S*.14, S*.26, S*.86, S*.72], radius=S*.08, fill=255)
        for x in (.20, .36, .52): d.rectangle([S*x, S*.33, S*(x+.13), S*.48], fill=0)
        d.rectangle([S*.68, S*.33, S*.80, S*.60], fill=0)
        for x in (.30, .70): d.ellipse([S*(x-.08), S*.64, S*(x+.08), S*.80], fill=255); d.ellipse([S*(x-.035), S*.685, S*(x+.035), S*.755], fill=0)
    elif mode == 'longtail':
        d.polygon([(S*.06, S*.56), (S*.70, S*.62), (S*.90, S*.38), (S*.84, S*.62), (S*.70, S*.72), (S*.12, S*.68)], fill=255)
        d.rectangle([S*.30, S*.40, S*.58, S*.44], fill=255)
        for x in (.32, .56): d.rectangle([S*x, S*.44, S*(x+.02), S*.58], fill=255)
        d.line([(S*.10, S*.58), (S*.02, S*.80)], fill=255, width=int(S*.025))
    elif mode == 'plane':
        d.polygon([(S*.50, S*.10), (S*.56, S*.40), (S*.90, S*.58), (S*.90, S*.64), (S*.56, S*.56), (S*.54, S*.80),
                   (S*.64, S*.88), (S*.36, S*.88), (S*.46, S*.80), (S*.44, S*.56), (S*.10, S*.64), (S*.10, S*.58), (S*.44, S*.40)], fill=255)
    else:
        d.ellipse([S*.3, S*.3, S*.7, S*.7], fill=255)
    return im.resize((size, size), Image.LANCZOS)

ICONS = {l['mode']: icon(l['mode']) for l in legs}
def badge(mode, scale=1.0):
    R = int(46 * scale); S = R * 2 + 12
    im = Image.new('RGBA', (S * 4, S * 4), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    c = S * 2
    d.ellipse([c - R * 4 - 14, c - R * 4 - 14 + 10, c + R * 4 + 14, c + R * 4 + 14 + 10], fill=(0, 0, 0, 70))
    d.ellipse([c - R * 4, c - R * 4, c + R * 4, c + R * 4], fill=MODE_COLOR.get(mode, (255, 255, 255)) + (255,))
    d.ellipse([c - R * 4, c - R * 4, c + R * 4, c + R * 4], outline=(255, 255, 255, 255), width=18)
    im = im.resize((S, S), Image.LANCZOS)
    ic = ICONS[mode].resize((int(R * 1.3), int(R * 1.3)), Image.LANCZOS)
    dark = Image.new('RGBA', ic.size, (20, 30, 40, 255)); im.paste(dark, ((S - ic.size[0]) // 2, (S - ic.size[1]) // 2), ic)
    return im

_fc = {}
def font(sz, medium=False):
    k = (sz, medium)
    if k not in _fc: _fc[k] = ImageFont.truetype(FONT_M if medium else FONT, sz)
    return _fc[k]

def label(d, x, y, text, side, size=46, alpha=255, scale=1.0):
    if alpha <= 0: return
    f = font(int(size * scale)); w = d.textlength(text, font=f)
    ox = {'right': 26, 'left': -26 - w, 'up': -w / 2, 'down': -w / 2}[side]
    oy = {'right': -size * scale * .62, 'left': -size * scale * .62, 'up': -size * scale * 1.8, 'down': size * scale * .45}[side]
    for dx, dy in ((0, 4), (2, 3), (-2, 3)):
        d.text((x + ox + dx, y + oy + dy), text, font=f, fill=(0, 0, 0, int(alpha * .45)))
    d.text((x + ox, y + oy), text, font=f, fill=(255, 255, 255, alpha))

def dashed(d, pts, color, width, dash=26, gap=16):
    """Línea punteada robusta: remuestrea la polilínea cada 2 px y dibuja los tramos que caen en un guion."""
    P = np.array(pts, np.float64)
    if len(P) < 2: return
    seg = np.hypot(*np.diff(P, axis=0).T); cum = np.r_[0, np.cumsum(seg)]
    if cum[-1] < 1: return
    s = np.arange(0, cum[-1], 2.0); s = np.r_[s, cum[-1]]
    x = np.interp(s, cum, P[:, 0]); y = np.interp(s, cum, P[:, 1])
    on = (s % (dash + gap)) < dash
    k = 0
    while k < len(s) - 1:
        if not on[k]: k += 1; continue
        m = k
        while m < len(s) - 1 and on[m + 1]: m += 1
        if m > k: d.line(list(zip(x[k:m + 1], y[k:m + 1])), fill=color, width=width, joint='curve')
        k = m + 1

def frame(n):
    u = n / max(1, N - 1); cam = camera(u); P = project(cam)
    img = base_map(cam).convert('RGBA')
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    cur_view = next((l['view'] for l in legs if u < l['t1']), legs[-1]['view'])
    zoom_ok = lambda p: cur_view in p.get('views', list(views))
    for c in spec.get('context', []):
        if zoom_ok(c):
            x, y = P(c['lat'], c['lon']); f = font(30, True); w = d.textlength(c['name'], font=f)
            d.text((x - w / 2, y), c['name'], font=f, fill=(255, 255, 255, 120))
    # finished and current lines
    active = None
    for l in legs:
        if u < l['t0']: break
        p = 1.0 if u >= l['t1'] else leg_progress(l, u)
        col = MODE_COLOR.get(l['mode'], (255, 255, 255))
        m = max(2, int(np.searchsorted(l['arc'], p)) + 1)
        pts = [P(a, b) for a, b in l['pts'][:m]]
        pos, _ = along(l, p); pts[-1] = P(*pos)
        d.line(pts, fill=(0, 0, 0, 80), width=12, joint='curve')
        dashed(d, pts, col + (255,), 8)
        if l['t0'] <= u < l['t1'] or (l is legs[-1] and u >= l['t1']): active = (l, pos)
    # places: dot + label pop when the line reaches them (the first one is there from the start)
    reach = {}
    for k, l in enumerate(legs):
        if k == 0: reach.setdefault(tuple(l['path'][0]), 0.0)
        reach.setdefault(tuple(l['path'][-1]), l['t1'] - 0.02)
    for pl in spec['places']:
        if not zoom_ok(pl): continue
        key = min(reach, key=lambda q: abs(q[0] - pl['lat']) + abs(q[1] - pl['lon']))
        t_in = reach[key] if abs(key[0] - pl['lat']) + abs(key[1] - pl['lon']) < 0.05 else pl.get('at', 0.0)
        e = (u - t_in) * spec['seconds'] / 0.45
        if e < 0: continue
        sc = ease_out_back(e); x, y = P(pl['lat'], pl['lon'])
        r = 13 * sc
        d.ellipse([x - r - 5, y - r - 5, x + r + 5, y + r + 5], fill=(255, 255, 255, 255))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(230, 60, 70, 255))
        label(d, x, y, pl['name'], pl.get('side', 'right'), 52 if pl.get('big') else 46, int(255 * min(1, e * 1.5)), 0.85 + 0.15 * min(1, sc))
    if active:
        l, pos = active; x, y = P(*pos)
        gone = max(0.0, (u - legs[-1]['t1']) * spec['seconds'] / 0.35) if l is legs[-1] else 0.0   # al llegar, el ícono se va
        if gone < 1:
            b = badge(l['mode'], 1 - 0.5 * gone); b.putalpha(b.getchannel('A').point(lambda a: int(a * (1 - gone))))
            ov.alpha_composite(b, (int(x - b.size[0] / 2), int(y - b.size[1] / 2)))
        # leg caption, top-left pill
        f = font(44); txt = l['label']; w = d.textlength(txt, font=f)
        fade = min(1.0, (u - l['t0']) * spec['seconds'] / 0.35)
        d.rounded_rectangle([60, 56, 60 + w + 64 + 70, 56 + 84], radius=42, fill=(10, 20, 30, int(170 * fade)))
        ic = ICONS[l['mode']].resize((54, 54), Image.LANCZOS)
        tint = Image.new('RGBA', ic.size, MODE_COLOR.get(l['mode'], (255, 255, 255)) + (int(255 * fade),))
        ov.paste(tint, (88, 71), ic)
        d.text((88 + 70, 70), txt, font=f, fill=(255, 255, 255, int(255 * fade)))
    img.alpha_composite(ov)
    return img.convert('RGB')

ff = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS),
                       '-i', '-', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-shortest', '-c:v', 'libx264',
                       '-preset', 'medium', '-crf', '16', '-pix_fmt', 'yuv420p', '-c:a', 'aac', OUT],   # audio mudo: sirve también como b-roll
                      stdin=subprocess.PIPE)
for n in range(N):
    ff.stdin.write(frame(n).tobytes())
    if n % 30 == 0: print('frame', n, '/', N, flush=True, file=sys.stderr)
ff.stdin.close(); ff.wait()
print('done', OUT)
