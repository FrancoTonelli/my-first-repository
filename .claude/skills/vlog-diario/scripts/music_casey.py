"""Pista original con onda de vlog estilo Casey: groove con peso (bombo y bajo al frente), acordes en los medios,
nada de campanitas ni punteos agudos. Sintetizada acá: sin derechos. Cuatro estilos bien distintos entre sí:
  boom   hip-hop boom-bap polvoriento (Rhodes, bajo redondo, vinilo)          ~90 BPM
  house  deep house con bombo en negras y bombeo (stabs de acordes, bajo)     ~120 BPM
  indie  indie electrónico / synth-pop que empuja (bajo en corcheas, pad)     ~110 BPM
  funk   groove funky (bajo con swing, clavinet apagado, palmas)              ~100 BPM
Todo consonante: cada voz toca notas del acorde que suena (tríadas), registro medio-grave, agudos filtrados.
uso: /opt/vlog-venv/bin/python -I music_casey.py SALIDA.wav SEGUNDOS ESTILO [VARIANTE] [BPM]
Renderizar el video con VLOG_BPM=<BPM> (si no se pasa BPM, el del estilo; lo imprime al final)."""
import sys, wave
import numpy as np
from scipy.signal import butter, sosfilt

SR = 48000
OUT, DUR, STYLE = sys.argv[1], float(sys.argv[2]), sys.argv[3]
VAR = int(sys.argv[4]) if len(sys.argv) > 4 else 0
DEF_BPM = dict(boom=90, house=120, indie=110, funk=100)
BPM = float(sys.argv[5]) if len(sys.argv) > 5 else (
    [86, 92, 88, 94, 90][VAR % 5] if STYLE == 'boom' else DEF_BPM[STYLE])   # boom: el tempo también varía por día
beat = 60 / BPM; bar = 4 * beat; s16 = beat / 4
n = int(SR * (DUR + 4 * bar))
rng = np.random.default_rng(1000 + VAR * 7 + len(STYLE))
bus = {k: np.zeros((n, 2)) for k in ('drums', 'bass', 'keys', 'pad', 'lead')}
SC = np.ones(n)   # sidechain (bombeo) para pad/keys/bajo

def midi(m): return 440 * 2 ** ((m - 69) / 12)
def T(sec): return np.arange(max(1, int(SR * sec))) / SR
def add(b, sig, t0, pan=0.0, gain=1.0):
    i = int(t0 * SR); j = min(n, i + len(sig))
    if i >= n or j <= i: return
    s = sig[:j - i] * gain
    bus[b][i:j, 0] += s * (1 - pan) ; bus[b][i:j, 1] += s * (1 + pan)
def lp(x, fc, order=2): return sosfilt(butter(order, fc, 'low', fs=SR, output='sos'), x, axis=0)
def hp(x, fc, order=2): return sosfilt(butter(order, fc, 'high', fs=SR, output='sos'), x, axis=0)
def bp(x, lo, hi): return sosfilt(butter(2, [lo, hi], 'band', fs=SR, output='sos'), x)
_c = {}
def cache(key, fn):
    if key not in _c: _c[key] = fn()
    return _c[key]

# ---------------------------------------------------------------- percusión
def kick(kind):
    def f():
        t = T(0.5)
        if kind == 'boom':   # redondo y largo
            fr = 48 + 90 * np.exp(-t * 30); env = np.exp(-t * 6)
        elif kind == 'house':  # corto y con punch
            fr = 50 + 110 * np.exp(-t * 40); env = np.exp(-t * 9)
        else:
            fr = 52 + 100 * np.exp(-t * 35); env = np.exp(-t * 8)
        s = np.sin(2 * np.pi * np.cumsum(fr) / SR) * env
        click = bp(rng.standard_normal(len(t)), 1500, 4000) * np.exp(-t * 300) * 0.25
        return np.tanh((s + click) * 1.6) * 0.62
    return cache(('kick', kind), f)
def snare(kind):
    def f():
        t = T(0.3)
        body = np.sin(2 * np.pi * 185 * t) * np.exp(-t * 25) * 0.5
        noise = bp(rng.standard_normal(len(t)), 900 if kind == 'boom' else 1400, 6000) * np.exp(-t * (16 if kind == 'boom' else 22))
        return (body + noise * 0.8) * 0.34
    return cache(('snare', kind), f)
