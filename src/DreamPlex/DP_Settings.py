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
from Components.ActionMap import ActionMap
from Components.config import config, ConfigBoolean, ConfigElement, configfile, ConfigSelection, getConfigListEntry
from Components.ConfigList import ConfigListScreen
from Components.Label import Label
from Components.Pixmap import Pixmap
from Components.Sources.StaticText import StaticText
from Screens.HelpMenu import HelpableScreen
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Screens.Standby import QUIT_RESTART, TryQuitMainloop

from . import _
from .DP_Display import displayLayout
from .DP_KeyStrip import ShowsKeys
from .DP_Memory import libraryMemory
from .DP_PathSelector import DPS_PathSelector
from .DP_ThreeD import threeD
from .DP_ViewFactory import getGuiElements
from .DPH_Common import checkDirectory, isServiceAppInstalled, logFile, printl2 as printl
from .DPH_ScreenHelper import DPH_PlexScreen, DPH_SettingsGroups


class DPS_Settings(ShowsKeys, DPH_SettingsGroups, Screen, ConfigListScreen, HelpableScreen, DPH_PlexScreen):

	RESTART = "restart"  # the answer to the main menu, that opens the plugin again

	footerKeys = ("groups", "ok", "exit")

	def __init__(self, session):
		Screen.__init__(self, session)
		self.initKeys()
		HelpableScreen.__init__(self)

		self.guiElements = getGuiElements()

		self.cfglist = []
		ConfigListScreen.__init__(self, self.cfglist, session, on_change=self._changed)

		self.valuesBefore = [(x, x.value) for x in config.plugins.dreamplex.dict().values() if isinstance(x, ConfigElement)]

		self.settingsTitle = _("System Settings")
		self["btn_greenText"] = Label()
		self["btn_green"] = Pixmap()

		self["help"] = StaticText()

		self["setupActions"] = ActionMap(["SetupActions", "ColorActions", "DPS_Settings"],
		{
			"green": self.keySave,
			"red": self.keyCancel,
			"cancel": self.keyCancel,
			"ok": self.ok,
			"left": self.keyLeft,
			"right": self.keyRight,
			"bouquet_up": self.keyBouquetUp,
			"bouquet_down": self.keyBouquetDown,
			"previousGroup": self.previousGroup,
			"nextGroup": self.nextGroup,
		}, -2)

		self.createSetup()

		self["config"].onSelectionChanged.append(self.updateHelp)
		self.onLayoutFinish.append(self.finishLayout)

	def finishLayout(self):
		# first we set the pics for buttons
		self.setColorFunctionIcons()

		self["btn_greenText"].hide()
		self["btn_green"].hide()

	def createSetup(self):
		self.cfglist = []

		# GENERAL SETTINGS
		self.cfglist.append(getConfigListEntry(_("General Settings"), config.plugins.dreamplex.about, ""))
		self.cfglist.append(getConfigListEntry(_("> Boxname"), config.plugins.dreamplex.boxName, _("Enter the name of your box, e.g. Livingroom.")))
		self.cfglist.append(getConfigListEntry(_("> Show Plugin in the Plugin Browser"), config.plugins.dreamplex.showInPlugins, _("One of plugin browser, extensions and main menu always stays on.")))
		self.cfglist.append(getConfigListEntry(_("> Show Plugin in the Extensions (blue key)"), config.plugins.dreamplex.showInExtensions, _("One of plugin browser, extensions and main menu always stays on.")))
		self.cfglist.append(getConfigListEntry(_("> Show Plugin in Main Menu"), config.plugins.dreamplex.showInMainMenu, _("Use this to start the plugin direct in the main menu.")))
		self.cfglist.append(getConfigListEntry(_("> Stop Live TV on startup"), config.plugins.dreamplex.stopLiveTvOnStartup, _("Stop live TV.")))
		self.cfglist.append(getConfigListEntry(_("> Use Cache for Sections"), config.plugins.dreamplex.useCache, _("Keeps the lists of a Plex server to speed up a bit.")))
		self.cfglist.append(getConfigListEntry(_("> Use Picture Cache"), config.plugins.dreamplex.usePicCache, _("Use this only if you do have enough space on your hdd drive or flash.")))

		# USERINTERFACE SETTINGS
		self.cfglist.append(getConfigListEntry(_("User Interface Settings"), config.plugins.dreamplex.about, ""))
		self.cfglist.append(getConfigListEntry(_("> Used Skin"), config.plugins.dreamplex.skin, _("OK shows the skins with a preview.") + " " + _("The new skin is used when the plugin is opened the next time.")))
		styleHint = _("With the colours, pictures and font of the skin. All but the one of the skin show the TV.")
		self.cfglist.append(getConfigListEntry(_("> Main menu"), config.plugins.dreamplex.mainMenuStyle, styleHint))
		self.cfglist.append(getConfigListEntry(_("> Menu of a server"), config.plugins.dreamplex.serverMenuStyle, styleHint))
		self.cfglist.append(getConfigListEntry(_("> Show whether the servers are online"), config.plugins.dreamplex.serverStatus, _("A point beside each server: green = online, yellow = online but not signed in, red = offline, grey = is being checked. It is checked every minute as long as the main menu or the list of the servers is open.")))
		self.cfglist.append(getConfigListEntry(_("> Banner with suggestions"), config.plugins.dreamplex.heroBanner, _("In the menu of a server: what you started and what is new. For all styles of the menu but the one of the skin, which needs a place for it.")))
		if config.plugins.dreamplex.heroBanner.value:
			self.cfglist.append(getConfigListEntry(_(">> Without hidden libraries"), config.plugins.dreamplex.heroWithoutHidden, _("The banner leaves out the libraries that are excluded from the home screen in the settings of the Plex server.")))
		hint = _("The ground takes the colours that the server has found in the picture of the title.")
		for text, entry in (
			(_("> Colours of the picture: large picture with covers"), config.plugins.dreamplex.colorsStage),
			(_("> Colours of the picture: page of a title"), config.plugins.dreamplex.colorsTitle),
			(_("> Colours of the picture: details with covers"), config.plugins.dreamplex.colorsCovers),
			(_("> Colours of the picture: poster wall"), config.plugins.dreamplex.colorsPosters)):
			self.cfglist.append(getConfigListEntry(text, entry, hint))

		self.cfglist.append(getConfigListEntry(_("> Size of the covers in the poster wall"), config.plugins.dreamplex.coverSize, _("Small shows 39 titles, normal 18, large 12.")))
		self.cfglist.append(getConfigListEntry(_("> Screen saver in the menus"), config.plugins.dreamplex.screenSaver, _("Starts after this time without a key, the first key ends it. Not while something is played.")))
		if config.plugins.dreamplex.screenSaver.value != "0":
			self.cfglist.append(getConfigListEntry(_(">> While live TV is running"), config.plugins.dreamplex.screenSaverMode, _("Without live TV behind the menus the screen always gets black.")))

		# SERVERS AND LIBRARIES
		self.cfglist.append(getConfigListEntry(_("Servers and Libraries"), config.plugins.dreamplex.about, ""))
		self.cfglist.append(getConfigListEntry(_("> Arrange the menu of a server"), config.plugins.dreamplex.arrangeLibraries, _("The menu key hides libraries there and changes their order. This is no protection: search and 'On Deck' still find their titles.")))
		self.cfglist.append(getConfigListEntry(_("> Summarize Sections"), config.plugins.dreamplex.summerizeSections, _("Summarize sections in an additional menu step.")))
		self.cfglist.append(getConfigListEntry(_("> Show Filter for Section"), config.plugins.dreamplex.showFilter, _("Show additional filter in an additional menu step e.g. OnDeck")))
		self.cfglist.append(getConfigListEntry(_("> Summarize Servers"), config.plugins.dreamplex.summerizeServers, _("Summarize servers in an additional menu step. (plex.tv only)")))
		self.cfglist.append(getConfigListEntry(_("> Show additional data for plex.tv sections"), config.plugins.dreamplex.showDetailsInList, _("If server summarize is off you can here add additional information for better overview.")))
		if config.plugins.dreamplex.showDetailsInList.value:
			self.cfglist.append(getConfigListEntry(_("> Detail type for additional data"), config.plugins.dreamplex.showDetailsInListDetailType, _("Specify the type of additional data.")))
		self.cfglist.append(getConfigListEntry(_("> Way round over plex.tv (relay)"), config.plugins.dreamplex.useRelay, _("If a server can not be reached from outside. Slow, the server has to make the picture smaller. Only for servers of plex.tv.")))

		# VIEW SETTINGS
		self.cfglist.append(getConfigListEntry(_("View Settings"), config.plugins.dreamplex.about, ""))
		self.cfglist.append(getConfigListEntry(_("> Remember the last use of a library"), config.plugins.dreamplex.rememberLibrary, _("Opens a library with the view, the filter and the title that were used last.")))
		self.cfglist.append(getConfigListEntry(_("> Default View for Movies"), config.plugins.dreamplex.defaultMovieView, _("Specify what view type should start automatically.")))
		self.cfglist.append(getConfigListEntry(_("> Default View for Shows"), config.plugins.dreamplex.defaultShowView, _("Specify what view type should start automatically.")))
		self.cfglist.append(getConfigListEntry(_("> Default View for Music"), config.plugins.dreamplex.defaultMusicView, _("Specify what view type should start automatically.")))

		self.cfglist.append(getConfigListEntry(_("> Default View for mixed content"), config.plugins.dreamplex.defaultMixedView, _("Specify what view type should start automatically.")))

		self.cfglist.append(getConfigListEntry(_("> Show Seen/Unseen count in TvShows"), config.plugins.dreamplex.showUnSeenCounts, _("Calculate and show them for tv shows.")))
		self.cfglist.append(getConfigListEntry(_("> Start with Filtermode"), config.plugins.dreamplex.startWithFilterMode, _("Start with filtermode in any media view.")))

		self.cfglist.append(getConfigListEntry(_("> Show Backdrops as Videos"), config.plugins.dreamplex.useBackdropVideos, _("Use this if you have m1v videos as backdrops. The themes, fast scrolling and live TV in the views are off then.")))
		if config.plugins.dreamplex.useBackdropVideos.value:  # there is only one picture, and one player
			config.plugins.dreamplex.playTheme.value = False
			config.plugins.dreamplex.playThemeMovies.value = False
			config.plugins.dreamplex.fastScroll.value = False
			config.plugins.dreamplex.liveTvInViews.value = False
		else:
			withThemes = config.plugins.dreamplex.playTheme.value or config.plugins.dreamplex.playThemeMovies.value
			self.cfglist.append(getConfigListEntry(_("> Play Themes in TV Shows"), config.plugins.dreamplex.playTheme, _("Plays tv show themes automatically.")))
			self.cfglist.append(getConfigListEntry(_("> Play themes of films"), config.plugins.dreamplex.playThemeMovies, _("Plays the theme music of a film while the cursor rests on it, if the server has one.")))
			if withThemes:
				config.plugins.dreamplex.liveTvInViews.value = False
				self.cfglist.append(getConfigListEntry(_(">> Theme videos"), config.plugins.dreamplex.themeVideos, _("Shows the theme video of a title in the lists, in place of the backdrop. Only from Jellyfin and Emby, and not in every skin.")))
			self.cfglist.append(getConfigListEntry(_("> Use fastScroll as default"), config.plugins.dreamplex.fastScroll, _("No update for additional information in media views to speed up.")))
			if not withThemes and not config.plugins.dreamplex.stopLiveTvOnStartup.value:
				self.cfglist.append(getConfigListEntry(_("> Show live TV in views instead of backdrops"), config.plugins.dreamplex.liveTvInViews, _("Shows live TV while you go through your libraries.")))

		self.cfglist.append(getConfigListEntry(_("> Slide show: time for each photo"), config.plugins.dreamplex.photoSeconds, _("OK or play starts and stops the slide show while a photo is shown.")))
		self.cfglist.append(getConfigListEntry(_("> Load pictures of new titles in the background"), config.plugins.dreamplex.newTitles, _("When a server is opened: the 50 newest films and shows of each library, at most once an hour.")))

		# PLAYER SETTINGS
		self.cfglist.append(getConfigListEntry(_("Player Settings"), config.plugins.dreamplex.about, ""))
		if isServiceAppInstalled():
			self.cfglist.append(getConfigListEntry(_("> Player for streams"), config.plugins.dreamplex.playerService, _("Plays streams with the chosen player. For a single title there is a choice in the menu.")))
		self.cfglist.append(getConfigListEntry(_("> Skip the intro"), config.plugins.dreamplex.skipIntro, _("Only if the server has found it. A Plex server needs a Plex Pass for that.")))
		self.cfglist.append(getConfigListEntry(_("> Skip the credits"), config.plugins.dreamplex.skipCredits, _("Only if the server has found it. A Plex server needs a Plex Pass for that.")))
		self.cfglist.append(getConfigListEntry(_("> Countdown to the next title"), config.plugins.dreamplex.nextTitleCountdown, _("Announces the next title at the credits or at the end. Only if the titles are played one after the other.")))
		self.cfglist.append(getConfigListEntry(_("> Similar titles after a film"), config.plugins.dreamplex.similarAtEnd, _("Shows them when a film was played to its end and no other title follows.")))
		self.cfglist.append(getConfigListEntry(_("> Always show the whole picture"), config.plugins.dreamplex.wholePicture, _("Black bars instead of a stretched or cut picture while the player is open, whatever is set for TV.")))
		self.cfglist.append(getConfigListEntry(_("> DVD folders on the network drives"), config.plugins.dreamplex.dvdPlayer, _("Only for a DVD that the receiver finds by the mappings of the server. All others are converted by the server.")))
		self.cfglist.append(getConfigListEntry(_("> Cover while music is playing"), config.plugins.dreamplex.musicCover, _("Shows the cover, the song, the artist and the album. Without it the screen stays black.")))
		if threeD.getModes():
			self.cfglist.append(getConfigListEntry(_("> Menus in 3D with 3D films"), config.plugins.dreamplex.threeD, _("Recognized by the name of the file, e.g. 3D.HSBS. The TV has to be switched to 3D itself.")))
		self.cfglist.append(getConfigListEntry(_("> Audio track in the language of the receiver"), config.plugins.dreamplex.autoLanguage, _("Switches to the first audio track in this language when a title starts.")))
		self.cfglist.append(getConfigListEntry(_("> Exit function in Player"), config.plugins.dreamplex.exitFunction, _("Specify what the exit button in the player should do.")))
		self.cfglist.append(getConfigListEntry(_("> OK also shows the description"), config.plugins.dreamplex.okShowsInfo, _("In the player: first the info bar, with the next OK the description and cast, then nothing.")))

		# DISPLAY SETTINGS
		self.addDisplaySettings()

		# PATH SETTINGS
		self.cfglist.append(getConfigListEntry(_("Path Settings"), config.plugins.dreamplex.about, ""))

		self.cfglist.append(getConfigListEntry(_("> Media Folder Path"), config.plugins.dreamplex.mediafolderpath, _("Press OK to choose the folder.")))
		self.cfglist.append(getConfigListEntry(_("> Config Folder Path"), config.plugins.dreamplex.configfolderpath, _("Press OK to choose the folder.")))
		self.cfglist.append(getConfigListEntry(_("> Cache Folder Path"), config.plugins.dreamplex.cachefolderpath, _("Press OK to choose the folder.")))
		self.cfglist.append(getConfigListEntry(_("> Player Temp Path"), config.plugins.dreamplex.playerTempPath, _("Press OK to choose the folder.")))

		# REMOTE
		self.cfglist.append(getConfigListEntry(_("Remote Settings"), config.plugins.dreamplex.about, ""))
		self.cfglist.append(getConfigListEntry(_("> Activate Remote Player"), config.plugins.dreamplex.remoteAgent, _("Activate to be able to use with any app with remote function for Plex.")))
		if config.plugins.dreamplex.remoteAgent.value:
			self.cfglist.append(getConfigListEntry(_("> Remote Player Port"), config.plugins.dreamplex.remotePort, _("Change the port to your needs.")))

		# DEBUG
		self.cfglist.append(getConfigListEntry(_("Debug Settings"), config.plugins.dreamplex.about, ""))
		self.cfglist.append(getConfigListEntry(_("> Debug Mode"), config.plugins.dreamplex.debugMode, _("Enable only if needed. Slows down rapidly.")))

		if config.plugins.dreamplex.debugMode.value:
			self.cfglist.append(getConfigListEntry(_("> Write debugfile"), config.plugins.dreamplex.writeDebugFile, _("Without this option we just print to console.")))
			if config.plugins.dreamplex.writeDebugFile.value:
				self.cfglist.append(getConfigListEntry(_(">> Log Folder Path"), config.plugins.dreamplex.logPlace, _("A new dreamplex.log is started here at each start. /tmp is in the memory and empty after a restart.") + "\n" + logFile.getPath(0)))
				if config.plugins.dreamplex.logPlace.value == "own":
					self.cfglist.append(getConfigListEntry(_(">> Own folder"), config.plugins.dreamplex.logfolderpath, _("Press OK to choose the folder.")))
				self.cfglist.append(getConfigListEntry(_(">> Maximum size of the log file"), config.plugins.dreamplex.logMaxSize, _("A new file is started when this size is reached.")))
				self.cfglist.append(getConfigListEntry(_(">> Older log files to keep"), config.plugins.dreamplex.logKeep, _("The file of the last start is one of them. Its name is dreamplex_former.log.")))

		self.showSettings()

	def addDisplaySettings(self):
		plexConfig = config.plugins.dreamplex
		width, height = displayLayout.getSize()
		rows = [(_("Display Settings"), plexConfig.about, "")]
		if min(width, height) > 0:
			rows.append((_("> DreamPlex on the display of the receiver"), plexConfig.displaySkin, _("Shows the selected title and what is playing, on large displays with the poster. Off leaves it to the skin of the display.")))
			if plexConfig.displaySkin.value:
				rows += self.getDisplaySettings(displayLayout.isLarge(width, height))
		rows.append((_("> Show Player Poster on external LCD"), plexConfig.lcd4linux, _("For programs like lcd4linux: the poster of the title that is playing is /tmp/dreamplex.jpg.")))
		self.cfglist += [getConfigListEntry(*x) for x in rows]

	def getDisplaySettings(self, isLarge):
		plexConfig = config.plugins.dreamplex
		rows = []
		if isLarge:
			rows.append((_(">> Picture on the display"), plexConfig.displayPicture, _("Where the picture is, and how much room it gets.")))
			if plexConfig.displayPicture.value != "none":
				rows.append((_(">> Kind of picture"), plexConfig.displayArt, _("The background picture is wide and fills more of the display when it is large.")))
			if plexConfig.displayPicture.value == "side":
				for number in range(1, displayLayout.ROWS + 1):
					row = getattr(plexConfig, f"displayRow{number}")
					rows.append((_(">> On the right, line %d") % number, row, _("In lists only time and date are shown, the others need a title that is playing.")))
					if row.value != "none":
						# xgettext:no-python-format
						hint = _("100 % is as large as it fits.")
						rows.append((_(">> Size of line %d") % number, getattr(plexConfig, f"displayRowSize{number}"), hint))
				rows.append((_(">> Names above the times"), plexConfig.displayLabels, _("A small text above each line, e.g. Remaining.")))
				rows.append((_(">> Alignment of the times"), plexConfig.displayAlign, ""))
				rows.append((_(">> Lines between the times"), plexConfig.displayLines, ""))
			rows.append((_(">> Font size on the display"), plexConfig.displayFont, _("Larger text leaves less room for the picture.")))
		rows.append((_(">> Times with seconds"), plexConfig.displaySeconds, ""))
		rows.append((_(">> Long titles on the display"), plexConfig.displayLongTitles, _("What happens with a title that does not fit.")))
		if plexConfig.displayLongTitles.value == "scroll":
			rows.append((_(">> How often a title scrolls"), plexConfig.displayRuns, _("Then it stands still.")))
		if isLarge:
			rows.append((_(">> Color of the progress bar"), plexConfig.displayBarColor, ""))
			rows.append((_(">> Frame of the progress bar"), plexConfig.displayBarFrame, ""))
		return rows

	def _changed(self):
		self["btn_greenText"].show()
		self["btn_greenText"].setText(_("Save"))
		self["btn_green"].show()

		# which rows there are depends on some of these. A text changes at every key, and none depends on it
		current = self["config"].getCurrent()
		if current and isinstance(current[1], (ConfigBoolean, ConfigSelection)):
			self.keepOneEntry(current[1])
			self.createSetup()

	def keepOneEntry(self, changed):
		"""The plugin has to be found somewhere: the last place that is switched off goes on again."""
		plexConfig = config.plugins.dreamplex
		places = (plexConfig.showInPlugins, plexConfig.showInExtensions, plexConfig.showInMainMenu)
		if any(x is changed for x in places) and not any(x.value for x in places):
			changed.value = True
			self.session.open(MessageBox, _("One of plugin browser, extensions and main menu has to stay on, or DreamPlex could not be opened any more."), MessageBox.TYPE_INFO, timeout=8)

	def getPaths(self):
		plexConfig = config.plugins.dreamplex
		return {"media": plexConfig.mediafolderpath, "config": plexConfig.configfolderpath, "player": plexConfig.playerTempPath, "log": plexConfig.logfolderpath, "cache": plexConfig.cachefolderpath}

	def ok(self):
		cur = self["config"].getCurrent()
		if cur and not self.openGroup():
			myType = next((x for x, y in self.getPaths().items() if y is cur[1]), None)
			if myType is not None:
				self.session.openWithCallback(self.savePathConfig, DPS_PathSelector, cur[1].value, myType)
			elif cur[1] is config.plugins.dreamplex.skin:
				from .DP_SkinPreview import DPS_SkinPreview  # only loaded when somebody chooses a skin
				self.session.openWithCallback(self.saveSkin, DPS_SkinPreview, [(x, cur[1].description[x]) for x in cur[1].choices], cur[1].value)
			else:
				self.keyOK()  # what the image does with it: on/off, the choices or the keyboard

	def saveSkin(self, name):
		if name is not None and name != config.plugins.dreamplex.skin.value:
			config.plugins.dreamplex.skin.value = name
			self.createSetup()
			self._changed()

	def savePathConfig(self, pathValue, myType):
		printl(f"pathValue: {pathValue}", self, "D")
		printl(f"type: {myType}", self, "D")

		# saved with the rest: the green key does it, and EXIT takes it back
		if pathValue is not None and pathValue != self.getPaths()[myType].value:
			self.getPaths()[myType].value = pathValue
			self.createSetup()
			self._changed()

	def keySave(self):
		counts = config.plugins.dreamplex.showUnSeenCounts
		if (counts, counts.value) not in self.valuesBefore:
			libraryMemory.forgetSavedLists()  # they hold the titles as they are shown
		config.plugins.dreamplex.entriescount.save()
		config.plugins.dreamplex.Entries.save()
		config.plugins.dreamplex.save()
		checkDirectory(logFile.getFolder())
		configfile.save()
		self.askForRestart()

	def getRestartSettings(self):
		"""@return: the changed settings that are only read at the start of enigma2, and at the start of the plugin"""
		plexConfig = config.plugins.dreamplex
		needGui = [plexConfig.showInPlugins, plexConfig.showInExtensions, plexConfig.showInMainMenu, plexConfig.remoteAgent]
		if plexConfig.remoteAgent.value:
			needGui += [plexConfig.remotePort, plexConfig.boxName]  # the apps find the receiver by them
		needPlugin = [plexConfig.skin, plexConfig.mainMenuStyle, plexConfig.serverMenuStyle, plexConfig.displaySkin, plexConfig.stopLiveTvOnStartup]
		changed = [item for item, value in self.valuesBefore if item.value != value]
		return [x for x in needGui if x in changed], [x for x in needPlugin if x in changed]

	def askForRestart(self):
		needGui, needPlugin = self.getRestartSettings()
		if needGui or needPlugin:
			names = "\n".join(x[0].lstrip("> ") for x in self.cfglist if x[1] in needGui + needPlugin)
			question = _("The GUI has to be restarted for these settings:\n\n%s\n\nRestart it now?") if needGui else _("DreamPlex has to be opened again for these settings:\n\n%s\n\nDo that now?")
			self.session.openWithCallback(lambda isWanted: self.onRestartAnswer(isWanted, bool(needGui)), MessageBox, question % names, MessageBox.TYPE_YESNO)
		else:
			self.close(None)

	def onRestartAnswer(self, isWanted, isGui):
		if isWanted and isGui:
			# it asks itself when a recording is running, and comes back here after a no
			self.session.openWithCallback(lambda *args: self.close(None), TryQuitMainloop, QUIT_RESTART)
		else:
			self.close(self.RESTART if isWanted else None)

	def keyCancel(self):
		if not self.closeGroup():
			# the image only looks at the rows that are shown
			if any(item.value != value for item, value in self.valuesBefore):
				self.session.openWithCallback(self.cancelConfirm, MessageBox, _("Really close without saving settings?"), MessageBox.TYPE_YESNO, default=False)
			else:
				self.close()

	def cancelConfirm(self, result):
		ConfigListScreen.cancelConfirm(self, result)
		if result:
			# the image only takes back the rows that are shown, and a folder that was replaced
			# because there is no hard disk would be the one on the hard disk again
			for item, value in self.valuesBefore:
				if item.value != value:
					item.value = value

	def keyBouquetUp(self):
		self["config"].instance.moveSelection(self["config"].instance.pageUp)

	def keyBouquetDown(self):
		self["config"].instance.moveSelection(self["config"].instance.pageDown)
