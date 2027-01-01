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
from os import remove, walk
from os.path import exists, join
from random import shuffle
from types import SimpleNamespace

from enigma import ePicLoad, eSize, eTimer, gFont

from skin import parseFont
from Components.ActionMap import HelpableActionMap
from Components.config import config
from Components.Label import Label
from Components.Pixmap import MultiPixmap, Pixmap
from Components.ProgressBar import ProgressBar
from Components.ScrollLabel import ScrollLabel
from Components.Sources.List import List
from Screens.ChoiceBox import ChoiceBox
from Screens.MessageBox import MessageBox
from Tools.Directories import fileExists
from Tools.LoadPixmap import LoadPixmap
from Tools.TextBoundary import getTextBoundarySize

from . import _
from .DP_CleanUp import StoredFiles
from .DP_Config import defaultSkinsFolderPath
from .DP_Disc import discs
from .DP_Display import ShowsOnDisplay
from .DP_KeyStrip import ShowsKeys
from .DP_MediaFacts import mediaFacts
from .DP_Memory import libraryMemory
from .DP_MenuEntries import Plugin
from .DP_Players import players
from .DP_Server import DPS_Server
from .DP_Settings import DPS_Settings
from .DP_Theme import PlaysThemes
from .DP_ThreeD import threeD
from .DP_TitleMenu import TitleFunctions
from .DP_ViewFactory import getGuiElements, MEDIA_DETAILS, TITLE_ELEMENTS
from .DP_Wall import DPS_TitleDetails, similarTitles
from .DP_YouTube import YouTubeTrailer
from .DPH_Common import downloadToFile, durationToTime, fireAndForget, getLiveTv, getRatingValue, getSizedUrl, getSkinResolution, getXmlContent, loadPicture, pictureFit, printl2 as printl, runInThread
from .DPH_ScreenHelper import DPH_Filter, DPH_MultiColorFunctions, DPH_Screen, DPH_ScreenHelper, ShowsServerName
from .DPH_Singleton import Singleton
from .DPH_StillPicture import StillPicture


class RatingStars(ProgressBar):
	"""OpenViX drops the svg of a ProgressBar: it sets "alphatest" for each svg, and a slider has none."""

	def applySkin(self, desktop, parent):
		attributes = self.skinAttributes or []
		picture = next((value for name, value in attributes if name == "pixmap" and value.endswith(".svg")), None)
		if picture is None:
			return ProgressBar.applySkin(self, desktop, parent)
		self.skinAttributes = [x for x in attributes if x[0] != "pixmap"]
		isApplied = ProgressBar.applySkin(self, desktop, parent)
		self.skinAttributes = attributes
		size = self.instance.size()
		pixmap = LoadPixmap(picture, desktop, None, size.width(), size.height())
		if pixmap is not None:
			self.instance.setPixmap(pixmap)
		return isApplied


