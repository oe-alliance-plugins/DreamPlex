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
from os import access, listdir, W_OK
from os.path import exists, isdir, isfile, ismount, join, realpath
from xml.etree import ElementTree

try:
	from enigma import clearPixmapCache
except ImportError:  # OpenViX: keeps less, by the size of the pictures
	clearPixmapCache = None

from Components.config import config, ConfigSelection
from Tools.Directories import resolveFilename, SCOPE_CURRENT_SKIN, SCOPE_PLUGINS, SCOPE_SKIN

from . import _, __version__
from .DP_Config import defaultCacheFolderPath, defaultConfigFolderPath, defaultMediaFolderPath, defaultPlayerTempPath, initPlexServerConfig
from .DP_MenuEntries import Plugin, registerPlugin
from .DP_SkinLoader import skinLoader
from .DP_ViewFactory import getAllViews, getMissingSetting
from .DPH_Common import checkDirectory, getBoxInformation, getBoxResolution, getSkinResolution, loadSkinParams, logFile, printl2 as printl, registerPlexFonts, scaleSkinParams
from .DPH_Singleton import Singleton


class Environment:
	"""Everything the screens need, set up when somebody opens the plugin and
	not at the start of enigma2. A changed skin is loaded at the next opening."""

	# a skin can have a folder for each, <name>_FHD: it changes with the skin of the box
	RESOLUTIONS = ("HD", "FHD", "WQHD")

	def __init__(self):
		self.prepared = False
		self.loadedSkin = None
		self.skinProblem = None

	def open(self):
		"""@return: what is wrong with the chosen skin, or None"""
		self.skinProblem = None
		if not self.prepared:
			initPlexServerConfig()
			self.initFolders()
			self.logSettings()
			self.registerLibraries()
		self.initSkinChoices()
		self.loadSkin()
		self.initViewChoices()
		self.prepared = True
		return self.skinProblem

	# folders

	def initFolders(self):
		"""A receiver without a hard disk has no /hdd: use a USB stick, or the
		memory for what can be loaded again."""
		plexConfig = config.plugins.dreamplex
		storage = next((x for x in ("/media/hdd", "/media/usb") if ismount(realpath(x))), None)
		for item, default, fallback in (
			(plexConfig.playerTempPath, defaultPlayerTempPath, "/tmp/dreamplex/"),
			(plexConfig.mediafolderpath, defaultMediaFolderPath, "/tmp/dreamplex/media/"),
			(plexConfig.cachefolderpath, defaultCacheFolderPath, "/tmp/dreamplex/cache/"),
			(plexConfig.configfolderpath, defaultConfigFolderPath, "/etc/enigma2/dreamplex/"),
		):
			if self.isDiskMissing(item.value):
				printl(f"the disk of {item.value} is missing", self, "W")
			else:
				checkDirectory(item.value)
			if item.value == default and not (isdir(default) and access(default, W_OK)):
				# also as default, so it is never saved: at the next start the disk may be there again
				item.default = item.value = default.replace("/hdd/", f"{storage}/") if storage else fallback
				printl(f"{default} cannot be used, taking {item.value}", self, "W")
				checkDirectory(item.value)
		checkDirectory(logFile.getFolder())

	def isDiskMissing(self, path):
		"""A folder made now would be in the flash. One that is there already can be used, whatever it is on."""
		place = realpath(path).split("/")[1:3]
		return len(place) == 2 and place[0] == "media" and place[1] not in ("net", "autofs") and not isdir(path) and not ismount(f"/media/{place[1]}")

	# skin

	def initSkinChoices(self):
		choices = [("default", _("Default"))]  # the first one is taken when the chosen skin is not there any more
		folder = config.plugins.dreamplex.skinfolderpath.value
		if isdir(folder):
			choices += sorted({self.getSkinName(x) for x in listdir(folder) if isdir(join(folder, x))} - {"default"})
		# skins of the box that bring screens for this plugin
		boxSkins = resolveFilename(SCOPE_SKIN)
		if isdir(boxSkins):
			choices += sorted(f"~{x}" for x in listdir(boxSkins) if isfile(join(boxSkins, x, "skin_dreamplex.xml")))
		if self.prepared:
			config.plugins.dreamplex.skin.setChoices(choices, default="default")
		else:
			config.plugins.dreamplex.skin = ConfigSelection(default="default", choices=choices)

	def getSkinName(self, folder):
		name, x, resolution = folder.rpartition("_")
		return name if resolution in self.RESOLUTIONS else folder

	def getSkinFiles(self, name):
		"""@return: skin file, params file"""
		skins = resolveFilename(SCOPE_PLUGINS, "Extensions/DreamPlex/skins")
		if name.startswith("~"):
			folder = join(resolveFilename(SCOPE_SKIN), name[1:])
			params = join(folder, "skin_dreamplex_params.xml")
			return join(folder, "skin_dreamplex.xml"), params if isfile(params) else self.getSkinFiles("default")[1]
		# without an own version for the resolution of the box the FHD one, enigma2 scales it
		versions = [f"{name}_{getBoxResolution()}", f"{name}_FHD", name]
		folders = [join(x, y) for y in versions for x in (config.plugins.dreamplex.skinfolderpath.value, skins)]
		folder = next((x for x in folders if isdir(x)), join(skins, name))
		return join(folder, "skin.xml"), join(folder, "params")

	def checkSkin(self, name):
		"""A skin with an error used to end in a crash of enigma2 while it opened
		a screen, or at every start. @return: what is wrong with it, or None"""
		problem = None
		files = self.getSkinFiles(name)
		for path in files:
			try:
				tree = ElementTree.parse(path).getroot()
			except (OSError, ElementTree.ParseError) as error:
				problem = str(error)
				break
			problem = getMissingSetting(tree) if path == files[1] else None if tree.tag == "skin" else f"{path}: <{tree.tag}>"
			if problem:
				break
			pictures = {z.strip() for x in tree.iter() for y in ("pixmap", "pixmaps", "path") if x.get(y) for z in x.get(y).split(",")}
			missing = sorted(x for x in pictures if x.startswith("/") and x.endswith((".png", ".jpg", ".svg", ".ttf")) and not exists(x))
			if missing:
				problem = missing[0] if len(missing) == 1 else f"{missing[0]} (+{len(missing) - 1})"
				break
		return problem

	def loadSkin(self):
		name = str(config.plugins.dreamplex.skin.value)
		source = self.getSkinFiles(name)
		wanted = source, getBoxResolution()
		if wanted != self.loadedSkin or not skinLoader.isLoaded():
			problem = None if name == "default" else self.checkSkin(name)
			if problem is not None:
				printl(f"skin {name} cannot be used: {problem}", self, "W")
				self.skinProblem = _("The DreamPlex skin '%s' cannot be used, the default skin is shown instead.") % name + f"\n\n{problem}"
			files = source if problem is None else self.getSkinFiles("default")
			if skinLoader.isLoaded():
				self.freePictures()
			self.useSkin(files)
			skinLoader.load(files[0], getSkinResolution(), getBoxResolution())
			registerPlexFonts()
			self.loadedSkin = wanted if problem is None else None

	def freePictures(self):
		"""enigma2 keeps the last 256 pictures: after some skins the graphics chip had no memory left, and the background was missing."""
		if clearPixmapCache is not None:
			clearPixmapCache()

	def useSkin(self, files):
		params = ElementTree.parse(files[1])
		Singleton().getSkinParamsInstance(params)
		loadSkinParams()
		scaleSkinParams(params)

	def initViewChoices(self):
		for name, viewType in (("defaultMovieView", "movies"), ("defaultShowView", "shows"), ("defaultMusicView", "music"), ("defaultMixedView", "mixed")):
			choices = [(str(index), _(view[0])) for index, view in enumerate(getAllViews(viewType))]
			item = getattr(config.plugins.dreamplex, name, None)
			if item is None:
				setattr(config.plugins.dreamplex, name, ConfigSelection(default="0", choices=choices))
			else:
				item.setChoices(choices, default="0")

	# libraries

	def registerLibraries(self):
		from .DP_LibMixed import DP_LibMixed
		from .DP_LibMovies import DP_LibMovies
		from .DP_LibMusic import DP_LibMusic
		from .DP_LibShows import DP_LibShows
		from .DP_Photos import DPS_Photos

		registerPlugin(Plugin(pid="movies", name=_("Movies"), start=DP_LibMovies, where=Plugin.MENU_MOVIES))
		registerPlugin(Plugin(pid="tvshows", name=_("TV Shows"), start=DP_LibShows, where=Plugin.MENU_TVSHOWS))
		registerPlugin(Plugin(pid="music", name=_("Music"), start=DP_LibMusic, where=Plugin.MENU_MUSIC))
		registerPlugin(Plugin(pid="pictures", name=_("Pictures"), start=DPS_Photos, where=Plugin.MENU_PICTURES))
		registerPlugin(Plugin(pid="mixed", name=_("Mixed"), start=DP_LibMixed, where=Plugin.MENU_MIXED))

	# log

	def logSettings(self):
		printl(f"version: {__version__}", self, "I")
		printl(f"box: {getBoxInformation()}", self, "I")
		printl(f"resolution: {getBoxResolution()} skin of the box: {resolveFilename(SCOPE_CURRENT_SKIN)}", self, "I")
		for name in ("boxName", "playerService", "logPlace", "logfolderpath", "mediafolderpath", "cachefolderpath", "configfolderpath", "playerTempPath", "showFilter", "autoLanguage", "stopLiveTvOnStartup", "playTheme", "playThemeMovies", "themeVideos", "fastScroll", "summerizeSections", "summerizeServers", "useCache", "usePicCache"):
			printl(f"{name}: {getattr(config.plugins.dreamplex, name).value}", self, "I")


environment = Environment()
