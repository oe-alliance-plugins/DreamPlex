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

from os import remove
from os.path import join
from shutil import copy2
from time import localtime, monotonic, strftime, time

from enigma import eDVBVolumecontrol, ePicLoad, eServiceReference, eTimer, iPlayableService, iServiceInformation

from Components.ActionMap import ActionMap
from Components.config import config
from Components.Label import Label
from Components.Language import language
from Components.Pixmap import Pixmap
from Components.ServiceEventTracker import InfoBarBase, ServiceEventTracker
from Components.Slider import Slider
from Components.Sources.StaticText import StaticText
from Components.VolumeControl import VolumeControl
from Screens import Standby  # inStandby changes, so the module
from Screens.AudioSelection import AudioSelection
from Screens.ChoiceBox import ChoiceBox
from Screens.HelpMenu import HelpableScreen
from Screens.InfoBarGenerics import InfoBarAudioSelection, InfoBarCueSheetSupport, InfoBarExtensions, InfoBarMoviePlayerSummary, InfoBarNotifications, InfoBarSeek, InfoBarServiceErrorPopupSupport, InfoBarServiceNotifications, InfoBarShowHide, InfoBarSimpleEventView, InfoBarSubtitleSupport
from Screens.MessageBox import MessageBox
from Screens.MinuteInput import MinuteInput
from Screens.Screen import Screen
from Tools import Notifications
from Tools.Directories import fileExists

from . import _
from .DP_Disc import discs
from .DP_Display import displayLayout, DPS_DisplayPlayer
from .DP_PlayerExtras import FilmPosition, PlaybackTime, PlayerExtras, StreamCheck
from .DP_Players import players
from .DP_Theme import PlaysThemes
from .DPH_Common import buildMediaChoiceName, downloadToFile, fireAndForget, getMilliseconds, getSizedUrl, isMissingVideoSinkError, pictureFit, PlaybackClock, printl2 as printl, runInThread, sessionReports
from .DPH_ScreenHelper import DPH_ScreenHelper
from .DPH_Singleton import Singleton


PTS = 90000  # of a second

# how often playback progress is reported to the server
TIMELINE_INTERVAL_MS = 5000

# how often it is looked, each 900 ms, whether a title can go to its resume point
RESUME_ATTEMPTS = 5
RESUME_ATTEMPTS_NO_POSITION = 20

# a service names its tracks only after it has started, the subtitles of some
# files not before the first one is due
SUBTITLE_INTERVAL_MS = 3000
SUBTITLE_START_MS = 500
SUBTITLE_ATTEMPTS = 40
AUDIO_INTERVAL_MS = 1000
AUDIO_ATTEMPTS = 20

# a jump in what the server converts takes a while, the decoder goes on at the
# old place until then
JUMP_SECONDS = 30
JUMP_DISTANCE = 15

# an "end of file" before this part of the title is a broken connection
END_OF_TITLE = 0.85


class InfobarAudioSelectionExtended(InfoBarAudioSelection):
	def __init__(self):
		InfoBarAudioSelection.__init__(self)

	def audioSelection(self):
		# our own callback: the image's audioSelected() is gone since OpenATV 7.6
		self.session.openWithCallback(self.audioSelectionClosed, myAudioSelection, infobar=self)

	def audioSelectionClosed(self, result=None):
		printl(f"result: {result}", self, "D")


class myAudioSelection(AudioSelection):
	def __init__(self, session, infobar=None):
		AudioSelection.__init__(self, session, infobar)
		self.skinName = ["AudioSelection"]


