#!/usr/bin/env python3
"""Makes the FHD versions of the skins Carousel, Glass, Plexi, Blockbuster, BlackDon, BlueLine, Elegance and Modern from the default one.

Carousel: the two menus of the skin in the pull request of discovery81 (GPL),
	a list on the left and a banner with suggestions; the rest is the default.
Glass: clear panels above the picture of the TV or of the title, the list on
	the left and large posters. All pictures are drawn here.
Plexi: after the skin of DonDavici for DreamPlex 1 (2014, HD), with its white
	symbols: a dark area over the picture, light letters, solid blue bars.
Blockbuster: after the skin of IamWar (R8.5, 2015, HD): wallpaper, the list in
	a column, the picture of the title in a window. The pictures are drawn here,
	the ones of the original were from films.
BlackDon: after the skin of DonDavici (2013, HD): black and orange, film strip,
	the picture of the title in a frame. The pictures are drawn here as well.
BlueLine: the layout of Slyk Q by KiddaC (2019) with its faint backdrop, and the
	blue ground with the yellow bar of skyNEW by Chabs. All pictures are drawn here.
Elegance: after the skin of Typhoon (2018, HD): black with light blue, thin
	lines, thin bars for the keys. All pictures are drawn here.
Modern: the look of the player skins "modern" and "modern_small" of E2iPlayer:
	dark panels with round corners, blue, symbols of lines.
Stream: like the apps for televisions: a floating column with a white bar for
	what is selected, the picture in the upper right corner fades into the ground.

Run it after a change of default_FHD, and make_skins.py after it.
"""
from math import atan2, cos, pi, sin
from os import makedirs
from os.path import dirname, isfile, join
from re import DOTALL, compile as reCompile, sub

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from make_shapes import drawBar, fillBar, fit, gradient, toHex, write as writePicture

SKINS = join(dirname(dirname(__file__)), "src", "DreamPlex", "skins")
BOX = "/usr/lib/enigma2/python/Plugins/Extensions/DreamPlex/skins"
DEFAULT = f"{BOX}/default_FHD"
FLAGS = 'title=" " flags="wfNoBorder"'


def read(name, part):
	with open(join(SKINS, name, part), encoding="utf-8") as handle:
		return handle.read()


def write(name, part, content):
	makedirs(join(SKINS, name), exist_ok=True)
	with open(join(SKINS, name, part), "w", encoding="utf-8", newline="\n") as handle:
		handle.write(content)


def replaceScreen(skin, name, body, color="transparent"):
	screen = f'<screen name="{name}" position="0,0" size="1920,1080" {FLAGS} backgroundColor="{color}">\n{body}\n  </screen>'
	pattern = reCompile(rf'<screen name="{name}".*?</screen>', DOTALL)
	assert len(pattern.findall(skin)) == 1, name
	return pattern.sub(lambda x: screen, skin)


def element(name, box, more, kind="name"):
	x, y, width, height = box
	return f'    <widget {kind}="{name}" position="{x},{y}" size="{width},{height}" {more} />'


def label(name, box, size, color="foreground", more="", layer=5):
	return element(name, box, f'zPosition="{layer}" font="OpenSans; {size}" foregroundColor="{color}" backgroundColor="background" transparent="1" {more}'.rstrip())


