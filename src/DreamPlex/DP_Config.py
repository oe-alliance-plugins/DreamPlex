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
from copy import copy

from Components.config import config, ConfigDirectory, ConfigInteger, ConfigIP, ConfigPIN, ConfigSelection, ConfigSubList, ConfigSubsection, ConfigText, ConfigYesNo
from Tools.Directories import resolveFilename, SCOPE_PLUGINS

from . import _

defaultSkinsFolderPath = resolveFilename(SCOPE_PLUGINS, "Extensions/DreamPlex/skins")
defaultLogFolderPath = "/tmp/"
defaultCacheFolderPath = "/hdd/dreamplex/cache/"
defaultMediaFolderPath = "/hdd/dreamplex/media/"
defaultPlayerTempPath = "/hdd/dreamplex/"
defaultConfigFolderPath = "/hdd/dreamplex/config/"

config.plugins.dreamplex = ConfigSubsection()
config.plugins.dreamplex.about = ConfigSelection(default="1", choices=[("1", ">")])  # marks the headings in the settings, see DPH_SettingsGroups
config.plugins.dreamplex.debugMode = ConfigYesNo()
config.plugins.dreamplex.writeDebugFile = ConfigYesNo()
config.plugins.dreamplex.logMaxSize = ConfigSelection(default="10", choices=[("0", _("no limit"))] + [(str(x), f"{x} MB") for x in (1, 5, 10, 20, 50, 100)])
config.plugins.dreamplex.logKeep = ConfigSelection(default="1", choices=[(str(x), str(x)) for x in (0, 1, 2, 3, 5, 10)])
config.plugins.dreamplex.showInMainMenu = ConfigYesNo(default=True)
config.plugins.dreamplex.showInPlugins = ConfigYesNo(default=True)
config.plugins.dreamplex.showInExtensions = ConfigYesNo()
config.plugins.dreamplex.showFilter = ConfigYesNo(default=True)
config.plugins.dreamplex.autoLanguage = ConfigYesNo()
config.plugins.dreamplex.playTheme = ConfigYesNo()
config.plugins.dreamplex.playThemeMovies = ConfigYesNo()
config.plugins.dreamplex.themeVideos = ConfigYesNo()
config.plugins.dreamplex.showUnSeenCounts = ConfigYesNo()
config.plugins.dreamplex.fastScroll = ConfigYesNo()
config.plugins.dreamplex.liveTvInViews = ConfigYesNo()
config.plugins.dreamplex.rememberLibrary = ConfigYesNo(default=True)
config.plugins.dreamplex.wholePicture = ConfigYesNo()
config.plugins.dreamplex.dvdPlayer = ConfigSelection(default="film", choices=[("film", _("the main film, without menus")), ("menu", _("DVD player with the menus"))])
config.plugins.dreamplex.musicCover = ConfigYesNo(default=True)
config.plugins.dreamplex.threeD = ConfigYesNo(default=True)
config.plugins.dreamplex.menuLeft = ConfigYesNo()  # no longer set, it was the only style to choose
menuStyles = [("skin", _("as in the skin")), ("left", _("list on the left")), ("middle", _("list in the middle")), ("right", _("list on the right")), ("scroll", _("middle, scrolls through")), ("wide", _("bar"))]
config.plugins.dreamplex.mainMenuStyle = ConfigSelection(default="left" if config.plugins.dreamplex.menuLeft.value else "skin", choices=menuStyles)
config.plugins.dreamplex.serverMenuStyle = ConfigSelection(default="left" if config.plugins.dreamplex.menuLeft.value else "skin", choices=menuStyles)
config.plugins.dreamplex.heroBanner = ConfigYesNo(default=True)
config.plugins.dreamplex.serverStatus = ConfigYesNo(default=True)
config.plugins.dreamplex.similarAtEnd = ConfigYesNo(default=True)
config.plugins.dreamplex.screenSaver = ConfigSelection(default="5", choices=[("0", _("off")), ("1", _("1 minute"))] + [(str(x), _("%d minutes") % x) for x in (2, 5, 10, 15)])
config.plugins.dreamplex.screenSaverMode = ConfigSelection(default="hide", choices=[("hide", _("hide the menus, live TV is seen")), ("black", _("black with logo and clock"))])
config.plugins.dreamplex.colorsStage = ConfigYesNo(default=True)
config.plugins.dreamplex.colorsTitle = ConfigYesNo(default=True)
config.plugins.dreamplex.colorsCovers = ConfigYesNo()
config.plugins.dreamplex.colorsPosters = ConfigYesNo()
config.plugins.dreamplex.heroWithoutHidden = ConfigYesNo(default=True)
config.plugins.dreamplex.arrangeLibraries = ConfigYesNo()
config.plugins.dreamplex.useRelay = ConfigYesNo(default=True)
config.plugins.dreamplex.newTitles = ConfigYesNo()
config.plugins.dreamplex.displaySkin = ConfigYesNo()
config.plugins.dreamplex.displayPicture = ConfigSelection(default="beside", choices=[("beside", _("beside the title")), ("large", _("large, title and times below")), ("side", _("large, times on the right")), ("none", _("no picture"))])
config.plugins.dreamplex.displayArt = ConfigSelection(default="poster", choices=[("poster", _("Poster")), ("art", _("Background picture"))])
config.plugins.dreamplex.displayFont = ConfigSelection(default="normal", choices=[("normal", _("normal")), ("large", _("large")), ("xlarge", _("very large")), ("xxlarge", _("extra large"))])
config.plugins.dreamplex.displaySeconds = ConfigYesNo(default=True)
config.plugins.dreamplex.displayLongTitles = ConfigSelection(default="scroll", choices=[("scroll", _("let it scroll")), ("pages", _("page by page")), ("shrink", _("smaller text"))])
config.plugins.dreamplex.displayRuns = ConfigSelection(default="2", choices=[("0", _("no limit"))] + [(str(x), str(x)) for x in (1, 2, 3, 5)])
config.plugins.dreamplex.displayLabels = ConfigYesNo()
config.plugins.dreamplex.displayAlign = ConfigSelection(default="right", choices=[("right", _("right")), ("center", _("centered"))])
config.plugins.dreamplex.displayLines = ConfigYesNo(default=True)
config.plugins.dreamplex.displayBarColor = ConfigSelection(default="orange", choices=[("orange", _("orange")), ("red", _("red")), ("green", _("green")), ("blue", _("blue")), ("yellow", _("yellow")), ("cyan", _("cyan")), ("magenta", _("magenta")), ("white", _("white")), ("gradient", _("green to red"))])
config.plugins.dreamplex.displayBarFrame = ConfigSelection(default="white", choices=[("white", _("white")), ("grey", _("grey")), ("same", _("like the bar")), ("none", _("no frame"))])
for number, kind in enumerate(("clock", "end", "remaining", "none"), 1):
	setattr(config.plugins.dreamplex, f"displayRow{number}", ConfigSelection(default=kind, choices=[("none", _("nothing")), ("clock", _("Time")), ("date", _("Date")), ("end", _("Ends at")), ("remaining", _("Remaining")), ("elapsed", _("Played")), ("length", _("Length")), ("percent", _("Done"))]))
	setattr(config.plugins.dreamplex, f"displayRowSize{number}", ConfigSelection(default="100", choices=[(str(x), f"{x} %") for x in range(50, 101, 10)]))