class DP_View(ShowsServerName, ShowsKeys, ShowsOnDisplay, DPH_Screen, DPH_ScreenHelper, DPH_MultiColorFunctions, DPH_Filter, TitleFunctions, PlaysThemes):

	ON_CLOSED_CAUSE_CHANGE_VIEW = 1

	onNumberKeyLastChar = "#"
	showMedia = False
	shownInFull = None  # the title that the info key has loaded everything of, with fast scrolling
	isFolder = False
	forceUpdate = False
	lastTagType = None
	sessionData = False

	# position in the "pixmaps" of the skin, the others are in DP_MediaFacts.py
	CHANNELS_PIXMAPS = {"2": 0, "3": 1, "6": 2, "7": 3, "8": 4, "9": 5}

	backdrop_postfix = ""
	poster_postfix = ""
	image_prefix = ""
	whatPoster = None
	whatBackdrop = None
	seenUrl = None
	unseenUrl = None
	refreshUrl = None
	details = None
	context = None
	resetPoster = True
	resetBackdrop = True
	posterHeight = None
	posterWidth = None
	backdropHeight = None
	backdropWidth = None
	EXpicloadPoster = None
	EXpicloadBackdrop = None
	changePoster = True
	changeBackdrop = True
	fastScroll = False
	viewStep = 0  # we use this to know the steps we did to store the changes form subviews
	pendingLoad = None  # the list that is on its way after an OK, EXIT drops it
	loadedStillPictureLib = False  # until we do not know if we can load the libs it will be false
	usedStillPicture = False
	refreshTimer = None  # the backdrop comes when the cursor rests
	posterTimer = None
	POSTER_DELAY = 150
	searching = False  # for the file that is wanted for the mapping
	selection = None  # this stores the current list entry of list

	seen = False  # the selected title
	watchStateChanged = False
	detailsPaneVisible = False  # is shortDescription or details visible
	autoPlayMode = False
	resumeMode = True
	currentFunctionLevel = "1"
	firstFunctionLevel = "1"  # of the next view, DP_LibMain sets it: the one with the key for the view stays while they are changed
	miniTvInUse = False
	chosenLevel = "1"  # by the user. In a folder level 1 is not there and 2 stands in for it
	keyOneDisabled = False
	playbackMode = "default"
	filterableContent = False

	def __init__(self, session, libraryName, loadLibraryFnc, viewParams):
		"""
		@param libraryName: movie, show, music
		@type loadLibraryFnc: is loadLibrary Function from Lib_class (eg DP_LibShows)
		@param viewParams: are the params for dynamic screen handling from skin params
		@return:
		"""
		DPH_Screen.__init__(self, session)
		self.initKeys()
		self.initDisplay()
		self.viewParams = viewParams
		self.miniTv = self.viewParams["settings"]["miniTv"]

		if self.miniTv:
			DPH_ScreenHelper.__init__(self, forceMiniTv=True)
		else:
			DPH_ScreenHelper.__init__(self)

		DPH_MultiColorFunctions.__init__(self)
		DPH_Filter.__init__(self)

		self.initScreen(libraryName)

		printl(f"viewParams: {self.viewParams}", self, "D")
		printl(f"libraryName: {libraryName}", self, "D")

		self.skinName = self.viewParams["settings"]["screen"]
		printl(f"self.skinName: {self.skinName}", self, "D")

		self.currentViewName = str(self.viewParams["settings"]["name"])
		printl(f"self.currentViewName: {self.currentViewName}", self, "D")

		self.currentViewType = str(self.viewParams["settings"]["type"])

		self.stillPictureEnabledInView = self.viewParams["settings"]["backdropVideos"]
		self.stillPictureEnabledInSettings = config.plugins.dreamplex.useBackdropVideos.value

		self.plexInstance = Singleton().getPlexInstance()

		self.libraryName = libraryName
		self.loadLibrary = loadLibraryFnc

		self.setListViewElementsCount()

		self.skinResolution = getSkinResolution()

		self.usePicCache = config.plugins.dreamplex.usePicCache.value

		self.currentEntryDataDict = {}  # viewStep: its list
		self.currentIndexDict = {}  # viewStep: where the cursor was
		self.mediaContainers = {}  # viewStep: the header of its list
		self.viewChangeStorage = {}  # viewStep: what its subView changed, as it was before

		# Initialise library list, the keys work on it before the first answer
		self.listViewList = self.beforeFilterListViewList = []
		self["listview"] = List([], True)

		self["actions"] = HelpableActionMap(self, "DP_View",
		{
			"ok": (self.onKeyOk, _("Open the selected entry")),
			"cancel": (self.onKeyCancel, _("Back")),
			"left": (self.onKeyLeft, _("Previous page")),
			"right": (self.onKeyRight, _("Next page")),
			"up": (self.onKeyUp, None),
			"down": (self.onKeyDown, None),
			"info": (self.onKeyInfo, _("show 'Details'")),
			"menu": (self.onKeyMenu, _("Menu of the title")),
			"video": (self.onKeyVideo, _("Extras and trailers")),
			"audio": (self.onKeyAudio, _("Choose the audio track")),
			"red": (self.onKeyRed, _("What stands beside this colour")),
			"yellow": (self.onKeyYellow, _("What stands beside this colour")),
			"blue": (self.onKeyBlue, _("What stands beside this colour")),
			"green": (self.onKeyGreen, _("What stands beside this colour")),
			"text": (self.onKeyText, _("Choose the subtitles")),
			"levelNext": (lambda: self.changeLevel(1), _("Other functions of the colour keys")),
			"levelPrevious": (lambda: self.changeLevel(-1), None),
			"scrollUp": (self.scrollUp, _("Scroll the description up")),
			"scrollDown": (self.scrollDown, _("Scroll the description down")),
		}, -2)

		self.guiElements = getGuiElements()

		# get needed config parameters
		self.mediaPath = config.plugins.dreamplex.mediafolderpath.value
		self.fastScroll = config.plugins.dreamplex.fastScroll.value
		self.liveTvInViews = config.plugins.dreamplex.liveTvInViews.value
		self.startWithFilterMode = config.plugins.dreamplex.startWithFilterMode.value

		# get data from plex library
		self.image_prefix = self.plexInstance.getPicturePrefix()

		# get server config
		self.serverConfig = self.plexInstance.getServerConfig()

		# init skin elements
		self.setMultiLevelElements(levels=3)

		self["totalLabel"] = Label()
		self["totalLabel"].setText(_("Total:"))
		self["total"] = Label()

		self["paginationLabel"] = Label()
		self["paginationLabel"].setText(_("Pages:"))
		self["pagination"] = Label()

		self["btn_red"] = Pixmap()
		self["btn_yellow"] = Pixmap()
		self["btn_blue"] = Pixmap()
		self["btn_green"] = Pixmap()

		self["btn_redText"] = Label()
		self["btn_yellowText"] = Label()
		self["btn_blueText"] = Label()
		self["btn_greenText"] = Label()
		self["threeD"] = Label("3D")

		self["sound"] = MultiPixmap()

		self["soundchannels"] = MultiPixmap()

		self["resolution"] = MultiPixmap()

		self["aspect"] = MultiPixmap()

		self["codec"] = MultiPixmap()

		self["rated"] = MultiPixmap()

		# rotating busy spinner + caption, shown while the library loads in
		# the background (see startBusy/stopBusy in DPH_ScreenHelper)
		self["busy"] = MultiPixmap()
		self["busy"].hide()
		self["busyText"] = Label()
		self["busyText"].hide()

		self["title"] = Label()
		self["grandparentTitle"] = Label()

		self["tag"] = Label()

		self["cast"] = Label()
		self["castLabel"] = Label()
		self["castLabel"].setText(_("Cast:"))

		self["shortDescription"] = ScrollLabel()

		self["subtitles"] = Label()
		self["subtitles"].setText(_("press 'Text'"))
		self["subtitlesLabel"] = Label()
		self["subtitlesLabel"].setText(_("Subtitles:"))

		self["audio"] = Label()
		self["audio"].setText(_("press 'Audio' or 'Radio'"))
		self["audioLabel"] = Label()
		self["audioLabel"].setText(_("Audio:"))

		self["info"] = Label()
		self["info"].setText(_("press 'Info'"))
		self["infoLabel"] = Label()
		self["infoLabel"].setText(_("Info:"))

		self["director"] = Label()
		self["directorLabel"] = Label()
		self["directorLabel"].setText(_("Director:"))

		self["writer"] = Label()
		self["writerLabel"] = Label()
		self["writerLabel"].setText(_("Writer:"))

		self["genre"] = Label()
		self["genreLabel"] = Label()
		self["genreLabel"].setText(_("Genre:"))

		self["year"] = Label()
		self["yearLabel"] = Label()
		self["yearLabel"].setText(_("Year:"))

		self["leafCount"] = Label()
		self["leafCountLabel"] = Label()
		self["leafCountLabel"].setText(_("Medias:"))

		self["unviewedLeafCount"] = Label()
		self["unviewedLeafCountLabel"] = Label()
		self["unviewedLeafCountLabel"].setText(_("Unseen:"))

		self["viewedLeafCount"] = Label()
		self["viewedLeafCountLabel"] = Label()
		self["viewedLeafCountLabel"].setText(_("Seen:"))

		self["childCount"] = Label()
		self["childCountLabel"] = Label()
		self["childCountLabel"].setText(_("Seasons:"))

		self["studio"] = Label()
		self["studioLabel"] = Label()
		self["studioLabel"].setText(_("Studio:"))

		self["duration"] = Label()
		self["durationLabel"] = Label()
		self["durationLabel"].setText(_("Runtime:"))

		self["backdrop"] = Pixmap()

		if self.liveTvInViews:
			self["backdrop"].hide()

		self["poster"] = Pixmap()
		self["rating_stars"] = RatingStars()

		# media details
		self["videoCodec"] = Label()
		self["videoCodecLabel"] = Label()
		self["videoCodecLabel"].setText(_("Video Codec:"))

		self["bitrate"] = Label()
		self["bitrateLabel"] = Label()
		self["bitrateLabel"].setText(_("Bitrate:"))

		self["videoFrameRate"] = Label()
		self["videoFrameRateLabel"] = Label()
		self["videoFrameRateLabel"].setText(_("Framerate:"))

		self["audioChannels"] = Label()
		self["audioChannelsLabel"] = Label()
		self["audioChannelsLabel"].setText(_("Audio Channels:"))

		self["aspectRatio"] = Label()
		self["aspectRatioLabel"] = Label()
		self["aspectRatioLabel"].setText(_("Aspect Ratio:"))

		self["videoResolution"] = Label()
		self["videoResolutionLabel"] = Label()
		self["videoResolutionLabel"].setText(_("Resolution:"))

		self["audioCodec"] = Label()
		self["audioCodecLabel"] = Label()
		self["audioCodecLabel"].setText(_("Audio Codec:"))

		self["file"] = Label()
		self["fileLabel"] = Label()
		self["fileLabel"].setText(_("File:"))

		self["casePic"] = Pixmap()

		# Poster
		self.EXpicloadPoster = ePicLoad()
		self.posterHeight = self.viewParams["settings"]["posterHeight"]
		self.posterWidth = self.viewParams["settings"]["posterWidth"]
		self.poster_postfix = f"_poster_{self.posterWidth}x{self.posterHeight}_v2.jpg"

		# Backdrops
		self.EXpicloadBackdrop = ePicLoad()
		self.backdropHeight = self.viewParams["settings"]["backdropHeight"]
		self.backdropWidth = self.viewParams["settings"]["backdropWidth"]
		self.backdrop_postfix = f"_backdrop_{self.backdropWidth}x{self.backdropHeight}_v2.jpg"

		# now we try to enable stillPictureSupport
		if self.stillPictureEnabledInSettings and self.stillPictureEnabledInView:
			# if liveTv is not stopped on startup we have to do so now
			if not config.plugins.dreamplex.stopLiveTvOnStartup.value:
				self.session.nav.stopService()

			try:
				self["stillPicture"] = StillPicture(session)  # this is working over an renderer
				# we use this to be able to resize the tv picture and show as backdrop
				self.loadedStillPictureLib = True

			except Exception as ex:
				printl(f"Exception: {ex}", self, "D")
				printl("was not able to import lib for stillpictures", self, "D")

				# we need this as dummy
				self["stillPicture"] = Label()
		else:
			# we need this as dummy
			self["stillPicture"] = Label()

		# stop the busy spinner timer if the screen is closed mid-load
		self.onClose.append(self.stopBusy)
		self.onClose.append(self.forgetSavedLists)

		# on layout finish we have to do some stuff
		self.onLayoutFinish.append(self.fitLabels)
		self.onLayoutFinish.append(self.processGuiElements)
		self.onLayoutFinish.append(self.finishLayout)
		self.onFirstExecBegin.append(self.getViewListData)

	def setListViewElementsCount(self):
		self.itemsPerPage = int(self.viewParams["settings"]['itemsPerPage'])

		printl(f"self.itemsPerPage: {self.itemsPerPage}", self, "D")

	def getViewListData(self):
		while self.viewStep > 0:  # a refresh from further down begins at the top again
			self.viewStep -= 1
			self.restoreElementsInViewStep()
		self.currentEntryDataDict = {}
		self.currentIndexDict = {}
		self.mediaContainers = {}

		self._load()

	def scrollUp(self):
		self["shortDescription"].pageUp()

	def scrollDown(self):
		self["shortDescription"].pageDown()

	def onKeyOk(self):
		# a second OK before the list is there would count one more level
		if self.pendingLoad is None:
			self.onEnter()

	def onKeyCancel(self):
		self.onLeave()

	def getFooterKeys(self):
		keys = ["digits", "exit"] if self.filterMode else ["digits", "channel", "exit"]
		data = self.selection[1] if self.selection is not None else None
		if data is not None:
			keys += ["ok", "menu", "scroll"]
			if self.fastScroll or self.hasTitlePage(data):
				keys.append("info")
			if "ratingKey" in data and self.serverConfig.loadExtraData.value in ("1", "2"):
				keys.append("video")
			if "ratingKey" in data and data.get("tagType") in ("Video", "Track"):
				keys += ["audio", "text"]
		return keys

	def hasTitlePage(self, data):
		return "ratingKey" in data and (data.get("tagType") == "Video" or data.get("type") in ("show", "season"))

	def onKeyInfo(self):
		"""The page of the title. With fast scrolling the first press loads what the list left out."""
		selection = self["listview"].getCurrent()
		if selection is not None and self.pendingLoad is None:  # else it is still loading
			if self.fastScroll and self.shownInFull is not selection[1]:
				self.showInFull()
			elif self.hasTitlePage(selection[1]):
				self.openTitlePage(selection)

	def showInFull(self):
		# for this title only, the next one is shown fast again
		self.showMedia = True
		self.refresh()
		self.showMedia = False
		self.shownInFull = self.selection[1] if self.selection is not None else None

	def openTitlePage(self, row):
		if config.plugins.dreamplex.useBackdropVideos.value and self.loadedStillPictureLib:
			self.stopBackdropVideo()
		states = ((self.seenPic, "seen"), (self.startedPic, "started"))
		entry = row[:3] + (next((name for picture, name in states if picture is not None and row[3] is picture), "unseen"),) + row[4:]
		# what the colour keys of this list are set to counts there as well
		modes = SimpleNamespace(entries=self.listViewList, autoPlayMode=self.autoPlayMode, resumeMode=self.resumeMode, playbackMode=str(self.playbackMode))
		self.session.openWithCallback(lambda answer=None: self.onTitlePageClosed(row[1], entry, answer), DPS_TitleDetails, entry, self.libraryName, modes)

	def onTitlePageClosed(self, data, entry, answer=None):
		if self.session.nav.getCurrentlyPlayingServiceReference() is None:  # something was played there
			self.sessionData = False
			if not config.plugins.dreamplex.stopLiveTvOnStartup.value and self.liveTvInViews:
				self.restoreLiveTv()
		if data.get("tagType") != "Video":  # episodes may have been watched
			self.refreshEntryViewState()
		elif answer is not None and answer is not entry:
			self.applyRefreshedViewState(data, [[answer]], None)
		if self.fastScroll:
			self.showInFull()
		else:
			self.refresh()

	def onKeyMenu(self):
		if self["listview"].getCurrent() is not None:  # else it is still loading
			self.displayOptionsMenu()

	def onKeyVideo(self):
		if self.serverConfig.loadExtraData.value == "1":
			selection = self["listview"].getCurrent()
			if selection is None or "ratingKey" not in selection[1]:  # still loading, or a folder
				return
			media_id = selection[1]['ratingKey']
			server = selection[1]['server']

			# looking up the extras is a server round trip: off the main loop
			def work():
				return Singleton().getPlexInstance().getMediaOptionsToPlay(media_id, server, myType=selection[1]['tagType'], loadExtraData=True)

			def onDone(mediaOptions, error):
				if not self.execing:  # something else was opened meanwhile
					return
				if error is not None or not mediaOptions:
					printl(f"could not load extras: {error}", self, "W")
					self.session.open(MessageBox, _("No extras found ...\n\nPress exit to return."), MessageBox.TYPE_INFO)
					return
				count, options, extraServer = mediaOptions
				self.selectMedia(count, options, extraServer)

			runInThread(work, onDone, screen=self)

		elif self.serverConfig.loadExtraData.value == "2":
			selection = self["listview"].getCurrent()
			if selection is not None and "ratingKey" in selection[1]:
				YouTubeTrailer(self.session, self.stopBackdropVideo if self.loadedStillPictureLib else None).open(selection[1])

	def selectMedia(self, count, options, server):
		# if we have two or more extras then present a screen
		self.options = options
		self.server = server
		if not self.options:
			self.session.open(MessageBox, _("No extras found ...\n\nPress exit to return."), MessageBox.TYPE_INFO)
		else:
			functionList = [(x[1] or _("Trailer"), index, x[0], x[5]) for index, x in enumerate(self.options)]
			if count > 1:
				self.session.openWithCallback(self.setSelectedMedia, ChoiceBox, title=_("Select media to play"), list=functionList)
			else:
				self.setSelectedMedia(functionList[0])

	def setSelectedMedia(self, choice=None):
		printl(f"choice: {choice}", self, "D")

		if choice is not None:
			plexInstance = self.plexInstance
			server, ratingKey = self.server, choice[3]
			url = plexInstance.getAddress(server, str(choice[2]))

			def onTitle(library, error):
				if not self.execing:  # something else was opened meanwhile
					return
				if library and library[0]:
					from .DP_Player import DP_Player  # see startPlayer()
					# "0": openExtra() decides whether the server converts it
					self.session.open(DP_Player, library[0], 0, "Mixed", False, False, "0", isExtraData=(ratingKey, url))
				else:
					printl(f"could not load the extra: {error}", self, "W")
					self.session.open(MessageBox, _("No extras found ...\n\nPress exit to return."), MessageBox.TYPE_INFO)

			runInThread(lambda: plexInstance.getTitle(server, ratingKey), onTitle, screen=self)

	def myCallback(self, stillPlaying):
		if stillPlaying[0]:  # Bool
			self.sessionData = stillPlaying[1]  # is list with data
			currentIndex = int(self.sessionData[3])
			self["listview"].setIndex(currentIndex)
			self.refreshEntryViewState(currentIndex)
			self.refresh()

		else:
			similarTitles.offer(self, stillPlaying)
			self.sessionData = False
			# the player already reported the final position to the PMS, so
			# re-read the played item and refresh its seen/unseen marker
			self.refreshEntryViewState()
			if not config.plugins.dreamplex.stopLiveTvOnStartup.value and self.liveTvInViews:
				self.restoreLiveTv()

	def refreshEntryViewState(self, index=None):
		"""
		Re-fetch the metadata of a single list entry and patch its
		seen/started/unseen marker in place: one request, no full section
		reload (same modifyEntry mechanic as markWatched/markUnwatched).
		"""

		try:
			if index is None:
				index = self["listview"].getIndex()
			index = int(index)
			entry = self.listViewList[index]
			entryData = entry[1]

			if not (entryData.get("ratingKey") and entryData.get("server")):
				printl("no ratingKey/server in entry, skipping marker refresh", self, "D")
				return

			plexInstance = Singleton().getPlexInstance()
			server, ratingKey = entryData["server"], entryData["ratingKey"]

			# fetch off the main loop, then patch the row in the callback. The
			# callback gets the row's dict, not its index: by the time the answer
			# arrives a letter filter may have changed which row sits there.
			runInThread(lambda: plexInstance.getTitle(server, ratingKey),
					lambda result, error: self.applyRefreshedViewState(entryData, result, error), screen=self)

		except Exception as e:
			printl(f"could not refresh entry view state: {e}", self, "W")

	def applyRefreshedViewState(self, entryData, result, error):
		try:
			if error is not None:
				printl(f"could not refresh entry view state: {error}", self, "W")
				return

			freshList = result[0] if result else None
			if not freshList:
				return

			entry = self.findListEntry(entryData)
			if entry is None:
				# the level was left before the server answered: the row is not
				# on this screen any more, and an index would land on whatever
				# row sits there now
				return

			freshEntry = freshList[0]
			freshData = freshEntry[1]

			# only carry over the watch state, the rest of entryData keeps
			# whatever the original view flow put there
			for field in ("viewCount", "viewOffset", "lastViewedAt"):
				if field in freshData:
					entryData[field] = freshData[field]
				else:
					entryData.pop(field, None)

			icons = {"seen": self.seenPic, "started": self.startedPic, "unseen": self.unseenPic}
			patched = list(entry)
			patched[3] = icons.get(str(freshEntry[3]), self.unseenPic)
			visibleIndex = self.replaceListEntry(entryData, tuple(patched))

			if visibleIndex is not None:
				# modifyEntry does not repaint the row on every skin/listbox
				# combination - rebuild the visual list like the initial load does,
				# leaving the cursor wherever the user has it now
				self.updateList(myIndex=self["listview"].getIndex())

				# the yellow button was worked out before this answer arrived
				if self.selection is not None and self.selection[1].get("tagType") != "Directory":
					self.handleViewStateInformation()

			# the pickle cache of this section is stale now
			self.forceUpdate = True
			self.watchStateChanged = True
		except Exception as e:
			printl(f"could not refresh entry view state: {e}", self, "W")

	def findListEntry(self, entryData):
		"""The row of this level holding this very entryData dict, or None.

		Looked up in the unfiltered list, which has every row of the level
		whatever the letter filter shows. Matched by identity: indices differ
		between the filtered and the unfiltered list, and an index captured
		earlier may point at another row by now.
		"""
		for row in self.beforeFilterListViewList or []:
			if row[1] is entryData:
				return row

		return None

	def replaceListEntry(self, entryData, newEntry):
		"""Put newEntry in place of the row holding this very entryData dict,
		in the list on screen AND in the unfiltered one.

		With a letter filter active they are different lists - filter() builds
		the one on screen out of beforeFilterListViewList - so replacing the
		row in the visible list only left the unfiltered one with the old
		tuple: clearing the filter brought the old watch icon back, while the
		dict inside, shared by both rows, already said otherwise. Without a
		filter both names point at the same list, patched once.

		Returns the row's index in the list on screen, or None when the
		filter hides it.
		"""
		lists = [self.listViewList]
		if self.beforeFilterListViewList is not self.listViewList:
			lists.append(self.beforeFilterListViewList)

		visibleIndex = None
		for rows in lists:
			if rows is None:
				continue
			for index, row in enumerate(rows):
				if row[1] is entryData:
					rows[index] = newEntry
					if rows is self.listViewList:
						visibleIndex = index
					break

		return visibleIndex

	def askAboutTitle(self, question, onAnswer):
		"""
		@param question: callable(server, ratingKey), a request to the server
		@param onAnswer: callable(server, ratingKey, answer), if nothing else was opened meanwhile
		"""
		selection = self["listview"].getCurrent()
		# a show, a season or a folder has no tracks to choose from
		if selection is not None and selection[1].get("tagType") in ("Video", "Track") and "ratingKey" in selection[1]:
			server, media_id = selection[1]["server"], selection[1]["ratingKey"]
			runInThread(lambda: question(server, media_id), lambda answer, error: onAnswer(server, media_id, answer or []) if self.execing else None, screen=self)

	def onKeyAudio(self):
		self.askAboutTitle(Singleton().getPlexInstance().getAudioById, self.displayAudioMenu)

	def onKeyText(self):
		self.askAboutTitle(Singleton().getPlexInstance().getSubtitlesById, self.displaySubtitleMenu)

	def onKeyLeft(self):
		self.onPreviousPage()

	def onKeyRight(self):
		self.onNextPage()

	def onKeyUp(self):
		self.onPreviousEntry()

	def onKeyDown(self):
		self.onNextEntry()

	def onKeyRed(self):
		func = self.getColorFunction("red", self.currentFunctionLevel)
		if func:
			func()

	def initColorFunctions(self):
		self.setColorFunction(color="red", level="1", functionList=("", self.togglePlayMode))
		self.setColorFunction(color="green", level="1", functionList=("", self.toggleResumeMode))
		self.setColorFunction(color="yellow", level="1", functionList=("", self.executeLibraryFunction))  # name is empty because we set it dynamical
		self.setColorFunction(color="blue", level="1", functionList=(_("playback mode '%s'") % self.playbackModes[self.playbackMode][1], self.togglePlaybackMode))

		self.setColorFunction(color="red", level="2", functionList=(_("View '%s'") % _(self.currentViewName), self.onToggleView))
		self.setColorFunction(color="green", level="2", functionList=("", self.toggleFastScroll))  # name is empty because we set it dynamical
		self.setColorFunction(color="yellow", level="2", functionList=(_("refresh Library"), self.initiateRefresh))
		self.setColorFunction(color="blue", level="2", functionList=(_("show 'Details'"), self.toggleDetails))

		self.setColorFunction(color="red", level="3", functionList=(_("Server Settings"), self.showServerSettings))
		self.setColorFunction(color="green", level="3", functionList=(_("Settings"), self.showGeneralSettings))
		self.setColorFunction(color="yellow", level="3", functionList=(_("delete Media"), self.deleteMedias))
		self.setColorFunction(color="blue", level="3", functionList=(_("use for Mapping"), self.useForMappingHelper))

		self.setColorFunction(color="red", level="4", functionList=("", self.leaveFilterMode))  # name is empty because we set it dynamical
		self.setColorFunction(color="green", level="4", functionList=None)
		self.setColorFunction(color="yellow", level="4", functionList=None)
		self.setColorFunction(color="blue", level="4", functionList=None)

		self.alterColorFunctionNames(level="1")

	def deleteMedias(self):
		# on a folder the poster is a picture of the skin, and the backdrop still that of the title before
		isOwn = (self.whatPoster or "").startswith(self.mediaPath)
		pictures = [x for x in (self.whatPoster, self.whatBackdrop) if isOwn and x and x.startswith(self.mediaPath) and exists(x)]
		try:
			for picture in pictures:
				remove(picture)
			text = _("Successfully removed images!") if pictures else _("There are no images to remove.")
			self.session.open(MessageBox, f"\n{text}", MessageBox.TYPE_INFO)
		except OSError as error:
			self.session.open(MessageBox, str(error), MessageBox.TYPE_ERROR)

	def useForMappingHelper(self):
		"""Looks for the selected file on the receiver, which can take a while."""
		if self.searching:
			return
		remotePath = (self.getMedia().get("Parts") or [{}])[0].get("file") if self.details else None
		if not remotePath:
			self.session.open(MessageBox, _("Please choose a title with a file first."), MessageBox.TYPE_INFO)
			return
		self.searching = True
		remotePath = discs.getTitlePath(remotePath)
		name = remotePath.replace("\\", "/").split("/")[-1]
		self.startBusy()
		runInThread(lambda: self.searchForLocalFile(name), lambda localPath, error: self.onLocalFileSearched(remotePath, localPath), screen=self)

	def onLocalFileSearched(self, remotePath, localPath):
		from .DP_Mappings import DPS_MappingsEntryList
		self.searching = False
		self.stopBusy()

		if localPath is not None:
			remotePath, localPath = self.reduceMappings(remotePath, localPath)
			serverID = self.serverConfig.id.value
			location = DPS_MappingsEntryList.getLocation()
			tree = getXmlContent(location)

			if tree is None:
				text = _("This file cannot be read:\n%s") % location
			elif self.isNewMapping(serverID, tree, remotePath, localPath):
				try:
					DPS_MappingsEntryList([], serverID, tree).addNewMapping(remotePath, localPath)
					text = _("Mapping added successfully.\n\nRemote path: %s\nLocal path: %s") % (remotePath, localPath)
				except OSError as error:
					text = str(error)
			else:
				text = _("This mapping exists already.\n\nRemote path: %s\nLocal path: %s") % (remotePath, localPath)
		else:
			text = _("The file was not found on the receiver.\n\nPlease check if the network drive is mounted.")

		self.session.open(MessageBox, text, MessageBox.TYPE_INFO)

	def isNewMapping(self, serverID, tree, remotePath, localPath):
		mappings = [y for x in tree.findall("server") if str(x.get("id")) == str(serverID) for y in x.findall("mapping")]
		return not any(x.get("remotePathPart") == remotePath and x.get("localPathPart") == localPath for x in mappings)

	def reduceMappings(self, remotePath, localPath):
		"""Takes the folders both paths have in common off their ends."""
		separator = "\\" if "\\" in remotePath else "/"
		remoteParts, localParts = remotePath.split(separator)[:-1], localPath.split("/")[:-1]
		while len(remoteParts) > 1 and len(localParts) > 1 and remoteParts[-1] == localParts[-1]:
			remoteParts.pop()
			localParts.pop()
		return separator.join(remoteParts) + separator, "/".join(localParts) + "/"

	def searchForLocalFile(self, name):
		"""@param name: of a file, or of the folder of a disc"""
		for folder in ("/media/net", "/media/autofs", "/media/hdd", "/media", "/mnt"):
			for root, dirs, files in walk(folder):
				if name in files or name in dirs and discs.getDisc(join(root, name)):
					return join(root, name)
				if root == "/media":  # these were first
					dirs[:] = [x for x in dirs if x not in ("net", "autofs", "hdd")]
		return None

	def initPlayMode(self):
		self["btn_redText"].setText(_("playmode 'multi'") if self.autoPlayMode else _("playmode 'single'"))

	def togglePlayMode(self):
		self.autoPlayMode = not self.autoPlayMode
		self.initPlayMode()

	def initResumeMode(self):
		self["btn_greenText"].setText(_("resume 'On'") if self.resumeMode else _("resume 'Off'"))

	def toggleResumeMode(self):
		self.resumeMode = not self.resumeMode
		self.initResumeMode()

		# we have to reset here to force changes on the screen that are fastscroll related
		self.lastTagType = None

	def initFastScroll(self):
		if self.fastScroll:
			self["btn_greenText"].setText(_("fastScroll 'On'"))
		else:
			self["btn_greenText"].setText(_("fastScroll 'Off'"))
			self["info"].hide()
			self["infoLabel"].hide()

	def toggleFastScroll(self):
		self.fastScroll = not self.fastScroll
		self.initFastScroll()
		self.showKeys()
		if self.fastScroll:
			self["info"].show()
			self["infoLabel"].show()
			if self.usedStillPicture:
				self["miniTv"].hide()

	def showServerSettings(self):
		self.session.open(DPS_Server)

	def initPlaybackMode(self):
		self.playbackModes = [("0", _("Streamed")), ("1", _("Transcoded")), ("2", _("Direct Local"))]
		self.configuredPlaybackMode = int(self.serverConfig.playbackType.value)
		self.playbackMode = self.configuredPlaybackMode  # what the player is told

	def togglePlaybackMode(self):
		self.playbackMode = (self.playbackMode + 1) % len(self.playbackModes)
		name = self.playbackModes[self.playbackMode][1]
		self["btn_blueText"].setText(_("playback mode '%s'") % name)
		self.setColorFunction(color="blue", level="1", functionList=(_("playback mode '%s'") % name, self.togglePlaybackMode))  # after another level, too

	def initFilterMode(self):
		self.setLevelActive(currentLevel="4")  # the functions of the filter mode
		self.alterColorFunctionNames(level="4")
		self.setUseableChars(self.FILTER_KEYS)
		self.filterMode = True
		self["L1"].hide()
		self["L2"].hide()
		self["L3"].hide()

		self["btn_redText"].setText(_("turn filter mode off"))
		self.showKeys()

	def endFilterMode(self):
		self.nextKey()  # a letter that was typed just now is not taken any more
		self["number_key_popup"].hide()
		self.setUseableChars(self.JUMP_KEYS)
		self.filterMode = False
		self.showChosenLevel()
		if not self.keyOneDisabled:
			self.lastTagType = None
			self["L1"].show()

		self["L2"].show()
		self["L3"].show()
		self.showKeys()

	def leaveFilterMode(self):
		"""The RED button of the filter mode: bring the whole list back with
		the cursor on the same entry, then turn the mode off.

		Deliberately NOT part of endFilterMode(): onEnter() calls that on
		every OK and reads the cursor right after, to pick what to play from
		self.listViewList. Restoring the list in there would swap it between
		choosing an entry and reading the cursor, and the player would get
		another one.
		"""

		if self.beforeFilterListViewList is not None and self.listViewList is not self.beforeFilterListViewList:
			current = self["listview"].getCurrent()

			self.listViewList = self.beforeFilterListViewList
			self["listview"].setList(self.listViewList)

			self["listview"].setIndex(next((index for index, x in enumerate(self.listViewList) if current is not None and x[1] is current[1]), 0))

			self.refresh()

		self.endFilterMode()

	def showGeneralSettings(self):
		self.session.open(DPS_Settings)

	def executeLibraryFunction(self):
		if self.selection is None:  # the first list is still loading
			return
		if self.seen:
			self.markUnwatched()
		else:
			self.markWatched()

	def onKeyYellow(self):
		func = self.getColorFunction("yellow", self.currentFunctionLevel)
		if func:
			func()

	def onKeyBlue(self):
		func = self.getColorFunction("blue", self.currentFunctionLevel)
		if func:
			func()

	def onKeyGreen(self):
		func = self.getColorFunction("green", self.currentFunctionLevel)
		if func:
			func()

	def showChosenLevel(self):
		"""Another list, another view or the end of the filter: the colour keys stay at the level of the user."""
		level = self.chosenLevel
		if level == "3":
			self.showLevelThree()
		elif level == "2" or self.keyOneDisabled:
			self.showLevelTwo()
		else:
			self.showLevelOne()
		self.chosenLevel = level

	def changeLevel(self, step):
		"""CH+ and CH-: the next functions of the colour keys. A folder has none of level 1."""
		if not self.filterMode:
			levels = ("2", "3") if self.keyOneDisabled else ("1", "2", "3")
			index = levels.index(self.currentFunctionLevel) if self.currentFunctionLevel in levels else 0
			(self.showLevelOne, self.showLevelTwo, self.showLevelThree)[int(levels[(index + step) % len(levels)]) - 1]()

	def showLevelOne(self, initial=False):
		if not self.keyOneDisabled:
			self.chosenLevel = "1"
			self.setLevelActive(currentLevel="1")
			self.alterColorFunctionNames(level="1")

			if not initial:
				self.refreshFunctionName()

			self.lastTagType = None

	def showLevelTwo(self):
		self.chosenLevel = "2"
		self.setLevelActive(currentLevel="2")
		self.alterColorFunctionNames(level="2")
		if self.detailsPaneVisible:
			self["btn_blueText"].setText(_("show 'Description'"))

		self.initFastScroll()

	def showLevelThree(self):
		self.chosenLevel = "3"
		self.setLevelActive(currentLevel="3")
		self.alterColorFunctionNames(level="3")

	def onToggleView(self):
		self.leaveNow((DP_View.ON_CLOSED_CAUSE_CHANGE_VIEW, ))

	# the listbox has moved the cursor already

	def onNextEntry(self):
		self.refresh()

	def onPreviousEntry(self):
		self.refresh()

	def onNextPage(self):
		self.refresh()

	def onPreviousPage(self):
		self.refresh()

	def onEnter(self):
		self.lastTagType = None

		selection = self["listview"].getCurrent()

		# we turn off here to avoid mixed functions
		self.endFilterMode()

		if selection is not None:
			entryData = selection[1]
			nextContentUrl = selection[4]

			# we extend details for provide the next data location
			entryData["contentUrl"] = nextContentUrl

			self.currentViewMode = entryData['currentViewMode']
			printl(f"currentViewMode: {self.currentViewMode}", self, "D")

			# we need this for onEnter-func in child lib

			if entryData['tagType'] == "Track" or entryData['tagType'] == "Video":
				if config.plugins.dreamplex.useBackdropVideos.value and self.loadedStillPictureLib:
					self.stopBackdropVideo()

				listViewList, currentIndex = self.listViewList, self["listview"].getIndex()

				if self.sessionData and str(self.sessionData[2]) == str(entryData.get("ratingKey")):
					self.startPlayer(listViewList, currentIndex, sessionData=self.sessionData)
				elif self.serverConfig.useForcedSubtitles.value and self.serverConfig.playbackType.value == "2":
					self.askAboutTitle(
						lambda server, ratingKey: Singleton().getPlexInstance().getSelectedSubtitleDataById(server, ratingKey, True),
						lambda server, ratingKey, subtitleData: self.startPlayer(listViewList, currentIndex, subtitleData=subtitleData or None))
				else:
					self.startPlayer(listViewList, currentIndex)

			else:
				# save index here because user moved around for sure. EXIT brings
				# the whole list back, also when a letter filter is active now
				self.currentIndexDict[self.viewStep] = next((index for index, row in enumerate(self.beforeFilterListViewList) if row[1] is entryData), 0)

				self.viewStep += 1
				self._load(entryData)

	def startPlayer(self, listViewList, currentIndex, **kwargs):
		from .DP_Player import DP_Player  # the player loads the whole info bar of enigma2, so only when something is played
		self.session.openWithCallback(self.myCallback, DP_Player, listViewList, currentIndex, self.libraryName, self.autoPlayMode, self.resumeMode, self.playbackMode, **kwargs)

	def toggleDetails(self):
		if self.detailsPaneVisible:
			self.hideDetails()
		else:
			self.showDetails()

	def hideDetails(self):
		self.detailsPaneVisible = False
		self["shortDescription"].show()
		self["btn_blueText"].setText(_("show 'Details'"))
		for name in MEDIA_DETAILS:
			self.toggleElementVisibilityWithLabel(name, "hide")

	def showDetails(self):
		self.detailsPaneVisible = True
		self["shortDescription"].hide()
		self["btn_blueText"].setText(_("show 'Description'"))
		for name in MEDIA_DETAILS:
			self.toggleElementVisibilityWithLabel(name)

	def toggleElementVisibilityWithLabel(self, elementName, action="show"):
		if action == "show":
			self[elementName].show()
			self[f"{elementName}Label"].show()
		elif action == "hide":
			self[elementName].hide()
			self[f"{elementName}Label"].hide()

	def onLeave(self):
		if self.pendingLoad is not None:
			# the list on the screen is still the one OK was pressed on. Shown
			# now, the answer would take the place of the level above
			self.pendingLoad = None
			self.stopBusy()

		# first decrease by one
		self.viewStep -= 1

		if self.detailsPaneVisible:
			self.hideDetails()

		if self.viewStep >= 0:
			restoredList = self.currentEntryDataDict[self.viewStep]
			self["listview"].setList(restoredList)
			self["listview"].setIndex(self.currentIndexDict[self.viewStep])

			# The widget list and the list we hand to the player must stay in sync:
			# onEnter() indexes self.listViewList with the widget's index, so a
			# level left without restoring it plays the wrong item - or raises
			# IndexError and takes enigma2 down with it.
			self.listViewList = restoredList
			self.beforeFilterListViewList = restoredList
			self.mediaContainer = self.mediaContainers.get(self.viewStep, {})

			if self.filterMode:
				self.endFilterMode()

			self.selection = self["listview"].getCurrent()
			if self.selection is not None:
				self.details = self.selection[1]
				self.context = self.selection[2]

		else:
			self.leaveNow()

	# cause is used e.g. toggle view
	def leaveNow(self, cause=None):
		self.leaveTheme()
		if self.posterTimer is not None:
			self.posterTimer.stop()
		if self.loadedStillPictureLib:
			self.stopBackdropVideo()

		if self.viewStep <= 0:
			libraryMemory.setTitle(self["listview"].getCurrent())
		elif self.currentEntryDataDict.get(0):  # the other view is wanted from a season
			libraryMemory.setTitle(self.currentEntryDataDict[0][self.currentIndexDict[0]])
		libraryMemory.save()

		if cause is not None:
			self.close(cause)
		else:
			self.close()

	def forgetSavedLists(self):
		"""The next visit would show the marks of before."""
		if self.watchStateChanged:
			libraryMemory.forgetSavedLists()

	def _load(self, entryData=None):
		printl(f"entryData: {entryData}", self, "D")

		# fetching a library can take seconds (big sections, slow or
		# unreachable server): keep it off the enigma2 main loop so the GUI
		# never freezes while we wait
		forceUpdate = self.forceUpdate
		self.forceUpdate = False

		# tell the user we are working. With a spinner (skins that ship it)
		# the caption goes under the spinner; without one, fall back to a hint
		# on the item counter so external skins still say something
		name = "total" if self.getBusyWidget() is None else "busyText"
		if name in self:
			self[name].setText(_("Loading..."))
		self.startBusy()

		load = self.pendingLoad = object()
		loadLibrary = self.loadLibrary

		def onDone(libraryDataArr, error):
			if self.pendingLoad is load:  # else EXIT or a refresh came first
				self.pendingLoad = None
				self.onLibraryLoaded(libraryDataArr, error)

		runInThread(lambda: loadLibrary(entryData, forceUpdate), onDone, screen=self)

	def onLibraryLoaded(self, libraryDataArr, error):
		# the background request is done: drop the busy spinner (updateList
		# below overwrites the "Loading..." hint with the real counter)
		self.stopBusy()

		if error is not None:
			printl(f"error while loading library: {error}", self, "E")

		if not libraryDataArr or not libraryDataArr[0]:
			printl("no library data", self, "W")
			self.session.open(MessageBox, f"\n{_('No data in this section!')}", MessageBox.TYPE_INFO)
			if self.viewStep > 0:  # back to the list OK was pressed on
				self.onLeave()
			else:
				self.leaveNow()

			return

		# the pictures cannot be saved with the cache, so the rows get them now
		self.listViewList = self.alterViewStateInList(libraryDataArr[0])
		self.beforeFilterListViewList = self.listViewList

		# mediaContainer on top of xml
		self.mediaContainer = libraryDataArr[1]
		printl(f"mediaContainer: {self.mediaContainer}", self, "D")

		# we save the list to be able to restore
		self.currentEntryDataDict[self.viewStep] = self.listViewList
		self.mediaContainers[self.viewStep] = self.mediaContainer
		self.viewChangeStorage.pop(self.viewStep, None)

		# now just refresh list
		self.updateList(libraryMemory.getIndex(self.listViewList) if self.viewStep == 0 else None)

		# now refresh
		self.refresh()

		# check in settings
		if self.startWithFilterMode and self.filterableContent:
			self.initFilterMode()

	def alterViewStateInList(self, listViewList):
		icons = {"seen": self.seenPic, "started": self.startedPic, "unseen": self.unseenPic}
		undefinedIcon = loadPicture(f"{defaultSkinsFolderPath}/default_FHD/images/picreset.png")
		return [(x[0], x[1], x[2], icons.get(str(x[3]), undefinedIcon), x[4]) for x in listViewList]

	def updateList(self, myIndex=None):
		self["listview"].setList(self.listViewList)
		if myIndex is not None:
			self["listview"].setIndex(myIndex)
		else:
			self["listview"].setIndex(0)

		# now we set the currentViewMode to be able to alter skin elements according to their settings in the params file
		self.selection = self["listview"].getCurrent()

		# none is possible if there is no data in the section
		if self.selection is not None:
			self.currentViewMode = self.selection[1]["currentViewMode"]
			printl(f"currentViewMode: {self.currentViewMode}", self, "D")
			self.processSubViewElements(myType=self.currentViewMode)
		else:
			self.session.open(MessageBox, f"\n{_('No data in this section!')}", MessageBox.TYPE_INFO)
			self.leaveNow()

	def refresh(self):
		self.shownInFull = None
		# the pictures of the title before are not wanted any more
		if self.posterTimer is not None:
			self.posterTimer.stop()
		if self.refreshTimer is not None:
			self.refreshTimer.stop()

		# show content for selected list item
		self.selection = self["listview"].getCurrent()

		if self.selection is not None:
			self.tagType = self.selection[1]['tagType']
			self.type = self.selection[1]['type']

			# we are a real folder on os level
			if self.type == "Folder":
				self.isFolder = True
				if self.currentFunctionLevel == "2":
					self.hideRefreshFunction()
			else:
				self.isFolder = False
				if self.currentFunctionLevel == "2":
					self.showRefreshFunction()

			# we are a xml directory tag
			if self.tagType != "Directory":
				self.handleViewStateInformation()

			self.details = self.selection[1]
			self.context = self.selection[2]
			self.setMediaFunctions()
			self.showOnDisplay(self.details)
			if threeD.getMode(self.details) != threeD.OFF:
				self["threeD"].show()
			else:
				self["threeD"].hide()

			# navigation
			self.handleNavigationData()

			if not self.isFolder:
				# if we are in fastScrollMode we have to reset some screen elements
				if self.fastScroll:
					self.resetGuiElementsInFastScrollMode()
				else:
					self["info"].hide()
					self["infoLabel"].hide()

				# to avoid unneeded skin changes we check here if the type is equal to the last one
				if self.tagType != self.lastTagType:
					# if we were are no folder anymore we switch back
					self.unsetFromDirectoryMode()
					if self.tagType == "Track" or self.tagType == "Video":
						self.showMediaFunctions()

				# now we go with the type related stuff like movie, music, etc.
				self._refresh()

			else:
				self.changeBackdrop = False

				# to avoid unneeded skin changes we check here if the type is equal to the last one
				if self.tagType != self.lastTagType:
					self.changePoster = True
					self.resetPoster = True
				else:
					self.changePoster = False
					self.resetPoster = False

				# if we are a folder within a specific library we switch to folder mode
				self.setToDirectoryMode()

			self.followTheme()

			# saves needless changes on the screen
			self.lastTagType = self.tagType

			# depending on the settings in params we reset all images that are needed to
			self.resetCurrentImages()

			# live TV is seen in place of the backdrop
			if self.liveTvInViews:
				self.changeBackdrop = False

			# now go for it
			self.handlePictures()

		else:
			self["title"].setText(_("No data in this section!"))
			self["shortDescription"].setText("")
		self.showKeys()

	def handleViewStateInformation(self):
		self.seen = int(self.selection[1].get("viewCount") or 0) > 0

		if self.currentFunctionLevel == "1":
			self.refreshFunctionName()

	def refreshFunctionName(self, noInit=False):
		if not noInit:
			self.initPlayMode()
			self.initResumeMode()

		self["btn_yellowText"].setText(_("set 'Unseen'") if self.seen else _("set 'Seen'"))

	def _refresh(self):
		pass

	def setDuration(self):
		duration = self.details.get("duration")
		self["duration"].setText(durationToTime(duration) if duration else " - ")

	def showTexts(self):
		for name in ("title", "tagline", "summary", "cast", "writer", "director", "studio"):
			self[{"tagline": "tag", "summary": "shortDescription"}.get(name, name)].setText(self.details.get(name, " "))
		self["genre"].setText(self.details.get("genre", " - "))
		self["year"].setText(str(self.details.get("year", " - ")))

	def showMediaPixmaps(self):
		if not self.fastScroll or self.showMedia:
			self.handlePopularityPixmaps()
			self.handleCodecPixmaps()
			self.handleAspectPixmaps()
			self.handleResolutionPixmaps()
			self.handleRatedPixmaps()
			self.handleSoundPixmaps()
			self.handleSoundChannelsPixmaps()

	def setMediaFunctions(self):
		# lets set the urls for context functions of the selected entry. One
		# without them must not keep those of the title before
		context = self.context or {}
		self.seenUrl = context.get("watchedURL", None)
		self.unseenUrl = context.get("unwatchURL", None)
		self.refreshUrl = context.get("libraryRefreshURL", None)

	def getMedia(self):
		"""@return: the first version of the selected title, empty for one without a file"""
		return (self.details.get("mediaDataArr") or [{}])[0]

	def setTechnicalDetails(self):
		media = self.getMedia()
		for name in ("videoCodec", "bitrate", "videoFrameRate", "audioChannels", "aspectRatio", "videoResolution", "audioCodec"):
			self[name].setText(media.get(name, " - "))
		self["file"].setText((media.get("Parts") or [{}])[0].get("file", " - "))

	def unsetFromDirectoryMode(self):
		self.changeBackdrop = True

		self["backdrop"].show()

		if self.miniTvInUse:
			self["miniTv"].show()
		if self.lastTagType == "Directory":
			self.toggleElementVisibilityWithLabel("audio")
			self.toggleElementVisibilityWithLabel("subtitles")
			self.toggleElementVisibilityWithLabel("genre")
			self.toggleElementVisibilityWithLabel("duration")
			self.toggleElementVisibilityWithLabel("year")

	def setToDirectoryMode(self):
		if self.tagType != self.lastTagType or self.tagType is None:
			for element in TITLE_ELEMENTS:
				self.alterGuiElementVisibility(element, False)

			self.hideMediaFunctions()
			self.hideMediaPixmaps()

			if self.miniTvInUse:
				self["miniTv"].hide()

		self["title"].setText(_("Directory:"))
		self["tag"].setText(_("Name:"))
		self["shortDescription"].setText(self.details.get("title", " "))

		self.whatPoster = f"{defaultSkinsFolderPath}/default_FHD/images/cover-movie-fs8.png"
		self["poster"].show()

	def hideRefreshFunction(self):
		self["btn_yellow"].hide()
		self["btn_yellowText"].hide()

	def showRefreshFunction(self):
		self["btn_yellow"].show()
		self["btn_yellowText"].show()

	def hideMediaPixmaps(self):
		self["rating_stars"].hide()
		self["codec"].hide()
		self["aspect"].hide()
		self["resolution"].hide()
		self["rated"].hide()
		self["sound"].hide()
		self["soundchannels"].hide()

	def handlePictures(self):
		# now lets switch images
		if self.changePoster:
			self.showPoster()

		if not self.fastScroll or self.showMedia:
			if self.changeBackdrop:
				# check if showiframe lib loaded ...
				if self.loadedStillPictureLib and "ratingKey" in self.details:
					# first we need to remove the file extension
					myFileWoExtension = self.whatBackdrop[:-4]

					# now add the m1v file extension
					backdropMovie = f"{myFileWoExtension}.m1v"

					size = "1280x720" if self.skinResolution == "HD" else "1920x1080"
					backdropMovie = backdropMovie.replace(self.backdrop_postfix[:-4], f"_backdrop_{size}_v2")
					printl(f"backdropMovie: {backdropMovie}", self, "D")

					# check if the backdrop m1v exists
					if exists(backdropMovie):
						self["miniTv"].show()
						self["stillPicture"].setStillPicture(backdropMovie)
						self["backdrop"].hide()
						self.usedStillPicture = True
					else:
						self["miniTv"].hide()
						self["backdrop"].show()

						self["stillPicture"].setStillPicture("")  # so the same one is shown again later
						self["stillPicture"].finishStillPicture()

						# if not handle as normal backdrop
						self.handleBackdrop()

				else:
					# if not handle as normal backdrop
					self.handleBackdrop()

	def hideMediaFunctions(self):
		self["btn_red"].hide()
		self["btn_redText"].hide()
		self["btn_yellow"].hide()
		self["btn_yellowText"].hide()
		self["btn_blue"].hide()
		self["btn_blueText"].hide()
		self["btn_green"].hide()
		self["btn_greenText"].hide()

		self.keyOneDisabled = True
		if not self.filterMode:
			self.showChosenLevel()
		self["L1"].hide()

	def showMediaFunctions(self):
		self["btn_red"].show()
		self["btn_redText"].show()
		self["btn_yellow"].show()
		self["btn_yellowText"].show()
		self["btn_blue"].show()
		self["btn_blueText"].show()
		self["btn_green"].show()
		self["btn_greenText"].show()

		self.keyOneDisabled = False
		if not self.filterMode:
			self.showChosenLevel()
			self["L1"].show()

	def handleBackdrop(self):
		self.usedStillPicture = False

		printl("showing backdrop with timeout ...", self, "D")
		if self.refreshTimer is None:
			self.refreshTimer = eTimer()
			self.refreshTimer.callback.append(self.showBackdrop)
		self.refreshTimer.start(500, True)

	def handleNavigationData(self):
		itemsPerPage = self.itemsPerPage
		itemsTotal = self["listview"].count()

		pageTotal = (itemsTotal + itemsPerPage - 1) // itemsPerPage
		pageCurrent = self["listview"].getIndex() // itemsPerPage + 1

		self["total"].setText(str(itemsTotal))
		self["pagination"].setText(f"{pageCurrent}/{pageTotal}")

	def displayOptionsMenu(self):
		functionList = []

		if self.details is not None and self.details.get("tagType") in ("Video", "Track"):
			functionList.append((_("Play this list in random order"), Plugin("View", fnc=self.playShuffled), ))
			if len(players.getInstalled()) > 1:
				functionList.append((_("Play with another player"), Plugin("View", fnc=self.choosePlayer), ))
		if self.seenUrl:  # a folder has no mark
			functionList.append((_("Mark media unwatched"), Plugin("View", fnc=self.markUnwatched), ))
			functionList.append((_("Mark media watched"), Plugin("View", fnc=self.markWatched), ))
		if not self.filterMode:
			functionList.append((_("Show only one letter"), Plugin("View", fnc=self.initFilterMode), ))
		functionList.append((_("Initiate Library refresh"), Plugin("View", fnc=self.initiateRefresh), ))

		selection = self["listview"].getCurrent()
		if selection is not None:
			functionList += [(text, Plugin("View", fnc=function)) for text, function in self.getTitleFunctions(selection)]

		self.session.openWithCallback(self.displayOptionsMenuCallback, ChoiceBox, title=_("Media Functions"), list=functionList)

	def choosePlayer(self):
		self.session.openWithCallback(self.onPlayerChosen, ChoiceBox, title=_("Play with another player"), list=players.getInstalled())

	def onPlayerChosen(self, choice):
		if choice:
			self.startPlayer(self.listViewList, self["listview"].getIndex(), wantedPlayer=choice[1])

	def playShuffled(self):
		from .DP_Player import DP_Player  # see startPlayer()
		titles = [x for x in self.listViewList if x[1].get("tagType") in ("Video", "Track")]
		shuffle(titles)
		self.session.openWithCallback(self.onShuffledClosed, DP_Player, titles, 0, self.libraryName, True, False, self.playbackMode)

	def onShuffledClosed(self, stillPlaying):
		if stillPlaying[0]:  # its position belongs to the other order, there is no way back into it
			self.session.nav.stopService()
		self.myCallback((False, ))

	def displayOptionsMenuCallback(self, choice):
		if choice is None or choice[1] is None:
			printl("choice: None - we pressed exit", self, "D")
			return

		printl(f"choice: {choice[1]}", self, "D")

		if choice[1].fnc:
			choice[1].fnc()

	def choiceBoxHeading(self, text):
		"""What to hand a ChoiceBox so that the window is headed with text,
		where this image's ChoiceBox takes a heading of its own.

		OpenATV up to 7.2 heads the window with its own "Choice Box" unless
		told otherwise - in Spanish that image words it "Elige receptor" - and
		puts the first line of the title underneath. From 7.6 on the first line
		of the title is the heading and this is passed over. An image whose
		ChoiceBox knows no such argument gets none, so that it does not answer
		with a TypeError."""
		try:
			code = ChoiceBox.__init__.__code__
			if "windowTitle" in code.co_varnames[:code.co_argcount]:
				return {"windowTitle": text}
		except Exception:
			pass
		return {}

	def displaySubtitleMenu(self, server, media_id, subtitlesList):
		functionList = []

		for item in subtitlesList:
			name = item.get("language")
			if item.get("myFormat"):
				name += f" ({item['myFormat']})"
			if item["forced"]:
				name += f" {_('forced')}"
			if item.get("selected"):
				name += f" => {_('enabled')}"

			functionList.append((name, media_id, item.get("languageCode", ""), item.get("id", ""), server, item.get("partid", ""), item.get("selected")))

		selection = next((index for index, x in enumerate(functionList) if x[6] == "1"), 0)

		# the players of ServiceApp start with what is chosen here
		title = _("Subtitle Functions\n\nPlease take note that switching the subtitles here will take only effect if you use direct local or transcoding!") if players.getServiceId() == players.DEFAULT else _("Subtitles")
		self.session.openWithCallback(self.displaySubtitleMenuCallback, ChoiceBox, title=title, list=functionList, selection=selection, **self.choiceBoxHeading(_("Subtitles")))

	def displayAudioMenu(self, server, media_id, audioList):
		functionList = []

		for item in audioList:
			name = item.get("language")
			if item.get("selected") == "1":
				name = f"{name} [{_('Currently Enabled')}]"

			functionList.append((name, media_id, item.get("languageCode", ""), item.get("id", ""), server, item.get("partid", ""), item.get("selected", "")))

		selection = next((index for index, x in enumerate(functionList) if x[6] == "1"), 0)

		# the players of ServiceApp start with what is chosen here
		title = _("Audio Functions\n\nPlease take note that switching the language here will take only effect if you enable transcoding!") if players.getServiceId() == players.DEFAULT else _("Audio tracks")
		self.session.openWithCallback(self.displayAudioMenuCallback, ChoiceBox, title=title, list=functionList, selection=selection, **self.choiceBoxHeading(_("Audio tracks")))

	def markUnwatched(self):
		entry = self.sendWatchState(False)
		if entry is not None:
			self.replaceListEntry(entry[1], entry)
			self.showWatchState(False)

	def markWatched(self):
		entry = self.sendWatchState(True)
		if entry is not None:
			self.replaceListEntry(entry[1], entry)
			self.showWatchState(True)

	def sendWatchState(self, isWatched):
		"""Tells the server and returns the selected row with its new icon."""
		currentSelection = self["listview"].getCurrent()
		request = self.seenUrl if isWatched else self.unseenUrl
		if currentSelection is None or not request:
			return None

		self.forceUpdate = True
		self.watchStateChanged = True

		# in the background, the icon does not wait for the answer
		fireAndForget(lambda: Singleton().getPlexInstance().send(request))

		myList = list(currentSelection)
		myList[3] = self.seenPic if isWatched else self.unseenPic
		myList[1]["viewCount"] = int(isWatched)
		return tuple(myList)

	def showWatchState(self, isWatched):
		# modifyEntry does not repaint the row everywhere, rebuild the list
		self.updateList(myIndex=self["listview"].getIndex())
		self.seen = isWatched
		self.refreshFunctionName(noInit=True)

	def initiateRefresh(self):
		self.forceUpdate = True

		if not self.isFolder:
			# the server rescans asynchronously anyway, we do not wait for it
			fireAndForget(lambda request=self.refreshUrl: Singleton().getPlexInstance().send(request))
			ratingKeys = [x[1]["ratingKey"] for x in self.beforeFilterListViewList if "ratingKey" in x[1]]
			storedFiles = StoredFiles(self.mediaPath, config.plugins.dreamplex.cachefolderpath.value)
			runInThread(lambda: storedFiles.forgetTitles(self.image_prefix, ratingKeys), lambda failed, error: self.getViewListData(), screen=self)

	def displayAudioMenuCallback(self, choice):
		"""@param choice: name, id of the title, language, id of the track, server, id of the file, whether it is chosen"""
		if choice is None or choice[1] is None:
			return

		printl(f"choice: {choice}", self, "D")

		fireAndForget(lambda: Singleton().getPlexInstance().setAudioById(choice[4], choice[3], choice[5]))

	def displaySubtitleMenuCallback(self, choice):
		"""@param choice: name, id of the title, language, id of the track, server, id of the file, whether it is chosen"""
		if choice is None or choice[1] is None:
			return

		printl(f"choice: {choice}", self, "D")

		fireAndForget(lambda: Singleton().getPlexInstance().setSubtitleById(choice[4], choice[3], choice[5]))

	def canShowThemeVideo(self):
		"""Only where the skin has a place for it."""
		return config.plugins.dreamplex.themeVideos.value and self.miniTvInUse and not self.liveTvInViews and not self.loadedStillPictureLib and self["miniTv"].instance is not None

	def showThemeVideo(self):
		self["backdrop"].hide()
		self["miniTv"].show()

	def hideThemeVideo(self):
		self["backdrop"].show()

	def showPicture(self, name, loader, picture):
		if picture is not None:
			size = self[name].instance.size()
			loader.setPara(pictureFit.getPara(picture, size.width(), size.height(), "#002C2C39"))
			loader.startDecode(picture, 0, 0, False)
			ptr = loader.getData()
			if ptr is not None:
				self[name].instance.setPixmap(ptr)

	def showPoster(self, forceShow=False):
		if forceShow or self.isFolder or (self.usePicCache and fileExists(self.whatPoster)):  # a folder has a picture of the skin
			self.showPicture("poster", self.EXpicloadPoster, self.whatPoster)
		else:
			if self.posterTimer is None:
				self.posterTimer = eTimer()
				self.posterTimer.callback.append(self.downloadPoster)
			self.posterTimer.start(self.POSTER_DELAY, True)

	def downloadPoster(self):
		self.downloadPicture("thumb", self.posterWidth, self.posterHeight, self.whatPoster, self.onPosterLoaded)

	def showBackdrop(self, forceShow=False):
		if forceShow or (self.usePicCache and fileExists(self.whatBackdrop)):
			self.showPicture("backdrop", self.EXpicloadBackdrop, self.whatBackdrop)
		else:
			self.downloadPicture("art", self.backdropWidth, self.backdropHeight, self.whatBackdrop, self.onBackdropLoaded)

	def resetCurrentImages(self):
		ptr = f"{defaultSkinsFolderPath}/default_FHD/images/picreset.png"

		if self.viewParams["elements"]["poster"]["visible"] and self.resetPoster:
			self["poster"].instance.setPixmapFromFile(ptr)

		if self.viewParams["elements"]["backdrop"]["visible"] and not self.usedStillPicture and self.resetBackdrop:
			self.resetBackdropImage()

	def onPosterLoaded(self, target, error):
		# the selection may have moved on meanwhile
		if error is None and target == self.whatPoster:
			self.showPoster(forceShow=True)

	def onBackdropLoaded(self, target, error):
		if error is None and target == self.whatBackdrop:
			self.showBackdrop(forceShow=True)

	def downloadPicture(self, key, width, height, target, onLoaded):
		details = self.details

		def onDone(name, error):
			# without the cache all titles have the same file name
			if self.usePicCache or details is self.details:
				onLoaded(name, error)

		if details.get(key):
			url = getSizedUrl(details[key], width, height)
			printl(f"download url: {url}", self, "D")
			# an unknown server has no token
			downloadToFile(url, target, self.plexInstance.get_hTokenForServer(details["server"]), onDone, self)
		else:
			printl(f"no {key} available", self, "D")

	def finishLayout(self):
		"""
		adds buttons pics from xml and handles fastScrollMode function
		"""

		# we use this for override playback mode if wanted
		self.initPlaybackMode()

		self.initColorFunctions()

		if self.miniTv:
			self.initMiniTv(self.viewParams["settings"]["backdropVideoWidth"], self.viewParams["settings"]["backdropVideoHeight"])

		# we do like we pressed the button to init the right names
		if DP_View.firstFunctionLevel == "2":
			self.showLevelTwo()
		else:
			self.showLevelOne(initial=True)

		# first we set the pics for buttons
		self["btn_red"].instance.setPixmapFromFile(self.guiElements["key_red"])
		self["btn_green"].instance.setPixmapFromFile(self.guiElements["key_green"])
		self["btn_yellow"].instance.setPixmapFromFile(self.guiElements["key_yellow"])
		self["btn_blue"].instance.setPixmapFromFile(self.guiElements["key_blue"])

		if self.libraryName == "music":
			self["casePic"].instance.setPixmapFromFile(self.guiElements["musicCase"])
			self.autoPlayMode = True
			self.resumeMode = False

		else:
			self["casePic"].instance.setPixmapFromFile(self.guiElements["videoCase"])

		if self.fastScroll:
			# if we are in fastScrollMode we remove some gui elements
			self.resetGuiElementsInFastScrollMode()

		# now we set seen/unseen pictures
		self.getSeenVisus()

		# enable audio and subtitles information if we have transcoding active
		if self.serverConfig.playbackType.value == "1":  # transcoded
			printl(f"audio: {self.viewParams['elements']['audio']}", self, "D")
			if self.viewParams["elements"]["audio"]["visible"]:
				self.toggleElementVisibilityWithLabel("audio")
			else:
				self.toggleElementVisibilityWithLabel("audio", "hide")

		if self.serverConfig.playbackType.value == "2" or self.serverConfig.playbackType.value == "1":  # direct local and transcoded
			if self.viewParams["elements"]["subtitles"]["visible"]:
				self.toggleElementVisibilityWithLabel("subtitles")
			else:
				self.toggleElementVisibilityWithLabel("subtitles", "hide")

		if not self.fastScroll:
			self["info"].hide()
			self["infoLabel"].hide()

	def getSeenVisus(self):
		self.seenPic = loadPicture(str(self.guiElements["seenPic"]))
		printl(f"self.seenPic: {self.seenPic}", self, "D")

		self.startedPic = loadPicture(str(self.guiElements["startedPic"]))
		printl(f"self.startedPic: {self.startedPic}", self, "D")

		self.unseenPic = loadPicture(str(self.guiElements["unseenPic"]))
		printl(f"self.unseenPic: {self.unseenPic}", self, "D")

	def fitLabels(self):
		"""Smaller letters where a translation is wider than its place in front of the value."""
		for name in [x for x in self if f"{x}Label" in self]:
			label, value = self[f"{name}Label"], self[name]
			attributes = dict(label.skinAttributes or ())
			if label.instance and value.instance and "font" in attributes:
				width, height = label.instance.size().width(), label.instance.size().height()
				(left, top), (valueLeft, valueTop) = label.getPosition(), value.getPosition()
				if left < valueLeft < left + width and abs(top - valueTop) < height // 2:
					width = valueLeft - left
				font = parseFont(attributes["font"], self.scale)
				wanted = size = font.pointSize
				while size > wanted * 2 // 3 and getTextBoundarySize(label.instance, gFont(font.family, size), eSize(9999, height), label.getText()).width() > width:
					size -= 1
				if size < wanted:
					label.instance.setFont(gFont(font.family, size))

	def processGuiElements(self):
		# this is always the case when the view starts the first time

		for element in self.viewParams["elements"]:
			printl(f"element:{element}", self, "D")
			visibility = self.viewParams["elements"][element]["visible"]

			self.alterGuiElementVisibility(element, visibility)

	def processSubViewElements(self, myType):
		"""A special subView has its own params, else those of the main view count."""
		subViewParams = self.viewParams.get("subViews", {}).get(myType, {})
		# the list is also set again for a changed mark: what counts is how it was before this level
		storage = self.viewChangeStorage.setdefault(self.viewStep, {})

		for element, params in subViewParams.items():
			before = storage.setdefault(element, {})
			if "visible" in params:
				before.setdefault("visible", bool(self[element].getVisible()))
				self.alterGuiElementVisibility(element, params["visible"])

			if "xCoord" in params and "yCoord" in params:
				if "xCoord" not in before:
					before["xCoord"], before["yCoord"] = self[element].getPosition()
				self.alterGuiElementPosition(element, int(params["xCoord"]), int(params["yCoord"]))

		if not self.fastScroll:  # the list is also set again after the playback, without a refresh
			self.alterGuiElementVisibility("info", False)

	def restoreElementsInViewStep(self):
		"""
		restores gui elements according to the self.viewChangeStorage dict and self.viewStep
		"""
		printl(f"viewChangeStorage:{self.viewChangeStorage}", self, "D")

		# +1 is the correction for viewStep
		key = self.viewStep + 1

		# key 0 is when we leave the view there will never be data to change ;-)
		if key != 0:
			for element, params in self.viewChangeStorage.pop(key, {}).items():
				if "visible" in params:
					self.alterGuiElementVisibility(element, params["visible"])

				if "xCoord" in params:
					self.alterGuiElementPosition(element, params["xCoord"], params["yCoord"])

	def alterGuiElementVisibility(self, element, visibility):
		names = [element, f"{element}Label"]
		if element.startswith("btn_"):
			names.append(f"{element}Text")

		for name in names:
			if name in self:
				if visibility:
					self[name].show()
				else:
					self[name].hide()

	def alterGuiElementPosition(self, element, xCoord, yCoord):
		xElement, yElement = self[element].getPosition()

		label = f"{element}Label"
		if label in self and self[label].skinAttributes:  # it moves along
			xLabel, yLabel = self[label].getPosition()
			self[label].setPosition(xCoord + xLabel - xElement, yCoord + yLabel - yElement)

		self[element].setPosition(xCoord, yCoord)

	def resetGuiElementsInFastScrollMode(self):
		# lets hide them so that fastScroll does not show up old information
		self.hideMediaPixmaps()

		if not self.usedStillPicture:
			self.resetBackdropImage()

	def resetBackdropImage(self):
		ptr = f"{defaultSkinsFolderPath}/default_FHD/images/picreset.png"
		self["backdrop"].instance.setPixmapFromFile(ptr)

	def handleRatedPixmaps(self):
		rating = mediaFacts.getRating(self.details.get("contentRating", ""))
		self.showPixmapNum("rated", mediaFacts.RATINGS.get(rating), rating)

	def handleSoundPixmaps(self):
		sound = mediaFacts.getSound(self.getMedia())
		self.showPixmapNum("sound", mediaFacts.SOUNDS.get(sound), sound)

	def handleSoundChannelsPixmaps(self):
		channels = self.getMedia().get("audioChannels", "")
		self.showPixmapNum("soundchannels", self.CHANNELS_PIXMAPS.get(channels), channels)

	def handleResolutionPixmaps(self):
		resolution = mediaFacts.getResolution(self.getMedia())
		self.showPixmapNum("resolution", mediaFacts.RESOLUTIONS.get(resolution), resolution)

	def handleAspectPixmaps(self):
		media = self.getMedia()
		self.showPixmapNum("aspect", mediaFacts.getAspect(media), media.get("aspectRatio", ""))

	def handleCodecPixmaps(self):
		codec = self.getMedia().get("videoCodec", "").upper()
		self.showPixmapNum("codec", mediaFacts.CODECS.get(codec), codec)

	def showPixmapNum(self, name, index, value):
		"""
		Show the picture that stands for a value, or none.

		@param index: position in the "pixmaps" of the widget in the skin. A
			skin made before a picture was added has fewer of them
		"""
		widget = self[name]
		count = len(getattr(widget, "iconGlyphs", None) or getattr(widget, "pixmapfiles", None) or widget.pixmaps)  # OpenViX loads them when the first one is shown
		if index is not None and index < count:
			widget.setPixmapNum(index)
			widget.show()
		else:
			if value:
				printl(f"no picture for {name}: {value}", self, "I")
			widget.hide()

	def handlePopularityPixmaps(self):
		# rating is 0-10; the ProgressBar range is 0-100. Multiply before the
		# int() so e.g. 5.5 shows 2.75 stars instead of being truncated to 5.0.
		popularity = getRatingValue(self.details)
		self["rating_stars"].setValue(int(popularity * 10))
		self["rating_stars"].show()

	def getPictureInformationToLoad(self):
		# without the cache they are loaded each time, always to the same name
		if not self.usePicCache:
			self.pname = "temp"
			self.bname = "temp"
			self.mediaPath = "/tmp/"

		self.whatPoster = f"{self.mediaPath}{self.image_prefix}_{self.pname}{self.poster_postfix}"
		self.whatBackdrop = f"{self.mediaPath}{self.image_prefix}_{self.bname}{self.backdrop_postfix}"

		# an episode without a backdrop has the one of its show
		if self.currentViewType.endswith("Backdrop") and self.currentViewMode == "ShowEpisodesDirect" and self.bname != self.pname:
			alterBackdrop = f"{self.mediaPath}{self.image_prefix}_{self.pname}{self.backdrop_postfix}"
			if not exists(self.whatBackdrop) and exists(alterBackdrop):
				self.whatBackdrop = alterBackdrop
				self.resetBackdrop = True
				self.changeBackdrop = True

		printl(f"self.whatPoster : {self.whatPoster}", self, "D")
		printl(f"self.whatBackdrop: {self.whatBackdrop}", self, "D")

	def filter(self):
		if self.onNumberKeyLastChar == " ":
			self["listview"].setList(self.beforeFilterListViewList)

			# we also have to reset the variable because this one is passed to player
			self.listViewList = self.beforeFilterListViewList
			# a new list starts at the top, the listbox would keep the old index
			self["listview"].setIndex(0)
		else:
			# [:1], not [0]: an empty title would raise. The letter is a capital
			matching = [x for x in self.beforeFilterListViewList if x[1].get("title", "")[:1].upper() == self.onNumberKeyLastChar]

			# with a letter no title starts with the list stays
			if matching:
				self.listViewList = matching
				self["listview"].setList(self.listViewList)
				self["listview"].setIndex(0)

		self.refresh()

	def closePlugin(self):
		if config.plugins.dreamplex.useBackdropVideos.value and self.loadedStillPictureLib:
			self.stopBackdropVideo()

		super().closePlugin()

	def restoreLiveTv(self):
		printl("restoring liveTv", self, "D")
		self.session.nav.playService(getLiveTv())

	def stopBackdropVideo(self):
		# stop the m1v playback to avoid blocking the playback of the movie
		self["stillPicture"].finishStillPicture()
