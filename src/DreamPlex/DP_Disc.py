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
from importlib import import_module
from importlib.util import find_spec
from os import listdir
from os.path import basename, dirname, getsize, isdir, isfile, join

from .DPH_Common import printl2 as printl


class Discs:
	"""
	Films that are a whole DVD or Blu-ray: an image or the folder of the disc. No
	player of streams knows them. Where the receiver has them mounted they go to
	the players of enigma2 for discs, with the menus of a DVD, or the player of
	the plugin gets the main film of a DVD.
	"""
	DVD, BLURAY, IMAGE = "dvd", "bluray", "image"  # an image does not say by its name which of the two it is
	EXTENSIONS = (".iso", ".img", ".nrg")
	PARTS = (".ifo", ".vob", ".bup")
	FOLDERS = {"VIDEO_TS": DVD, "BDMV": BLURAY}
	HEAD = 2 * 1024 * 1024  # the names of the first folders are in there
	LARGEST_DVD = 9 * 1000 ** 3
	PLAYERS = {
		DVD: (("Screens.DVD", "DVDPlayer"), ("Plugins.Extensions.DVDPlayer.plugin", "DVDPlayer")),
		BLURAY: (("Plugins.Extensions.BlurayPlayer.BlurayUi", "BlurayMain"), )
	}

	def getKindOfName(self, path):
		"""@param path: as the server has it, with any kind of slashes. @return: None for all that is no disc"""
		folder, x, name = path.replace("\\", "/").rstrip("/").rpartition("/")
		if name.lower().endswith(self.EXTENSIONS):
			kind = self.IMAGE
		elif name.lower().endswith(self.PARTS) and folder.rpartition("/")[2].upper() == "VIDEO_TS":
			kind = self.DVD
		else:
			kind = self.FOLDERS.get(name.upper())
		return kind

	def getTitlePath(self, path):
		"""@param path: as the server has it. @return: of a disc the folder with the name of the title, the servers name the one inside or a file of it, too"""
		separator = "\\" if "\\" in path else "/"
		parts = path.rstrip(separator).split(separator)
		inside = next((x for x, part in enumerate(parts) if x and part.upper() in self.FOLDERS), None)
		return separator.join(parts[:inside])

	def getDisc(self, path):
		"""Reads from the mounts of the network, so not on the main loop. @return: (kind, path for the player) or None"""
		path = path.rstrip("/")
		if path.lower().endswith(self.PARTS):
			path = dirname(path)
		result = None
		try:
			if isfile(path):
				result = self.getKindOfImage(path), path
			elif isdir(path):
				if basename(path).upper() in self.FOLDERS:
					path = dirname(path)
				kind = next((self.FOLDERS[x.upper()] for x in listdir(path) if x.upper() in self.FOLDERS and isdir(join(path, x))), None)
				result = kind and (kind, path)
		except OSError as e:
			printl(f"the disc can not be read: {e}", self, "W")
		return result

	def getFilm(self, path):
		"""Reads from the mounts, too. @return: the main film in the folder of a DVD, None if it can not be played like this"""
		try:
			from .DP_MainFilm import MainFilm  # only for those who play a DVD
			return MainFilm(path)
		except (OSError, ValueError) as e:
			printl(f"the main film of {path} can not be read: {e}", self, "W")
			return None

	def getKindOfImage(self, path):
		with open(path, "rb") as fd:
			head = fd.read(self.HEAD)
		if b"VIDEO_TS" in head:
			kind = self.DVD
		elif b"BDMV" in head or getsize(path) > self.LARGEST_DVD:
			kind = self.BLURAY
		else:
			kind = self.DVD
		return kind

	def getModule(self, kind):
		"""@return: (module, name of the screen) of the player this receiver has, or None"""
		for module, name in self.PLAYERS[kind]:
			try:
				if find_spec(module) is not None:
					return module, name
			except ImportError:  # not even the folder above it
				pass
		return None

	def open(self, session, callback, kind, path):
		module, name = self.getModule(kind)
		screen = getattr(import_module(module), name)  # only for those who play a disc
		printl(f"playing the disc {path} with {module}", self, "I")
		if kind == self.DVD:
			session.openWithCallback(callback, screen, dvd_filelist=[path])
		else:
			session.openWithCallback(callback, screen, path)


discs = Discs()
