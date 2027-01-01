"""
DreamPlex Plugin by DonDavici, 2012
and jbleyel 2021

Original -> https://github.com/oe-alliance/DreamPlex
Fork -> https://github.com/oe-alliance/DreamPlex

special thx to hippojay for his great work in plexbmc
which was the the base for this lib :-)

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
from base64 import b64encode
from http.client import HTTPSConnection
from os import listdir, remove
from os.path import join
from pickle import dump, load
from socket import gethostbyname
from sys import version_info
from threading import Lock
from time import monotonic
from urllib.parse import quote, quote_plus, urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as etree

from Components.config import config

from . import _
from .DP_MediaLibrary import MediaLibrary
from .DP_MenuEntries import getPlugin, Plugin
from .DP_PlexExtras import PlexExtras
from .DP_PlexRequests import PlexRequests
from .DPH_Common import callOnMainLoop, getMilliseconds, getPlexHeader, getSslContext, printl2 as printl, revokeCacheFiles
from .DPH_Relay import relays

PLEXTV_SERVER = "plex.tv"
SOUND_ONLY_PROFILE = "add-transcode-target(type=videoProfile&context=streaming&protocol=hls&container=mpegts&videoCodec=h264,hevc,mpeg2video&audioCodec=ac3,eac3,aac&replace=true)"
ERROR_LENGTH = 200  # of an answer that is shown in a message, it can be a whole web page


def videoRangeOfPart(part):
	"""HDR kind of one version, read from its video stream: "DV", "HDR10",
	"HLG", or "" for SDR.

	Plex puts no range on <Media>: it tells by the video stream's transfer
	characteristic (colorTrc) and its Dolby Vision flag (DOVIPresent).
	"""
	streams = part.iter('Stream')
	for stream in streams:
		if stream.get('streamType') != "1":
			continue
		if stream.get('DOVIPresent') in ("1", "true"):
			return "DV"
		transfer = (stream.get('colorTrc') or "").lower()
		if transfer == "smpte2084":
			return "HDR10"
		if transfer == "arib-std-b67":
			return "HLG"
		return ""
	return ""


class PlexLibrary(PlexRequests, MediaLibrary):
	"""The requests to a server and to plex.tv, and what their answers mean."""

	# one X-Plex-Session-Identifier per playback: this is what lets the
	# server tie the stream and the timeline reports together and show the
	# box in its "now playing" dashboard. Without it the reports still move
	# the resume point, but no session ever appears.
	g_playSessionID = None

	g_myplex_username = ""
	g_myplex_password = ""
	g_capability = ""
	g_myplex_accessTokenDict = {}  # address of a server: see setAccessTokenHeader()
	currentUuid = None
	# there is a plex.tv account and no token yet, see signIn()
	needsSignIn = False
	# the requests to the server go with the token of the account
	headerIsOfAccount = False

	def __init__(self, serverConfig=None, resolvedMyPlexAddress=None, machineIdentifier=None):
		"""
		@param resolvedMyPlexAddress: where an app says that the server is, with the
		@param machineIdentifier: of that server
		"""
		self.signInLock = Lock()
		printl(f"running on {version_info}", self, "I")

		# per-address cache of section uuid -> numeric section id
		self.g_sectionKeyMaps = {}

		# from the same answer: section uuid -> what its server stamps it with
		self.g_sectionStamps = {}

		# stays empty while "Use Cache for Sections" is off
		self.g_sectionCache = {}

		self.machineIdentifier = machineIdentifier
		super().__init__(serverConfig)

		self.serverConfig_quality = str(self.g_serverConfig.quality.value)
		self.serverConfig_myplexToken = str(self.g_serverConfig.myplexToken.value)
		self.serverConfig_myplexLocalToken = str(self.g_serverConfig.myplexLocalToken.value)
		self.serverConfig_localAuth = self.g_serverConfig.localAuth.value
		self.serverConfig_accessToken = str(self.g_serverConfig.accessToken.value).strip()

		if self.serverConfig_connectionType == "2" or self.serverConfig_localAuth:
			self.setMyPlexData()

		self.setServer(resolvedMyPlexAddress)

# LIBRARY ACCESS
	def isAddressKnown(self):
		"""Before the libraries are read. With plex.tv they say where they are."""
		return self.serverConfig_connectionType != "2" and bool(self.g_currentServer)

	def getMenuOfServer(self, address):
		"""What is not about one library: DP_ServerMenu opens it itself."""
		menu = [(_("Search everywhere"), getPlugin("mixed", Plugin.MENU_MIXED), "mixedEntry", {"address": address, "special": "search", "hasPromptTag": True})]
		if self.createExtras().getAccountToken():
			menu.append((_("Watchlist"), getPlugin("mixed", Plugin.MENU_MIXED), "mixedEntry", {"address": address, "special": "watchlist"}))
		return menu + self.getMenuOfAccount()

	def getMenuOfAccount(self):
		"""@return: what Plex gives to everybody with an account, also without a server"""
		if not self.createExtras().getAccountToken():
			return []
		return [(_("Plex channels"), getPlugin("mixed", Plugin.MENU_MIXED), "mixedEntry", {"special": "channels"})]

	def createExtras(self):
		return PlexExtras(self)

	def getServerSectionPaths(self):
		sectionpaths = []

		if self.serverConfig_connectionType == "2":
			return []

		# sections tree, this kind of connection always gives one
		for location in self.getAllSectionsXmlTree().iterfind("Directory/Location"):
			path = location.get("path")
			if path:
				path = path.rstrip("/\\") + self.getPathSeparator(path)
				if path not in sectionpaths:
					sectionpaths.append(path)

		printl(f"getServerSectionPaths_All: {sectionpaths}", self, "D")

		return self.joinPaths(sectionpaths)

	def getAllSections(self, myFilter=None, serverFilterActive=False):
		"""
		@param myFilter: "movies", "tvshow", "music" or "pictures" for the libraries of one kind
		@param serverFilterActive: name of the server whose libraries are wanted
		"""
		usesPlexTv = self.serverConfig_connectionType == "2"
		useCache = config.plugins.dreamplex.useCache.value
		summerizeServers = config.plugins.dreamplex.summerizeServers.value

		self.sectionCacheLoaded = False
		self.changedSections = []
		if useCache:
			self.loadSectionCache()

			# with plex.tv the stamps of a section are those of its server, and
			# they come in a list that is kept: it is asked for again each
			# time, as the list of a server that is asked directly is
			self.g_sectionKeyMaps = {}
			self.g_sectionStamps = {}

		# an error of an earlier request is not the reason if this one has none
		self.lastError = None
		relays.forget()

		tree = self.getAllSectionsXmlTree()
		entries = tree.findall("Directory") if tree is not False else []
		if not entries:
			# an empty list, not the ([], {}) of the view loaders: the server menu
			# took that pair for a list of two rows, the first one an empty list,
			# and the listbox took enigma2 down with it (seen on OpenATV 7.6.0)
			isAnswered = usesPlexTv and tree is not False and not self.lastError
			self.lastError = self.lastError or _("No data in this section!")
			return self.getMenuOfAccount() if isAnswered and myFilter is None else []

		if summerizeServers and usesPlexTv and not serverFilterActive:
			servers = self.getServersOfSections(entries, myFilter)
			if len(servers) > 1:  # else there is nothing to choose
				return servers

		fullList = []
		address = None
		for entry in entries:
			if summerizeServers and serverFilterActive and entry.get("serverName") != serverFilterActive:
				continue

			entryData = dict(entry.items())
			address = self.addAddressOfSection(entryData)

			# below the line above: with plex.tv the stamps are asked of the
			# server of the section, and that takes its address and its token
			entryData["source"] = self.updateSectionCache(entryData) if useCache else "plex"

			if not self.g_useFilterSections and entryData.get("type") != "artist":
				entryData["path"] += "/all"

			entryData["contentUrl"] = self.getContentUrl(address, entryData["path"])

			# marker for getSectionFilter: modern PMS answer /library/sections/<id>
			# without Directory children, so the filter menu must be synthesized
			entryData["isSectionRoot"] = True

			row = self.getSectionRow(entryData, myFilter)
			if row is not None:
				fullList.append(row)

		printl(f"g_myplex_accessTokenDict: {self.g_myplex_accessTokenDict}", self, "D")

		# these lists are of one server
		isOneServer = not usesPlexTv or len({x.get("serverName") for x in entries if x.get("serverName")}) <= 1
		if isOneServer and address is not None and myFilter != "pictures":
			mixed = getPlugin("mixed", Plugin.MENU_MIXED)
			fullList[:0] = [(name, mixed, "mixedEntry", {
				"contentUrl": self.getContentUrl(address, path),
				"type": "movie",
				"currentViewMode": "movie",
				"nextViewMode": "mixed"
			}) for name, path in ((_("On Deck"), "/library/onDeck"), (_("New"), "/library/recentlyAdded"))]
			fullList.append((_("Playlists"), Plugin.MENU_FILTER, "showFilter", {"type": "playlist", "contentUrl": self.getContentUrl(address, "/playlists")}))
			if myFilter is None or not self.isAddressKnown():
				fullList += self.getMenuOfServer(address)

		# with the sections of several servers too, or none of their lists is ever read from its file
		if useCache:
			self.saveSectionCache()

		return fullList

	def getServersOfSections(self, entries, myFilter):
		"""One row for each server of an account."""
		servers = {}
		for entry in entries:
			name = entry.get("serverName")
			if name and name not in servers:
				servers[name] = (entry.get("sourceTitle") or name, Plugin.MENU_SERVERFILTER, "serverFilter", {**dict(entry.items()), "myCurrentFilterData": myFilter})
		return list(servers.values())

	def addAddressOfSection(self, entryData):
		"""Where the library is: "address" and "path". @return: address"""
		if self.serverConfig_connectionType == "2":  # plex.tv
			entryData["address"] = relays.getAddress(self, f"{entryData['address']}:{entryData['port']}", entryData.get("machineIdentifier"))

			# each server of an account has a token of its own
			self.setAccessTokenHeader(entryData["address"], entryData.get("accessToken"))

			# modern plex.tv announces 'path'/'key' as a bare per-share hash
			# the PMS itself does not accept: resolve it to the numeric id
			entryData["path"] = self.resolveSectionPath(entryData)
		else:
			entryData["address"] = f"{self.g_host}:{self.serverConfig_port}"
			entryData["path"] = f"/library/sections/{entryData.get('key')}"
		return entryData["address"]

	def getSectionRow(self, entryData, myFilter):
		"""@return: the row of a library, None if it is of another kind than myFilter"""
		kind = entryData.get("type")
		name = entryData.get("title", "")
		title = _(name) + self.getSectionDetail(entryData)
		row = None

		if kind == "photo":
			if myFilter in (None, "pictures"):
				entryData["contentUrl"] = self.getContentUrl(entryData["address"], f"{entryData['path'].removesuffix('/all')}/all")
				row = title, getPlugin("pictures", Plugin.MENU_PICTURES), "pictureEntry", entryData

		elif kind in self.SECTION_KINDS:
			name, pluginId, menu, entryType = self.SECTION_KINDS[kind]
			if myFilter in (None, name):
				# music is always shown with its filters
				hasFilter = self.g_useFilterSections or kind == "artist"
				row = title, Plugin.MENU_FILTER if hasFilter else getPlugin(pluginId, menu), entryType, entryData

		else:
			# a kind the plugin does not know shall not hide the others
			printl(f"unknown type of section: {kind}", self, "W")

		return row

	def getSectionDetail(self, entryData):
		"""plex.tv puts the libraries of all servers into one list. @return: whose one it is"""
		settings = config.plugins.dreamplex
		detail = None
		if settings.showDetailsInList.value and self.serverConfig_connectionType == "2":
			detail = entryData.get("serverName")
			if settings.showDetailsInListDetailType.value == "1":
				detail = entryData.get("sourceTitle") or detail
		return f" \n({detail})" if detail else ""

	def loadSectionsOfServer(self, address):
		"""
		The server's own /library/sections: the numeric id of each section and
		what the server stamps it with, by uuid. One request per server; a
		server that does not answer leaves both empty.
		"""

		if address not in self.g_sectionKeyMaps:
			directories = [x for x in self.getXmlTreeFromUrl(self.getContentUrl(address, "/library/sections")).findall("Directory") if x.get("uuid")]
			self.g_sectionKeyMaps[address] = {x.get("uuid"): x.get("key") for x in directories if x.get("key")}
			self.g_sectionStamps[address] = {x.get("uuid"): self.getStampsOfSection(x) for x in directories}
			printl(f"section key map for {address}: {self.g_sectionKeyMaps[address]}", self, "D")

	def resolveSectionPath(self, entryData):
		"""
		Old plex.tv answers carried path="/library/sections/<numeric id>".
		Modern ones only ship a bare per-share hash (e.g. "21b946...") in
		'path'/'key', which the PMS itself answers with 404. Resolve the
		numeric id by matching the section uuid against the server's own
		/library/sections listing (one request per server, cached).
		"""

		path = str(entryData.get("path", ""))
		if path.startswith("/"):
			# legacy plex.tv format, nothing to resolve
			return path

		address = str(entryData["address"])
		self.loadSectionsOfServer(address)

		numericKey = self.g_sectionKeyMaps[address].get(entryData.get("uuid"))

		if numericKey:
			entryData["key"] = numericKey
			printl(f"resolved section '{entryData.get('title')}' to numeric key {numericKey}", self, "D")
			return f"/library/sections/{numericKey}"

		# last resort: prefix whatever key we have so the URL is well-formed
		fallbackKey = str(entryData.get("key") or path or "0")
		printl(f"no numeric key for section uuid {entryData.get('uuid')}, using {fallbackKey}", self, "W")
		return f"/library/sections/{fallbackKey}"

	def getSectionFilter(self, incomingEntryData):
		printl(f"incomingEntryData: {incomingEntryData}", self, "D")

		# we need this for cache mechanism
		if "uuid" in incomingEntryData:
			self.currentUuid = incomingEntryData["uuid"]

		if incomingEntryData.get("localMenu"):
			return self.getSynthesizedSectionFilter(incomingEntryData)

		contentUrl, sectionType = incomingEntryData["contentUrl"], incomingEntryData.get("type")
		if sectionType == "playlist":
			return self.getPlaylists(contentUrl)

		fullList = []
		tree = self.getXmlTreeFromUrl(contentUrl)
		entries = tree.findall("Directory")
		server = self.getServerFromURL(contentUrl)

		for entry in entries:
			entryData = dict(entry.items())

			entryData["hasSecondaryTag"] = entryData.get("secondary", False)
			entryData["hasPromptTag"] = entryData.get("prompt", False)
			entryData["type"] = sectionType

			# the server names the "all" filter after the section on movie
			# libraries, with the name the user gave it, so it never matches a catalogue
			# entry and shows untranslated; on show/artist libraries it is the
			# generic "All Shows"/"All Artists" which the catalogue does cover.
			# Use the same translatable label the synthesized menu uses, so
			# it is consistent regardless of section name or server.
			key, name = entryData.get("key", ""), entryData.get("title", "")
			label = self.getNameOfAll(sectionType) if key == "all" else _(name)
			entryData["title"] = label  # the wall shows it above the posters

			# modern PMS ships the ready-to-use content path of a filter value
			# (e.g. /library/sections/1/all?genre=123) in the fastKey attribute;
			# the legacy contentUrl + "/" + key drill-in no longer exists there
			path = entryData.get("fastKey") or (key if key.startswith("/") else None)  # a collection has a whole path as its key
			entryData["contentUrl"] = self.getContentUrl(server, path) if path else f"{contentUrl}/{key}"

			if entryData["hasSecondaryTag"]:  # means that the next answer is a filter
				fullList.append((label, Plugin.MENU_FILTER, "showFilter", entryData))
			elif sectionType in self.SECTION_KINDS:
				self.addCacheData(entryData)
				x, pluginId, menu, entryType = self.SECTION_KINDS[sectionType]
				fullList.append((label, getPlugin(pluginId, menu), entryType, entryData))

			printl(entryData, self, "D")

		# modern PMS answers the section root without Directory children:
		# build the menu locally instead of failing with "No data"
		if not entries:
			if incomingEntryData.get("isSectionRoot", False) and tree.tag == "MediaContainer":
				printl("no filter children from PMS, synthesizing section menu", self, "I")
				fullList = self.getSynthesizedSectionFilter(incomingEntryData)

			if not fullList:
				self.lastError = _("No data in this section!")

		return fullList

	def addCacheData(self, entryData):
		"""DP_LibMain reads by this whether the saved list of the library is still right."""
		if config.plugins.dreamplex.useCache.value:
			entryData["source"] = self.g_sectionCache.get(self.currentUuid, {}).get("source", "plex")
			entryData["uuid"] = self.currentUuid

	def getSynthesizedSectionFilter(self, incomingEntryData):
		"""
		Modern Plex Media Servers no longer answer /library/sections/<id>
		with the legacy secondary navigation (All/Unwatched/By Genre/...).
		Build that menu locally with the same tuple shapes getSectionFilter()
		produces, so DP_ServerMenu/DP_LibMain need no changes at all.
		"""

		sectionType = incomingEntryData.get("type")
		if sectionType not in self.SECTION_KINDS:
			printl(f"unsupported section type: {sectionType}", self, "W")
			return []

		rootUrl = incomingEntryData["contentUrl"]
		x, pluginId, pluginMenu, entryType = self.SECTION_KINDS[sectionType]
		plugin = getPlugin(pluginId, pluginMenu)
		nameOfAll = self.getNameOfAll(sectionType)

		# (title, key, kind, extraData)
		# kind: None = content entry, "secondary" = next level is a filter
		# list, "prompt" = ask for a search string first
		if incomingEntryData.get("localMenu"):
			menu = self.getLocalMenu(incomingEntryData["localMenu"], sectionType)

		elif sectionType == "movie":
			menu = [
				(nameOfAll, "all", None, None),
				(_("Unwatched"), "all?unwatched=1", None, None),
				(_("Recently Added"), "recentlyAdded", None, None),
				(_("Recently Released"), "newest", None, None),
				(_("On Deck"), "onDeck", None, None),
				(_("Collections"), "collections", "secondary", None),
				(_("By Genre"), "genre", "secondary", None),
				(_("By Year"), "year", "secondary", None),
				(_("By Decade"), "decade", "secondary", None),
				(_("By Folder"), "folder", None, None),
				(_("More filters..."), "moreFilters", "menu", None),
				(_("Sorted by..."), "sortedBy", "menu", None),
				(_("Search..."), "search?type=1", "prompt", None),
			]

		elif sectionType == "artist":
			# recently added music answers albums, route it to the album parser
			menu = [
				(nameOfAll, "all", None, None),
				(_("Recently Added"), "recentlyAdded", None, {"nextViewMode": "ShowAlbums", "currentViewMode": "ShowAlbums"}),
				(_("By Genre"), "genre", "secondary", None),
				(_("Search..."), "search?type=8", "prompt", None),
			]

		else:
			# recentlyAdded/onDeck answer episodes and seasons mixed together;
			# DP_LibShows switches to the direct Video+Directory parser for
			# exactly these key values
			menu = [
				(nameOfAll, "all", None, None),
				(_("Unwatched"), "all?unwatched=1", None, None),
				(_("Recently Added"), "recentlyAdded", None, None),
				(_("On Deck"), "onDeck", None, None),
				(_("Collections"), "collections", "secondary", None),
				(_("By Genre"), "genre", "secondary", None),
				(_("By Year"), "year", "secondary", None),
				(_("More filters..."), "moreFilters", "menu", None),
				(_("Sorted by..."), "sortedBy", "menu", None),
				(_("Search..."), "search?type=2", "prompt", None),
			]

		fullList = []
		for title, key, kind, extraData in menu:
			entryData = {
				"title": title,
				"key": key,
				"type": sectionType,
				"contentUrl": f"{rootUrl}/{key}",
				"hasSecondaryTag": kind in ("secondary", "menu"),
				"hasPromptTag": kind == "prompt",
				"synthesized": True,
				**(extraData or {}),
			}

			if kind == "menu":  # built here, the server is not asked
				entryData.update({"contentUrl": rootUrl, "localMenu": key})

			if entryData["hasSecondaryTag"]:
				fullList.append((title, Plugin.MENU_FILTER, "showFilter", entryData))
			else:
				self.addCacheData(entryData)
				fullList.append((title, plugin, entryType, entryData))

			printl(entryData, self, "D")

		return fullList

	def getLocalMenu(self, name, sectionType):
		"""The second page of the menu of a section, in the form of the first one."""
		if name == "sortedBy":
			menu = [
				(_("Recently watched"), "all?sort=lastViewedAt:desc", None, None),
				(_("Rating"), "all?sort=rating:desc", None, None),
				(_("Date of release, newest first"), "all?sort=originallyAvailableAt:desc", None, None),
				(_("Date of release, oldest first"), "all?sort=originallyAvailableAt:asc", None, None),
				(_("Date added"), "all?sort=addedAt:desc", None, None),
				(_("Random"), "all?sort=random", None, None),
			]
			if sectionType == "movie":
				menu.insert(4, (_("Duration"), "all?sort=duration:asc", None, None))
		else:
			menu = [
				(_("By Actor"), "actor", "secondary", None),
				(_("By Age Rating"), "contentRating", "secondary", None),
				(_("By Studio"), "studio", "secondary", None),
			]
			if sectionType == "movie":
				menu[1:1] = [(_("By Director"), "director", "secondary", None), (_("By Country"), "country", "secondary", None)]
				menu.append((_("By Resolution"), "resolution", "secondary", None))
				menu.append((_("Partly watched"), "all?inProgress=1", None, None))
		return menu

	def getPlaylists(self, contentUrl):
		"""Playlists of all libraries, each opens as a mixed list or as tracks."""
		server = self.getServerFromURL(contentUrl)
		fullList = []
		for entry in self.getXmlTreeFromUrl(contentUrl).findall("Playlist"):
			entryData = dict(entry.items())
			isMusic = entryData.get("playlistType") == "audio"
			entryData.update({
				"contentUrl": f"{self.http}://{server}{entryData['key']}",
				"type": "artist" if isMusic else "movie",
				"key": "playlist",
				"nextViewMode": "ShowTracks" if isMusic else "mixed",
				"currentViewMode": "ShowTracks" if isMusic else "movie",
			})
			plugin = getPlugin("music", Plugin.MENU_MUSIC) if isMusic else getPlugin("mixed", Plugin.MENU_MIXED)
			fullList.append((entryData["title"], plugin, "musicEntry" if isMusic else "mixedEntry", entryData))
		if not fullList:
			self.lastError = self.lastError or _("There is no playlist on this server.")
		return fullList

	def getMoviesFromSection(self, url):
		return self.getMixedContentFromSection(url)

	def getMixedContentFromSection(self, url, fromRemotePlayer=False, limit=None):
		printl(f"url: {url}", self, "D")

		return self.getMediaData(url, tagType="Video", nextViewMode="play", currentViewMode="ShowMovies", fromRemotePlayer=fromRemotePlayer, limit=limit)

	def getMusicByArtist(self, url):
		printl(f"url: {url}", self, "D")

		return self.readDirectories(url, nextViewMode="ShowAlbums", currentViewMode="ShowArtists")

	def getMusicByAlbum(self, url):
		printl(f"url: {url}", self, "D")

		return self.getMediaData(url, tagType="Track", nextViewMode="ShowTracks", currentViewMode="ShowAlbums")

	def getMusicTracks(self, url):
		printl(f"url: {url}", self, "D")

		return self.getMediaData(url, tagType="Track", nextViewMode="play", currentViewMode="ShowTracks")

	def getShowsFromSection(self, url):
		printl(f"url: {url}", self, "D")

		return self.readDirectories(url, nextViewMode="ShowSeasons", currentViewMode="ShowShows", tagType="Show", defaultType="show")

	def getSeasonsOfShow(self, url):
		printl(f"url: {url}", self, "D")

		return self.readDirectories(url, nextViewMode="ShowEpisodes", currentViewMode="ShowSeasons", tagType="Episodes", defaultType="season")

	def readDirectories(self, url, nextViewMode, currentViewMode, tagType=None, defaultType="Folder"):
		"""
		@param tagType: only for what can be watched
		@param defaultType: "All episodes" of a show comes without a type
		"""
		tree = self.getXmlTreeFromUrlPaged(url)
		if not len(tree):
			return [], {}

		server = self.getServerFromURL(url)
		mediaContainer = dict(tree.items())
		printl(mediaContainer, self, "D")

		isByFolder = mediaContainer.get("title2") == "By Folder"
		canBeWatched = tagType is not None and not isByFolder
		fullList = []

		for entry in tree.iterfind("Directory"):
			entryData = dict(entry.items())
			printl(entryData, self, "D")

			entryData["currentViewMode"] = currentViewMode
			entryData["nextViewMode"] = nextViewMode
			entryData["server"] = server
			entryData["tagType"] = tagType if canBeWatched else "Directory"
			entryData["genre"] = self.getTextFromTag(entry, "Genre")
			if tagType is not None and isByFolder:
				entryData["type"] = "Folder"
			else:
				entryData.setdefault("type", defaultType)

			self.addImageData(entryData, entry, server)

			viewState = None
			if canBeWatched:
				# "All episodes" has no number of its own: it stands for the show
				if "ratingKey" not in entryData and "key" in mediaContainer:
					entryData["ratingKey"] = mediaContainer["key"]
				viewState = self.getViewStateForShowEntry(entryData)

			fullList.append(self.getFullListEntry(entryData, url, viewState))

		return fullList, mediaContainer

	def addImageData(self, entryData, entry, server, switchMedias=False):
		"""@param switchMedias: an episode has its picture as "thumb" """
		thumb, art = ("art", "thumb") if switchMedias else ("thumb", "art")
		entryData["thumb"] = self.getImage(entry, server, myType=thumb)
		entryData["art"] = self.getImage(entry, server, myType=art)

		colors = entry.find("UltraBlurColors")  # of the corners of its picture
		if colors is not None:
			entryData["colors"] = dict(colors.items())

		# in some cases there are other images
		for name in ("parentThumb", "banner"):
			if name in entryData:
				entryData[name] = self.getImage(entry, server, myType=name)

	def getEpisodesOfSeason(self, url, directMode=False):
		printl(f"url: {url}", self, "D")

		return self.getMediaData(url, tagType="Video", nextViewMode="play", currentViewMode="ShowEpisodesDirect" if directMode else "ShowEpisodes", switchMedias=True)

	def getMediaData(self, url, tagType, nextViewMode, currentViewMode, switchMedias=False, fromRemotePlayer=False, limit=None):
		# get xml from url
		tree = self.getXmlTreeFromUrlPaged(url, limit=limit)

		return self.readMediaTree(tree, url, tagType, nextViewMode, currentViewMode, switchMedias, fromRemotePlayer)

	def readMediaTree(self, tree, url, tagType, nextViewMode, currentViewMode, switchMedias=False, fromRemotePlayer=False):
		if not len(tree):
			return [], {}

		fullList = []
		server = self.getServerFromURL(url)
		entries = tree.findall(tagType)

		if fromRemotePlayer and not entries:  # it might be music
			tagType = "Track"
			entries = tree.findall(tagType)

		mediaContainer = dict(tree.items())
		printl(mediaContainer, self, "D")

		for entry in entries:
			entryData = dict(entry.items())
			printl(entryData, self, "D")

			entryData["currentViewMode"] = currentViewMode
			entryData["nextViewMode"] = nextViewMode
			entryData["server"] = server
			entryData["tagType"] = tagType
			if "index" in entryData:
				entryData["title"] = f"{entryData['index']}. {entryData.get('title', '')}"
			for name, tagName in (("genre", "Genre"), ("director", "Director"), ("cast", "Role"), ("writer", "Writer"), ("country", "Country")):
				entryData[name] = self.getTextFromTag(entry, tagName)

			self.addImageData(entryData, entry, server, switchMedias)
			entryData["mediaDataArr"] = self.getPartAndMediaDataFromEntry(entry)

			fullList.append(self.getFullListEntry(entryData, url, self.getViewStatefromViewCount(entryData)))

		for entry in tree.iterfind("Directory"):
			entryData = dict(entry.items())
			printl(entryData, self, "D")

			entryData["server"] = server
			entryData["tagType"] = "Directory"
			entryData["currentViewMode"] = currentViewMode
			entryData.setdefault("type", "Folder")
			entryData["nextViewMode"] = {"album": "ShowTracks", "season": "ShowEpisodes"}.get(entryData["type"], "ShowDirectory")

			if entryData["type"] == "season" and entryData.get("parentTitle") and entryData.get("index"):
				# TRANSLATORS: name of the show and number of its season
				entryData["title"] = _("%s - Season %s") % (entryData["parentTitle"], entryData["index"])

			self.addImageData(entryData, entry, server)

			fullList.append(self.getFullListEntry(entryData, url))

		if urlsplit(url).path.endswith("/folder"):  # "By Folder" and each folder in it
			fullList.sort(key=lambda x: (x[1]["tagType"] != "Directory", self.getNameKey(x[0])))

		return fullList, mediaContainer

	#===========================================================================s
	def getPartAndMediaDataFromEntry(self, entry):
		return [{**dict(x.items()), "Parts": [dict(y.items()) for y in x.iterfind("Part")]} for x in entry.iterfind("Media")]

	def setMyPlexData(self):
		self.g_myplex_username = self.g_serverConfig.myplexUsername.value
		self.g_myplex_password = self.g_serverConfig.myplexPassword.value

		# signing in takes as long as plex.tv takes, and this is the main loop:
		# the first request does it, see signIn()
		self.needsSignIn = self.serverConfig_myplexToken == ""

		printl(f"plex.tv_username: {self.g_myplex_username}", self, "D", True)

	def signIn(self, again=False):
		"""
		Sign in to plex.tv if there is no token yet. The requests do it by
		themselves. Never on the main loop: it takes 20 seconds or more if plex.tv
		does not answer.
		@param again: also if plex.tv did not answer the last time
		"""

		with self.signInLock:
			if self.needsSignIn and (again or not self.g_error):
				self.serverConfig_myplexToken = self.getNewMyPlexToken()
				self.g_error = self.serverConfig_myplexToken is False

				# asking again is no use if plex.tv said no
				self.needsSignIn = self.g_error and self.lastResponse is None

				# not if it is the one of a Home user by now
				if self.headerIsOfAccount:
					self.setAccessTokenHeader(str(self.g_currentServer), self.serverConfig_myplexToken)
					self.headerIsOfAccount = True

	def setServer(self, resolvedMyPlexAddress):
		"""The address of the server and the token that goes with the requests to it."""
		accessToken = None
		headerIsOfAccount = False

		if self.serverConfig_connectionType == "2":  # plex.tv
			if resolvedMyPlexAddress is not None:  # an app sent a title
				self.g_currentServer = str(resolvedMyPlexAddress)
				response = self.getSharedServerForPlexUser()
				if response is False:
					# out of reach. The token that a screen got for this
					# address will do: the table is shared, and what is stored
					# below would erase it. With none we go on without, as the
					# server may not ask for one at home
					accessToken = self.get_rawTokenForServer(self.g_currentServer)
				else:
					accessToken = next((x.get("accessToken") for x in response.iterfind("Server") if x.get("machineIdentifier") == self.machineIdentifier), None)

		else:
			self.g_currentServer = f"{self.g_host}:{self.serverConfig_port}"

			# not the shared table of the class, that is for the many servers of plex.tv
			self.g_myplex_accessTokenDict = {}

			# precedence: manual token > local auth (plex.tv) tokens > nothing
			if self.serverConfig_accessToken:
				accessToken = self.serverConfig_accessToken

			elif self.serverConfig_localAuth:
				# the local one is of a user who is not the owner and is limited to some libraries
				accessToken = self.serverConfig_myplexLocalToken or self.serverConfig_myplexToken
				headerIsOfAccount = not self.serverConfig_myplexLocalToken

		self.setAccessTokenHeader(str(self.g_currentServer), accessToken)
		self.headerIsOfAccount = headerIsOfAccount

		printl(f"address of the server: {self.g_currentServer}", self, "D")

	def getHostIp(self):
		"""plex.tv knows the servers at home by this. Not on the main loop, a name is looked up."""
		try:
			return gethostbyname(self.g_host)
		except (OSError, UnicodeError) as e:
			printl(f"{self.g_host} is not known: {e}", self, "W")
			return self.g_host

	def setAccessTokenHeader(self, address, accessToken):
		self.headerIsOfAccount = False

		# no token at all is better than a wrong one: a server may not ask for one at home
		if accessToken in (None, False, "", "None"):
			accessToken = None

		# the table is shared: another thread shall not find it half filled
		self.g_myplex_accessTokenDict[address] = {
			"hToken": {"X-Plex-Token": accessToken} if accessToken is not None else {},
			"aToken": f"?X-Plex-Token={accessToken}" if accessToken is not None else "",
			# keep the bare token around for URL building (playback URLs are
			# fetched by the media player which cannot send headers)
			"rawToken": accessToken,
		}

		# we print the content of g_myplex_accesTokeDict later to not have it to often in logs

	def loadSectionCache(self):
		self.sectionCache = join(config.plugins.dreamplex.cachefolderpath.value, "sections.cache")
		try:
			with open(self.sectionCache, "rb") as fd:
				self.g_sectionCache = {x: y for x, y in load(fd).items() if isinstance(y, dict)}
			printl("section cache data loaded", self, "D")
			self.sectionCacheLoaded = True
		except Exception:  # there is none yet, or it is broken
			printl("section cache data not loaded", self, "D")
			self.g_sectionCache = {}

	def saveSectionCache(self):
		# the new stamp of a section is saved here, on entering the server and
		# before any of its lists is asked for: a list saved under the stamp
		# before would be read from then on as if it were of this one
		for myUuid in self.changedSections:
			self.forgetSectionLists(myUuid)

		try:
			with open(self.sectionCache, "wb") as fd:
				dump(self.g_sectionCache, fd, 2)
		except OSError as e:
			# a full or missing disk is no reason to show no sections
			printl(f"section cache can not be saved: {e}", self, "W")

	def forgetSectionLists(self, myUuid):
		folder = config.plugins.dreamplex.cachefolderpath.value
		try:
			for name in listdir(folder):
				if name.startswith(f"{myUuid}_") and name.endswith(".cache"):
					remove(join(folder, name))
		except OSError as e:
			printl(f"could not remove the saved lists of {myUuid}: {e}", self, "D")

	def updateSectionCache(self, entryData):
		"""@return: "cache" if the saved lists of the library are still right, "plex" if the server has to be asked"""
		myUuid = entryData.get("uuid", "Unknown")
		stamp = self.getSectionStamp(entryData)
		known = self.g_sectionCache.get(myUuid)
		printl(f"uuid: {myUuid}, stamp: {stamp}, known: {known}", self, "D")

		if self.sectionCacheLoaded and (myUuid == "Unknown" or stamp is None):
			# whether the section changed cannot be told: its lists are
			# asked for this time. What is saved of it stays as it is
			if known is not None:
				known["source"] = "plex"

		elif self.sectionCacheLoaded and known is not None and known.get("stamp") == stamp:
			known["source"] = "cache"

		else:
			# 'updatedAt' is saved as it always was: it is all that a version up to
			# 2.3.28 reads, with int(). Such a version saved no 'stamp', so its
			# sections count as changed the first time: their lists can be old
			self.g_sectionCache[myUuid] = {"updatedAt": entryData.get("updatedAt", "Unknown"), "stamp": stamp, "source": "plex"}
			self.changedSections.append(myUuid)

		return self.g_sectionCache.get(myUuid, {}).get("source", "plex")

	def getStampsOfSection(self, section):
		"""
		What a server says of when a section changed, as one text, and None if
		it says nothing. "updatedAt" alone does not tell: a server read in
		2026-12 had sections with an "updatedAt" of the year before and titles
		added that morning. It had moved "scannedAt", with each scan, and
		"contentChangedAt". Whichever of the three moves, the section is taken
		as changed: a scan that finds nothing new is one more request.
		"""
		stamps = [section.get(x) for x in ("updatedAt", "scannedAt", "contentChangedAt")]
		return "/".join(str(x) for x in stamps) if any(x is not None for x in stamps) else None

	def getSectionStamp(self, entryData):
		"""
		The stamp a section is compared by, None if it is not known.

		plex.tv gives a section one "updatedAt", its own, and on the day it
		was read it had not moved with the titles of that morning either:
		there the stamps are those of the server of the section. plex.tv's is
		not one of them: read again the day after, it was the "scannedAt" of
		the server, come some hours after the scan. Beside them it would ask
		for the lists a second time, for a scan already asked for.
		"""

		if self.serverConfig_connectionType == "2":  # plex.tv
			address = str(entryData.get("address"))
			self.loadSectionsOfServer(address)
			stamp = self.g_sectionStamps.get(address, {}).get(entryData.get("uuid"))
		else:
			stamp = self.getStampsOfSection(entryData)

		return stamp

	def getAllSectionsXmlTree(self):
		"""@return: False if plex.tv does not answer"""
		if self.serverConfig_connectionType == "2":
			return self.getXmlTreeFromPlex("/pms/system/library/sections")

		return self.getXmlTreeFromUrl(self.getContentUrl(f"{self.g_host}:{self.serverConfig_port}", "/library/sections"))

	def getSharedServerForPlexUser(self, token=None):
		return self.getXmlTreeFromPlex("/pms/servers", token=token)

	def getHomeUsersFromPlex(self):
		return self.getXmlTreeFromPlex("/api/home/users")

	def switchHomeUser(self, userId, pin):
		return self.getXmlTreeFromPlex(f"/api/home/users/{userId}/switch?pin={quote(str(pin or ''), safe='')}", requestType="POST")

	def getPlexUserTokenForLocalServerAuthentication(self, token=None):
		"""@return: the token of a user for the server at home, or False"""
		xmlResponse = self.getSharedServerForPlexUser(token)

		if xmlResponse is False:  # plex.tv out of reach, see getXmlTreeFromPlex()
			return False

		ip, servers = self.getHostIp(), xmlResponse.findall("Server")
		# whole addresses: 192.168.1.1 is not the server at 192.168.1.10
		server = next((x for x in servers if ip in [y.strip() for y in x.get("localAddresses", "").split(",")]), None)
		if server is None:  # from outside it has another address
			server = next((x for x in servers if x.get("machineIdentifier") and x.get("machineIdentifier") == self.g_serverConfig.machineIdentifier.value), None)
		if server is not None:
			return server.get("accessToken", False)

		printl(f"none of the servers of the account is at {ip}", self, "W")
		return False

	def forgetAccount(self):
		"""
		Before another account signs in. What was kept of the last one goes before the
		new token: its libraries were shown to the other user, and its marks for watched.
		"""
		settings = self.g_serverConfig
		for item in (settings.myplexToken, settings.myplexLocalToken, settings.myplexCurrentHomeUser, settings.myplexCurrentHomeUserAccessToken):
			item.value = ""
		settings.myplexCurrentHomeUserId.value = 0
		revokeCacheFiles()

	def getNewMyPlexToken(self):
		"""
		Get a new plex.tv Token from plex.tv API. Never on the main loop, see
		signIn()
		@return: plex.tv token, or False. Then lastResponse is what plex.tv said,
			and None if nobody answered: lastError tells why
		"""

		printl("Getting new token", self, "I")
		self.lastResponse = None

		if not self.g_myplex_username or not self.g_myplex_password:
			printl("Missing plex.tv credentials in config...", self, "D")
			self.lastResponse = _("plex.tv username or password missing in the server settings")

			return False

		myplex_header = getPlexHeader(self.g_sessionID)
		myplex_header["Authorization"] = f"Basic {b64encode(f'{self.g_myplex_username}:{self.g_myplex_password}'.encode()).decode()}"
		myplex_header["X-Plex-Username"] = self.g_myplex_username

		# same as getXmlTreeFromPlex: a plex.tv HTTPS failure (network or an
		# old box's OpenSSL) must not crash the login, just report no token
		try:
			conn = HTTPSConnection(PLEXTV_SERVER, timeout=20, port=443, context=getSslContext(PLEXTV_SERVER))
			try:
				conn.request(url="/users/sign_in.xml", method="POST", headers=myplex_header)
				response = conn.getresponse().read()
			finally:
				conn.close()
		except Exception as e:
			self.lastError = _("Could not reach plex.tv:\n%s") % e
			printl(f"plex.tv sign_in failed: {e}", self, "W")
			return False

		response = response.decode("utf-8", "replace")

		try:
			xmlResult = etree.fromstring(response)
		except etree.ParseError:
			xmlResult = etree.Element("xml")

		token, myId = xmlResult.get("authenticationToken"), xmlResult.get("id")
		if token is None or myId is None:
			self.lastResponse = response[:ERROR_LENGTH]

			return False

		self.serverConfig_myplexToken = token
		callOnMainLoop(self.storeMyPlexToken, token, myId)
		return token

	def storeMyPlexToken(self, token, myId):
		settings = self.g_serverConfig

		# the settings can change while plex.tv answers, or go back to what they
		# were: the token of one account is not stored with the user of another
		if (settings.myplexUsername.value, settings.myplexPassword.value) == (self.g_myplex_username, self.g_myplex_password):
			self.storeAccount(token, self.g_myplex_username, myId)

	def storeAccount(self, token, username, myId):
		settings = self.g_serverConfig
		if settings.myplexTokenUsername.value.lower() not in ("", username.lower()):
			self.forgetAccount()
		for item, value in ((settings.myplexToken, token), (settings.myplexTokenUsername, username), (settings.myplexId, myId)):
			item.value = value
		# all of it, also what was forgotten: EXIT takes back what is not saved
		for item in (settings.myplexToken, settings.myplexTokenUsername, settings.myplexId, settings.myplexLocalToken, settings.myplexCurrentHomeUser, settings.myplexCurrentHomeUserAccessToken, settings.myplexCurrentHomeUserId):
			item.save()

	def getStreamDataById(self, server, myId, loadExtraData=False):
		printl("Gather media stream info", self, "I")

		options = "checkFiles=1&includeExtras=1&includeRelated=1&includeRelatedCount=0" if loadExtraData else "includeMarkers=1&includeChapters=1"

		self.g_currentServer = server

		html = self.doRequest(self.getContentUrl(server, f"/library/metadata/{myId}?{options}"))
		printl(html, self, "D")

		tree = None

		if html:
			try:
				tree = etree.fromstring(html)
			except etree.ParseError as e:
				printl(f"Exception: {e}", self, "D")
				self.lastResponse = html[:ERROR_LENGTH].decode("utf-8", "replace")
		else:
			self.lastResponse = self.lastError

		return tree

	def getSelectedSubtitleDataById(self, server, myId, forcedOnly=False):
		"""
		The subtitles chosen for the title, else the ones its file starts with.
		@param forcedOnly: only those for what is in a foreign language
		"""
		printl(f"server +  myId: {server} / {myId}", self, "D")

		streams = [x for x in self.getStreamsOfParts(server, myId, "3") if not forcedOnly or x[1].get("forced") == "1"]
		for name in ("selected", "default"):
			for partId, stream in streams:
				if stream.get(name) == "1":
					printl(f"selected subtitle: {stream}", self, "D")
					return {
						"id": stream.get("id", -1),
						"index": stream.get("index", "-1"),
						"language": stream.get("language", "Unknown"),
						"languageCode": stream.get("languageCode", "Unknown"),
						"format": stream.get("format") or stream.get("codec"),
						"partid": partId
					}

		# also the answer when the server gives none: the player reads the id
		return {"id": -1, "index": -1, "language": "Disabled", "languageCode": "NA", "format": "Disabled", "partid": None}

	def getStreamsOfParts(self, server, myId, streamType):
		"""
		@param streamType: 1 = video, 2 = audio, 3 = subtitle
		@return: (id of the part, stream). Each version of a title is a part of
			its own, and a stream is only selected at the part it belongs to
		"""
		tree = self.getStreamDataById(server, myId)
		return self.getStreamsOfTree(tree, streamType) if tree is not None else []

	def getStreamsOfTree(self, tree, streamType):
		return [(part.get("id"), dict(stream.items())) for part in tree.iter("Part") for stream in part.iter("Stream") if stream.get("streamType") == streamType]

	def getSubtitlesById(self, server, myId):
		"""
		sample:
		<Stream id="25819" streamType="3" selected="1" default="1" index="4" language="Deutsch" languageCode="ger" format="srt"/>
		<Stream id="25820" streamType="3" index="5" language="English" languageCode="eng" format="srt"/>
		"""

		tree = self.getStreamDataById(server, myId)
		if tree is None:
			return []

		streams = self.getStreamsOfTree(tree, "3")

		# "None" is for the part whose subtitles are on now
		partId = next((x[0] for x in streams if x[1].get("selected")), None) or next((x.get("id") for x in tree.iter("Part")), None)
		subtitlesList = [{'id': 0, 'language': _("None"), 'partid': partId, 'forced': False}]

		for partId, stream in streams:
			subtitlesList.append({'id': stream.get('id'),
								'index': stream.get('index'),
								'language': stream.get('language', _("<unknown>")),
								'languageCode': stream.get('languageCode', 'Unknown'),
								# streams inside the video file have no format, only a codec
								'myFormat': stream.get('format') or stream.get('codec'),
								'partid': partId,
								'selected': stream.get('selected', False),
								'codec': stream.get('codec'),
								'default': stream.get('default', False),
								'forced': stream.get('forced') == "1"
						})

		printl(f"subtitlesList = {subtitlesList}", self, "D")

		return subtitlesList

	def getAudioById(self, server, myId):
		audioList = [{'id': stream.get('id', -1),
					'index': stream.get('index', -1),
					'language': stream.get('language', _("<unknown>")),
					'languageCode': stream.get('languageCode', 'Ukn'),
					'format': stream.get('format') or stream.get('codec', 'UKN'),
					'partid': partId,
					'selected': stream.get('selected', 0)
					} for partId, stream in self.getStreamsOfParts(server, myId, "2")]

		printl(f"audioList = {audioList}", self, "D")

		return audioList

	def setSubtitleById(self, server, sub_id, part_id):
		self.g_setSubtitleById_None = (sub_id == 0)  # "None" was chosen
		printl(f"subtitle: {sub_id}", self, "D")

		self.doRequest(self.getContentUrl(server, f"/library/parts/{part_id}?subtitleStreamID={sub_id}"), myType="PUT")

	def setAudioById(self, server, audio_id, part_id):
		self.doRequest(self.getContentUrl(server, f"/library/parts/{part_id}?audioStreamID={audio_id}"), myType="PUT")

	def getTimes(self, fromVideo):
		"""
		@return: the intro and the credits of a title, and its chapters, all in
			seconds. The server knows the first two only with a Plex Pass
		"""
		markers, chapters = [], []
		for tag, times, key in (("Marker", markers, "type"), ("Chapter", chapters, "title")):
			previous = 0
			for entry in fromVideo.iter(tag):
				try:
					start, end = int(entry.get("startTimeOffset", 0)) // 1000, int(entry.get("endTimeOffset", 0)) // 1000
				except ValueError:
					continue
				if start >= previous:
					times.append({key: entry.get(key) or entry.get("tag") or "", "start": start, "end": end})
					previous = start
		return markers, chapters

	def getAudioSubtitlesMedia(self, server, myId, myType, loadExtraData):
		"""
		What there is to play of a title.
		@param myType: tag of the title, "Video" or "Track"
		@param loadExtraData: the trailers and other extras instead of the versions
		@return: dict with
			parts: the versions or the extras, see addVersions() and getExtras()
			external: number of the version: subtitles that are a file of their own
			videoData: what the player shows
			audioCodecs: of each version
		"""

		streamData = {"parts": [], "external": {}, "videoData": {}, "audioCodecs": [], "pictures": {}}
		self.g_forcedSubtitles = {}
		self.g_tracks = {}

		tree = self.getStreamDataById(server, myId, loadExtraData)
		title = next((x for x in tree if x.tag in (myType, "Directory")), None) if tree is not None else None  # a show or a season is a Directory
		if title is None:
			return streamData

		streamData["videoData"] = {
			"title": title.get("title", ""),
			"summary": title.get("summary", ""),
			"viewOffset": title.get("viewOffset", 0),
			"duration": title.get("duration", 0),
		}
		streamData["videoData"]["markers"], streamData["videoData"]["chapters"] = self.getTimes(title)

		# the server has these at each version, not at the title
		streamData["audioCodecs"] = [x.get("audioCodec", "") for x in title.iterfind("Media")]
		for media in title.iterfind("Media"):
			printl("version at the server: " + ", ".join(f"{x} {media.get(x)}" for x in ("container", "videoCodec", "width", "height", "videoFrameRate", "bitrate", "audioCodec", "audioChannels") if media.get(x)), self, "I")

		if loadExtraData:
			streamData["parts"] = self.getExtras(server, title)
		else:
			self.addVersions(server, title, streamData)

		printl(streamData, self, "D")
		return streamData

	def getExtras(self, server, title):
		"""@return: list of (key, name for the choice, container, type, duration, ratingKey)"""
		videos = title.findall("Extras/Video")

		if not videos:
			# modern PMS references the main trailer via primaryExtraKey
			extraId = (title.get("primaryExtraKey") or "").rstrip("/").split("/")[-1]
			tree = self.getStreamDataById(server, extraId) if extraId else None
			if tree is not None:
				videos = tree.findall("Video")

		parts = []
		for video in videos:
			kind = self.getNameOfExtra(video.get("subtype") or video.get("type"))
			label = f"{kind}: {video.get('title', '')}" if kind else video.get("title", "")
			for media in video.iterfind("Media"):
				# those in the cloud have no width and height
				size = f" ({media.get('width')}x{media.get('height')})" if media.get("width") and media.get("height") else ""
				parts += [(x.get("key"), f"{label}{size}", x.get("container"), video.get("type"), video.get("duration"), video.get("ratingKey")) for x in media.iterfind("Part") if x.get("key")]
		return parts

	def addVersions(self, server, title, streamData):
		"""Every <Media> is a playable VERSION of the title (e.g. 1080p and 4K): the player lets choose."""
		for mediaIndex, media in enumerate(title.iterfind("Media")):
			streamData["pictures"][mediaIndex] = dict(media.items())
			for part in media.iterfind("Part"):
				printl(f"part.attrib: {part.attrib}", self, "D")

				# indexes 0-4 are consumed by DP_Player/mediaType;
				# 5-6 label the version in the selection dialog,
				# 7 is the mediaIndex for the universal transcoder and
				# 8 the HDR kind ("" for SDR), which labels it too
				streamData["parts"].append((part.get("key"), part.get("file"), part.get("container"), part.get("size"), part.get("duration"), media.get("videoResolution"), media.get("videoCodec"), mediaIndex, videoRangeOfPart(part)))

				streams = [dict(x.items()) for x in part.iter("Stream")]

				# the players count the tracks inside the file, a file next to it is none
				self.g_tracks.setdefault(mediaIndex, {x: [{**y, "partid": part.get("id")} for y in streams if y.get("streamType") == x and not y.get("key")] for x in ("2", "3")})

				subtitles = [x for x in streams if x.get("streamType") == "3"]
				files = [x for x in subtitles if x.get("key")]
				if files:
					chosen = next((x for x in files if x.get("selected") == "1"), files[0])
					streamData["external"].setdefault(mediaIndex, {**chosen, "key": self.getContentUrl(server, chosen["key"])})

				forced = next((x for x in subtitles if not x.get("key") and x.get("forced") == "1" and "1" in (x.get("selected"), x.get("default"))), None)
				if forced is not None and self.g_serverConfig.useForcedSubtitles.value:
					self.g_forcedSubtitles.setdefault(mediaIndex, {
						"id": forced.get("id"),
						"index": forced.get("index"),
						"language": forced.get("language", "Unknown"),
						"languageCode": forced.get("languageCode", "Unknown"),
						"format": forced.get("codec"),
						"partid": part.get("id")
					})

	def getXmlTreeFromPlex(self, url, requestType="GET", token=None):
		"""
		Asks plex.tv, which is not quite the same as asking a server.
		@param token: ask as the user of this token and not as the current one
		@return: the tree, False without one. Then lastError tells why
		"""
		printl(f"url = {PLEXTV_SERVER}{url}", self, "D")

		if token is None:
			self.signIn(again=True)

			if self.needsSignIn:
				# nobody answered, and there is nothing to ask without a token
				return False

		myplex_header = getPlexHeader(self.g_sessionID)
		myplex_header["X-Plex-Token"] = str(self.serverConfig_myplexToken if token is None else token)

		# talking to plex.tv over HTTPS can fail or be flaky: plex.tv is a
		# round-robin of AWS IPs and some may be unreachable from a given
		# network. A short per-attempt timeout keeps the UI responsive when
		# plex.tv is down (HTTPSConnection already tries every resolved IP
		# within one attempt, so a single retry is enough for a transient
		# hiccup); never let a failure crash the plugin - report it instead.
		response = None
		lastException = None
		for attempt in range(2):
			begin = monotonic()
			try:
				conn = HTTPSConnection(PLEXTV_SERVER, timeout=8, port=443, context=getSslContext(PLEXTV_SERVER))
				try:
					conn.request(url=url, method=requestType, headers=myplex_header)
					data = conn.getresponse()
					response = data.read()
					printl(f"plex.tv: status {data.status}, {len(response)} bytes after {getMilliseconds(begin)}: {url}", self, "D")
				finally:
					conn.close()
				break
			except OSError as e:
				lastException = e
				printl(f"plex.tv attempt {attempt + 1} failed after {getMilliseconds(begin)}: {e}", self, "W")
			except Exception as e:
				lastException = e
				printl(f"plex.tv unexpected error: {e}", self, "W")
				break

		if response is None:
			self.lastError = _("Could not reach plex.tv:\n%s\n\nTip: use an IP connection with an Access Token instead.") % lastException
			return False

		response = response.decode("utf-8", "replace")
		printl(response, self, "D")

		try:
			tree = etree.fromstring(response)
		except etree.ParseError:
			self.lastError = _("The answer of plex.tv can not be read:\n%s") % response[:ERROR_LENGTH]

			return False

		if tree.tag == "errors":  # a token that is not valid any more, for example
			self.lastError = " ".join(" ".join(tree.itertext()).split()) or None

		return tree

	def prepareRequest(self):
		# whatever comes of it: the server may not ask for a token at home
		self.signIn()

	def getRequestHeaders(self, server):
		return {**(self.get_hTokenForServer(server) or {}), **getPlexHeader(self.g_sessionID)}

	def getXmlTreeFromUrl(self, url):
		self.lastError = None  # of a request before, see getLastErrorMessage()
		return self.readXml(self.doRequest(url), url)

	def readXml(self, html, url):
		try:
			return etree.fromstring(html)
		except Exception as e:
			printl(f"no parseable xml payload from {url}", self, "W")
			printl(f"parse error: {e}", self, "D")
			printl(f"payload was: {html[:300] if html else html}", self, "D")

			return self.getFakeXml()

	def getXmlTreeFromUrlPaged(self, url, pageSize=200, limit=None):
		"""
		Fetch a container page by page using the X-Plex-Container-Start/Size
		headers and merge all children into one tree. Servers that ignore
		paging (no totalSize in the answer) are handled with one request.

		@param limit: only the first ones, in one request
		"""
		printl(f"url: {url}", self, "D")

		self.lastError = None  # of a request before, see getLastErrorMessage()
		mergedTree = None
		start = 0
		pageSize = limit or pageSize

		while True:
			pagingHeaders = {
				"X-Plex-Container-Start": str(start),
				"X-Plex-Container-Size": str(pageSize),
			}
			html = self.doRequest(url, extraHeaders=pagingHeaders)
			if not html and start:
				html = self.doRequest(url, extraHeaders=pagingHeaders)  # one hiccup is not to cost all the pages before
				if html:
					self.lastError = None

			try:
				tree = etree.fromstring(html)
			except Exception as e:
				printl(f"no parseable xml payload at offset {start} from {url}", self, "W")
				printl(f"parse error: {e}", self, "D")
				# half a library would look like all of it, and be saved as such
				mergedTree = None
				break

			if mergedTree is None:
				mergedTree = tree
			else:
				mergedTree.extend(list(tree))

			pageItemCount = len(tree)
			totalSize = tree.get("totalSize")

			if limit or totalSize is None:
				# server ignored the paging headers and answered everything
				break

			start += pageSize

			if pageItemCount == 0 or start >= int(totalSize):
				break

		if mergedTree is None:
			return self.getFakeXml()

		mergedTree.set("size", str(len(mergedTree)))

		printl(f"merged {len(mergedTree)} children", self, "D")
		return mergedTree

	def getFakeXml(self):
		return etree.Element("xml")

	def getTextFromTag(self, entry, tagName):
		return " / ".join(x.get("tag") for x in entry.iterfind(tagName) if x.get("tag"))

	def getImage(self, data, server, myType):
		"""@return: address of a picture of the title, "" if there is none"""
		image = data.get(myType, "").split("?t")[0]
		if image.startswith("/"):
			image = self.photoTranscode(server, f"http://localhost:32400{image}")
		return image if image.startswith("http") else ""

	def photoTranscode(self, server, url, width=999, height=999):
		return relays.getUrl(self.getContentUrl(server, f"/photo/:/transcode?url={quote_plus(url)}&width={width}&height={height}"))

	def buildContextMenu(self, url, ratingKey, server):
		# whichever list of the section it is, a genre or the last added too
		base, found, rest = url.partition("/library/sections/")
		if found:
			url = f"{base}{found}{rest.split('/')[0].split('?')[0]}/refresh"

		title = f"key={ratingKey}&identifier=com.plexapp.plugins.library"
		return {
			"libraryRefreshURL": url.split("?")[0],
			"unwatchURL": f"{self.http}://{server}/:/unscrobble?{title}",
			"watchedURL": f"{self.http}://{server}/:/scrobble?{title}"
		}

	def setCapability(self):
		"""What a server is told that has to transcode."""
		if self.g_transcode == "true":
			videoDecoders = ",".join(f"{x}{{profile:high&resolution:1080&level:51}}" for x in ("mpeg2video", "mpeg4", "mpeg1video", "mp4", "h264"))
			# dts is not running for some reason
			self.g_capability = quote_plus(f"protocols=http-video;videoDecoders={videoDecoders};audioDecoders=mp3,aac")

			printl(f"Plex Client Capability = {self.g_capability}", self, "I")

	def get_hTokenForServer(self, server):
		return self.g_myplex_accessTokenDict.get(server, {}).get("hToken")

	def get_aTokenForServer(self, server):
		return self.g_myplex_accessTokenDict.get(server, {}).get("aToken")

	def get_rawTokenForServer(self, server):
		return self.g_myplex_accessTokenDict.get(server, {}).get("rawToken")

	def appendTokenToUrl(self, url, server=None):
		"""
		Append X-Plex-Token to a playback URL (idempotent). Media players
		fetch these URLs without our auth headers, so the token has to be
		part of the URL itself.
		"""
		if not url:
			return url

		url = relays.getUrl(url)
		return self.appendToUrl(url, "X-Plex-Token", self.get_rawTokenForServer(self.getServerFromURL(url) if server is None else server))

	def appendSessionToUrl(self, url):
		"""Append X-Plex-Session-Identifier to a playback URL (idempotent).

		The media player fetches the URL on its own, without our headers,
		so this has to travel in the URL for the server to recognise the
		stream as part of the session the timeline reports talk about.
		"""
		return self.appendToUrl(url, "X-Plex-Session-Identifier", self.g_playSessionID) if url else url

	def getTranscodeProfileExtra(self):
		"""Client-profile directive asking the PMS to encode to HEVC.

		Plex has no videoCodec URL parameter - the output codec is negotiated
		through the client profile, so this goes out as X-Plex-Client-Profile-
		Extra on the request that starts the session. `protocol=` is
		mandatory: without it the server drops the directive ("ClientProfile
		Extra: missing protocol parameter") and quietly encodes H.264.

		Returns None for H.264, i.e. leave the server's own profile alone.
		"""
		if self.getTranscodeVideoCodec() != "hevc":
			return None

		return "append-transcode-target-codec(type=videoProfile&context=streaming&protocol=hls&videoCodec=hevc)"

	def getAddressOfSource(self, url):
		return super().getAddressOfSource(url) if "/library/parts/" in url else ""  # a trailer from the internet is no file of the server

	def transcode(self, myID, url, soundOnly=False):
		server = self.getServerFromURL(url)

		printl(f"Using preferred transcoding server: {server}", self, "I")

		filename = '/'.join(url.split('/')[3:])

		# the transcode has to run under the same id the timeline reports
		# talk about, otherwise the server sees a stream under one identity
		# and progress under another, and shows neither in its dashboard.
		session = self.g_playSessionID or self.g_sessionID

		transcode = []
		if soundOnly or self.g_serverConfig.universalTranscoder.value:
			videoQuality, videoResolution, maxVideoBitrate = self.getUniversalTranscoderSettings()
			if soundOnly:
				videoQuality, videoResolution, maxVideoBitrate = "100", "3840x2160", "200000"
			printl("Setting up HTTP Stream with universal transcoder", self, "I")
			streamPath = "video/:/transcode/universal"
			transcode.append(f"path={quote_plus(f'http://127.0.0.1:32400/library/metadata/{myID}')}")
			transcode.append(f"session={session}")
			transcode.append("protocol=hls")
			transcode.append("offset=0")
			transcode.append("3g=0")
			transcode.append("directPlay=0")
			transcode.append(f"directStream={int(soundOnly)}")  # 1 leaves the picture as it is
			transcode.append(f"videoQuality={videoQuality}")
			transcode.append(f"videoResolution={videoResolution}")
			transcode.append(f"maxVideoBitrate={maxVideoBitrate}")
			transcode.append("subtitleSize=100")
			transcode.append("audioBoost=100")
			transcode.append("waitForSegments=1")

			# without mediaIndex the PMS transcodes the FIRST version of the
			# item no matter which one was chosen in the dialog
			if self.g_selectedMediaIndex is not None:
				transcode.append(f"mediaIndex={self.g_selectedMediaIndex}")
				transcode.append("partIndex=0")
		else:
			printl("Setting up HTTP Stream", self, "I")
			streamPath = "video/:/transcode/segmented"
			transcode.append("identifier=com.plexapp.plugins.library")
			transcode.append(f"ratingKey={myID}")
			transcode.append("offset=0")
			transcode.append(f"quality={self.serverConfig_quality}")
			transcode.append(f"session={session}")
			transcode.append(f"secondsPerSegment={self.g_serverConfig.segments.value}")
			transcode.append(f"url={quote_plus('http://127.0.0.1:32400/')}{quote_plus(filename)}")
			transcode.append(f"key={quote_plus('http://127.0.0.1:32400/library/metadata/')}{myID}")
			transcode.append("3g=0")
			transcode.append("httpCookies=")
			transcode.append("userAgent=")

		streamURL = relays.getUrl(self.getContentUrl(server, f"/{streamPath}/start.m3u8?{'&'.join(transcode)}"))
		printl(f"Encoded HTTP Stream URL: {streamURL}", self, "I")

		# prefetch the master playlist: the PMS spins up the transcode
		# session and answers with the media playlist location(s)
		req = Request(self.appendTokenToUrl(streamURL, server), headers=getPlexHeader(self.g_sessionID))
		if self.g_capability:
			req.add_header('X-Plex-Client-Capabilities', self.g_capability)

		# this request is what opens the transcode: carrying the session id
		# is what lets the server file it under the playback the timeline
		# reports are about, instead of an anonymous transcode
		if self.g_playSessionID:
			req.add_header("X-Plex-Session-Identifier", str(self.g_playSessionID))

		# ask for HEVC when the user enabled it: this request is the one that
		# spins the session up, so the profile has to travel with it
		profileExtra = SOUND_ONLY_PROFILE if soundOnly else self.getTranscodeProfileExtra()
		if profileExtra:
			printl(f"profile for the transcoder: {profileExtra}", self, "I")
			req.add_header("X-Plex-Client-Profile-Name", "generic")
			req.add_header("X-Plex-Client-Profile-Extra", profileExtra)

		rawToken = self.get_rawTokenForServer(server)
		if rawToken:
			req.add_header("X-Plex-Token", rawToken)

		urls = []
		try:
			with urlopen(req, timeout=30, context=getSslContext(server)) as resp:
				payload = resp.read()

			for line in payload.decode("utf-8", "replace").splitlines():
				line = line.strip()
				if not line or line.startswith('#'):
					continue

				absoluteUrl = urljoin(streamURL, line)

				urls.append(absoluteUrl)
				printl(f"Got: {absoluteUrl}", self, "I")

		except Exception as e:
			printl(f"master playlist prefetch failed: {e}", self, "W")

		if urls:
			fullURL = urls.pop()
		else:
			# hand the master playlist itself to the player;
			# GStreamer's hlsdemux resolves it on its own
			fullURL = streamURL

		fullURL = self.appendTokenToUrl(fullURL, server)

		printl(f"Transcoded media location URL {fullURL}", self, "I")

		return fullURL
