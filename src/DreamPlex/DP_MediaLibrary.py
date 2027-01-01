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
from collections import Counter
from filecmp import cmp
from glob import escape, glob
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from ntpath import split as splitWindowsPath
from os.path import isdir, isfile, join, splitext
from posixpath import split as splitPosixPath
from re import split
from shutil import copyfile
from socket import gaierror
from time import monotonic
from unicodedata import normalize
from urllib.parse import unquote, urljoin, urlsplit

from Components.config import config

from . import _
from .DP_Disc import discs
from .DP_MenuEntries import Plugin
from .DP_Players import players
from .DPH_Common import boxSupportsHdr, getIpText, getMilliseconds, getSslContext, getUUID, getXmlContent, newPlaybackId, printError, printl2 as printl
from .DPH_Relay import relays

CONNECT_TIMEOUT = 15
ANSWER_TIMEOUT = 60  # a server that wakes its disks up, or a big library
CHECK_TIMEOUT = 8  # while a title should be playing


class MediaLibrary:
	"""
	What is the same for the library of every kind of server: its settings, the
	requests over http, where a file is mounted, and what the player is told.
	PlexLibrary and MediaBrowserLibrary add what differs. The screens know
	only the methods, not the kind.
	"""
	DRAWS_TEXT_SUBTITLES = True  # the server draws them into a film that it converts
	CONVERTS_DISCS = False
	CONVERTS_UNKNOWN = False  # a trailer without a codec: Plex has none for those from the internet
	KNOWN_PICTURES = {"h264", "hevc", "mpeg2video", "mpeg4", "vc1"}  # not AV1 and VP9, usual for trailers of YouTube
	discKind = None  # DVD, Blu-ray or image, of the title that is about to play
	localDisc = None  # (kind, path) where the receiver has it mounted
	mainFilm = None  # of a DVD there that is played without its menus

	# type of a library: name of the filter, plugin and row of the menu that it opens with
	SECTION_KINDS = {
		"movie": ("movies", "movies", Plugin.MENU_MOVIES, "movieEntry"),
		"show": ("tvshow", "tvshows", Plugin.MENU_TVSHOWS, "showEntry"),
		"episode": ("tvshow", "tvshows", Plugin.MENU_TVSHOWS, "showEntry"),
		"artist": ("music", "music", Plugin.MENU_MUSIC, "musicEntry"),
	}

	STREAM_CUT = "cut"  # the server closed the connection instead of an answer
	UNREADABLE = (STREAM_CUT, 404, 500)  # answers for a file the server can not read
	TRANSPORT_STREAMS = {"ts", "mpegts", "m2ts", "mts"}  # each kind of server has its own name for it

	g_playSessionID = None
	g_host = ""
	g_currentServer = None
	wantedPlayer = None
	g_tracks = {}  # number of the version: its tracks
	g_forcedSubtitles = {}  # number of the version: the forced subtitles inside it
	g_stream = "0"  # 0 = linux local mount override, 1 = Selecting stream
	g_transcode = "true"
	g_error = False
	lastResponse = None
	lastError = None
	g_setSubtitleById_None = False

	def __init__(self, serverConfig):
		self.g_serverConfig = serverConfig

		# version (mediaIndex) chosen in the playback dialog, so that the
		# server converts the right file
		self.g_selectedMediaIndex = None

		self.g_useFilterSections = config.plugins.dreamplex.showFilter.value
		self.g_sessionID = getUUID()

		self.serverConfig_Name = str(serverConfig.name.value)
		self.serverConfig_connectionType = str(serverConfig.connectionType.value)
		self.http = "https" if serverConfig.secureConnection.value else "http"
		self.serverConfig_port = str(serverConfig.port.value)
		self.serverConfig_playbackType = serverConfig.playbackType.value

		self.setPlaybackType(self.serverConfig_playbackType)

		printl(f"using this serverName: {self.serverConfig_Name}", self, "I")
		printl(f"using this connectionType: {self.serverConfig_connectionType}", self, "I")

		if self.serverConfig_connectionType == "0":  # IP
			self.g_host = getIpText(serverConfig.ip.value)
		elif self.serverConfig_connectionType == "1":  # DNS
			# as it is: looking it up can take seconds, and this is the main loop
			self.g_host = str(serverConfig.dns.value).strip()

	def setWantedPlayer(self, number):
		"""@param number: the player chosen for this title, None for the one of the settings"""
		self.wantedPlayer = number

	def setPlaybackType(self, myType):
		if myType == "0":  # STREAMED
			self.g_stream = "1"
			self.g_transcode = "false"

		elif myType == "1":  # TRANSCODED
			self.g_stream = "1"
			self.g_transcode = "true"

		elif myType == "2":  # DIRECT LOCAL
			self.g_stream = "0"
			self.g_transcode = "false"

		else:
			# not a mode: "default", from a caller that never chose one. That
			# is the mode this server is configured with - not the one the
			# previous title left behind in this shared object, and not a
			# silent drop to streamed for a server set to transcoded
			configured = str(self.serverConfig_playbackType)
			if configured in ("0", "1", "2"):
				self.setPlaybackType(configured)

	def joinPaths(self, sectionpaths):
		"""@return: the folders of the libraries, sorted, for the network drives"""
		sectionpaths = [x.rstrip("/\\") + self.getPathSeparator(x) for x in sectionpaths]

		# one folder that holds several of them stands for these
		parents = []
		for path in sectionpaths:
			separator = self.getPathSeparator(path)
			parent = (splitWindowsPath if separator == "\\" else splitPosixPath)(path[:-1])[0]
			parents.append(parent if parent.endswith(separator) else parent + separator)
		shared = [parent for parent, count in Counter(parents).items() if count > 1]
		sectionpaths = sorted(shared + [path for path in sectionpaths if not path.startswith(tuple(shared))])

		printl(f"getServerSectionPaths_Filter: {sectionpaths}", self, "D")
		return sectionpaths

	def getPathSeparator(self, path):
		return "\\" if "\\" in path else "/"

	def getSectionTypes(self):
		"""@return: the menu of the server if it is by kinds of media, not by libraries"""
		fullList = [(name, menu, entryType, {}) for name, menu, entryType in (
			(_("Movies"), Plugin.MENU_MOVIES, "movieEntry"),
			(_("Tv Shows"), Plugin.MENU_TVSHOWS, "showEntry"),
			(_("Music"), Plugin.MENU_MUSIC, "musicEntry"),
			(_("Pictures"), Plugin.MENU_PICTURES, "pictureEntry")
		)]
		if self.isAddressKnown():
			fullList += self.getMenuOfServer(self.g_currentServer)

		printl(f"mainMenuList: {fullList}", self, "D")
		return fullList

	def getNameOfAll(self, sectionType):
		return {"show": _("All Shows"), "episode": _("All Shows"), "artist": _("All Artists")}.get(sectionType, _("All Movies"))

	def getContentUrl(self, address, path):
		contentUrl = f"{self.http}://{address}{path}"

		printl(f"contentUrl = {contentUrl}", self, "D")
		return contentUrl

	def getLastResponse(self):
		return self.lastResponse

	def doRequest(self, url, myType="GET", extraHeaders=None, body=None):
		"""@return: the answer, False if there is none. Then lastError tells why"""
		self.prepareRequest()
		return self.request(url, myType, extraHeaders, body)[1]

	def prepareRequest(self):
		"""Before each request, off the main loop."""

	def setCapability(self):
		"""Before a title is played: what the server is told if it has to convert."""

	def getRequestHeaders(self, server):
		"""@param server: the one that is asked, no other gets its token"""
		return {}

	def request(self, url, myType="GET", extraHeaders=None, body=None, timeout=ANSWER_TIMEOUT):
		"""@return: status or None, and the answer or False"""
		printl(f"url: {url}", self, "D")

		currentUrl = relays.getUrl(url if "://" in url else f"{self.http}://{url}")
		extraHeaders = extraHeaders or {}
		redirectsLeft = 3
		server = tokenOwner = self.getServerFromURL(currentUrl)

		try:
			while True:
				begin, outcome = monotonic(), "no answer"
				if currentUrl.startswith("https"):
					conn = HTTPSConnection(server, timeout=CONNECT_TIMEOUT, context=getSslContext(server))
				else:
					conn = HTTPConnection(server, timeout=CONNECT_TIMEOUT)

				try:
					conn.connect()
					conn.sock.settimeout(timeout)

					# of this request only: several threads ask at the same time
					headers = {**self.getRequestHeaders(tokenOwner), **extraHeaders}
					conn.request(myType, self.getUrlPathFormURL(currentUrl), body=body, headers=headers)

					data = conn.getresponse()
					status = int(data.status)
					outcome = f"status {status}"

					if status in (301, 302, 303, 307, 308):
						location = data.getheader("Location")
						printl(f"status {status}, following Location: {location}", self, "I")

						if not location or redirectsLeft <= 0:
							self.lastError = _("HTTP redirect error: %s") % f"{status} {currentUrl}"
							printl(self.lastError, self, "D")

							return status, False

						redirectsLeft -= 1
						# Location may be absolute or relative
						currentUrl = urljoin(currentUrl, location)
						server = self.getServerFromURL(currentUrl)
						if self.getHostOfServer(server) != self.getHostOfServer(tokenOwner):
							# the token of the account is for the one that was asked
							tokenOwner = server
							extraHeaders = {x: y for x, y in extraHeaders.items() if x != "X-Plex-Token"}

						if status == 303:
							myType, body = "GET", None

					elif status >= 400:
						self.lastError = _("HTTP response error: %s") % f"{status} {data.reason}"
						printl(self.lastError, self, "D")

						return status, False

					else:
						answer = data.read()
						outcome += f", {len(answer)} bytes"
						return status, answer

				finally:
					conn.close()
					printl(f"{outcome} after {getMilliseconds(begin)}: {currentUrl.partition('?')[0]}", self, "D")

		except gaierror:
			self.lastError = _("Unable to look up host: %s\nCheck host name is correct") % server

		except Exception as ex:
			self.lastError = _("Unable to connect to %s\nReason: %s") % (server, ex)
			if not isinstance(ex, OSError):
				printError(ex, self)

		printl(self.lastError, self, "D")
		return None, False

	def getRefusal(self, url, source=""):
		"""
		What the server makes of the address a player got. The players say
		nothing when it is refused, the picture just stays black. Not on the
		main loop.

		@param source: address of the file if the server converts it. There are playlists of a file it can not read, too
		@return: number of the HTTP error, STREAM_CUT, False if the title comes, None if the server does not say
		"""
		url = url.split("&suburi=")[0]
		if urlsplit(url).path.endswith("/start.m3u8"):
			return None  # asked again, it would start to convert once more
		refusal = self.askLikeAPlayer(url)
		if refusal is False and source:
			refusal = self.askLikeAPlayer(source)
			if refusal and refusal not in self.UNREADABLE:
				refusal = False  # it says nothing about the title that is converted
		return refusal

	def askLikeAPlayer(self, url):
		"""Without the headers of the plugin, and no more than the first byte of a file. @return: see getRefusal()"""
		if urlsplit(url).path.endswith(".m3u8"):
			status = self.getStatus(url)
			if status == self.STREAM_CUT:
				status = None
		else:
			status = self.getStatus(url, headers={"Range": "bytes=0-0"})
			if status == self.STREAM_CUT and (self.getStatus(url, "HEAD") or 0) not in range(200, 400):
				status = None  # it is the network and not this file
		if status == 503:  # busy
			status = None
		return False if status in range(200, 400) else status

	def getStatus(self, url, method="GET", headers=None):
		"""@return: number, STREAM_CUT if the server hangs up instead of an answer, None without one"""
		result = None
		try:
			for x in range(4):  # and the redirects
				parts = urlsplit(url)
				conn = HTTPSConnection(parts.netloc, timeout=CHECK_TIMEOUT, context=getSslContext(parts.netloc)) if parts.scheme == "https" else HTTPConnection(parts.netloc, timeout=CHECK_TIMEOUT)
				try:
					conn.request(method, self.getUrlPathFormURL(url), headers=headers or {})
					answer = conn.getresponse()
					location = answer.getheader("Location")
					if answer.status not in (301, 302, 303, 307, 308) or not location:
						result = answer.status
						break
					url = urljoin(url, location)
				finally:
					conn.close()
		except ConnectionResetError:  # RemoteDisconnected is one, too
			result = self.STREAM_CUT
		except (OSError, HTTPException, ValueError) as e:
			printl(f"no answer to the player: {e}", self, "D")
		return result

	def mediaType(self, partData, server):
		"""
		Not on the main loop: files are looked for on the mounts of the network.

		@param partData: "key" and "file" of the version to play
		@return: its address, a file if the receiver has it mounted
		"""
		myFile = partData["file"] or ""
		self.fallback = False
		self.locations = ""

		# a new media starts here, and the transcode this may kick off has
		# to be filed under the same session as the playback itself
		self.g_playSessionID = newPlaybackId()
		printl(f"playback session: {self.g_playSessionID}", self, "D")

		printl(f"physical file location: {myFile}", self, "I")
		if myFile.startswith("\\\\"):
			myType = "UNC"
		elif myFile.startswith(("/", "\\")):
			myType = "unixfile"
		elif myFile[1:3] in (":\\", ":/"):
			myType = "winfile"
		else:
			myType = "notsure"
		printl(f"file type: {myType}", self, "I")

		self.currentFile = myFile
		self.currentType = myType
		self.localDisc = self.mainFilm = None
		self.discKind = self.getDiscKind(myFile)
		if self.discKind:
			localFile = self.findLocalDisc() if myType != "notsure" else None
			if localFile is not None:
				return localFile
			if self.CONVERTS_DISCS:  # no player knows it as a stream
				self.g_stream, self.g_transcode = "1", "true"

		if self.g_stream == "0":  # the file itself, where the receiver has it mounted
			localFile = self.findLocalFile() if myType != "notsure" else None
			if localFile is not None:
				return localFile

			self.fallback = True
			printl("the file is not at the provided locations, switching to streamed mode", self, "I")

			self.g_stream = "1"

		return self.getContentUrl(server, partData["key"])

	def getDiscKind(self, path):
		return discs.getKindOfName(path)

	def findLocalDisc(self):
		"""Whoever wants a title converted gets it converted, for all others the disc itself is better than a stream."""
		localFile = self.findLocalFile() if self.g_transcode != "true" else None
		self.fallback = self.g_stream == "0" and not localFile
		disc = localFile and discs.getDisc(localFile.partition(":")[2])
		if disc and disc[0] == discs.DVD and isdir(disc[1]) and config.plugins.dreamplex.dvdPlayer.value == "film":
			self.mainFilm = discs.getFilm(disc[1])
		if self.mainFilm:
			printl("the main film of the DVD is played", self, "I")
		elif disc and discs.getModule(disc[0]):
			self.localDisc = disc
		else:
			printl(f"no player for the disc {disc}" if disc else "the disc is not at the provided locations", self, "I")
			localFile = None
		return localFile

	def findLocalFile(self):
		"""@return: None if no mapping of this server leads to the file"""
		tree = getXmlContent(join(config.plugins.dreamplex.configfolderpath.value, "mountMappings"))
		serverId = str(self.g_serverConfig.id.value)

		for server in tree.findall("server") if tree is not None else ():
			for mapping in server.findall("mapping") if server.get("id") == serverId else ():
				remotePathPart, localPathPart = mapping.get("remotePathPart"), mapping.get("localPathPart")
				printl(f"mapping {mapping.get('id')}: {remotePathPart} -> {localPathPart}", self, "D")

				localFile = self.checkFileLocation(remotePathPart, localPathPart)
				if localFile:
					return localFile
		return None

	def checkFileLocation(self, remotePathPart, localPathPart):
		"""The file of the server at the place where the receiver has it mounted."""

		remoteFile = self.currentFile
		if self.currentType in ("winfile", "UNC"):
			# whatever kind of slashes was typed in
			remoteFile, remotePathPart = remoteFile.replace("\\", "/"), remotePathPart.replace("\\", "/")

		result = False
		if remotePathPart and remotePathPart in remoteFile:
			localFile = remoteFile.replace(remotePathPart, localPathPart, 1)
			while "//" in localFile:
				localFile = localFile.replace("//", "/")

			# a Mac spells an umlaut with two characters, the others with one
			for candidate in (localFile, unquote(localFile), normalize("NFC", localFile), normalize("NFD", localFile)):
				if isfile(candidate) or (self.discKind and isdir(candidate)):
					printl("Local file found, will use this", self, "I")
					result = f"file:{candidate}"
					break
			else:
				self.locations += f"{localFile}\n"

		return result

	def getNameOfExtra(self, kind):
		return {
			"trailer": _("Trailer"),
			"behindTheScenes": _("Behind the scenes"),
			"deletedScene": _("Deleted scene"),
			"featurette": _("Featurette"),
			"interview": _("Interview"),
			"sceneOrSample": _("Scene"),
			"short": _("Short film")
		}.get(kind)

	def getSelectedEmbeddedSubtitleData(self):
		"""@return: the forced subtitles inside the chosen version, or None"""
		return self.g_forcedSubtitles.get(self.g_selectedMediaIndex or 0)

	def setSelectedVersion(self, mediaIndex):
		printl(f"selected version mediaIndex: {mediaIndex}", self, "D")
		self.g_selectedMediaIndex = mediaIndex

	def getMediaOptionsToPlay(self, myId, vids, myType="Video", loadExtraData=False):
		"""@return: number of versions, the versions, address of the server"""
		self.g_selectedMediaIndex = None  # a new item starts unselected

		self.setCapability()
		self.server = self.getServerFromURL(vids)
		self.streams = self.getAudioSubtitlesMedia(self.server, myId, myType, loadExtraData)

		parts = self.streams["parts"]
		if not loadExtraData and len(parts) > 1:
			ranges = [x[8] for x in parts]
			if any(ranges) and not all(ranges) and (not boxSupportsHdr() or all(self.isPictureConverted(x[7]) for x in parts if x[8])):
				# a box without HDR cannot show an HDR version right (black,
				# when the server does not tone-map), and the dialog opens on
				# the first entry: SDR first. Nor is HDR left of a version that
				# the server converts, Emby makes a damaged picture of HLG. The
				# choice still travels by each version's own mediaIndex ([7]),
				# not by its place in this list
				parts.sort(key=lambda x: bool(x[8]))

		printl(f"versions: {len(parts)}", self, "D")

		return len(parts), parts, self.server

	def openExtra(self, extraId, url):
		"""
		A trailer is a title of its own: without this the player had the length and
		the resume point of the film. Not on the main loop.

		@param url: address of the version that was chosen
		"""
		self.getMediaOptionsToPlay(extraId, url)
		self.localDisc = self.mainFilm = self.discKind = None
		self.g_playSessionID = newPlaybackId()
		self.setSelectedVersion(next((x[7] for x in self.streams["parts"] if x[0] and x[0] in url), None))
		self.setPlaybackType("1" if self.isExtraToConvert() else "0")

	def isExtraToConvert(self):
		"""For whoever wants everything converted, and a picture that many receivers can not show. Only the picture counts, so a small server has no work with most of them."""
		codec = self.streams["pictures"].get(self.g_selectedMediaIndex or 0, {}).get("videoCodec")
		return str(self.serverConfig_playbackType) == "1" or (codec not in self.KNOWN_PICTURES if codec else self.CONVERTS_UNKNOWN)

	def isPictureConverted(self, version):
		"""Whether the server makes a new picture of this version, as far as the settings tell. Only for the order of the versions."""
		if self.g_transcode != "true":
			return False
		media = self.streams["pictures"].get(version, {})
		codec = self.getTranscodeVideoCodec()
		x, resolution, kbps = self.getUniversalTranscoderSettings()
		width, height = resolution.split("x")
		limits = (("width", width), ("height", height), ("bitrate", kbps))
		return media.get("videoCodec") not in (codec, "h264") or any(int(media.get(name) or 0) > int(limit) for name, limit in limits)

	def getAddressOfSource(self, url):
		"""@return: address of the file that the server converts, for getRefusal()"""
		return self.appendTokenToUrl(url, self.server)

	def playLibraryMedia(self, myId, url, isExtraData=False):
		printl(f"playLibraryMediaUrl: {url}, server: {self.server}", self, "D")

		if url is None:
			return None

		# normally mediaType() already opened one for this media
		if not self.g_playSessionID:
			self.g_playSessionID = newPlaybackId()

		soundOnly = subtitleFile = foundForcedSubs = False
		mainFilm = self.mainFilm if url.startswith("file:") and not isExtraData else None
		serviceId, audioPosition = self.choosePlayer(isExtraData)
		options = ""

		if url.startswith("file:"):
			printl("We are playing a local file", self, "D")
			playurl = url.split(":", 1)[1]
			if self.g_serverConfig.srtRenamingForDirectLocal.value and not self.localDisc and not mainFilm:
				foundForcedSubs = self.copySubtitleFile(playurl)

		else:
			if self.g_transcode == "true":
				printl("We will be transcoding the stream", self, "I")
				playurl = self.transcode(myId, url)
				if not playurl:
					return None
				serviceId = self.getPlayerForConverted(serviceId)
			else:
				soundOnly = not isExtraData and self.isSoundToConvert() and not players.canConvertSound(serviceId)
				if soundOnly:
					printl("The server converts the sound", self, "I")
					playurl = self.transcode(myId, url, soundOnly=True)
					serviceId = self.getPlayerForConverted(serviceId)
				else:
					printl("We will be playing raw stream", self, "I")
					options = players.getOptions(serviceId, audioPosition, self.isConversionWanted())
					playurl = self.appendTokenToUrl(url, self.server)
			if not isExtraData and (self.g_transcode != "true" or not self.DRAWS_TEXT_SUBTITLES):
				subtitleFile = self.getSelectedSubtitleFile()

			playurl = self.appendSessionToUrl(playurl)
			if subtitleFile:  # the last part, the players take all that follows for the file
				playurl = f"{playurl}&suburi={subtitleFile}"

		if url.startswith("file:"):
			playbackType = "2"
		else:
			playbackType = "1" if soundOnly or self.g_transcode == "true" else "0"

		playerData = {
			"playUrl": playurl,
			"mainFilm": mainFilm,
			"disc": self.localDisc if url.startswith("file:") and not isExtraData else None,
			"sourceUrl": self.getAddressOfSource(url) if playbackType == "1" else "",
			"serviceId": serviceId,
			"options": options,
			"tracks": {} if isExtraData or mainFilm else {x: self.getTracks(x) for x in ("2", "3")},
			"subtitlePosition": None if isExtraData or mainFilm else next((x for x, track in enumerate(self.getTracks("3")) if track.get("selected") == "1"), None),
			"hasSubtitleFile": bool(subtitleFile),
			"resumeStamp": int(self.streams["videoData"].get("viewOffset") or 0),
			"server": self.server,
			"id": myId,
			"playSessionID": self.g_playSessionID,
			"playbackType": playbackType,
			"transcodingSession": self.g_playSessionID,
			"videoData": self.streams["videoData"],
			"usingExtForcedSubs": foundForcedSubs,
			"universalTranscoder": soundOnly or self.g_serverConfig.universalTranscoder.value,
		}

		if not isExtraData:
			playerData["fallback"] = self.fallback
			playerData["locations"] = self.locations

		printl(f"playerData: {playerData}", self, "D")

		return playerData

	def copySubtitleFile(self, path):
		"""
		The players take the subtitles "film.srt" next to "film.mkv": the ones of
		the language in the settings get this name.
		@return: whether these are forced ones
		"""
		if self.g_setSubtitleById_None:
			printl("no subtitles wanted", self, "D")
			return False

		name = splitext(path)[0]
		language = self.g_serverConfig.subtitlesLanguage.value
		source = f"{name}.{language}.forced.srt"
		isForced = isfile(source)
		if not isForced:
			source = f"{name}.{language}.srt"

		target = f"{name}.srt"
		try:
			# one that is there but no copy of a language belongs to the user
			if isfile(source) and (not isfile(target) or any(cmp(target, x, shallow=False) for x in glob(f"{escape(name)}.*.srt"))):
				copyfile(source, target)
		except OSError as e:  # a mount that is read only
			printl(f"the subtitles cannot be copied: {e}", self, "W")
		return isForced

	def getLastErrorMessage(self):
		# asked when nothing came: an answer without an error was an empty one
		return self.lastError or _("No data in this section!")

	def getUrlPathFormURL(self, url):
		return f"/{url.split('://', 1)[-1].partition('/')[2]}"

	def getServerFromURL(self, url):
		"""@return: name or ip of the server and its port"""
		return str(url).split("://", 1)[-1].split("/", 1)[0]

	def getHostOfServer(self, server):
		"""@return: name or ip without the port. 10-0-0-5.abc.plex.direct is the server at 10.0.0.5"""
		host = server.rpartition(":")[0] or server
		return host.partition(".")[0].replace("-", ".") if host.endswith(".plex.direct") else host

	def appendToUrl(self, url, name, value):
		if value and f"{name}=" not in url:
			url = f"{url}{'&' if '?' in url else '?'}{name}={value}"
		return url

	def getServerName(self):
		return self.serverConfig_Name

	def getPicturePrefix(self):
		"""
		What the names of the picture files of this server begin with. Two servers
		may have the same name and titles with the same numbers, then the id of the
		server is part of it. Any other server keeps the pictures that it has.
		"""
		prefix = self.serverConfig_Name.lower()
		number = self.g_serverConfig.id.value
		if any(str(x.name.value).lower() == prefix and x.id.value != number for x in config.plugins.dreamplex.Entries):
			prefix = f"{prefix}-{number}"
		return prefix

	def isSoundToConvert(self):
		"""The receiver plays the file, but its sound only on an AV receiver that takes DTS or TrueHD."""
		return self.isConversionWanted() and players.isConvertible(self.getAudioCodec())

	def isConversionWanted(self):
		"""Of the sound. Some receivers play DTS in every file but a .ts"""
		settings = self.g_serverConfig
		return settings.convertSound.value and (settings.convertSoundFiles.value == "all" or self.isTransportStream())

	def isTransportStream(self):
		"""The chosen version."""
		part = next((x for x in self.streams["parts"] if len(x) > 7 and x[7] == (self.g_selectedMediaIndex or 0)), None)
		container = (part[2] or splitext(part[1] or "")[1].lstrip(".")).lower() if part else ""
		return not self.TRANSPORT_STREAMS.isdisjoint(container.split(","))

	def getAudioCodec(self):
		"""Of the chosen version."""
		codecs = self.streams["audioCodecs"]
		version = self.g_selectedMediaIndex or 0
		return codecs[version] if version < len(codecs) else ""

	def getTracks(self, streamType):
		"""The tracks inside the chosen version of the file, "2" the sound, "3" the subtitles."""
		return self.g_tracks.get(self.g_selectedMediaIndex or 0, {}).get(streamType, [])

	def choosePlayer(self, isExtraData):
		"""@return: number of the service, position of the sound track to start with"""
		position = None if isExtraData else players.getAudioPosition(self.getTracks("2"))
		codec = self.getAudioCodec()
		if position is not None:
			codec = self.getTracks("2")[position].get("codec") or codec
		return players.getServiceId("" if isExtraData else codec, self.wantedPlayer), position

	def getPlayerForConverted(self, serviceId):
		"""@return: number of the service for a film that the server converts"""
		return serviceId

	def readSubtitles(self, stream):
		return self.doRequest(f"{stream['key']}?encoding=utf-8")

	def getSelectedSubtitleFile(self):
		"""
		Subtitles that are a file of their own on the server are not in the
		stream: the player gets them next to it.

		@return: the address of the local copy for the player, or None
		"""
		stream = self.streams["external"].get(self.g_selectedMediaIndex or 0, {})
		extension = (stream.get("codec") or stream.get("format") or "").lower()
		result = None
		if stream.get("selected") == "1" and extension in ("srt", "ass", "ssa", "vtt"):
			language = "".join(x for x in stream.get("languageCode", "") if x.isalpha()) or "und"
			target = join(config.plugins.dreamplex.playerTempPath.value, f"dreamplex_subtitle.{language}.{extension}")
			data = self.readSubtitles(stream)
			if data:
				try:
					with open(target, "wb") as subtitleFile:
						subtitleFile.write(data)
					result = f"file://{target}"
				except OSError as e:
					printl(f"subtitles can not be saved: {e}", self, "W")
		return result

	def getNameKey(self, name):
		"""
		To sort names as a PC does it. The servers leave out the "-" when they
		sort, which puts "01a-30" before "01-22".
		"""
		return [int(x) if x.isdecimal() else x for x in split(r"([0-9]+)", name.casefold())]

	def getFullListEntry(self, entryData, url, viewState=None):
		if "ratingKey" in entryData:
			contextMenu = self.buildContextMenu(url, entryData['ratingKey'], entryData['server'])
		else:
			contextMenu = None

		# build url for content
		nextUrl = f"{self.http}://{entryData['server']}{entryData.get('key', '')}"

		title = entryData.get("title") or _("<unknown>")
		if "viewedLeafCount" in entryData and "leafCount" in entryData and config.plugins.dreamplex.showUnSeenCounts.value:
			title = f"{title} ({entryData['viewedLeafCount']}/{entryData['leafCount']})"

		return title, entryData, contextMenu, viewState, nextUrl

	def getViewStateForShowEntry(self, entryData):
		# modern PMS omits the counters on some answers
		if "viewedLeafCount" not in entryData or not int(entryData.get("leafCount") or 0):
			return "unseen"

		# lets add this for another filter
		if int(entryData["viewedLeafCount"]) == int(entryData["leafCount"]):
			viewState = "seen"

		elif int(entryData["viewedLeafCount"]) > 0:
			viewState = "started"

		else:
			viewState = "unseen"

		return viewState

	def getViewStatefromViewCount(self, entryData):
		if int(entryData.get("viewCount") or 0) > 0:
			viewState = "seen"

		elif int(entryData.get("viewOffset") or 0) > 0:
			viewState = "started"

		else:
			viewState = "unseen"

		return viewState

	def getServerConfig(self):
		return self.g_serverConfig

	def getUniversalTranscoderSettings(self):
		"""@return: videoQuality, resolution, kbps"""
		if self.getTranscodeVideoCodec() == "hevc":
			return self.getHevcTranscoderSettings()

		ladder = (
			("30", "420x240", "320"),
			("40", "576x320", "720"),
			("60", "720x480", "1500"),
			("60", "1024x768", "2000"),
			("75", "1280x720", "3000"),
			("100", "1280x720", "4000"),
			("60", "1920x1080", "8000"),
			("75", "1920x1080", "10000"),
			("90", "1920x1080", "12000"),
			("100", "1920x1080", "20000"),
		)
		return ladder[int(self.g_serverConfig.uniQuality.value)]

	def getHevcTranscoderSettings(self):
		"""Quality ladder for hevc output: (resolution, kbps, videoQuality).

		Same bitrates as the h264 ladder, but each step asks for a bigger
		frame - hevc carries at 3 Mbps roughly what h264 needs 5 for, so the
		efficiency is spent on resolution rather than on bandwidth, and the
		last step goes past the 1080p ceiling of the h264 ladder.

		It stops at 1440p on purpose. Measured against a 1.43 server: asking
		2560x1440 of a 3840x2072 source really delivered 2558x1380, while
		asking 3840x2160 came back downscaled to 1920x1036 - the server will
		not encode 2160p, so offering it would only promise what it cannot
		deliver.
		"""
		ladder = [
			("568x320", "320", "30"),
			("720x480", "720", "40"),
			("1280x720", "1500", "60"),
			("1280x720", "2000", "60"),
			("1920x1080", "3000", "75"),
			("1920x1080", "4000", "80"),
			("2560x1440", "8000", "90"),
		]

		try:
			quality = int(self.g_serverConfig.uniQualityHevc.value)
		except (AttributeError, ValueError):
			# a server entry written by an older version has no hevc ladder
			quality = -1

		if quality < 0 or quality >= len(ladder):
			printl("no hevc quality setting, falling back to 1080p", self, "W")
			quality = 4

		videoResolution, maxVideoBitrate, videoQuality = ladder[quality]
		printl(f"hevc quality {quality}: {videoResolution} @ {maxVideoBitrate} kbps", self, "I")

		return videoQuality, videoResolution, maxVideoBitrate

	def getTranscodeVideoCodec(self):
		"""Output codec chosen for this server, h264 when unset."""
		codec = getattr(self.g_serverConfig, "transcodeVideoCodec", None)

		return codec.value if codec is not None else "h264"
