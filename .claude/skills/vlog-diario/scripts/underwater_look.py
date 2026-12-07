#!/usr/bin/env python3
"""Corrección de color para tomas bajo el agua (pedido del usuario, con su receta de Lightroom como referencia:
balance de blancos cálido ~10.500 K y matiz magenta para devolver el rojo que se come el agua, exposición -0,4,
contraste +20, iluminaciones -40, sombras +40, blancos +20, negros -20, neblina +70 (quitar el velo), verde menos
saturado y más luminoso, azul más saturado y más luminoso: "menos verde y más azul, el agua vuelve a ser mar").

Como el agua cambia de toma a toma, el balance se calcula para CADA clip: mide el color medio de los tonos medios en el
tramo usado y lo lleva casi a neutro (con un toque cálido y magenta), y el "quitar neblina" estira cada canal desde su
propio piso. Devuelve una cadena de filtros de ffmpeg para pasar como `look=` en un broll/talk de casey.py (con
grade=False, porque reemplaza al grade común).

uso en un plan:   from underwater_look import look
                  b('0942_CRhhHz', 20, 25.3, grade=False, look=look('0942_CRhhHz', 20, 25.3))
uso suelto:       VLOG_WS=... python3 underwater_look.py <clave> <desde> <hasta>   (imprime el filtro)"""
import os, sys, json, subprocess, hashlib
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vlog import f, is_hdr, TONEMAP

VERSION = 'v4'                                            # cambiarla si cambia la fórmula (invalida el caché)
CACHE = os.path.join(os.environ.get('VLOG_WS', '.'), 'underwater_looks.json')

def _frames(src, a, b, n=6):
    tm = TONEMAP if is_hdr(src) else 'format=yuv420p'
    out = []
    for t in np.linspace(a + 0.2, max(a + 0.3, b - 0.2), n):
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f'{t:.2f}', '-i', src, '-frames:v', '1', '-vf',
                              f'{tm},scale=192:108,format=rgb24', '-f', 'rawvideo', '-'], capture_output=True).stdout
        if raw: out.append(np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.float32) / 255)
    return np.concatenate(out)

def compute(src, a, b):
    px = _frames(src, a, b)
    lum = px.mean(1)
    mid = px[(lum > np.percentile(lum, 20)) & (lum < np.percentile(lum, 92))]
    m = mid.mean(0)                                       # color medio de los tonos medios (R, G, B)
    # balance de blancos "10.500 K + matiz magenta": el verde baja hasta un poco por debajo del azul (agua de mar) y
    # el rojo sube hacia el promedio (lo que el agua se comió); limitado para no inventar colores
    g_gain = np.clip((m[2] * 0.93) / max(m[1], 1e-3), 0.72, 1.0)
    r_gain = np.clip((0.55 * (m[1] * g_gain + m[2]) / 2) / max(m[0], 1e-3), 1.0, 1.3)
    gain = np.array([r_gain, g_gain, 1.0])
    corr = np.clip(px * gain, 0, 1)
    lo = np.percentile(corr, 1.0, axis=0)                 # piso de cada canal = el "velo" del agua
    hi = np.percentile(corr, 99.5, axis=0)
    # neblina: sacar sólo la mitad del velo; sacarlo entero (piso de cada canal a 0) satura muchísimo (v1 quedó
    # "fluorescente" según el usuario). El blanco sigue siendo por canal: es el que deja neutro el balance (un
    # blanco común lo dejó salmón/rosado)
    lo = np.clip(lo * 0.5, 0, 0.25)
    hi = np.clip(np.maximum(hi, lo + 0.3), 0.45, 1.0)
    mix = (f'colorchannelmixer=rr={gain[0]:.3f}:rg={0.08 * (gain[0] - 1):.3f}:gg={gain[1]:.3f}'
           f':gb={0.06 * (1 - gain[1]):.3f}:bb={gain[2]:.3f}')
    lev = (f'colorlevels=rimin={lo[0]:.3f}:gimin={lo[1]:.3f}:bimin={lo[2]:.3f}'
           f':rimax={hi[0]:.3f}:gimax={hi[1]:.3f}:bimax={hi[2]:.3f}')
    # exposición -0,4 / contraste +20 / iluminaciones -40 / sombras +40 / blancos +20 / negros -20
    cur = "curves=master='0/0 0.05/0.03 0.22/0.25 0.50/0.47 0.78/0.72 0.93/0.92 1/1'"
    # quitar neblina: contraste local de radio grande
    haze = 'unsharp=lx=13:ly=13:la=0.35:cx=5:cy=5:ca=0.0'
    # mezcla de color: verde y cian MENOS saturados (el turquesa es lo que se ve fluorescente), azul apenas más,
    # corrimiento de cian hacia azul; saturación general por debajo de 1 para que se vea natural
    hsl = ('huesaturation=colors=y:saturation=-0.40:intensity=0.0,'      # el coral amarillo-verde "neón"
           'huesaturation=colors=g:saturation=-0.45:intensity=0.04,'
           'huesaturation=colors=c:hue=8:saturation=-0.20:intensity=0.03,'
           'huesaturation=colors=b:saturation=0.05:intensity=0.05')
    return ','.join([mix, lev, cur, haze, hsl, 'eq=saturation=0.82'])

def look(key, a, b):
    src = f(key); k = f'{VERSION}|{os.path.basename(src)}|{a:.2f}|{b:.2f}'
    try: c = json.load(open(CACHE))
    except Exception: c = {}
    if k not in c:
        c[k] = compute(src, a, b); json.dump(c, open(CACHE, 'w'), indent=1)
    return c[k]

if __name__ == '__main__':
    print(look(sys.argv[1], float(sys.argv[2]), float(sys.argv[3])))
