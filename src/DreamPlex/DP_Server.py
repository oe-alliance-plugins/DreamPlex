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
from copy import deepcopy
from os.path import isfile, join

from enigma import eTimer, getDesktop

from Components.ActionMap import ActionMap
from Components.config import config, ConfigBoolean, configfile, ConfigSelection, getConfigListEntry
from Components.ConfigList import ConfigListScreen
from Components.Input import Input
from Components.Label import Label
from Components.Pixmap import Pixmap
from Components.Sources.List import List
from Components.Sources.StaticText import StaticText
from Screens.ChoiceBox import ChoiceBox
from Screens.InputBox import InputBox
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Tools.Directories import resolveFilename, SCOPE_PLUGINS
from Tools.LoadPixmap import LoadPixmap

from . import _
from .DP_Config import copyServerEntryConfig, initServerEntryConfig
from .DP_KeyStrip import ShowsKeys
from .DP_Libraries import libraries
from .DP_Mappings import DPS_Mappings
from .DP_ServerStatus import serverStatus, ShowsServerStatus
from .DP_SignIn import DPS_SignIn, EmbyConnectPin, QuickConnectPin
from .DP_Users import DPS_Users
from .DP_ViewFactory import getGuiElements
from .DPH_Common import fireAndForget, getIpText, getXmlContent, printl2 as printl, runInThread, testPlexConnectivity, writeXmlContent
from .DPH_MediaBrowserFinder import mediaBrowserFinder
from .DPH_PlexGdm import PlexGdm
from .DPH_ScreenHelper import DPH_PlexScreen, DPH_SettingsGroups
from .DPH_Singleton import Singleton

# how many one-second polls to wait for the GDM search before giving up, so a
# silent network cannot leave the timer running for ever
GDM_MAX_ATTEMPTS = 10


