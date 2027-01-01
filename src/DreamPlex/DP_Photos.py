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
from os.path import exists, join

from enigma import ePicLoad, eTimer, getDesktop

from Components.ActionMap import ActionMap
from Components.config import config
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from Components.Sources.StaticText import StaticText
from Screens.Screen import Screen

from . import _
from .DP_KeyStrip import ShowsKeys
from .DP_SkinLook import skinLook
from .DPH_Common import downloadToFile, isScreenClosed, pictureFit, runInThread
from .DPH_ScreenHelper import ShowsServerName
from .DPH_Singleton import Singleton


class PhotoAlbum:
	"""What the server has in a folder of a library with photos."""

	def __init__(self, plexInstance, url):
		self.plexInstance = plexInstance
		self.url = url
		self.server = plexInstance.getServerFromURL(url)

	def load(self):
		"""@return: list of (text, url of an album or None, path of a photo or None)"""
		return self.plexInstance.getPhotos(self.url)

	def getPhotoUrl(self, path, width, height):
		return self.plexInstance.getPhotoUrl(self.server, path, width, height)

	def getHeaders(self):
		return self.plexInstance.get_hTokenForServer(self.server) or {}


class DPS_Photos(ShowsServerName, ShowsKeys, Screen):
	"""
	Albums and photos of a library.

	For skinners: "Title", "key_red" (StaticText), "menu" (list), "status"
	(Label, says why the list is empty).
	"""

	ALLOW_SUSPEND = True  # OpenViX: else the power key does nothing in here

	def buildSkin(self):
		skinLook.read()
		look = f'font="{skinLook.font};24" foregroundColor="{skinLook.grey}" backgroundColor="{skinLook.background}" transparent="1"'
		return skinLook.build("DPS_Photos", f"""<widget name="menu" position="30,70" size="1220,595" {look} itemHeight="35" foregroundColorSelected="#00ffffff" backgroundColorSelected="{skinLook.selected}" scrollbarMode="showOnDemand" />
		<widget name="status" position="30,70" size="1220,595" {look} halign="center" valign="center" zPosition="1" />""", ("red", ))

	def __init__(self, session, entryData):
		self.skin = self.buildSkin()
		Screen.__init__(self, session)
		self.initKeys()
		self.setTitle(entryData.get("title") or _("Pictures"))
		self["menu"] = MenuList([])
		self["status"] = Label("")
		self["key_red"] = StaticText(_("Close"))
		self["actions"] = ActionMap(["OkCancelActions", "ColorActions"], {
			"ok": self.keyOk,
			"cancel": self.keyCancel,
			"red": self.close
		}, -1)
		self.path = []  # the albums above this one, with the cursor in them
		self.album = None
		self.entries = []
		self.firstUrl = entryData["contentUrl"]
		self.onFirstExecBegin.append(self.openFirstAlbum)  # enigma2 takes only methods there, no lambda

	def openFirstAlbum(self):
		self.openAlbum(self.firstUrl)

	def openAlbum(self, url, index=0):
		self.album = album = PhotoAlbum(Singleton().getPlexInstance(), url)
		self.entries = []
		self["menu"].setList([])
		self["status"].setText(_("Loading..."))
		runInThread(album.load, lambda entries, error: self.onAlbum(album, index, entries, error), screen=self)

	def onAlbum(self, album, index, entries, error):
		if album is self.album:  # else another one was opened meanwhile
			self.entries = entries or []
			self["menu"].setList([x[0] for x in self.entries])
			if self.entries:
				self["status"].setText("")
				self["menu"].moveToIndex(index)
			else:
				self["status"].setText(str(error or album.plexInstance.getLastErrorMessage() or _("No data in this section!")))

	def keyOk(self):
		index = self["menu"].getSelectedIndex()
		if index < len(self.entries):
			url = self.entries[index][1]
			if url:
				self.path.append((self.album.url, index))
				self.openAlbum(url)
			else:
				photos = [x for x in self.entries if x[2]]
				self.session.openWithCallback(self.onPhotoClosed, DPS_Photo, self.album, photos, photos.index(self.entries[index]))

	def onPhotoClosed(self, photo=None):
		if photo in self.entries:
			self["menu"].moveToIndex(self.entries.index(photo))

	def keyCancel(self):
		if self.path:
			self.openAlbum(*self.path.pop())
		else:
			self.close()


