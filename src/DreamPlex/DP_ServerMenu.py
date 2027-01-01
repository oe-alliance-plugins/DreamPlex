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
from os.path import join
from urllib.parse import quote

from Components.ActionMap import HelpableActionMap
from Components.config import config
from Components.Input import Input
from Components.Label import Label
from Components.Pixmap import MultiPixmap, Pixmap
from Components.Sources.List import List
from Components.Sources.StaticText import StaticText
from Screens.ChoiceBox import ChoiceBox
from Screens.InputBox import InputBox
from Screens.MessageBox import MessageBox
from Screens.VirtualKeyBoard import VirtualKeyBoard

from . import _
from .DP_Hero import HeroBanner
from .DP_KeyStrip import ShowsKeys
from .DP_LibraryOrder import DPS_LibraryOrder, libraryOrder
from .DP_Memory import libraryMemory
from .DP_MenuEntries import Plugin
from .DP_MenuStyle import menuStyle
from .DP_NewTitles import newTitles
from .DP_ViewFactory import getGuiElements
from .DPH_Common import getLiveTv, getXmlContent, isAtHome, printl2 as printl, revokeCacheFiles, runInThread
from .DPH_MovingLabel import DPH_HorizontalMenu
from .DPH_ScreenHelper import DPH_LetterJump, DPH_PlexScreen, DPH_Screen, DPH_ScreenHelper, ShowsServerName
from .DPH_Singleton import Singleton


class DPS_List(List):
	"""with the steps of the horizontal menu"""

	def selectPrevious(self):
		if self.count():
			self.setIndex((self.getIndex() - 1) % self.count())

	def selectNext(self):
		if self.count():
			self.setIndex((self.getIndex() + 1) % self.count())