class DP_Player(Screen, InfoBarBase, InfoBarShowHide, InfoBarCueSheetSupport,
		InfoBarSeek, InfobarAudioSelectionExtended, HelpableScreen,
		InfoBarServiceNotifications, InfoBarSimpleEventView,
		InfoBarSubtitleSupport, InfoBarServiceErrorPopupSupport, InfoBarExtensions, InfoBarNotifications, DPH_ScreenHelper, PlayerExtras):

	ALLOW_SUSPEND = True  # OpenViX: else the power key does nothing in here
	ENIGMA_SERVICE_ID = None
	ENIGMA_SERVICETS_ID = 1
	ENIGMA_SERVIDEM2_ID = 3

	seek = None
	resume = False
	resumeStamp = 0
	server = None
	DISPLAY_POSTERS = "/tmp/dreamplex.jpg", "/tmp/.cover"  # LCD4linux looks for the second one without being told
	INSIDE = 2, 3  # kinds of subtitles in a file: text and pictures (PGS), with their place in it as the number

	media_id = None
	id = None
	url = None
	transcodingSession = None
	universalTranscoder = False
	transcoderHeartbeat = None
	playbackData = {}
	videoData = None

	selection = None
	audioWatcher = None
	audioAttempts = 0
	isSeen = False  # this title was played to its end
	isOver = False  # the player only waits for the chance to close
	loading = None  # one object for each title that is asked for, None while one plays
	tempPoster = None
	ptr = None  # the cover
	playbackType = None
	playSessionID = None
	reportsPlayback = None
	reportedPaused = False
	playbackClock = None
	jumpEnd = 0  # until then a jump may be on its way
	isJumpShortened = False  # the last one would have gone behind the end
	timelineWatcher = None
	seekwatcherThread = None
	streamCheck = None  # of a title that comes from the server
	streamTimer = None
	mainFilm = None  # of a DVD that is read from its folder
	isLengthKnown = True  # to the server, of a DVD
	timeFactor = 1  # length of this film: length that the server takes it for
	filmPosition = None  # corrects what enigma2 says about it
	missingVideoSinkNotified = False
	whatPoster = None
	subtitleWatcher = None
	wantedSubtitle = None  # place of the subtitles that are turned on
	mhSeekHack = 0  # attempts to resume that came too early

	def __init__(self, session, listViewList, currentIndex, libraryName, autoPlayMode, resumeMode, playbackMode, forceResume=False, isExtraData=False, sessionData=None, subtitleData=None, startedByRemotePlayer=False, wantedPlayer=None, startOffset=0):
		"""@param startOffset: ms, an app knows where to go on"""
		Screen.__init__(self, session)
		PlaysThemes.makeRoom()

		if libraryName == "music":
			self.skinName = "DPS_MusicPlayer"
			self.calculateEndingTime = False
		else:
			self.skinName = "DPS_VideoPlayer"
			self.calculateEndingTime = True

		for x in HelpableScreen, InfoBarShowHide, InfoBarBase, InfoBarSeek, \
				InfobarAudioSelectionExtended, InfoBarSimpleEventView, \
				InfoBarServiceNotifications, InfoBarSubtitleSupport, \
				InfoBarServiceErrorPopupSupport, InfoBarExtensions, InfoBarNotifications:
			x.__init__(self)

		# InfoBarSeek tells us every seek state it settles on: that, and not
		# the pause key, is what the clock and the pause reports follow
		self.onPlayStateChanged.append(self.onSeekStateChanged)
		self.onPlayStateChanged.append(self.showStateOnDisplay)
		self.onPlayStateChanged.append(self.showSpeed)
		printl(f"currentIndex: {currentIndex}", self, "D")

		self.listViewList = listViewList
		self.currentIndex = currentIndex
		self.listCount = len(self.listViewList) - 1  # list starts counting with 0
		self.playerData = {}
		self.autoPlayMode = autoPlayMode
		self.resumeMode = resumeMode
		self.forceResume = forceResume or startOffset > 0  # without asking
		self.startOffset = startOffset
		self.playbackMode = playbackMode
		self.wantedPlayer = wantedPlayer  # only for what is played now, else the one of the settings
		self.isExtraData = isExtraData
		self.sessionData = sessionData
		self.subtitleData = subtitleData
		self.startedByRemotePlayer = startedByRemotePlayer
		self.onChangedEntry = []

		# we add this for vix images due to their long press button support
		self.LongButtonPressed = False

		self.libraryName = libraryName

		self.plexInstance = Singleton().getPlexInstance()

		self.initScreen(self.skinName)

		self.bufferslider = Slider(0, 100)
		self["bufferslider"] = self.bufferslider

		self["actions"] = ActionMap(["DPS_Player"],
		{
		"cancel": self.hide,
		"ok": self.okPressed,
		"exitFunction": self.exitFunction,
		"keyTv": self.leavePlayer,
		"stop": self.leavePlayer,
		"seekManual": self.seekManual,
		"playNext": self.playNextEntry,
		"playPrevious": self.playPreviousEntry,
		"chapters": self.showChapters,
		"chapterNext": self.nextChapter,
		"chapterPrevious": self.previousChapter,
		"titleInfo": self.showTitleInfo,
		}, -2)

		self["poster"] = Pixmap()
		self["shortDescription"] = Label()
		self["mediaTitle"] = StaticText()
		self["playbackTime"] = PlaybackTime(self)
		self["endingTime"] = Label()

		self.volumeHandler = eDVBVolumecontrol.getInstance()
		self.volumeControlInstance = VolumeControl.instance

		self.EXpicloadPoster = ePicLoad()

		self.__event_tracker = ServiceEventTracker(screen=self, eventmap={
			iPlayableService.evUser + 10: self.__evAudioDecodeError,
			iPlayableService.evUser + 11: self.__evVideoDecodeError,
			iPlayableService.evUser + 12: self.__evPluginError,
			iPlayableService.evBuffering: self.__evUpdatedBufferInfo,
			iPlayableService.evEOF: self.__evEOF,
			iPlayableService.evStart: self.__evStart,
			iPlayableService.evUpdatedInfo: self.__evUpdatedInfo,
			iPlayableService.evVideoSizeChanged: self.__evVideoSizeChanged,
		})

		self.resume = False
		self.playedSince = self.pictureAfter = None  # for the log, until the picture is there

		config.misc.standbyCounter.addNotifier(self.onStandby, initial_call=False)
		self.onShown.append(self.leaveAfterStandby)  # a close() in onExecBegin waits for the next time, which never comes
		self.onClose.append(self.onPlayerClosed)
		self.initExtras()

		if not sessionData:
			if self.isExtraData:
				self.media_id, address = isExtraData
				self.buildPlayerData(address, isExtraData=True)
			else:
				# from here we go on
				self.onFirstExecBegin.append(self.playMedia)
		else:
			service1 = self.session.nav.getCurrentService()
			self.seek = service1 and service1.seek()
			self.setSeekState(self.SEEK_STATE_PLAY)

			self.onLayoutFinish.append(self.resumePlayerData)

	def __evStart(self):
		"""OpenViX starts a title a moment after playService(), so play() found no service to ask for the position."""
		if self.seek is None and self.loading is None and not self.isOver:
			service = self.session.nav.getCurrentService()
			self.seek = service and service.seek()

	def __evUpdatedInfo(self):
		self.logPicture()
		if self.resume and self.resumeStamp is not None and self.resumeStamp > 0.0:
			# evUpdatedInfo fires again and again while a resume is pending, and
			# enigma2 dispatches it synchronously from C++: a new timer in the
			# place of a live one can free the one whose callback is running.
			# One object for the life of the player, the next title needs it again
			if self.seekwatcherThread is None:
				self.seekwatcherThread = eTimer()
				self.seekwatcherThread.callback.append(self.seekWatcher)
				self.mhSeekHack = 0

			if not self.seekwatcherThread.isActive():  # each event would put it off
				self.seekwatcherThread.start(900, False)

	def __evVideoSizeChanged(self):
		if self.playedSince and self.pictureAfter is None:
			self.pictureAfter = getMilliseconds(self.playedSince)
		self.logPicture()

	def logPicture(self):
		"""When the picture came and what the player makes of it, which it often knows a little later."""
		service = self.session.nav.getCurrentService() if self.pictureAfter else None
		info = service and service.info()
		if info and info.getInfo(iServiceInformation.sVideoWidth) > 0:
			tracks = service.audioTracks()
			track = tracks and tracks.getNumberOfTracks() > 0 and tracks.getTrackInfo(max(0, tracks.getCurrentTrack()))
			sound = f"{track.getDescription()} {track.getLanguage()}".strip() if track else "unknown"
			rate = info.getInfo(iServiceInformation.sFrameRate)
			details = f"{info.getInfo(iServiceInformation.sVideoWidth)}x{info.getInfo(iServiceInformation.sVideoHeight)}" + (f", {rate / 1000:g} fps" if rate > 0 else "")
			printl(f"picture reported after {self.pictureAfter}: {details}, audio: {sound}", self, "I")
			self.playedSince = self.pictureAfter = None

	def resumePlayerData(self):
		playerData, self.ptr, x, index = self.sessionData

		# a filter may have moved the title in the list meanwhile
		self.playerData = {self.currentIndex: playerData[index]}
		self.selection = self.listViewList[self.currentIndex]

		# the title went on while the library was open, so its clock does too
		clock = playerData[index].pop("playbackClock", None)
		self.filmPosition = playerData[index].pop("filmPosition", None)

		self.renderPoster()

		self.setPlayerData()
		self.setEnigmaServiceId()
		self.showBuffer()

		self.startTimelineWatcher(clock)
		self.startExtras()

	def createSummary(self):
		return DPS_DisplayPlayer if displayLayout.isWanted() else InfoBarMoviePlayerSummary

	def getVolume(self):
		return self.volumeHandler.getVolume()

	def setVolume(self, volume):
		# set new volume
		self.volumeHandler.setVolume(volume, volume)
		if self.volumeControlInstance is not None:
			self.volumeControlInstance.volumeDialog.setValue(volume)  # update progressbar value
			self.volumeControlInstance.volumeDialog.show()
			self.volumeControlInstance.hideVolTimer.start(3000, True)

	def playMedia(self):
		selection = self.listViewList[self.currentIndex]
		printl(f"selection: {selection}", self, "D")

		data = selection[1]
		self.isShow = "parentRatingKey" in data
		self.show_id = data.get("parentRatingKey")
		self.media_id = mediaId = data["ratingKey"]
		self.selection = selection
		self.loading = loading = object()

		self.setPoster()

		# until setPlayerData() has the real title
		self["mediaTitle"].setText(_("Loading..."))

		plex, playbackMode = self.plexInstance, str(self.playbackMode)

		# asking the server for the media options is a network round trip:
		# keep it off the enigma2 main loop so the GUI cannot freeze
		def work():
			# the playback type first: getMediaOptionsToPlay() already reads it,
			# a server gets the client capabilities only if it says "transcode"
			plex.setPlaybackType(playbackMode)
			return plex.getMediaOptionsToPlay(mediaId, data["server"], myType=data["tagType"])

		def onDone(mediaOptions, error):
			# with NEXT pressed twice the first answer is about a title nobody waits for
			if self.loading is loading:
				self.onMediaOptionsReady(mediaOptions, error)

		runInThread(work, onDone, screen=self)

	def onMediaOptionsReady(self, mediaOptions, error):
		if error is not None or not mediaOptions:
			printl(f"could not get media options: {error}", self, "E")
			self.showProblem(error or self.plexInstance.getLastErrorMessage())
		else:
			self.selectMedia(*mediaOptions)

	def showProblem(self, reason):
		self.session.openWithCallback(self.leaveAfterError, MessageBox, _("Error:") + f"\n{reason}", MessageBox.TYPE_INFO)

	def leaveAfterError(self, *answer):
		"""Nothing plays, so an empty player is of no use."""
		self.session.nav.stopService()
		self.close((False, ))

	def selectMedia(self, count, options, server):
		# if we have two or more files for the same movie, then present a screen
		self.options = options
		self.server = server

		if not options:
			self.showProblem(self.plexInstance.getLastResponse())
		elif count > 1:
			names = [(buildMediaChoiceName(x), index) for index, x in enumerate(options)]
			self.session.openWithCallback(self.setSelectedMedia, ChoiceBox, title=_("Select media to play"), list=names)
		else:
			# only one version: play it directly with an explicit choice,
			# so a None choice can only mean "dialog cancelled"
			self.setSelectedMedia((None, 0))

	def setSelectedMedia(self, choice=None):
		printl(f"choice: {choice}", self, "D")

		if choice is None:
			# the version dialog was cancelled (EXIT) -> go back, do not play
			printl("selection cancelled, leaving player", self, "I")
			self.close((False, ))
			return

		option = self.options[choice[1]]

		# remember which VERSION was picked so the transcoder serves it too
		if len(option) > 7:
			self.plexInstance.setSelectedVersion(option[7])

		self.buildPlayerData({"key": option[0], "file": option[1]})

	def buildPlayerData(self, source, isExtraData=False):
		"""@param source: address of what is played, or key and file of a title at the server"""
		# playLibraryMedia talks to the server (and starting a transcode
		# session can take seconds), and the file of a title is looked for on
		# the mounts of the network: off the main loop it goes
		plex, mediaId, server, wantedPlayer, loading = self.plexInstance, self.media_id, self.server, self.wantedPlayer, self.loading

		def work():
			plex.setWantedPlayer(wantedPlayer)
			if isExtraData:
				plex.openExtra(mediaId, source)
			url = plex.mediaType(source, server) if isinstance(source, dict) else source
			printl(f"We have selected media at {url}", "DP_Player::buildPlayerData", "I")
			return plex.playLibraryMedia(mediaId, url, isExtraData=isExtraData)

		def onDone(playerData, error):
			if self.loading is loading:  # see playMedia()
				self.onPlayerDataReady(playerData, error)

		runInThread(work, onDone, screen=self)

	def onPlayerDataReady(self, playerData, error):
		if error is not None or not playerData:
			printl(f"could not build player data: {error}", self, "E")
			self.showProblem(error or self.plexInstance.getLastErrorMessage())

			return

		if self.startOffset:  # only for the title that the app has sent
			playerData["resumeStamp"], self.startOffset = self.startOffset, 0

		self.playerData[self.currentIndex] = playerData

		# populate addional data
		self.setPlayerData()

		self.playSelectedMedia()

	def playSelectedMedia(self):
		playerData = self.playerData[self.currentIndex]
		if self.isExtraData:
			self.play()
		elif playerData.get("disc"):
			self.playDisc(*playerData["disc"])
		elif playerData["fallback"]:
			text = _("Warning:") + "\n" + _("The file was not found on the network drives of the receiver:\n\n%s\nPlease check the mappings of this server. The title comes as a stream now.") % playerData["locations"]
			self.session.openWithCallback(lambda *x: self.checkResume(playerData["resumeStamp"]), MessageBox, text, MessageBox.TYPE_ERROR)
		else:
			self.checkResume(playerData["resumeStamp"])

	def playDisc(self, kind, path):
		"""The player for discs has its own menus, titles and times, so the server hears nothing of it."""
		try:
			discs.open(self.session, self.onDiscClosed, kind, path)
		except Exception as e:
			printl(f"the player for the disc does not start: {e}", self, "E")
			self.showProblem(e)

	def onDiscClosed(self, *answer):
		if not self.isOver:  # else leaveAfterStandby() has closed it
			self.close((False, ))

	def checkResume(self, resumeStamp):
		printl(f"resumeStamp: {resumeStamp}", self, "I")
		if resumeStamp > 0 and self.resumeMode:
			self.session.openWithCallback(self.play, MessageBox, _("This file was partially played.\n\nDo you want to resume?"), MessageBox.TYPE_YESNO)
		else:
			self.play(resume=self.forceResume)

	def setPoster(self):
		"""
		set params for poster via ePicLoad object
		"""

		self.whatPoster = None  # each title has its own
		self.buildPosterData()

	def showPoster(self):
		if self["poster"].skinAttributes:
			size = self["poster"].instance.size()
			self.EXpicloadPoster.setPara(pictureFit.getPara(self.whatPoster, size.width(), size.height(), "#002C2C39"))
			self.EXpicloadPoster.startDecode(self.whatPoster, 0, 0, False)
			self.ptr = self.EXpicloadPoster.getData()
			self.renderPoster()

		if config.plugins.dreamplex.lcd4linux.value:
			self.preparePosterForExternalUsage()

	def onPosterLoaded(self, target, error):
		# the next title may be running already
		if error is None and target == self.whatPoster:
			self.showPoster()

	def renderPoster(self):
		instance = self["poster"].instance
		if instance is not None and self.ptr is not None:
			instance.setPixmap(self.ptr)
			self["poster"].show()

	def setServiceReferenceData(self):
		self.setEnigmaServiceId()

		self.sref = eServiceReference(self.ENIGMA_SERVICE_ID, 0, self.url + self.playbackData.get("options", ""))
		self.sref.setName(self.getServiceTitle())

	def getStreamServiceId(self):
		"""4097, or the player of ServiceApp that was chosen as long as that is installed"""
		return self.playbackData.get("serviceId") or players.getServiceId()

	def getServiceTitle(self):
		"""what the display of the receiver shows: an episode says little without its show"""
		data = self.selection[1] if self.selection else {}
		show = data.get("grandparentTitle", "")
		if data.get("type") == "episode" and show and show != self.title:
			try:
				number = f"S{int(data['parentIndex']):02d}E{int(data['index']):02d} "
			except (KeyError, ValueError):
				number = ""
			title = f"{show} - {number}{self.title}"
		else:
			title = self.title
		return title

	def setEnigmaServiceId(self):
		if self.url.startswith("http"):
			self.ENIGMA_SERVICE_ID = self.getStreamServiceId()

		elif self.url.endswith((".ts", ".iso")):
			self.ENIGMA_SERVICE_ID = self.ENIGMA_SERVICETS_ID

		elif self.url.endswith(".m2ts"):
			self.ENIGMA_SERVICE_ID = self.ENIGMA_SERVIDEM2_ID

		else:  # any other file
			self.ENIGMA_SERVICE_ID = self.getStreamServiceId()

	def leaveTitle(self, EOF=False):
		"""This title is over, the next one is not there yet."""
		if self.loading is None:  # else it has been left already
			self.reportEnd(EOF)

			# they would go on with this title until the server has answered: the
			# countdown started the title after the next one, too
			self.stopWatchers()
			self.hideHint()
			self.endWinding()
			self.resume = False
			self.subtitleData = self.subtitleWatcher = None  # the next title has its own
			self.session.nav.stopService()
			self.seek = None  # or the service that was stopped would stay in the memory

	def playNextEntry(self, EOF=False):
		if self.listViewList:  # an extra may come without a list
			self.leaveTitle(EOF)
			# after the last one we start all over
			self.currentIndex = self.currentIndex + 1 if self.currentIndex < self.listCount else 0
			printl(f"nextIndex: {self.currentIndex} of {self.listCount}", self, "D")
			self.playMedia()

	def playPreviousEntry(self):
		if self.listViewList:
			self.leaveTitle()
			# before the first one we start at the end. A list from another place may be shorter
			self.currentIndex = self.currentIndex - 1 if 0 < self.currentIndex <= self.listCount else self.listCount
			self.playMedia()

	def playTitleOfQueue(self, key, itemId):
		"""An app wants another title of its list, that may have the same one twice."""
		titles = [x[1] for x in self.listViewList or []]
		index = next((x for x, title in enumerate(titles) if itemId and title.get("playQueueItemID") == itemId), None)
		if index is None:
			index = next((x for x, title in enumerate(titles) if key and title.get("key") == key), None)
		if index is not None and index != self.currentIndex:
			self.leaveTitle()
			self.currentIndex = index
			self.playMedia()

	def play(self, resume=False):
		if self.isOver:  # the receiver went into standby while a question was open
			return

		self.loading = None
		self.session.nav.stopService()

		if self.mainFilm is not None:
			from .DP_MainFilm import filmServer  # only for those who play a DVD
			self.url = filmServer.start(self.mainFilm)
		self.setServiceReferenceData()

		# before the service starts: its first events already ask for it, and
		# found the answer that was given for the title before
		self.resume = resume
		self.mhSeekHack = 0
		self.jumpEnd = monotonic() + JUMP_SECONDS if resume else 0

		how = {"0": "as a stream", "1": "converted by the server", "2": "as a file"}.get(self.playbackType, self.playbackType)
		player = players.getProgram(self.ENIGMA_SERVICE_ID) if self.ENIGMA_SERVICE_ID in players.PROGRAMS else "enigma2"
		printl(f"playing {how} with {player} ({self.ENIGMA_SERVICE_ID})", self, "I")
		self.playedSince, self.pictureAfter = monotonic(), None
		self.session.nav.playService(self.sref)

		service1 = self.session.nav.getCurrentService()
		self.seek = service1 and service1.seek()

		self.startStreamCheck()  # before the first report
		self.startTimelineWatcher()
		self.startAudioWatcher()
		self.startExtras()

		self.subtitleData = self.mainFilm is None and self.plexInstance.getSelectedEmbeddedSubtitleData() or self.subtitleData
		printl(f"subtitleData: {self.subtitleData}, playbackType: {self.playbackType}", self, "D")

		if self.subtitleData is None or self.subtitleData["id"] == -1:
			self.disableSubtitleNow()
			position = self.getSubtitlePosition()
			if position is not None:
				self.startSubtitleTrack(position)
		elif self.playbackType != "1":  # not for a transcoded title: the server draws them into the picture
			self.startSubtitleWatcher()

		self.showBuffer()

	def showBuffer(self):
		"""A file and the players of ServiceApp do not tell how full it is."""
		self["bufferslider"].setValue(100 if self.playbackType == "2" or self.ENIGMA_SERVICE_ID in players.PROGRAMS else 1)

	def getSubtitlePosition(self):
		"""@return: place in the list of the player of what is chosen at the server, None if there is nothing to turn on"""
		usesServiceApp = self.ENIGMA_SERVICE_ID in players.PROGRAMS
		isStream = self.playbackType == "0"
		if self.playbackData.get("hasSubtitleFile"):  # enigma2 has it before those inside the film, ServiceApp after them
			position = len((self.playbackData.get("tracks") or {}).get("3") or []) if usesServiceApp and isStream else 0
		else:
			position = self.playbackData.get("subtitlePosition") if usesServiceApp and isStream else None
		return position

	def startSubtitleTrack(self, position):
		self.wantedSubtitle = position
		self.subtitleAttempts = SUBTITLE_ATTEMPTS
		self.subtitleWatcher = eTimer()
		self.subtitleWatcher.callback.append(self.showSubtitleTrack)
		self.subtitleWatcher.start(SUBTITLE_START_MS, False)

	def showSubtitleTrack(self):
		self.subtitleAttempts -= 1
		subtitles = self.getServiceInterface("subtitle")
		tracks = subtitles.getSubtitleList() if subtitles else []
		track = next((x for x in tracks or [] if x[0] in self.INSIDE and x[1] == self.wantedSubtitle), None)
		if track is not None:
			self.enableSubtitleNow(track)
		if track is not None or self.subtitleAttempts <= 0:
			self.subtitleWatcher.stop()
			self.subtitleWatcher = None  # the next title may need the other one

	def startSubtitleWatcher(self):
		if self.subtitleWatcher is None:
			self.subtitleWatcher = eTimer()
			self.subtitleWatcher.callback.append(self.subtitleChecker)
		self.subtitleWatcher.start(SUBTITLE_INTERVAL_MS, False)

	# parts from AudioSelction.py from fillList()
	def subtitleChecker(self):
		"""Turns the subtitles on that are chosen at the server, as soon as the player knows them."""
		if getattr(self, "selected_subtitle", None):  # by hand meanwhile
			self.subtitleWatcher.stop()
			return

		try:
			tracks = self.getCurrentServiceSubtitle().getSubtitleList()
		except Exception as e:
			printl(f"no subtitles: {e}", self, "D")
			tracks = None
		printl(f"subtitles: {tracks}, wanted: {self.subtitleData}", self, "D")

		# those of a file next to the film come first, without a language
		isForcedFile = self.plexInstance.getServerConfig().useForcedSubtitles.value and self.playerData[self.currentIndex].get("usingExtForcedSubs", False)
		wanted = players.getLanguageName(self.subtitleData["languageCode"])

		# there can be some with the same language: forced, for the deaf, the whole text
		streams = (self.playbackData.get("tracks") or {}).get("3") or []
		position = next((x for x, stream in enumerate(streams) if stream.get("id") == self.subtitleData["id"]), None)
		exact = next((x for x in tracks or [] if x[0] in self.INSIDE and x[1] == position and players.getLanguageName(x[4]) == wanted), None)

		for track in tracks or []:
			kind, x, subKind, x, code = track[:5]
			if exact is not None:
				isMatch = track is exact
			elif code == "und":
				isMatch = isForcedFile and (kind, subKind) == (2, 1)  # UTF-8 text
			else:
				isForcedFile = False
				isMatch = players.getLanguageName(code) == wanted

			if isMatch:
				printl(f"subtitles found: {track}", self, "D")
				self.disableSubtitleNow()  # else they are on in the menu but not in the picture until toggled
				self.enableSubtitleNow(track)
				self.subtitleWatcher.stop()
				break

	def enableSubtitleNow(self, subtitles):
		try:
			self.enableSubtitle(subtitles)
		except Exception as e:
			printl(f"Subtitle Message: {e}", self, "W")

	def disableSubtitleNow(self):
		self.enableSubtitleNow(None)

	def startStreamCheck(self):
		"""Not for a file that the receiver has mounted."""
		self.streamCheck = None
		if self.url.startswith("http") and self.mainFilm is None:
			before = int(self.resumeStamp or 0)
			self.streamCheck = StreamCheck(before if self.resume else 0, before)
			if self.streamTimer is None:
				self.streamTimer = eTimer()
				self.streamTimer.callback.append(self.checkStream)
			self.streamTimer.start(StreamCheck.INTERVAL_MS, True)

	def isStreamInDoubt(self):
		"""Whether nobody knows yet if the server sends this title."""
		check = self.streamCheck
		if check is not None and check.isOpen:
			position = self.getPlayPosition()
			hasPicture = self.playedSince is None or self.pictureAfter is not None
			if hasPicture or (position is not None and position[0] == 0 and position[1] > 0):
				check.isOpen = False
		return check is not None and check.isOpen

	def checkStream(self):
		if self.isStreamInDoubt():
			if self.execing:
				library, check, url, source = self.plexInstance, self.streamCheck, self.url, self.playbackData.get("sourceUrl")
				runInThread(lambda: library.getRefusal(url, source), lambda refusal, error: self.onStreamChecked(check, refusal), screen=self)
			else:  # a menu is open
				self.streamTimer.start(StreamCheck.INTERVAL_MS, True)

	def onStreamChecked(self, check, refusal):
		if check is not self.streamCheck or self.loading is not None or self.isOver or not self.isStreamInDoubt():
			return  # there is another title by now, or a picture
		printl(f"no picture yet, the server says: {refusal}", self, "I")
		if check.take(refusal):
			if refusal == self.plexInstance.STREAM_CUT:
				text = _("The server can not read the file of this title.")
			else:
				text = _("The server does not send this title (HTTP error %s).\nTry another playback type for this server.") % refusal
			Notifications.AddNotification(MessageBox, text, type=MessageBox.TYPE_ERROR, timeout=20)
			self.leavePlayer()
		elif check.isOpen:
			self.streamTimer.start(StreamCheck.INTERVAL_MS, True)

	def startTimelineWatcher(self, clock=None):
		self.timelineWatcher = eTimer()
		self.timelineWatcher.callback.append(self.updateTimeline)

		# our own clock, because in transcoded HLS the decoder never has a
		# position to offer. Starts at the resume point so the very first
		# report already lands where playback actually is, not at zero
		self.playbackClock = clock
		if clock is None:
			self.playbackClock = PlaybackClock()
			# a title played from the start although it has a resume point
			# starts at zero: a stream without a position of its own was
			# reported ahead by the resume point and started too late next time
			self.playbackClock.start(int(self.resumeStamp) if self.resume and self.resumeStamp else 0)

		if self.mainFilm is None or self.ENIGMA_SERVICE_ID in players.PROGRAMS:
			self.filmPosition = None
		else:
			if clock is None or self.filmPosition is None:
				from .DP_MainFilm import filmServer  # only for those who play a DVD
				self.filmPosition = FilmPosition(self.playbackClock, filmServer)

		# the timer only fires after its interval, so the server would not
		# hear about this playback for another interval: report at once
		self.updateTimeline()

		# here and nowhere else: not every kind of playback has an event later
		# that could do it, a transcoded one has none
		self.timelineWatcher.start(TIMELINE_INTERVAL_MS, False)

	def pauseService(self):
		# the last word of the decoder before the pause. While it lasts the
		# clock is all there is, see getPlaybackPosition(), and it has not
		# heard from the decoder since the last report, up to five seconds
		# ago - much longer ago in playback time after winding
		self.getPlaybackPosition()

		# paused at 2x or 4x the service forgets where it was, and the end of
		# the pause started the title all over again, without sound
		self.stopWinding()

		# the report timer is NOT stopped: a paused playback goes on being
		# reported, as paused, for as long as the pause lasts. The clock and
		# the report of the pause itself follow the seek state this ends in,
		# see onSeekStateChanged()
		super().pauseService()

	def onSeekStateChanged(self, state):
		"""Follow the pause: stop and restart our clock, and tell the server.

		enigma2 calls this with every seek state it settles on. Not
		pauseService() and unPauseService():

		- unPauseService() is not the only way out of a pause. With "last
				speed" picked for the pause key in the image's seek settings that
				key ends the pause through setSeekState();
		- a pause can be turned down by enigma2 (a service that cannot pause).

		The state is read from self.seekstate, as updateTimeline() reads it:
		while winding by jumps the state handed over is a made-up one.
		"""
		paused = (self.seekstate == self.SEEK_STATE_PAUSE)

		if self.playbackClock is not None:
			if paused:
				self.playbackClock.pause()
			else:
				self.playbackClock.resume()
		if self.filmPosition is not None and paused != self.reportedPaused:
			self.filmPosition.onJump()  # enigma2 makes one for each pause

		if paused != self.reportedPaused:
			self.reportedPaused = paused
			self.setHeartbeat(paused)

			if self.timelineWatcher is not None:
				# now, not at the next tick up to five seconds away ...
				self.updateTimeline()

				# ... and the next one a whole interval after this. Started
				# rather than left alone: bufferEmpty() stops this timer too,
				# and the end of a pause has always set it going again
				self.timelineWatcher.start(TIMELINE_INTERVAL_MS, False)

	def showStateOnDisplay(self, state):
		"""What the InfoBarPVRState of the image does for its own player: the sign for play or pause."""
		text = state[3]
		sign = {">": 0, "||": 1, "END": 2}.get(text, {">": 3, "<": 4}.get(text[:1], 5))
		for x in self.onChangedEntry:
			x(text, "" if sign < 3 else text.split()[-1], sign)

	def showSpeed(self, state):
		"""
		In front of the title, where every skin has a place for it and a long title does not push it out.

		@param state: as enigma2 hands it over, while winding by jumps self.seekstate says nothing of the speed
		"""
		title = self.getTitle()
		if title and self.loading is None:  # otherwise it is not known yet
			speed = state[3] if state[1] else f"> 1{state[3]}x" if state[2] else ""
			self["mediaTitle"].setText(f"{speed}   {title}" if speed else title)

	def setHeartbeat(self, isWanted):
		"""A server ends the transcoding when nobody asks for more in a long pause."""
		if isWanted and self.playbackType == "1" and self.universalTranscoder:
			if self.transcoderHeartbeat is None:
				self.transcoderHeartbeat = eTimer()
				self.transcoderHeartbeat.callback.append(self.keepTranscoderAlive)
			self.transcoderHeartbeat.start(10000, False)
		elif self.transcoderHeartbeat is not None:
			self.transcoderHeartbeat.stop()

	def unPauseService(self):
		# the one of the image also ends winding by jumps, which left the sound
		# off for good, and takes the pause off the display
		isPlaying = self.isPlayingNormally()  # enigma2 comes here with each OK
		result = super().unPauseService()
		self.showSpeed(self.SEEK_STATE_PLAY)  # enigma2 does not tell the end of winding by jumps
		self.skipToggleShow = False  # okPressed() takes care of that, after PLAY the next OK would do nothing
		if not isPlaying:
			self.hide()
		# clock and report: onSeekStateChanged(), called by setSeekState()
		return result  # OpenViX: 0 hands OK on to the info bar

	def isPlayingNormally(self):
		return self.seekstate == self.SEEK_STATE_PLAY and not getattr(self, "seekAction", 0)  # only openATV winds by jumps

	def setSeekState(self, state):
		if self.filmPosition is not None and self.seekstate != state:
			self.getPlaybackPosition()  # sets the clock
			self.filmPosition.server.onPause(self.filmPosition.clock.getPosition() if state == self.SEEK_STATE_PAUSE else None)
		return super().setSeekState(state)

	def endWinding(self):
		"""Winding by jumps turns the sound off until it ends."""
		if getattr(self, "seekAction", 0):  # only openATV winds like this
			self.seekAction = 0
			self.LastseekAction = False
			self.doPause(False)

	def stopWinding(self):
		"""What PLAY does, also with the speeds of the player menu."""
		self.endWinding()
		if not self.seekstate[0] and (self.seekstate[1] or self.seekstate[2]):
			self.setSeekState(self.SEEK_STATE_PLAY)

	def DoSeekAction(self):
		"""
		One step of winding by jumps, only openATV calls it, on a repeating
		timer. A jump over HTTP takes longer than its interval, and enigma2 makes
		up for each tick it missed before it looks at the remote again: a key had
		to wait for half a minute. So the next tick counts from the end of the jump.
		"""
		end = self.getEndOfWinding()
		if end is not None:
			self.endWinding()
			self.doSeek(end)
			self.setSeekState(self.SEEK_STATE_PLAY)
		else:
			self.isJumpShortened = False
			super().DoSeekAction()
			if self.isJumpShortened:  # enigma2 makes them longer than asked for while the player does not follow
				self.endWinding()
				self.setSeekState(self.SEEK_STATE_PLAY)
			elif self.activityTimer.isActive():  # not after a pause or the end of the title
				self.activityTimer.start(int(config.seek.withjumps_repeat_ms.value), False)

	def getEndOfWinding(self):
		"""
		One second before the end if the next jump goes further than that, enigma2
		would jump on behind it for ever. The length of the server comes first: the
		player only guesses that of a .ts file, and of a converted title it adds up
		the pieces, which can be seconds more than there is to play. Who is past one
		of them is not sent back to it. The players of ServiceApp do not know the
		length of a converted title at all.
		"""
		# up to that speed the service winds itself, or enigma2 jumps to targets and knows the end
		if self.seekAction <= int(config.seek.withjumps_after_ff_speed.value) or getattr(self, "seekJumpSpeed", 0):
			return None

		position, length = self.getPlayPosition(), self.getPlayLength()
		if position is None or position[0]:
			return None

		lastSecond = (self.getMediaDuration() - 1) * PTS
		if self.isJumpOnItsWay():  # our clock may run ahead of the end, the player is not there
			position = 0, min(int(self.playbackClock.getPosition() * PTS), max(position[1], lastSecond))
		if length is None or length[0] or length[1] < 2 * PTS:
			if not position[1] < lastSecond + PTS:
				return None
			end = lastSecond
		else:
			end = length[1] - PTS

		if lastSecond < end and position[1] < lastSecond + PTS:
			end = lastSecond
		elif position[1] >= end:  # also in the very last second, where a jump can land
			end = max(end, lastSecond)
		jump = self.seekAction * int(config.seek.withjumps_forwards_ms.value) * PTS // 1000
		return end if position[1] + jump >= end else None

	def getTitle(self):
		# applySkin asks for the title while the version-selection dialog is
		# still open, i.e. before playerData is filled - never crash here
		try:
			return str(self.playerData[self.currentIndex]['videoData']['title'])
		except (KeyError, TypeError, IndexError):
			return ""

	def setPlayerData(self):
		self.playbackData = self.playerData[self.currentIndex]
		self.videoData = self.playbackData["videoData"]
		self.setMainFilm(self.playbackData.get("mainFilm"))

		self.resumeStamp = int(self.playbackData["resumeStamp"]) * self.timeFactor / 1000  # plex stores seconds * 1000
		self.server = str(self.playbackData["server"])
		self.id = str(self.playbackData["id"])
		self.playSessionID = self.playbackData.get("playSessionID")

		# what the queue of reports (sessionReports) tells one playback from
		# another by. Ours, and new with every title: the server's session id
		# will not do, an extra started after a title carries the id of that
		# title (playLibraryMedia() only mints one when there is none), and
		# the reports of a playback already closed are refused
		self.reportsPlayback = object()
		self.url = str(self.playbackData["playUrl"])
		self.transcodingSession = str(self.playbackData["transcodingSession"])
		self.playbackType = str(self.playbackData["playbackType"])
		self.universalTranscoder = self.playbackData["universalTranscoder"]

		self.title = self.videoData.get("title", "")
		self["mediaTitle"].setText(self.title)

		self.shortDescription = self.videoData.get("summary", "")
		self["shortDescription"].setText(self.shortDescription)

	def setMainFilm(self, film):
		"""
		A server takes the first part of a DVD for all of it. What it hears and what it
		says is stretched to the real length, else a film was watched after a third of it.
		"""
		self.mainFilm, self.timeFactor, self.isLengthKnown = film, 1, True
		if film is not None:
			atServer = int(self.videoData.get("duration") or 0)
			self.isLengthKnown = atServer > 300000  # a title that short has no resume point at the servers
			if atServer > 0:
				self.timeFactor = film.duration * 1000 / atServer
			ends = [*film.chapters[1:], int(film.duration)]
			chapters = [{"title": "", "start": start, "end": end} for start, end in zip(film.chapters, ends)]
			self.videoData = {**self.videoData, "duration": int(film.duration * 1000), "markers": [], "chapters": chapters}

	def getReport(self, state, position, duration, hasFailed=False):
		library = self.plexInstance
		if not self.isLengthKnown and position < duration * END_OF_TITLE:
			position = 0  # Jellyfin takes a short title for watched at the first position
			hasFailed = hasFailed or state == "stopped"  # Emby at the end of the playback
		position, duration = int(position / self.timeFactor), int(duration / self.timeFactor)
		return library.getReport(state, self.server, self.id, position, duration, self.playSessionID, hasFailed)

	def __evUpdatedBufferInfo(self):
		if self.playbackType == "2":
			self.bufferFull()
		else:
			self.bufferInfo()

	def okPressed(self):
		"""enigma2 ends a pause or the winding when OK is pressed, and openATV opens the info bar when it is released: one of them is enough."""
		self.isOkUsed = not self.isPlayingNormally()
		return 0  # the others want it as well

	def toggleShow(self):
		if self.isOkUsed:  # pressed for an offer or to go on, this is its release
			self.isOkUsed = False
		else:
			if self.playbackType != "2":
				self.bufferInfo()
			if self.shown:  # enigma2 would look for the event of a channel
				self.hide()
				if self.loading is None and config.plugins.dreamplex.okShowsInfo.value:
					self.showTitleInfo()
			else:
				super().toggleShow()

	def bufferInfo(self):
		if self.ENIGMA_SERVICE_ID in players.PROGRAMS:
			return  # they often do not know it, and enigma2 then crashes: a tuple with nothing in it, which no "except" catches
		try:
			percent, averageIn, averageOut = self.session.nav.getCurrentService().streamed().getBufferCharge()[:3]
		except Exception as e:  # there is no service, or it is not a stream
			printl(f"nothing is known about the buffer: {e}", self, "D")
			return

		self["bufferslider"].setValue(int(percent) if percent > 10 else 1)

		if percent > 95:
			self.bufferFull()
		elif percent == 0 and averageIn and averageOut:
			self.bufferEmpty()

	def __evAudioDecodeError(self):
		try:
			currPlay = self.session.nav.getCurrentService()
			sTagAudioCodec = currPlay.info().getInfoString(iServiceInformation.sTagAudioCodec)
			printl(f"audio-codec {sTagAudioCodec} can't be decoded by hardware", self, "I")
			Notifications.AddNotification(MessageBox, _("This Box can't decode %s streams!") % sTagAudioCodec, type=MessageBox.TYPE_INFO, timeout=10)

		except Exception as e:
			printl(f"exception: {e}", self, "W")

	def __evVideoDecodeError(self):
		try:
			currPlay = self.session.nav.getCurrentService()
			sTagVideoCodec = currPlay.info().getInfoString(iServiceInformation.sTagVideoCodec)
			printl(f"video-codec {sTagVideoCodec} can't be decoded by hardware", self, "I")
			Notifications.AddNotification(MessageBox, _("This Box can't decode %s streams!") % sTagVideoCodec, type=MessageBox.TYPE_INFO, timeout=10)

		except Exception as e:
			printl(f"exception: {e}", self, "W")

	def __evPluginError(self):
		try:
			currPlay = self.session.nav.getCurrentService()
			message = currPlay.info().getInfoString(iServiceInformation.sUser + 12)
			printl(f"[PlexPlayer] PluginError {message}", self, "I")
			self.notifyPluginError(message)

		except Exception as e:
			printl(f"exception: {e}", self, "W")

	def notifyPluginError(self, message):
		"""Tells the user what the 4097 service reports as its error. On a box
		with no GStreamer video sink that report names the video's codec ("H.265
		decoder not available"), and it is not the codec: say what is missing.
		Once per player: the service raises its error again after every seek,
		and keeps it until the end of the stream."""

		if isMissingVideoSinkError(message):
			printl("this box has no GStreamer video sink", self, "W")
			if self.missingVideoSinkNotified:
				return
			self.missingVideoSinkNotified = True
			text = _("The video cannot be shown: the package gstreamer1.0-plugin-dvbmediasink is missing on this receiver.\nInstall it from the feed and restart the interface.")
			timeout = 30  # there is a package name to take down
		else:
			text = _("Your Box can't decode this video stream!\n%s") % message
			timeout = 10
		Notifications.AddNotification(MessageBox, text, type=MessageBox.TYPE_INFO, timeout=timeout)

	def __evEOF(self):
		printl("the end of the stream", self, "I")

		try:
			service = self.session.nav.getCurrentService()
			err = service.info().getInfoString(iServiceInformation.sUser + 12) if service else ""
			if err:
				printl(f"Error: {err}", self, "W")
				self.notifyPluginError(err)

		except Exception as e:
			printl(f"exception: {e}", self, "W")

	def seekWatcher(self, *args):
		"""
		One attempt at the resume seek. This is the main loop, whatever the name
		of the timer says: the timer repeats it, nothing in here may wait.
		"""

		if self.resumeStamp is not None:
			try:
				self.seekToStartPos()
			except Exception as e:
				printl(f"no jump to the resume point: {e}", self, "W")
				self.resumeStamp = None

		if self.resumeStamp is None and self.seekwatcherThread is not None:
			self.seekwatcherThread.stop()
			printl("seekWatcher finished", self, "I")

	def seekToStartPos(self):
		service = self.session.nav.getCurrentService()
		seek = service and service.seek()
		if seek:
			position = seek.getPlayPosition()
			length = seek.getLength()
			printl(f"position: {position}, length: {length}", self, "D")

			# an answer of 0 is a good one
			isPlaying = not position[0] and (length[0] or length[1] > 0)
			if not isPlaying or position[1] < PTS:  # the first second
				self.mhSeekHack += 1
				# with what the server transcodes the decoder never has a position
				if self.mhSeekHack < (RESUME_ATTEMPTS if isPlaying or self.playbackType == "1" else RESUME_ATTEMPTS_NO_POSITION):
					return

			if self.getSeek() is not None:  # else enigma2 turns the jump down
				self.mhSeekHack = 0
				printl(f"seeking to {self.resumeStamp}s", self, "D")
				self.doSeek(int(self.resumeStamp * PTS))
				self.resumeStamp = None

	def bufferFull(self):
		# the seek state is left alone: a pause or winding ended by itself as
		# soon as the buffer was full, or the bar was called up in a pause.
		# Nor is a timer started that runs: it would never get to its report
		# while the buffer goes on telling how full it is
		if self.timelineWatcher is not None and not self.timelineWatcher.isActive():
			self.timelineWatcher.start(TIMELINE_INTERVAL_MS, False)

	def bufferEmpty(self):
		if self.timelineWatcher is not None:
			self.timelineWatcher.stop()

	def leavePlayer(self):
		self.leavePlayerConfirmed(True)

	def exitFunction(self):
		mode = config.plugins.dreamplex.exitFunction.value
		if self.shown and self.loading is None:  # as with TV: what is in front of the picture goes first
			self.hide()

		elif mode == "3" and self.loading is None:
			self.session.openWithCallback(self.onExitAnswered, MessageBox, _("Stop playback?"), MessageBox.TYPE_YESNO)

		elif mode == "2" and self.loading is None and self.currentIndex in self.playerData:
			self.playerData[self.currentIndex].update({"playbackClock": self.playbackClock, "filmPosition": self.filmPosition})
			self.tempPoster = None  # the title goes on, and so does its cover on the display
			self.close((True, (self.playerData, self.ptr, self.id, self.currentIndex)))

		elif mode != "0":  # while a title is loading there is nothing to go on with
			self.leavePlayer()

	def onExitAnswered(self, answer=False):
		if answer and not self.isOver:  # the title may have ended meanwhile
			self.leavePlayer()

	def onPlayerClosed(self):
		"""No timer may outlive the player."""
		config.misc.standbyCounter.removeNotifier(self.onStandby)
		self.stopWatchers()
		self.endWinding()
		self.removeTempPoster()

		# enigma2 forgets these two of its InfoBarShowHide and InfoBarScreenSaver, two more for each title
		for name in ("hideVBILineScreen", "screenSaver"):
			dialog = getattr(self, name, None)
			if dialog is not None:
				self.session.deleteDialog(dialog)

	def removeTempPoster(self):
		if self.tempPoster is not None:
			for name in self.DISPLAY_POSTERS:
				if fileExists(name):
					remove(name)
		self.tempPoster = None

	def stopWatchers(self):
		for watcher in (self.seekwatcherThread, self.subtitleWatcher, self.audioWatcher, self.timelineWatcher, self.transcoderHeartbeat, self.skipTimer, self.streamTimer):
			if watcher is not None:
				watcher.stop()

	def onStandby(self, configElement):
		"""
		The sleep timer or the power key: the service is stopped already. The
		server hears it now, the player closes when the receiver is back.
		"""
		if not self.isOver:
			self.isOver = True
			self.stopWatchers()
			self.reportEnd()
			self.loading = object()  # an answer on its way must not start to play now
			# else the stream starts again from the beginning on the way out
			if Standby.inStandby is not None and hasattr(Standby.inStandby, "prev_running_service"):
				Standby.inStandby.prev_running_service = None

	def leaveAfterStandby(self):
		if self.isOver:
			self.session.nav.stopService()
			self.close((False, ))

	def leavePlayerConfirmed(self, answer):
		self.reportEnd(answer == "EOF")

		self.stopWatchers()

		# we stop playback here
		self.session.nav.stopService()
		self.seek = None

		self.isOver = True
		if self.execing:
			self.close((False, self.getTitleData()) if answer == "EOF" and self.isSeen and not self.isExtraData else (False, ))
		# else a menu is open, enigma2 only closes the screen on top: leaveAfterStandby()

	def doEofInternal(self, playing):
		# winding to the end tells it twice, and the next title may be on its way
		if self.isOver or self.loading is not None:
			return

		if self.autoPlayMode and self.nextPlaylistEntryAvailable():
			self.playNextEntry(EOF=True)
		else:
			self.leavePlayerConfirmed("EOF")

	def nextPlaylistEntryAvailable(self):
		return self.currentIndex < self.listCount  # listCount is the last index

	def reportEnd(self, EOF=False):
		# not again while the next title loads: the position of the clock would
		# take the place of the one the title before was left at
		if self.loading is None:
			self.handleProgress(EOF)
			if self.playbackType == "1":
				self.stopTranscoding()
			if self.mainFilm is not None:
				from .DP_MainFilm import filmServer
				filmServer.stop()

	def handleProgress(self, EOF=False):
		# this playback is over, whatever is found out below: its progress
		# report still waiting to leave is thrown away and none is taken after
		# this. Here, and not next to the stop report - there are ways out of
		# this function that send no stop report at all
		library = self.plexInstance
		self.isSeen = False
		sessionReports.close(self.reportsPlayback)

		# ... and the next title of a list starts out not paused: left set, its
		# service start would pass for the end of a pause and report the new
		# title before its report timer has been set up
		self.reportedPaused = False

		# the decoder when it knows, our own clock with HLS
		currentTime = self.getPlaybackPosition() or 0
		totalTime = self.getMediaDuration()
		printl(f"played {currentTime} of {totalTime} secs, end of the stream: {EOF}", self, "I")

		hasFailed = self.isStreamInDoubt()
		if hasFailed:  # nothing of it was seen
			currentTime = self.streamCheck.before
		elif currentTime > 0 and totalTime > 0:
			if EOF:
				if currentTime < totalTime * END_OF_TITLE:
					printl("the stream ended, not the title", self, "W")
				else:
					# the server takes a title for watched by its position
					currentTime = totalTime
					self.isSeen = True
		elif not EOF:
			# taken for the end, it would mark a title as watched that nobody has seen
			printl("no valid play position, reporting nothing", self, "D")
			return

		if self.timelineWatcher is not None:
			self.timelineWatcher.stop()

		# closes the session on the server side: without it the box
		# lingers in the dashboard until the entry times out. Queued
		# behind whatever report is on its way, so the server gets
		# them in this order, and nobody waits here for the answer
		request = self.getReport("stopped", currentTime, totalTime, hasFailed)
		sessionReports.send(lambda: library.send(request))

	def keepTranscoderAlive(self):
		# periodic ping: must not stall playback if the server is slow. Not
		# through the queue of session reports: it says nothing about where
		# the playback is, and one every ten seconds must never pile up in
		# front of a stop report on a slow server
		library = self.plexInstance  # a closed player has none any more when the thread asks for it
		request = library.getPing(self.server, self.transcodingSession)
		fireAndForget(lambda: library.send(request))

	def stopTranscoding(self):
		# sent while leaving playback: no answer needed, never block on it.
		# Through the queue, so it reaches the server after the stop report
		library = self.plexInstance
		request = library.getTranscodingStop(self.server, self.transcodingSession, self.universalTranscoder)
		sessionReports.send(lambda: library.send(request))

	def startAudioWatcher(self):
		if config.plugins.dreamplex.autoLanguage.value:
			self.audioAttempts = AUDIO_ATTEMPTS
			if self.audioWatcher is None:
				self.audioWatcher = eTimer()
				self.audioWatcher.callback.append(self.audioTrackWatcher)
			self.audioWatcher.start(AUDIO_INTERVAL_MS, False)

	def audioTrackWatcher(self):
		self.audioAttempts -= 1
		if self.setAudioTrack() or self.audioAttempts <= 0:
			self.audioWatcher.stop()

	def getMediaDuration(self):
		"""Length in seconds, from the metadata rather than the decoder.

		getPlayLength() has nothing to say about a transcoded HLS stream,
		so the only reliable source is what the server told us about the
		media when it was opened.
		"""
		try:
			duration = int(self.videoData.get("duration", 0))
		except (AttributeError, TypeError, ValueError):
			return 0

		if duration > 0:
			return duration // 1000  # plex reports milliseconds

		# no metadata: fall back to the decoder, which is right for a
		# plain file even if it is useless for HLS
		length = self.getPlayLength()
		return length[1] // PTS if length is not None and length[0] == 0 and length[1] > 0 else 0

	def getPlaybackPosition(self):
		"""Seconds into the media: the decoder when it knows, our clock when
		it does not.

		getPlayPosition() returns (result, pts) and the pts only means
		something when result is 0 - which in transcoded HLS is never, so
		there the PlaybackClock estimate is all there is. When the decoder
		IS valid (plain files) it wins and the clock is resynced to it.

		A valid answer of zero is not an answer either. With a file played
		directly the decoder says (0, 0) for as long as a pause lasts, from
		the very first read after it, and goes on saying so for the first
		moments after the pause ends (measured by the DreamFin fork, which
		shares this player, on OpenATV 7.6 with GStreamer 1.28). It is the
		same zero a title started at its resume point gives before the jump
		there has run.

		The clock knows better in all three: it stands still during a pause
		(onSeekStateChanged()), the decoder set it just before the pause
		(pauseService()), it starts at the resume point, and a jump moves it
		(doSeek(), doSeekRelative()). In the first second of a title played
		from the start the clock says zero by itself.
		"""
		position = self.getPlayPosition()
		seconds = position[1] // PTS if position is not None and position[0] == 0 else 0

		if self.filmPosition is not None and self.filmPosition.isWaiting():
			result = self.playbackClock.tell()  # setting the clock to its own full second would stop it
		elif seconds > 0 and not self.isJumping(seconds):
			if self.playbackClock is not None:
				self.playbackClock.syncTo(seconds)
			result = seconds
		else:
			result = self.playbackClock.tell() if self.playbackClock is not None else None
		return result

	def isJumping(self, seconds):
		"""
		The decoder is still at the place before a jump, or at the start while
		the jump to the resume point has not even run. Reported to the server
		it would be the new resume point.
		"""
		if self.jumpEnd and (self.playbackClock is None or monotonic() > self.jumpEnd or abs(seconds - self.playbackClock.tell()) <= JUMP_DISTANCE):
			self.jumpEnd = 0
		return self.jumpEnd > 0

	def isJumpOnItsWay(self):
		"""The player has a position, but not yet the one it was told to jump to."""
		position = self.getPlayPosition()
		return self.playbackClock is not None and position is not None and position[0] == 0 and self.isJumping(position[1] // PTS)

	def doSeek(self, pts):
		# keep the clock on the jump target, otherwise every resume or
		# absolute seek in HLS would leave the estimate at the old spot
		# - but not when enigma2 turns the jump down
		if self.playbackClock is not None and pts is not None and pts >= 0 and self.getSeek() is not None:
			self.playbackClock.syncTo(pts // PTS)
			self.jumpEnd = monotonic() + JUMP_SECONDS
			if self.filmPosition is not None:
				self.filmPosition.server.onJump()
				self.filmPosition.onJump()

		super().doSeek(pts)

	def doSeekRelative(self, pts):
		position, start, target = self.getPlayPosition(), None, 0
		# enigma2 would start from the position that it takes for the right one. The
		# players of ServiceApp need a moment for a jump: the next one started from
		# the place before the first, and winding never got to the end
		isBehind = self.filmPosition is not None or self.isJumpOnItsWay()
		if isBehind:
			start = self.playbackClock.getPosition()
		elif position is not None and position[0] == 0:
			start = position[1] / PTS
		if start is not None:
			target = start + pts / PTS
		# behind the end is a black picture, or the player stops at once and the
		# title does not count as watched
		isTooFar = start is not None and start < self.getMediaDuration() - 2 < target
		self.isJumpShortened = isTooFar
		if pts and (isBehind or isTooFar):
			self.skipTo(max(0, target))
			if config.usage.show_infobar_on_skip.value:
				self.showAfterSeek()
			return

		seek = self.getSeek()
		# enigma2 turns it down too as long as the length is not known
		if self.playbackClock is not None and pts is not None and seek is not None and seek.getLength()[1] >= 1:
			self.playbackClock.add(int(pts / PTS))
			self.jumpEnd = monotonic() + JUMP_SECONDS

		super().doSeekRelative(pts)

	def updateTimeline(self):
		# decoder position when valid, own clock in transcoded HLS. The length
		# has to come from the metadata: a transcoded HLS stream has none
		currentTime = self.getPlaybackPosition()
		totalTime = self.getMediaDuration()

		if currentTime is None or totalTime <= 0:
			printl("no position or duration to report", self, "D")
			return

		if self.calculateEndingTime:
			self["endingTime"].setText(strftime("%H:%M:%S", localtime(time() + totalTime - currentTime)))
		else:
			self["endingTime"].hide()

		if self.isStreamInDoubt():  # the clock counts in front of a black picture, too
			currentTime = self.streamCheck.start

		# only a real pause is "paused"; everything else - playing,
		# buffering (throttled server), fast forward - is the user
		# watching, so report "playing"
		state = "paused" if self.seekstate == self.SEEK_STATE_PAUSE else "playing"

		printl(f"{state} time: {currentTime} secs of {totalTime}", self, "D")

		# this runs on a timer WHILE playing: a slow server here would
		# stutter the GUI on every tick, so it goes out in the background.
		# Through the queue, under the key of this playback: one report
		# at a time, in order, and none once the playback is closed
		library = self.plexInstance
		request = self.getReport(state, currentTime, totalTime)
		sessionReports.sendProgress(self.reportsPlayback, lambda: library.send(request))

	def getPlayerState(self):
		"""For the apps, in milliseconds. {} without a title."""
		if not self.getPlayer():
			return {}

		isLoading = self.loading is not None
		if isLoading:
			state = "buffering"
		elif self.seekstate == self.SEEK_STATE_PAUSE:
			state = "paused"
		else:  # also while winding
			state = "playing"

		library = self.plexInstance
		host, x, port = (self.selection[1]["server"] if isLoading else self.server).rpartition(":")
		return {
			"duration": 0 if isLoading else self.getMediaDuration() * 1000,
			"progress": 0 if isLoading else (self.getPlaybackPosition() or 0) * 1000,
			"state": state,
			"lastKey": f"/library/metadata/{self.media_id if isLoading else self.id}",
			"queue": self.selection[1].get("queue"),
			"streams": {} if isLoading else self.getStreams(),
			"server": (library.http, host, port, library.machineIdentifier or library.g_serverConfig.machineIdentifier.value)
		}

	def getStreams(self):
		"""@return: sound and subtitles by their numbers at the server, {} if they can not be changed"""
		streams = {}
		tracks = self.playbackData.get("tracks") or {}
		if self.playbackType != "1" and tracks.get("2"):  # else the server has put one of them into the stream
			sound = self.getServiceInterface("audioTracks")
			position = sound.getCurrentTrack() if sound else -1
			if 0 <= position < len(tracks["2"]):
				streams["audioStreamID"] = tracks["2"][position].get("id")
			chosen = getattr(self, "selected_subtitle", None)
			isInside = chosen and chosen[0] in self.INSIDE and 0 <= chosen[1] < len(tracks["3"])
			streams["subtitleStreamID"] = tracks["3"][chosen[1]].get("id") if isInside else 0
		return streams

	def setStreams(self, audioId=None, subtitleId=None):
		"""An app wants another sound or other subtitles, "0" for none. None: as they are"""
		if self.loading is None and self.getStreams():
			tracks = self.playbackData["tracks"]
			position = next((x for x, track in enumerate(tracks["2"]) if track.get("id") == audioId), None)
			sound = self.getServiceInterface("audioTracks")
			if position is not None and sound:
				sound.selectTrack(position)
				self.tellServer(self.plexInstance.setAudioById, audioId, tracks["2"][position])

			position = next((x for x, track in enumerate(tracks["3"]) if track.get("id") == subtitleId), None)
			if subtitleId == "0":
				self.disableSubtitleNow()
				if tracks["3"]:
					self.tellServer(self.plexInstance.setSubtitleById, 0, tracks["3"][0])
			elif position is not None:
				subtitles = self.getServiceInterface("subtitle")
				track = next((x for x in (subtitles.getSubtitleList() if subtitles else None) or [] if x[0] in self.INSIDE and x[1] == position), None)
				if track is not None:
					self.enableSubtitleNow(track)
					self.tellServer(self.plexInstance.setSubtitleById, subtitleId, tracks["3"][position])

	def tellServer(self, setStream, streamId, track):
		server = self.server
		fireAndForget(lambda: setStream(server, streamId, track["partid"]))

	def getPlayer(self):
		hasTitle = self.selection is not None and not self.isOver and self.seekstate != self.SEEK_STATE_EOF
		return {"video": {"playerid": 1, "type": "video"}} if hasTitle else {}

	def setAudioTrack(self):
		"""
		Switch to the first audio track in the language of the receiver.

		@return: True when there is nothing left to do
		"""
		done = False
		try:
			tracks = self.getServiceInterface("audioTracks")
			count = tracks.getNumberOfTracks() if tracks else 0
			if count:
				wanted = self.getLanguageName(language.getLanguage()[:2])
				names = [tracks.getTrackInfo(x).getLanguage() for x in range(count)]
				if self.mainFilm is not None and len(self.mainFilm.languages) == count:  # only the IFO of a DVD knows them
					names = [self.mainFilm.languages[x] for x in sorted(self.mainFilm.languages)]
				names = [self.getLanguageName(x) for x in names]
				printl(f"audio tracks: {names} wanted: {wanted}", self, "D")
				current = tracks.getCurrentTrack()
				if wanted in names and (not 0 <= current < count or names[current] != wanted):
					tracks.selectTrack(names.index(wanted))
				done = True
		except Exception as e:
			printl(f"audioTrack exception: {e}", self, "W")
			done = True
		return done

	def getLanguageName(self, code):
		return players.getLanguageName(code)

	def getServiceInterface(self, iface):
		service = self.session.nav.getCurrentService()  # self.service
		if service:
			attr = getattr(service, iface, None)
			if callable(attr):
				return attr()

		return None

	def seekToMinute(self, minutes):
		# EXIT in the dialog answers 0
		if minutes:
			printl(f"seeking to minute {minutes}", self, "I")
			self.skipTo(int(minutes) * 60)

	def seekManual(self):
		self.session.openWithCallback(self.seekToMinute, MinuteInput)

	def getPlayLength(self):
		try:
			return self.seek.getLength()
		except Exception:  # there is no service, or none that knows
			return None

	def getPlayPosition(self):
		try:
			position = self.seek.getPlayPosition()
		except Exception:
			return None

		if self.filmPosition is not None and position[0] == 0:
			position = 0, int(self.filmPosition.correct(position[1] / PTS) * PTS)
		return position

	def buildPosterData(self):
		# an episode shows the cover of its season, the picture of the episode
		# must not be stored as that
		data = self.selection[1]
		url = data.get("parentThumb", "") if self.isShow else ""
		if url:
			image_id = self.show_id
		else:
			image_id = self.media_id
			url = data.get("art" if self.isShow else "thumb", "")

		self.whatPoster = join(config.plugins.dreamplex.mediafolderpath.value, f"{self.plexInstance.getPicturePrefix()}_{image_id}_poster_{self.width}x{self.height}_v2.jpg")
		printl(f"what poster: {self.whatPoster}", self, "D")

		if fileExists(self.whatPoster):
			self.showPoster()
		else:
			self["poster"].hide()
			self.ptr = None
			self.removeTempPoster()  # that is the one of the title before
			if url:
				downloadToFile(getSizedUrl(url, self.width, self.height), self.whatPoster, self.plexInstance.get_hTokenForServer(data["server"]), self.onPosterLoaded, self)

	def preparePosterForExternalUsage(self):
		self.tempPoster = self.whatPoster
		for name in self.DISPLAY_POSTERS:
			try:
				copy2(self.whatPoster, name)
			except OSError as e:
				printl(f"no poster for the display: {e}", self, "W")
