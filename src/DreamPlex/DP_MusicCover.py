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

from os.path import exists, join
from random import randint

from enigma import ePicLoad, ePoint, eTimer, getDesktop

from Components.config import config
from Components.Label import Label
from Components.Pixmap import Pixmap
from Screens.Screen import Screen

from .DPH_Common import downloadToFile, getSizedUrl, pictureFit


class DPS_MusicCover(Screen):
	"""
	The cover, the song, the artist and the album over a black screen. Every
	half minute they go to another place, so that nothing is burned into the
	television.

	For skinners: "cover" (Pixmap), "song", "artist" and "album" (Label) are
	moved together, the position of the skin is the place inside this block.
	The screen ends where the clock and the bar of DPS_MusicPlayer are: that
	one is as large as the television and would hide what is below it. While
	a menu is open, it is hidden.
	"""

	INTERVAL = 30000  # ms
	COVER = 400
	TOP, HEIGHT = 50, 460  # all numbers are for a television of 1280x720
	PLACES = (40, 160), (6, 50)  # from left and from top

	def __init__(self, session):
		size = getDesktop(0).size()
		self.factor = size.height() / 720
		self.skin = self.buildSkin(size.width(), size.height())
		Screen.__init__(self, session)
		self["cover"] = Pixmap()
		for name in ("song", "artist", "album"):
			self[name] = Label("")
		self.offsets = {}
		self.wanted = None  # file of the cover that belongs to the song
		self.picload = ePicLoad()
		self.timer = eTimer()
		self.timer.callback.append(self.moveOn)
		self.onLayoutFinish.append(self.start)
		self.onClose.append(self.timer.stop)

	def buildSkin(self, width, height):
		def getBox(*values):
			left, top, wide, high = (int(x * self.factor) for x in values)
			return f'position="{left},{top}" size="{wide},{high}"'

		def getLabel(name, top, high, font, color):
			return f'<widget name="{name}" {getBox(self.COVER + 40, top, 640, high)} font="Regular;{int(font * self.factor)}" foregroundColor="{color}" backgroundColor="#00000000" transparent="1" halign="left" valign="center" />'

		return f"""
	<screen name="DPS_MusicCover" {getBox(0, self.TOP, 1280, self.HEIGHT)} zPosition="1" flags="wfNoBorder" backgroundColor="#00000000" resolution="{width},{height}">
		<widget name="cover" {getBox(0, 0, self.COVER, self.COVER)} />
		{getLabel("song", 90, 100, 36, "#00e0e0e0")}
		{getLabel("artist", 200, 44, 28, "#00b0b0b0")}
		{getLabel("album", 248, 40, 24, "#00808080")}
	</screen>"""

	def start(self):
		for name in ("cover", "song", "artist", "album"):
			position = self[name].instance.position()
			self.offsets[name] = position.x(), position.y()
		self.moveOn()
		self.timer.start(self.INTERVAL)

	def moveOn(self):
		left, top = (int(randint(*x) * self.factor) for x in self.PLACES)
		for name, (x, y) in self.offsets.items():
			self[name].instance.move(ePoint(left + x, top + y))

	def showSong(self, data, plex):
		"""@param data: entry of the list, as the server describes the song"""
		self["song"].setText(data.get("title", ""))
		self["artist"].setText(data.get("originalTitle") or data.get("grandparentTitle", ""))
		self["album"].setText(data.get("parentTitle", ""))
		address = data.get("parentThumb") or data.get("thumb", "")
		size = int(self.COVER * self.factor)
		number = data.get("parentRatingKey") if data.get("parentThumb") else data.get("ratingKey")
		wanted = join(config.plugins.dreamplex.mediafolderpath.value, f"{plex.getPicturePrefix()}_{number}_poster_{size}x{size}_v2.jpg")
		if wanted != self.wanted:
			self.wanted = wanted
			self["cover"].hide()
			if exists(wanted):
				self.onCover(wanted, None)
			elif address.startswith("http"):
				downloadToFile(getSizedUrl(address, size, size), wanted, plex.get_hTokenForServer(data["server"]), self.onCover, self)

	def onCover(self, target, error):
		if error is None and target == self.wanted:  # else there is another song by now
			size = int(self.COVER * self.factor)
			self.picload.setPara(pictureFit.getPara(target, size, size))
			self.picload.startDecode(target, 0, 0, False)
			picture = self.picload.getData()
			if picture is not None:
				self["cover"].instance.setPixmap(picture)
				self["cover"].show()
