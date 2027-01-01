# -*- coding: utf-8 -*-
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
from urllib.parse import quote_plus

from enigma import eServiceReference, eTimer, iPlayableService

from Components.config import config
from Components.ServiceEventTracker import ServiceEventTracker

from .DPH_Common import printl2 as printl, runInThread
from .DPH_Singleton import Singleton


class PlaysThemes:
	"""The music or the video of a film or a show while the cursor rests on it, for the lists and the walls."""

	playing = None  # the screen that has started one
	THEME_DELAY = 700  # ms, not a request to the server for each title that is passed on the way
	themeTimer = None
	themeEvents = None
	themeReference = None  # what was started last
	themeIsVideo = False
	lastPlayedTheme = None
	sessionData = False  # of a film that goes on behind the list

	def getThemeData(self):
		"""@return: the selected title"""
		return self.details

	def canShowThemeVideo(self):
		return False

	def showThemeVideo(self):
		"""Its picture is there."""

	def hideThemeVideo(self):
		"""It has ended, or something else is played."""

	def isThemeWanted(self, data):
		setting = {"show": config.plugins.dreamplex.playTheme, "movie": config.plugins.dreamplex.playThemeMovies}.get(data.get("type"))
		return setting is not None and setting.value and not self.sessionData

	def followTheme(self):
		"""Another title was selected. The music of a show goes on in its seasons."""
		data = self.getThemeData()
		if self.themeIsVideo and data.get("theme") != self.lastPlayedTheme:
			self.stopTheme()  # its picture belongs to the title before
			self.lastPlayedTheme = None
		if self.isThemeWanted(data):
			if self.themeTimer is None:
				self.themeTimer = eTimer()
				self.themeTimer.callback.append(self.playTheme)
			self.themeTimer.start(self.THEME_DELAY, True)
		else:
			self.stopThemeTimer()

	def stopThemeTimer(self):
		if self.themeTimer is not None:
			self.themeTimer.stop()

	def playTheme(self):
		data = self.getThemeData()
		theme = data.get("theme")
		if self.execing and theme != self.lastPlayedTheme:
			printl(f"theme: {theme}", self, "D")
			self.lastPlayedTheme = theme
			if theme:
				plexInstance, withVideo = Singleton().getPlexInstance(), self.canShowThemeVideo()
				runInThread(lambda: plexInstance.getTheme(data, withVideo), lambda found, error: self.startTheme(found, data), screen=self)
			else:
				self.stopTheme()

	def startTheme(self, found, data):
		"""@param found: address and whether it is a video"""
		if data is self.getThemeData() and self.execing and self.isThemeWanted(data):
			self.stopTheme()
			url, isVideo = found or ("", False)
			if url:
				if self.themeEvents is None:
					self.themeEvents = ServiceEventTracker(screen=self, eventmap={
						iPlayableService.evUpdatedInfo: self.onThemePicture,  # not each receiver tells the size of the picture
						iPlayableService.evEOF: self.stopTheme,
						iPlayableService.evStart: self.onServiceStart
					})
				self.session.nav.stopService()
				self.themeReference = eServiceReference(f"4097:0:0:0:0:0:0:0:0:0:{quote_plus(url)}")
				self.themeIsVideo = isVideo
				PlaysThemes.playing = self
				self.session.nav.playService(self.themeReference)

	def isThemeRunning(self):
		"""Not when a film, a trailer or live TV has taken its place."""
		current = self.session.nav.getCurrentlyPlayingServiceReference() if self.themeReference is not None else None
		return current is not None and current.toString() == self.themeReference.toString()

	def onServiceStart(self):
		if not self.isThemeRunning():
			self.endTheme()

	def onThemePicture(self):
		if self.themeIsVideo and self.isThemeRunning():
			self.showThemeVideo()

	def endTheme(self):
		if self.themeIsVideo:
			self.themeIsVideo = False
			self.hideThemeVideo()

	def stopTheme(self):
		if self.isThemeRunning():
			self.session.nav.stopService()
			self.endTheme()

	def leaveTheme(self):
		self.stopThemeTimer()
		self.stopTheme()
		if PlaysThemes.playing is self:
			PlaysThemes.playing = None

	@staticmethod
	def makeRoom():
		"""For the player: it may have questions before it starts, and the page of a title has no theme of its own."""
		if PlaysThemes.playing is not None:
			PlaysThemes.playing.stopTheme()
