#!/usr/bin/env python3
"""Crops the girl page's pictures from PSP screenshots: shots.py SHOT_DIR"""
import os, sys
from PIL import Image, ImageFilter
src = sys.argv[1]
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'site')
def cut(shot, box, size, name, sharpen=0):
    im = Image.open(os.path.join(src, shot)).convert('RGB').crop(box).resize(size, Image.LANCZOS)
    if sharpen:
        im = im.filter(ImageFilter.UnsharpMask(1.5, sharpen, 1))
    im.save(os.path.join(out, name), quality=88, optimize=True)
cut('20261226093748.png', (147, 14, 331, 272), (135, 189), 'her.jpg', 60)
cut('20261226093748.png', (204, 22, 276, 90), (216, 204), 'eyes.jpg', 80)
# the box starts right of the green marker in the screenshot's top left corner
cut('20261226093641.png', (20, 4, 440, 272), (300, 191), 'her_tv.jpg')
