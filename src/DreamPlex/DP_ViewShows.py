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

from . import _
from .DP_View import DP_View
from .DPH_Common import printl2 as printl


class DPS_ViewShows(DP_View):

	parentSeasonId = None
	grandparentTitle = None

	def __init__(self, session, libraryName, loadLibraryFnc, viewParams):
		DP_View.__init__(self, session, libraryName, loadLibraryFnc, viewParams)

		self.setTitle(_("Shows"))

	def _refresh(self):
		# for all view steps
		self["title"].setText(self.details.get("title", " "))
		self["tag"].setText(self.details.get("tagline", " "))
		self["shortDescription"].setText(self.details.get("summary", " "))

		self.setDuration()

		if self.details["currentViewMode"] == "ShowShows":
			printl("is ShowShows", self, "D")
			self["leafCount"].setText(self.details.get("leafCount", " "))
			self["viewedLeafCount"].setText(self.details.get("viewedLeafCount", " "))
			self["unviewedLeafCount"].setText(str(int(self.details.get("leafCount") or 0) - int(self.details.get("viewedLeafCount") or 0)))
			self["childCount"].setText(str(self.details.get("childCount", " ")))
			self["studio"].setText(self.details.get("studio", " "))
			self["genre"].setText(self.details.get("genre", " "))
			self["year"].setText(str(self.details.get("year", " - ")))

			self.parentSeasonId = self.details["ratingKey"]

			self.bname = self.details["ratingKey"]
			self.pname = self.details["ratingKey"]

			self.changeBackdrop = True
			self.changePoster = True
			self.resetPoster = True
			self.resetBackdrop = True

			if self.tagType != self.lastTagType:
				self.hideMediaFunctions()

			self.handlePopularityPixmaps()
			self.handleRatedPixmaps()

			# we use this for filtermode at startup
			self.filterableContent = True

		elif self.details["currentViewMode"] == "ShowSeasons":
			printl("is ShowSeasons", self, "D")
			if self.mediaContainer.get("title2") == self.details.get("title"):
				self.grandparentTitle = str(self.mediaContainer.get("title1", " "))
			else:
				self.grandparentTitle = str(self.mediaContainer.get("title2", " "))

			self["grandparentTitle"].setText(self.grandparentTitle)

			self["leafCount"].setText(self.details.get("leafCount", " "))
			self["viewedLeafCount"].setText(self.details.get("viewedLeafCount", " "))
			self["unviewedLeafCount"].setText(str(int(self.details.get("leafCount") or 0) - int(self.details.get("viewedLeafCount") or 0)))
			self["childCount"].setText(str(self.details.get("childCount", " ")))

			self.bname = self.parentSeasonId
			self.pname = self.details["ratingKey"]

			self.changeBackdrop = True
			self.changePoster = True
			self.resetPoster = False
			self.resetBackdrop = False

			if self.tagType != self.lastTagType:
				self.hideMediaFunctions()

			# we use this for filtermode at startup
			self.filterableContent = False

		elif self.tagType == "Directory":
			# "New" holds whole seasons next to the episodes, without a file
			self.pname = self.bname = self.details.get("ratingKey", "temp")
			self.changeBackdrop = self.changePoster = True
			self.resetPoster = self.resetBackdrop = True
			self.hideMediaPixmaps()
			if self.tagType != self.lastTagType:
				self.hideMediaFunctions()

		elif self.details["currentViewMode"] in ("ShowEpisodes", "ShowEpisodesDirect"):
			printl("is ShowEpisodes", self, "D")
			self["tag"].setText(str(self.mediaContainer.get("title2", " ")))
			self["writer"].setText(self.details.get("writer", " "))

			if self.details["currentViewMode"] == "ShowEpisodesDirect":
				self["tag"].setText(f"{_('Season')}: {self.details.get('parentIndex', ' ')}")
				self["title"].setText(str(self.details.get("grandparentTitle", " ")))
			else:
				if self.grandparentTitle is not None:
					self["grandparentTitle"].setText(self.grandparentTitle)

			self.setTechnicalDetails()

			self.bname = self.details["ratingKey"]
			if self.details["currentViewMode"] == "ShowEpisodesDirect":
				self.pname = self.details.get("grandparentRatingKey", self.bname)
			else:
				self.pname = self.details.get("parentRatingKey", self.bname)

			if self.currentViewType.endswith("Backdrop"):  # skins have own ones
				# we change this because the backdrops of episodes are low quality and will be very pixi
				self.changeBackdrop = False
			else:
				self.changeBackdrop = True

			self.changePoster = True
			self.resetPoster = False
			self.resetBackdrop = False

			self.showMediaPixmaps()

			if self.tagType != self.lastTagType:
				self.showMediaFunctions()

			# we use this for filtermode at startup
			self.filterableContent = True

		else:
			raise ValueError(f"unknown list: {self.details['currentViewMode']}")

		# now gather information for pictures
		self.getPictureInformationToLoad()

	def onLeave(self):
		super().onLeave()

		if self.viewStep >= 0:  # else the screen is closed
			self.restoreElementsInViewStep()

			# the lastTagType will be reset every time we switch to another view step
			self.lastTagType = None

			self.refresh()
