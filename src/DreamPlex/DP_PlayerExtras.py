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
from bisect import bisect_right
from os.path import join
from time import monotonic

from enigma import eTimer, iPlayableService

from Components.ActionMap import ActionMap
from Components.config import config
from Components.Label import Label
from Components.Sources.Source import Source
from Screens.ChoiceBox import ChoiceBox
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Tools.Directories import fileExists

from . import _
from .DP_Display import ShowsOnDisplay
from .DP_Lyrics import DPS_Lyrics
from .DP_MusicCover import DPS_MusicCover
from .DP_NewTitles import newTitles
from .DP_ThreeD import threeD
from .DPH_Common import printl2 as printl, runInThread


class SkipPlan:
	"""
	Decides when an intro or the credits are skipped and when the next title
	starts. Knows seconds only, no enigma2, so that it can be tested.
	"""

	OFF, ASK, AUTOMATIC = "0", "1", "2"

	def __init__(self, markers, duration, introMode, creditsMode, countdown=0):
		"""
		@param markers: list of dict with type ("intro", "recap", "commercial", "credits", "preview"), start, end (seconds)
		@param countdown: seconds the next title is announced before it starts, 0 without a next title or if not wanted
		"""
		modes = {"intro": introMode, "recap": introMode, "commercial": introMode, "credits": creditsMode, "preview": creditsMode}
		self.markers = [dict(x, mode=modes[x["type"]]) for x in markers if modes.get(x["type"], self.OFF) != self.OFF]
		self.done = set()  # start of what is over: skipped, refused or left behind
		self.countdown = countdown
		self.countdownFrom = None
		if countdown and duration:
			# the credits at the very end are where the title is over. Those in the middle have a scene behind them
			last = [x["start"] for x in markers if x["type"] == "credits" and x["end"] >= duration - 30]
			self.countdownFrom = last[0] if last else max(0, duration - countdown)
		self.nextRefused = False
		self.countdownStarted = None

	def look(self, position):
		"""
		@return: what to do at this position
			("next",)              the next title starts now
			("countdown", seconds) it starts in so many seconds
			("seek", target)       go there without asking
			("ask", type, target)  offer to go there
			None                   nothing, and no offer is valid any more
		"""
		if self.countdownFrom is not None and not self.nextRefused and position >= self.countdownFrom:
			if self.countdownStarted is None or position < self.countdownStarted:
				self.countdownStarted = position
			left = int(self.countdown - (position - self.countdownStarted))
			return ("countdown", left) if left > 0 else ("next",)
		self.countdownStarted = None
		for marker in self.markers:
			if marker["start"] not in self.done and marker["start"] <= position < marker["end"] - 2:
				if marker["mode"] == self.AUTOMATIC:
					self.done.add(marker["start"])
					return ("seek", marker["end"])
				return ("ask", marker["type"], marker["end"])
		return None

	def refuse(self, position):
		"""EXIT on an offer: not again for this one."""
		if self.countdownStarted is not None:
			self.nextRefused = True
		for marker in self.markers:
			if marker["start"] <= position < marker["end"]:
				self.done.add(marker["start"])


class StreamCheck:
	"""
	A player does not tell when the server refuses a title, the picture just
	stays black. So the server is asked as long as there is no picture. Until
	it is known that the title comes, nothing of it counts as played: a few
	seconds are enough for a server to take a short title for watched.
	"""

	INTERVAL_MS = 4000
	ATTEMPTS = 3  # without an answer. A slow server does not refuse anything
	REFUSALS = 2  # one after the other, the first may be a hiccup

	def __init__(self, start, before):
		"""
		@param start: second the title starts at
		@param before: second the server has it stopped at
		"""
		self.start = start
		self.before = before
		self.isOpen = True
		self.attempts = self.refusals = 0

	def take(self, refusal):
		"""@param refusal: see MediaLibrary.getRefusal(). @return: whether to stop the title"""
		self.refusals = self.refusals + 1 if refusal else 0
		if refusal is None:
			self.attempts += 1
		if refusal is False or self.attempts >= self.ATTEMPTS:
			self.isOpen = False
		return self.refusals >= self.REFUSALS


