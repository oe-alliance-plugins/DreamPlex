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

from enigma import eTimer

from Components.ActionMap import HelpableActionMap
from Components.config import config
from Components.Sources.StaticText import StaticText
from Screens.MessageBox import MessageBox

from . import _
from .DP_KeyStrip import ShowsKeys
from .DP_Libraries import libraries
from .DP_MenuEntries import Plugin
from .DP_MenuStyle import menuStyle
from .DP_ScreenSaver import ScreenSaver
from .DP_ServerMenu import DPS_List, DPS_ServerMenu
from .DP_ServerStatus import serverStatus, ShowsServerStatus
from .DPH_Common import getIpText, getLiveTv, printl2 as printl, runInThread, saveLiveTv, testPlexConnectivity
from .DPH_MovingLabel import DPH_HorizontalMenu
from .DPH_ScreenHelper import DPH_LetterJump, DPH_Screen, DPH_ScreenHelper
from .DPH_Singleton import Singleton
from .DPH_WOL import wake_on_lan


class DPS_MainMenu(ShowsKeys, ShowsServerStatus, DPH_Screen, DPH_HorizontalMenu, DPH_ScreenHelper, DPH_LetterJump):

	WAKE_PACKETS = 3  # one can get lost

	g_horizontal_menu = False

	selectedEntry = None
	g_serverConfig = None
	wolTimer = None
	serverCheck = None

	nextExitIsQuit = True
	plexInstance = None
	selectionOverride = None
	isAutostart = False  # the server was opened by itself, and not with OK

	footerKeys = ("digits", "ok", "exit")

	def __init__(self, session, allowOverride=True):
		DPH_Screen.__init__(self, session)
		self.initKeys()
		DPH_ScreenHelper.__init__(self)
		DPH_LetterJump.__init__(self)

		self.allowOverride = allowOverride

		# the channel, not the one of its alternatives that is tuned: else it would be zapped again at the end
		saveLiveTv(self.session.nav.getCurrentlyPlayingServiceOrGroup())

		self.initScreen("main_menu")
		self.initMenu()
		menuStyle.apply(self, "DPS_MainMenu")

		if self.g_horizontal_menu:
			self.setHorMenuElements(depth=2)

		self["title"] = StaticText()

		self["menu"] = DPS_List()
		self["help"] = StaticText()  # what the selected entry is for

		self["actions"] = HelpableActionMap(self, "DP_MainMenuActions",
			{
				"ok": (self.okbuttonClick, _("Open the selected entry")),
				"left": (self.left, _("Previous page or entry")),
				"right": (self.right, _("Next page or entry")),
				"up": (self.up, None),
				"down": (self.down, None),
				"cancel": (self.cancel, _("Back")),
			}, -2)

		if config.plugins.dreamplex.stopLiveTvOnStartup.value:
			self.session.nav.stopService()

		self.screenSaver = ScreenSaver(self)
		self.initServerStatus()
		self["menu"].onSelectionChanged.append(self.updateHelp)
		self.onLayoutFinish.append(self.finishLayout)
		self.onShown.append(self.checkSelectionOverride)

	def finishLayout(self):
		self.setTitle(_("Main Menu"))

		if self.miniTv:
			self.initMiniTv()

		# get all our servers as list
		self.getServerList(self.allowOverride)

		# now that our mainMenuList is populated we set the list element
		self["menu"].setList(self.mainMenuList)

		self.refreshMenu()

	def okbuttonClick(self):
		# what is chosen now counts, and not the server that is still asked or waited for:
		# its menu or its message came up over whatever was open by then
		self.serverCheck = None
		if self.wolTimer is not None:
			self.wolTimer.stop()

		# this is used to step in directly into a server when there is only one entry in the serverlist
		self.isAutostart = self.selectionOverride is not None
		if self.isAutostart:
			selection = self.selectionOverride

			# because we change the screen we have to unset the information to be able to return to main menu
			self.selectionOverride = None
		else:
			selection = self["menu"].getCurrent()

		printl(f"selection = {selection}", self, "D")

		if selection is not None:

			self.selectedEntry = selection[1]
			printl(f"selected entry {self.selectedEntry}", self, "D")

			if type(self.selectedEntry) is int:
				printl("selected entry is int", self, "D")

				if self.selectedEntry == Plugin.MENU_SERVER:
					printl("found Plugin.MENU_SERVER", self, "D")

					self.g_serverConfig = selection[3]
					self.plexInstance = Singleton().getPlexInstance(libraries.create(self.g_serverConfig))

					# check if server is reachable
					self.checkServerState()

				elif self.selectedEntry == Plugin.MENU_SYSTEM:
					printl("found Plugin.MENU_SYSTEM", self, "D")
					self["menu"].setList(self.getSettingsMenu())
					self["menu"].setIndex(0)
					self.setTitle(_("System"))
					self.refreshMenu()

			elif type(self.selectedEntry) is str:
				printl("selected entry is string", self, "D")

				# imported when they are opened: most of the time only a server is
				if selection[1] == "DPS_Settings":
					from .DP_Settings import DPS_Settings
					self.session.openWithCallback(lambda answer=None: self.restart() if answer == DPS_Settings.RESTART else None, DPS_Settings)

				elif selection[1] == "DPS_Server":
					from .DP_Server import DPS_Server
					self.session.open(DPS_Server)

				elif selection[1] == "DPS_ServerConfig":
					from .DP_Server import DPS_ServerConfig
					DPS_ServerConfig.askForKind(self.session, self.onServerAdded)

				elif selection[1] == "DPS_SystemCheck":
					from .DP_SystemCheck import DPS_SystemCheck
					self.session.open(DPS_SystemCheck)

				elif selection[1] == "DPS_About":
					from .DP_About import DPS_About
					self.session.open(DPS_About)

				elif selection[1] == "LiveTv":
					self.exit()

				elif selection[1] == "DPS_Syncer":
					from .DP_Syncer import DPS_Syncer
					self.session.open(DPS_Syncer, "render")

				elif selection[1] == "CleanUp":
					from .DP_CleanUp import CleanUp
					CleanUp(self).start()

	def onServerAdded(self, *answer):
		self.getServerList(False)
		self["menu"].setList(self.mainMenuList)
		self["menu"].setIndex(0)
		self.refreshMenu()

	def up(self):
		if self.g_horizontal_menu:
			self.left()
		else:
			self["menu"].selectPrevious()

	def down(self):
		if self.g_horizontal_menu:
			self.right()
		else:
			self["menu"].selectNext()

	def right(self):
		try:
			if self.g_horizontal_menu:
				self.refreshOrientationHorMenu(+1)
			else:
				self["menu"].pageDown()
		except AttributeError:  # the list of an older image has no pages
			self["menu"].selectNext()

	def left(self):
		try:
			if self.g_horizontal_menu:
				self.refreshOrientationHorMenu(-1)
			else:
				self["menu"].pageUp()
		except AttributeError:
			self["menu"].selectPrevious()

	def exit(self):
		self.closePlugin()

	def restart(self):
		"""Closes the plugin and lets main() in plugin.py open it again."""
		self.session.nav.playService(getLiveTv())
		self.close(True)

	def cancel(self):
		if self.nextExitIsQuit:
			self.exit()

		else:
			self.setTitle(_("Main Menu"))

			printl(f"selectedEntry {self.selectedEntry}", self, "D")
			# back from the System menu: the list is rebuilt, but a server set
			# to open by itself does so when the plugin opens, not here - else
			# the next OK opened that server whatever the cursor was on
			self.getServerList(False)

			self["menu"].setList(self.mainMenuList)
			# else the list stays at the line of the System menu
			self["menu"].setIndex(next((x for x, entry in enumerate(self.mainMenuList) if entry[1] == Plugin.MENU_SYSTEM), 0))
			self.nextExitIsQuit = True
			self.refreshMenu()

	def onServerStatus(self):
		if self.nextExitIsQuit:  # else the System menu is open
			self.getServerList(False)
			self["menu"].updateList(self.mainMenuList)  # keeps the selected entry
			self.refreshMenu()

	def refreshMenu(self):
		if self.g_horizontal_menu:
			self.refreshOrientationHorMenu(0)
		self.updateHelp()  # a new list does not tell what is selected

	def updateHelp(self):
		entry = self["menu"].getCurrent()
		helpTexts = {
			"DPS_ServerConfig": _("Set up the first server: Plex, Jellyfin or Emby."),
			"LiveTv": _("Close DreamPlex and go back to the TV channel."),
			Plugin.MENU_SYSTEM: _("Servers, settings, backdrop videos, stored pictures and the system check."),
			"DPS_Server": _("Add, change or remove servers, sign in and assign network folders."),
			"DPS_Settings": _("Interface, playback, folders and everything else that counts for all servers."),
			"DPS_Syncer": _("Make short moving background videos from the stored backdrops. The media sync in the menu of a server loads the backdrops first."),
			"CleanUp": _("Delete the covers and backdrops stored on the receiver to free space. They are loaded again when they are needed."),
			"DPS_SystemCheck": _("Check whether the players, the programs, the folders and the servers are ready, and install what is missing."),
			"DPS_About": _("Version, authors and details about the receiver and the servers.")
		}
		if entry is None:
			text = ""
		elif entry[1] == Plugin.MENU_SERVER:
			texts = _("Open the libraries of this %s server.") % libraries.NAMES[entry[3].serverKind.value], serverStatus.getText(entry[3], True)
			text = "\n".join(x for x in texts if x)
		else:
			text = helpTexts.get(entry[1], "")
		self["help"].setText(text)

	def getSettingsMenu(self):
		self.nextExitIsQuit = False
		return [
			(_("Server"), "DPS_Server", "settingsEntry"),
			(_("Settings"), "DPS_Settings", "settingsEntry"),
			(_("Backdrops"), "DPS_Syncer", "settingsEntry"),
			(_("Delete stored pictures"), "CleanUp", "settingsEntry"),
			(_("System check"), "DPS_SystemCheck", "settingsEntry"),
			(_("About"), "DPS_About", "aboutEntry")
		]

	def checkSelectionOverride(self):
		printl(f"self.selectionOverride: {self.selectionOverride}", self, "D")

		if self.selectionOverride is not None:
			self.okbuttonClick()

	def getServerList(self, allowOverride=True):
		self.mainMenuList = []
		active = [x for x in config.plugins.dreamplex.Entries if x.state.value]
		isMixed = len({x.serverKind.value for x in active}) > 1  # else it is known which one it is
		for serverConfig in active:
			kind, name = libraries.NAMES[serverConfig.serverKind.value], serverConfig.name.value
			# the skins choose the picture by this, "serverEntry" is the one of Plex
			picture = {"plex": "serverEntry"}.get(serverConfig.serverKind.value, f"{serverConfig.serverKind.value}Entry")
			text = f"{name} ({kind})" if isMixed and kind.lower() not in name.lower() else name
			entry = (serverStatus.getName(serverConfig, text), Plugin.MENU_SERVER, picture, serverConfig)
			self.mainMenuList.append(entry)
			if serverConfig.autostart.value and allowOverride:
				self.selectionOverride = entry

		if not config.plugins.dreamplex.Entries:
			self.mainMenuList.append((_("Add server"), "DPS_ServerConfig", "serverEntry"))
		self.mainMenuList.append((_("Live TV"), "LiveTv", "LiveTv"))
		self.mainMenuList.append((_("System"), Plugin.MENU_SYSTEM, "systemEntry"))

	def checkServerState(self):
		self.g_wolon = self.g_serverConfig.wol.value
		self.g_wakeserver = str(self.g_serverConfig.wol_mac.value)
		self.g_woldelay = int(self.g_serverConfig.wol_delay.value)
		connectionType = str(self.g_serverConfig.connectionType.value)
		if connectionType == "2":
			self.onServerChecked(connectionType, True)
		else:
			address = self.plexInstance.g_host, int(self.plexInstance.serverConfig_port)

			# a server that is off takes seconds to say nothing
			self.serverCheck = check = object()
			runInThread(lambda: testPlexConnectivity(*address), lambda isOnline, error: check is self.serverCheck and self.onServerChecked(connectionType, isOnline), screen=self)

	def onServerChecked(self, connectionType, isOnline):
		self.serverCheck = None

		printl(f"the server answers: {isOnline}", self, "I")
		if isOnline:
			closesPlugin = self.isAutostart and self.g_serverConfig.exitClosesPlugin.value
			self.session.openWithCallback(self.onServerClosed, DPS_ServerMenu, self.g_serverConfig, closesPlugin)
		elif self.g_wolon and connectionType == "0":
			self.showWakeMessage()
		else:
			self.showOfflineMessage()

	def onServerClosed(self, isPluginClosed=False):
		if isPluginClosed:
			self.exit()

	def startServerMenu(self, answer):
		printl(f"answer: {answer}", self, "D")

		if answer:
			self.checkServerState()

	def showWakeMessage(self):
		message = _("The server seems to be offline. Start it with Wake on LAN?\n\nPlease note:\nIf you press yes it will wait %s seconds for the server to start up, according to your settings.") % self.g_woldelay

		self.session.openWithCallback(self.executeWakeOnLan, MessageBox, message, MessageBox.TYPE_YESNO)

	def showOfflineMessage(self):
		self.session.openWithCallback(self.startServerMenu, MessageBox, _("The server seems to be offline. Please check its settings and the connection!\n\nTry again?"), MessageBox.TYPE_YESNO)

	def executeWakeOnLan(self, confirm):
		if confirm:
			broadcastIp = getIpText([*self.g_serverConfig.ip.value[:3], 255])
			printl(f"waking {self.g_wakeserver} over {broadcastIp}", self, "D")
			try:
				for x in range(self.WAKE_PACKETS):
					wake_on_lan(self.g_wakeserver, broadcastIp)
				self.sleepNow()
			except ValueError:
				self.session.open(MessageBox, _("Wake on LAN needs the MAC address of the server, this is none: %s") % (self.g_wakeserver or "-"), MessageBox.TYPE_ERROR)
			except OSError as error:
				self.session.open(MessageBox, str(error), MessageBox.TYPE_ERROR)
		else:
			self.refreshMenu()

	def sleepNow(self):
		"""Waits for the server to come up."""

		delay = int(self.g_woldelay)
		printl(f"waiting {delay} s for the server, without blocking", self, "I")

		# never replace a live timer: that drops the last reference to one
		# whose callback may be on the stack
		if self.wolTimer is None:
			self.wolTimer = eTimer()
			self.wolTimer.callback.append(self.wolDelayElapsed)

		self.wolTimer.start(delay * 1000, True)  # single shot

	def wolDelayElapsed(self):
		if self.wolTimer is not None:
			self.wolTimer.stop()

		self.checkServerState()
