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
from os.path import dirname, exists, join

from enigma import ePicLoad, ePoint, eSize, eTimer

from Components.ActionMap import ActionMap, HelpableActionMap
from Components.config import config
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from Components.ScrollLabel import ScrollLabel
from Components.Sources.StaticText import StaticText
from Screens.ChoiceBox import ChoiceBox
from Screens.HelpMenu import HelpableScreen
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen

from . import _, ngettext
from .DP_CleanUp import StoredFiles
from .DP_Display import ShowsOnDisplay
from .DP_KeyStrip import ShowsKeys
from .DP_MediaFacts import mediaFacts
from .DP_Memory import libraryMemory
from .DP_Players import players
from .DP_Shade import shade
from .DP_SkinLook import skinLook
from .DP_Theme import PlaysThemes
from .DP_ThreeD import threeD
from .DP_TitleMenu import TitleFunctions
from .DP_YouTube import youTube, YouTubeTrailer
from .DPH_Common import downloadToFile, durationToTime, fireAndForget, getSizedUrl, pictureFit, runInThread
from .DPH_ScreenHelper import DPH_Letters, DPH_MultiColorFunctions, ShowsServerName
from .DPH_Singleton import Singleton


class TitleTexts:
	"""The lines about a title, made of what the server sent. No enigma2 in here."""

	STATES = {"seen": "\u2713", "started": "\u25d0"}

	def getName(self, data):
		"""An episode in a mixed list says little without its show."""
		title = data.get("title", "")
		show = data.get("grandparentTitle", "")
		return f"{show} - {title}" if data.get("type") == "episode" and show else title

	def getInfo(self, data):
		parts = [str(data.get("year", ""))]
		if data.get("type") == "show":
			parts.append(ngettext("%d season", "%d seasons", self.getNumber(data, "childCount")) % self.getNumber(data, "childCount"))
			parts.append(ngettext("%d episode", "%d episodes", self.getNumber(data, "leafCount")) % self.getNumber(data, "leafCount"))
		elif self.getNumber(data, "duration"):
			parts.append(durationToTime(data["duration"]))
		if data.get("rating") or data.get("audienceRating"):
			parts.append("\u2605 " + str(data.get("rating") or data.get("audienceRating")))
		if data.get("userRating"):
			parts.append(_("My rating: %s") % f"{float(data['userRating']) / 2:g}/5")
		parts.append(data.get("contentRating", "").split("/")[-1])
		resolution, videoRange, sound = mediaFacts.getText((data.get("mediaDataArr") or [{}])[0])
		parts.append(f"{resolution} {videoRange}".strip())
		parts.append(_("not on this server") if data.get("tagType") == "Online" else "")
		parts.append("3D" if threeD.getMode(data) != threeD.OFF else "")
		parts.append(sound)
		parts.append(data.get("genre", ""))
		return "   ".join(x for x in parts if x)

	def getNumber(self, data, name):
		try:
			return int(data.get(name) or 0)
		except ValueError:
			return 0

	def getState(self, entry):
		return self.STATES.get(entry[3], "")

	def getPeople(self, data):
		lines = [(_("Director: %s"), data.get("director")), (_("Cast: %s"), data.get("cast"))]
		return "\n".join(text % value for text, value in lines if value)

	def getFullName(self, data):
		"""For a place that shows only this title."""
		return self.getName(data)


titleTexts = TitleTexts()


class PictureFiles:
	"""Where a picture comes from and under which name it is kept."""

	def getUrl(self, data, kind, width, height):
		url = data.get({"poster": "thumb", "banner": "banner"}.get(kind, "art"), "")
		if data.get("type") == "episode":  # their lists have the two the other way round
			url = data.get("parentThumb") or data.get("art", "") if kind == "poster" else data.get("thumb") or data.get("art", "")
		return getSizedUrl(url, width, height)

	def getFile(self, plexInstance, data, kind, width, height):
		"""The lists use the same names, so a poster of the same size is only loaded once."""
		return join(config.plugins.dreamplex.mediafolderpath.value, f"{plexInstance.getPicturePrefix()}_{data.get('ratingKey', 'temp')}_{kind}_{width}x{height}_v2.jpg")


pictureFiles = PictureFiles()


class PictureLoader:
	"""
	Pictures for several places of a screen: a few are loaded at a time and
	they are decoded one after the other. A new page forgets the old one.
	"""

	DOWNLOADS = 4

	def __init__(self, screen, onPicture):
		"""@param onPicture: callable(place, picture)"""
		self.screen = screen
		self.onPicture = onPicture
		self.waiting = []
		self.running = 0
		self.decoding = []
		self.current = None
		self.page = 0
		self.picload = ePicLoad()
		self.picload.PictureData.get().append(self.onDecoded)

	def clear(self):
		self.page += 1
		self.waiting = []
		self.decoding = []

	def close(self):
		"""
		The decoder has to go here, in the thread of the GUI. Left to the
		garbage collector it goes in the thread that happens to run then, and
		enigma2 can crash of that.
		"""
		self.clear()
		if self.picload is not None:
			self.picload.PictureData.get().remove(self.onDecoded)
		self.picload = self.onPicture = None

	def add(self, place, data, kind, width, height):
		url = pictureFiles.getUrl(data, kind, width, height)
		if url and self.picload is not None:
			self.waiting.append((self.page, place, url, pictureFiles.getFile(Singleton().getPlexInstance(), data, kind, width, height), width, height))
			self.next()

	def next(self):
		while self.waiting and self.running < self.DOWNLOADS:
			job = self.waiting.pop(0)
			page, _place, url, target = job[:4]
			if exists(target):
				self.decode(job)
			else:
				plexInstance = Singleton().getPlexInstance()
				headers = plexInstance.get_hTokenForServer(plexInstance.getServerFromURL(url)) or {}
				self.running += 1
				downloadToFile(url, target, headers, lambda name, error, job=job: self.onLoaded(job, error), screen=self.screen)

	def onLoaded(self, job, error):
		self.running -= 1
		if error is None and job[0] == self.page:
			self.decode(job)
		self.next()

	def decode(self, job):
		self.decoding.append(job)
		if self.current is None:
			self.decodeNext()

	def decodeNext(self):
		self.current = self.decoding.pop(0) if self.decoding else None
		if self.current is not None:
			target, width, height = self.current[3:]
			self.picload.setPara(pictureFit.getPara(target, width, height))
			if self.picload.startDecode(target) != 0:
				self.decodeNext()

	def onDecoded(self, info=None):
		picture = self.picload.getData()
		job = self.current
		if job is not None and job[0] == self.page and picture is not None:
			self.onPicture(job[1], picture)
		self.decodeNext()