class DPS_ServerMenu(ShowsServerName, ShowsKeys, DPH_Screen, DPH_HorizontalMenu, DPH_ScreenHelper, DPH_LetterJump, DPH_PlexScreen):
	userWasAsked = False
	userIsRequired = False  # the server closes without a choice

	g_horizontal_menu = False

	selectedEntry = None
	g_serverConfig = None

	# rows, also before the first answer and when none comes: the keys work on it
	g_serverDataMenu = []
	closesPlugin = False
	plexInstance = None
	menuStep = 0  # how many steps we made, to restore the navigation data
	isHomeUser = False
	hero = None

	# the switch of user that is under way. The image empties a screen when it
	# closes it, so an answer that comes after that finds this None
	userSwitch = None

	# the list on its way after an OK, until it is shown or EXIT drops it. The
	# same here: an answer for a screen already closed finds this None
	pendingLoad = None

	def __init__(self, session, g_serverConfig, closesPlugin=False):
		"""@param closesPlugin: EXIT does not go to the main menu, which is an entry here then. Closes with True for it"""
		DPH_Screen.__init__(self, session)
		self.initKeys()
		DPH_ScreenHelper.__init__(self)
		DPH_LetterJump.__init__(self)

		self.filterKeys = {}  # menuStep: the library whose menu is shown there, see LibraryMemory
		self.currentMenuDataDict = {}  # menuStep: the list of it
		self.libraryRows = {}  # menuStep: the list as the server sent it, with what is hidden
		self.currentIndexDict = {}  # menuStep: the row OK was pressed on

		self.g_serverConfig = g_serverConfig
		self.closesPlugin = closesPlugin
		self.plexInstance = Singleton().getPlexInstance()
		self.guiElements = getGuiElements()

		self.initScreen("server_menu")
		self.initMenu()
		menuStyle.apply(self, "DPS_ServerMenu", hasUser=True)

		if self.g_horizontal_menu:
			self.setHorMenuElements(depth=2)

		self["title"] = StaticText()

		self["menu"] = DPS_List()

		self["actions"] = HelpableActionMap(self, "DP_MainMenuActions",
			{
				"ok": (self.okbuttonClick, _("Open the selected entry")),
				"left": (self.left, _("Previous page or entry")),
				"right": (self.right, _("Next page or entry")),
				"up": (self.up, None),
				"down": (self.down, None),
				"cancel": (self.cancel, _("Back")),
				"red": (self.onKeyRed, _("Media sync")),
				"green": (self.onKeyGreen, _("Switch User")),
				"blue": (self.onKeyBlue, _("Open the title in the banner")),
				"menu": (self.onKeyMenu, _("Arrange the libraries")),
			}, -2)
		self.hero = HeroBanner(self)

		self["btn_red"] = Pixmap()
		self["btn_redText"] = Label(_("Media sync"))
		self["btn_green"] = Pixmap()
		self["btn_green"].hide()
		self["btn_greenText"] = Label()

		# rotating busy spinner, shown while sections/filters load in the
		# background (see startBusy/stopBusy in DPH_ScreenHelper)
		self["busy"] = MultiPixmap()
		self["busy"].hide()

		self["text_HomeUserLabel"] = Label()
		self["text_HomeUser"] = Label()

		# stop the busy spinner timer if the screen is closed mid-load
		self.onClose.append(self.stopBusy)

		self.onLayoutFinish.append(self.finishLayout)
		self.onLayoutFinish.append(self.getInitialData)

	def finishLayout(self):
		self.setTitle(_("Server Menu"))

		# first we set the pics for buttons
		self.setColorFunctionIcons()

		if self.miniTv:
			self.initMiniTv()

		if self.g_serverConfig.myplexHomeUsers.value:
			self["btn_green"].show()
			self["btn_greenText"].setText(_("Switch User"))
			self["text_HomeUserLabel"].setText(_("Current User:"))
			currentHomeUser = self.g_serverConfig.myplexCurrentHomeUser.value
			if currentHomeUser != "":
				self["text_HomeUser"].setText(self.g_serverConfig.myplexCurrentHomeUser.value)
				accessToken = self.g_serverConfig.myplexCurrentHomeUserAccessToken.value
				if self.plexInstance.serverConfig_connectionType == "2":  # plex.tv tells which libraries are for this user
					self.plexInstance.serverConfig_myplexToken = accessToken
				self.plexInstance.setAccessTokenHeader(str(self.plexInstance.g_currentServer), accessToken)
			else:
				self["text_HomeUser"].setText(self.g_serverConfig.myplexTokenUsername.value)

	def getInitialData(self):
		self.getServerData(initialLoad=True)

	def finishInitialData(self):
		if self.g_horizontal_menu:
			# init horizontal menu
			self.refreshOrientationHorMenu(0)

		if self.g_serverConfig.myplexHomeUsers.value and self.g_serverConfig.askForUser.value and not self.userWasAsked:
			self.userWasAsked = True
			self.userIsRequired = True  # nobody gets in as the last user by pressing EXIT
			self.displayOptionsMenu()

	def onKeyRed(self):
		from .DP_Syncer import DPS_Syncer  # only for those who sync
		self.session.open(DPS_Syncer, "sync", self.g_serverConfig,)

	def onKeyGreen(self):
		if self.g_serverConfig.myplexHomeUsers.value:  # else there is no such button
			self.displayOptionsMenu()

	def onKeyBlue(self):
		self.hero.open()

	def canArrange(self):
		return libraryOrder.isWanted() and any(libraryOrder.isLibrary(x) for x in self.libraryRows.get(self.menuStep, ()))

	def getFooterKeys(self):
		return ("digits", "ok", "menu", "exit") if self.canArrange() else ("digits", "ok", "exit")

	def onKeyMenu(self):
		if self.pendingLoad is None and self.canArrange():
			self.session.openWithCallback(self.onArranged, DPS_LibraryOrder, self.g_serverConfig, self.libraryRows[self.menuStep])

	def onArranged(self, isSaved=False):
		if isSaved:
			self.showLibraries(self.libraryRows[self.menuStep])

	def showLibraries(self, rows):
		self.libraryRows[self.menuStep] = rows
		# lets save the menu to call it when cancel is pressed
		self.g_serverDataMenu = libraryOrder.arrange(self.g_serverConfig, rows)
		newTitles.start(self.plexInstance, self.g_serverDataMenu)
		if self.closesPlugin and self.menuStep == 0:  # else nobody would get to the settings any more
			self.g_serverDataMenu = [*self.g_serverDataMenu, (_("Main Menu"), Plugin.MENU_MAIN, "systemEntry")]
		self["menu"].setList(self.g_serverDataMenu)
		if self.hero is not None:
			self.hero.load(self.plexInstance, rows, libraryOrder.getHiddenNames(self.g_serverConfig))
		self["menu"].setIndex(0)
		self.refreshMenu()

	def displayOptionsMenu(self):
		functionList = []

		# add plex.tv User as first one
		functionList.append((self.g_serverConfig.myplexTokenUsername.value, self.g_serverConfig.myplexPin.value, self.g_serverConfig.myplexToken.value, False, self.g_serverConfig.myplexId.value))

		# now add all home users
		homeUsers = getXmlContent(join(config.plugins.dreamplex.configfolderpath.value, "homeUsers"))

		for server in homeUsers.findall("server") if homeUsers is not None else ():
			for user in server.findall("user") if server.get("id") == str(self.g_serverConfig.id.value) else ():
				self.lastUserId = user.attrib.get("id")
				self.currentHomeUsername = user.attrib.get("username")
				self.currentPin = user.attrib.get("pin")
				self.currentHomeUserToken = user.attrib.get("token")

				functionList.append((self.currentHomeUsername, self.currentPin, self.currentHomeUserToken, True, self.lastUserId))

		self.session.openWithCallback(self.displayOptionsMenuCallback, ChoiceBox, title=_("Home Users"), list=functionList)

	def leaveWithoutUser(self):
		if self.userIsRequired:
			self.exit()

	def displayOptionsMenuCallback(self, choice):
		if choice is None or choice[1] is None:
			printl("choice: None - we pressed exit", self, "D")
			self.leaveWithoutUser()
			return

		printl(f"choice: {choice[0]}", self, "D")  # the rest is the pin and the token
		self.isHomeUser = choice[3]
		self.currentHomeUserId = choice[4]
		self.currentHomeUserPin = choice[1]

		if self.isHomeUser:
			if choice[1] != "":
				# compare against the pin of the CHOSEN user, not the last listed one
				self.currentPin = choice[1]
				self.session.openWithCallback(self.askForPin, InputBox, title=_("Please enter the pincode!"), type=Input.PIN)
			else:
				self.switchUser()
		else:
			if self.g_serverConfig.myplexPinProtect.value:
				self.session.openWithCallback(self.askForPin, InputBox, title=_("Please enter the pincode!"), type=Input.PIN)
				self.currentPin = self.g_serverConfig.myplexPin.value
			else:
				self.switchUser()

	def switchUser(self):
		plexInstance = self.plexInstance
		userId, pin = self.currentHomeUserId, self.currentHomeUserPin
		self.userSwitch = request = object()

		# two requests to plex.tv, which may be out of reach: off the main loop
		def work():
			xmlResponse = plexInstance.switchHomeUser(userId, pin)
			if xmlResponse is False:
				return None, plexInstance.getLastErrorMessage()

			entryData = dict(xmlResponse.items())
			myId = entryData["id"]
			token = entryData["authenticationToken"]
			title = entryData["title"]

			# asked as the new user. The library itself goes on as the old one
			# until everything is here. With plex.tv each of its servers has
			# a token of its own, they come with the libraries
			if plexInstance.serverConfig_connectionType == "2":
				accessToken = token
			else:
				accessToken = plexInstance.getPlexUserTokenForLocalServerAuthentication(token)
			if not accessToken:
				return None, None

			return (myId, title, token, accessToken), None

		def onDone(result, error):
			self.onUserSwitched(request, result, error)

		self.startBusy()
		runInThread(work, onDone, screen=self)

	def onUserSwitched(self, request, result, error):
		if request is not self.userSwitch:
			printl("screen closed or another user picked, leaving ...", self, "D")
			return

		self.userSwitch = None
		self.stopBusy()

		if error is not None:
			# one of these: an answer of plex.tv without a user in it
			printl(f"error while switching user: {repr(error)}", self, "E")

		user, message = result or (None, None)

		if user is None:
			self.session.openWithCallback(lambda *x: self.leaveWithoutUser(), MessageBox, message or _("No accessToken! Check plex.tv connection and plexPass status."), MessageBox.TYPE_INFO)
		else:
			myId, title, token, accessToken = user

			self.plexInstance.serverConfig_myplexToken = token
			self.g_serverConfig.myplexCurrentHomeUser.value = title
			self.g_serverConfig.myplexCurrentHomeUserAccessToken.value = accessToken
			self.g_serverConfig.myplexCurrentHomeUserId.value = myId
			self.g_serverConfig.save()

			self.plexInstance.setAccessTokenHeader(str(self.plexInstance.g_currentServer), accessToken)

			self["text_HomeUser"].setText(title)
			self.userIsRequired = False

			# another user, other libraries, and the saved lists hold what the last one has seen
			revokeCacheFiles()
			self.plexInstance.g_sectionCache = {}
			# also from a library: EXIT went back to the list of the last user
			self.menuStep = 0
			self.getServerData(initialLoad=True)

	def askForPin(self, enteredPin):
		if enteredPin is None:
			self.leaveWithoutUser()
		else:
			try:
				isCorrect = int(enteredPin) == int(self.currentPin)
			except ValueError:  # OK with nothing typed, or with letters
				isCorrect = False

			if isCorrect:
				self.switchUser()
			else:
				self.session.openWithCallback(lambda *x: self.leaveWithoutUser(), MessageBox, _("The pin was wrong! Aborting user switch."), MessageBox.TYPE_INFO)

	def okbuttonClick(self):
		if self.hero is not None and self.hero.selected:
			self.hero.open()
			return

		if self.pendingLoad is not None:
			# the answer to the last OK is still on its way: a second request
			# would count one more level, and one more EXIT to leave
			printl("still loading, OK ignored", self, "D")
			return

		if (self["menu"].getCurrent() or (None, None))[1] == Plugin.MENU_MAIN:
			self.exit()
			return

		self.currentMenuDataDict[self.menuStep] = self.g_serverDataMenu

		# EXIT brings the whole list back, also when only the entries of a letter are shown now
		selection = self["menu"].getCurrent()
		self.currentIndexDict[self.menuStep] = next((index for index, x in enumerate(self.g_serverDataMenu) if x is selection), 0)

		self.menuStep += 1
		printl(f"menuStep: {self.menuStep}", self, "D")

		printl(f"selection = {selection}", self, "D")

		if selection is not None and selection:

			self.selectedEntry = selection[1]
			printl(f"selected entry {self.selectedEntry}", self, "D")

			if type(self.selectedEntry) is int:
				printl("selected entry is int", self, "D")

				sections = {Plugin.MENU_MOVIES: "movies", Plugin.MENU_TVSHOWS: "tvshow", Plugin.MENU_MUSIC: "music", Plugin.MENU_PICTURES: "pictures"}
				if self.selectedEntry in sections:
					self.getServerData(sections[self.selectedEntry])

				elif self.selectedEntry == Plugin.MENU_FILTER:
					printl("found Plugin.MENU_FILTER", self, "D")
					self.getFilterData(selection[3])

				elif self.selectedEntry == Plugin.MENU_SERVERFILTER:
					self.getServerData(filterBy=selection[3]['myCurrentFilterData'], serverFilterActive=selection[3]['serverName'])

			else:
				printl("selected entry is executable", self, "D")
				entryData = selection[3]
				printl(f"entryData: {entryData}", self, "D")

				hasPromptTag = entryData.get('hasPromptTag', False)
				printl(f"hasPromptTag: {hasPromptTag}", self, "D")
				self.menuStep -= 1  # a list or the search box, and back from it to this menu
				libraryMemory.set("filter", str(selection[0]), self.filterKeys.get(self.menuStep, ""))
				if hasPromptTag:
					self.session.openWithCallback(lambda text=None: self.addSearchString(entryData, text), VirtualKeyBoard, title=_("Please enter your search string: "), text="")
				else:
					self.executeSelectedEntry(entryData)

			self.refreshMenu()
		else:
			printl("no data, leaving ...", self, "D")
			self.cancel()

	def addSearchString(self, entryData, searchString=None):
		printl(f"entryData: {entryData}", self, "D")

		# nothing on EXIT
		searchString = (searchString or "").strip()

		if not searchString:
			printl("nothing to search for, staying in the menu", self, "D")
			return

		if entryData.get("special"):
			self.openSpecial(entryData, searchString)
			return

		# a copy: the row of the menu is there for the next search
		searchEntry = dict(entryData)
		# an address with a blank or an accent in it is not even sent
		searchEntry["contentUrl"] = self.plexInstance.addSearch(searchEntry["contentUrl"], quote(searchString, safe=""))
		printl(f"searchUrl: {searchEntry['contentUrl']}", self, "D")

		self.executeSelectedEntry(searchEntry)

	def openSpecial(self, entryData, text=""):
		"""Titles of all libraries of the server, and the TV channels of Plex."""
		if entryData["special"] == "channels":
			from .DP_PlexChannels import DPS_PlexChannels
			self.session.open(DPS_PlexChannels, self.plexInstance)
			return
		from .DP_Wall import DPS_PosterWall
		extras = self.plexInstance.createExtras()
		if entryData["special"] == "search":
			title, load = f"{_('Search everywhere')}: {text}", lambda: extras.search(entryData["address"], text)
		else:
			title, load = extras.getListTexts()[0], lambda: extras.getWatchlist(entryData["address"])
		self.session.open(DPS_PosterWall, "mixed", load, title, False)

	# this function starts DP_Lib...
	def executeSelectedEntry(self, entryData):
		if entryData.get("special"):
			self.openSpecial(entryData)
		elif self.selectedEntry.start is not None:
			printl("we are startable ...", self, "D")
			self.session.openWithCallback(self.myCallback, self.selectedEntry.start, entryData)

		if config.plugins.dreamplex.showFilter.value:
			self.selectedEntry = Plugin.MENU_FILTER  # we overwrite this now to handle correct menu jumps with exit/cancel button

	def myCallback(self):
		if not config.plugins.dreamplex.stopLiveTvOnStartup.value:
			self.session.nav.playService(getLiveTv(), forceRestart=True)

	def up(self):
		if self.hero is not None and self.hero.select(False):
			pass  # back in the list, on its last row
		elif self.g_horizontal_menu:
			self.left()
		else:
			self["menu"].selectPrevious()

	def down(self):
		if self.g_horizontal_menu:
			self.right()
		elif self.hero is not None and self.hero.selected:
			self.hero.select(False)
			self["menu"].top()
		elif self.hero is not None and self["menu"].getIndex() >= self["menu"].count() - 1 and self.hero.select(True):
			pass  # below the last row is the banner
		else:
			self["menu"].selectNext()

	def right(self):
		try:
			if self.hero is not None and self.hero.move(1):
				pass
			elif self.g_horizontal_menu:
				self.refreshOrientationHorMenu(+1)
			else:
				self["menu"].pageDown()
		except AttributeError:  # the list of an older image has no pages
			self["menu"].selectNext()

	def left(self):
		try:
			if self.hero is not None and self.hero.move(-1):
				pass
			elif self.g_horizontal_menu:
				self.refreshOrientationHorMenu(-1)
			else:
				self["menu"].pageUp()
		except AttributeError:
			self["menu"].selectPrevious()

	def exit(self, isPluginClosed=False):
		self.close(isPluginClosed)

	def cancel(self):
		if self.hero is not None and self.hero.select(False):
			return

		if self.pendingLoad is not None:
			# EXIT before the answer came: the screen still shows the list the
			# request started from, and goes back from it as if OK had not been
			# pressed. The answer is dropped when it comes: shown, it would
			# change the list under a level count that no longer matches it
			self.pendingLoad = None
			self.stopBusy()
			self.setTitle(self.getMenuTitle(self.g_serverDataMenu or []))

		self.menuStep -= 1
		printl(f"menuStep: {self.menuStep}", self, "D")

		if self.menuStep >= 0:
			self.g_serverDataMenu = self.currentMenuDataDict[self.menuStep]
			self["menu"].setList(self.g_serverDataMenu)
			self["menu"].setIndex(self.currentIndexDict[self.menuStep])
			self.setTitle(self.getMenuTitle(self.g_serverDataMenu))
			self.refreshMenu()
		else:  # without a list there is no entry for the main menu either
			self.exit(self.closesPlugin and bool(self.g_serverDataMenu))

	def refreshMenu(self):
		self.showKeys()
		if self.g_horizontal_menu:
			self.refreshOrientationHorMenu(0)

	def getServerData(self, filterBy=None, serverFilterActive=False, initialLoad=False):
		# the request can take seconds (or hang on an unreachable plex.tv):
		# do it off the main loop so the GUI stays alive
		def work():
			if config.plugins.dreamplex.summerizeSections.value and filterBy is None:
				# no request in this one, and the Home users want the account
				self.plexInstance.signIn()
				return self.plexInstance.getSectionTypes()
			return self.plexInstance.getAllSections(myFilter=filterBy, serverFilterActive=serverFilterActive)

		self.filterKeys.pop(self.menuStep, None)
		load = self.pendingLoad = object()

		def onDone(serverData, error):
			if self.pendingLoad is not load:
				printl("EXIT dropped this request, its answer is ignored", self, "D")
				return
			self.pendingLoad = None
			self.onServerDataReady(serverData, error, initialLoad)

		self.startBusy()
		self.setTitle(_("Loading..."))  # no skin has the busy widget here
		runInThread(work, onDone, screen=self)

	def onServerDataReady(self, serverData, error, initialLoad=False):
		if self.plexInstance is None:  # the image empties a screen when it closes it
			printl("screen closed meanwhile, leaving ...", self, "D")
			return

		self.stopBusy()

		if self.g_serverConfig.myplexHomeUsers.value and self.g_serverConfig.myplexCurrentHomeUser.value == "":
			# known since the first sign-in, which can have been this one
			self["text_HomeUser"].setText(self.g_serverConfig.myplexTokenUsername.value)

		if error is not None:
			printl(f"error while loading server data: {error}", self, "E")

		if not serverData:
			self.showNoDataMessage()
			if self.menuStep > 0:
				# the list on the screen is still the one OK was pressed on
				self.menuStep -= 1
		else:
			self.showLibraries(serverData)
		self.setTitle(self.getMenuTitle(serverData or self.g_serverDataMenu or []))

		if initialLoad:
			self.finishInitialData()

	def getMenuTitle(self, entries):
		"""Where we are in the menu, or with one server how it is reached, if all entries are of the same kind."""
		title = _("Server Menu")
		if self.getServerTitle(title) != title:
			step = self.menuStep - 1
			rows = self.currentMenuDataDict.get(step) or []
			row = self.currentIndexDict.get(step, 0)
			return str(rows[row][0]) if row < len(rows) else title
		addresses = {str(x[3]["contentUrl"]) for x in entries if len(x) > 3 and isinstance(x[3], dict) and x[3].get("contentUrl")}
		places = {isAtHome(x) for x in addresses}
		if places == {True}:
			title = _("Server Menu (local network)")
		elif places == {False}:
			title = _("Server Menu (internet)")
		return title

	def getFilterData(self, entryData):
		self.libraryRows.pop(self.menuStep, None)
		load = self.pendingLoad = object()

		def onDone(menuData, error):
			if self.pendingLoad is not load:
				printl("EXIT dropped this request, its answer is ignored", self, "D")
				return
			self.pendingLoad = None
			self.onFilterDataReady(menuData, error)

		self.startBusy()
		self.setTitle(_("Loading..."))  # no skin has the busy widget here
		# "More filters..." has the address of its library
		self.filterKeys[self.menuStep] = "" if entryData.get("localMenu") else libraryMemory.getKey(entryData.get("contentUrl"))
		runInThread(lambda: self.plexInstance.getSectionFilter(entryData), onDone, screen=self)

	def onFilterDataReady(self, menuData, error):
		self.stopBusy()

		if error is not None:
			printl(f"error while loading filter data: {error}", self, "E")

		if not menuData:
			self.showNoDataMessage()
			self.menuStep -= 1
			printl(f"menuStep: {self.menuStep}", self, "D")

		else:
			self["menu"].setList(menuData)
			names = [str(x[0]) for x in menuData]
			lastUsed = libraryMemory.get("filter", self.filterKeys.get(self.menuStep, ""))
			self["menu"].setIndex(names.index(lastUsed) if lastUsed in names else 0)
			self.g_serverDataMenu = menuData  # lets save the menu to call it when cancel is pressed
			self.refreshMenu()
		self.setTitle(self.getMenuTitle(self.g_serverDataMenu or []))  # after the step back from an empty one

	def showNoDataMessage(self):
		self.session.open(MessageBox, f"\n{self.plexInstance.getLastErrorMessage()}", MessageBox.TYPE_INFO)
