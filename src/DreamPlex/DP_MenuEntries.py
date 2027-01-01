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
from .DPH_Common import printl2 as printl

# GLOBAL
gPlugins = []


def registerPlugin(plugin):
	printl(f"registered: name={plugin.name} where={plugin.where}", "DP_MenuEntries::registerPlugin", "D")
	gPlugins.append(plugin)


def getPlugin(pid, where):
	return next((x for x in gPlugins if x.pid == pid and x.where == where), None)


class Plugin:
	# constants
	MENU_SERVER = 1
	MENU_PICTURES = 3
	MENU_MUSIC = 4
	MENU_MOVIES = 5
	MENU_TVSHOWS = 6
	MENU_SYSTEM = 7
	MENU_FILTER = 8
	MENU_MIXED = 10
	MENU_SERVERFILTER = 11
	MENU_MAIN = 12

	pid = None
	name = None
	desc = None
	start = None
	fnc = None
	where = None

	def __init__(self, pid, name=None, desc=None, start=None, where=None, fnc=None):
		self.pid = pid
		self.name = name
		self.desc = name if desc is None else desc
		self.start = start
		self.fnc = fnc
		self.where = where
