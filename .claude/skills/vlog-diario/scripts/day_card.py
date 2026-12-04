#!/usr/bin/env python3
"""Full-screen divider between two days of the same video (1920x1080, 30 fps), same palette as map_route.py.
usage: /opt/vlog-venv/bin/python -I day_card.py OUT.mp4 SECONDS 'DÍA 14' 'Tour de 4 islas · 29/11'
In a plan: broll('card', 0, SECONDS, src=OUT, grade=False, push=0, clean=False, max_beats=None, music='up')."""
import subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1080, 30
OUT, SEC, BIG, SMALL = sys.argv[1], float(sys.argv[2]), sys.argv[3], sys.argv[4]
N = int(round(SEC * FPS))
FB = ImageFont.truetype('/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf', 230)
FM = ImageFont.truetype('/usr/share/fonts/opentype/inter/InterDisplay-Medium.otf', 64)
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
top, bot = np.array([22, 92, 128], np.float32), np.array([10, 48, 74], np.float32)
bg = top * (1 - yy[..., None] / H) + bot * (yy[..., None] / H)
bg *= (1 - 0.30 * (((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)[..., None] / 2)
BG = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8)).convert('RGBA')

def ease(x):
    x = min(1.0, max(0.0, x)); return 1 - (1 - x) ** 3

ff = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS),
                       '-i', '-', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-shortest', '-c:v', 'libx264',
                       '-preset', 'medium', '-crf', '16', '-pix_fmt', 'yuv420p', '-c:a', 'aac', OUT],   # con audio mudo: el motor lo espera
                      stdin=subprocess.PIPE)
for n in range(N):
    t = n / FPS
    a_in = ease(t / 0.6); a_out = 1 - ease((t - (SEC - 0.45)) / 0.45)
    im = BG.copy(); ov = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    wb = d.textlength(BIG, font=FB); ws = d.textlength(SMALL, font=FM)
    yb = H / 2 - 190 + 60 * (1 - a_in)
    al = int(255 * a_in * a_out)
    d.text(((W - wb) / 2 + 6, yb + 10), BIG, font=FB, fill=(0, 0, 0, int(al * .35)))
    d.text(((W - wb) / 2, yb), BIG, font=FB, fill=(255, 255, 255, al))
    lw = (wb * 0.9) * ease((t - 0.25) / 0.6)
    d.rounded_rectangle([W / 2 - lw / 2, H / 2 + 75, W / 2 + lw / 2, H / 2 + 83], radius=4, fill=(255, 214, 64, al))
    a2 = int(255 * ease((t - 0.45) / 0.6) * a_out)
    d.text(((W - ws) / 2, H / 2 + 115), SMALL, font=FM, fill=(255, 255, 255, a2))
    im.alpha_composite(ov)
    ff.stdin.write(im.convert('RGB').tobytes())
ff.stdin.close(); ff.wait()
print('done', OUT)
