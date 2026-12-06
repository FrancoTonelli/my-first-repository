#!/usr/bin/env python3
"""Escaneo de clips bajo el agua (o cualquier clip largo con pocos segundos útiles) para encontrar los tramos buenos.

Muestra cada clip a 4 fps en baja resolución y mide por cuadro:
  - uw:    ¿está bajo el agua? (el rojo casi desaparece frente a verde/azul)
  - sharp: nitidez (varianza del laplaciano), normalizada por clip
  - shake: movimiento global entre cuadros (cámara sacudida / burbujas / paneo brusco)
  - det:   detalle de color (peces, coral) = desvío estándar del tono en la imagen
Un tramo "útil" es >= 1,2 s seguido con nitidez decente, poco sacudón y no tapado (agua turbia o cuadro negro).
Imprime por clip: % bajo el agua y una tira de estabilidad por segundo ('.' estable, '~' se mueve, '#' sacudido);
la elección final se hace mirando la hoja (peces, coral, ellos nadando) con esa tira al lado. Guarda todo en $WS/uw_scan.json y una
hoja de fotogramas cada 1 s por clip en $WS/uwsheet/<clip>.jpg para mirar con Read.

uso: VLOG_WS=... python3 uw_scan.py <videos .mp4>"""
import os, sys, json, subprocess
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vlog import is_hdr, TONEMAP

FPS, W, H = 4, 160, 90
WS = os.environ.get('VLOG_WS', '.')

def frames(src):
    tm = TONEMAP if is_hdr(src) else 'format=yuv420p'
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', src, '-vf', f'fps={FPS},{tm},scale={W}:{H},format=rgb24',
                          '-f', 'rawvideo', '-'], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3).astype(np.float32) / 255

def lap_var(g):
    l = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    return float(l.var())

def sheet(src):
    """Hoja con 1 cuadro por segundo y el segundo escrito; los verticales van en tiras verticales (sin aplastar)."""
    os.makedirs(f'{WS}/uwsheet', exist_ok=True)
    name = os.path.splitext(os.path.basename(src))[0]
    w, h = [int(x) for x in subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
            'stream=width,height', '-of', 'csv=p=0', src], capture_output=True, text=True).stdout.split(',')[:2]]
    rot = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                          'stream_side_data=rotation', '-of', 'csv=p=0', src], capture_output=True, text=True).stdout
    vert = (h > w) != any(r in rot for r in ('90', '-90', '270'))
    dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', src],
                               capture_output=True, text=True).stdout)
    tw, th, cols = (135, 240, 14) if vert else (240, 135, 8)
    rows = max(1, (int(dur) + cols) // cols)
    vf = (f'fps=1,{TONEMAP if is_hdr(src) else "format=yuv420p"},scale={tw}:{th},'
          f"drawtext=text='%{{eif\\:t\\:d}}':x=4:y=4:fontsize=22:fontcolor=yellow:box=1:boxcolor=black@0.5,"
          f'tile={cols}x{rows}')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-vf', vf, '-frames:v', '1', '-q:v', '4',
                    f'{WS}/uwsheet/{name}.jpg'])

def scan(src):
    fr = frames(src)
    if len(fr) == 0: return None
    n = len(fr)
    m = fr.reshape(n, -1, 3).mean(1)
    uw = (m[:, 0] < 0.6 * (m[:, 1] + m[:, 2]) / 2) & (m.mean(1) > 0.06)
    gray = fr.mean(3)
    sharp = np.array([lap_var(g) for g in gray])
    shake = np.r_[0, np.abs(np.diff(gray, axis=0)).mean((1, 2))]
    mx = fr.max(3); mn = fr.min(3); sat = (mx - mn) / (mx + 1e-3)
    det = sat.reshape(n, -1).std(1)
    bright = m.mean(1)
    # puntaje por cuadro (relativo al clip)
    s = sharp / (np.percentile(sharp, 90) + 1e-6)
    score = np.clip(s, 0, 1.3) * 0.55 + np.clip(det / (np.percentile(det, 90) + 1e-6), 0, 1.3) * 0.25 \
        - np.clip(shake / 0.06, 0, 2) * 0.35 + 0.2 * (bright > 0.12)
    ok = (s > 0.45) & (shake < 0.07) & (bright > 0.08)
    # tramos
    segs = []; i = 0
    while i < n:
        if ok[i]:
            j = i
            while j + 1 < n and (ok[j + 1] or (j + 2 < n and ok[j + 2])): j += 1
            if (j - i + 1) / FPS >= 1.2:
                segs.append([round(i / FPS, 2), round((j + 1) / FPS, 2), round(float(score[i:j + 1].mean()), 3)])
            i = j + 1
        else:
            i += 1
    segs.sort(key=lambda x: -x[2])
    sheet(src)
    # estabilidad por segundo (para leer junto a la hoja): '.' estable, '~' se mueve, '#' sacudido/salpicado
    per = [shake[k * FPS:(k + 1) * FPS].mean() for k in range(int(np.ceil(n / FPS)))]
    stab = ''.join('.' if x < 0.035 else '~' if x < 0.07 else '#' for x in per)
    return dict(dur=round(n / FPS, 2), uw=round(float(uw.mean()), 2), segs=segs[:8], stab=stab,
                sharp=[round(float(x), 4) for x in sharp[::2]], shake=[round(float(x), 4) for x in shake[::2]])

if __name__ == '__main__':
    if sys.argv[1] == '--sheets':                       # solo rehacer las hojas
        for v in sys.argv[2:]: sheet(v)
        sys.exit()
    out_p = f'{WS}/uw_scan.json'
    try: res = json.load(open(out_p))
    except Exception: res = {}
    for v in sys.argv[1:]:
        k = os.path.splitext(os.path.basename(v))[0]
        if k in res: continue
        r = scan(v)
        if r is None: continue
        res[k] = r; json.dump(res, open(out_p, 'w'))
        print(f"{k}  {r['dur']:6.1f}s  bajo agua {r['uw']:.0%}  estabilidad/seg {r['stab']}", flush=True)