class PlaysTitles:
	"""What the wall and the page of a title have in common: starting the player."""

	autoPlayMode = False  # goes on with the next title of the wall
	resumeMode = True
	playbackMode = None  # as the server is set
	wall = None  # the page of a title was opened from

	def play(self, entries, index, libraryName, resume=False, extra=False, wantedPlayer=None):
		from .DP_Player import DP_Player  # loads the whole info bar of enigma2, so only when something is played
		serverConfig = Singleton().getPlexInstance().g_serverConfig
		playbackMode = "0" if extra else self.playbackMode or serverConfig.playbackType.value
		if self.wall is not None and self.autoPlayMode and not extra and len(entries) == 1:
			titles = [x for x in self.wall.entries if x[1].get("tagType") == "Video"]
			index = next((number for number, x in enumerate(titles) if x[1].get("ratingKey") == entries[0][1].get("ratingKey")), None)
			entries, index = (entries, 0) if index is None else (entries + titles[index + 1:], 0)
		self.session.openWithCallback(self.onPlayerClosed, DP_Player, entries, index, libraryName, not extra and len(entries) > 1, False, playbackMode, forceResume=resume, isExtraData=extra, wantedPlayer=wantedPlayer)

	def onPlayerClosed(self, answer=None):
		if answer and answer[0]:  # left while the title goes on, which only the lists can show
			self.session.nav.stopService()
		libraryMemory.forgetSavedLists()
		self.afterPlayer()
		similarTitles.offer(self, answer)

	def afterPlayer(self):
		"""Each screen shows on its own what has changed."""

	def fetchState(self, entry):
		"""@return: the entry with what the server knows now about seen and where to resume"""
		plexInstance = Singleton().getPlexInstance()
		data = entry[1]
		titles = plexInstance.getTitle(data["server"], data["ratingKey"])[0]
		if titles:
			fresh = titles[0]
			data = dict(data, viewOffset=fresh[1].get("viewOffset", 0), viewCount=fresh[1].get("viewCount", 0))
			entry = (entry[0], data, entry[2], fresh[3]) + entry[4:]
		return entry

	def getWatchedName(self, entry):
		"""@return: what the key does"""
		return _("set 'Unseen'") if entry and entry[3] == "seen" else _("set 'Seen'")

	def setWatched(self, entry, isWatched):
		request = entry[2]["watchedURL" if isWatched else "unwatchURL"]
		fireAndForget(lambda: Singleton().getPlexInstance().send(request))
		libraryMemory.forgetSavedLists()
		entry[1]["viewCount"] = int(isWatched)
		entry[1]["viewOffset"] = 0
		return entry[:3] + ("seen" if isWatched else "unseen",) + entry[4:]


