#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Makes the pictures of the skins smaller without a loss. Needs Pillow and pyoxipng (pip install pyoxipng).

Run it at the end, after make_shapes.py, make_badges.py and new_skins.py. There
is only one size of each skin, for 1920x1080: enigma2 makes the others, see
make_shapes.py.
"""

from os import listdir, walk
from os.path import dirname, join

from PIL import Image

try:
	from oxipng import StripChunks, optimize
except ImportError:
	optimize = None

SKINS = join(dirname(dirname(__file__)), "src", "DreamPlex", "skins")


class SkinMaker:
	def squeeze(self, folder):
		"""A picture with a palette keeps it: as gray or RGBA the file can be
		smaller, but enigma2 needs four times the memory for it."""
		for path, x, names in walk(folder):
			for name in (x for x in names if x.endswith(".png")):
				source = join(path, name)
				keepsMode = Image.open(source).mode in ("P", "RGB")  # the ground of Glass is RGB on purpose
				optimize(source, level=4, strip=StripChunks.safe(), grayscale_reduction=False, color_type_reduction=not keepsMode)


if __name__ == "__main__":
	maker = SkinMaker()
	if optimize is not None:
		for name in listdir(SKINS):
			maker.squeeze(join(SKINS, name))