config.plugins.dreamplex.coverSize = ConfigSelection(default="Normal", choices=[("Small", _("small")), ("Normal", _("normal")), ("Large", _("large"))])
config.plugins.dreamplex.startWithFilterMode = ConfigYesNo()
config.plugins.dreamplex.summerizeSections = ConfigYesNo(default=True)
config.plugins.dreamplex.summerizeServers = ConfigYesNo(default=True)
config.plugins.dreamplex.stopLiveTvOnStartup = ConfigYesNo()
config.plugins.dreamplex.useCache = ConfigYesNo(default=True)
config.plugins.dreamplex.usePicCache = ConfigYesNo(default=True)
config.plugins.dreamplex.useBackdropVideos = ConfigYesNo()
config.plugins.dreamplex.showDetailsInList = ConfigYesNo()
config.plugins.dreamplex.showDetailsInListDetailType = ConfigSelection(default="1", choices=[("1", _("user")), ("2", _("server"))])
config.plugins.dreamplex.boxName = ConfigText(default="DreamPlex", visible_width=50, fixed_size=False)
config.plugins.dreamplex.lcd4linux = ConfigYesNo()
config.plugins.dreamplex.clientIdentifier = ConfigText()  # how plex.tv and the servers know this receiver, made at the first use
config.plugins.dreamplex.exitFunction = ConfigSelection(default="0", choices=[("0", _("Nothing")), ("1", _("stop playback, return to library")), ("3", _("ask first, then stop playback")), ("2", _("search library while playing"))])
config.plugins.dreamplex.okShowsInfo = ConfigYesNo()