class DPS_PosterWall(ShowsServerName, ShowsKeys, ShowsOnDisplay, Screen, HelpableScreen, DPH_MultiColorFunctions, DPH_Letters, PlaysTitles, TitleFunctions, PlaysThemes):
	"""
	The titles of a library as a wall of posters.

	For skinners: "Title"; for each of the places "poster0" ...
	(Pixmap), "name0" ... (Label, shown as long as there is no picture) and
	"state0" ... (Label, one character: watched or started); "frame" (Label,
	moves behind the selected poster and is larger by FRAME on each side),
	"title", "info", "summary", "position", "status" (Label), "key_red" and
	"key_green", "key_yellow", "key_blue" (StaticText); "ground" (Pixmap, the
	whole page behind all others) gets the colours of the title, if that is
	switched on; "L1" ... "L3" (MultiColorLabel, which functions the colour keys
	have). The names of the screen
	are DPS_PosterWall and the one with the size, which counts first:
	DPS_PosterWallSmall (13 x 3 places), DPS_PosterWallNormal (9 x 2),
	DPS_PosterWallLarge (6 x 2); the banners are DPS_BannerWall (3 x 5).
	"""

	ALLOW_SUSPEND = True  # OpenViX: else the power key does nothing in here

	firstFunctionLevel = "1"  # of the next view, see DP_View
	functions = None  # a closed screen has none
	KIND = "poster"
	# columns, rows, size of a place, height of the area with the places
	SIZES = {"Small": (13, 3, 80, 120, 400), "Normal": (9, 2, 122, 183, 400), "Large": (6, 2, 164, 246, 520)}
	GAP = 15
	FRAME = 4
	GROUND_OF = shade.POSTERS
	DELAY = 300  # ms, not for each title that is passed on the way

	@classmethod
	def getLayout(cls):
		size = str(config.plugins.dreamplex.coverSize.value)
		return f"DPS_PosterWall{size}", cls.SIZES[size]

	def buildSkin(self):
		skinLook.read()
		font, highlight, grey, background = skinLook.font, skinLook.highlight, skinLook.grey, skinLook.background
		places = []
		left = (1280 - self.columns * (self.width + self.GAP) + self.GAP) // 2
		step = (self.areaHeight + self.GAP) // self.rows
		below = 66 + self.areaHeight
		for index in range(self.columns * self.rows):
			x, y = left + index % self.columns * (self.width + self.GAP), 66 + index // self.columns * step
			places.append(f"""
		<widget name="name{index}" position="{x},{y}" size="{self.width},{self.height}" font="{font};18" backgroundColor="#00303030" foregroundColor="#00ffffff" halign="center" valign="center" zPosition="1" />
		<widget name="poster{index}" position="{x},{y}" size="{self.width},{self.height}" scale="1" zPosition="2" />
		<widget name="state{index}" position="{x + self.width - 28},{y}" size="28,28" font="Regular;20" backgroundColor="#00000000" foregroundColor="{highlight}" halign="center" valign="center" zPosition="3" />""")
		# with large pictures there is no room for it
		summary = f"""
		<widget name="summary" position="30,{below + 66}" size="1220,{616 - below}" font="{font};20" foregroundColor="{grey}" backgroundColor="{background}" transparent="1" />""" if below < 556 else ""
		return skinLook.build("DPS_PosterWall", f"""{self.getGround()}<widget name="status" position="30,66" size="1220,{self.areaHeight - 17}" font="{font};26" foregroundColor="#00ffffff" backgroundColor="{background}" transparent="1" halign="center" valign="center" zPosition="5" />
		<widget name="frame" position="{left - self.FRAME},{66 - self.FRAME}" size="{self.width + 2 * self.FRAME},{self.height + 2 * self.FRAME}" backgroundColor="{highlight}" zPosition="0" />{"".join(places)}
		<widget name="title" position="30,{below}" size="1070,34" font="{font};27" foregroundColor="{highlight}" backgroundColor="{background}" transparent="1" valign="center" noWrap="1" />
		<widget name="position" position="1110,{below}" size="140,34" font="{font};22" foregroundColor="{grey}" backgroundColor="{background}" transparent="1" halign="right" valign="center" />
		<widget name="info" position="30,{below + 34}" size="1220,30" font="Regular;20" foregroundColor="#00ffffff" backgroundColor="{background}" transparent="1" valign="center" noWrap="1" />{summary}{self.getLevels()}""", ("red", "green", "yellow", "blue"), 1214)

	def __init__(self, session, libraryName, loadLibrary, title="", isLibrary=True):
		"""@param loadLibrary: callable without arguments, gives the list and its header"""
		name, layout = self.getLayout()
		self.columns, self.rows, self.width, self.height, self.areaHeight = layout
		self.skin = self.buildSkin()
		Screen.__init__(self, session)
		self.initKeys()
		HelpableScreen.__init__(self)
		self.initDisplay()
		self.skinName = [name, "DPS_PosterWall"] if name.startswith("DPS_PosterWall") else [name]
		self.isLibrary = isLibrary  # else what a title of it holds, a collection
		self.libraryName = libraryName
		self.loadLibrary = loadLibrary
		self.wall = self
		self.setTitle(title or _("Poster wall"))
		self.entries = []
		self.index = 0
		self.page = -1
		self.places = self.columns * self.rows
		for index in range(self.places):
			self[f"name{index}"] = Label("")
			self[f"poster{index}"] = Pixmap()
			self[f"state{index}"] = Label("")
		for name in ("frame", "title", "info", "summary", "position", "status"):
			self[name] = Label("")
		self["ground"] = Pixmap()
		self.groundTimer = eTimer()
		self.groundTimer.callback.append(self.showGround)
		self.onClose.append(self.groundTimer.stop)
		self.onClose.append(self.leaveTheme)
		for name in ("red", "green", "yellow", "blue"):
			self[f"key_{name}"] = StaticText("")
		DPH_Letters.__init__(self)
		self.setMultiLevelElements(levels=3)
		# as in the lists: number of the level: colour: name and function
		self.functions = {
			"1": {"red": (self.getPlayModeName, self.togglePlayMode), "green": (self.getResumeModeName, self.toggleResumeMode), "yellow": (lambda: self.getWatchedName(self.entries[self.index] if self.entries else None), self.keyWatched), "blue": (self.getPlaybackModeName, self.togglePlaybackMode)},
			"2": {"blue": (_("show 'Details'"), self.keyOk)},
			"3": {"red": (_("Server Settings"), self.showServerSettings), "green": (_("Settings"), self.showGeneralSettings), "yellow": (_("delete Media"), self.keyDeletePictures)}
		}
		if isLibrary:  # what a title holds has one view and nothing to refresh
			self.functions["2"].update({"red": (_("Other view"), self.keyView), "yellow": (_("refresh Library"), self.keyRefresh)})
		self.playbackMode = str(Singleton().getPlexInstance().g_serverConfig.playbackType.value)
		self["actions"] = HelpableActionMap(self, ["OkCancelActions", "ColorActions", "DirectionActions", "MenuActions", "DPS_Wall"], {
			"ok": (self.keyOk, _("Open the selected entry")),
			"cancel": (self.keyCancel, _("Back")),
			**{x: (lambda color=x: self.keyColor(color), _("What stands beside this colour")) for x in ("red", "green", "yellow", "blue")},
			"menu": (self.keyMenu, _("Menu of the title")),
			"info": (self.keyOk, _("show 'Details'")),
			"play": (self.keyPlay, _("Play")),
			"left": (lambda: self.move(-1), None),
			"right": (lambda: self.move(1), None),
			"up": (lambda: self.move(-self.columns), None),
			"down": (lambda: self.move(self.columns), None),
			"levelNext": (lambda: self.changeLevel(1), _("Other functions of the colour keys")),
			"levelPrevious": (lambda: self.changeLevel(-1), None),
			"pageUp": (lambda: self.move(-self.places), _("Previous page")),
			"pageDown": (lambda: self.move(self.places), _("Next page"))
		}, -1)
		self.pictures = PictureLoader(self, self.showPicture)
		self.onLayoutFinish.append(self.showFirstLevel)
		self.onLayoutFinish.append(self.reload)
		self.onLayoutFinish.append(self.showWholeSummary)  # enigma2 takes only methods there, no lambda
		self.onClose.append(self.pictures.close)

	def showWholeSummary(self):
		skinLook.showWholeLines(self["summary"], 20)

	def getLevels(self):
		"""Also the letter of a number key, in the middle of the screen."""
		popup = f"""
		<widget name="number_key_popup" position="605,325" size="70,70" font="{skinLook.font};48" foregroundColor="{skinLook.highlight}" backgroundColor="#00101010" halign="center" valign="center" zPosition="20" />"""
		return popup + "".join(f"""
		<widget name="L{x}" position="{1210 + x * 14},687" size="14,27" font="{skinLook.font};17" backgroundColor="{skinLook.background}" transparent="1" halign="center" valign="center" zPosition="6" />""" for x in range(1, 4))

	def showFirstLevel(self):
		self.showLevel(self.firstFunctionLevel if self.isLibrary else "1")

	def showLevel(self, level):
		self.setLevelActive(level)
		self.showKeyNames()

	def getFooterKeys(self):
		keys = ["digits", "channel", "scroll", "exit"]
		if self.entries:
			keys += ["ok", "menu", "info"]
			if self.entries[self.index][1].get("tagType") == "Video":
				keys.append("play")
		return keys

	def showKeyNames(self):
		self.showKeys()
		for name in ("red", "green", "yellow", "blue"):
			text = self.functions[self.currentFunctionLevel].get(name, ("", ))[0]
			self[f"key_{name}"].setText(text() if callable(text) else text)

	def keyColor(self, name):
		function = self.functions[self.currentFunctionLevel].get(name)
		if function is not None:
			function[1]()
			if self.functions is not None:
				self.showKeyNames()

	# the modes of the lists, the page of a title takes them over

	def getPlayModeName(self):
		return _("playmode 'multi'") if self.autoPlayMode else _("playmode 'single'")

	def togglePlayMode(self):
		self.autoPlayMode = not self.autoPlayMode

	def getResumeModeName(self):
		return _("resume 'On'") if self.resumeMode else _("resume 'Off'")

	def toggleResumeMode(self):
		self.resumeMode = not self.resumeMode

	def getPlaybackModeName(self):
		return _("playback mode '%s'") % {"0": _("Streamed"), "1": _("Transcoded"), "2": _("Direct Local")}[self.playbackMode]

	def togglePlaybackMode(self):
		self.playbackMode = str((int(self.playbackMode) + 1) % 3)

	def changeLevel(self, step):
		self.showLevel(str((int(self.currentFunctionLevel) - 1 + step) % 3 + 1))

	def keyRefresh(self):
		"""The server looks for new files, the pictures are loaded again."""
		if self.entries:
			request = (self.entries[0][2] or {}).get("libraryRefreshURL")
			if request:
				fireAndForget(lambda: Singleton().getPlexInstance().send(request))
			prefix = Singleton().getPlexInstance().getPicturePrefix()
			ratingKeys = [x[1]["ratingKey"] for x in self.entries if "ratingKey" in x[1]]
			self["status"].setText(_("Loading..."))
			self["status"].show()

			def work():
				StoredFiles(config.plugins.dreamplex.mediafolderpath.value, config.plugins.dreamplex.cachefolderpath.value).forgetTitles(prefix, ratingKeys)
				return self.loadLibrary(forceUpdate=True)

			runInThread(work, self.onLibrary, screen=self)

	def keyDeletePictures(self):
		"""Of the selected title, they are loaded again at once."""
		if self.entries:
			prefix = Singleton().getPlexInstance().getPicturePrefix()
			StoredFiles(config.plugins.dreamplex.mediafolderpath.value, config.plugins.dreamplex.cachefolderpath.value).forgetTitles(prefix, [self.entries[self.index][1].get("ratingKey")])
			self.page = -1
			self.select(self.index)

	def showServerSettings(self):
		from .DP_Server import DPS_Server  # only for those who change something
		self.session.open(DPS_Server)

	def showGeneralSettings(self):
		from .DP_Settings import DPS_Settings  # only for those who change something
		self.session.open(DPS_Settings)

	def getGround(self):
		return """<widget name="ground" position="0,0" size="1280,720" alphatest="blend" scale="1" zPosition="-1" />
		""" if shade.isOn(self.GROUND_OF) else ""

	def showGround(self):
		shade.show(self["ground"], self.entries[self.index][1] if self.entries else None, self.GROUND_OF)

	def remember(self):
		if self.isLibrary:
			if self.entries:
				libraryMemory.setTitle(self.entries[self.index])
			libraryMemory.save()

	def reload(self):
		if not self.entries:
			self["frame"].hide()
			self["status"].setText(_("Loading..."))
		runInThread(self.loadLibrary, self.onLibrary, screen=self)

	def onLibrary(self, library, error):
		self.entries = list(library[0]) if library else []
		if self.entries:
			self["status"].hide()
			self["frame"].show()
			self.page = -1
			if self.isLibrary and not self.index:
				self.index = libraryMemory.getIndex(self.entries)
			self.select(min(self.index, len(self.entries) - 1))
		else:
			for index in range(self.places):
				self.clearPlace(index)
			self["frame"].hide()
			self["status"].setText(str(error or Singleton().getPlexInstance().getLastErrorMessage() or _("No data in this section!")))
			self["status"].show()

	def clearPlace(self, index):
		for name in ("name", "poster", "state"):
			self[f"{name}{index}"].hide()

	def move(self, step):
		if self.entries:
			last = len(self.entries) - 1
			target = self.index + step
			if abs(step) == 1:  # over the ends to the other side
				target %= len(self.entries)
			elif target > last:
				target = last if self.index // self.columns < last // self.columns else self.index
			elif target < 0:
				target = self.index % self.columns if self.index >= self.columns else self.index
			self.select(target)

	def jumpToLetter(self, digit):
		index = self.findLetter(digit, [x[1].get("titleSort") or x[0] for x in self.entries], self.index)
		if index is not None:
			self.select(index)

	def select(self, index):
		self.index = index
		if index // self.places != self.page:
			self.page = index // self.places
			self.showPage()
		place = index % self.places
		if self["frame"].skinAttributes:
			position = self[f"poster{place}"].instance.position()
			size, poster = self["frame"].instance.size(), self[f"poster{place}"].instance.size()
			self["frame"].instance.move(ePoint(position.x() - (size.width() - poster.width()) // 2, position.y() - (size.height() - poster.height()) // 2))
		data = self.entries[index][1]
		self["title"].setText(titleTexts.getName(data))
		self["info"].setText(titleTexts.getInfo(data))
		self["summary"].setText(data.get("summary") or data.get("parentSummary", ""))
		self["position"].setText(f"{index + 1}/{len(self.entries)}")
		self.showOnDisplay(data)
		self.showKeyNames()  # watched or not
		self.startGround()
		if self.isLibrary:  # else the music of the screen before goes on
			self.followTheme()

	def getThemeData(self):
		return self.entries[self.index][1] if self.entries else {}

	def startGround(self):
		"""Not for each title that is passed on the way."""
		if shade.isOn(self.GROUND_OF):
			self.groundTimer.start(self.DELAY, True)

	def showPage(self):
		self.pictures.clear()
		first = self.page * self.places
		for place in range(self.places):
			self.clearPlace(place)
			if first + place < len(self.entries):
				entry = self.entries[first + place]
				self[f"name{place}"].setText(titleTexts.getName(entry[1]))
				self[f"name{place}"].show()
				self.showState(place, entry)
				size = self.getPosterSize(place)
				self.pictures.add(place, entry[1], self.KIND, size.width(), size.height())

	def showState(self, place, entry):
		state = titleTexts.getState(entry)
		self[f"state{place}"].setText(state)
		if state:
			self[f"state{place}"].show()
		else:
			self[f"state{place}"].hide()

	def getPosterSize(self, place):
		instance = self[f"poster{place}"].instance
		return instance.size() if instance is not None else eSize(self.width, self.height)

	def showPicture(self, place, picture):
		self[f"poster{place}"].instance.setPixmap(picture)
		self[f"poster{place}"].show()

	def keyOk(self):
		if self.entries:
			entry = self.entries[self.index]
			data = entry[1]
			if data.get("type") == "track":
				tracks = [x for x in self.entries if x[1].get("type") == "track"]
				self.play(tracks, tracks.index(entry), "music")
			elif data.get("tagType") in ("Video", "Track") or data.get("type") in ("show", "season"):
				self.session.openWithCallback(self.onDetailsClosed, DPS_TitleDetails, entry, self.libraryName, self)
			elif data.get("tagType") == "Online":
				self.showResult(_("This title is on the watchlist, but not on this server."))
			else:  # a collection, a folder or music
				plexInstance = Singleton().getPlexInstance()
				read = plexInstance.getMusicTracks if data.get("type") == "album" else plexInstance.getMixedContentFromSection
				self.session.open(DPS_PosterWall, "mixed", lambda: read(entry[4]), entry[0], False)

	def afterPlayer(self):
		index = self.index
		entry = self.entries[index]
		runInThread(lambda: self.fetchState(entry), lambda fresh, error: self.replace(fresh) if fresh and index == self.index else None, screen=self)

	def onDetailsClosed(self, entry=None):
		if entry is not None and self.entries:
			self.replace(entry)
			if self.autoPlayMode:  # more than this one may have been played
				self.reload()

	def replace(self, entry):
		self.entries[self.index] = entry
		self.showState(self.index % self.places, entry)
		self.showKeyNames()

	def keyPlay(self):
		if self.entries and self.entries[self.index][1].get("tagType") == "Video":
			self.play([self.entries[self.index]], 0, self.libraryName, resume=self.resumeMode and self.entries[self.index][3] == "started")
		else:
			self.keyOk()

	def keyWatched(self):
		if self.entries and self.entries[self.index][2]:
			entry = self.entries[self.index]
			self.replace(self.setWatched(entry, entry[3] != "seen"))

	def keyMenu(self):
		if self.entries:
			self.openTitleMenu(self.entries[self.index])

	def onTitleChanged(self, entry):
		if self.entries and self.entries[self.index] is entry:
			self["info"].setText(titleTexts.getInfo(entry[1]))

	def keyView(self):
		if self.isLibrary:
			self.remember()
			self.close((1, ))  # DP_View.ON_CLOSED_CAUSE_CHANGE_VIEW

	def keyCancel(self):
		self.remember()
		self.close(None)


class DPS_BannerWall(DPS_PosterWall):
	"""Shows with their banners. For skinners: as DPS_PosterWall."""

	KIND = "banner"

	@classmethod
	def getLayout(cls):
		return "DPS_BannerWall", (3, 5, 396, 73, 440)


class DPS_CoverWall(DPS_PosterWall):
	"""
	The covers on the right, on the left all about the selected title.

	For skinners: as DPS_PosterWall with 5 x 3 places, and "backdrop" (Pixmap)
	and "people" (Label).
	"""

	GROUND_OF = shade.COVERS

	@classmethod
	def getLayout(cls):
		return "DPS_CoverWall", (5, 3, 114, 171, 543)

	def buildSkin(self):
		skinLook.read()
		font, highlight, grey, background = skinLook.font, skinLook.highlight, skinLook.grey, skinLook.background
		places = []
		for index in range(self.columns * self.rows):
			x, y = 620 + index % self.columns * (self.width + self.GAP), 66 + index // self.columns * (self.height + self.GAP)
			places.append(f"""
		<widget name="name{index}" position="{x},{y}" size="{self.width},{self.height}" font="{font};18" backgroundColor="#00303030" foregroundColor="#00ffffff" halign="center" valign="center" zPosition="1" />
		<widget name="poster{index}" position="{x},{y}" size="{self.width},{self.height}" scale="1" zPosition="2" />
		<widget name="state{index}" position="{x + self.width - 28},{y}" size="28,28" font="Regular;20" backgroundColor="#00000000" foregroundColor="{highlight}" halign="center" valign="center" zPosition="3" />""")
		return skinLook.build("DPS_CoverWall", f"""{self.getGround()}<widget name="status" position="620,66" size="630,543" font="{font};26" foregroundColor="#00ffffff" backgroundColor="{background}" transparent="1" halign="center" valign="center" zPosition="5" />
		<widget name="frame" position="{620 - self.FRAME},{66 - self.FRAME}" size="{self.width + 2 * self.FRAME},{self.height + 2 * self.FRAME}" backgroundColor="{highlight}" zPosition="0" />{"".join(places)}
		<widget name="backdrop" position="30,66" size="560,315" scale="1" zPosition="1" />
		<widget name="title" position="30,388" size="560,36" font="{font};27" foregroundColor="{highlight}" backgroundColor="{background}" transparent="1" valign="center" noWrap="1" />
		<widget name="info" position="30,424" size="560,30" font="Regular;18" foregroundColor="#00ffffff" backgroundColor="{background}" transparent="1" valign="center" noWrap="1" />
		<widget name="summary" position="30,458" size="560,150" font="{font};20" foregroundColor="{grey}" backgroundColor="{background}" transparent="1" />
		<widget name="people" position="30,616" size="1070,54" font="{font};18" foregroundColor="{grey}" backgroundColor="{background}" transparent="1" />
		<widget name="position" position="1110,616" size="140,30" font="{font};22" foregroundColor="{grey}" backgroundColor="{background}" transparent="1" halign="right" valign="center" />{self.getLevels()}""", ("red", "green", "yellow", "blue"), 1214)

	def __init__(self, session, libraryName, loadLibrary, title="", isLibrary=True):
		DPS_PosterWall.__init__(self, session, libraryName, loadLibrary, title or _("Details with covers"), isLibrary)
		self["people"] = Label("")
		self["backdrop"] = Pixmap()
		self.backdrops = PictureLoader(self, self.showBackdrop)
		self.backdropTimer = eTimer()
		self.backdropTimer.callback.append(self.loadBackdrop)
		self.onClose.append(self.backdropTimer.stop)
		self.onClose.append(self.backdrops.close)

	def select(self, index):
		DPS_PosterWall.select(self, index)
		self["people"].setText(titleTexts.getPeople(self.entries[index][1]))
		self.backdrops.clear()  # one that comes too late is of another title
		self["backdrop"].hide()
		self.backdropTimer.start(self.DELAY, True)

	def loadBackdrop(self):
		if self.entries:
			instance = self["backdrop"].instance
			size = instance.size() if instance is not None else eSize(560, 315)
			self.backdrops.add("backdrop", self.entries[self.index][1], "backdrop", size.width(), size.height())

	def showBackdrop(self, name, picture):
		self[name].instance.setPixmap(picture)
		self[name].show()


class DPS_StageWall(DPS_CoverWall):
	"""
	One row of covers, above it the selected title in front of its picture,
	like the apps for televisions.

	For skinners: as DPS_CoverWall with 8 places in one row. "ground" is clear
	where the picture is, which belongs in its upper right corner, 5/8 as wide
	and high. Both lie behind title, clock and keys of the skin.
	"""

	FRAME = 3
	GROUND_OF = shade.STAGE

	@classmethod
	def getLayout(cls):
		return "DPS_StageWall", (8, 1, 140, 210, 210)

	def buildSkin(self):
		skinLook.read()
		font, grey, background = skinLook.font, skinLook.grey, skinLook.background
		clear = f'backgroundColor="{background}" transparent="1"'
		places = []
		for index in range(self.columns):
			x, y = 27 + index * (self.width + self.GAP), 452
			places.append(f"""
		<widget name="name{index}" position="{x},{y}" size="{self.width},{self.height}" font="{font};18" backgroundColor="#00303030" foregroundColor="#00ffffff" halign="center" valign="center" zPosition="3" />
		<widget name="poster{index}" position="{x},{y}" size="{self.width},{self.height}" scale="1" zPosition="4" />
		<widget name="state{index}" position="{x + self.width - 28},{y}" size="28,28" font="Regular;20" backgroundColor="#00000000" foregroundColor="{skinLook.highlight}" halign="center" valign="center" zPosition="5" />""")
		return skinLook.build("DPS_StageWall", f"""<widget name="backdrop" position="480,0" size="800,450" scale="1" zPosition="-2" />
		<widget name="ground" position="0,0" size="1280,720" alphatest="blend" scale="1" zPosition="-1" />
		<widget name="status" position="27,452" size="1226,210" font="{font};26" foregroundColor="#00ffffff" {clear} halign="center" valign="center" zPosition="6" />
		<widget name="frame" position="{27 - self.FRAME},{452 - self.FRAME}" size="{self.width + 2 * self.FRAME},{self.height + 2 * self.FRAME}" backgroundColor="#00ffffff" zPosition="2" />{"".join(places)}
		<widget name="title" position="27,82" size="800,54" font="{font};38" foregroundColor="#00ffffff" {clear} valign="center" noWrap="1" zPosition="3" />
		<widget name="info" position="27,140" size="800,32" font="Regular;20" foregroundColor="#00ffffff" {clear} valign="center" noWrap="1" zPosition="3" />
		<widget name="summary" position="27,184" size="620,170" font="{font};20" foregroundColor="#00e4e8ee" {clear} zPosition="3" />
		<widget name="people" position="27,362" size="620,54" font="{font};18" foregroundColor="{grey}" {clear} zPosition="3" />
		<widget name="position" position="1110,416" size="143,30" font="{font};22" foregroundColor="#00ffffff" {clear} halign="right" valign="center" zPosition="3" />{self.getLevels()}""", ("red", "green", "yellow", "blue"), 1214)

	def __init__(self, session, libraryName, loadLibrary, title="", isLibrary=True):
		DPS_CoverWall.__init__(self, session, libraryName, loadLibrary, title or _("Large picture with covers"), isLibrary)
		self.onLayoutFinish.append(self.showPlainGround)

	def showPlainGround(self):
		shade.show(self["ground"], None, self.GROUND_OF)

	def startGround(self):
		"""It changes together with the picture."""

	def select(self, index):
		"""The picture of the title before stays until the new one is there: a dark flash at each step looks bad."""
		DPS_PosterWall.select(self, index)
		self["people"].setText(titleTexts.getPeople(self.entries[index][1]))
		self.backdrops.clear()
		self.backdropTimer.start(self.DELAY, True)

	def loadBackdrop(self):
		DPS_CoverWall.loadBackdrop(self)
		if self.entries and not self.entries[self.index][1].get("art"):
			self["backdrop"].hide()
			self.showGround()

	def showBackdrop(self, name, picture):
		self.showGround()
		DPS_CoverWall.showBackdrop(self, name, picture)


class DPS_TitleDetails(ShowsServerName, ShowsKeys, ShowsOnDisplay, Screen, HelpableScreen, PlaysTitles, TitleFunctions):
	"""
	All about a title. The tabs of a show are its seasons, those of a film are
	the ways to play it, the extras and similar titles.

	For skinners: "backdrop", "shade", "ground" and "poster" (Pixmap), "title", "info", "tagline",
	"summary", "people", "status" (Label), "tab0" ... "tab6" (Label, the
	selected one is "tabSelected", which moves in front of it), "list" (list),
	"key_red", "key_green", "key_yellow" (StaticText). "shade" is a fixed picture
	that makes the backdrop darker; "ground" has the colours of the backdrop and
	is clear where that is: in its upper right corner, half as wide and high.
	"""

	ALLOW_SUSPEND = True  # OpenViX: else the power key does nothing in here
	TABS_AT_ONCE = 7

	def buildSkin(self):
		skinLook.read()
		font, highlight, grey, background = skinLook.font, skinLook.highlight, skinLook.grey, skinLook.background
		dark = f'backgroundColor="{background}" transparent="1"'  # a text with a half transparent background shows the TV instead of the picture
		tabs = "".join(f"""
		<widget name="tab{index}" position="{30 + index * 174},370" size="170,36" font="{font};20" foregroundColor="#00ffffff" backgroundColor="#00303030" halign="center" valign="center" zPosition="2" />""" for index in range(self.TABS_AT_ONCE))
		isColored = shade.isOn(shade.TITLE)
		width = 700 if isColored else 1002  # beside the picture, which is brighter then
		pictures = """<widget name="backdrop" position="640,0" size="640,360" scale="1" zPosition="-2" />
		<widget name="ground" position="0,0" size="1280,720" alphatest="blend" scale="1" zPosition="-1" />""" if isColored else f"""<widget name="backdrop" position="720,60" size="530,298" scale="1" zPosition="0" />
		<widget name="shade" pixmap="{join(dirname(__file__), "shade.svg")}" position="720,60" size="530,298" alphatest="blend" scale="1" zPosition="1" />"""
		return skinLook.build("DPS_TitleDetails", f"""{pictures}
		<widget name="poster" position="30,60" size="198,298" scale="1" zPosition="1" />
		<widget name="title" position="248,60" size="1002,44" font="{font};32" foregroundColor="{highlight}" {dark} valign="center" noWrap="1" zPosition="2" />
		<widget name="info" position="248,104" size="1002,30" font="Regular;20" foregroundColor="#00ffffff" {dark} valign="center" noWrap="1" zPosition="2" />
		<widget name="tagline" position="248,134" size="1002,28" font="{font};20" foregroundColor="{grey}" {dark} valign="center" noWrap="1" zPosition="2" />
		<widget name="summary" position="248,162" size="{width},141" font="{font};20" foregroundColor="#00ffffff" {dark} zPosition="2" />
		<widget name="people" position="248,303" size="{width},55" font="{font};18" foregroundColor="{grey}" {dark} zPosition="2" />{tabs}
		<widget name="tabSelected" position="30,370" size="170,36" font="{font};20" foregroundColor="#00ffffff" backgroundColor="{skinLook.selected}" halign="center" valign="center" zPosition="3" />
		<widget name="list" position="30,415" size="1220,245" font="{font};22" itemHeight="35" foregroundColor="{grey}" backgroundColor="{background}" transparent="1" foregroundColorSelected="#00ffffff" backgroundColorSelected="{skinLook.selected}" scrollbarMode="showOnDemand" zPosition="1" />
		<widget name="status" position="30,415" size="1220,245" font="{font};22" foregroundColor="{grey}" backgroundColor="{background}" transparent="1" halign="center" valign="center" zPosition="2" />""", ("red", "green", "yellow"))

	footerKeys = ("ok", "play", "menu", "exit")

	def __init__(self, session, entry, libraryName, wall=None):
		if wall is not None:
			self.wall = wall
			self.autoPlayMode, self.resumeMode, self.playbackMode = wall.autoPlayMode, wall.resumeMode, wall.playbackMode
		self.skin = self.buildSkin()
		Screen.__init__(self, session)
		self.initKeys()
		HelpableScreen.__init__(self)
		self.initDisplay()
		self.displayData = entry[1]
		self.entry = entry
		self.libraryName = libraryName
		self.isShow = entry[1].get("type") == "show"
		self.setTitle(_(libraryName.capitalize()))  # the name of the title is on the page
		self.tabs = []  # (name, callable that loads the rows)
		self.tab = 0
		self.firstTab = 0
		self.rows = []  # (text, callable for OK, entry or None)
		self.request = None
		for name in ("title", "info", "tagline", "summary", "people", "status", "tabSelected"):
			self[name] = Label("")
		for index in range(self.TABS_AT_ONCE):
			self[f"tab{index}"] = Label("")
		self["backdrop"] = Pixmap()
		self["shade"] = Pixmap()  # makes the backdrop darker, the texts are in front of it
		self["shade"].hide()
		self["ground"] = Pixmap()
		self["poster"] = Pixmap()
		self["list"] = MenuList([])
		self["key_red"] = StaticText(_("Close"))
		self["key_green"] = StaticText(_("Play"))
		self["key_yellow"] = StaticText(self.getWatchedName(entry))
		self["actions"] = HelpableActionMap(self, ["OkCancelActions", "ColorActions", "DirectionActions", "MenuActions", "DPS_Wall"], {
			"ok": (self.keyOk, _("Open the selected entry")),
			"menu": (self.keyMenu, _("Menu of the title")),
			"play": (self.keyPlay, _("Play")),
			"cancel": (self.keyCancel, _("Back")),
			"red": (self.keyCancel, _("Back")),
			"green": (self.keyPlay, _("Play")),
			"yellow": (self.keyWatched, _("Watched")),
			"left": (lambda: self.changeTab(-1), _("Tab on the left")),
			"right": (lambda: self.changeTab(1), _("Tab on the right")),
			"up": (self["list"].up, None),
			"down": (self["list"].down, None)
		}, -1)
		self["list"].onSelectionChanged.append(self.showSelected)
		self.pictures = PictureLoader(self, self.showPicture)
		self.onLayoutFinish.append(self.start)
		self.onLayoutFinish.append(self.showWholeSummary)  # enigma2 takes only methods there, no lambda
		self.onClose.append(self.pictures.close)

	def showWholeSummary(self):
		skinLook.showWholeLines(self["summary"], 20)

	def start(self):
		self.showTexts(self.entry[1])
		shade.show(self["ground"], self.entry[1], shade.TITLE)
		for name, kind in (("poster", "poster"), ("backdrop", "backdrop")):
			size = self[name].instance.size()
			self.pictures.add(name, self.entry[1], kind, size.width(), size.height())
		if self.isShow:
			self.load(self.loadSeasons, self.onSeasons)
		elif self.entry[1].get("type") == "season":
			self.setTabs([(self.entry[0], lambda: self.loadEpisodes(self.entry[4]))])
		else:
			self.setTabs([(_("Play"), self.getWaysToPlay), (_("Extras"), self.loadExtras), (_("Similar"), self.loadSimilar), (_("Cast"), self.loadPeople)])

	def load(self, work, onDone):
		"""The answer of the last question counts, a slow one before it does not."""
		self.request = request = object()
		self["status"].setText(_("Loading..."))
		self["status"].show()
		runInThread(work, lambda result, error: onDone(result, error) if request is self.request else None, screen=self)

	def showTexts(self, data):
		self["title"].setText(titleTexts.getName(data))
		self["info"].setText(titleTexts.getInfo(data))
		self["tagline"].setText(data.get("tagline", ""))
		self["summary"].setText(data.get("summary") or data.get("parentSummary", ""))
		self["people"].setText(titleTexts.getPeople(data))

	def showPicture(self, name, picture):
		self[name].instance.setPixmap(picture)
		if name == "backdrop":
			self["shade"].show()

	# tabs

	def loadSeasons(self):
		return Singleton().getPlexInstance().getSeasonsOfShow(self.entry[4])[0]

	def onSeasons(self, seasons, error):
		seasons = [x for x in seasons or [] if x[1].get("type") in ("season", "episode")]
		if seasons and seasons[0][1].get("type") == "episode":  # the server or the settings leave the seasons out
			self.setTabs([(_("Episodes"), lambda: self.getRowsOfEpisodes(seasons)), (_("Cast"), self.loadPeople)])
		elif seasons:
			unseen = [index for index, x in enumerate(seasons) if x[3] != "seen" and x[1].get("index") != "0"]
			self.setTabs([(x[0], lambda url=x[4]: self.loadEpisodes(url)) for x in seasons] + [(_("Cast"), self.loadPeople)], unseen[0] if unseen else 0)
		else:
			self.setTabs([])
			self.showRows([], error)

	def setTabs(self, tabs, selected=0):
		self.tabs = tabs
		self.tab = selected
		if tabs:
			self.showTabs()
			self.loadTab()

	def changeTab(self, step):
		if len(self.tabs) > 1:
			self.tab = (self.tab + step) % len(self.tabs)
			self.showTabs()
			self.loadTab()

	def showTabs(self):
		if self.tab < self.firstTab:
			self.firstTab = self.tab
		elif self.tab >= self.firstTab + self.TABS_AT_ONCE:
			self.firstTab = self.tab - self.TABS_AT_ONCE + 1
		for index in range(self.TABS_AT_ONCE):
			position = self.firstTab + index
			if position < len(self.tabs):
				self[f"tab{index}"].setText(self.tabs[position][0])
				self[f"tab{index}"].show()
			else:
				self[f"tab{index}"].hide()
		self["tabSelected"].setText(self.tabs[self.tab][0])
		if self["tabSelected"].skinAttributes:
			self["tabSelected"].instance.move(self[f"tab{self.tab - self.firstTab}"].instance.position())

	def loadTab(self):
		self.load(self.tabs[self.tab][1], self.showRows)

	def showRows(self, rows, error):
		self.rows = rows or []
		self["list"].setList([x[0] for x in self.rows])
		if self.rows:
			self["status"].hide()
			unseen = [index for index, x in enumerate(self.rows) if x[2] is not None and x[2][3] != "seen"] if self.isShow else []
			self["list"].moveToIndex(unseen[0] if unseen else 0)
			self.showSelected()
		else:
			self["status"].setText(str(error) if error is not None else _("There is nothing here."))
			self["status"].show()
			self["key_yellow"].setText(self.getWatchedName(self.entry))

	# rows

	def getWaysToPlay(self):
		rows = []
		offset = titleTexts.getNumber(self.entry[1], "viewOffset")
		if offset:
			rows.append((_("Resume at %s") % self.getTime(offset // 1000), lambda: self.play([self.entry], 0, self.libraryName, resume=True), self.entry))
		rows.append((_("Play from the beginning"), lambda: self.play([self.entry], 0, self.libraryName), self.entry))
		if len(players.getInstalled()) > 1:
			rows.append((_("Play with another player"), self.choosePlayer, self.entry))
		if self.getTitleFunctions(self.entry):
			rows.append((_("Rating, subtitles, watchlist"), lambda: self.openTitleMenu(self.entry), self.entry))
		return rows

	def choosePlayer(self):
		self.session.openWithCallback(self.onPlayerChosen, ChoiceBox, title=_("Play with another player"), list=players.getInstalled())

	def onPlayerChosen(self, choice):
		if choice:
			self.play([self.entry], 0, self.libraryName, resume=titleTexts.getNumber(self.entry[1], "viewOffset") > 0, wantedPlayer=choice[1])

	def getTime(self, seconds):
		return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"

	def loadEpisodes(self, url):
		return self.getRowsOfEpisodes(Singleton().getPlexInstance().getEpisodesOfSeason(url)[0])

	def getRowsOfEpisodes(self, episodes):
		return [(f"{titleTexts.getState(entry) or '  '}  {entry[0]}", lambda index=index: self.playEpisode(episodes, index), entry) for index, entry in enumerate(episodes)]

	def playEpisode(self, episodes, index):
		offset = titleTexts.getNumber(episodes[index][1], "viewOffset")  # the yellow button sets it to 0
		if episodes[index][3] == "started" and offset:
			answers = [(_("Resume at %s") % self.getTime(offset // 1000), True), (_("Play from the beginning"), False)]
			self.session.openWithCallback(lambda choice: choice and self.play(episodes, index, "shows", resume=choice[1]), ChoiceBox, title=episodes[index][0], list=answers)
		else:
			self.play(episodes, index, "shows")

	def loadExtras(self):
		data = self.entry[1]
		options = Singleton().getPlexInstance().getExtrasOfTitle(data)
		rows = [(x[1] or _("Trailer"), lambda extra=x: self.playExtra(extra), None) for x in options]
		if youTube.isInstalled():
			rows.append((_("Search a trailer on YouTube"), lambda: YouTubeTrailer(self.session).open(data), None))
		return rows

	def playExtra(self, extra):
		plexInstance = Singleton().getPlexInstance()
		server = self.entry[1]["server"]
		url = plexInstance.getAddress(server, extra[0])

		def onTitle(library, error):
			self["status"].hide()
			if library and library[0]:
				self.play(library[0], 0, "Mixed", extra=(extra[5], url))
			else:
				self.session.open(MessageBox, str(error or plexInstance.getLastErrorMessage()), MessageBox.TYPE_ERROR)

		self.load(lambda: plexInstance.getTitle(server, extra[5]), onTitle)

	def loadSimilar(self):
		titles = similarTitles.load(self.entry[1])[0]
		return [(f"{x[0]} ({x[1]['year']})" if x[1].get("year") else x[0], lambda entry=x: self.session.open(DPS_TitleDetails, entry, self.libraryName), x) for x in titles]

	def loadPeople(self):
		data = self.entry[1]
		people = Singleton().getPlexInstance().createExtras().getPeople(data["server"], data["ratingKey"])
		return [(f"{name}  ({_('Director') if kind == 'director' else role})" if role or kind == "director" else name, lambda name=name, kind=kind, number=number: self.showTitlesOf(name, kind, number), None) for name, role, kind, number in people]

	def showTitlesOf(self, name, kind, number):
		extras = Singleton().getPlexInstance().createExtras()
		self.session.open(DPS_PosterWall, "mixed", lambda: extras.getTitlesOf(self.entry[1]["server"], kind, number), name, False)

	# keys

	def keyMenu(self):
		row = self.getSelected()
		self.openTitleMenu(row[2] if row is not None and row[2] is not None and row[2][1].get("type") == "episode" else self.entry)

	def onTitleChanged(self, entry):
		self["info"].setText(titleTexts.getInfo(entry[1]))

	def getSelected(self):
		index = self["list"].getSelectedIndex()
		return self.rows[index] if self.rows and index is not None and index < len(self.rows) else None

	def showSelected(self):
		"""Of an episode its own texts, the page around it stays the one of the show."""
		row = self.getSelected()
		isEpisode = row is not None and row[2] is not None and row[2][1].get("type") == "episode"
		self["key_yellow"].setText(self.getWatchedName(row[2] if isEpisode else self.entry))
		if isEpisode:
			data = row[2][1]
			self["info"].setText(titleTexts.getInfo(data))
			self["tagline"].setText(data.get("title", ""))
			self["summary"].setText(data.get("summary", ""))

	def keyOk(self):
		row = self.getSelected()
		if row is not None:
			row[1]()

	def keyPlay(self):
		if self.isShow or self.entry[1].get("tagType") != "Video":
			self.keyOk()
		else:
			self.play([self.entry], 0, self.libraryName, resume=self.resumeMode and titleTexts.getNumber(self.entry[1], "viewOffset") > 0)

	def keyWatched(self):
		row = self.getSelected()
		if row is not None and row[2] is not None and row[2] is not self.entry and row[2][1].get("type") == "episode":
			index = self["list"].getSelectedIndex()
			entry = self.setWatched(row[2], row[2][3] != "seen")
			self.rows[index] = (f"{titleTexts.getState(entry) or '  '}  {entry[0]}", row[1], entry)
			self["list"].setList([x[0] for x in self.rows])
			self["list"].moveToIndex(index)
		elif self.entry[2]:
			self.entry = self.setWatched(self.entry, self.entry[3] != "seen")
			if self.tabs:
				self.loadTab()

	def afterPlayer(self):
		if self.entry[1].get("tagType") == "Video":
			self.load(lambda: self.fetchState(self.entry), self.onStateFetched)
		elif self.tabs:
			self.loadTab()

	def onStateFetched(self, entry, error):
		self.entry = entry or self.entry
		self.loadTab()

	def keyCancel(self):
		self.close(self.entry)


class DPS_TitleInfo(Screen):
	"""
	What the title that is playing is about, in front of the picture.

	For skinners: "poster" (Pixmap), "title", "info", "tagline", "people"
	(Label), "summary" (ScrollLabel).
	"""

	skin = """
	<screen name="DPS_TitleInfo" position="40,410" size="1200,270" flags="wfNoBorder" backgroundColor="#20101010" resolution="1280,720" zPosition="50">
		<widget name="poster" position="15,15" size="160,240" scale="1" />
		<widget name="title" position="195,12" size="985,36" font="Regular;27" foregroundColor="#00ffffff" backgroundColor="#20101010" noWrap="1" />
		<widget name="info" position="195,50" size="985,26" font="Regular;18" foregroundColor="#00ffffff" backgroundColor="#20101010" noWrap="1" />
		<widget name="tagline" position="195,76" size="985,26" font="Regular;18" foregroundColor="#00b0b0b0" backgroundColor="#20101010" noWrap="1" />
		<widget name="summary" position="195,104" size="985,96" font="Regular;19" foregroundColor="#00ffffff" backgroundColor="#20101010" />
		<widget name="people" position="195,206" size="985,52" font="Regular;18" foregroundColor="#00b0b0b0" backgroundColor="#20101010" />
	</screen>"""

	def __init__(self, session, data):
		Screen.__init__(self, session)
		self.data = data
		self.isOkPressed = False
		for name, text in (("title", titleTexts.getName(data)), ("info", titleTexts.getInfo(data)), ("tagline", data.get("tagline", "")), ("people", titleTexts.getPeople(data))):
			self[name] = Label(text)
		self["summary"] = ScrollLabel(data.get("summary") or data.get("parentSummary", ""))
		self["poster"] = Pixmap()
		self["actions"] = ActionMap(["DPS_TitleInfo", "OkCancelActions", "DirectionActions"], {
			"close": self.close,
			"okPressed": self.okPressed,
			"okReleased": self.okReleased,
			"cancel": self.close,
			"up": self["summary"].pageUp,
			"down": self["summary"].pageDown,
			"left": self["summary"].pageUp,
			"right": self["summary"].pageDown
		}, -1)
		self.pictures = PictureLoader(self, self.showPicture)
		self.onLayoutFinish.append(self.loadPoster)
		self.onClose.append(self.pictures.close)

	def okPressed(self):
		self.isOkPressed = True

	def okReleased(self):
		"""The player opens its info bar with the release of OK, it must not get that one. And the one of the OK that opened this screen does not close it."""
		if self.isOkPressed:
			self.close()

	def loadPoster(self):
		size = self["poster"].instance.size()
		self.pictures.add("poster", self.data, "poster", size.width(), size.height())

	def showPicture(self, name, picture):
		self[name].instance.setPixmap(picture)


class SimilarTitles:
	"""After a film: what is like it."""

	def load(self, data):
		"""@return: the list and its header, as the libraries have it"""
		return Singleton().getPlexInstance().getSimilar(data)

	def offer(self, screen, answer):
		"""@param answer: of the player: (False, title) if that was played to its end"""
		data = answer[1] if answer and not answer[0] and len(answer) > 1 else {}
		if config.plugins.dreamplex.similarAtEnd.value and data.get("type") == "movie" and data.get("server"):
			def onTitles(library, error):
				if library and library[0] and screen.execing:  # else something else was opened meanwhile
					screen.session.open(DPS_StageWall, "mixed", lambda: library, _("Similar titles"), False)

			runInThread(lambda: self.load(data), onTitles, screen=screen)


similarTitles = SimilarTitles()
