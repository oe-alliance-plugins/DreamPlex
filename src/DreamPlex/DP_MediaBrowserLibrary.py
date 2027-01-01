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
from json import dumps, loads
from threading import Lock
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from Components.config import config

from . import __version__, _
from .DP_MediaBrowserExtras import MediaBrowserExtras
from .DP_MediaBrowserPlayback import MediaBrowserPlayback
from .DP_MediaLibrary import MediaLibrary
from .DP_MenuEntries import getPlugin, Plugin
from .DPH_Common import callOnMainLoop, printl2 as printl


class MediaBrowserLibrary(MediaBrowserPlayback, MediaLibrary):
	"""
	The library of a Jellyfin or an Emby server. Both come from the same
	program and still have most of their requests in common; where they differ
	is in getUserPath() and in the few places that ask isEmby. The answers
	become the rows and the dicts that PlexLibrary makes of those of Plex.

	A request that the screens hand to send() is (method, path, body).
	"""

	CLIENT, VERSION = "DreamPlex", __version__
	PAGE_SIZE = 200
	TICKS = 10000  # in a millisecond

	# what a title is called at the server: here
	TYPES = {
		"Movie": "movie", "Video": "movie", "MusicVideo": "movie", "Trailer": "clip", "Episode": "episode", "Audio": "track",
		"Series": "show", "Season": "season", "MusicAlbum": "album", "MusicArtist": "artist", "BoxSet": "collection", "Playlist": "playlist"
	}
	NEXT_VIEWS = {"artist": "ShowAlbums", "album": "ShowTracks", "show": "ShowSeasons", "season": "ShowEpisodes"}

	# kind of a library at the server: the one here, what is in it, and what "New" is made of
	SECTIONS = {
		"movies": ("movie", "Movie", "Movie"),
		"musicvideos": ("movie", "MusicVideo", "MusicVideo"),
		"homevideos": ("movie", "Video,Movie", "Video,Movie"),
		"tvshows": ("show", "Series", "Episode"),
		"music": ("artist", "MusicArtist", "MusicAlbum"),
		"": ("movie", "Movie,Series,Video", "Movie,Episode,Video")  # films and shows together
	}

	# the lists are read often, so only what they show. Who plays in a film takes the server long
	LIST_FIELDS = "Overview,Genres,Studios,MediaSources,SortName,OfficialRating,CommunityRating,ProductionYear,Taglines,RecursiveItemCount,ChildCount,ParentId"
	TITLE_FIELDS = f"{LIST_FIELDS},People,ProductionLocations,OriginalTitle,Chapters,DateCreated"

	# one level of the folders. A folder may hold photos too, those have a list of their own
	FOLDER_VALUES = {"SortBy": "IsFolder,SortName", "ExcludeItemTypes": "Photo"}

	ON_DECK, NEW = "/DreamPlex/onDeck", "/DreamPlex/recentlyAdded"  # lists of several requests, no server knows these

	machineIdentifier = None

	def __init__(self, serverConfig):
		super().__init__(serverConfig)
		self.isEmby = serverConfig.serverKind.value == "emby"
		self.signInLock = Lock()
		self.g_sectionCache = {}  # the lists are not saved, the servers do not say when one has changed

		# "https://my.server/jellyfin" may be typed in as it is in the browser
		host, x, path = self.g_host.split("://", 1)[-1].partition("/")
		self.g_host = host.partition(":")[0]
		self.basePath = f"/{path.strip('/')}" if path.strip("/") else ""
		if self.isEmby and not self.basePath.endswith("/emby"):
			self.basePath += "/emby"
		self.g_currentServer = f"{self.g_host}:{self.serverConfig_port}"

		self.userName = str(serverConfig.userName.value).strip()
		self.userId = self.token = ""
		apiKey = str(serverConfig.accessToken.value).strip()
		if apiKey:
			self.token = apiKey
		elif serverConfig.userTokenOwner.value == self.getTokenOwner():
			self.token, self.userId = str(serverConfig.userToken.value), str(serverConfig.userId.value)
		self.chosenTracks = {}  # id of a title: {"2": the sound, "3": the subtitles}, the servers do not keep this. See chooseTrack()
		self.trackNames = {}  # (id of a title with its version, index): name, see getTracksOf()
		self.reported = set()

	def createExtras(self):
		return MediaBrowserExtras(self)

	def getName(self):
		return "Emby" if self.isEmby else "Jellyfin"

	# sign in

	def getTokenOwner(self):
		"""The stored token is only for this user at this server."""
		return f"{self.g_serverConfig.serverKind.value} {self.g_currentServer}{self.basePath} {self.userName.lower()}"

	def getAuthorization(self, token=""):
		def clean(text):
			return quote(str(text), safe=" .-_")

		name = clean(config.plugins.dreamplex.boxName.value) or self.CLIENT
		text = f'MediaBrowser Client="{self.CLIENT}", Device="{name}", DeviceId="{self.g_sessionID}", Version="{self.VERSION}"'
		return f'{text}, Token="{token}"' if token else text

	def getHeadersWithToken(self, token):
		headers = {"Accept": "application/json"}
		if self.isEmby:
			headers["X-Emby-Authorization"] = self.getAuthorization()
			if token:
				headers["X-Emby-Token"] = token
		else:
			headers["Authorization"] = self.getAuthorization(token)
		return headers

	def getRequestHeaders(self, server):
		return self.getHeadersWithToken(self.token) if server == self.g_currentServer else {}

	def get_hTokenForServer(self, server):
		return self.getRequestHeaders(server) if server else {}

	def signIn(self, again=False):
		"""
		Never on the main loop. The requests do it by themselves.
		@param again: the server did not take the token
		"""
		with self.signInLock:
			if again == self.token or not self.token or not self.userId:
				if self.token and again != self.token:
					self.findUser()
				elif self.g_serverConfig.accessToken.value.strip():
					self.lastError = _("The server does not take the API key.")
				elif self.userName:
					self.askForToken()
				else:
					self.lastError = _("Enter the name and the password of a user in the settings of the server.")

	def askForToken(self, password=None):
		"""@param password: None for the one of the settings"""
		self.token = self.userId = ""
		body = dumps({"Username": self.userName, "Pw": self.g_serverConfig.userPassword.value if password is None else password})
		status, answer = self.request(self.getContentUrl(None, "/Users/AuthenticateByName"), "POST", {"Content-Type": "application/json"}, body)
		if status in (400, 401, 403):
			self.lastError = _("The server does not take the name or the password of the user.")
		self.takeAccount(self.read(answer))

	def takeAccount(self, account):
		"""@param account: what the server answers to a sign in. @return: whether there is a token now"""
		token, user = account.get("AccessToken"), account.get("User") or {}
		if token and user.get("Id"):
			self.token, self.userId = token, user["Id"]
			self.lastError = None
			if not self.userName:
				self.userName = user.get("Name") or ""
			callOnMainLoop(self.storeToken, token, user["Id"], self.userName, self.getTokenOwner())
		return bool(token)

	def storeToken(self, token, userId, userName, owner):
		settings = self.g_serverConfig
		for item, value in ((settings.userToken, token), (settings.userId, userId), (settings.userTokenOwner, owner), (settings.userName, userName)):
			item.value = value
			item.save()

	def findUser(self):
		"""An API key belongs to no user, but what is watched does. Without a name it is the first one."""
		users = self.read(self.request(self.getContentUrl(None, "/Users"))[1], [])
		name = self.userName.lower()
		user = next((x for x in users if not name or x.get("Name", "").lower() == name), None)
		if user:
			self.userId = user["Id"]
		elif users:
			self.lastError = _("The server knows no user of the name %s.") % self.userName

	def checkAccount(self):
		"""When the settings are saved. @return: whether the server answers this user"""
		self.lastError = None
		if self.userName and self.g_serverConfig.userPassword.value and not self.g_serverConfig.accessToken.value.strip():
			with self.signInLock:  # the password may be a new one
				self.askForToken()
		return bool((not self.lastError) and (self.getViews() or not self.lastError))

	# requests

	def getContentUrl(self, address, path):
		"""@param address: not used, there is only the one server"""
		return path if "://" in path else f"{self.http}://{self.g_currentServer}{self.basePath}{path}"

	def getAddress(self, server, path):
		return self.getContentUrl(server, path)

	def getUserPath(self, path):
		"""@param path: as Emby has it below /Users/<id>. Jellyfin has these without the user, who goes behind"""
		if self.isEmby:
			return f"/Users/{self.userId}{path}"
		for old, new in (("/Items/Resume", "/UserItems/Resume"), ("/Views", "/UserViews"), ("/PlayedItems/", "/UserPlayedItems/"), ("/FavoriteItems/", "/UserFavoriteItems/")):
			if path.startswith(old):
				path = new + path[len(old):]
				break
		return f"{path}?userId={self.userId}"

	def getUrl(self, path, **values):
		"""@param values: go behind the address, those without a value are left out"""
		values = {x: y for x, y in values.items() if y not in (None, "")}
		if values:
			path += f"{'&' if '?' in path else '?'}{urlencode(values, safe=',')}"
		return self.getContentUrl(None, path)

	def getItemsUrl(self, **values):
		return self.getUrl(self.getUserPath("/Items"), **values)

	def doRequest(self, url, myType="GET", extraHeaders=None, body=None):
		if not self.token or not self.userId:
			self.signIn()
		if not self.token or not self.userId:
			return False
		token = self.token
		status, answer = self.request(url, myType, extraHeaders, body)
		if status == 401:  # signed out at the server, or the password was changed
			self.signIn(again=token)
			if self.token and self.token != token:
				self.lastError = None
				answer = self.request(url, myType, extraHeaders, body)[1]
		return answer

	def read(self, answer, default=None):
		"""@return: what the text of an answer holds, and of the same kind as default"""
		default = {} if default is None else default
		result = default
		if answer:
			try:
				result = loads(answer)
			except ValueError as e:
				printl(f"no json: {e}: {answer[:100]}", self, "W")
				self.lastError = _("The answer is not one of %s, check the address and the kind of the server.") % self.getName()
		return result if isinstance(result, type(default)) else default

	def ask(self, path, **values):
		"""@return: the dict of an answer, {} without one. Then lastError tells why"""
		self.lastError = None
		if not self.userId:
			self.signIn()  # the path has the user in it
		return self.read(self.doRequest(self.getUrl(path() if callable(path) else path, **values)))

	def send(self, request):
		method, path, body = request
		headers = {"Content-Type": "application/json"} if body is not None else {}
		return self.doRequest(self.getContentUrl(None, path), method, headers, dumps(body) if body is not None else None)

	def getItems(self, url, limit=None):
		"""
		Page by page.
		@param limit: only the first ones, in one request
		@return: list of dict, None if a page is missing: half a library would look like all of it
		"""
		self.lastError = None
		items, start, size = [], 0, limit or self.PAGE_SIZE
		hasPages = "Limit=" not in url
		while True:
			address = f"{url}{'&' if '?' in url else '?'}StartIndex={start}&Limit={size}" if hasPages else url
			answer = self.doRequest(address) or (start and self.doRequest(address))  # one hiccup is not to cost all the pages before
			if not answer:
				return None
			answer = self.read(answer, None) or self.read(answer, [])
			if isinstance(answer, list):  # the newest titles come without a number
				return answer
			page = answer.get("Items") or []
			items += page
			start += size
			if limit or not hasPages or not page or start >= int(answer.get("TotalRecordCount") or 0):
				return items

	def getServerSectionPaths(self):
		"""@return: the folders of the server for the network drives. It tells them only to an administrator"""
		folders = self.read(self.doRequest(self.getUrl("/Library/VirtualFolders")), [])
		return self.joinPaths([y for x in folders for y in x.get("Locations") or []])

	# the menu of the server

	def getMenuOfServer(self, address=None):
		mixed = getPlugin("mixed", Plugin.MENU_MIXED)
		return [
			(_("Search everywhere"), mixed, "mixedEntry", {"address": self.g_currentServer, "special": "search", "hasPromptTag": True}),
			(_("Favourites"), mixed, "mixedEntry", {"address": self.g_currentServer, "special": "watchlist"})
		]

	def isAddressKnown(self):
		return True

	def getViews(self):
		"""@return: list of (id, name, kind at the server) of the libraries this user sees"""
		answer = self.ask(lambda: self.getUserPath("/Views"))
		return [(x["Id"], x.get("Name") or "", x.get("CollectionType") or "") for x in answer.get("Items") or []]

	def getAllSections(self, myFilter=None, serverFilterActive=False):
		"""@param myFilter: "movies", "tvshow", "music" or "pictures" for the libraries of one kind"""
		rows = []
		for number, name, kind in self.getViews():
			if kind == "homevideos":
				if self.count(number, "Photo"):
					rows.append(self.getSectionRow(number, name, "photo", "Photo", "Photo"))
				if self.count(number, "Video,Movie"):
					rows.append(self.getSectionRow(number, name, *self.SECTIONS[kind]))
			elif kind == "photos":
				rows.append(self.getSectionRow(number, name, "photo", "Photo", "Photo"))
			elif kind in self.SECTIONS:
				rows.append(self.getSectionRow(number, name, *self.SECTIONS[kind]))
			else:  # collections and playlists have rows of their own, books and live TV are nothing for here
				printl(f"left out, a library of the kind {kind}", self, "I")

		wanted = {"movies": "movie", "tvshow": "show", "music": "artist", "pictures": "photo"}.get(myFilter)
		rows = [x for x in rows if wanted in (None, x[3]["type"])]
		if not rows:
			self.lastError = self.lastError or _("No data in this section!")
			return []

		if myFilter != "pictures":
			mixed = getPlugin("mixed", Plugin.MENU_MIXED)
			rows[:0] = [(name, mixed, "mixedEntry", {
				"contentUrl": self.getContentUrl(None, path),
				"type": "movie",
				"currentViewMode": "movie",
				"nextViewMode": "mixed"
			}) for name, path in ((_("On Deck"), self.ON_DECK), (_("New"), self.NEW))]
			rows.append((_("Playlists"), Plugin.MENU_FILTER, "showFilter", {"type": "playlist", "contentUrl": self.getItemsUrl(IncludeItemTypes="Playlist", Recursive="true", SortBy="SortName")}))
			if myFilter is None:
				rows += self.getMenuOfServer()
		return rows

	def count(self, parentId, types):
		return int(self.ask(self.getUserPath("/Items"), ParentId=parentId, IncludeItemTypes=types, Recursive="true", Limit=1).get("TotalRecordCount") or 0)

	def getSectionRow(self, number, name, kind, types, newTypes):
		data = {
			"key": number, "uuid": f"{number}{kind if kind == 'photo' else ''}", "title": name, "type": kind, "types": types, "newTypes": newTypes, "parentId": number,
			"address": self.g_currentServer, "path": f"/sections/{number}", "isSectionRoot": True
		}
		if kind == "photo":
			data["contentUrl"] = self.getItemsUrl(ParentId=number, SortBy="IsFolder,SortName")
			return name, getPlugin("pictures", Plugin.MENU_PICTURES), "pictureEntry", data
		data["contentUrl"] = self.getListUrl(data)
		x, pluginId, menu, entryType = self.SECTION_KINDS[kind]
		hasFilter = self.g_useFilterSections or kind == "artist"  # music is always shown with its filters
		return name, Plugin.MENU_FILTER if hasFilter else getPlugin(pluginId, menu), entryType, data

	def getListUrl(self, data, **values):
		"""@param data: of the row of a library. @return: address of what is in it"""
		values = {"ParentId": data["parentId"], "Recursive": "true", "SortBy": "SortName", "Fields": self.LIST_FIELDS, **values}
		if data["type"] == "artist" and "IncludeItemTypes" not in values:
			return self.getUrl("/Artists/AlbumArtists", UserId=self.userId, **values)
		return self.getItemsUrl(**{"IncludeItemTypes": data["types"], **values})

	# the menu of a library

	def getSectionFilter(self, incomingEntryData):
		data = incomingEntryData
		if data.get("type") == "playlist":
			return self.getPlaylists(data["contentUrl"])

		name = data.get("localMenu")
		if name in ("moreFilters", "sortedBy"):
			menu = self.getLocalMenu(name, data)
		elif name:
			menu = self.getValues(name, data)
			if not menu:
				self.lastError = self.lastError or _("No data in this section!")
		else:
			menu = self.getMainFilters(data)

		x, pluginId, pluginMenu, entryType = self.SECTION_KINDS[data["type"]]
		rows = []
		for title, key, values, more in menu:
			entryData = {**{x: data[x] for x in ("type", "types", "newTypes", "parentId")}, "title": title, "key": key, "hasSecondaryTag": values is None, "hasPromptTag": key == "search", "synthesized": True, **more}
			if values is None:  # the next step is a menu too
				rows.append((title, Plugin.MENU_FILTER, "showFilter", {**entryData, "localMenu": key, "contentUrl": f"{data['contentUrl'].partition('#')[0]}#{key}"}))
			else:
				rows.append((title, getPlugin(pluginId, pluginMenu), entryType, {**entryData, "contentUrl": self.getListUrl(data, **values)}))
		return rows

	def getMainFilters(self, data):
		"""@return: list of (title, key, what goes into the address or None for a menu, more for the row)"""
		new = {"SortBy": "DateCreated,SortName", "SortOrder": "Descending", "IncludeItemTypes": data["newTypes"], "Limit": 100}
		if data["type"] == "artist":
			return [
				(_("All Artists"), "all", {}, {}),
				(_("Recently Added"), "recentlyAdded", new, {"nextViewMode": "ShowAlbums", "currentViewMode": "ShowAlbums"}),
				(_("By Genre"), "genre", None, {}),
				(_("Search..."), "search", {}, {})
			]
		menu = [
			(self.getNameOfAll(data["type"]), "all", {}, {}),
			(_("Unwatched"), "unwatched", {"Filters": "IsUnplayed"}, {}),
			(_("Recently Added"), "recentlyAdded", new, {}),
			(_("Collections"), "collections", None, {}),
			(_("By Genre"), "genre", None, {}),
			(_("By Year"), "year", None, {}),
			(_("More filters..."), "moreFilters", None, {}),
			(_("Sorted by..."), "sortedBy", None, {}),
			(_("Search..."), "search", {}, {})
		]
		if data["type"] == "movie":
			menu.insert(3, (_("Recently Released"), "newest", {"SortBy": "PremiereDate,SortName", "SortOrder": "Descending"}, {}))
			menu.insert(7, (_("By Decade"), "decade", None, {}))
			menu.insert(8, (_("By Folder"), "folder", {**self.FOLDER_VALUES, "Recursive": "", "IncludeItemTypes": ""}, {}))
		return menu

	def getLocalMenu(self, name, data):
		if name == "sortedBy":
			menu = [
				(_("Recently watched"), "DatePlayed", "Descending"),
				(_("Rating"), "CommunityRating", "Descending"),
				(_("Date of release, newest first"), "PremiereDate", "Descending"),
				(_("Date of release, oldest first"), "PremiereDate", "Ascending"),
				(_("Date added"), "DateCreated", "Descending"),
				(_("Random"), "Random", "Ascending")
			]
			if data["type"] == "movie":
				menu.insert(4, (_("Duration"), "Runtime", "Ascending"))
			return [(title, f"{key}{order}", {"SortBy": f"{key},SortName", "SortOrder": order}, {}) for title, key, order in menu]
		menu = [(_("By Age Rating"), "contentRating", None, {}), (_("By Studio"), "studio", None, {}), (_("Favourites"), "favorites", {"Filters": "IsFavorite"}, {})]
		if data["type"] == "movie":
			menu.append((_("Partly watched"), "inProgress", {"Filters": "IsResumable"}, {}))
			menu.append(("4K", "4k", {"Is4K": "true"}, {}))
		return menu

	def getValues(self, name, data):
		"""What a library can be filtered by, in the form of getMainFilters()."""
		common = {"ParentId": data["parentId"], "IncludeItemTypes": data["types"], "UserId": self.userId, "Recursive": "true"}
		if name == "collections":
			items = self.getItems(self.getItemsUrl(IncludeItemTypes="BoxSet", Recursive="true", SortBy="SortName")) or []
			return [(x.get("Name") or "", x["Id"], {"ParentId": x["Id"], "Recursive": "", "IncludeItemTypes": data["types"]}, {}) for x in items]
		if name in ("genre", "studio"):
			path, key = ("/Genres", "GenreIds") if name == "genre" else ("/Studios", "StudioIds")
			items = self.getItems(self.getUrl(path, SortBy="SortName", **common)) or []
			return [(x.get("Name") or "", x["Id"], {key: x["Id"]}, {}) for x in items]
		if name == "contentRating":
			if self.isEmby:
				found = [x.get("Name") for x in self.getItems(self.getUrl("/OfficialRatings", **common)) or []]
			else:
				found = self.ask("/Items/Filters", **common).get("OfficialRatings") or []
			return [(x, x, {"OfficialRatings": x}, {}) for x in found if x]
		years = [int(x["Name"]) for x in self.getItems(self.getUrl("/Years", SortBy="SortName", SortOrder="Descending", **common)) or [] if str(x.get("Name")).isdigit()]
		if name == "decade":
			decades = sorted({x // 10 * 10 for x in years}, reverse=True)
			return [(f"{x}s", str(x), {"Years": ",".join(str(y) for y in years if y // 10 * 10 == x)}, {}) for x in decades]
		return [(str(x), str(x), {"Years": x}, {}) for x in sorted(years, reverse=True)]

	def getPlaylists(self, contentUrl):
		"""Playlists of all libraries, each opens as a mixed list or as tracks."""
		rows = []
		for item in self.getItems(contentUrl) or []:
			isMusic = item.get("MediaType") == "Audio"
			data = {
				"title": item.get("Name") or "", "key": "playlist", "type": "artist" if isMusic else "movie",
				"contentUrl": self.getUrl(f"/Playlists/{item['Id']}/Items", UserId=self.userId, Fields=self.LIST_FIELDS),
				"nextViewMode": "ShowTracks" if isMusic else "mixed",
				"currentViewMode": "ShowTracks" if isMusic else "movie"
			}
			plugin = getPlugin("music", Plugin.MENU_MUSIC) if isMusic else getPlugin("mixed", Plugin.MENU_MIXED)
			rows.append((data["title"], plugin, "musicEntry" if isMusic else "mixedEntry", data))
		if not rows:
			self.lastError = self.lastError or _("There is no playlist on this server.")
		return rows

	def addSearch(self, contentUrl, text):
		return f"{contentUrl}&SearchTerm={text}"

	def getListOfSection(self, contentUrl, name):
		if name == "albums":
			parentId = parse_qs(urlsplit(contentUrl).query).get("ParentId", [""])[0]
			contentUrl = self.getItemsUrl(ParentId=parentId, Recursive="true", IncludeItemTypes="MusicAlbum", SortBy="SortName", Fields=self.LIST_FIELDS)
		return contentUrl

	# the lists

	def getRows(self, url, nextViewMode, currentViewMode, switchMedias=False, limit=None):
		"""@return: rows, header. The rows have the form of those of PlexLibrary"""
		path = urlsplit(url).path
		if path.endswith(self.ON_DECK):
			items = self.getOnDeck(limit)
		elif path.endswith(self.NEW):
			items = self.getLatest(limit)
		else:
			items = self.getItems(url, limit)
			if items and "IsFolder" in parse_qs(urlsplit(url).query).get("SortBy", [""])[0]:
				items = self.sortFolder(items)
		return self.getRowsOfItems(items or [], nextViewMode, currentViewMode, switchMedias)

	def sortFolder(self, items):
		"""
		Folders first, the servers do not agree on that, then by name. Seasons,
		episodes and tracks keep the order of the server.
		"""
		def getKey(item):
			return not item.get("IsFolder"), self.getNameKey(item.get("Name") or "") if byName else []

		byName = all(x.get("Type") in ("Folder", "Movie", "Video", "MusicVideo") for x in items)
		return sorted(items, key=getKey)

	def getRowsOfItems(self, items, nextViewMode, currentViewMode, switchMedias=False):
		rows = [self.getRow(x, nextViewMode, currentViewMode, switchMedias) for x in items if x.get("Id")]
		first = items[0] if items else {}
		if first.get("Type") == "Season":
			header = {"title2": first.get("SeriesName") or ""}
		else:
			header = {"title1": first.get("SeriesName") or first.get("AlbumArtist") or "", "title2": first.get("SeasonName") or first.get("Album") or ""}
		return rows, header if rows else {}

	def getRow(self, item, nextViewMode, currentViewMode, switchMedias=False):
		data = self.getEntryData(item, switchMedias)
		data["currentViewMode"] = currentViewMode
		kind = data["type"]
		if kind in ("movie", "episode", "clip", "track"):
			data["tagType"] = "Track" if kind == "track" else "Video"
			data["nextViewMode"] = "play"
			data["mediaDataArr"] = self.getMediaData(item)
			viewState = self.getViewStatefromViewCount(data)
		else:
			isMixed = nextViewMode in ("play", "ShowTracks")  # films, and what is no film opens as one more list
			data["tagType"] = "Directory" if isMixed or kind not in ("show", "season") else {"show": "Show", "season": "Episodes"}[kind]
			data["nextViewMode"] = {"album": "ShowTracks", "season": "ShowEpisodes"}.get(kind, "ShowDirectory") if isMixed else self.NEXT_VIEWS.get(kind, nextViewMode)
			viewState = self.getViewStateForShowEntry(data) if kind in ("show", "season") else None
			if kind == "season" and isMixed and data.get("parentTitle"):
				# TRANSLATORS: name of the show and number of its season
				data["title"] = _("%s - Season %s") % (data["parentTitle"], data.get("index", ""))
		return self.getFullListEntry(data, "", viewState)

	def getEntryData(self, item, switchMedias=False):
		"""@return: dict with the names that Plex has for these things. All are texts, times are milliseconds"""
		def text(value):
			return "" if value is None else str(value)

		def names(values):
			return " / ".join(str(x) for x in values or [] if x)

		def people(kind):
			return names(x.get("Name") for x in item.get("People") or [] if x.get("Type") == kind)

		number, user = item["Id"], item.get("UserData") or {}
		kind = self.TYPES.get(item.get("Type"), "Folder")
		data = {
			"type": kind, "ratingKey": number, "server": self.g_currentServer,
			"key": self.getListOfItem(item, kind),
			"title": item.get("Name") or "", "titleSort": item.get("SortName") or item.get("Name") or "",
			"summary": item.get("Overview") or "", "tagline": ((item.get("Taglines") or [""])[0]) or "",
			"year": text(item.get("ProductionYear")), "studio": next((x.get("Name") or "" for x in item.get("Studios") or []), ""),
			"contentRating": item.get("OfficialRating") or "",
			"rating": f"{item['CommunityRating']:.1f}" if item.get("CommunityRating") else "",
			"duration": text((item.get("RunTimeTicks") or 0) // self.TICKS or ""),
			# not how often: a server counts what was stopped after some seconds as well
			"viewCount": "1" if user.get("Played") else "0",
			"viewOffset": text((user.get("PlaybackPositionTicks") or 0) // self.TICKS),
			"genre": names(item.get("Genres")), "director": people("Director"), "cast": people("Actor"), "writer": people("Writer"),
			"country": names(item.get("ProductionLocations")),
			"isFavorite": bool(user.get("IsFavorite"))
		}
		if item.get("OriginalTitle") not in (None, "", item.get("Name")):
			data["originalTitle"] = item["OriginalTitle"]

		if item.get("IndexNumber") is not None:
			data["index"] = str(item["IndexNumber"])
			if kind in ("episode", "track"):
				data["title"] = f"{data['index']}. {data['title']}"
		if item.get("ParentIndexNumber") is not None:
			data["parentIndex"] = str(item["ParentIndexNumber"])

		if kind == "episode":
			data.update({"parentRatingKey": item.get("SeasonId") or "", "parentTitle": item.get("SeasonName") or "", "grandparentRatingKey": item.get("SeriesId") or "", "grandparentTitle": item.get("SeriesName") or ""})
		elif kind == "season":
			data.update({"parentRatingKey": item.get("SeriesId") or "", "parentTitle": item.get("SeriesName") or ""})
		elif kind == "track":
			data.update({"parentRatingKey": item.get("AlbumId") or "", "parentTitle": item.get("Album") or "", "grandparentTitle": item.get("AlbumArtist") or names(item.get("Artists"))})
		elif kind == "album":
			data["parentTitle"] = item.get("AlbumArtist") or ""
			if item.get("ChildCount"):
				data["leafCount"] = str(item["ChildCount"])

		if kind in ("show", "season"):
			count = item.get("RecursiveItemCount") or (item.get("ChildCount") if kind == "season" else None) or 1
			unseen = user.get("UnplayedItemCount")
			unseen = (0 if user.get("Played") else count) if unseen is None else unseen
			data.update({"leafCount": str(count), "viewedLeafCount": str(max(0, count - unseen)), "childCount": text(item.get("ChildCount"))})
		if kind in ("movie", "show"):
			data["theme"] = number  # whether there is one is only known when it is asked for

		for name in ("duration", "year", "rating", "contentRating", "genre", "childCount"):
			if not data.get(name, True):
				del data[name]  # Plex leaves out what it does not know, the views have a text for that

		self.addPictures(data, item, switchMedias)
		return data

	def getListOfItem(self, item, kind):
		"""@return: where the list of what is in it is, "" for a title that is played"""
		number = item["Id"]
		if kind == "show":
			url = self.getUrl(f"/Shows/{number}/Seasons", UserId=self.userId, Fields=self.LIST_FIELDS)
		elif kind == "season":
			url = self.getUrl(f"/Shows/{item.get('SeriesId') or number}/Episodes", UserId=self.userId, SeasonId=number, Fields=self.LIST_FIELDS)
		elif kind == "artist":
			url = self.getItemsUrl(AlbumArtistIds=number, IncludeItemTypes="MusicAlbum", Recursive="true", SortBy="ProductionYear,SortName", Fields=self.LIST_FIELDS)
		elif kind == "album":
			url = self.getItemsUrl(ParentId=number, SortBy="ParentIndexNumber,IndexNumber,SortName", Fields=self.LIST_FIELDS)
		elif kind == "playlist":
			url = self.getUrl(f"/Playlists/{number}/Items", UserId=self.userId, Fields=self.LIST_FIELDS)
		elif kind == "Folder":
			url = self.getItemsUrl(ParentId=number, Fields=self.LIST_FIELDS, **self.FOLDER_VALUES)
		elif kind == "collection":
			url = self.getItemsUrl(ParentId=number, SortBy="SortName", Fields=self.LIST_FIELDS)
		else:
			url = ""
		return url.partition(self.g_currentServer)[2]

	def getMediaData(self, item):
		"""@return: list with a dict for each version of a title"""
		versions = []
		for source in item.get("MediaSources") or []:
			streams = source.get("MediaStreams") or []
			video = next((x for x in streams if x.get("Type") == "Video"), {})
			sounds = [x for x in streams if x.get("Type") == "Audio"]
			sound = next((x for x in sounds if x.get("Index") == source.get("DefaultAudioStreamIndex")), sounds[0] if sounds else {})
			rate = video.get("RealFrameRate") or video.get("AverageFrameRate")
			versions.append({
				"id": str(source.get("Id") or ""),
				"container": source.get("Container") or "",
				"videoCodec": video.get("Codec") or "",
				"videoResolution": self.getResolution(video),
				"width": str(video.get("Width") or ""), "height": str(video.get("Height") or ""),
				"aspectRatio": self.getAspect(video),
				"videoFrameRate": f"{rate:.3f}".rstrip("0").rstrip(".") if rate else "",
				"bitrate": str((source.get("Bitrate") or 0) // 1000 or ""),
				"audioCodec": self.getCodec(sound), "audioProfile": (sound.get("Profile") or "").lower(),
				"audioChannels": str(sound.get("Channels") or ""),
				"Parts": [{"file": source.get("Path") or "", "container": source.get("Container") or "", "size": str(source.get("Size") or "")}]
			})
		return versions

	def getCodec(self, stream):
		"""@return: with the names of Plex, "dca" and not "dts" """
		codec = (stream.get("Codec") or "").lower()
		return "dca" if codec == "dts" else codec

	def getResolution(self, video):
		"""@return: as Plex says it. The width counts too, a wide film has a small height"""
		width, height = video.get("Width") or 0, video.get("Height") or 0
		sizes = ((7000, 4000, "8k"), (3500, 2000, "4k"), (2500, 1400, "1440"), (1800, 1000, "1080"), (1200, 700, "720"), (0, 560, "576"), (1, 1, "480"))
		return next((name for x, y, name in sizes if (x and width >= x) or height >= y), "")

	def getAspect(self, video):
		"""@return: "2.35", from "2.35:1" or "47:20" or the size"""
		first, x, second = str(video.get("AspectRatio") or "").partition(":")
		try:
			ratio = float(first) / float(second or 1)
		except (ValueError, ZeroDivisionError):
			ratio = (video.get("Width") or 0) / (video.get("Height") or 1)
		return f"{ratio:.2f}" if ratio else ""

	# pictures

	def getPictureUrl(self, number, kind, tag="", width=999, height=999):
		"""No token: the servers give pictures to everybody, and the addresses are the names of saved files."""
		return self.getUrl(f"/Items/{number}/Images/{kind}", tag=tag, maxWidth=width, maxHeight=height)

	def addPictures(self, data, item, switchMedias=False):
		"""@param switchMedias: an episode has its picture as "thumb" """
		number, tags = item["Id"], item.get("ImageTags") or {}
		thumb = art = ""
		if tags.get("Primary"):
			thumb = self.getPictureUrl(number, "Primary", tags["Primary"])
		elif item.get("AlbumId") and item.get("AlbumPrimaryImageTag"):
			thumb = self.getPictureUrl(item["AlbumId"], "Primary", item["AlbumPrimaryImageTag"])
		elif item.get("SeriesId") and item.get("SeriesPrimaryImageTag"):
			thumb = self.getPictureUrl(item["SeriesId"], "Primary", item["SeriesPrimaryImageTag"])
		if item.get("BackdropImageTags"):
			art = self.getPictureUrl(number, "Backdrop", item["BackdropImageTags"][0])
		elif item.get("ParentBackdropItemId"):
			art = self.getPictureUrl(item["ParentBackdropItemId"], "Backdrop", (item.get("ParentBackdropImageTags") or [""])[0])
		data["thumb"], data["art"] = (art, thumb) if switchMedias else (thumb, art)
		if item.get("SeriesId") and item.get("SeriesPrimaryImageTag"):
			data["parentThumb"] = self.getPictureUrl(item["SeriesId"], "Primary", item["SeriesPrimaryImageTag"])
		if tags.get("Banner"):
			data["banner"] = self.getPictureUrl(number, "Banner", tags["Banner"])

	def getImage(self, data, server, myType):
		return data.get(myType, "")

	def buildContextMenu(self, url, ratingKey, server):
		path = self.getUserPath(f"/PlayedItems/{ratingKey}")
		return {"libraryRefreshURL": ("POST", "/Library/Refresh", None), "watchedURL": ("POST", path, None), "unwatchURL": ("DELETE", path, None)}

	def getMoviesFromSection(self, url):
		return self.getMixedContentFromSection(url)

	def getMixedContentFromSection(self, url, fromRemotePlayer=False, limit=None):
		return self.getRows(url, "play", "ShowMovies", limit=limit)

	def getMusicByArtist(self, url):
		return self.getRows(url, "ShowAlbums", "ShowArtists")

	def getMusicByAlbum(self, url):
		return self.getRows(url, "ShowTracks", "ShowAlbums")

	def getMusicTracks(self, url):
		return self.getRows(url, "play", "ShowTracks")

	def getShowsFromSection(self, url):
		return self.getRows(url, "ShowSeasons", "ShowShows")

	def getSeasonsOfShow(self, url):
		return self.getRows(url, "ShowEpisodes", "ShowSeasons")

	def getEpisodesOfSeason(self, url, directMode=False):
		return self.getRows(url, "play", "ShowEpisodesDirect" if directMode else "ShowEpisodes", switchMedias=True)

	# single lists

	def getOnDeck(self, limit=None, parentId=None):
		"""What was started, then the next episode of the shows."""
		limit = limit or 50
		started = self.ask(lambda: self.getUserPath("/Items/Resume"), Limit=limit, MediaTypes="Video", Recursive="true", ParentId=parentId, Fields=self.LIST_FIELDS).get("Items") or []
		error = self.lastError
		following = self.ask("/Shows/NextUp", UserId=self.userId, Limit=limit, ParentId=parentId, Fields=self.LIST_FIELDS).get("Items") or []
		known = {x["Id"] for x in started} | {x.get("SeriesId") for x in started if x.get("SeriesId")}
		self.lastError = error or self.lastError
		return (started + [x for x in following if x["Id"] not in known and x.get("SeriesId") not in known])[:limit]

	def getLatest(self, limit=None, parentId=None):
		return self.getItems(self.getItemsUrl(ParentId=parentId, Recursive="true", IncludeItemTypes="Movie,Episode,Video,MusicVideo", SortBy="DateCreated,SortName", SortOrder="Descending", Fields=self.LIST_FIELDS, Limit=limit or 50))

	def getItem(self, ratingKey):
		"""@return: all that the server knows of a title, {} without an answer"""
		return self.ask(lambda: self.getUserPath(f"/Items/{ratingKey}"), Fields=self.TITLE_FIELDS)

	def getTitle(self, server, ratingKey):
		item = self.getItem(ratingKey)
		return self.getRowsOfItems([item] if item else [], "play", "ShowMovies")

	def getSimilar(self, data):
		url = self.getUrl(f"/Items/{data['ratingKey']}/Similar", UserId=self.userId, Limit=30, Fields=self.LIST_FIELDS)
		return self.getMixedContentFromSection(url)

	def getSuggestions(self, address, hidden, limit):
		"""@param hidden: ids of the libraries that are left out"""
		libraries = [None]
		if hidden:
			libraries = [x[0] for x in self.getViews() if x[0] not in hidden and x[2] in ("movies", "tvshows", "homevideos", "musicvideos", "")]
		entries, known = [], set()
		for kind, read in ((_("Continue watching"), self.getOnDeck), (_("New"), self.getLatest)):
			lists = [read(limit, x) or [] for x in libraries]
			mixed = [x[place] for place in range(limit) for x in lists if place < len(x)]  # in turns, a library after the other would hide the last ones
			for row in self.getRowsOfItems(mixed, "play", "ShowMovies")[0]:
				if row[1]["ratingKey"] not in known:
					known.add(row[1]["ratingKey"])
					entries.append((kind, row))
		return entries[:limit]

	def getHiddenSections(self, address, names, withServer):
		return {x.removesuffix("photo") for x in names}  # one that is hidden at the server does not come at all

	def getNewest(self, contentUrl, count):
		parentId = parse_qs(urlsplit(contentUrl).query).get("ParentId", [""])[0]
		types = parse_qs(urlsplit(contentUrl).query).get("IncludeItemTypes", ["MusicArtist"])[0]
		items = self.getItems(self.getItemsUrl(ParentId=parentId, Recursive="true", IncludeItemTypes=types, SortBy="DateCreated", SortOrder="Descending", Limit=count))
		return [self.getEntryData(x) for x in items or []]

	# photos

	def getPhotos(self, url):
		entries = []
		for item in self.getItems(url) or []:
			name = item.get("Name") or ""
			if item.get("Type") == "Photo":
				entries.append((name, None, item["Id"]))
			elif item.get("IsFolder"):
				entries.append((f"[{name}]", self.getItemsUrl(ParentId=item["Id"], SortBy="IsFolder,SortName"), None))
		return sorted(entries, key=lambda x: x[1] is None)

	def getPhotoUrl(self, server, path, width, height):
		return self.getPictureUrl(path, "Primary", width=width, height=height)