class DPS_PlayerHint(Screen):
	"""
	The line above the picture that offers to skip something.

	For skinners: "text" (Label), one line.
	"""

	skin = """
	<screen name="DPS_PlayerHint" position="780,600" size="470,50" flags="wfNoBorder" backgroundColor="#20101010" resolution="1280,720" zPosition="100">
		<widget name="text" position="10,5" size="450,40" font="Regular;22" foregroundColor="#00ffffff" backgroundColor="#20101010" halign="center" valign="center" />
	</screen>"""

	def __init__(self, session):
		Screen.__init__(self, session)
		self["text"] = Label("")

	def setText(self, text):
		self["text"].setText(text)


class WholePicture:
	"""
	Black bars while the player is open, whatever is set for TV. The names are
	those of the drivers: "panscan" is the one with the bars left and right.
	"""

	FOLDER = "/proc/stb/video"
	WANTED = (("policy", ("panscan", "pillarbox")), ("policy2", ("letterbox", )))

	def __init__(self):
		self.before = {}

	def read(self, name):
		try:
			with open(join(self.FOLDER, name), encoding="utf-8") as handle:
				return handle.read().strip()
		except OSError:
			return ""

	def write(self, name, value):
		try:
			with open(join(self.FOLDER, name), "w", encoding="utf-8") as handle:
				handle.write(value)
		except OSError as e:
			printl(f"{name}: {e}", self, "W")

	def start(self):
		for name, wanted in self.WANTED:
			choices = (self.read(f"{name}_choices") or self.read("policy_choices")).split()
			value = next((x for x in wanted if x in choices), None)
			before = self.read(name)
			if value and before and before != value:
				self.before[name] = before
				self.write(name, value)

	def stop(self):
		for name, value in self.before.items():
			self.write(name, value)
		self.before = {}


class FilmPosition:
	"""
	Where the main film of a DVD is. After a jump the sound output of enigma2 counts on from a wrong
	position, by as much as had been read ahead, or by the way of the jump. The jump itself ends
	at the right place, so the clock of the player tells by how much.
	"""

	SETTLE = 4  # seconds until enigma2 counts again
	TOLERANCE = 3

	def __init__(self, clock, server):
		self.clock = clock
		self.server = server  # of the film
		self.shift = 0
		self.checkAt = 0

	def onJump(self):
		self.checkAt = monotonic() + self.SETTLE

	def isWaiting(self):
		"""Whether only the clock knows the position."""
		return self.clock.isPaused() or monotonic() < self.checkAt

	def correct(self, seconds):
		"""@param seconds: what enigma2 says. @return: what is right"""
		own = self.clock.getPosition()
		if self.isWaiting():
			result = own
		else:
			if self.checkAt:
				self.checkAt = 0
				self.shift = own - seconds
				if abs(self.shift) < self.TOLERANCE:
					self.shift = 0
			result = max(0, seconds + self.shift)
		return result


class PlaybackTime(Source):
	"""
	Stands in for session.CurrentService in front of the converter
	ServicePosition. The service of the image says 0 as long as a pause lasts
	and knows neither position nor length when the server converts the title.
	The player knows both, and the chapters.
	"""

	MARK = 2  # type of an entry in a cut list
	PTS = 90000  # of a second

	def __init__(self, player):
		Source.__init__(self)
		self.player = player

	def getService(self):
		return self

	service = property(getService)

	def seek(self):
		return self

	def cueSheet(self):
		return self

	def getLength(self):
		return 0, self.player.getMediaDuration() * self.PTS

	def getPlayPosition(self):
		return 0, (self.player.getPlaybackPosition() or 0) * self.PTS

	def getCutList(self):
		return [(x["start"] * self.PTS, self.MARK) for x in self.player.chapters]

	def showNewTitle(self):
		self.changed((self.CHANGED_SPECIFIC, iPlayableService.evCuesheetChanged))