def clap():
    def f():
        t = T(0.25); e = np.zeros(len(t))
        for d in (0, 0.011, 0.022): e += np.exp(-np.clip(t - d, 0, None) * 60) * (t >= d)
        e += np.exp(-t * 14) * 0.5
        return bp(rng.standard_normal(len(t)), 900, 5000) * e * 0.18
    return cache('clap', f)
def hat(open_=False):
    def f():
        t = T(0.25 if open_ else 0.05)
        s = lp(hp(rng.standard_normal(len(t)), 6000), 10000)   # sin chillar
        return s * np.exp(-t * (14 if open_ else 80)) * (0.11 if open_ else 0.08)
    return cache(('hat', open_), f)
def shaker():
    return cache('shk', lambda: lp(hp(rng.standard_normal(int(SR * 0.09)), 3000), 8000)
                 * np.sin(np.pi * T(0.09) / 0.09) ** 2 * 0.06)

# ---------------------------------------------------------------- instrumentos (agudos limitados)
def saw(fr, t, top=2500):   # diente de sierra con armónicos solo hasta `top` Hz (fr puede variar en el tiempo)
    f0 = float(np.max(fr)); K = max(1, int(top // f0)); s = np.zeros(len(t))
    ph = 2 * np.pi * (np.cumsum(fr) / SR if np.ndim(fr) else fr * t)
    for k in range(1, K + 1): s += np.sin(k * ph) / k
    return s * 0.55
def bass_note(m, length, kind):
    def f():
        t = T(length); fr = midi(m)
        env = np.minimum(1, t * 150) * np.clip((length - t) * 30, 0, 1)
        if kind == 'boom':    # redondo, casi seno
            s = np.sin(2 * np.pi * fr * t) + 0.3 * np.sin(4 * np.pi * fr * t) * np.exp(-t * 4)
            env *= np.exp(-t * 1.2)
        elif kind == 'funk':  # con ataque y algo de mordida
            s = saw(fr, t, 900) * (0.4 + 0.6 * np.exp(-t * 10)) + np.sin(2 * np.pi * fr * t) * 0.7
        else:                 # house / indie: sub + sierra filtrada
            s = np.sin(2 * np.pi * fr * t) * 0.8 + saw(fr, t, 700) * 0.45
        return s * env * 0.42
    return cache(('bass', m, round(length, 3), kind), f)
def rhodes(m, length, vel=1.0):
    def f():
        t = T(length); fr = midi(m)
        s = np.sin(2 * np.pi * fr * t + 0.6 * np.sin(2 * np.pi * fr * t) * np.exp(-t * 5))
        s += 0.15 * np.sin(2 * np.pi * 2 * fr * t) * np.exp(-t * 3)
        env = (1 - np.exp(-t * 300)) * np.exp(-t * 0.9) * np.clip((length - t) * 10, 0, 1)
        return s * env * (1 + 0.12 * np.sin(2 * np.pi * 5 * t)) * 0.16 * vel
    return cache(('rh', m, round(length, 3), vel), f)
def stab(notes, length):   # acorde corto de sintetizador (house)
    def f():
        t = T(length); s = np.zeros(len(t))
        for m in notes:
            for det in (0.997, 1.003): s += saw(midi(m) * det, t, 2200)
        env = (1 - np.exp(-t * 400)) * np.exp(-t * 7)
        return s * env / len(notes) * 0.30
    return cache(('st', tuple(notes), round(length, 3)), f)
def padc(notes, length, top=1400):
    def f():
        t = T(length); s = np.zeros(len(t))
        for m in notes:
            for det in (0.996, 1.0, 1.004): s += saw(midi(m) * det, t, top)
        env = np.minimum(1, t / 0.5) * np.clip((length - t) / 0.4, 0, 1)
        return s * env / (3 * len(notes)) * 0.30
    return cache(('pad', tuple(notes), round(length, 3), top), f)
def clav(m, length):   # clavinet apagado (funk), registro medio
    def f():
        t = T(length); fr = midi(m)
        s = saw(fr, t, 1800) * 0.6 + np.sin(2 * np.pi * 2 * fr * t) * 0.3
        return s * (1 - np.exp(-t * 500)) * np.exp(-t * 18) * 0.16
    return cache(('cl', m, round(length, 3)), f)
def guitar(m, length):   # cuerda pulsada apagada (Karplus-Strong), medio
    def f():
        fr = midi(m); N = int(SR / fr); L_ = int(SR * length)
        buf = rng.uniform(-1, 1, N); out = np.zeros(L_)
        for i in range(L_):
            out[i] = buf[i % N]; buf[i % N] = 0.5 * (buf[i % N] + buf[(i + 1) % N]) * 0.985
        return lp(out, 2400) * 0.22
    return cache(('gt', m, round(length, 3)), f)
def lead(m, length):   # melodía suave: sierra filtrada en registro medio (C4–C5)
    def f():
        t = T(length); fr = midi(m)
        vib = 1 + 0.004 * np.sin(2 * np.pi * 5.2 * t) * np.minimum(1, t * 3)
        s = saw(fr * vib, t, 1800) * 0.7 + np.sin(2 * np.pi * fr * t) * 0.5
        env = np.minimum(1, t * 40) * np.clip((length - t) * 12, 0, 1) * (0.8 + 0.2 * np.exp(-t * 3))
        return s * env * 0.13
    return cache(('ld', m, round(length, 3)), f)

# ---------------------------------------------------------------- armonía (solo tríadas)
PROGS = [  # grados (0 = tónica) con calidad; cada uno dura 1 compás (2 si el estilo lo pide)
    [(0, 'M'), (9, 'm'), (5, 'M'), (7, 'M')],        # I vi IV V
    [(9, 'm'), (5, 'M'), (0, 'M'), (7, 'M')],        # vi IV I V
    [(0, 'M'), (7, 'M'), (9, 'm'), (5, 'M')],        # I V vi IV
    [(2, 'm'), (7, 'M'), (0, 'M'), (9, 'm')],        # ii V I vi
    [(0, 'm'), (8, 'M'), (3, 'M'), (10, 'M')],       # i VI III VII (menor)
    [(0, 'm'), (5, 'm'), (8, 'M'), (7, 'M')],        # i iv VI V
]
KEY = [45, 47, 48, 50, 52, 43, 46, 49][VAR % 8]   # tónica en el registro del bajo (A2..)
prog = PROGS[(VAR + {'boom': 0, 'house': 2, 'indie': 1, 'funk': 3}[STYLE]) % len(PROGS)]
def triad(deg, q):
    r = KEY + deg; return [r, r + (3 if q == 'm' else 4), r + 7]
def voicing(ch, low=55):   # acorde en el registro medio (G3..), inversión que menos salta
    out = []
    for m in ch:
        while m < low: m += 12
        while m >= low + 12: m -= 12
        out.append(m)
    return sorted(out)

# ---------------------------------------------------------------- arreglo
bars = int(np.ceil((DUR + 2 * bar) / bar))
chord_bars = 2 if STYLE in ('boom',) else 1
def chord_at(b): return prog[(b // chord_bars) % len(prog)]
def section(b):   # intro 4, A 16, B 16, puente 8, ... (ciclo de 44 compases desde el 4)
    if b < 4: return 'intro'
    k = (b - 4) % 40
    return 'A' if k < 16 else 'B' if k < 32 else 'break'
swing = 0.12 if STYLE in ('boom', 'funk') else 0.0
# ---- variación por día dentro de un mismo estilo (pedido del usuario: la música tiene que ser SIEMPRE variada)
vr = np.random.default_rng(4242 + VAR)
def pick(xs): return xs[int(vr.integers(0, len(xs)))]
BOOM = dict(
    kick=pick([(0, 7, 10), (0, 8, 10), (0, 3, 10), (0, 6, 9, 11), (0, 10, 11), (0, 5, 8, 13)]),
    ghost=pick([(), (7,), (15,), (7, 15), (11,)]),
    hats=pick(['8', '16', 'off']),
    keys=pick(['sustain', 'chop', 'arp', 'guitar']),
    bass=pick(['root5', 'walk', 'octave', 'sync']),
    lead=pick(['lead', 'rhodes', 'guitar', 'none']),
    chord_bars=pick([1, 2]),
)
if STYLE == 'boom':
    swing = pick([0.06, 0.10, 0.14, 0.18])
    chord_bars = BOOM['chord_bars']
def st(b, step):   # tiempo de una semicorchea con swing en las pares
    t = b * bar + step * s16
    return t + (s16 * swing if step % 2 == 1 else 0)
motif_rng = np.random.default_rng(77 + VAR)
MOTIF = [(int(motif_rng.integers(0, 16)), int(motif_rng.integers(0, 3))) for _ in range(5)]
MOTIF = sorted({s: d for s, d in MOTIF}.items())

for b in range(bars):
    sec = section(b); deg, q = chord_at(b); ch = triad(deg, q); v = voicing(ch)
    full = sec in ('A', 'B'); t0 = b * bar
    # ---- batería
    if sec != 'break' or b % 8 >= 6:
        for step in range(16):
            t = st(b, step)
            if STYLE == 'house':
                if step % 4 == 0:
                    add('drums', kick('house'), t)
                    i = int(t * SR); L_ = int(beat * SR * 0.9)
                    if i < n: SC[i:i + L_] = np.minimum(SC[i:i + L_], 1 - 0.55 * np.exp(-np.arange(min(L_, n - i)) / SR * 9))
                if step % 4 == 2 and sec != 'intro': add('drums', hat(True), t, 0.15)
                if step in (4, 12) and full: add('drums', clap(), t)
                if step % 2 == 1 and full: add('drums', hat(), t, -0.2, 0.7)
            elif STYLE == 'boom':
                if step in BOOM['kick'] or (step == 15 and b % 2): add('drums', kick('boom'), t)
                if step in (4, 12) and sec != 'intro': add('drums', snare('boom'), t)
                if step in BOOM['ghost'] and full: add('drums', snare('boom'), t, 0, 0.3)
                h = BOOM['hats']
                if (h == '8' and step % 2 == 0) or h == '16' or (h == 'off' and step % 4 == 2):
                    add('drums', hat(h == 'off'), t, 0.2, (0.8 if step % 4 else 1.0) * (0.7 if h == '16' and step % 2 else 1))
            elif STYLE == 'indie':
                if step in (0, 6, 8) or (step == 14 and b % 4 == 3): add('drums', kick('indie'), t)
                if step in (4, 12) and sec != 'intro': add('drums', snare('indie'), t); add('drums', clap(), t, 0, 0.6)
                if step % 2 == 0 and full: add('drums', hat(step % 8 == 6), t, 0.2)
                if full: add('drums', shaker(), t, -0.3, 0.8)
            else:   # funk
                if step in (0, 3, 8, 10) : add('drums', kick('funk'), t)
                if step in (4, 12) and sec != 'intro': add('drums', snare('funk'), t); add('drums', clap(), t, 0.1, 0.7)
                if full or sec == 'intro': add('drums', hat(step == 14), t, 0.25, 0.9 if step % 2 else 1.0)
    # ---- bajo (raíz, quinta y octava: nada fuera del acorde)
    r = ch[0]; r = r - 12 if r > 50 else r
    if sec != 'break':
        if STYLE == 'house':
            for step in (2, 6, 10, 14): add('bass', bass_note(r if step != 10 else r + 12, beat * 0.45, 'house'), st(b, step))
        elif STYLE == 'boom':
            bp_ = {'root5': ((0, 0, 1.6), (10, 7, 0.9)), 'walk': ((0, 0, 0.9), (4, 4 if q == 'M' else 3, 0.9), (8, 7, 0.9), (12, 12, 0.9)),
                   'octave': ((0, 0, 1.4), (6, 12, 0.4), (8, 0, 0.9), (14, 12, 0.4)), 'sync': ((0, 0, 0.7), (3, 0, 0.5), (10, 7, 0.7), (13, 12, 0.5))}[BOOM['bass']]
            for step, iv, ln in bp_: add('bass', bass_note(r + iv, beat * ln, 'boom'), st(b, step))
        elif STYLE == 'indie':
            for step in range(0, 16, 2): add('bass', bass_note(r + (12 if step in (6, 14) else 0), beat * 0.42, 'indie'), st(b, step))
        else:
            for step, iv in ((0, 0), (3, 12), (6, 7), (8, 0), (11, 12), (14, 7)): add('bass', bass_note(r + iv, s16 * 1.6, 'funk'), st(b, step))
    # ---- acordes
    if STYLE == 'house':
        if full or sec == 'break':
            for step in ((3, 6, 11) if b % 2 else (3, 8, 14)): add('keys', stab(v, beat * 0.6), st(b, step), 0.1)
        add('pad', padc(v, bar, 900 if sec == 'intro' else 1400), t0)
    elif STYLE == 'boom':
        km = BOOM['keys']
        if km == 'sustain' and b % chord_bars == 0:
            for i_, m in enumerate(v): add('keys', rhodes(m, bar * chord_bars * 0.95), t0 + i_ * 0.012, (i_ - 1) * 0.3)
        elif km == 'chop':
            for step in (0, 3, 6, 10):
                for i_, m in enumerate(v): add('keys', rhodes(m, beat * 0.7), st(b, step) + i_ * 0.008, (i_ - 1) * 0.3)
        elif km == 'arp':
            for k_, step in enumerate(range(0, 16, 2)): add('keys', rhodes(v[[0, 1, 2, 1][k_ % 4]] + (12 if k_ % 8 == 4 else 0), beat * 0.9), st(b, step), 0.25 * (-1) ** k_)
        else:
            for step in (0, 2, 6, 8, 10, 14): add('keys', guitar(v[(step // 2) % 3], beat * 0.45), st(b, step), 0.3 * (1 if step % 4 else -1))
        if sec == 'B' or km != 'sustain': add('pad', padc(v, bar, 1000), t0, 0, 0.4 if km != 'sustain' else 0.6)
    elif STYLE == 'indie':
        add('pad', padc(v, bar, 1600 if full else 1000), t0)
        if full:
            for step in range(0, 16, 2): add('keys', guitar(v[(step // 2) % 3], beat * 0.5), st(b, step), 0.35 * (1 if step % 4 else -1))
    else:
        for step in (2, 5, 7, 10, 13, 15):
            if sec != 'intro': add('keys', clav(v[step % 3], s16 * 1.2), st(b, step), 0.25)
        if b % 2 == 0:
            for m in v: add('pad', rhodes(m, bar * 2 * 0.95, 0.8), t0)
    # ---- melodía (solo en B, notas del acorde en C4–C5)
    if sec == 'B':
        tones = sorted(set([m + 12 * k for m in ch for k in range(-1, 3) if 60 <= m + 12 * k <= 74]))
        li = BOOM['lead'] if STYLE == 'boom' else 'lead'
        for step, idx in (MOTIF if li != 'none' else []):
            m = tones[(idx + (b % 4)) % len(tones)]
            add('lead', {'lead': lambda: lead(m, s16 * 3.5), 'rhodes': lambda: rhodes(m, s16 * 4, 1.3),
                         'guitar': lambda: guitar(m, s16 * 4) * 1.4}[li](), st(b, step), -0.15)

# ---------------------------------------------------------------- mezcla (agudos controlados)
GAIN = dict(drums=0.8, bass=0.62, keys=2.2, pad=1.7, lead=2.0)   # equilibrio: graves con peso, medios presentes
mix = (bus['drums'] * GAIN['drums'] + bus['bass'] * SC[:, None] * GAIN['bass']
       + lp(bus['keys'], 3200) * SC[:, None] * GAIN['keys'] + lp(bus['pad'], 2600) * SC[:, None] * GAIN['pad']
       + lp(bus['lead'], 3000) * GAIN['lead'])
if STYLE == 'boom':   # vinilo
    cr = (rng.random(n) < 0.0009) * rng.standard_normal(n) * 0.06
    mix += lp(cr, 5000)[:, None] + lp(rng.standard_normal(n), 3000)[:, None] * 0.002
mix = hp(mix, 30)
# eco corto en las teclas (espacio, sin barro)
mix = np.tanh(mix * 1.2) / 1.2
mix /= max(1e-6, np.max(np.abs(mix))) / 0.89
fo = int(SR * 2); end = int(SR * DUR); mix = mix[:end]; mix[-fo:] *= np.linspace(1, 0, fo)[:, None]
w = wave.open(OUT, 'wb'); w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
w.writeframes((mix * 32767).astype(np.int16).tobytes()); w.close()
extra = f" · {BOOM} swing {swing}" if STYLE == 'boom' else ''
print(f'{OUT}: estilo {STYLE}, variante {VAR}, {BPM:g} BPM -> renderizar con VLOG_BPM={BPM:g}{extra}')
