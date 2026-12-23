# -*- coding: utf-8 -*-
"""วาดไอคอนโปรแกรมเป็น assets/icon.ico"""
import os

from PIL import Image, ImageDraw


def make(path="assets/icon.ico"):
    size, blue = 1024, "#1769c2"
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((40, 40, 984, 984), 210, fill=blue)
    d.rounded_rectangle((150, 560, 874, 850), 70, fill="#ffffff")
    for y in (610, 700):
        for c in range(6):
            d.rounded_rectangle((205 + c * 106, y, 277 + c * 106, y + 58), 14, fill=blue)
    d.rounded_rectangle((330, 788, 694, 818), 14, fill=blue)
    d.polygon([(400, 150), (400, 500), (486, 424), (548, 560), (616, 528), (556, 398), (668, 388)],
              fill="#ffffff", outline="#0b4386", width=18)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.resize((256, 256), Image.LANCZOS).save(path, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])


if __name__ == "__main__":
    make()