class DPS_Server(ShowsKeys, ShowsServerStatus, Screen, DPH_PlexScreen):
	"""For skinners: "entryList" has name (with a coloured point: online or not), address, port or e-mail, active, the settings and the sign of the kind of server (png = 5)."""

	ICONS = resolveFilename(SCOPE_PLUGINS, "Extensions/DreamPlex/skins/default_FHD/icons")

	gdmTimer = None
	gdmClient = None
	gdmAttempts = 0
	othersFound = None  # list of the servers that are not Plex, None as long as it is not known

	footerKeys = ("ok", "menu", "exit")

	def __init__(self, session):
		Screen.__init__(self, session)
		self.initKeys()

		self.guiElements = getGuiElements()

		self.setTitle(_("System Server"))

		self["entryList"] = List(self.buildEntryList(), True)
		self["header"] = Label()
		self["columnHeader"] = Label()

		self["btn_redText"] = Label()
		self["btn_red"] = Pixmap()

		self["btn_greenText"] = Label()
		self["btn_green"] = Pixmap()

		self["btn_yellowText"] = Label()
		self["btn_yellow"] = Pixmap()

		self["btn_blueText"] = Label()
		self["btn_blue"] = Pixmap()

		self["actions"] = ActionMap(["WizardActions", "MenuActions", "ShortcutActions"],
			{
				"ok": self.keyOk,
				"back": self.keyClose,
				"red": self.keyRed,
				"yellow": self.keyYellow,
				"green": self.keyGreen,
				"blue": self.keyBlue,
				"menu": self.keyMenu,
				}, -1)

		self["entryList"].onSelectionChanged.append(self.updateHeader)
		self.initServerStatus()
		self.onLayoutFinish.append(self.finishLayout)
		self.onClose.append(self.stopDiscovery)

	def finishLayout(self):
		# first we set the pics for buttons
		self.setColorFunctionIcons()

		self.updateHeader()

		self["columnHeader"].setText(_("Name                                         IP/plex.tv                                            Port/Email                                        Active"))

		self["btn_redText"].setText(_("Delete"))
		self["btn_greenText"].setText(_("Add"))
		self["btn_yellowText"].setText(_("Sync Media"))
		self["btn_blueText"].setText(_("Discover"))

	def getPicture(self, kind):
		"""@return: the sign of the kind of server, as large as the skins have the place for it"""
		size = 34 * getDesktop(0).size().height() // 1080
		return LoadPixmap(join(self.ICONS, f"server-{kind}.svg"), getDesktop(0), None, size, size)

	def buildEntryList(self):
		self.myEntryList = []

		for serverConfig in config.plugins.dreamplex.Entries:

			name = serverConfig.name.value

			if serverConfig.connectionType.value == "2":
				text1 = serverConfig.myplexUrl.value
				text2 = serverConfig.myplexUsername.value
			else:
				text1 = serverConfig.dns.value if serverConfig.connectionType.value == "1" else getIpText(serverConfig.ip.value)
				text2 = str(serverConfig.port.value)

			active = _("yes") if serverConfig.state.value else _("no")

			self.myEntryList.append((serverStatus.getName(serverConfig, name), text1, text2, active, serverConfig, self.getPicture(serverConfig.serverKind.value)))

		return self.myEntryList

	def updateList(self):
		self["entryList"].setList(self.buildEntryList())
		self.updateHeader()
		serverStatus.check()  # a new one or other settings

	def onServerStatus(self):
		self["entryList"].updateList(self.buildEntryList())  # keeps the selected entry
		self.updateHeader()

	def updateHeader(self):
		serverConfig = self.getSelectedServer()
		status = serverStatus.getText(serverConfig) if serverConfig is not None else ""
		self["header"].setText(f"{serverConfig.name.value}: {status}   {_('MENU: copy the entry')}" if status else f"{_('Server List:')}   {_('MENU: copy the entry')}")

	def getSelectedServer(self):
		entry = self["entryList"].getCurrent()  # None in an empty list
		return entry[4] if entry else None

	def keyClose(self):
		self.close()

	def keyGreen(self):
		DPS_ServerConfig.askForKind(self.session, self.updateList)

	def keyRed(self):
		if self.getSelectedServer() is not None:
			self.session.openWithCallback(self.deleteConfirm, MessageBox, _("Really delete this Server Entry?"), default=False)

	def useSelectedServerData(self, choice):
		if choice is not None:
			serverData = choice[1]
			self.session.openWithCallback(self.updateList, DPS_ServerConfig, None, serverData)

	def keyOk(self):
		serverConfig = self.getSelectedServer()
		if serverConfig is not None:
			self.session.openWithCallback(self.updateList, DPS_ServerConfig, serverConfig)

	def keyMenu(self):
		serverConfig = self.getSelectedServer()
		if serverConfig is not None:
			self.session.openWithCallback(self.updateList, DPS_ServerConfig, None, source=serverConfig)

	def keyYellow(self):
		serverConfig = self.getSelectedServer()
		if serverConfig is not None:
			from .DP_Syncer import DPS_Syncer  # only for those who sync
			self.session.open(DPS_Syncer, "sync", serverConfig)

	def keyBlue(self):
		"""Searches for servers in the local network, a timer looks for the answers."""

		if self.gdmClient is not None:
			printl("still searching, leaving ...", self, "D")
			return

		self.gdmClient = PlexGdm()
		self.gdmClient.start_discovery(True)
		self.othersFound = None
		client = self.gdmClient
		runInThread(mediaBrowserFinder.search, lambda found, error: self.onOthersFound(client, found), screen=self)

		self.gdmAttempts = 0

		# reuse the timer object rather than replacing a live one
		if self.gdmTimer is None:
			self.gdmTimer = eTimer()
			self.gdmTimer.callback.append(self.checkDiscovery)

		self.gdmTimer.start(1000, False)

	def onOthersFound(self, client, found):
		"""The answers of Jellyfin and Emby."""
		if client is self.gdmClient:  # else it is an older search
			self.othersFound = found or []

	def checkDiscovery(self):
		self.gdmAttempts += 1

		if (not self.gdmClient.discovery_complete or self.othersFound is None) and self.gdmAttempts < GDM_MAX_ATTEMPTS:
			printl(f"waiting for results ({self.gdmAttempts}/{GDM_MAX_ATTEMPTS})", self, "D")
			return

		serverList = [*(self.gdmClient.getServerList() or []), *(self.othersFound or [])]
		printl(f"serverList: {serverList}", self, "D")
		self.stopDiscovery()

		if not serverList:
			self.session.open(MessageBox, _("No server answered the search."), MessageBox.TYPE_INFO, timeout=5)
			return

		menu = []
		for server in serverList:
			printl(f"server: {server}", self, "D")
			menu.append((f"{libraries.NAMES[server.get('kind', 'plex')]}: {server.get('serverName')} ({server.get('server')}:{server.get('port')})", server,))

		printl(f"menu: {menu}", self, "D")
		self.session.openWithCallback(self.useSelectedServerData, ChoiceBox, title=_("Select server"), list=menu)

	def stopDiscovery(self):
		if self.gdmTimer is not None:
			self.gdmTimer.stop()
		if self.gdmClient is not None:
			fireAndForget(self.gdmClient.stop_discovery)  # waits for its thread, up to a second
			self.gdmClient = None

	def forgetServer(self, serverId):
		"""The network drives and the Home users of a deleted server. A new one can get the same id."""
		for name in ("mountMappings", "homeUsers"):
			location = join(config.plugins.dreamplex.configfolderpath.value, name)
			tree = getXmlContent(location) if isfile(location) else None
			servers = [x for x in tree.findall("server") if x.get("id") == str(serverId)] if tree is not None else []
			if servers:
				for server in servers:
					tree.remove(server)
				try:
					writeXmlContent(tree, location)
				except OSError as e:
					printl(f"{location}: {e}", self, "W")

	def deleteConfirm(self, result):
		if not result:
			return

		sel = self.getSelectedServer()
		self.forgetServer(sel.id.value)
		config.plugins.dreamplex.entriescount.value -= 1
		config.plugins.dreamplex.entriescount.save()
		config.plugins.dreamplex.Entries.remove(sel)
		config.plugins.dreamplex.Entries.save()
		config.plugins.dreamplex.save()
		configfile.save()
		self.updateList()