def getFooter(first, step, box, size, color, right):
	"""
	The bottom line of a view: the coloured keys with their text in two lines at
	most, the pictures of the other keys up to right.
	"""
	top, height = box
	keys = []
	for index, name in enumerate(("red", "green", "yellow", "blue")):
		x = first + index * step
		keys += [element(f"btn_{name}", (x, top + (height - 40) // 2, 30, 40), 'zPosition="6" alphatest="blend"'), label(f"btn_{name}Text", (x + 34, top, step - 38, height), size, color, 'halign="left" valign="center"', 6)]
	left = first + 4 * step + 8
	return keys + [getKeyPictures((left, top + (height - 28) // 2, right - left, 28))]


def getKeyPictures(box=(1240, 1044, 650, 28)):
	return element("keys", box, 'zPosition="15" alphatest="blend"')


def area(box, color, layer=-1):
	x, y, width, height = box
	return f'    <eLabel position="{x},{y}" size="{width},{height}" zPosition="{layer}" backgroundColor="{color}" />'


def frame(box, color):
	"""Four lines: without live TV nothing covers what is inside."""
	x, y, width, height = box
	return [area(z, color, 0) for z in ((x, y, width, 2), (x, y + height - 2, width, 2), (x, y, 2, height), (x + width - 2, y, 2, height))]


def picture(path, box, more='alphatest="blend"', layer=1):
	x, y, width, height = box
	return f'    <ePixmap pixmap="{path}" position="{x},{y}" size="{width},{height}" zPosition="{layer}" {more} />'


def listbox(source, box, itemHeight, size, template, selection, more=""):
	x, y, width, height = box
	return f"""    <widget source="{source}" render="Listbox" position="{x},{y}" size="{width},{height}" zPosition="6" scrollbarMode="showNever" transparent="1" foregroundColor="grey" foregroundColorSelected="foreground" backgroundColor="background" selectionPixmap="{selection}" {more}>
      <convert type="TemplatedMultiContent">
        {{"template": [ {template} ], "fonts": [gFont("OpenSans", {size})], "itemHeight": {itemHeight}, "scrollbarMode": "showNever"}}
      </convert>
    </widget>"""


def menuPicture(path, kind, box):
	x, y, width, height = box
	return f"""    <widget source="menu" render="Pixmap" pixmap="{path}" zPosition="3" position="{x},{y}" size="{width},{height}" alphatest="blend">
      <convert type="MenuEntryCompare">{kind}</convert>
      <convert type="ConditionalShowHide" />
    </widget>"""


def clock(form, box, size, color="foreground", align="center"):
	x, y, width, height = box
	return f"""    <widget source="global.CurrentTime" render="Label" position="{x},{y}" size="{width},{height}" zPosition="4" font="OpenSans; {size}" halign="{align}" valign="center" foregroundColor="{color}" backgroundColor="background" transparent="1">
      <convert type="ClockToText">{form}</convert>
    </widget>"""


def row(width, height, x=22):
	return f"MultiContentEntryText(pos = ({x}, 0), size = ({width - x - 10}, {height}), flags = RT_HALIGN_LEFT | RT_VALIGN_CENTER, text = 0)"


def user(x, y):
	return [
		label("text_HomeUserLabel", (x, y, 200, 34), 24, "grey", 'valign="center"'),
		label("text_HomeUser", (x + 205, y, 230, 34), 24, "foreground", 'valign="center"'),
		element("btn_red", (x, y + 42, 30, 40), 'zPosition="5" alphatest="blend"'),
		label("btn_redText", (x + 40, y + 42, 190, 40), 24, "grey", 'valign="center"'),
		element("btn_green", (x + 230, y + 42, 30, 40), 'zPosition="5" alphatest="blend"'),
		label("btn_greenText", (x + 270, y + 42, 190, 40), 24, "grey", 'valign="center"'),
	]


ENTRIES_MAIN = (("dreamplex", "serverEntry"), ("menu_system", "settingsEntry"), ("menu_system", "systemEntry"), ("menu_tv", "LiveTv"), ("menu_info", "aboutEntry"))
ENTRIES_SERVER = (("menu_movies", "movieEntry"), ("menu_shows", "showEntry"), ("menu_music", "musicEntry"), ("menu_photos", "pictureEntry"), ("dreamplex", "mixedEntry"), ("dreamplex", "serverFilter"))


def getHero(x, y, width, frame):
	"""The banner of DP_Hero in a box of 330 lines."""
	left = x + 250
	return [
		element("heroFrame", (x - 6, y - 6, 232, 342), f'zPosition="1" backgroundColor="{frame}"'),
		element("heroPoster", (x, y, 220, 330), 'zPosition="2" alphatest="blend"'),
		element("heroKind", (left, y, 280, 34), f'zPosition="5" font="OpenSans; 20" halign="center" valign="center" foregroundColor="black" backgroundColor="{frame}"'),
		element("heroProgress", (x + width - 260, y + 13, 260, 8), 'zPosition="5" borderWidth="1" borderColor="grey" foregroundColor="foreground" backgroundColor="background"'),
		label("heroTitle", (left, y + 42, width - 250, 46), 32, "foreground", 'valign="center" noWrap="1"'),
		label("heroMeta", (left, y + 90, width - 250, 36), 23, "bernstein", 'valign="center" noWrap="1"'),
		label("heroSummary", (left, y + 132, width - 250, 150), 23, "grey"),
		element("heroKey", (left, y + 292, 260, 34), 'zPosition="5" font="OpenSans; 22" halign="center" valign="center" noWrap="1" foregroundColor="foreground" backgroundColor="#00224fcf"'),
	]


class Carousel:
	NAME = "Carousel_FHD"
	AMBER = "#00e69405"

	def make(self):
		images = f"{BOX}/{self.NAME}/images"
		skin = read("default_FHD", "skin.xml")
		pictures = (1450, 150, 350, 350)
		side = [picture(f"{DEFAULT}/images/background.png", (0, 0, 1920, 1080), layer=-2), area((0, 64, 500, 1016), "background20"), '    <panel name="clockpanel" />', '    <panel name="Title" />']
		selection = f"{images}/focus_list.svg"
		main = side + [
			listbox("menu", (20, 90, 460, 960), 80, 32, row(460, 80), selection, 'enableWrapAround="1"'),
			*frame((538, 116, 704, 398), self.AMBER),
			element("miniTv", (540, 118, 700, 394), 'zPosition="1" backgroundColor="background-pig"'),
			picture(f"{images}/hero_filler.png", (540, 586, 700, 460)),
			clock("Format:%A, %d. %B %Y", (560, 806, 660, 50), 28, "grey"),
			clock("Default", (560, 846, 660, 50), 32)]
		main += [menuPicture(f"{DEFAULT}/picons/{x}.png", y, pictures) for x, y in ENTRIES_MAIN]
		server = side + [
			listbox("menu", (20, 90, 460, 812), 58, 27, row(460, 58), f"{images}/focus_server.svg"),
			*frame((538, 126, 704, 398), self.AMBER),
			element("miniTv", (540, 128, 700, 394), 'zPosition="1" backgroundColor="background-pig"')]
		server += [menuPicture(f"{DEFAULT}/picons/{x}.png", y, pictures) for x, y in ENTRIES_SERVER] + getHero(540, 610, 1320, self.AMBER) + user(30, 960)
		skin = replaceScreen(replaceScreen(skin, "DPS_MainMenu", "\n".join(main + [getKeyPictures()])), "DPS_ServerMenu", "\n".join(server + [getKeyPictures()]))
		write(self.NAME, "skin.xml", skin)
		params = read("default_FHD", "params").replace('type="horizontal"', 'type="vertical"')
		for name, size in (("main_menu", (700, 394)), ("server_menu", (700, 394))):
			params = reCompile(rf'(<screen name="{name}" miniTv="True") height="\d+" width="\d+"').sub(rf'\1 height="{size[1]}" width="{size[0]}"', params)
		write(self.NAME, "params", params)
		folder = join(SKINS, self.NAME, "images")
		assert isfile(join(folder, "hero_filler.png")), "the picture from the pull request"
		drawBar(join(folder, "focus_list.svg"), (460, 80), (230, 148, 5), (33, 33, 33))
		drawBar(join(folder, "focus_server.svg"), (460, 58), (230, 148, 5), (33, 33, 33))


class Glass:
	NAME = "Glass_FHD"
	PANEL, LINE, ACCENT = "#40080c10", "#0050606a", "#0040c4d8"
	SELECTED = "#1d5866"
	BAR = (16, 24, 30)  # what is behind the bar of the selected row
	# poster, rows, backdrop of the two views
	LIST = (520, 780), 17, (1920, 1080)
	BACKDROP = (274, 412), 17, (1920, 1080)

	def __init__(self):
		self.images = f"{BOX}/{self.NAME}/images"

	def panel(self, box):
		"""A clear area with a fine line around it."""
		return [area(box, self.PANEL, -1)] + frame(box, self.LINE)

	def getClock(self):
		return self.panel((1560, 30, 330, 84)) + [clock("Default", (1570, 34, 140, 76), 46), area((1716, 46, 2, 52), self.ACCENT, 1), clock("Format:%A", (1726, 38, 156, 34), 22, "foreground", "left"), clock("Format:%d.%m.%Y", (1726, 70, 156, 34), 22, "grey", "left")]

	def getHead(self, height):
		title = '    <widget source="Title" render="Label" position="62,40" size="590,60" zPosition="4" font="OpenSans; 34" valign="center" noWrap="1" foregroundColor="bernstein" backgroundColor="background" transparent="1" />'
		return self.panel((40, 30, 640, height)) + [area((40, 30, 6, height), self.ACCENT, 1), title, area((62, 106, 596, 2), self.LINE, 1)]

	def getKeys(self):
		# the picture behind it can be white
		return [area((710, 1022, 1180, 54), self.PANEL, 1)] + getFooter(720, 166, (1023, 52), 18, "foreground", 1882)

	def getView(self, old, poster, info, text, step=34, head=0):
		"""
		@param old: screen of the default skin, its pictures for codec and so on are taken
		@param poster, info, text: the boxes of the poster, the rows with facts and the summary
		@param step: height of a row
		@param head: width of the title, if it is not the one of the facts
		"""
		icons = f"{DEFAULT}/icons"
		x, y, width = info
		head = head or width
		body = self.getHead(1020) + self.getClock()
		body.append(listbox("listview", (46, 120, 628, 850), 50, 28, "MultiContentEntryText(pos = (52, 0), size = (566, 50), flags = RT_HALIGN_LEFT | RT_VALIGN_CENTER, text = 0), MultiContentEntryPixmapAlphaTest(pos = (16, 13), size = (24, 24), png = 3)", f"{self.images}/focus_list.svg"))
		for name, left, wide, align in (("totalLabel", 62, 130, "left"), ("total", 196, 80, "left"), ("paginationLabel", 420, 130, "right"), ("pagination", 558, 100, "left")):
			body.append(label(name, (left, 992, wide, 40), 24, "bernstein" if name.endswith("Label") else "foreground", f'halign="{align}" valign="center"', 7))
		body.append(element("poster", poster, 'zPosition="50" alphatest="blend" transparent="1"'))
		body.append(element("threeD", (poster[0], poster[1], 54, 36), 'zPosition="51" font="OpenSans; 26" halign="center" valign="center" foregroundColor="#00ffffff" backgroundColor="#00c04000"'))
		body.append(element("casePic", (poster[0], 1176, 240, 292), 'zPosition="49" alphatest="blend"'))
		body.append(label("title", (x, y, head, 56), 38, "foreground", 'halign="left" valign="center" noWrap="1"'))
		body.append(label("tag", (x, y + 56, head - 160, 34), 23, "grey", 'halign="left" valign="center" noWrap="1"'))
		body.append(picture(f"{icons}/five_stars_dark.svg", (x + head - 141, y + 60, 141, 29), 'alphatest="blend" transparent="1"', 8))
		body.append(element("rating_stars", (x + head - 141, y + 60, 141, 29), f'zPosition="9" transparent="1" orientation="orHorizontal" pixmap="{icons}/five_stars_bright.svg"'))
		place = x
		for name, wide, high in (("resolution", 102, 38), ("sound", 80, 38), ("aspect", 64, 48), ("codec", 100, 48), ("rated", 64, 64)):
			pixmaps = reCompile(rf'<widget name="{name}"[^>]*pixmaps="([^"]*)"').search(old)[1]
			body.append(element(name, (place, y + 100 + (64 - high) // 2, wide, high), f'zPosition="49" transparent="1" alphatest="blend" pixmaps="{pixmaps}"'))
			place += wide + min(24, (width - 410) // 4)
		body.append(label("infoLabel", (720, y - 52, 200, 36), 22, "bernstein", 'valign="center"'))
		body.append(label("info", (925, y - 52, 420, 36), 22, "foreground", 'valign="center" noWrap="1"'))
		# those of a film and those of a show share the lines, one of them is hidden
		lines = (("year",), ("genre",), ("writer",), ("director", "grandparentTitle"), ("cast", "childCount"), ("leafCount",), ("subtitles", "viewedLeafCount"), ("audio", "unviewedLeafCount"), ("studio",), ("duration",))
		for index, names in enumerate(lines):
			top = y + 166 + index * step
			for name in names:
				if name == "grandparentTitle":
					body.append(label(name, (x, top, width, step), step * 2 // 3, "bernstein", 'halign="left" noWrap="1"'))
				else:
					body.append(label(f"{name}Label", (x, top, 140, step), step * 2 // 3, "bernstein", 'halign="left" noWrap="1"'))
					body.append(label(name, (x + 145, top, width - 145, 2 * step if name == "cast" else step), step * 2 // 3, "foreground", 'halign="left"'))
		body.append(label("shortDescription", text, 25, "foreground", 'halign="left"', 10))
		for index, name in enumerate(("videoCodec", "bitrate", "videoFrameRate", "audioChannels", "aspectRatio", "videoResolution", "audioCodec", "file")):
			top = text[1] + index * 34
			body.append(label(f"{name}Label", (text[0], top, 215, 34), 22, "bernstein", 'halign="left" noWrap="1"', 9))
			body.append(label(name, (text[0] + 220, top, text[2] - 220, max(34, text[1] + text[3] - top) if name == "file" else 34), 22, "foreground", 'halign="left"', 9))
		body += [f'    <widget name="{x}" position="0,0" size="1920,1080" zPosition="{y}" backgroundColor="{z}" />' for x, y, z in (("backdrop", -3, "background40"), ("stillPicture", -30, "background-pig"), ("miniTv", -4, "background-pig"))]
		body.append('    <widget name="number_key_popup" position="center,center" size="75,80" zPosition="51" font="OpenSans;70" foregroundColor="bernstein" transparent="1" />')
		body += [label(f"L{x}", (1770 + x * 22, 132, 22, 26), 18, "grey", 'halign="center"', 10) for x in (1, 2, 3)]
		return "\n".join(body + self.getKeys())

	def getPlayer(self):
		gauge = """    <widget source="playbackTime" render="Progress" position="280,962" size="1570,8" zPosition="4" foregroundColor="bernstein" backgroundColor="background40" transparent="1">
      <convert type="ServicePosition">Position</convert>
    </widget>
    <widget source="playbackTime" render="PositionGauge" position="280,958" size="1570,16" zPosition="5" transparent="1">
      <convert type="ServicePosition">Gauge</convert>
    </widget>"""
		times = "\n".join(f"""    <widget source="playbackTime" render="Label" position="{x},980" size="240,44" zPosition="4" font="OpenSans; 30" halign="{align}" valign="center" foregroundColor="foreground" backgroundColor="background" transparent="1">
      <convert type="ServicePosition">{kind}</convert>
    </widget>""" for x, align, kind in ((280, "left", "Position"), (945, "center", "Length"), (1610, "right", "Remaining")))
		title = '    <widget source="mediaTitle" render="Label" position="280,786" size="1180,50" zPosition="4" font="OpenSans; 36" valign="center" noWrap="1" foregroundColor="foreground" backgroundColor="background" transparent="1" />'
		body = self.panel((30, 770, 1860, 280)) + self.getClock() + [area((30, 770, 6, 280), self.ACCENT, 1), area((280, 965, 1570, 2), self.LINE, 3), title, gauge, times]
		body += [element("poster", (54, 776, 195, 268), 'zPosition="49" alphatest="blend" transparent="1"'), label("endingTime", (1470, 786, 380, 50), 28, "bernstein", 'halign="right" valign="center" noWrap="1"'), label("shortDescription", (280, 840, 1570, 114), 26, "grey")]
		body.append(element("bufferslider", (280, 1034, 500, 8), 'zPosition="10" transparent="1" foregroundColor="bernstein"'))
		return "\n".join(body)

	def getMenus(self):
		"""@return: the main menu and the one of a server"""
		selection = f"{self.images}/focus_list.svg"
		main = self.getHead(1020) + self.getClock() + [listbox("menu", (46, 120, 628, 900), 60, 32, row(628, 60), selection, 'enableWrapAround="1"')]
		server = self.getHead(1020) + self.getClock() + [listbox("menu", (46, 120, 628, 795), 53, 29, row(628, 53), selection)] + user(62, 948)
		server += [element("heroBack", (720, 690, 1170, 360), f'zPosition="0" backgroundColor="{self.PANEL}"')] + getHero(736, 706, 1134, self.ACCENT)
		return main, server

	def getViews(self, old):
		"""@return: DPS_ViewList with a large poster, and DPS_ViewBackdrop with all of the picture and the facts below it"""
		large = "\n".join(self.panel((710, 130, 1180, 890))) + "\n" + self.getView(old, (1350, 160, 520, 780), (735, 145, 590), (735, 665, 590, 345))
		return large, "\n".join(self.panel((710, 540, 1180, 480))) + "\n" + self.getView(old, (730, 574, 274, 412), (1024, 550, 440), (1484, 646, 390, 364), 30, 850)

	def make(self):
		skin = read("default_FHD", "skin.xml")
		old = reCompile(r'<screen name="DPS_ViewBackdrop".*?</screen>', DOTALL).search(skin)[0]
		# the list first: what enigma2 connects first is asked for the chosen entry
		main, server = (sorted(x, key=lambda x: 'render="Listbox"' not in x) + [getKeyPictures()] for x in self.getMenus())
		skin = replaceScreen(replaceScreen(skin, "DPS_MainMenu", "\n".join(main)), "DPS_ServerMenu", "\n".join(server))
		for name, body in zip(("DPS_ViewList", "DPS_ViewBackdrop"), self.getViews(old)):
			skin = replaceScreen(skin, name, body, "background-pig")
		for name in ("DPS_VideoPlayer", "DPS_MusicPlayer"):
			skin = replaceScreen(skin, name, self.getPlayer())
		for name in self.drawPictures():
			skin = skin.replace(f"{DEFAULT}/images/{name}", f"{self.images}/{name}")
		skin = skin.replace('name="bernstein" value="#00f0a30a"', f'name="bernstein" value="{self.ACCENT}"')
		write(self.NAME, "skin.xml", fit(self.finish(skin)))
		params = read("default_FHD", "params").replace('type="horizontal"', 'type="vertical"').replace("#e69405", self.ACCENT[0] + self.ACCENT[3:]).replace("#af6f01", self.SELECTED)
		params = reCompile(r'(<screen name="(?:main|server)_menu") miniTv="True" height="\d+" width="\d+"').sub(r'\1 miniTv="False"', params)
		params = self.makeViews(params)
		write(self.NAME, "params", self.finish(params))

	def finish(self, content):
		"""For what a skin has different everywhere."""
		return content

	def makeViews(self, params):
		"""Nothing moves in the views of this skin, so only what is shown and hidden is taken over."""
		both = {}
		for kind in ("movieView", "showView"):
			view = reCompile(rf'[ \t]*<{kind} name="Backdrop".*?</{kind}>\n', DOTALL).search(params)[0]
			view = reCompile(r'\s*<element name="[^"]*"(?: [xy]Coord="\d+")+\s*/>').sub("", reCompile(r' [xy]Coord="\d+"(?=[^>]*visible)|(?<=")(?: [xy]Coord="\d+")+(?=\s*/>)').sub("", view))
			view = reCompile(r'\s*<element name="[^"]*"\s*/>').sub("", view)
			both[kind] = view
			large = view.replace('name="Backdrop"', 'name="List"').replace('type="Backdrop"', 'type="List"').replace('screen="DPS_ViewBackdrop"', 'screen="DPS_ViewList"')
			params = reCompile(rf'[ \t]*<{kind} name="List".*?</{kind}>\n', DOTALL).sub(lambda x: self.setSizes(large, *self.LIST), params)
			params = reCompile(rf'[ \t]*<{kind} name="Backdrop".*?</{kind}>\n', DOTALL).sub(lambda x: self.setSizes(view, *self.BACKDROP), params)
		music = reCompile(r'<musicView name="List".*?</musicView>', DOTALL).search(params)[0]
		new = self.setSizes(reCompile(r' [xy]Coord="\d+"').sub("", music), *self.LIST)
		return params.replace(music, new)

	def setSizes(self, view, poster, rows, backdrop):
		view = reCompile(r'posterHeight="\d+" posterWidth="\d+"').sub(f'posterHeight="{poster[1]}" posterWidth="{poster[0]}"', view)
		for name in ("backdrop", "backdropVideo"):
			view = reCompile(rf'{name}Height="\d+" {name}Width="\d+"').sub(f'{name}Height="{backdrop[1]}" {name}Width="{backdrop[0]}"', view)
		view = reCompile(r'(<element name="backdrop"[^>]*) height="\d+" width="\d+"').sub(rf'\1 height="{backdrop[1]}" width="{backdrop[0]}"', view)
		return reCompile(r'itemsPerPage="\d+"').sub(f'itemsPerPage="{rows}"', view)

	def drawGround(self):
		dark = Image.new("RGB", (1, 1080))
		for y in range(1080):
			dark.putpixel((0, y), tuple(int(top + (end - top) * y / 1079) for top, end in zip((20, 30, 38), (6, 9, 12))))
		dark = dark.resize((1920, 1080))
		ImageDraw.Draw(dark).rectangle((0, 56, 1919, 57), fill=(80, 96, 106))
		return dark

	def drawBars(self, folder, accent):
		for name, size in (("focus_list", (628, 60)), ("focus_settings", (1840, 40))):
			drawBar(join(folder, f"{name}.svg"), size, accent, self.BAR)

	def drawSymbol(self, name, color):
		"""The symbol of the default skin in white, with a light in its colour behind it."""
		source = Image.open(join(SKINS, "default_FHD", "picons", f"{name}.png")).convert("RGB")
		red, green, blue = source.split()
		mask = Image.new("L", (480, 480), 0)
		shape = Image.eval(red, lambda x: 255 if x > 120 else max(0, (x - 60) * 4))
		mask.paste(shape.crop((14, 14, 336, 336)), (79, 79))
		glow = Image.new("L", (480, 480), 0)
		ImageDraw.Draw(glow).ellipse((90, 90, 390, 390), fill=190)
		glow = glow.filter(ImageFilter.GaussianBlur(38))
		# own palette, the ones of Pillow leave rings: 192 steps of the light, 64 from there to white
		symbol = Image.composite(mask.point(lambda x: 192 + x // 4), glow.point(lambda x: x * 191 // 255), mask.point(lambda x: 255 if x > 3 else 0))
		palette = [color + (x * 255 // 191,) for x in range(192)]
		palette += [tuple(under + (240 - under) * x // 63 for under in color) + (190 + 65 * x // 63,) for x in range(64)]
		symbol = Image.frombytes("P", symbol.size, symbol.tobytes())
		symbol.putpalette(b"".join(bytes(x) for x in palette), "RGBA")
		return symbol

	def drawPictures(self):
		"""@return: names of the pictures that take the place of those of the default skin"""
		folder = join(SKINS, self.NAME, "images")
		makedirs(folder, exist_ok=True)
		accent = tuple(int(self.ACCENT[x:x + 2], 16) for x in (3, 5, 7))
		self.drawGround().save(join(folder, "background2.png"), optimize=True)
		box = Image.new("RGB", (1860, 130), self.BAR)
		ImageDraw.Draw(box).rectangle((0, 0, 1859, 129), outline=(80, 96, 106), width=2)
		box.save(join(folder, "hintbox.png"), optimize=True)
		self.drawBars(folder, accent)
		return ("background2.png", "hintbox.png", "skin_default/focus_list.svg", "skin_default/focus_settings.svg")


class Plexi(Glass):
	NAME = "Plexi_FHD"
	PANEL, ACCENT, SELECTED = "#38000000", "#00e8860e", "#129bb0"
	BAR = (14, 14, 16)
	LIST = (400, 600), 17, (1920, 1080)
	BACKDROP = (290, 435), 17, (1920, 1080)
	ENTRIES = {"dreamplex": "dreamplex", "menu_tv": "menu_shows"}

	def panel(self, box):
		return [area(box, self.PANEL, -1)]

	def getClock(self):
		return [clock("Default", (1690, 14, 190, 84), 60), clock("Format:%A", (1400, 22, 270, 34), 23, "foreground", "right"), clock("Format:%d. %B", (1400, 56, 270, 34), 23, "foreground", "right")]

	def getHead(self, height):
		return self.panel((0, 0, 1920, 1080)) + ['    <widget source="Title" render="Label" position="62,24" size="1200,70" zPosition="4" font="OpenSans; 50" valign="center" noWrap="1" foregroundColor="foreground" backgroundColor="background" transparent="1" />']

	def getTile(self, box, entries):
		"""An area with the symbol of the selected entry."""
		x, y, width, height = box
		place = (x + (width - 256) // 2, y + (height - 256) // 2, 256, 256)
		return self.panel(box) + [menuPicture(f"{self.images}/{'systemcheck' if kind == 'systemEntry' else self.ENTRIES.get(name, name)}.png", kind, place) for name, kind in entries]

	def getMenu(self, entries, rows):
		title = '    <widget source="Title" render="Label" position="62,40" size="600,70" zPosition="4" font="OpenSans; 46" valign="center" noWrap="1" foregroundColor="foreground" backgroundColor="background" transparent="1" />'
		time = [clock("Default", (1500, 40, 170, 80), 54), clock("Format:%A", (1680, 46, 200, 34), 22, "foreground", "left"), clock("Format:%d. %B", (1680, 78, 200, 34), 22, "foreground", "left")]
		return self.panel((40, 30, 640, 1020)) + [title, area((62, 112, 596, 1), "grey", 1)] + self.panel((1480, 30, 410, 96)) + time + self.getTile((1480, 146, 410, 330), entries) + rows

	def getMenus(self):
		selection = f"{self.images}/focus_list.svg"
		main = self.getMenu(ENTRIES_MAIN, [listbox("menu", (46, 130, 628, 900), 60, 32, row(628, 60), selection, 'enableWrapAround="1"')])
		main += self.panel((1480, 496, 410, 260)) + [picture(f"{self.images}/logo.png", (1573, 514, 225, 225))]
		server = self.getMenu(ENTRIES_SERVER, [listbox("menu", (46, 130, 628, 795), 53, 29, row(628, 53), selection)]) + user(62, 948)
		server += [element("heroBack", (720, 690, 1170, 360), f'zPosition="0" backgroundColor="{self.PANEL}"')] + getHero(736, 706, 1134, self.SELECTED)
		return main, server

	def getViews(self, old):
		large = self.getView(old, (712, 230, 400, 600), (1140, 180, 750), (1140, 700, 750, 310))
		return large, self.getView(old, (712, 180, 290, 435), (1030, 180, 860), (712, 716, 1178, 294))

	def getKeys(self):
		return Glass.getKeys(self)[1:]

	def finish(self, content):
		content = content.replace("fonts/OpenSans.ttf", "fonts/Roboto-Light.ttf").replace("OpenSans", "PlexiLight")
		content = sub(r'(<widget name="title" [^>]*foregroundColor=)"foreground"', r'\1"bernstein"', content)
		content = sub(r'(<widget name="heroKind" [^>]*foregroundColor=)"black"', r'\1"foreground"', content)
		return content.replace("IamWar; based on default", "DonDavici; based on default")

	def drawGround(self):
		"""Lights that are not sharp, all of it dark."""
		ground = Image.new("RGB", (480, 270), (22, 22, 26))
		draw = ImageDraw.Draw(ground)
		for index in range(26):
			x, y, size = index * 197 % 480, index * 113 % 270, 14 + index * 37 % 46
			draw.ellipse((x - size, y - size, x + size, y + size), fill=((58, 44, 26), (20, 50, 58), (40, 30, 48), (34, 34, 38))[index % 4])
		ground = ground.filter(ImageFilter.GaussianBlur(16)).resize((1920, 1080), Image.BICUBIC)
		ImageDraw.Draw(ground).rectangle((0, 0, 1919, 55), fill=(8, 8, 10))
		return ground

	def drawBars(self, folder, accent):
		color = tuple(int(self.SELECTED[x:x + 2], 16) for x in (1, 3, 5))
		fillBar(join(folder, "focus_list.svg"), (628, 60), color)
		fillBar(join(folder, "focus_settings.svg"), (1840, 40), color)
		assert isfile(join(folder, "menu_movies.png")), "the symbols of the original"


class Blockbuster(Glass):
	NAME = "Blockbuster_FHD"
	PANEL, LINE, ACCENT, SELECTED = "#28000000", "#00b4b4b4", "#00ff8f00", "#8a4d00"
	BAR = (24, 24, 24)
	LIST = (274, 411), 17, (1200, 675)
	BACKDROP = (274, 411), 6, (1920, 1080)
	COLORS = {"dreamplex": (24, 170, 150), "menu_system": (120, 130, 150), "menu_tv": (190, 70, 130), "menu_info": (60, 140, 200), "menu_movies": (40, 130, 210), "menu_shows": (220, 160, 40), "menu_music": (210, 70, 90), "menu_photos": (200, 120, 60)}

	def getClock(self):
		return [clock("Default", (1770, 6, 140, 52), 40, "bernstein"), clock("Format:%A", (1560, 4, 200, 28), 19, "bernstein", "right"), clock("Format:%d.%m.%Y", (1560, 30, 200, 28), 19, "bernstein", "right")]

	def getColumn(self, width, top=0, bottom=1080):
		"""The wallpaper on the left with a line at its edge."""
		name = "column_low" if top else "column"
		return [picture(f"{self.images}/{name}.png", (0, top, width, bottom - top), "", -1), area((width, top, 3, bottom - top), self.LINE, 1)]

	def getMenu(self, entries, place):
		title = '    <widget source="Title" render="Label" position="22,16" size="400,46" zPosition="4" font="OpenSans; 28" valign="center" noWrap="1" foregroundColor="grey" backgroundColor="background" transparent="1" />'
		return [picture(f"{self.images}/stage.png", (443, 0, 1477, 1080), "", -2)] + self.getColumn(440) + self.getClock() + [title] + [menuPicture(f"{self.images}/{name}.png", kind, place) for name, kind in entries]

	def getMenus(self):
		selection = f"{self.images}/focus_menu.svg"
		main = self.getMenu(ENTRIES_MAIN, (500, 560, 480, 480))
		main += [listbox("menu", (0, 230, 438, 600), 100, 34, row(438, 100), selection, 'enableWrapAround="1"')]
		main += frame((1006, 128, 820, 464), self.LINE) + [element("miniTv", (1008, 130, 816, 460), 'zPosition="1" backgroundColor="background-pig"')]
		server = self.getMenu(ENTRIES_SERVER, (942, 130, 480, 480))
		server += [listbox("menu", (0, 80, 438, 832), 64, 27, row(438, 64), f"{self.images}/focus_server.svg")] + user(22, 960)
		server += [element("heroBack", (480, 690, 1410, 360), f'zPosition="0" backgroundColor="{self.PANEL}"')] + getHero(496, 706, 1374, self.ACCENT)
		return main, server

	def getBlock(self, old, top, poster, strip):
		"""
		What both views have: list, facts and keys.
		@param top: where the list begins
		@param strip: the places of the pictures for resolution, sound, codec, aspect, rated
		"""
		icons = f"{DEFAULT}/icons"
		body = self.getClock()
		body.append(listbox("listview", (4, top, 520, (1000 - top) // 50 * 50), 50, 26, "MultiContentEntryText(pos = (46, 0), size = (468, 50), flags = RT_HALIGN_LEFT | RT_VALIGN_CENTER, text = 0), MultiContentEntryPixmapAlphaTest(pos = (12, 13), size = (24, 24), png = 3)", f"{self.images}/focus_list.svg"))
		for name, left, wide, align in (("totalLabel", 20, 110, "left"), ("total", 134, 80, "left"), ("paginationLabel", 300, 110, "right"), ("pagination", 418, 100, "left")):
			body.append(label(name, (left, 990, wide, 34), 22, "grey" if name.endswith("Label") else "bernstein", f'halign="{align}" valign="center"', 7))
		body.append(element("poster", poster, 'zPosition="50" alphatest="blend" transparent="1"'))
		body.append(element("threeD", (poster[0], poster[1], 54, 36), 'zPosition="51" font="OpenSans; 26" halign="center" valign="center" foregroundColor="#00ffffff" backgroundColor="#00c04000"'))
		body.append(element("casePic", (poster[0], 1176, 240, 292), 'zPosition="49" alphatest="blend"'))
		for (name, wide, high), (x, y) in zip((("resolution", 102, 38), ("sound", 80, 38), ("codec", 100, 48), ("aspect", 64, 48), ("rated", 64, 64)), strip):
			pixmaps = reCompile(rf'<widget name="{name}"[^>]*pixmaps="([^"]*)"').search(old)[1]
			body.append(element(name, (x - wide // 2, y - high // 2, wide, high), f'zPosition="49" transparent="1" alphatest="blend" pixmaps="{pixmaps}"'))
		body.append(picture(f"{icons}/five_stars_dark.svg", (1759, 754, 141, 29), 'alphatest="blend" transparent="1"', 8))
		body.append(element("rating_stars", (1759, 754, 141, 29), f'zPosition="9" transparent="1" orientation="orHorizontal" pixmap="{icons}/five_stars_bright.svg"'))
		body.append(label("tag", (548, 752, 640, 32), 22, "grey", 'halign="left" valign="center" noWrap="1"'))
		body.append(label("infoLabel", (1214, 752, 130, 32), 21, "bernstein", 'valign="center"'))
		body.append(label("info", (1344, 752, 400, 32), 21, "foreground", 'valign="center" noWrap="1"'))
		# those of a film and those of a show share the lines, one of them is hidden
		columns = (("year",), ("genre",), ("writer",), ("director", "grandparentTitle"), ("cast", "childCount")), (("duration",), ("studio",), ("subtitles", "viewedLeafCount"), ("audio", "unviewedLeafCount"), ("leafCount",))
		for left, lines in zip((1214, 1572), columns):
			for index, names in enumerate(lines):
				place = 794 + index * 36
				for name in names:
					if name == "grandparentTitle":
						body.append(label(name, (left, place, 345, 34), 21, "bernstein", 'halign="left" noWrap="1"'))
					else:
						body.append(label(f"{name}Label", (left, place, 125, 34), 21, "bernstein", 'halign="left" noWrap="1"'))
						body.append(label(name, (left + 130, place, 215, 64 if name == "cast" else 34), 21, "foreground", 'halign="left"'))
		body.append(label("shortDescription", (548, 794, 640, 226), 23, "foreground", 'halign="left"', 10))
		for index, name in enumerate(("videoCodec", "bitrate", "videoFrameRate", "audioChannels", "aspectRatio", "videoResolution", "audioCodec", "file")):
			place = 790 + index * 28
			body.append(label(f"{name}Label", (548, place, 196, 28), 20, "bernstein", 'halign="left" noWrap="1"', 9))
			body.append(label(name, (748, place, 440, 34 if name == "file" else 28), 20, "foreground", 'halign="left"', 9))
		body.append('    <widget name="number_key_popup" position="center,center" size="75,80" zPosition="51" font="OpenSans;70" foregroundColor="bernstein" transparent="1" />')
		body += [label(f"L{x}", (1810 + x * 20, 1040, 20, 26), 18, "grey", 'halign="center"', 10) for x in (1, 2, 3)]
		return body + self.getKeys() + [area((0, 1026, 1920, 2), self.LINE, 1)]

	def getViews(self, old):
		title = '    <widget source="Title" render="Label" position="20,12" size="490,46" zPosition="4" font="OpenSans; 28" valign="center" noWrap="1" foregroundColor="grey" backgroundColor="background" transparent="1" />'
		large = [picture(f"{self.images}/background2.png", (0, 0, 1920, 1080), layer=-5), area((527, 0, 3, 1026), self.LINE, 1), area((530, 744, 1390, 2), self.LINE, 1), title, label("title", (548, 6, 1000, 52), 32, "bernstein", 'halign="left" valign="center" noWrap="1"')]
		large += self.getBlock(old, 66, (1450, 316, 274, 411), [(1832, 120 + x * 110) for x in range(5)])
		large += [f'    <widget name="{x}" position="542,64" size="1200,675" zPosition="{y}" backgroundColor="{z}" />' for x, y, z in (("backdrop", -3, "background40"), ("stillPicture", -30, "background-pig"), ("miniTv", -4, "background-pig"))]
		small = self.getColumn(527, 660, 1026) + [area((530, 744, 1390, 282), self.PANEL, -1), area((0, 1026, 1920, 54), self.PANEL, -1), area((0, 0, 1920, 64), self.PANEL, -1), area((530, 744, 1390, 2), self.LINE, 1), label("title", (22, 6, 1500, 52), 34, "bernstein", 'halign="left" valign="center" noWrap="1"')]
		small += self.getBlock(old, 680, (560, 316, 274, 411), [(1832, 120 + x * 110) for x in range(5)])
		small += [f'    <widget name="{x}" position="0,0" size="1920,1080" zPosition="{y}" backgroundColor="{z}" />' for x, y, z in (("backdrop", -3, "background40"), ("stillPicture", -30, "background-pig"), ("miniTv", -4, "background-pig"))]
		return "\n".join(large), "\n".join(small)

	def getKeys(self):
		return getFooter(30, 292, (1028, 52), 19, "grey", 1822)

	def drawWallpaper(self, size, light):
		"""Curved lines that meet, with a flower in each field, on a wall with a light from above. @param light: 0 to 1"""
		width, height = size[0] * 2, size[1] * 2
		pattern = Image.new("L", (width, height), 0)
		draw = ImageDraw.Draw(pattern)
		wide, high = 300, 420  # of a field

		def getLine(middle, side, grow):
			return [(middle + side * (wide / 4 + (wide / 4 - grow) * cos(2 * pi * y / high)), y) for y in range(0, height + 8, 6)]

		for column in range(-1, width // wide + 2):
			for side in (1, -1):
				for grow, line in ((0, 9), (20, 3)):
					draw.line(getLine(column * wide, side, grow), fill=255, width=line, joint="curve")
			for row in range(-1, height // high + 2):
				for x, y in ((column * wide, row * high), (column * wide + wide // 2, row * high + high // 2)):
					for petal in range(8):
						angle, length = pi * petal / 4, 62 if petal % 2 == 0 else 40
						points = []
						for step in range(21):
							part = step / 20 * 2 - 1
							along, across = length * (0.55 + 0.45 * part), (11 if petal % 2 == 0 else 8) * cos(part * pi / 2)
							points.append((along, across))
						points += [(z, -v) for z, v in reversed(points)]
						draw.polygon([(x + z * cos(angle) - v * sin(angle), y + z * sin(angle) * 1.25 + v * cos(angle)) for z, v in points], fill=255)
		pattern = pattern.resize(size, Image.LANCZOS)
		wall = Image.new("L", (64, 36))
		for y in range(36):
			for x in range(64):
				away = ((x / 63 - 0.55) ** 2 + (y / 35 * 0.8) ** 2) ** 0.5
				wall.putpixel((x, y), int(18 + 44 * light * max(0, 1 - away)))
		wall = wall.resize(size, Image.BICUBIC)
		return Image.composite(wall.point(lambda x: x * 45 // 100), wall, pattern).convert("RGB")

	def drawGround(self):
		wall = self.drawWallpaper((1920, 1080), 1)
		ImageDraw.Draw(wall).rectangle((0, 0, 1919, 55), fill=(10, 10, 10))
		return wall

	def drawStage(self):
		"""Bands of light behind the pictures of the menu."""
		small = Image.new("RGB", (492, 360), (4, 8, 12))
		draw = ImageDraw.Draw(small)
		for index in range(34):
			color = tuple(int(x * (0.25 + 0.6 * (index % 7) / 6)) for x in ((10, 120, 110), (20, 90, 140), (60, 130, 50))[index % 3])
			points = [(x, 210 + 90 * sin(x / 92 + index * 0.21) * cos(index * 0.4 + x / 300) + index * 3 - 50) for x in range(-4, 500, 6)]
			draw.line(points, fill=color, width=2)
		light = small.filter(ImageFilter.GaussianBlur(9))
		return Image.blend(light, small.filter(ImageFilter.GaussianBlur(1.2)), 0.3).resize((1477, 1080), Image.BICUBIC)

	def drawBars(self, folder, accent):
		for name, size in (("focus_list", (520, 50)), ("focus_settings", (1840, 40)), ("focus_menu", (438, 100)), ("focus_server", (438, 64))):
			drawBar(join(folder, f"{name}.svg"), size, accent, self.BAR)
		wallpaper = self.drawWallpaper((1920, 1080), 0.6)
		for name, size in (("column", (440, 1080)), ("column_low", (527, 366))):
			wallpaper.crop((0, 0, *size)).save(join(folder, f"{name}.png"), optimize=True)
		self.drawStage().save(join(folder, "stage.png"), optimize=True)
		for name, color in self.COLORS.items():
			self.drawSymbol(name, color).save(join(folder, f"{name}.png"), optimize=True)


class BlackDon(Glass):
	NAME = "BlackDon_FHD"
	PANEL, LINE, ACCENT, SELECTED = "#20000000", "#005c5c5c", "#00ff8c00", "#b06c00"
	BAR = (0, 0, 0)
	LIST = (220, 330), 11, (880, 495)
	BACKDROP = (274, 411), 7, (1920, 1080)

	def getClock(self):
		return [clock("Default", (1750, 16, 140, 56), 38, "grey", "right"), clock("Format:%A, %d.%m.%Y", (1290, 16, 440, 56), 26, "grey", "right")]

	def getHead(self, height):
		title = '    <widget source="Title" render="Label" position="46,16" size="700,56" zPosition="4" font="OpenSans; 34" valign="center" noWrap="1" foregroundColor="grey" backgroundColor="background" transparent="1" />'
		return [picture(f"{self.images}/header.png", (0, 0, 1920, 90), "", 0), title] + self.getClock()

	def getMenus(self):
		selection = f"{self.images}/focus_list.svg"
		black = area((0, 0, 1920, 1080), "#00000000", -3)
		main = [black] + self.getHead(0) + [picture(f"{self.images}/strip.png", (0, 170, 1920, 330), "", 1), picture(f"{self.images}/logo.png", (772, 20, 375, 375), layer=3)]
		main.append(listbox("menu", (646, 530, 628, 480), 60, 34, row(628, 60, 10).replace("LEFT", "CENTER"), selection, 'enableWrapAround="1"'))
		server = [black] + self.getHead(0) + [picture(f"{self.images}/strip_server.png", (720, 250, 1200, 330), "", 1), picture(f"{self.images}/logo.png", (1132, 100, 375, 375), layer=3)]
		server += [listbox("menu", (46, 120, 628, 795), 53, 29, row(628, 53, 10).replace("LEFT", "CENTER"), selection)] + user(62, 948)
		server += [element("heroBack", (720, 690, 1170, 360), f'zPosition="0" backgroundColor="{self.PANEL}"')] + getHero(736, 706, 1134, self.ACCENT)
		return main, server

	def getBlock(self, old, places):
		"""
		What both views have.
		@param places: the boxes of the list, the poster, the title, the summary; the left edges, the top and the
			widths of the columns with facts, how many lines go in one; the middle, the top and the step of the symbols
		"""
		icons = f"{DEFAULT}/icons"
		rows, poster, title, text, (columns, top, wide, count), (middle, high, step) = places
		body = [listbox("listview", rows, 50, 27, f"MultiContentEntryText(pos = (50, 0), size = ({rows[2] - 60}, 50), flags = RT_HALIGN_LEFT | RT_VALIGN_CENTER, text = 0), MultiContentEntryPixmapAlphaTest(pos = (14, 13), size = (24, 24), png = 3)", f"{self.images}/focus_view.svg")]
		body.append(picture(f"{self.images}/case{poster[2]}.png", (poster[0] - 26, poster[1] - 12, poster[2] + 40, poster[3] + 24), layer=2))
		body.append(element("poster", poster, 'zPosition="50" alphatest="blend" transparent="1"'))
		body.append(element("threeD", (poster[0], poster[1], 54, 36), 'zPosition="51" font="OpenSans; 26" halign="center" valign="center" foregroundColor="#00ffffff" backgroundColor="#00c04000"'))
		body.append(element("casePic", (poster[0], 1176, 240, 292), 'zPosition="49" alphatest="blend"'))
		x, y, width = title
		body.append(label("title", (x, y, width, 50), 34, "bernstein", 'halign="left" valign="center" noWrap="1"'))
		body.append(label("tag", (x, y + 50, width - 160, 32), 22, "grey", 'halign="left" valign="center" noWrap="1"'))
		body.append(picture(f"{icons}/five_stars_dark.svg", (x + width - 141, y + 52, 141, 29), 'alphatest="blend" transparent="1"', 8))
		body.append(element("rating_stars", (x + width - 141, y + 52, 141, 29), f'zPosition="9" transparent="1" orientation="orHorizontal" pixmap="{icons}/five_stars_bright.svg"'))
		for index, (name, broad, tall) in enumerate((("resolution", 102, 38), ("sound", 80, 38), ("codec", 100, 48), ("aspect", 64, 48), ("rated", 64, 64))):
			pixmaps = reCompile(rf'<widget name="{name}"[^>]*pixmaps="([^"]*)"').search(old)[1]
			body.append(element(name, (middle - broad // 2, high + index * step - tall // 2, broad, tall), f'zPosition="49" transparent="1" alphatest="blend" pixmaps="{pixmaps}"'))
		# those of a film and those of a show share the lines, one of them is hidden
		lines = (("year",), ("genre",), ("writer",), ("director", "grandparentTitle"), ("cast", "childCount"), ("duration",), ("studio",), ("subtitles", "viewedLeafCount"), ("audio", "unviewedLeafCount"), ("leafCount",))
		for index, names in enumerate(lines):
			left, place = columns[index // count], top + index % count * 33
			for name in names:
				if name == "grandparentTitle":
					body.append(label(name, (left, place, wide, 33), 21, "bernstein", 'halign="left" noWrap="1"'))
				else:
					body.append(label(f"{name}Label", (left, place, 125, 33), 21, "bernstein", 'halign="left" noWrap="1"'))
					body.append(label(name, (left + 130, place, columns[-1] - left + wide - 130 if name == "cast" else wide - 130, 33), 21, "foreground", 'halign="left" noWrap="1"'))
		body.append(label("shortDescription", text, 24, "foreground", 'halign="left"', 10))
		step = min(30, (text[3] - 2) // 8)
		for index, name in enumerate(("videoCodec", "bitrate", "videoFrameRate", "audioChannels", "aspectRatio", "videoResolution", "audioCodec", "file")):
			left, place = text[0], text[1] + index * step
			if text[3] < 200:  # two columns
				left, place = text[0] + index // 4 * (text[2] // 2), text[1] + index % 4 * 36
			broad = text[2] // 2 if text[3] < 200 else text[2]
			body.append(label(f"{name}Label", (left, place, 196, 30), 20, "bernstein", 'halign="left" noWrap="1"', 9))
			body.append(label(name, (left + 200, place, broad - 205, 30), 20, "foreground", 'halign="left" noWrap="1"', 9))
		body.append('    <widget name="number_key_popup" position="center,center" size="75,80" zPosition="51" font="OpenSans;70" foregroundColor="bernstein" transparent="1" />')
		body += [label(f"L{x}", (1810 + x * 20, 1040, 20, 26), 18, "grey", 'halign="center"', 10) for x in (1, 2, 3)]
		return body + self.getKeys()

	def getCounts(self, x, y):
		return [label(name, (x + left, y, wide, 34), 22, "grey" if name.endswith("Label") else "bernstein", f'halign="{align}" valign="center"', 7) for name, left, wide, align in (("totalLabel", 0, 110, "left"), ("total", 114, 80, "left"), ("paginationLabel", 400, 110, "right"), ("pagination", 518, 100, "left"))]

	def getPictures(self, box):
		x, y, width, height = box
		return [f'    <widget name="{name}" position="{x},{y}" size="{width},{height}" zPosition="{layer}" backgroundColor="{color}" />' for name, layer, color in (("backdrop", -3, "background40"), ("stillPicture", -30, "background-pig"), ("miniTv", -4, "background-pig"))]

	def getViews(self, old):
		large = [picture(f"{self.images}/background2.png", (0, 0, 1920, 1080), layer=-5), picture(f"{self.images}/screen.png", (850, 474, 920, 535), layer=1)] + self.getHead(0)
		large += self.getBlock(old, ((30, 98, 770, 550), (66, 690, 220, 330), (850, 98, 1040), (850, 190, 1040, 264), ((320,), 686, 480, 10), (1832, 530, 104)))
		large += self.getCounts(30, 648) + self.getPictures((870, 494, 880, 495))
		small = [area((0, 600, 1920, 480), "#28000000", -1), area((0, 600, 1920, 2), self.LINE, 1), area((40, 644, 690, 1), self.LINE, 1)]
		small.append('    <widget source="Title" render="Label" position="46,604" size="430,40" zPosition="4" font="OpenSans; 26" valign="center" noWrap="1" foregroundColor="foreground" backgroundColor="background" transparent="1" />')
		small += [clock("Default", (600, 604, 130, 40), 26, "grey", "right")]
		small += self.getBlock(old, ((40, 648, 690, 350), (780, 560, 274, 411), (1090, 608, 800), (1090, 868, 690, 150), ((1090, 1440), 700, 340, 5), (1840, 725, 66)))
		small += self.getCounts(46, 998) + self.getPictures((0, 0, 1920, 1080))
		return "\n".join(large), "\n".join(small)

	def getKeys(self):
		return getFooter(30, 292, (1026, 54), 19, "grey", 1822)

	def finish(self, content):
		return content.replace("IamWar; based on default", "DonDavici; based on default")

	def drawGround(self):
		"""A reel in the dark with the arrow in its middle, and the film that runs from it."""
		width, height, x, y, radius = 3840, 2160, 2500, 1060, 860
		reel = Image.new("L", (width, height), 0)
		draw = ImageDraw.Draw(reel)

		def disc(size, color):
			draw.ellipse((x - size, y - size, x + size, y + size), fill=color)

		film = Image.new("L", (width, height), 0)
		strip = ImageDraw.Draw(film)
		strip.rectangle((x, 210, width, 1580), fill=46)
		for place in range(x + 40, width, 150):
			strip.rounded_rectangle((place, 250, place + 74, 320), 14, fill=8)
			strip.rounded_rectangle((place, 1470, place + 74, 1540), 14, fill=8)
		for place in range(x + 300, width, 760):
			strip.rounded_rectangle((place, 380, place + 700, 1410), 40, fill=24)
		reel.paste(film.rotate(-4, Image.BICUBIC, center=(x, y)))
		disc(radius, 200)
		disc(radius - 26, 120)
		disc(radius - 60, 210)
		for index in range(5):
			middle = 2 * pi * index / 5 - 0.35
			points = [(x + size * cos(middle + part / 20 * wide), y + size * sin(middle + part / 20 * wide)) for size, wide, steps in ((radius - 125, 0.47, range(-20, 21)), (300, 0.27, range(20, -21, -1))) for part in steps]
			draw.polygon(points, fill=26)
			draw.line(points + points[:2], fill=235, width=12, joint="curve")
		wound = Image.new("L", reel.size, 0)  # the film on the reel, seen through the openings
		rings = ImageDraw.Draw(wound)
		for size in range(640, 250, -14):
			rings.ellipse((x - size, y - size, x + size, y + size), fill=38 if size // 14 % 2 else 16)
		reel.paste(wound, mask=reel.point(lambda v: 255 if v == 26 else 0))
		disc(250, 235)
		disc(232, 16)
		reel = reel.resize((1920, 1080), Image.LANCZOS)
		light = Image.new("L", (240, 135))
		for column in range(240):
			for line in range(135):
				away, up = column * 16 - x, line * 16 - y
				shine = 0.62 + 0.38 * cos(2 * atan2(up, away) + 1.2)
				edge = max(0, 1 - ((away / 1900) ** 2 + (up / 1150) ** 2))
				light.putpixel((column, line), int(255 * 0.34 * shine * edge ** 0.6))
		reel = ImageChops.multiply(reel, light.resize(reel.size, Image.BICUBIC))
		ground = Image.merge("RGB", [reel.point(lambda v, part=part: int(v * part)) for part in (0.84, 0.95, 1)])
		arrow = Image.new("L", (width, height), 0)
		ImageDraw.Draw(arrow).polygon([(x + a, y + b) for a, b in ((-70, -140), (10, -140), (90, 0), (10, 140), (-70, 140), (10, 0))], fill=170)
		ground.paste((255, 150, 20), mask=arrow.resize(ground.size, Image.LANCZOS))
		ImageDraw.Draw(ground).rectangle((0, 56, 1919, 57), fill=(40, 40, 40))
		ImageDraw.Draw(ground).rectangle((0, 0, 1919, 55), fill=(0, 0, 0))
		return ground

	def drawLogo(self):
		"""A black disc with a silver edge, the arrow on it glows and lights the dust above."""
		size = 1500
		logo = Image.new("RGBA", (size, size), (0, 0, 0, 0))
		beam = Image.new("L", (size, size), 0)
		for left in (290, 890):
			ImageDraw.Draw(beam).polygon(((left, 860), (left + 320, 860), (left + 300, 160), (left + 20, 160)), fill=150)
		fade = Image.linear_gradient("L").resize((size, 860)).crop((0, 0, size, 860))
		beam.paste(ImageChops.multiply(beam.crop((0, 0, size, 860)), fade), (0, 0))
		logo.paste((255, 140, 0, 255), mask=beam.filter(ImageFilter.GaussianBlur(45)))
		shadow = Image.new("L", (size, size), 0)
		ImageDraw.Draw(shadow).ellipse((90, 520, 1410, 1420), fill=200)
		logo = Image.alpha_composite(logo, Image.merge("RGBA", [Image.new("L", (size, size), 0)] * 3 + [shadow.filter(ImageFilter.GaussianBlur(30))]))
		draw = ImageDraw.Draw(logo)
		draw.ellipse((90, 480, 1410, 1370), fill=(150, 150, 150, 255))
		draw.ellipse((90, 440, 1410, 1310), fill=(222, 222, 222, 255))
		draw.ellipse((130, 468, 1370, 1282), fill=(10, 8, 6, 255))
		arrow = [(270, 670), (750, 890), (1230, 670), (1270, 890), (750, 1160), (230, 890)]
		glow = Image.new("L", (size, size), 0)
		ImageDraw.Draw(glow).polygon(arrow, fill=255)
		face = Image.new("L", (size, size), 0)
		ImageDraw.Draw(face).ellipse((130, 468, 1370, 1282), fill=255)
		logo.paste((255, 120, 0, 255), mask=ImageChops.multiply(glow.filter(ImageFilter.GaussianBlur(60)), face).point(lambda x: x * 8 // 10))
		draw = ImageDraw.Draw(logo)
		draw.polygon(arrow, fill=(255, 150, 20, 255))
		draw.line(arrow + arrow[:1], fill=(255, 200, 110, 255), width=10, joint="curve")
		return logo.resize((375, 375), Image.LANCZOS)

	def drawScene(self, kind):
		"""What a picture of the film shows: landscapes, 640x440."""
		skies = ((250, 120, 40), (90, 20, 60)), ((20, 40, 90), (4, 8, 24)), ((150, 190, 210), (40, 80, 120)), ((240, 190, 110), (150, 80, 50)), ((60, 120, 110), (10, 30, 40)), ((30, 20, 60), (4, 4, 14))
		low, high = skies[kind]
		scene = Image.new("RGB", (1, 440))
		for y in range(440):
			scene.putpixel((0, y), tuple(int(b + (a - b) * y / 439) for a, b in zip(low, high)))
		scene = scene.resize((640, 440))
		draw = ImageDraw.Draw(scene)

		def hills(base, tall, wide, shift, color):
			draw.polygon([(0, 440)] + [(x, base - tall * (0.6 * sin((x + shift) / wide) + 0.4 * sin((x + shift) / wide * 2.3 + 1))) for x in range(0, 648, 8)] + [(640, 440)], fill=color)

		if kind == 0:  # sun above the sea
			draw.ellipse((250, 170, 410, 330), fill=(255, 225, 140))
			draw.rectangle((0, 270, 640, 440), fill=(80, 24, 50))
			for y in range(280, 440, 14):
				draw.line((330 - (y - 240) // 2, y, 330 + (y - 240) // 2, y), fill=(255, 170, 80), width=4)
		elif kind == 1:  # a town at night
			for index in range(16):
				left, top = index * 42 - 10, 130 + index * 97 % 170
				draw.rectangle((left, top, left + 38, 440), fill=(24, 32, 58) if index % 2 else (12, 18, 38))
				for window in range(21):
					if (window * 7 + index * 5) % 11 < 5:
						x, y = left + 6 + window % 3 * 11, top + 12 + window // 3 * 24
						draw.rectangle((x, y, x + 5, y + 9), fill=(255, 205, 110))
		elif kind == 2:  # mountains
			for tops, color in ((((0, 250), (120, 130), (230, 240), (360, 80), (520, 260), (640, 160)), (70, 90, 115)), (((0, 320), (180, 220), (330, 330), (480, 230), (640, 330)), (36, 52, 72))):
				draw.polygon([(0, 440)] + list(tops) + [(640, 440)], fill=color)
			draw.polygon(((360, 80), (322, 126), (352, 118), (372, 134), (404, 128)), fill=(235, 240, 245))
		elif kind == 3:  # a desert
			draw.ellipse((440, 60, 520, 140), fill=(255, 245, 200))
			hills(300, 40, 110, 40, (200, 130, 70))
			hills(370, 36, 90, 300, (120, 66, 36))
		elif kind == 4:  # a wood in the mist
			for index in range(22):
				x, tall = index * 31 - 6, 150 + index * 83 % 130
				color = ((8, 26, 28), (22, 58, 58))[index % 2]
				for part in range(4):
					top = 440 - tall + part * tall // 6
					draw.polygon(((x, top), (x - 14 - part * 9, top + tall // 3), (x + 14 + part * 9, top + tall // 3)), fill=color)
				draw.rectangle((x - 4, 440 - tall // 3, x + 4, 440), fill=color)
		else:  # a planet
			for index in range(90):
				x, y = index * 211 % 640, index * 137 % 440
				draw.ellipse((x, y, x + index % 3 + 1, y + index % 3 + 1), fill=(220, 220, 240))
			draw.ellipse((340, 110, 640, 410), fill=(180, 90, 50))
			draw.ellipse((375, 95, 690, 400), fill=(60, 30, 40))
			draw.arc((250, 190, 730, 330), 20, 200, fill=(230, 190, 140), width=8)
		return scene

	def drawStrip(self):
		"""Six pictures of a film with its holes, and what the floor reflects of them."""
		strip = Image.new("RGB", (3840, 480), (12, 12, 12))
		draw = ImageDraw.Draw(strip)
		for index in range(6):
			scene = self.drawScene(index).crop((0, 20, 616, 400))
			strip.paste(scene.point(lambda v: v * 75 // 100), (index * 640 + 12, 50))
		for x in range(14, 3840, 64):
			for y in (12, 440):
				draw.rounded_rectangle((x, y, x + 34, y + 26), 7, fill=(74, 74, 74))
		strip = strip.resize((1920, 240), Image.LANCZOS)
		mirror = strip.crop((0, 150, 1920, 240)).transpose(Image.FLIP_TOP_BOTTOM)
		fade = Image.linear_gradient("L").transpose(Image.FLIP_TOP_BOTTOM).resize((1920, 90)).point(lambda v: v * 45 // 100)
		result = Image.new("RGB", (1920, 330))
		result.paste(strip, (0, 0))
		result.paste(mirror, (0, 240), fade)
		return result

	def drawCase(self, width, height):
		"""The box of a disc around a poster, open where the poster is."""
		case = Image.new("RGBA", ((width + 40) * 2, (height + 24) * 2), (0, 0, 0, 0))
		draw = ImageDraw.Draw(case)
		draw.rounded_rectangle((0, 0, case.width - 1, case.height - 1), 16, fill=(34, 36, 40, 255), outline=(112, 116, 122, 255), width=3)
		draw.rectangle((30, 8, 36, case.height - 9), fill=(80, 84, 90, 255))
		draw.rectangle((52, 24, 52 + width * 2 - 1, 24 + height * 2 - 1), fill=(14, 14, 16, 255))
		return case.resize((width + 40, height + 24), Image.LANCZOS)

	def drawScreen(self):
		"""The frame for the picture of the title, open inside."""
		screen = Image.new("RGBA", (1840, 1070), (0, 0, 0, 0))
		draw = ImageDraw.Draw(screen)
		draw.rounded_rectangle((0, 0, 1839, 1069), 34, fill=(12, 12, 14, 255), outline=(170, 172, 176, 255), width=4)
		draw.rectangle((36, 36, 1803, 1033), fill=(60, 62, 66, 255))
		draw.rectangle((40, 40, 1799, 1029), fill=(0, 0, 0, 0))
		return screen.resize((920, 535), Image.LANCZOS)

	def drawBars(self, folder, accent):
		color = tuple(int(self.SELECTED[x:x + 2], 16) for x in (1, 3, 5))
		for name, size in (("focus_list", (628, 60)), ("focus_view", (770, 50)), ("focus_settings", (1840, 40))):
			fillBar(join(folder, f"{name}.svg"), size, color)
		head = Image.new("RGB", (1920, 1))
		for x in range(1920):
			head.putpixel((x, 0), (int(34 * abs(x - 960) / 960),) * 3)
		head = head.resize((1920, 90))
		ImageDraw.Draw(head).rectangle((0, 88, 1919, 89), fill=(52, 52, 52))
		strip = self.drawStrip()
		for name, drawn in (("header", head), ("strip", strip), ("strip_server", strip.crop((320, 0, 1520, 330))), ("logo", self.drawLogo()), ("screen", self.drawScreen()), ("case220", self.drawCase(220, 330)), ("case274", self.drawCase(274, 411))):
			drawn.save(join(folder, f"{name}.png"), optimize=True)


class BlueLine(Glass):
	NAME = "BlueLine_FHD"
	PANEL, LINE, ACCENT, SELECTED = "#28062048", "#002c62a8", "#00ffc400", "#1b62b5"
	TITLE, LABEL = "bernstein", "#008fc0f5"
	TAG = LABEL
	BAR = (10, 40, 84)
	LIST = (358, 537), 14, (1920, 1080)
	BACKDROP = (274, 411), 15, (1920, 1080)
	WINDOW = 358, 202  # live TV beside the list, also the videos made of the backdrops
	SYMBOL = (70, 150, 240)

	def getClock(self):
		return [clock("Default", (1770, 12, 126, 62), 44, "foreground", "right"), clock("Format:%A, %d. %B", (1330, 12, 420, 62), 24, self.LABEL, "right")]

	def getHead(self, height):
		title = '    <widget source="Title" render="Label" position="40,12" size="1100,62" zPosition="4" font="OpenSans; 32" valign="center" noWrap="1" foregroundColor="foreground" backgroundColor="background" transparent="1" />'
		return [picture(f"{self.images}/head.svg", (0, 0, 1920, 86), "", 0), title] + self.getClock()

	def getKeys(self):
		return [picture(f"{self.images}/keys.svg", (0, 1016, 1920, 64), "", 0)] + getFooter(30, 292, (1019, 58), 21, "foreground", 1818) + [label(f"L{x}", (1806 + x * 20, 1036, 20, 28), 18, "grey", 'halign="center"', 10) for x in (1, 2, 3)]

	def getMenu(self, entries, rows):
		ground = picture(f"{self.images}/background2.png", (0, 0, 1920, 1080), layer=-3)
		symbols = [menuPicture(f"{self.images}/{name}.png", kind, (1070, 176, 480, 480)) for name, kind in entries]
		return [ground] + self.getHead(0) + [picture(f"{self.images}/column.svg", (0, 86, 700, 994), "", -2)] + rows + symbols

	def getMenus(self):
		selection = f"{self.images}/focus_list.svg"
		main = self.getMenu(ENTRIES_MAIN, [listbox("menu", (36, 126, 628, 900), 60, 33, row(628, 60), selection, 'enableWrapAround="1"')])
		server = self.getMenu(ENTRIES_SERVER, [listbox("menu", (36, 126, 628, 795), 53, 29, row(628, 53), selection)] + user(52, 948))
		server += [element("heroBack", (720, 690, 1170, 360), f'zPosition="0" backgroundColor="{self.PANEL}"')] + getHero(736, 706, 1134, self.ACCENT)
		return main, server

	def getLines(self, box, step):
		"""A thin line below each row of the list."""
		x, y, width, height = box
		return [area((x, y + z - 1, width, 1), self.LINE, 7) for z in range(step, height + 1, step)]

	def getBlock(self, old, rows, poster, title, text, facts, symbols, counts):
		"""
		What both views have.
		@param rows: the box of the list and the height of a row
		@param title: left, top, width, below it the tag and the stars
		@param facts: the left edges and the widths of the columns, the top, the height of a line, how many are in one
		@param symbols: left, top and the gap between them, for resolution, sound, codec, aspect, rated
		@param counts: left, top, width of the line with total and page
		"""
		icons = f"{DEFAULT}/icons"
		(left, top, wide, high), step = rows
		body = [listbox("listview", (left, top, wide, high), step, 28, f"MultiContentEntryText(pos = (54, 0), size = ({wide - 70}, {step}), flags = RT_HALIGN_LEFT | RT_VALIGN_CENTER, text = 0), MultiContentEntryPixmapAlphaTest(pos = (16, {(step - 24) // 2}), size = (24, 24), png = 3)", f"{self.images}/focus_view.svg")]
		body.append(element("poster", poster, 'zPosition="50" alphatest="blend" transparent="1"'))
		body.append(element("threeD", (poster[0], poster[1], 54, 36), 'zPosition="51" font="OpenSans; 26" halign="center" valign="center" foregroundColor="#00ffffff" backgroundColor="#00c04000"'))
		body.append(element("casePic", (poster[0], 1176, 240, 292), 'zPosition="49" alphatest="blend"'))
		x, y, width = title
		body.append(label("title", (x, y, width, 54), 36, self.TITLE, 'halign="left" valign="center" noWrap="1"'))
		body.append(label("tag", (x, y + 54, width - 160, 32), 22, self.TAG, 'halign="left" valign="center" noWrap="1"'))
		body.append(picture(f"{icons}/five_stars_dark.svg", (x + width - 141, y + 56, 141, 29), 'alphatest="blend" transparent="1"', 8))
		body.append(element("rating_stars", (x + width - 141, y + 56, 141, 29), f'zPosition="9" transparent="1" orientation="orHorizontal" pixmap="{icons}/five_stars_bright.svg"'))
		place, line, gap = symbols
		for name, broad, tall in (("resolution", 102, 38), ("sound", 80, 38), ("codec", 100, 48), ("aspect", 64, 48), ("rated", 64, 64)):
			pixmaps = reCompile(rf'<widget name="{name}"[^>]*pixmaps="([^"]*)"').search(old)[1]
			body.append(element(name, (place, line + (64 - tall) // 2, broad, tall), f'zPosition="49" transparent="1" alphatest="blend" pixmaps="{pixmaps}"'))
			place += broad + gap
		# those of a film and those of a show share the lines, one of them is hidden
		columns, first, tall, count = facts
		size = tall * 2 // 3
		begin = size * 6
		lines = (("year",), ("genre",), ("writer",), ("director", "grandparentTitle"), ("cast", "childCount"), ("duration",), ("studio",), ("subtitles", "viewedLeafCount"), ("audio", "unviewedLeafCount"), ("leafCount",), ("info",))
		for index, names in enumerate(lines):
			(place, broad), line = columns[index // count], first + index % count * tall
			for name in names:
				if name == "grandparentTitle":
					body.append(label(name, (place, line, broad, tall), size, "bernstein", 'halign="left" noWrap="1"'))
				else:
					body.append(label(f"{name}Label", (place, line, begin - 6, tall), size, self.LABEL, 'halign="left" noWrap="1"'))
					body.append(label(name, (place + begin, line, broad - begin, tall), size, "foreground", 'halign="left" noWrap="1"'))
		body.append(label("shortDescription", text, 24, "foreground", 'halign="left"', 10))
		half = text[2] // 2
		for index, name in enumerate(("videoCodec", "bitrate", "videoFrameRate", "audioChannels", "aspectRatio", "videoResolution", "audioCodec", "file")):
			if half < 260:  # too narrow for two columns
				lineHeight = min(30, text[3] // 8)
				letters = min(20, lineHeight * 3 // 4)
				before, place, line, broad = letters * 10, text[0], text[1] + index * lineHeight, text[2]
			else:
				lineHeight, letters, before = 34, 20, 196
				place, line, broad = text[0] + index // 4 * half, text[1] + index % 4 * 38, half - 6
			body.append(label(f"{name}Label", (place, line, before, lineHeight), letters, self.LABEL, 'halign="left" noWrap="1"', 9))
			body.append(label(name, (place + before + 4, line, broad - before - 4, lineHeight), letters, "foreground", 'halign="left" noWrap="1"', 9))
		x, y, width = counts
		for name, begin, broad, align in (("totalLabel", 0, 110, "left"), ("total", 114, 80, "left"), ("paginationLabel", width - 220, 110, "right"), ("pagination", width - 100, 100, "left")):
			body.append(label(name, (x + begin, y, broad, 34), 22, self.LABEL if name.endswith("Label") else "foreground", f'halign="{align}" valign="center"', 7))
		body.append('    <widget name="number_key_popup" position="center,center" size="75,80" zPosition="51" font="OpenSans;70" foregroundColor="bernstein" transparent="1" />')
		return body + self.getKeys()

	def getPictures(self, window=None, backdrop=(0, 0, 1920, 1080)):
		"""@param window: the box for the live picture, if it is not the one of the backdrop"""
		x, y, width, height = window or backdrop
		return [element("backdrop", backdrop, 'zPosition="-3" backgroundColor="background40"')] + [f'    <widget name="{name}" position="{x},{y}" size="{width},{height}" zPosition="{layer}" backgroundColor="background-pig" />' for name, layer in (("stillPicture", -30), ("miniTv", 3 if window else -4))]

	def getViews(self, old):
		window = (31, 111) + self.WINDOW
		channel = """    <widget source="session.CurrentService" render="Label" position="30,318" size="360,36" zPosition="4" font="OpenSans; 22" halign="center" valign="center" noWrap="1" foregroundColor="grey" backgroundColor="background" transparent="1">
      <convert type="ServiceName">Name</convert>
    </widget>"""
		large = [picture(f"{self.images}/background2.png", (0, 0, 1920, 1080), layer=-5), picture(f"{self.images}/veil.svg", (0, 0, 1920, 1080), layer=-2)] + self.getHead(0)
		large += [picture(f"{self.images}/window.svg", window, "", 1), channel] + frame((29, 109, 362, 206), self.LINE) + frame((29, 365, 362, 541), self.LINE)
		rows = (430, 250, 790, 728)
		large += self.getLines(rows, 52) + self.getBlock(old, (rows, 52), (31, 367, 358, 537), (430, 96, 790), (1270, 700, 620, 290), (((1270, 620),), 190, 44, 11), (1270, 100, 40), (430, 204, 790)) + self.getPictures(window)
		small = [picture(f"{self.images}/column.svg", (0, 86, 700, 930), "", -1)] + self.getHead(0)
		rows = (24, 144, 652, 850)
		small += self.getLines(rows, 50) + [picture(f"{self.images}/panel.svg", (724, 560, 1172, 440), layer=-1), picture(f"{self.images}/strip.svg", (1256, 94, 640, 84), layer=-1)]
		small += frame((740, 575, 278, 415), self.ACCENT)
		small += self.getBlock(old, (rows, 50), (742, 577, 274, 411), (1040, 568, 836), (1040, 850, 836, 146), (((1040, 500), (1560, 316)), 658, 32, 6), (1316, 104, 28), (36, 100, 628)) + self.getPictures()
		return "\n".join(large), "\n".join(small)

	def setSizes(self, view, poster, rows, backdrop):
		view = Glass.setSizes(self, view, poster, rows, backdrop)
		if poster == self.LIST[0]:
			view = reCompile(r'backdropVideoHeight="\d+" backdropVideoWidth="\d+"').sub(f'backdropVideoHeight="{self.WINDOW[1]}" backdropVideoWidth="{self.WINDOW[0]}"', view)
		return view

	def finish(self, content):
		"""Dark letters on the yellow bar, in a field for text both are the other way round."""
		content = "\n".join(x.replace('foregroundColorSelected="foreground"', 'foregroundColorSelected="#00081c3c" backgroundColorSelected="bernstein"') if "selectionPixmap" in x else x for x in content.split("\n"))
		return content.replace("IamWar; based on default", "after Chabs and KiddaC; based on default")

	def drawGround(self):
		ground = Image.new("RGB", (192, 108))
		for y in range(108):
			for x in range(192):
				light = max(0, 1 - ((x / 191 - 0.62) ** 2 * 1.4 + (y / 107 - 0.35) ** 2 * 2) ** 0.5)
				ground.putpixel((x, y), tuple(int(low + (high - low) * light) for low, high in zip((4, 18, 44), (16, 92, 178))))
		ground = ground.resize((1920, 1080), Image.BICUBIC)
		ImageDraw.Draw(ground).rectangle((0, 0, 1919, 55), fill=(7, 34, 74))
		return ground

	def drawBars(self, folder, accent):
		for name, size in (("focus_list", (628, 60)), ("focus_view", (790, 52)), ("focus_settings", (1840, 40))):
			writePicture(join(folder, f"{name}.svg"), size, '<rect width="%d" height="%d" fill="url(#a)"/>' % size, gradient("a", (0, 0, 0, size[1]), (0, "#ffd84a"), (1, "#f2ae00")))
		for name, size, top, end, clear in (("head", (1920, 86), "#0f4a94", "#07295a", 1), ("keys", (1920, 64), "#1a5fb4", "#0f4488", 1), ("column", (700, 994), "#0a3673", "#051c40", 1), ("window", self.WINDOW, "#0d3f82", "#06214a", 1), ("veil", (1920, 1080), "#0b4596", "#041c42", 0.84), ("panel", (1172, 440), "#0a3673", "#051c40", 0.88), ("strip", (640, 84), "#0a3673", "#051c40", 0.7)):
			writePicture(join(folder, f"{name}.svg"), size, '<rect width="%d" height="%d" fill="url(#a)" opacity="%s"/>' % (*size, clear), gradient("a", (0, 0, 0, size[1]), (0, top), (1, end)))
		for name in sorted({x for x, y in ENTRIES_MAIN + ENTRIES_SERVER}):
			self.drawSymbol(name, self.SYMBOL).save(join(folder, f"{name}.png"), optimize=True)


class Elegance(BlueLine):
	NAME = "Elegance_FHD"
	PANEL, LINE, ACCENT, SELECTED = "#40000000", "#00303438", "#0000b6fc", "#005a7d"
	TITLE, LABEL, TAG = "foreground", "bernstein", "#00a0a0a0"
	BAR = (0, 0, 0)
	LIST = (274, 411), 12, (1110, 624)
	BACKDROP = (358, 537), 16, (1920, 1080)
	SYMBOL = (0, 120, 170)

	def getClock(self):
		return [clock("Default", (1770, 14, 120, 54), 38, "foreground", "right"), clock("Format:%A, %d. %B", (1330, 14, 420, 54), 23, "grey", "right")]

	def getHead(self, height):
		title = '    <widget source="Title" render="Label" position="48,14" size="1100,54" zPosition="4" font="OpenSans; 32" valign="center" noWrap="1" foregroundColor="foreground" backgroundColor="background" transparent="1" />'
		return [title, area((48, 74, 1842, 1), self.ACCENT, 1)] + self.getClock()

	def getKeys(self):
		return getFooter(40, 292, (1022, 57), 21, "grey", 1818) + [label(f"L{x}", (1806 + x * 20, 1038, 20, 28), 18, "grey", 'halign="center"', 10) for x in (1, 2, 3)]

	def getMenu(self, entries, rows):
		symbols = [menuPicture(f"{self.images}/{name}.png", kind, (1070, 150, 480, 480)) for name, kind in entries]
		return [area((0, 0, 1920, 1080), "#00000000", -3)] + self.getHead(0) + [area((700, 110, 1, 930), self.LINE, 1)] + rows + symbols

	def getViews(self, old):
		rows, picture169 = (48, 142, 700, 600), (780, 90) + self.LIST[2]
		large = [area((0, 0, 1920, 1080), "#00000000", -40)] + self.getHead(0) + self.getLines(rows, 50)
		large += self.getBlock(old, (rows, 50), (810, 590, 274, 411), (1110, 722, 780), (48, 770, 700, 240), (((1110, 470), (1600, 290)), 822, 32, 6), (1400, 640, 20), (48, 98, 700)) + self.getPictures(None, picture169)
		small = [picture(f"{self.images}/{name}.svg", box, layer=-1) for name, box in (("column", (0, 0, 728, 1080)), ("panel", (728, 495, 1192, 585)), ("strip", (728, 0, 1192, 168)))]
		small.append('    <widget source="Title" render="Label" position="48,14" size="640,54" zPosition="4" font="OpenSans; 32" valign="center" noWrap="1" foregroundColor="foreground" backgroundColor="background" transparent="1" />')
		small.append(area((48, 74, 640, 1), self.ACCENT, 1))
		small += self.getClock() + self.getBlock(old, ((16, 142, 690, 864), 54), (740, 470, 358, 537), (1120, 510, 770), (1120, 830, 770, 180), (((1120, 460), (1600, 290)), 610, 34, 6), (1290, 90, 24), (48, 98, 640)) + self.getPictures()
		return "\n".join(large), "\n".join(small).replace("focus_view", "focus_drop")

	def setSizes(self, view, poster, rows, backdrop):
		return Glass.setSizes(self, view, poster, rows, backdrop)

	def finish(self, content):
		content = "\n".join(x.replace('foregroundColorSelected="foreground"', 'foregroundColorSelected="bernstein"') if "selectionPixmap" in x else x for x in content.split("\n"))
		return content.replace(f"{DEFAULT}/buttons/", f"{self.images}/").replace("IamWar; based on default", "after Typhoon; based on default")

	def drawGround(self):
		ground = Image.new("RGB", (1920, 1080), (0, 0, 0))
		ImageDraw.Draw(ground).rectangle((40, 60, 1879, 60), fill=(0, 182, 252))
		return ground

	def drawBars(self, folder, accent):
		"""Only a thin line in front of the selected row, and thin bars for the keys."""
		for name, size in (("focus_list", (628, 60)), ("focus_view", (700, 54)), ("focus_settings", (1840, 40))):
			writePicture(join(folder, f"{name}.svg"), size, '<rect width="%d" height="%d" fill="url(#a)"/>' % size + f'<rect width="4" height="{size[1]}" fill="{toHex(accent)}"/>', gradient("a", (0, 0, size[0], 0), (0, "#06303f"), (1, "#000000")))
		writePicture(join(folder, "focus_drop.svg"), (690, 54), f'<rect width="690" height="54" fill="#06303f"/><rect width="4" height="54" fill="{toHex(accent)}"/>')
		for name, size, clear in (("column", (728, 1080), 0.68), ("panel", (1192, 585), 0.68), ("strip", (1192, 168), 0.5)):
			writePicture(join(folder, f"{name}.svg"), size, f'<rect width="{size[0]}" height="{size[1]}" fill-opacity="{clear}"/>')
		for name, color in (("red", "#e81600"), ("green", "#60e200"), ("yellow", "#e2dd00"), ("blue", "#0082e2")):
			writePicture(join(folder, f"btn_{name}.svg"), (30, 40), f'<rect x="4" y="5" width="6" height="30" fill="{color}"/>')
		for name in sorted({x for x, y in ENTRIES_MAIN + ENTRIES_SERVER}):
			self.drawSymbol(name, self.SYMBOL).save(join(folder, f"{name}.png"), optimize=True)


class Modern(BlueLine):
	NAME = "Modern_FHD"
	PANEL, LINE, ACCENT, SELECTED = "#0c111317", "#002c323c", "#003b82f6", "#2b62bd"
	TITLE, LABEL, TAG = "foreground", "#009aa1ac", "#009aa1ac"
	BAR = (17, 19, 23)
	GROUND, SURFACE = "#0a0c0f", "#111317"
	LIST = (360, 540), 16, (810, 456)
	BACKDROP = (226, 340), 7, (1920, 1080)
	SYMBOL = (59, 130, 246)
	# the box a panel fills: name, size, how clear it is
	PANELS = (
		("list", (640, 922), 1), ("menu", (640, 960), 1), ("stage", (1190, 560), 1), ("strip", (1860, 62), 0.93), ("keys", (1860, 50), 0.93),
		("info", (1190, 356), 1), ("signs", (810, 76), 1), ("bar", (1860, 372), 0.93), ("player", (1860, 312), 0.93))

	def getPanel(self, name, x, y):
		return picture(f"{self.images}/panel_{name}.svg", (x, y, *next(size for z, size, clear in self.PANELS if z == name)), layer=-1)

	def getClock(self):
		return [clock("Default", (1760, 16, 110, 58), 36, "foreground", "right"), clock("Format:%A, %d. %B", (1330, 16, 420, 58), 23, self.LABEL, "right")]

	def getHead(self, height):
		title = '    <widget source="Title" render="Label" position="56,16" size="1100,58" zPosition="4" font="OpenSans; 30" valign="center" noWrap="1" foregroundColor="foreground" backgroundColor="background" transparent="1" />'
		return [self.getPanel("strip", 30, 14), title] + self.getClock()

	def getKeys(self):
		return [self.getPanel("keys", 30, 1023)] + getFooter(48, 288, (1022, 52), 19, "grey", 1806) + [label(f"L{x}", (1796 + x * 20, 1035, 20, 28), 18, self.LABEL, 'halign="center"', 10) for x in (1, 2, 3)]

	def getMenu(self, entries, rows):
		symbols = [menuPicture(f"{self.images}/{name}.svg", kind, (1055, 132, 480, 480)) for name, kind in entries]
		return [picture(f"{self.images}/background2.png", (0, 0, 1920, 1080), layer=-3)] + self.getHead(0) + [self.getPanel("menu", 30, 92), self.getPanel("stage", 700, 92)] + rows + symbols

	def getMenus(self):
		main, server = BlueLine.getMenus(self)
		return main, [x.replace("focus_list", "focus_server") for x in server]

	def getCorners(self, name, box, layer):
		"""What is behind a picture covers its corners, so they look round."""
		return picture(f"{self.images}/round_{name}.svg", box, layer=layer)

	def getViews(self, old):
		rows, poster, backdrop = (44, 150, 612, 800), (700, 92) + self.LIST[0], (1080, 92) + self.LIST[2]
		large = [area((0, 0, 1920, 1080), "#000a0c0f", -40)] + self.getHead(0) + [self.getPanel("list", 30, 92), self.getPanel("info", 700, 650), self.getPanel("signs", 1080, 556)]
		large += self.getBlock(old, (rows, 50), poster, (726, 662, 1140), (1496, 752, 370, 246), (((726, 420), (1146, 340)), 758, 38, 6), (1130, 562, 60), (64, 106, 580))
		large += self.getPictures(None, backdrop) + [self.getCorners("poster", poster, 51), self.getCorners("backdrop", backdrop, 1)]
		rows, poster = (44, 688, 570, 308), (644, 656) + self.BACKDROP[0]
		small = self.getHead(0) + [self.getPanel("bar", 30, 640), area((628, 660, 1, 332), self.LINE, 1)]
		small += self.getBlock(old, (rows, 44), poster, (894, 650, 970), (1552, 816, 314, 186), (((894, 354), (1248, 292)), 816, 31, 6), (894, 744, 30), (62, 648, 540)) + self.getPictures()
		small.append(self.getCorners("small", poster, 51))
		return "\n".join(large), "\n".join(small).replace("focus_view", "focus_drop")

	def getPlayer(self):
		"""The bar of E2iPlayer: poster, title and text, below them the way of the title with a knob on it."""
		poster, bar = (56, 762, 195, 268), (284, 964, 1570, 8)
		body = [self.getPanel("player", 30, 740), element("poster", poster, 'zPosition="49" alphatest="blend" transparent="1"'), self.getCorners("player", poster, 50)] + self.getClock() + [self.getPanel("strip", 30, 14)]
		body.append('    <widget source="mediaTitle" render="Label" position="284,756" size="1180,54" zPosition="4" font="OpenSans; 38" valign="center" noWrap="1" foregroundColor="foreground" backgroundColor="background" transparent="1" />')
		body += [label("endingTime", (1474, 756, 380, 54), 27, self.LABEL, 'halign="right" valign="center" noWrap="1"'), label("shortDescription", (284, 818, 1570, 112), 25, "#00c8ced8")]
		body.append(picture(f"{self.images}/way.svg", bar, layer=2))
		x, y, width, height = bar
		body.append(f"""    <widget source="playbackTime" render="Progress" position="{x},{y}" size="{width},{height}" zPosition="3" foregroundColor="{self.ACCENT}" borderWidth="0" transparent="1">
      <convert type="ServicePosition">Position</convert>
    </widget>
    <widget source="playbackTime" render="PositionGauge" position="{x},{y - 16}" size="{width},40" zPosition="5" pointer="{self.images}/knob.svg:12,7" transparent="1">
      <convert type="ServicePosition">Gauge</convert>
    </widget>""")
		body += [f"""    <widget source="playbackTime" render="Label" position="{left},984" size="240,44" zPosition="4" font="OpenSans; 28" halign="{align}" valign="center" foregroundColor="{color}" backgroundColor="background" transparent="1">
      <convert type="ServicePosition">{kind}</convert>
    </widget>""" for left, align, kind, color in ((284, "left", "Position", "foreground"), (949, "center", "Length", self.LABEL), (1614, "right", "Remaining", "foreground"))]
		body.append(element("bufferslider", (284, 1034, 500, 6), 'zPosition="10" transparent="1" foregroundColor="bernstein"'))
		return "\n".join(body)

	def setSizes(self, view, poster, rows, backdrop):
		return Glass.setSizes(self, view, poster, rows, backdrop)

	def finish(self, content):
		return content.replace("IamWar; based on default", "the look of E2iPlayer; based on default")

	def drawGround(self):
		ground = Image.new("RGB", (1920, 1080), tuple(int(self.GROUND[x:x + 2], 16) for x in (1, 3, 5)))
		ImageDraw.Draw(ground).rectangle((0, 0, 1919, 56), fill=(17, 19, 23))
		return ground

	def drawCorners(self, path, size, color, corner):
		width, height = size
		body = "".join(f'<path d="M{x} {y}H{abs(x - corner)}Q{x} {y} {x} {abs(y - corner)}Z" fill="{color}"/>' for x in (0, width) for y in (0, height))
		writePicture(path, size, body)

	def drawSigns(self, folder):
		"""Symbols of lines in a ring, like the play key of E2iPlayer."""
		signs = {
			"dreamplex": '<path d="M200 150L340 240L200 330Z" fill="#dfe3ea" stroke="#dfe3ea" stroke-linejoin="round"/>',
			"menu_movies": '<rect x="140" y="160" width="200" height="160" rx="14"/><path d="M180 160V320M300 160V320M140 200H180M140 240H180M140 280H180M300 200H340M300 240H340M300 280H340M180 240H300"/>',
			"menu_shows": '<rect x="135" y="165" width="210" height="130" rx="14"/><path d="M200 330H280M240 295V330"/><path d="M222 205L268 230L222 255Z" fill="#3b82f6" stroke-linejoin="round"/>',
			"menu_music": '<path d="M200 300V170L310 150V280" stroke-linejoin="round"/><circle cx="176" cy="300" r="24" fill="#3b82f6"/><circle cx="286" cy="280" r="24" fill="#3b82f6"/>',
			"menu_photos": '<rect x="140" y="160" width="200" height="160" rx="14"/><circle cx="190" cy="206" r="16"/><path d="M150 306L212 246L250 282L290 230L334 290" stroke-linejoin="round"/>',
			"menu_system": '<path d="M150 185H330M150 240H330M150 295H330"/><circle cx="280" cy="185" r="16" fill="#111317"/><circle cx="195" cy="240" r="16" fill="#111317"/><circle cx="262" cy="295" r="16" fill="#111317"/>',
			"menu_tv": '<rect x="135" y="180" width="210" height="140" rx="14"/><path d="M195 135L240 180L285 135" stroke-linejoin="round"/>',
			"menu_info": '<path d="M240 225V325"/><circle cx="240" cy="172" r="7" fill="#3b82f6"/>',
		}
		for name, body in signs.items():
			writePicture(join(folder, f"{name}.svg"), (480, 480), f'<circle cx="240" cy="240" r="180" fill="none" stroke="#dfe3ea" stroke-width="10"/><g fill="none" stroke="#3b82f6" stroke-width="12" stroke-linecap="round">{body}</g>')

	def drawBars(self, folder, accent):
		color = toHex(accent)
		for name, (width, height), ground in (("focus_list", (628, 60), self.SURFACE), ("focus_server", (628, 53), self.SURFACE), ("focus_view", (612, 50), self.SURFACE), ("focus_drop", (570, 44), self.SURFACE), ("focus_settings", (1840, 40), self.GROUND)):
			writePicture(join(folder, f"{name}.svg"), (width, height), f'<rect width="{width}" height="{height}" fill="{ground}"/><rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="9" fill="{color}"/>')
		for name, (width, height), clear in self.PANELS:
			writePicture(join(folder, f"panel_{name}.svg"), (width, height), f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="16" fill="{self.SURFACE}" fill-opacity="{clear}" stroke="#2c323c" stroke-width="1.5"/>')
		for name, size, ground in (("poster", self.LIST[0], self.GROUND), ("backdrop", self.LIST[2], self.GROUND), ("small", self.BACKDROP[0], self.SURFACE), ("player", (195, 268), self.SURFACE)):
			self.drawCorners(join(folder, f"round_{name}.svg"), size, ground, 16)
		fillBar(join(folder, "way.svg"), (1570, 8), (58, 64, 75))
		writePicture(join(folder, "knob.svg"), (24, 24), '<circle cx="12" cy="12" r="11.5" fill="#f4f6fa"/>')
		self.drawSigns(folder)


class Stream(Modern):
	NAME = "Stream_FHD"
	PANEL, LINE, ACCENT, SELECTED = "#000d1219", "#00323c4a", "#00e5a00d", "#5b6675"
	TITLE, LABEL, TAG = "foreground", "#009aa7b8", "#00b9c3d0"
	BAR = (6, 11, 20)
	GROUND, SURFACE = "#0d1626", "#060b14"
	LIST = (240, 360), 16, (1280, 720)
	BACKDROP = (240, 360), 16, (1920, 1080)
	PANELS = ("list", (600, 1020), 1), ("drop", (600, 1020), 0.93), ("strip", (1, 1), 0)

	def getClock(self):
		return [clock("Default", (1740, 34, 140, 58), 38, "foreground", "right")]

	def getHead(self, height):
		title = '    <widget source="Title" render="Label" position="70,52" size="520,58" zPosition="4" font="OpenSans; 34" valign="center" noWrap="1" foregroundColor="foreground" backgroundColor="background" transparent="1" />'
		return [self.getPanel("list", 30, 30), title] + self.getClock()

	def getKeys(self):
		return getFooter(670, 168, (1019, 52), 18, "grey", 1822) + [label(f"L{x}", (1810 + x * 20, 1033, 20, 28), 18, self.LABEL, 'halign="center"', 10) for x in (1, 2, 3)]

	def getMenu(self, entries, rows):
		symbols = [menuPicture(f"{self.images}/{name}.svg", kind, (1035, 150, 480, 480)) for name, kind in entries]
		return [picture(f"{self.images}/background2.png", (0, 0, 1920, 1080), layer=-3)] + self.getHead(0) + rows + symbols

	def getMenus(self):
		main = self.getMenu(ENTRIES_MAIN, [listbox("menu", (50, 130, 560, 896), 64, 32, row(560, 64, 34), f"{self.images}/focus_list.svg", 'enableWrapAround="1"')])
		server = self.getMenu(ENTRIES_SERVER, [listbox("menu", (50, 130, 560, 784), 56, 29, row(560, 56, 34), f"{self.images}/focus_server.svg")] + user(74, 944))
		return main, server + getHero(690, 690, 1190, self.ACCENT)

	def getViews(self, old):
		rows, counts, backdrop = (44, 168, 572, 800), (74, 120, 520), (640, 0) + self.LIST[2]
		poster = (1632, 610) + self.LIST[0]
		places = (680, 116, 800), (680, 300, 640, 270), (((680, 440), (1140, 470)), 764, 38, 6), (680, 214, 26)
		large = [area((0, 0, 1920, 1080), f"#00{self.GROUND[1:]}", -40)] + self.getHead(0) + self.getPictures(None, backdrop) + [picture(f"{self.images}/fade.svg", backdrop, layer=-2)]
		large += self.getBlock(old, (rows, 50), poster, *places, counts) + [self.getCorners("poster", poster, 51)]
		small = [self.getPanel("drop", 30, 30)] + self.getHead(0)[1:] + self.getPictures() + [picture(f"{self.images}/low.svg", (0, 440, 1920, 640), layer=-2), picture(f"{self.images}/side.svg", (0, 0, 1640, 1080), layer=-2)]
		small += self.getBlock(old, (rows, 50), poster, *places, counts) + [self.getCorners("poster", poster, 51)]
		return "\n".join(large), "\n".join(small).replace("focus_view", "focus_drop")

	def getPanel(self, name, x, y):
		if name == "player":  # no box, the picture gets darker towards the lower edge
			return picture(f"{self.images}/low.svg", (0, 440, 1920, 640), layer=-1)
		return Modern.getPanel(self, name, x, y)

	def finish(self, content):
		content = "\n".join(x.replace('foregroundColorSelected="foreground"', 'foregroundColorSelected="#00101318" backgroundColorSelected="#00f4f6f9"') if "selectionPixmap" in x else x for x in content.split("\n"))
		return content.replace("IamWar; based on default", "the look of the TV apps; based on default")

	def drawGround(self):
		"""Blue light from above on the left, green from the corner opposite."""
		ground = Image.new("RGB", (192, 108))
		for y in range(108):
			for x in range(192):
				left, right = max(0, 1 - ((x / 191) ** 2 + (y / 107) ** 2) ** 0.5 / 1.1), max(0, 1 - ((1 - x / 191) ** 2 + (1 - y / 107) ** 2) ** 0.5 / 0.9)
				ground.putpixel((x, y), tuple(int(a + b * left + c * right) for a, b, c in zip((13, 22, 38), (14, 50, 104), (10, 58, 54))))
		return ground.resize((1920, 1080), Image.BICUBIC)

	def drawBars(self, folder, accent):
		# left: the sign for seen is white, so it stays beside the bar
		for name, (width, height), ground, left, radius in (("focus_list", (560, 64), self.SURFACE, 1, 31), ("focus_server", (560, 56), self.SURFACE, 1, 27), ("focus_view", (572, 50), self.SURFACE, 46, 16), ("focus_drop", (572, 50), self.SURFACE, 46, 16), ("focus_settings", (1840, 40), self.GROUND, 1, 4)):
			writePicture(join(folder, f"{name}.svg"), (width, height), f'<rect width="{width}" height="{height}" fill="{ground}"/><rect x="{left}" y="1" width="{width - left - 1}" height="{height - 2}" rx="{radius}" fill="#f4f6f9"/>')
		for name, (width, height), clear in self.PANELS:
			writePicture(join(folder, f"panel_{name}.svg"), (width, height), f'<rect width="{width}" height="{height}" rx="34" fill="{self.SURFACE}" fill-opacity="{clear}"/>')
		for name, size, ground in (("poster", self.LIST[0], self.GROUND), ("player", (195, 268), self.GROUND)):
			self.drawCorners(join(folder, f"round_{name}.svg"), size, ground, 14)
		self.drawFade(join(folder, "fade.svg"), self.LIST[2], ((0, 0, 1040, 0), ((0, 1), (0.45, 0.84), (0.7, 0.55), (1, 0))), ((0, 260, 0, 712), ((0, 0), (0.6, 0.75), (1, 1))))
		self.drawFade(join(folder, "side.svg"), (1640, 1080), ((0, 0, 1640, 0), ((0, 0.88), (0.4, 0.88), (0.75, 0.6), (1, 0))))
		self.drawFade(join(folder, "low.svg"), (1920, 640), ((0, 0, 0, 640), ((0, 0), (0.35, 0.86), (1, 0.97))))
		fillBar(join(folder, "way.svg"), (1570, 8), (74, 84, 98))
		writePicture(join(folder, "knob.svg"), (24, 24), '<circle cx="12" cy="12" r="11.5" fill="#ffffff"/>')
		self.drawSigns(folder)
		for name in {x for x, y in ENTRIES_MAIN + ENTRIES_SERVER}:  # the same symbols in gold
			with open(join(folder, f"{name}.svg"), encoding="utf-8") as handle:
				content = handle.read()
			with open(join(folder, f"{name}.svg"), "w", encoding="utf-8", newline="\n") as handle:
				handle.write(content.replace("#3b82f6", "#e5a00d").replace("#111317", self.GROUND))

	def drawFade(self, path, size, *layers):
		"""@param layers: the line of a gradient and its stops: place, how much of the ground covers the picture"""
		defs = body = ""
		for index, (line, stops) in enumerate(layers):
			x1, y1, x2, y2 = line
			colors = "".join(f'<stop offset="{place}" stop-color="{self.GROUND}" stop-opacity="{clear}"/>' for place, clear in stops)
			defs += f'<linearGradient id="f{index}" gradientUnits="userSpaceOnUse" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}">{colors}</linearGradient>'
			body += f'<rect width="{size[0]}" height="{size[1]}" fill="url(#f{index})"/>'
		writePicture(path, size, body, f"<defs>{defs}</defs>")


if __name__ == "__main__":
	Carousel().make()
	Glass().make()
	Plexi().make()
	Blockbuster().make()
	BlackDon().make()
	BlueLine().make()
	Elegance().make()
	Modern().make()
	Stream().make()