class NowPlaying:
	"""
	For other plugins such as LCD4linux: title, position and length of what the
	player shows. enigma2 only estimates the length of a .ts file that comes
	over the network, and has none when the server converts the title.

	Nothing of DreamPlex has to be loaded for it, without a player there is no
	such module:

		module = modules.get("Plugins.Extensions.DreamPlex.DP_PlayerExtras")
		data = module.nowPlaying.getData() if module else {}
		if data.get("Active"):
			length, position = data["Length"], data["CurrentTime"]

	The keys are those of IPTVExtMoviePlayer.playback in E2iPlayer. Other
	plugins rely on them and on the names here, so they must stay.
	"""

	player = None

	def getData(self):
		"""{} while nothing plays. Length and CurrentTime in seconds, Length is 0 when nobody knows it."""
		player = self.player
		data = {}
		if player is not None and player.timelineWatcher is not None and player.loading is None and not player.isOver and player.seekstate != player.SEEK_STATE_EOF:
			data = {
				"Active": True,
				"Title": player.getServiceTitle(),
				"Length": player.getMediaDuration(),
				"CurrentTime": int(player.getPlaybackPosition() or 0),
				"Paused": player.seekstate == player.SEEK_STATE_PAUSE,
				"CoverFile": player.whatPoster if player.whatPoster and fileExists(player.whatPoster) else ""
			}
		return data


nowPlaying = NowPlaying()