class DPS_Photo(Screen):
	"""
	One photo on the whole screen: left and right for the others, OK or play
	starts and stops the slide show.

	For skinners: "picture" (Pixmap), "text" (Label, name and number).
	"""

	ALLOW_SUSPEND = True  # OpenViX: else the power key does nothing in here

	skin = """
	<screen name="DPS_Photo" position="0,0" size="1280,720" flags="wfNoBorder" backgroundColor="#00000000" resolution="1280,720">
		<widget name="picture" position="0,0" size="1280,720" zPosition="1" />
		<widget name="text" position="20,670" size="1240,35" font="Regular;20" foregroundColor="#00ffffff" backgroundColor="#00000000" borderColor="#00000000" borderWidth="2" transparent="1" zPosition="2" />
	</screen>"""

	KEEP = 8  # files, a slide show would fill the disk with a whole album

	def __init__(self, session, album, photos, index):
		Screen.__init__(self, session)
		self.album = album
		self.photos = photos
		self.index = index
		self.isRunning = False
		self.wanted = None  # the file that is to be shown
		self.loaded = None  # the file that is there
		self.decoding = None  # the file ePicLoad is busy with
		self.files = []
		self["picture"] = Pixmap()
		self["text"] = Label("")
		self["actions"] = ActionMap(["OkCancelActions", "DirectionActions", "MediaPlayerActions"], {
			"ok": self.toggleShow,
			"play": self.toggleShow,
			"pause": self.toggleShow,
			"stop": self.keyCancel,
			"cancel": self.keyCancel,
			"left": self.previousPhoto,
			"right": self.nextPhoto
		}, -1)
		self.timer = eTimer()
		self.timer.callback.append(self.nextPhoto)
		self.picload = ePicLoad()
		self.picload.PictureData.get().append(self.onDecoded)
		self.onLayoutFinish.append(self.showPhoto)
		self.onClose.append(self.cleanUp)

	def showPhoto(self):
		title, _url, path = self.photos[self.index]
		self["text"].setText(f"{title}  {self.index + 1}/{len(self.photos)}")
		self.timer.stop()
		target = join(config.plugins.dreamplex.playerTempPath.value, f"dreamplex_photo_{self.index}.jpg")
		self.wanted = target
		if exists(target) and target in self.files:
			self.onLoaded(target, None)
		else:
			size = getDesktop(0).size()
			if target not in self.files:
				self.files.append(target)
			while len(self.files) > self.KEEP:
				self.removeFile(self.files.pop(0))
			downloadToFile(self.album.getPhotoUrl(path, size.width(), size.height()), target, self.album.getHeaders(), self.onDownloaded)

	def onDownloaded(self, target, error):
		if isScreenClosed(self) or target not in self.files:  # nobody else would remove it
			self.removeFile(target)
		else:
			self.onLoaded(target, error)

	def removeFile(self, name):
		if exists(name):
			remove(name)

	def onLoaded(self, target, error):
		if target == self.wanted:
			if error is None:
				self.loaded = target
				self.decode()
			else:
				self["text"].setText(_("Error:") + f" {error}")
				self.startTimer()

	def decode(self):
		"""One after the other: a second one would be refused, and the first one would not say when it is ready."""
		if self.decoding is None and self.loaded == self.wanted:
			size = self["picture"].instance.size()
			self.picload.setPara(pictureFit.getPara(self.loaded, size.width(), size.height()))
			self.decoding = self.loaded
			if self.picload.startDecode(self.loaded) != 0:  # refused
				self.onDecoded()

	def onDecoded(self, info=None):
		decoded, self.decoding = self.decoding, None
		picture = self.picload.getData()
		if decoded == self.wanted:
			self["picture"].instance.setPixmap(picture)  # none: not the one before under this name
			if picture is None:
				self["text"].setText(_("Error:") + " " + _("This picture cannot be shown."))
			self.startTimer()
		else:  # another one was chosen meanwhile
			self.decode()

	def startTimer(self):
		if self.isRunning:
			self.timer.start(int(config.plugins.dreamplex.photoSeconds.value) * 1000, True)

	def toggleShow(self):
		self.isRunning = not self.isRunning
		if self.isRunning:
			self.startTimer()
		else:
			self.timer.stop()

	def nextPhoto(self):
		self.index = (self.index + 1) % len(self.photos)
		self.showPhoto()

	def previousPhoto(self):
		self.index = (self.index - 1) % len(self.photos)
		self.showPhoto()

	def keyCancel(self):
		self.close(self.photos[self.index])

	def cleanUp(self):
		self.timer.stop()
		self.picload.PictureData.get().remove(self.onDecoded)
		for name in self.files:
			self.removeFile(name)