skipChoices = [("0", _("off")), ("1", _("ask")), ("2", _("automatically"))]
config.plugins.dreamplex.skipIntro = ConfigSelection(default="1", choices=skipChoices)
config.plugins.dreamplex.skipCredits = ConfigSelection(default="1", choices=skipChoices)
config.plugins.dreamplex.nextTitleCountdown = ConfigSelection(default="0", choices=[("0", _("off"))] + [(str(x), _("%d seconds") % x) for x in (5, 10, 15, 20, 30)])
config.plugins.dreamplex.photoSeconds = ConfigSelection(default="6", choices=[(str(x), _("%d seconds") % x) for x in (3, 4, 5, 6, 8, 10, 15, 20, 30, 60)])
config.plugins.dreamplex.playerService = ConfigSelection(default="4097", choices=[("4097", _("Default")), ("5001", "ServiceApp gstplayer"), ("5002", "ServiceApp exteplayer3"), ("5002dts", _("exteplayer3 only for DTS and TrueHD"))])

config.plugins.dreamplex.skinfolderpath = ConfigDirectory(default=defaultSkinsFolderPath)

config.plugins.dreamplex.remoteAgent = ConfigYesNo()
config.plugins.dreamplex.remotePort = ConfigInteger(default=32400, limits=(1, 65535))

config.plugins.dreamplex.logfolderpath = ConfigDirectory(default=defaultLogFolderPath, visible_width=50)
# a folder chosen before there were these choices stays in use
config.plugins.dreamplex.logPlace = ConfigSelection(
	default="/tmp/" if config.plugins.dreamplex.logfolderpath.value == defaultLogFolderPath else "own",
	choices=[("/tmp/", "/tmp"), ("/home/root/logs/", "/home/root/logs"), ("/hdd/", "/hdd"), ("enigma2", _("Folder for the logs of enigma2")), ("own", _("Own folder"))]
)
config.plugins.dreamplex.cachefolderpath = ConfigDirectory(default=defaultCacheFolderPath, visible_width=50)
config.plugins.dreamplex.mediafolderpath = ConfigDirectory(default=defaultMediaFolderPath, visible_width=50)
config.plugins.dreamplex.configfolderpath = ConfigDirectory(default=defaultConfigFolderPath, visible_width=50)
config.plugins.dreamplex.playerTempPath = ConfigDirectory(default=defaultPlayerTempPath, visible_width=50)

config.plugins.dreamplex.entriescount = ConfigInteger(0)
config.plugins.dreamplex.Entries = ConfigSubList()