class PlayerExtras(ShowsOnDisplay):
	"""Skip intro and credits, countdown to the next title, chapters. Mixed into DP_Player."""

	# The keys for the chapters start from the chapter the last press went to:
	# after a jump the player is up to some seconds before the place, and for a
	# moment it still says the old one
	lastChapter = -1
	lastChapterEnd = 0  # until then

	def initExtras(self):
		nowPlaying.player = self
		self.initDisplay()
		self.skipPlan = None
		self.skipTarget = None  # position OK leads to, or "next"
		self.isOkUsed = False  # the info bar opens when OK is released
		self.chapters = []
		self.musicCover = None  # screen of the cover, while a song is playing
		self.lyrics = None  # screen with the words of the song, while they are wanted
		self.hint = self.session.instantiateDialog(DPS_PlayerHint)
		self.skipTimer = eTimer()
		self.skipTimer.callback.append(self.checkSkip)
		self["skipActions"] = ActionMap(["OkCancelActions"], {
			"ok": self.acceptSkip,
			"cancel": self.refuseSkip
		}, -5)
		self["skipActions"].setEnabled(False)
		self.wholePicture = WholePicture()
		if config.plugins.dreamplex.wholePicture.value:
			self.wholePicture.start()
		self["menuActions"] = ActionMap(["MenuActions"], {"menu": self.showPlayerMenu}, -5)
		self.onExecBegin.append(self.uncoverMusicCover)
		self.onExecEnd.append(self.coverMusicCover)
		self.onClose.append(self.closeExtras)

	def closeExtras(self):
		if nowPlaying.player is self:  # else the next one is there already
			nowPlaying.player = None
		self.wholePicture.stop()
		threeD.restore()
		self.skipTimer.stop()
		self.session.deleteDialog(self.hint)
		self.hideLyrics()
		self.hideMusicCover()

	def showPlayerMenu(self):
		"""Settings for the title that is playing, they end with the player."""
		def setPicture(isWhole):
			self.wholePicture.stop()
			if isWhole:
				self.wholePicture.start()

		choices = [(_("Go to a time"), self.seekManual), (_("Description and cast"), self.showTitleInfo)]
		if self.chapters:
			choices.append((_("Chapters"), self.showChapters))
		if self.getTitleData().get("type") == "track":
			choices.append((_("Hide the lyrics"), self.endLyrics) if self.lyrics is not None else (_("Show the lyrics"), self.showLyrics))
		if self.isSpeedPossible():
			choices += [(text, lambda state=state: self.setSpeed(state)) for text, state in ((_("Speed: normal"), self.SEEK_STATE_PLAY), (_("Speed: double, without sound"), self.makeStateForward(2)), (_("Speed: half, without sound"), self.makeStateSlowMotion(2)))]
		choices += [(_("Always show the whole picture"), lambda: setPicture(True)), (_("Picture as set for TV"), lambda: setPicture(False))]
		names = {threeD.OFF: _("Menus normal"), threeD.SIDE_BY_SIDE: _("Menus in 3D, side by side"), threeD.TOP_AND_BOTTOM: _("Menus in 3D, top and bottom")}
		choices += [(names[x], lambda mode=x: threeD.set(mode)) for x in threeD.getModes()]
		self.session.openWithCallback(lambda choice: choice[1]() if choice else None, ChoiceBox, title=_("Player"), list=choices)

	def showTitleInfo(self):
		from .DP_Wall import DPS_TitleInfo  # only for those who ask for it
		self.hide()  # else enigma2 shows the info bar again afterwards
		self.session.open(DPS_TitleInfo, self.getTitleData())

	def getTitleData(self):
		return self.listViewList[self.currentIndex][1] if self.currentIndex < len(self.listViewList) else self.videoData or {}

	def isSpeedPossible(self):
		"""Not with what the server converts: nobody would know the position."""
		position = self.getPlayPosition()
		return position is not None and position[0] == 0 and position[1] > 0

	def setSpeed(self, state):
		self.setSeekState(state)
		if self.seekstate != state:  # enigma2 stops the picture if the player knows no slow motion
			self.setSeekState(self.SEEK_STATE_PLAY)
			self.session.open(MessageBox, _("This player can not do that."), MessageBox.TYPE_INFO, timeout=5)

	def showLyrics(self):
		if self.lyrics is None:
			self.lyrics = self.session.instantiateDialog(DPS_Lyrics, self.getExactPosition, self.getMediaDuration)
		self.hideMusicCover()  # the lyrics have its place
		self.lyrics.showText(_("Loading..."))
		self.lyrics.show()
		data = self.getTitleData()
		screen, plex = self.lyrics, self.plexInstance

		def onLyrics(answer, error):
			if self.lyrics is screen and data is self.getTitleData():  # else there is another song by now
				if error is None:
					screen.setData(answer)
				else:
					screen.showText(str(error))

		runInThread(lambda: plex.createExtras().getLyrics(data["server"], data["ratingKey"]), onLyrics, screen=self)

	def getExactPosition(self):
		"""Not only whole seconds, or a line comes too late."""
		position = self.getPlayPosition()
		return position[1] / 90000 if position is not None and position[0] == 0 and position[1] > 0 else self.getPlaybackPosition()

	def hideLyrics(self):
		if self.lyrics is not None:
			self.session.deleteDialog(self.lyrics)
			self.lyrics = None

	def endLyrics(self):
		self.hideLyrics()
		self.showMusicCover()

	def showMusicCover(self):
		data = self.getTitleData()
		if data.get("type") != "track" or self.lyrics is not None or not config.plugins.dreamplex.musicCover.value:
			self.hideMusicCover()
		else:
			if self.musicCover is None:
				self.musicCover = self.session.instantiateDialog(DPS_MusicCover)
				self.musicCover.show()
			self.musicCover.showSong(data, self.plexInstance)

	def uncoverMusicCover(self):
		if self.musicCover is not None:
			self.musicCover.show()

	def coverMusicCover(self):
		"""A menu opens, it would be below."""
		if self.musicCover is not None:
			self.musicCover.hide()

	def hideMusicCover(self):
		if self.musicCover is not None:
			self.session.deleteDialog(self.musicCover)
			self.musicCover = None

	def startExtras(self):
		"""a title begins, videoData is the one of this title"""
		settings = config.plugins.dreamplex
		countdown = int(settings.nextTitleCountdown.value) if self.autoPlayMode and self.nextPlaylistEntryAvailable() else 0
		self.chapters = self.videoData.get("chapters", [])
		self["playbackTime"].showNewTitle()
		newTitles.stop()
		data = self.getTitleData()
		if self.lyrics is not None:
			if data.get("type") == "track":
				self.showLyrics()
			else:
				self.hideLyrics()
		self.showMusicCover()
		threeD.restore()  # the title before could have been one
		mode = threeD.getMode(data)
		if settings.threeD.value and mode != threeD.OFF:
			threeD.set(mode)
		self.showOnDisplay(data)
		self.skipPlan = SkipPlan(self.videoData.get("markers", []), self.getMediaDuration(), settings.skipIntro.value, settings.skipCredits.value, countdown)
		self.hideHint()
		if self.skipPlan.markers or countdown:
			self.skipTimer.start(1000, False)
		else:
			self.skipTimer.stop()

	def checkSkip(self):
		self.isOkUsed = False
		if self.seekstate == self.SEEK_STATE_PAUSE or (self.resume and self.resumeStamp):
			return  # not while paused, nor before the jump to the resume point
		position = self.getPlaybackPosition()
		action = self.skipPlan.look(position) if position else None
		if action is None:
			self.hideHint()
		elif action[0] == "next":
			self.hideHint()
			self.playNextEntry(EOF=True)
		elif action[0] == "seek":
			self.skipTo(action[1])
		elif action[0] == "countdown":
			self.showHint("next", _("Next title in %d s: OK now, EXIT no") % action[1])
		else:
			self.showHint(action[2], {"intro": _("OK: skip the intro"), "credits": _("OK: skip the credits")}.get(action[1]) or _("OK: skip this part"))

	def showHint(self, target, text):
		self.skipTarget = target
		self.hint.setText(text)
		self.hint.show()
		self["skipActions"].setEnabled(True)

	def hideHint(self):
		self.skipTarget = None
		self.hint.hide()
		self["skipActions"].setEnabled(False)

	def acceptSkip(self):
		target = self.skipTarget
		self.isOkUsed = True
		self.hideHint()
		if target == "next":
			self.playNextEntry(EOF=True)
		elif target is not None:
			# the picture a player can start with may be before the end of the intro
			self.skipPlan.refuse(self.getPlaybackPosition() or 0)
			self.skipTo(target)

	def refuseSkip(self):
		self.skipPlan.refuse(self.getPlaybackPosition() or 0)
		self.hideHint()

	def skipTo(self, seconds):
		# the end itself would be taken for the end of the stream before its position is reported
		duration = self.getMediaDuration()
		self.doSeek(int(min(seconds, duration - 2) if duration else seconds) * 90000)

	def getChapterAt(self, position):
		"""number of the chapter a position is in, -1 before the first"""
		return bisect_right([x["start"] for x in self.chapters], position) - 1

	def nextChapter(self):
		if self.chapters:
			isAgain = monotonic() < self.lastChapterEnd
			self.goToChapter((self.lastChapter if isAgain else self.getChapterAt(self.getPlaybackPosition() or 0)) + 1)

	def previousChapter(self):
		"""the start of this chapter, shortly after it or with a second press the one before"""
		if self.chapters:
			position = self.getPlaybackPosition() or 0
			isAgain = monotonic() < self.lastChapterEnd
			number = self.lastChapter if isAgain else self.getChapterAt(position)
			if isAgain or number > 0 and position - self.chapters[number]["start"] < 5:
				number -= 1
			self.goToChapter(max(0, number))

	def goToChapter(self, number):
		if number < len(self.chapters):
			self.lastChapter = number
			self.lastChapterEnd = monotonic() + 5
			self.skipTo(self.chapters[number]["start"])

	def showChapters(self):
		if self.chapters:
			entries = []
			for number, chapter in enumerate(self.chapters, 1):
				minutes, seconds = divmod(chapter["start"], 60)
				title = chapter["title"] or _("Chapter %d") % number
				entries.append((f"{minutes // 60}:{minutes % 60:02d}:{seconds:02d}  {title}", chapter["start"]))
			selection = max(0, self.getChapterAt(self.getPlaybackPosition() or 0))
			self.session.openWithCallback(self.onChapter, ChoiceBox, title=_("Chapters"), list=entries, selection=selection)

	def onChapter(self, choice):
		if choice:
			self.skipTo(choice[1])
