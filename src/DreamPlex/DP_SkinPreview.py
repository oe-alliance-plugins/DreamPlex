"""
DreamPlex Plugin by DonDavici, 2012
and jbleyel 2021

Original -> https://github.com/oe-alliance/DreamPlex
Fork -> https://github.com/oe-alliance/DreamPlex

DreamPlex Plugin is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 2 of the License, or
(at your option) any later version.

DreamPlex Plugin is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
"""
from os import remove
from os.path import basename, dirname, exists, join
from re import compile as reCompile, sub
from time import monotonic
from xml.etree import ElementTree

from enigma import addFont, ePoint, eSize, eTimer, gFont, loadSVG

from skin import parseColor

from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from Components.Sources.StaticText import StaticText
from Screens.Screen import Screen
from Tools.LoadPixmap import LoadPixmap

from . import _
from .DP_Environment import environment
from .DP_KeyStrip import ShowsKeys
from .DP_SkinLook import skinLook
from .DPH_Common import getMilliseconds, printl2 as printl


class SkinSketch:
	"""
	The view with the list of the titles as a skin has it, much simplified:
	areas, colours, font and the places of the most important elements, read
	from its files. The skin that is in use is not touched, and no picture of
	the full size is loaded.

	For skinners: a picture behind the whole view is only shown here with a
	small one beside it in the same folder, preview.jpg with 640x360.
	"""

	SMALL_PICTURE = "preview.jpg"
	ROWS = ("Metropolis", "Nosferatu", "The General", "The Kid", "Safety Last!", "Faust", "Sherlock Jr.", "The Gold Rush")
	SEE_THROUGH = 0xC0  # from here on it is the TV that is seen
	PICTURE = reCompile(r'<svg\b([^>]*)>(.*)</svg>')
	VIEW_BOX = reCompile(r'viewBox="([^"]+)"')
	NUMBER = r"\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)"

	def __init__(self, name):
		"""Whatever is wrong with the files is raised."""
		skinFile, paramsFile = environment.getSkinFiles(name)
		root = ElementTree.parse(skinFile).getroot()
		self.fonts = {x.get("name"): x.get("path") for x in ElementTree.parse(paramsFile).getroot().iter("font")}
		self.colors = {x.get("name"): x.get("value") for x in root.iter("color")}
		screen = next((x for x in root.iter("screen") if x.get("name") == "DPS_ViewList"), None)
		if screen is None:
			raise ValueError("no DPS_ViewList")
		self.width, self.height = [int(x) for x in screen.get("size").split(",")]
		self.picture = None
		self.shapes = []
		self.texts = []  # box, text, name and size of the font, colour, is it in the middle
		self.read(screen)

	def read(self, screen):
		elements = sorted((x for x in screen if self.getBox(x)), key=lambda x: int(x.get("zPosition") or 0))
		names = {x.get("name") or x.get("source"): x for x in elements if x.tag == "widget"}
		if "backdrop" in names:
			names.pop("miniTv", None)  # both have the same place, and only one of them is seen
		self.addGround(screen, elements)
		for element in elements:
			name = element.get("name") or element.get("source")
			if element.tag == "eLabel" and not element.get("text"):
				self.addArea(self.getBox(element), element.get("backgroundColor"))
			elif element.tag == "ePixmap":
				self.addDrawing(element.get("pixmap"), self.getBox(element))
			elif names.get(name) is element:
				self.addWidget(name, element)

	def getBox(self, element):
		try:
			box = [int(y) for x in ("position", "size") for y in element.get(x, "").split(",")]
		except ValueError:  # "center" or a panel
			box = []
		return box if len(box) == 4 else None

	def getColor(self, name, default="#00ffffff"):
		"""@return: #aarrggbb"""
		color = self.colors.get(name, name) or default
		digits = color[1:] if color.startswith("#") else ""
		return f"#{digits:0>8}" if len(digits) in (6, 8) else default

	def addGround(self, screen, elements):
		for element in elements:
			small = join(dirname(element.get("pixmap", "")), self.SMALL_PICTURE)
			if element.tag == "ePixmap" and self.getBox(element) == [0, 0, self.width, self.height] and exists(small):
				self.picture = small
				break
		else:
			color = self.getColor(screen.get("backgroundColor"))
			if int(color[1:3], 16) < self.SEE_THROUGH:
				self.addArea((0, 0, self.width, self.height), f"#00{color[3:]}")
			else:
				self.addScene((0, 0, self.width, self.height), "#3f5568", "#1c2731")

	def addArea(self, box, color):
		color = self.getColor(color, "#ff000000")
		opacity = 1 - int(color[1:3], 16) / 255
		if opacity > 0:
			self.shapes.append(f'<rect x="{box[0]}" y="{box[1]}" width="{box[2]}" height="{box[3]}" fill="#{color[3:]}" fill-opacity="{opacity:.2f}"/>')

	def addScene(self, box, above, below):
		"""Where a picture or the TV will be: a gradient."""
		left, top, width, height = box
		name = f"scene{len(self.shapes)}"
		self.shapes.append(f'<defs><linearGradient id="{name}" gradientUnits="userSpaceOnUse" x1="{left}" y1="{top}" x2="{left}" y2="{top + height}"><stop offset="0" stop-color="{above}"/><stop offset="1" stop-color="{below}"/></linearGradient></defs><rect x="{left}" y="{top}" width="{width}" height="{height}" fill="url(#{name})"/>')

	def addDrawing(self, path, box):
		"""An SVG of the skin. The other pictures are left out."""
		if path and path.endswith(".svg"):
			with open(path, encoding="utf-8") as handle:
				found = self.PICTURE.search(sub(r"\s+", " ", handle.read()))
			view = [float(x) for x in self.VIEW_BOX.search(found[1])[1].split()] if found else []
			if len(view) == 4 and view[2] > 0 and view[3] > 0:
				number = len(self.shapes)
				content = sub(r'\bid="', f'id="p{number}', found[2]).replace("url(#", f"url(#p{number}")
				self.shapes.append(f'<g transform="translate({box[0]} {box[1]}) scale({box[2] / view[2]:.4f} {box[3] / view[3]:.4f}) translate({-view[0]} {-view[1]})">{content}</g>')

	def addWidget(self, name, element):
		box = self.getBox(element)
		if name == "listview":
			self.addRows(element, box)
		elif name in ("backdrop", "miniTv"):
			self.addScene(box, "#5b7f9c", "#24323f")
			if box[2] < self.width:
				self.addText((box[0], box[1] + box[3] // 2 - 40, box[2], 80), "TV", element.get("font"), 60, "#00ffffff", True)
		elif name == "poster":
			self.addScene(box, "#b4763f", "#4a2d1b")
		elif name in ("title", "shortDescription"):
			family, x, size = element.get("font", ";30").partition(";")
			text = self.ROWS[0] if name == "title" else _("The list of your titles looks like this.")
			self.addText(box, text, family, int(size), self.getColor(element.get("foregroundColor")))

	def addText(self, box, text, family, size, color, isCentred=False):
		self.texts.append((box, text, family or next(iter(self.fonts), "Regular"), size, color, isCentred))

	def addRows(self, element, box):
		template = "".join(element.itertext())
		place = self.search(rf"pos\s*={self.NUMBER}\s*,\s*size\s*={self.NUMBER}", template, (0, 0, box[2], 40))
		height = self.search(r'"itemHeight"\s*:\s*(\d+)', template, (40,))[0]
		family = reCompile(r'gFont\("([^"]+)"').search(template)
		size = self.search(r'gFont\("[^"]+"\s*,\s*(\d+)', template, (27,))[0]
		self.addDrawing(element.get("selectionPixmap"), (box[0], box[1], box[2], height))
		for index in range(min(len(self.ROWS), box[3] // max(1, height))):
			color = self.getColor(element.get("foregroundColor" if index else "foregroundColorSelected"))
			self.addText((box[0] + place[0], box[1] + place[1] + index * height, place[2], place[3]), self.ROWS[index], family[1] if family else None, size, color)

	def search(self, pattern, text, default):
		found = reCompile(pattern).search(text)
		return [int(x) for x in found.groups()] if found else default

	def getSvg(self, width, height):
		return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {self.width} {self.height}">{"".join(self.shapes)}</svg>'


class DPS_SkinPreview(ShowsKeys, Screen):
	"""
	The skins to choose from, with a sketch of the selected one. Closes with
	the name of the skin, or with None.

	For skinners: "menu" (MenuList), "picture" and "shapes" (Pixmap, same place,
	16:9, alphatest="blend"), "text0" to "text11" (Label, in front of them, are
	moved to their places), "problem" (Label), "hint" (Label) and the sources
	"key_red" and "key_green".
	"""

	TEXTS = 12
	WIDEST = 960  # pixels: drawing takes longer the larger it is, enigma2 enlarges the rest
	DELAY = 120  # ms: with the key held down only the last one is drawn
	FILE = "/tmp/dreamplex-preview.svg"
	fonts = {}  # file and the name it has for enigma2, which keeps them until it ends

	def __init__(self, session, choices, current):
		"""@param choices: name and shown name of each skin"""
		self.skin = self.buildSkin()
		Screen.__init__(self, session)
		self.initKeys()
		self.names = [x[0] for x in choices]
		self.current = current
		self.sketches = {}
		self["menu"] = MenuList([x[1] for x in choices])
		self["picture"] = Pixmap()
		self["shapes"] = Pixmap()
		for index in range(self.TEXTS):
			self[f"text{index}"] = Label("")
		self["problem"] = Label("")
		self["hint"] = Label(_("The new skin is used when the plugin is opened the next time."))
		self["key_red"] = StaticText(_("Cancel"))
		self["key_green"] = StaticText("OK")
		self["actions"] = ActionMap(["OkCancelActions", "ColorActions"], {
			"ok": self.choose,
			"green": self.choose,
			"cancel": self.keyCancel,
			"red": self.keyCancel
		}, -1)
		self.setTitle(_("Choose the skin"))
		self.timer = eTimer()
		self.timer.callback.append(self.showSketch)
		self.onLayoutFinish.append(self.start)
		self.onClose.append(self.timer.stop)

	def buildSkin(self):
		skinLook.read()
		texts = "\n\t\t".join(f'<widget name="text{x}" position="600,110" size="20,20" font="{skinLook.font};12" transparent="1" zPosition="4" />' for x in range(self.TEXTS))
		return skinLook.build("DPS_SkinPreview", f"""<widget name="menu" position="30,70" size="540,595" font="{skinLook.font};24" itemHeight="35" foregroundColor="{skinLook.grey}" backgroundColor="{skinLook.background}" transparent="1" foregroundColorSelected="#00ffffff" backgroundColorSelected="{skinLook.selected}" scrollbarMode="showOnDemand" />
		<eLabel position="598,108" size="644,364" backgroundColor="{skinLook.grey}" zPosition="1" />
		<eLabel position="600,110" size="640,360" backgroundColor="#00000000" zPosition="2" />
		<widget name="picture" position="600,110" size="640,360" alphatest="blend" scale="1" zPosition="3" />
		<widget name="shapes" position="600,110" size="640,360" alphatest="blend" scale="1" zPosition="3" />
		{texts}
		<widget name="problem" position="620,130" size="600,320" font="{skinLook.font};20" foregroundColor="#00ffffff" backgroundColor="#00000000" transparent="1" halign="center" valign="center" zPosition="5" />
		<widget name="hint" position="600,490" size="640,70" font="{skinLook.font};20" foregroundColor="{skinLook.grey}" backgroundColor="{skinLook.background}" transparent="1" />""", ("red", "green"))

	def start(self):
		if self.current in self.names:
			self["menu"].moveToIndex(self.names.index(self.current))
		self["menu"].onSelectionChanged.append(lambda: self.timer.start(self.DELAY, True))
		self.showSketch()

	def getName(self):
		index = self["menu"].getSelectedIndex()
		return self.names[index] if 0 <= index < len(self.names) else None

	def getSketch(self, name):
		"""@return: the sketch, and what is wrong with the skin"""
		if name not in self.sketches:
			problem = environment.checkSkin(name)
			sketch = None
			if problem is None:
				try:
					sketch = SkinSketch(name)
				except (AttributeError, ElementTree.ParseError, OSError, TypeError, ValueError) as error:  # foreign skins
					problem = str(error)
					printl(f"no preview of {name}: {error}", self, "W")
			self.sketches[name] = sketch, problem
		return self.sketches[name]

	def showSketch(self):
		begin = monotonic()
		name = self.getName()
		if name is not None:
			sketch, problem = self.getSketch(name)
			self["problem"].setText("" if sketch else _("No preview") + f"\n\n{problem}")
			size = self["shapes"].instance.size()
			width = min(size.width(), self.WIDEST)
			self["picture"].instance.setPixmap(LoadPixmap(sketch.picture, cached=False) if sketch and sketch.picture else None)
			self["shapes"].instance.setPixmap(self.draw(sketch, width, width * size.height() // size.width()) if sketch else None)
			self.showTexts(sketch, size.width())
			printl(f"preview of {name} after {getMilliseconds(begin)}", self, "D")

	def draw(self, sketch, width, height):
		picture = None
		try:
			with open(self.FILE, "w", encoding="utf-8") as handle:
				handle.write(sketch.getSvg(width, height))
			picture = loadSVG(self.FILE, 0)  # 0: not from the memory of enigma2, see DP_Shade.py
			remove(self.FILE)
		except OSError as error:
			printl(f"no shapes: {error}", self, "W")
		return picture

	def showTexts(self, sketch, width):
		texts = sketch.texts if sketch else []
		corner = self["shapes"].instance.position()
		for index in range(self.TEXTS):
			label = self[f"text{index}"]
			if index < len(texts):
				(left, top, wide, high), text, family, size, color, isCentred = texts[index]
				factor = width / sketch.width
				label.instance.setFont(gFont(self.getFont(sketch, family), max(1, round(size * factor))))
				label.instance.setForegroundColor(parseColor(color))
				label.instance.setHAlign(label.instance.alignCenter if isCentred else label.instance.alignLeft)
				label.instance.setVAlign(label.instance.alignTop if high > 3 * size else label.instance.alignCenter)
				label.instance.move(ePoint(corner.x() + round(left * factor), corner.y() + round(top * factor)))
				label.instance.resize(eSize(round(wide * factor), round(high * factor)))
				label.setText(text)
			else:
				label.setText("")

	def getFont(self, sketch, family):
		"""The fonts of a skin get names of their own here, those of the skin in use stay as they are."""
		path = sketch.fonts.get(family)
		if path and path not in self.fonts:
			self.fonts[path] = f"DreamPlexPreview{len(self.fonts)}{basename(path)}"
			addFont(path, self.fonts[path], 100, False)
		return self.fonts.get(path, "Regular")

	def choose(self):
		self.close(self.getName())

	def keyCancel(self):
		self.close(None)