def initServerEntryConfig():

	config.plugins.dreamplex.Entries.append(ConfigSubsection())
	i = len(config.plugins.dreamplex.Entries) - 1

	defaultName = "PlexServer"
	defaultIp = [192, 168, 0, 1]
	defaultPort = 32400

	# SERVER SETTINGS
	# The network drives and the Home users belong to this id. It is saved also when it is the default:
	# that is the position in the list, and it changes when a server before this one is deleted
	usedIds = {x.id.value for x in config.plugins.dreamplex.Entries[:i]}
	config.plugins.dreamplex.Entries[i].id = ConfigInteger(i)
	config.plugins.dreamplex.Entries[i].id.save_forced = True
	if config.plugins.dreamplex.Entries[i].id.value in usedIds:
		config.plugins.dreamplex.Entries[i].id.value = max(usedIds) + 1
	config.plugins.dreamplex.Entries[i].state = ConfigYesNo(default=True)
	config.plugins.dreamplex.Entries[i].autostart = ConfigYesNo()
	config.plugins.dreamplex.Entries[i].exitClosesPlugin = ConfigYesNo()
	config.plugins.dreamplex.Entries[i].name = ConfigText(default=defaultName, visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].serverKind = ConfigSelection(default="plex", choices=[("plex", "Plex"), ("jellyfin", "Jellyfin"), ("emby", "Emby")])
	config.plugins.dreamplex.Entries[i].connectionType = ConfigSelection(default="0", choices=[("0", _("IP")), ("1", _("DNS")), ("2", _("plex.tv"))])
	config.plugins.dreamplex.Entries[i].ip = ConfigIP(default=defaultIp)
	config.plugins.dreamplex.Entries[i].dns = ConfigText(default="my.dns.url", visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].port = ConfigInteger(default=defaultPort, limits=(1, 65535))
	config.plugins.dreamplex.Entries[i].playbackType = ConfigSelection(default="0", choices=[("0", _("Streamed")), ("1", _("Transcoded")), ("2", _("Direct Local"))])
	config.plugins.dreamplex.Entries[i].localAuth = ConfigYesNo()
	config.plugins.dreamplex.Entries[i].machineIdentifier = ConfigText(visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].loadExtraData = ConfigSelection(default="0", choices=[("0", _("None")), ("1", _("Server")), ("2", "YouTube")])

	config.plugins.dreamplex.Entries[i].libraryOrder = ConfigText(visible_width=50, fixed_size=False)  # see DP_LibraryOrder
	config.plugins.dreamplex.Entries[i].srtRenamingForDirectLocal = ConfigYesNo()
	config.plugins.dreamplex.Entries[i].subtitlesLanguage = ConfigText(default="de", visible_width=10, fixed_size=False)
	config.plugins.dreamplex.Entries[i].useForcedSubtitles = ConfigYesNo(default=True)

	# Jellyfin and Emby. The token is only for the user and the server it was given for
	config.plugins.dreamplex.Entries[i].userName = ConfigText(visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].userPassword = ConfigText(visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].userId = ConfigText(visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].userToken = ConfigText(visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].userTokenOwner = ConfigText(visible_width=50, fixed_size=False)

	# plex.tv
	config.plugins.dreamplex.Entries[i].myplexUrl = ConfigText(default="plex.tv", visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].myplexUsername = ConfigText(visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].myplexId = ConfigInteger(default=0, limits=(1, 999999999999))
	config.plugins.dreamplex.Entries[i].myplexPassword = ConfigText(visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].myplexPinProtect = ConfigYesNo()
	config.plugins.dreamplex.Entries[i].myplexPin = ConfigPIN(default=0000)
	config.plugins.dreamplex.Entries[i].myplexToken = ConfigText(visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].myplexLocalToken = ConfigText(visible_width=50, fixed_size=False)
	# manually entered X-Plex-Token, wins over any other token source
	config.plugins.dreamplex.Entries[i].accessToken = ConfigText(visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].myplexTokenUsername = ConfigText(visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].myplexHomeUsers = ConfigYesNo()
	config.plugins.dreamplex.Entries[i].protectSettings = ConfigYesNo()
	config.plugins.dreamplex.Entries[i].askForUser = ConfigYesNo()
	config.plugins.dreamplex.Entries[i].settingsPin = ConfigPIN(default=0000)
	config.plugins.dreamplex.Entries[i].myplexCurrentHomeUser = ConfigText(visible_width=50, fixed_size=False)
	config.plugins.dreamplex.Entries[i].myplexCurrentHomeUserAccessToken = ConfigText(visible_width=4)
	config.plugins.dreamplex.Entries[i].myplexCurrentHomeUserId = ConfigInteger(default=0, limits=(1, 999999999999))

	# the server only accepts https ("secure connections: required")
	config.plugins.dreamplex.Entries[i].secureConnection = ConfigYesNo()

	# STREAMED
	config.plugins.dreamplex.Entries[i].convertSound = ConfigYesNo()
	config.plugins.dreamplex.Entries[i].convertSoundFiles = ConfigSelection(default="all", choices=[("all", _("All files")), ("ts", _("Only .ts and .m2ts"))])

	# TRANSCODED
	config.plugins.dreamplex.Entries[i].universalTranscoder = ConfigYesNo(default=True)

	# old transcoder settings
	config.plugins.dreamplex.Entries[i].quality = ConfigSelection(default="7", choices=[("0", "64 kbps, 128p, 3fps"), ("1", "96 kbps, 128p, 12fps"), ("2", "208 kbps, 160p, 15fps"), ("3", "320 kbps, 240p"), ("4", "720 kbps, 320p"), ("5", "1.5 Mbps, 480p"), ("6", "2 Mbps, 720p"), ("7", "3 Mbps, 720p"), ("8", "4 Mbps, 720p"), ("9", "8 Mbps, 1080p"), ("10", "10 Mbps, 1080p"), ("11", "12 Mbps, 1080p"), ("12", "20 Mbps, 1080p")])
	config.plugins.dreamplex.Entries[i].segments = ConfigInteger(default=5, limits=(1, 10))

	# universal transcoder settings
	config.plugins.dreamplex.Entries[i].uniQuality = ConfigSelection(default="6", choices=[("0", "420x240, 320 kbps"), ("1", "576x320, 720 kbps"), ("2", "720x480, 1.5 Mbps"), ("3", "1024x768, 2 Mbps"), ("4", "1280x720, 3 Mbps"), ("5", "1280x720, 4 Mbps"), ("6", "1920x1080, 8 Mbps"), ("7", "1920x1080, 10 Mbps"), ("8", "1920x1080, 12 Mbps"), ("9", "1920x1080, 20 Mbps")])
	# codec the universal transcoder should encode to. h264 is what every
	# server and decoder handles; hevc needs a Plex Pass server with hardware
	# encoding enabled and is silently ignored (falling back to h264) when the
	# server cannot honour it - see getTranscodeProfileExtra()
	config.plugins.dreamplex.Entries[i].transcodeVideoCodec = ConfigSelection(default="h264", choices=[("h264", _("H.264 (compatible)")), ("hevc", _("HEVC/H.265 (experimental)"))])
	# hevc carries the same picture in clearly less bitrate, so its ladder
	# spends that on resolution instead: every step shows what h264 shows one
	# or two steps higher, and the top ones go beyond 1080p
	config.plugins.dreamplex.Entries[i].uniQualityHevc = ConfigSelection(default="5", choices=[("0", "568x320, 320 kbps"), ("1", "720x480, 720 kbps"), ("2", "1280x720, 1.5 Mbps"), ("3", "1280x720, 2 Mbps"), ("4", "1920x1080, 3 Mbps"), ("5", "1920x1080, 4 Mbps"), ("6", "2560x1440, 8 Mbps")])

	# WOL
	config.plugins.dreamplex.Entries[i].wol = ConfigYesNo()
	config.plugins.dreamplex.Entries[i].wol_mac = ConfigText(default="00AA00BB00CC", visible_width=12, fixed_size=False)
	config.plugins.dreamplex.Entries[i].wol_delay = ConfigInteger(default=60, limits=(1, 180))

	config.plugins.dreamplex.Entries[i].syncMovies = ConfigYesNo(default=True)
	config.plugins.dreamplex.Entries[i].syncShows = ConfigYesNo(default=True)
	config.plugins.dreamplex.Entries[i].syncMusic = ConfigYesNo(default=True)

	return config.plugins.dreamplex.Entries[i]


def copyServerEntryConfig(source):
	"""A new entry with the settings of another one, for a second user. The Home user of the first one stays with it."""
	entry = initServerEntryConfig()
	for name, item in source.dict().items():
		if name != "id" and not name.startswith("myplexCurrentHomeUser"):
			entry.dict()[name].value = copy(item.value)
	entry.name.value = f"{source.name.value} 2"
	return entry


def initPlexServerConfig():
	"""The entries have to exist at the start of enigma2, also when nobody opens
	the plugin: a ConfigSubList only saves what it holds, so the next save of
	any other setting would lose the servers."""
	while len(config.plugins.dreamplex.Entries) < config.plugins.dreamplex.entriescount.value:
		initServerEntryConfig()
	# all of them are loaded. Else a server that is added after another one was deleted gets its settings
	config.plugins.dreamplex.Entries.stored_values = {}