class DPS_ServerConfig(ShowsKeys, DPH_SettingsGroups, ConfigListScreen, Screen, DPH_PlexScreen):

	useMappings = False
	useHomeUsers = False
	authenticated = False
	source = None  # the entry this one is a copy of
	firstToken = None  # of plex.tv, as it was when the screen was opened

	# what waits for an answer. In the class: a closed screen has no attributes
	# of its own any more, and that answer finds this one
	request = None

	footerKeys = ("groups", "ok", "exit")

	@staticmethod
	def askForKind(session, onClosed):
		"""A new server: first which kind it is, then its settings."""

		def onKind(choice=None):
			if choice:
				session.openWithCallback(onClosed, DPS_ServerConfig, None, kind=choice[1])

		session.openWithCallback(onKind, ChoiceBox, title=f"{_('Add server')}\n{_('Which kind of server do you want to add?')}", list=[(name, kind) for kind, name in libraries.NAMES.items()])

	def __init__(self, session, entry, data=None, source=None, kind=None):
		"""@param entry: None for a new one, then data is what the search has found or source the entry to copy, kind the one that was asked for"""
		Screen.__init__(self, session)
		self.initKeys()

		self.guiElements = getGuiElements()

		self["actions"] = ActionMap(["DPS_ServerConfig", "ColorActions"],
		{
			"green": self.keySave,
			"cancel": self.keyCancel,
			"exit": self.keyCancel,
			"yellow": self.keyYellow,
			"blue": self.keyBlue,
			"red": self.keyRed,
			"left": self.keyLeft,
			"right": self.keyRight,
			"ok": self.keyOk,
			"previousGroup": self.previousGroup,
			"nextGroup": self.nextGroup,
		}, -2)

		self["help"] = StaticText()

		self.settingsTitle = _("Server Config")
		self.setTitle(self.settingsTitle)

		self["btn_redText"] = Label()
		self["btn_red"] = Pixmap()

		self["btn_greenText"] = Label()
		self["btn_green"] = Pixmap()

		self["btn_yellowText"] = Label()
		self["btn_yellow"] = Pixmap()

		self["btn_blueText"] = Label()
		self["btn_blue"] = Pixmap()

		if entry is None:
			self.newmode = 1
			self.source = source
			self.current = initServerEntryConfig() if source is None else copyServerEntryConfig(source)
			if data is not None:
				ipBlocks = data.get("server").split(".")
				self.current.name.value = data.get("serverName")
				self.current.ip.value = [int(x) for x in ipBlocks]
				self.current.port.value = int(data.get("port"))
				self.current.serverKind.value = data.get("kind", "plex")
				self.current.secureConnection.value = data.get("isSecure", False)
			if kind is not None:
				self.current.serverKind.value = kind
				self.adaptToKind()
				self.onLayoutFinish.append(self.searchServer)

		else:
			self.newmode = 0
			self.current = entry
			self.currentId = self.current.id.value
			printl(f"currentId: {self.currentId}", self, "D")

		self.firstToken = self.current.myplexToken.value
		self.cfglist = []
		ConfigListScreen.__init__(self, self.cfglist, session, on_change=self.settingChanged)

		self["config"].onSelectionChanged.append(self.updateHelp)

		self.onLayoutFinish.append(self.finishLayout)

		self.onShown.append(self.checkForPinUsage)

	def finishLayout(self):
		# first we set the pics for buttons
		self.setColorFunctionIcons()

		self.setKeyNames()

	def searchServer(self):
		"""The address of a new server, if one answers in the local network."""
		kind = self.current.serverKind.value

		def work():
			if kind != "plex":
				return mediaBrowserFinder.search((kind, ))
			client = PlexGdm()
			client.discover()
			return client.getServerList()

		runInThread(work, lambda found, error: self.onServersFound(kind, found or []), screen=self)

	def onServersFound(self, kind, found):
		if self.current.serverKind.value != kind or self.current.ip.value != self.current.ip.default or self.request is not None:
			return  # something was entered meanwhile
		known = {(getIpText(x.ip.value), x.port.value) for x in config.plugins.dreamplex.Entries if x is not self.current and x.connectionType.value == "0"}
		found = [x for x in found if (x["server"], int(x.get("port") or 0)) not in known]
		if len(found) > 1 and self.execing:
			self.session.openWithCallback(self.useFoundServer, ChoiceBox, title=_("Select server"), list=[(f"{x.get('serverName')} ({x['server']}:{x.get('port')})", x) for x in found])
		elif len(found) == 1:
			self.useFoundServer(("", found[0]))
		elif not found:
			self["help"].setText(_("No server answered the search."))

	def useFoundServer(self, choice=None):
		if choice:
			data = choice[1]
			self.current.ip.value = [int(x) for x in data["server"].split(".")]
			self.current.port.value = int(data["port"])
			self.current.secureConnection.value = data.get("isSecure", False)
			if self.isPlex():  # the others are called like their kind, both name themselves like the computer
				self.current.name.value = data.get("serverName") or self.current.name.value
			if self.authenticated:  # else the list is made in a moment
				self.createSetup()
			self["help"].setText(_("Found in the home network: %s") % f"{data.get('serverName')} ({data['server']}:{data['port']})")

	def checkForPinUsage(self):
		self.onShown = []

		if not self.authenticated:
			if self.current.protectSettings.value:
				self.session.openWithCallback(self.askForPin, InputBox, title=_("Please enter the pincode!"), type=Input.PIN)
			else:
				self.authenticated = True
				self.createSetup()
		else:
			self.createSetup()

	def askForPin(self, enteredPin):
		if enteredPin is None:
			# EXIT. Without the pin the screen may not stay open: its list is
			# empty, but left and right would fill it and the buttons work
			self.close()
		else:
			try:
				isCorrect = int(enteredPin) == int(self.current.settingsPin.value)
			except ValueError:  # OK with nothing typed, or with letters
				isCorrect = False

			if isCorrect:
				self.authenticated = True
				self.createSetup()
			else:
				self.session.open(MessageBox, _("The pin was wrong! Returning ..."), MessageBox.TYPE_INFO)
				self.close()

	def createSetup(self):
		self.cfglist = []
		self.cfglist.append(getConfigListEntry(_("General Settings"), config.plugins.dreamplex.about, ""))
		self.cfglist.append(getConfigListEntry(_(" > State"), self.current.state, _("Toggle state to on/off to show this server in the list or not.")))
		self.cfglist.append(getConfigListEntry(_(" > Autostart"), self.current.autostart, _("Enter this server automatically on startup.")))
		if self.current.autostart.value:
			self.cfglist.append(getConfigListEntry(_(" >> Exit closes DreamPlex"), self.current.exitClosesPlugin, _("Without the way over the main menu, which is then the last entry in the menu of this server.")))
		self.cfglist.append(getConfigListEntry(_(" > Name"), self.current.name, _("Simply a name for better overview")))
		self.cfglist.append(getConfigListEntry(_(" > Trailer"), self.current.loadExtraData, _("What the video button shows for a title: the trailers of the server (Plex needs a Plex Pass) or a search on YouTube (needs the package yt-dlp, System check installs it).")))

		self.cfglist.append(getConfigListEntry(_("Connection Settings"), config.plugins.dreamplex.about, ""))
		self.cfglist.append(getConfigListEntry(_(" > Kind of server"), self.current.serverKind, ""))
		self.cfglist.append(getConfigListEntry(_(" > Connection Type"), self.current.connectionType, _("Select your type how the box is reachable.")))

		self.cfglist.append(getConfigListEntry(_(" > Secure connection (https)"), self.current.secureConnection, _("Needed if secure connections are set to required in the settings of the server.")))

		if not self.isPlex():
			self.addMediaBrowserSettings()

		elif self.current.connectionType.value == "0" or self.current.connectionType.value == "1":  # IP or DNS
			self.cfglist.append(getConfigListEntry(_(" > Local Authentication"), self.current.localAuth, _("Use this if you secured your plex server in the settings.")))
			if self.current.connectionType.value == "0":
				self.addIpSettings()
			else:
				self.cfglist.append(getConfigListEntry(_(" >> DNS"), self.current.dns, ""))
				self.cfglist.append(getConfigListEntry(_(" >> Port"), self.current.port, ""))
			self.cfglist.append(getConfigListEntry(_(" > Access Token (optional)"), self.current.accessToken, _("X-Plex-Token used to authenticate against this server. Overrides local authentication and plex.tv tokens.")))
			if self.current.localAuth.value:
				self.addMyPlexSettings()

		elif self.current.connectionType.value == "2":  # plex.tv
			self.addMyPlexSettings()

		self.cfglist.append(getConfigListEntry(_("Playback Settings"), config.plugins.dreamplex.about, ""))

		self.cfglist.append(getConfigListEntry(_(" > Playback Type"), self.current.playbackType, ""))
		self.useMappings = self.current.playbackType.value == "2"
		if self.current.playbackType.value == "0":
			self.cfglist.append(getConfigListEntry(_(" >> Convert DTS and TrueHD sound to AC3"), self.current.convertSound, _("For televisions and receivers without DTS. The server converts only the sound and leaves the picture as it is. With ServiceApp and exteplayer3 the receiver does it.")))
			if self.current.convertSound.value:
				self.cfglist.append(getConfigListEntry(_(" >>> Files to convert"), self.current.convertSoundFiles, _("Some receivers play DTS in .mkv files, but not in .ts files.")))

		elif self.current.playbackType.value == "1":
			if self.isPlex():
				self.cfglist.append(getConfigListEntry(_(" >> Use universal Transcoder"), self.current.universalTranscoder, _("Needs the HLS plugin of GStreamer, System check looks for it.")))
			if self.isPlex() and not self.current.universalTranscoder.value:
				self.cfglist.append(getConfigListEntry(_(" >> Transcoding quality"), self.current.quality, _("Needs the HLS plugin of GStreamer, System check looks for it.")))
				self.cfglist.append(getConfigListEntry(_(" >> Segmentsize in seconds"), self.current.segments, _("Needs the HLS plugin of GStreamer, System check looks for it.")))
			else:
				self.cfglist.append(getConfigListEntry(_(" >> Transcoding video codec"), self.current.transcodeVideoCodec, _("H.264 works everywhere. HEVC/H.265 halves the bitrate but the server must be Plex Pass with hardware encoding enabled ('Enable HEVC video encoding' in Transcoder settings, not available on AMD) - if it cannot, the server silently falls back to H.264.")))
				# each codec has its own ladder, so only the one in use is shown
				if self.current.transcodeVideoCodec.value == "hevc":
					self.cfglist.append(getConfigListEntry(_(" >> Transcoding quality"), self.current.uniQualityHevc, _("Same bitrates as H.264 but a bigger picture at every step, because HEVC needs clearly less bitrate for the same quality. 1440p and 2160p ask a lot from the server and only pay off with a source of that resolution.")))
				else:
					self.cfglist.append(getConfigListEntry(_(" >> Transcoding quality"), self.current.uniQuality, _("Needs the HLS plugin of GStreamer, System check looks for it.")))

		elif self.current.playbackType.value == "2":
			self.cfglist.append(getConfigListEntry(_("> Search and use forced subtitles"), self.current.useForcedSubtitles, _("Monitor playback to activate subtitles automatically if needed. You have to enable subtitles with the 'Text' button first.")))

			self.cfglist.append(getConfigListEntry(_("Subtitle Settings"), config.plugins.dreamplex.about, ""))
			self.cfglist.append(getConfigListEntry(_(" >> Enable Subtitle renaming in direct local mode"), self.current.srtRenamingForDirectLocal, _("Renames filename.eng.srt automatically to filename.srt so e2 is able to read them.")))
			if self.current.srtRenamingForDirectLocal.value:
				self.cfglist.append(getConfigListEntry(_(" >> Target subtitle language"), self.current.subtitlesLanguage, _("Search string that should be removed from srt file.")))

		self.cfglist.append(getConfigListEntry(_("Wake On Lan Settings"), config.plugins.dreamplex.about, ""))
		self.cfglist.append(getConfigListEntry(_(" > Use Wake on Lan (WoL)"), self.current.wol, ""))

		if self.current.wol.value:
			self.cfglist.append(getConfigListEntry(_(" >> Mac address (Size: 12 alphanumeric no separator) only for WoL"), self.current.wol_mac, ""))
			self.cfglist.append(getConfigListEntry(_(" >> Wait for server delay (max 180 seconds) only for WoL"), self.current.wol_delay, ""))

		self.cfglist.append(getConfigListEntry(_("Sync Settings"), config.plugins.dreamplex.about, ""))
		self.cfglist.append(getConfigListEntry(_(" > Sync Movies Media"), self.current.syncMovies, _("Sync this content.")))
		self.cfglist.append(getConfigListEntry(_(" > Sync Shows Media"), self.current.syncShows, _("Sync this content.")))
		self.cfglist.append(getConfigListEntry(_(" > Sync Music Media"), self.current.syncMusic, _("Sync this content.")))

		self.showSettings()

		self.useHomeUsers = self.current.myplexHomeUsers.value

		self.setKeyNames()

	def isPlex(self):
		return self.current.serverKind.value == "plex"

	def addMediaBrowserSettings(self):
		if self.current.connectionType.value == "1":
			self.cfglist.append(getConfigListEntry(_(" >> DNS"), self.current.dns, _("With the path if there is one, e.g. my.server.net/jellyfin")))
			self.cfglist.append(getConfigListEntry(_(" >> Port"), self.current.port, ""))
		else:
			self.addIpSettings()
		hint = _("The password is not needed with %s (blue).") % self.getSignInWithCode()[0]
		self.cfglist.append(getConfigListEntry(_(" > User name"), self.current.userName, hint))
		self.cfglist.append(getConfigListEntry(_(" > Password"), self.current.userPassword, hint))
		self.cfglist.append(getConfigListEntry(_(" > API key (optional)"), self.current.accessToken, _("Instead of the password. The user name says whose marks for watched count.")))

	def getSignInWithCode(self):
		"""@return: name of the way to sign in without a password, and what does it"""
		return ("Quick Connect", QuickConnectPin) if self.current.serverKind.value == "jellyfin" else ("Emby Connect", EmbyConnectPin)

	def adaptToKind(self):
		"""Another kind of server was chosen: what was not changed yet gets the values that are usual for it."""
		isPlex = self.isPlex()
		if self.current.port.value == (8096 if isPlex else 32400):
			self.current.port.value = 32400 if isPlex else 8096
		if self.current.name.value in ("PlexServer", "Jellyfin", "Emby"):
			self.current.name.value = {"plex": "PlexServer"}.get(self.current.serverKind.value, libraries.NAMES[self.current.serverKind.value])

	def addIpSettings(self):
		self.cfglist.append(getConfigListEntry(_(" >> IP"), self.current.ip, ""))
		self.cfglist.append(getConfigListEntry(_(" >> Port"), self.current.port, ""))

	def addMyPlexSettings(self):
		self.cfglist.append(getConfigListEntry(_(" >> plex.tv Username"), self.current.myplexUsername, _("Leave username or password empty to sign in with a code: press blue, then enter the code at plex.tv/link.")))
		self.cfglist.append(getConfigListEntry(_(" >> plex.tv Password"), self.current.myplexPassword, ""))
		self.cfglist.append(getConfigListEntry(_(" >> plex.tv Token"), self.current.myplexToken, _("Filled in automatically after a successful login. You can also paste a token here to use one issued elsewhere - leave it empty to force a fresh login with the username and password above.")))

		self.cfglist.append(getConfigListEntry(_(" >> plex.tv Home Users"), self.current.myplexHomeUsers, _("Use Home Users?")))
		if self.current.myplexHomeUsers.value:
			self.cfglist.append(getConfigListEntry(_(" >> Ask for the user at the start"), self.current.askForUser, _("Shows the list of users when this server is opened. Without a choice it is not opened.")))
			self.cfglist.append(getConfigListEntry(_(" >> Use Settings Protection"), self.current.protectSettings, _("Ask for pin?")))
			if self.current.protectSettings.value:
				self.cfglist.append(getConfigListEntry(_(" >> Settings Pincode"), self.current.settingsPin, _("Pincode for changing settings")))

			self.cfglist.append(getConfigListEntry(_(" >> plex.tv Pin Protection"), self.current.myplexPinProtect, _("Use Pinprotection for switch back to plex.tv user?")))
			if self.current.myplexPinProtect.value:
				self.cfglist.append(getConfigListEntry(_(" >> plex.tv Pincode"), self.current.myplexPin, _("Pincode for switching back from any home user.")))

	def usesPlexTv(self):
		return self.isPlex() and (self.current.localAuth.value or self.current.connectionType.value == "2")

	def setKeyNames(self):
		self["btn_greenText"].setText(_("Save"))

		if self.useMappings and self.newmode == 0:
			self["btn_yellowText"].setText(_("Mappings"))
			self["btn_yellowText"].show()
			self["btn_yellow"].show()
		elif self.isPlex() and self.current.localAuth.value:
			self["btn_yellowText"].setText(_("get local auth Token"))
			self["btn_yellowText"].show()
			self["btn_yellow"].show()
		else:
			self["btn_yellowText"].hide()
			self["btn_yellow"].hide()

		if self.usesPlexTv():
			if self.useHomeUsers and self.newmode == 0:
				self["btn_redText"].setText(_("Home Users"))
				self["btn_redText"].show()
				self["btn_red"].show()
			else:
				self["btn_redText"].hide()
				self["btn_red"].hide()

			self["btn_blueText"].setText(_("Sign in to plex.tv"))

			self["btn_blueText"].show()
			self["btn_blue"].show()
		else:
			self["btn_redText"].hide()
			self["btn_red"].hide()
			self["btn_blueText"].setText(_("Sign in"))
			self["btn_blueText"].show()
			self["btn_blue"].show()

	def settingChanged(self):
		"""Rebuild the list: which rows it has depends on some of its values.

		Yes/no and choices only: a text or a number changes at every key, and
		no row depends on one.
		"""

		current = self["config"].getCurrent()  # None while the pin is not given
		if current and current[1] is self.current.serverKind:
			self.adaptToKind()
		if not self.isPlex() and self.current.connectionType.value == "2":  # plex.tv
			self.current.connectionType.value = "0"
		if current and isinstance(current[1], (ConfigBoolean, ConfigSelection)):
			self.createSetup()

	def ask(self, work, onAnswer):
		"""
		Ask plex.tv or the server off the main loop, as both can be out of reach.
		The colour keys do nothing until the answer comes, and EXIT is the end
		of it.
		"""

		self.request = request = object()

		def onDone(result, error):
			if request is not self.request:
				printl("screen closed meanwhile, leaving ...", self, "D")
				return

			self.request = None
			onAnswer(result, error)

		self["help"].setText(_("Loading..."))
		runInThread(work, onDone, screen=self)

	def openLibrary(self):
		"""With the settings as they are on the screen."""
		self.plexInstance = Singleton().getPlexInstance(libraries.create(self.current))
		return self.plexInstance

	def keySave(self):
		if self.request is not None:
			printl("still asking, leaving ...", self, "D")
			return

		if self.isPlex() and self.usesPlexTv():
			self.checkForOtherAccount()
		plexInstance = self.openLibrary()
		if not self.isPlex():
			self.ask(plexInstance.checkAccount, self.onAccountChecked)
			return

		usesPlexTv = self.current.connectionType.value == "2"
		needsLocalToken = self.current.localAuth.value and not self.current.accessToken.value.strip()

		def work():
			if usesPlexTv:
				return plexInstance.getSharedServerForPlexUser(), None

			# a server takes the token of the account itself only from its owner
			localToken = signInError = None
			if needsLocalToken:
				plexInstance.signIn()  # only if there is no token yet
				if plexInstance.serverConfig_myplexToken:
					localToken = plexInstance.getPlexUserTokenForLocalServerAuthentication()
				else:
					signInError = plexInstance.lastError
			if localToken:
				plexInstance.setAccessTokenHeader(plexInstance.g_currentServer, localToken)

			url = f"{plexInstance.http}://{plexInstance.g_host}:{plexInstance.serverConfig_port}"
			xmlResponse = plexInstance.getXmlTreeFromUrl(url)
			plexInstance.lastError = plexInstance.lastError or signInError  # the request to the server forgets it
			return xmlResponse, localToken

		def onAnswer(result, error):
			xmlResponse, localToken = result or (False, None)
			if localToken:
				self.current.myplexLocalToken.value = localToken
			self.onServerAsked(plexInstance, xmlResponse, error)

		self.ask(work, onAnswer)

	def checkForOtherAccount(self):
		"""
		With only the name changed the token stayed the one of the account before, and with
		another token the one for the server at home did: the libraries were still those of the other user.
		"""
		current, token = self.current, self.current.myplexToken.value
		username, owner = current.myplexUsername.value, current.myplexTokenUsername.value
		isEntered = self.firstToken is not None and token not in ("", self.firstToken)
		if isEntered or (token and username and owner and username.lower() != owner.lower()):
			self.plexInstance = self.openLibrary()
			self.plexInstance.forgetAccount()
			if isEntered:  # by hand: whose one it is only the user knows
				current.myplexToken.value, current.myplexTokenUsername.value = token, username
				self.firstToken = token

	def onServerAsked(self, plexInstance, xmlResponse, error):
		answered = error is None and xmlResponse is not False
		machineIdentifiers = ""

		if answered:
			machineIdentifier = xmlResponse.get("machineIdentifier")
			if machineIdentifier is not None:
				machineIdentifiers += machineIdentifier

			# plex.tv lists the servers of the account
			for server in xmlResponse.findall("Server"):
				machineIdentifier = server.get("machineIdentifier")
				if machineIdentifier is not None:
					machineIdentifiers += f", {machineIdentifier}"

		# remote playback finds the server by this. No answer is no reason to
		# forget the one we have
		if machineIdentifiers:
			self.current.machineIdentifier.value = machineIdentifiers
		printl(f"machineIdentifier: {self.current.machineIdentifier.value}", self, "D")

		# Only sign in to plex.tv when there is no token yet. Re-authenticating
		# on every save breaks servers provisioned with a token but no stored
		# password (the token is what runtime uses anyway - see
		# signIn), turning any edit into "Invalid email, username, or
		# password". Clear the token field to force a fresh login.
		needsToken = self.usesPlexTv() and not self.current.myplexToken.value

		# without a token the library has already tried to sign in, see
		# signIn(). If nobody answered, trying once more is only a longer wait
		signInUnanswered = plexInstance.g_error and plexInstance.getLastResponse() is None

		if needsToken and not signInUnanswered:
			if self.hasPlexTvPassword():
				self.askForPlexTvToken()
			else:
				self.session.openWithCallback(self.onSignedInAndSave, DPS_SignIn)
		elif signInUnanswered or not answered:
			message = (_("Error:") + "\n%s") % (plexInstance.lastError or error)
			self.session.openWithCallback(self.saveNow, MessageBox, message, MessageBox.TYPE_INFO)
		else:
			self.saveNow()

	def onAccountChecked(self, isFine, error):
		self.updateHelp()
		if isFine:
			self.saveNow()
		else:  # a server that is off now, or a wrong password: the settings shall not be lost
			message = (_("Error:") + "\n%s") % (self.plexInstance.lastError or error)
			self.session.openWithCallback(self.saveNow, MessageBox, message, MessageBox.TYPE_INFO)

	def copyMappings(self):
		"""The network drives belong to the id of a server."""
		location = join(config.plugins.dreamplex.configfolderpath.value, "mountMappings")
		tree = getXmlContent(location) if isfile(location) else None
		servers = [x for x in tree.findall("server") if x.get("id") == str(self.source.id.value)] if tree is not None else []
		if servers:
			server = deepcopy(servers[0])
			server.set("id", str(self.current.id.value))
			tree.append(server)
			try:
				writeXmlContent(tree, location)
			except OSError as e:
				printl(f"{location}: {e}", self, "W")

	def saveNow(self, retval=None):
		if self.newmode == 1:
			config.plugins.dreamplex.entriescount.value += 1
			if self.source is not None:
				self.copyMappings()

		config.plugins.dreamplex.entriescount.save()
		config.plugins.dreamplex.Entries.save()
		config.plugins.dreamplex.save()
		configfile.save()

		self.close()

	def keyOk(self):
		if not self.openGroup():
			self.keyOK()  # what the image does with it: on/off, the choices or the keyboard

	def keyCancel(self):
		if self.closeGroup():
			return

		if self.newmode == 1:
			config.plugins.dreamplex.Entries.remove(self.current)
		else:
			# all of it: the image only takes back the rows that are shown, and
			# which ones these are depends on what was changed
			for item in self.current.dict().values():
				item.cancel()
		ConfigListScreen.cancelConfirm(self, True)

	def keyYellow(self):
		if self.request is not None:
			printl("still asking, leaving ...", self, "D")
			return

		# as in setKeyNames(): a new server has no id yet
		if self.useMappings and self.newmode == 0:
			self.ask(self.openLibrary().getServerSectionPaths, self.onSectionPathsAsked)

		elif self.isPlex() and self.current.localAuth.value:
			self.ask(self.openLibrary().getPlexUserTokenForLocalServerAuthentication, self.onLocalTokenAsked)

	def onSectionPathsAsked(self, serverpaths, error):
		self.updateHelp()
		self.session.open(DPS_Mappings, self.currentId, serverpaths or [])

	def onLocalTokenAsked(self, token, error):
		self.updateHelp()

		if token:
			self.current.myplexLocalToken.value = token
			self.current.myplexLocalToken.save()
			self.session.open(MessageBox, _("The local token of %s is stored.") % self.current.myplexTokenUsername.value, MessageBox.TYPE_INFO)
		else:
			self.session.open(MessageBox, self.getSignInError(error), MessageBox.TYPE_INFO)

	def getSignInError(self, error):
		# what plex.tv said, or why it did not say anything
		response = self.plexInstance.getLastResponse() or self.plexInstance.lastError or error

		return (_("Error:") + "\n%s \n" + _("for the user:") + "\n%s") % (response, self.current.myplexTokenUsername.value)

	def keyBlue(self):
		if self.request is not None:
			printl("still asking, leaving ...", self, "D")
			return

		if not self.isPlex():  # all ways need the server
			library = self.openLibrary()
			self.ask(lambda: testPlexConnectivity(library.g_host, int(library.serverConfig_port)), lambda isOnline, error: self.onServerTested(library.g_currentServer, isOnline))
		else:
			self.askForWay()

	def onServerTested(self, address, isOnline):
		self.updateHelp()
		if isOnline:
			self.askForWay()
		else:
			self.session.open(MessageBox, _("No server answers at %s. Please check the address and the port in these settings.") % address, MessageBox.TYPE_ERROR)

	def askForWay(self):
		self.session.openWithCallback(self.onWayChosen, ChoiceBox, title=f"{_('Sign in')}\n{_('How do you want to sign in?')}", list=self.getWaysToSignIn())

	def hasPlexTvPassword(self):
		return bool(self.current.myplexUsername.value and self.current.myplexPassword.value)

	def askForPlexTvToken(self):
		self.ask(self.openLibrary().getNewMyPlexToken, self.onTokenAsked)

	def getWaysToSignIn(self):
		"""@return: list of (text, method), the best one first"""
		page = _("Enter name and password on the phone or PC")
		if self.isPlex():
			ways = [(_("With a code at plex.tv/link (recommended)"), lambda: self.session.openWithCallback(self.onSignedIn, DPS_SignIn)), (page, lambda: self.openPage(True))]
			if self.hasPlexTvPassword():
				ways.append((_("With the name and the password from these settings"), self.askForPlexTvToken))
		else:
			name, createPin = self.getSignInWithCode()
			isBest = createPin is QuickConnectPin  # the one of Emby needs an account of its own
			ways = [(_("%s (recommended)") % name if isBest else name, lambda: self.openSignIn(createPin)), (page, lambda: self.openPage(False))]
			if not isBest:
				ways.reverse()
		return ways

	def onWayChosen(self, choice=None):
		if choice:
			choice[1]()

	def openSignIn(self, createPin):
		library = self.openLibrary()
		self.session.openWithCallback(self.onQuickConnected, DPS_SignIn, lambda: createPin(library))

	def openPage(self, isPlexTv):
		from .DP_WebSignIn import PlexTvWebSignIn, WebSignIn  # most of the time nobody signs in
		library = self.openLibrary()
		if isPlexTv:
			self.session.openWithCallback(self.onSignedIn, DPS_SignIn, lambda: PlexTvWebSignIn(library, "plex.tv"))
		else:
			self.session.openWithCallback(self.onQuickConnected, DPS_SignIn, lambda: WebSignIn(library, self.current.name.value))

	def onSignedInAndSave(self, account=None):
		if self.storeAccount(account):
			self.keySave()  # once more, plex.tv names its servers now
		else:
			self.saveNow()  # the rest of the settings shall not be lost

	def onQuickConnected(self, account=None):
		if account:
			self.current.userPassword.value = ""  # an old one would be tried when the settings are saved
			self.createSetup()
			self.session.open(MessageBox, _("Signed in as %s.") % account["username"], MessageBox.TYPE_INFO, timeout=5)

	def onSignedIn(self, account=None):
		"""back from the screen with the code, without an account after EXIT"""
		if self.storeAccount(account):
			self.createSetup()
			self.session.open(MessageBox, _("Signed in to plex.tv as %s.") % account["username"], MessageBox.TYPE_INFO, timeout=5)

	def storeAccount(self, account):
		if account:
			self.openLibrary().storeAccount(account["token"], account["username"], account["id"])
			self.current.myplexUsername.value = account["username"]
			self.current.myplexUsername.save()
			self.firstToken = account["token"]
			if self.current.connectionType.value != "2":
				self.current.localAuth.value = True  # the server at home takes the account too
		return account is not None

	def onTokenAsked(self, token, error):
		if token:
			self.firstToken = token
			# once more for a server at home, which wants a token of its own
			onClosed = self.saveNow if self.current.connectionType.value == "2" else lambda *answer: self.keySave()
			self.session.openWithCallback(onClosed, MessageBox, _("Signed in to plex.tv as %s.") % self.current.myplexTokenUsername.value, MessageBox.TYPE_INFO)
		else:
			self.session.openWithCallback(self.saveNow, MessageBox, self.getSignInError(error), MessageBox.TYPE_INFO)

	def keyRed(self):
		if self.request is not None:
			printl("still asking, leaving ...", self, "D")
			return

		if self.useHomeUsers and self.newmode == 0 and self.usesPlexTv():
			self.session.open(DPS_Users, self.currentId, self.openLibrary())
