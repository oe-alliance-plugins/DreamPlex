"""
DreamPlex Plugin by DonDavici, 2012
and jbleyel 2021

Original -> https://github.com/oe-alliance/DreamPlex
Fork -> https://github.com/oe-alliance/DreamPlex

Some of the code is from other plugins:
all credits to the coders :-)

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
from re import sub
from xml.etree.ElementTree import tostring

from enigma import eSize, fontRenderClass, getDesktop, gFont

from skin import domScreens

from .DP_SkinLoader import skinLoader
from .DP_ViewFactory import getGuiElements
from .DPH_Common import getSkinHighlightedColor, getSkinSelectedColor


class SkinLook:
	"""
	The look of the chosen DreamPlex skin for the screens that no skin has:
	background, title and clock of its DPS_SystemCheck, the plainest one of
	each skin, its font, its colours for what is selected and its key pictures.

	The screens are written for 1280x720, with the area from y=58 to y=684 for
	them, and scaled to the size the skin was made for.
	"""

	WHITE = "#00ffffff"
	KEYS = ("red", "green", "yellow", "blue")
	KEY_COLORS = {"red": "#009f1313", "green": "#001f771f", "yellow": "#00a08500", "blue": "#0018188b"}

	def __init__(self):
		self.font, self.highlight, self.selected, self.grey, self.background = "Regular", "#00e69405", "#00af6f01", "#00b0b0b0", "#00101010"

	def getTemplate(self):
		return domScreens["DPS_SystemCheck"][0] if skinLoader.isLoaded() and "DPS_SystemCheck" in domScreens else None

	def read(self):
		"""Before a screen is written: sets font and colours."""
		self.__init__()
		template = self.getTemplate()
		if template is not None:
			content = next((x for x in template.iter("widget") if x.get("name") == "content"), None)
			titles = [x.get("font") for x in template if x.get("font") and (x.get("source") == "Title" or x.get("text"))]
			self.font = (titles or ["OpenSans"])[0].split(";")[0]
			self.grey = content.get("foregroundColor", self.grey) if content is not None else self.grey
			color = getSkinHighlightedColor() or ""
			if not self.hasPicture(template):  # all colours of YouPlex name the blue one, the title has the right one
				color = next((x.get("foregroundColor", color) for x in template.iter("widget") if x.get("source") == "Title"), color)
			if color.startswith("#") and len(color) in (7, 9):
				self.highlight = f"#00{color[-6:]}"
			self.selected = f"#00{getSkinSelectedColor()[-6:]}"

	def showWholeLines(self, widget, fontSize):
		"""Shorter by the part of a line that is left below the last whole one. Each font has other lines."""
		if widget.instance is not None:
			size = widget.instance.size()
			line = int(fontRenderClass.getInstance().getLineHeight(gFont(self.font, fontSize * getDesktop(0).size().height() // 720)))
			if 0 < line < size.height():
				widget.instance.resize(eSize(size.width(), size.height() // line * line))

	def getBox(self, element):
		try:
			return [int(y) for x in ("position", "size") for y in element.get(x, "").split(",")]
		except ValueError:  # a panel has none
			return None

	def hasPicture(self, template):
		return any(x.get("position") == "0,0" for x in template.iter("ePixmap")) or any("TemplateBaseScreen" in x.get("name", "") for x in template.iter("panel"))

	def getFrame(self, template, width, height):
		"""@return: xml of the background, the title and the clock"""
		parts = []
		pictures = [x for x in template.iter("ePixmap") if self.getBox(x) == [0, 0, width, height]]
		isSmall = False
		if pictures:
			picture = pictures[0]
			parts.append(f'<ePixmap pixmap="{picture.get("pixmap")}" position="0,0" size="{width},{height}" alphatest="blend" scale="1" zPosition="-3" />')
			content = next((self.getBox(x) for x in template.iter("widget") if x.get("name") == "content"), None)
			isSmall = bool(content) and content[0] > width // 5
			if isSmall:  # the picture has a frame for a small list
				parts.append(f'<eLabel position="0,{height * 52 // 720}" size="{width},{height - height * 52 // 720}" backgroundColor="#00161616" zPosition="-2" />')
		elif not self.hasPicture(template):  # the skin shows the TV behind its panels
			parts.append(f'<eLabel position="0,0" size="{width},{height}" backgroundColor="#30000000" zPosition="-3" />')
		for element in template:
			box = self.getBox(element)
			if element.tag == "panel" and element.get("name", "").endswith(("clockpanel", "TemplateBaseScreen")):
				parts.append(tostring(element, encoding="unicode"))
			elif box and box[1] + box[3] <= height * 105 // 1080 and element.get("name") is None:
				isTitle = element.get("source") == "Title"
				if isTitle or (element.get("text") and len(element.get("text")) > 1 and not any(x.get("source") == "Title" for x in template)):
					left, top = (width // 43, height // 60) if isSmall else (max(box[0], width // 96), box[1])
					parts.append(f'<widget source="Title" render="Label" position="{left},{top}" size="{width // 2 - left},{box[3]}" font="{element.get("font")}" foregroundColor="{element.get("foregroundColor", self.WHITE)}" backgroundColor="{element.get("backgroundColor", self.background)}" transparent="1" valign="center" noWrap="1" zPosition="4" />')
				elif element.tag != "ePixmap" or box[2] < width:
					parts.append(tostring(element, encoding="unicode"))
		return parts

	def getKeys(self, keys, right):
		"""@param right: where the pictures of the other keys end"""
		pictures = getGuiElements() if self.getTemplate() is not None else {}
		parts = []
		start, step, size = (40, 205, 14) if len(keys) > 3 else (60, 290, 18)  # small letters stand in two lines
		for index, name in enumerate(x for x in self.KEYS if x in keys):
			left = start + index * step
			whenUsed = '<convert type="ConditionalShowHide" /></widget>'
			if f"key_{name}" in pictures:
				parts.append(f'<widget source="key_{name}" render="Pixmap" pixmap="{pictures[f"key_{name}"]}" position="{left},688" size="20,27" alphatest="blend" scale="1" zPosition="5">{whenUsed}')
			else:
				parts.append(f'<widget source="key_{name}" render="FixedLabel" text=" " position="{left},690" size="20,22" font="Regular;18" backgroundColor="{self.KEY_COLORS[name]}" zPosition="5">{whenUsed}')
			parts.append(f'<widget source="key_{name}" render="Label" position="{left + 28},682" size="{step - 34},38" font="{self.font};{size}" foregroundColor="{self.WHITE}" backgroundColor="{self.background}" transparent="1" valign="center" zPosition="5" />')
		left = start + len(keys) * step + 10
		parts.append(f'<widget name="keys" position="{left},690" size="{right - left},22" alphatest="blend" zPosition="5" />')
		return "\n\t\t".join(parts)

	def scale(self, body, factor):
		def scaleValue(match):
			return f'{match[1]}="{",".join(str(round(int(x) * factor)) for x in match[2].split(","))}"'

		body = sub(r'\b(position|size|itemHeight)="([0-9,]+)"', scaleValue, body)
		body = sub(r'\bfont="([^";]+); ?([0-9]+)"', lambda x: f'font="{x[1]};{round(int(x[2]) * factor)}"', body)
		# and in the template of a list
		body = sub(r'\b(pos|size) = \(([0-9]+), ([0-9]+)\)', lambda x: f"{x[1]} = ({round(int(x[2]) * factor)}, {round(int(x[3]) * factor)})", body)
		return sub(r'(gFont\("[^"]+", |"itemHeight": )([0-9]+)', lambda x: f"{x[1]}{round(int(x[2]) * factor)}", body)

	def build(self, name, body, keys=(), right=1250):
		"""@param body: xml of the elements, written after read()"""
		body = f"{body}\n\t\t{self.getKeys(keys, right)}"
		template = self.getTemplate()
		if template is None:
			width, height = 1280, 720
			frame = [f'<widget source="Title" render="Label" position="30,12" size="900,36" font="Regular;26" foregroundColor="{self.WHITE}" backgroundColor="{self.background}" valign="center" />', f'<widget source="global.CurrentTime" render="Label" position="1050,12" size="200,36" font="Regular;26" foregroundColor="{self.WHITE}" backgroundColor="{self.background}" halign="right" valign="center"><convert type="ClockToText">Default</convert></widget>']
			color = self.background
		else:
			width, height = [int(x) for x in template.get("size").split(",")]
			frame = self.getFrame(template, width, height)
			color = template.get("backgroundColor", self.background)
			body = self.scale(body, height / 720)
		rows = "\n\t\t".join(x.strip() for x in frame)
		return f"""
	<screen name="{name}" position="0,0" size="{width},{height}" flags="wfNoBorder" backgroundColor="{color}" resolution="{width},{height}">
		{rows}
		{body}
	</screen>"""


skinLook = SkinLook()
