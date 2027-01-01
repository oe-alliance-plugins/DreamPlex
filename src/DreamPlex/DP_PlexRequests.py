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
from xml.etree.ElementTree import fromstring

from . import _
from .DPH_Common import printl2 as printl


class PlexRequests:
	"""
	What the screens and the player want from a server, in the words of Plex.
	They know no address of a request: what a get...Request() returns goes back
	to send(), and is only meant for it. The library of another kind of server
	has the same methods. Everything that asks the server waits for its answer,
	so never on the main loop.
	"""

	HERO_FACTOR = 5  # so many times more titles are asked for if some are left out

	def getAddress(self, server, path):
		"""@param path: a complete address stays as it is"""
		return path if path.startswith("http") else f"{self.http}://{server}{path}"

	def send(self, request):
		"""@return: False if the server did not take it"""
		return self.doRequest(request)

	# one title

	def getTitle(self, server, ratingKey):
		"""@return: rows as the lists have them, with this title only, and their header"""
		return self.getMoviesFromSection(self.getAddress(server, f"/library/metadata/{ratingKey}"))

	def getSimilar(self, data):
		return self.getMixedContentFromSection(self.getAddress(data["server"], f"/library/metadata/{data['ratingKey']}/similar?count=30"))

	def getExtrasOfTitle(self, data):
		"""@return: list of versions as in getMediaOptionsToPlay()"""
		return self.getMediaOptionsToPlay(data["ratingKey"], self.getAddress(data["server"], f"/library/metadata/{data['ratingKey']}"), myType="Video", loadExtraData=True)[1]

	def getTheme(self, data, withVideo=False):
		"""@return: address of the music or the video of a film or a show for the player, "" without one, and whether it is a video"""
		return f"{self.getAddress(data['server'], data['theme'])}{self.get_aTokenForServer(data['server']) or ''}", False  # Plex has no videos

	# playback

	def getReport(self, state, server, ratingKey, position, duration, playSessionId=None, hasFailed=False):
		"""Timeline report the server builds its "now playing" entry from.

		Without `identifier` and `X-Plex-Session-Identifier` the server still
		moves the resume point, but it never shows the box as playing anything.

		@param state: "playing", "paused" or "stopped"
		@param position: seconds, as the duration
		"""
		path = "/:/timeline?containerKey=/library/sections/onDeck&identifier=com.plexapp.plugins.library"
		path += f"&key=/library/metadata/{ratingKey}&ratingKey={ratingKey}&state={state}&time={position * 1000}&duration={duration * 1000}"
		if playSessionId:
			path += f"&X-Plex-Session-Identifier={playSessionId}"
		return self.getAddress(server, path)

	def getPing(self, server, transcodingSession):
		"""The server goes on converting."""
		return self.getAddress(server, f"/video/:/transcode/universal/ping?session={transcodingSession}")

	def getTranscodingStop(self, server, transcodingSession, isUniversal=True):
		return self.getAddress(server, f"/video/:/transcode/{'universal' if isUniversal else 'segmented'}/stop?session={transcodingSession}")

	# lists

	def addSearch(self, contentUrl, text):
		"""@param text: quoted already"""
		return f"{contentUrl}&query={text}"

	def getListOfSection(self, contentUrl, name):
		"""@param name: "all" or "albums" """
		return f"{contentUrl.removesuffix('/all')}/{name}"

	def getSuggestions(self, address, hidden, limit):
		"""
		For the banner in the menu of a server.
		@param hidden: numbers of the libraries that are left out
		@return: list of (heading, row)
		"""
		entries, known = [], set()
		wanted, hidden = limit, set(hidden)
		if hidden:
			hidden.add(None)  # a title that does not say where it is from
			limit *= self.HERO_FACTOR
		for path, kind in (("/library/onDeck", _("Continue watching")), ("/library/recentlyAdded", _("New"))):
			for entry in self.getMixedContentFromSection(self.getContentUrl(address, path), limit=limit)[0]:
				key = entry[1].get("ratingKey")
				if (entry[1].get("tagType") == "Video" or entry[1].get("type") == "season") and key not in known and entry[1].get("librarySectionID") not in hidden:
					known.add(key)
					entries.append((kind, entry))
		return entries[:wanted]

	def getHiddenSections(self, address, names, withServer):
		"""
		@param names: those hidden in the menu, see libraryOrder.getName()
		@param withServer: those hidden in the settings of the server, too
		@return: set of their numbers, None if the server does not say it
		"""
		libraries = self.getXmlTreeFromUrl(self.getContentUrl(address, "/library/sections"))
		return {x.get("key") for x in libraries.iter("Directory") if withServer and x.get("hidden", "0") != "0" or (x.get("uuid") or x.get("key")) in names} if len(libraries) else None

	def getNewest(self, contentUrl, count):
		"""
		One request for the newest titles, not the whole library.
		@return: list of dict as in the lists, with their pictures
		"""
		url = contentUrl if contentUrl.endswith("/all") else f"{contentUrl}/all"
		server = str(self.getServerFromURL(url))
		try:
			tree = fromstring(self.doRequest(f"{url}?sort=addedAt:desc", extraHeaders={"X-Plex-Container-Start": "0", "X-Plex-Container-Size": str(count)}))
		except Exception as error:  # not reachable, or no list: the next time
			printl(f"{url}: {error}", self, "W")
			tree = []
		titles = [dict(x.items(), server=server) for x in list(tree)[:count]]
		for data, entry in zip(titles, tree):
			self.addImageData(data, entry, server)
		return titles

	# photos

	def getPhotos(self, url):
		"""@return: list of (text, url of an album or None, path of a photo or None)"""
		entries = []
		for entry in self.getXmlTreeFromUrlPaged(url):
			title = entry.get("title") or entry.get("year") or ""
			if entry.tag == "Directory":
				key = entry.get("key", "")
				entries.append((f"[{title}]", self.getAddress(self.getServerFromURL(url), key) if key.startswith("/") else f"{url}/{key}", None))
			elif entry.tag == "Photo":
				part = entry.find("Media/Part")
				path = part.get("key") if part is not None else entry.get("thumb")
				if path:
					entries.append((title, None, path))
		return entries

	def getPhotoUrl(self, server, path, width, height):
		return self.photoTranscode(server, f"http://localhost:32400{path}", width, height)
