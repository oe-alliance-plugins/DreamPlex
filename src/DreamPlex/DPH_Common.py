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
from binascii import unhexlify
from collections import deque
from datetime import datetime
from glob import escape, glob
from ipaddress import ip_address
from os import makedirs, remove, replace, unlink
from os.path import exists, getsize, isdir, isfile, join
from re import compile as reCompile, IGNORECASE, sub
from shutil import copyfileobj
from socket import AF_INET, SOCK_DGRAM, socket
from ssl import CERT_NONE, create_default_context
from struct import error as StructError, unpack
from sys import _getframe
from threading import current_thread, Lock, main_thread, RLock, Thread
from time import gmtime, monotonic, strftime
from traceback import format_exception
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from uuid import uuid4
from xml.etree import ElementTree as etree

from enigma import addFont, getDesktop, loadJPG, loadPNG, loadSVG

from Components.config import config
from Tools.Directories import resolveFilename, SCOPE_PLUGINS

try:
	from twisted.internet import reactor
except ImportError:
	reactor = None

from . import DP_Config, __version__  # noqa: F401 (DP_Config creates the settings the log asks for)
from .DPH_Singleton import Singleton

# CONSTANTS
skinAuthors = ""
skinResolution = "HD"
skinHighlightedColor = "#e69405"
skinSelectedColor = "#e69405"
skinNormalColor = "#ffffff"
g_boxData = None
screens = []
liveTv = None
STARTING_MESSAGE = ">>>>>>>>>>"
CLOSING_MESSAGE = "<<<<<<<<<<"
LONGEST_LINE = 1500  # letters in the log, but for errors
WORTH_A_LINE = 0.05  # seconds

SECRET_PATTERNS = (
	# X-Plex-Token=abc, 'X-Plex-Token': 'abc', b'X-Plex-Token': b'abc', accessToken="abc", token: abc, X-Plex-Token%3Dabc
	reCompile(r"((?:token|password|api_?key|\bpw|secret)[\"']?\s*(?:[=:]|%3D)\s*b?[\"']?)(?!None\b)((?:(?!%26)[^\s\"'&<>,}])+)", IGNORECASE),
	reCompile(r"((?:email|\bpin)[\"']?\s*[=:]\s*[\"'])([^\"']+)", IGNORECASE),  # of the Home users
	reCompile(r"([?&]pin=)([^\s\"'&<>,}]+)"),  # of a Home user
	reCompile(r"(Basic )([A-Za-z0-9+/=]{4,})"),
)


def maskSecrets(text):
	"""Tokens and passwords never reach the log: users post it in forums."""
	text = str(text)
	for pattern in SECRET_PATTERNS:
		text = pattern.sub(r"\1********", text)
	return text


sslContexts = {}


def getSslContext(host):
	"""plex.tv and Emby Connect get account data, so their certificate is checked. A server in
	the local network has no certificate that fits its address."""
	name = host.partition(":")[0].lower()
	verified = f".{name}".endswith((".plex.tv", ".plex.direct", ".emby.media"))
	if verified not in sslContexts:  # reading the list of authorities takes time on a receiver
		context = create_default_context()
		if not verified:
			context.check_hostname = False
			context.verify_mode = CERT_NONE
		sslContexts[verified] = context
	return sslContexts[verified]


def printl2(string, parent=None, dmode="D", obfuscate=False):
	"""
	@param string: hand big objects over as they are, their text is made only if the log is on
	@param parent: the object it is about, or a text
	@param dmode: E error, W warning, I important information, D for debugging, S start and C end of something
	"""

	if config.plugins.dreamplex.debugMode.value:

		string = maskSecrets(string)

		if obfuscate is True:
			# only the name stays readable, also with a short password
			head, sep, value = string.partition(": ")
			string = f"{head}{sep}********" if sep else "********"

		if parent is None:
			out = string
		elif isinstance(parent, str):
			out = f"{parent} -> {string}"
		else:
			out = f"{type(parent).__name__}::{_getframe(1).f_code.co_name} -> {string}"
		if len(out) > LONGEST_LINE and dmode != "E":
			out = f"{out[:LONGEST_LINE]} ... ({len(out)} letters)"
		if current_thread() is not main_thread():
			out = f"[{current_thread().name}] {out}"
		out += {"S": STARTING_MESSAGE, "C": CLOSING_MESSAGE}.get(dmode, "")

		print(f"[DreamPlex] {dmode}  {out}")
		logFile.write(dmode, out)


def printError(error, parent=None):
	"""An error nobody has thought of: the way to it is in both logs, in the one of enigma2 always."""
	text = maskSecrets("".join(format_exception(type(error), error, error.__traceback__)).rstrip())
	if config.plugins.dreamplex.debugMode.value:
		printl2(text, parent, "E")
	else:
		print(f"[DreamPlex] E  {text}")


def getSizedUrl(url, width, height):
	"""
	@param url: of a picture as the lists have it, with 999 as its size
	"""
	return url.replace("idth=999&", f"idth={width}&").replace("eight=999", f"eight={height}")


def getMilliseconds(begin):
	"""@param begin: monotonic() at the start"""
	return f"{(monotonic() - begin) * 1000:.0f} ms"


def isScreenClosed(screen):
	"""
	True once enigma2 has closed a screen: Screen.doClose() takes its session
	away, destroys its elements and empties its __dict__, so it is left with
	what its class defines and no more.
	"""
	return getattr(screen, "session", None) is None


def runInThread(work, onDone, screen=None):
	"""
	Run a blocking call (network I/O) in a worker thread and deliver the
	result back on the enigma2 main loop.

	DreamPlex talks to the PMS and to plex.tv synchronously. Done on the
	main thread that freezes the whole enigma2 GUI while a request is in
	flight - and a long enough freeze makes enigma2 die (the image's hang
	detector kills it), which is exactly what an unreachable plex.tv used
	to do. Keep the callers' logic untouched, just move the waiting off
	the main loop.

	@param work: callable executed in the worker thread
	@param onDone: callable(result, error) executed on the main loop
	@param screen: the screen that asks. EXIT works while the answer is on its
		way, and onDone is not called for a screen that was closed meanwhile
	"""

	name = getattr(work, "__qualname__", type(work).__name__).replace(".<locals>", "").replace(".<lambda>", "")

	def deliver(result, error):
		if error is not None and not isinstance(error, OSError):
			printError(error, "DPH_Common::runInThread")
		if screen is not None and isScreenClosed(screen):
			printl2(f"the screen was closed meanwhile, its answer is dropped (error: {error})", "DPH_Common::runInThread", "D")
			return
		begin = monotonic()
		onDone(result, error)
		if monotonic() - begin > WORTH_A_LINE:
			printl2(f"{name}: the interface waited {getMilliseconds(begin)}", "DPH_Common::runInThread", "D")

	if reactor is None:
		# no reactor (offline tests): stay synchronous
		try:
			deliver(work(), None)
		except Exception as e:
			deliver(None, e)

		return

	def worker():
		begin = monotonic()
		try:
			result, error = work(), None
		except Exception as e:
			result, error = None, e
		if monotonic() - begin > WORTH_A_LINE:
			printl2(f"{getMilliseconds(begin)} in the background", "DPH_Common::runInThread", "D")

		# hop back onto the main loop before touching any GUI state
		reactor.callFromThread(deliver, result, error)

	thread = Thread(target=worker, name=name)
	thread.daemon = True
	thread.start()


def downloadToFile(url, target, headers=None, onDone=None, screen=None, inThread=True):
	"""
	Load a picture in a worker thread. The file appears under its name only
	when it is complete: half a cover used to stay in the cache for good.

	@param onDone: callable(target, error) executed on the main loop
	@param inThread: False for a caller that is in a worker thread itself, onDone is called there
	"""
	def work():
		part = f"{target}.{uuid4().hex[:8]}.part"
		begin = monotonic()
		try:
			with urlopen(Request(url, headers=headers or {}), timeout=20, context=getSslContext(urlparse(url).netloc)) as response, open(part, "wb") as localFile:
				copyfileobj(response, localFile)
			if not getsize(part):
				raise OSError("empty answer")
			printl2(f"{getsize(part)} bytes after {getMilliseconds(begin)}: {url}", "DPH_Common::downloadToFile", "D")
			replace(part, target)
		finally:
			if exists(part):
				remove(part)
		return target

	def deliver(result, error):
		if error is not None:
			printl2(f"download failed: {error}", "DPH_Common::downloadToFile", "W")
		if onDone is not None:
			onDone(target, error)

	if inThread:
		runInThread(work, deliver, screen)
	else:
		try:
			result, error = work(), None
		except Exception as e:
			result, error = None, e
		deliver(result, error)


def callOnMainLoop(function, *args):
	"""
	From a worker thread: have this done on the enigma2 main loop. It is done
	before the onDone of the runInThread() that the thread belongs to.
	"""
	if reactor is None:  # no reactor (offline tests), no other thread
		function(*args)
	else:
		reactor.callFromThread(function, *args)


def fireAndForget(work):
	"""
	Run a blocking call in a worker thread and ignore its result. Used for
	reports we do not need an answer from (progress/scrobble, transcoder
	keep-alive) - they must never stall the GUI.
	"""
	def onDone(result, error):
		if error is not None:
			printl2(f"background request failed: {error}", "DPH_Common::fireAndForget", "W")

	runInThread(work, onDone)


class SessionReports:
	"""The reports that tell the server how a playback is going - playing,
	paused, stopped, tear the transcode down - sent one at a time, in the
	order they were handed in.

	Each of them used to leave on a thread of its own (fireAndForget), and
	nothing kept two of them in order: a "playing" report handed in just
	before the stop could reach the server after the "stopped" one, and so
	could one handed in just before a pause. Written by the DreamFin fork,
	which shares this player and read that in its own server's log; the
	class is the same in both.

	One worker thread at a time empties the queue and ends when nothing is
	left, so none sits waiting between two playbacks - and the caller never
	waits: these are still requests whose answer nobody needs.

	A progress report carries the key of its playback. The newest one takes
	the place of an older one still waiting (a slow server is not owed a
	backlog), and close() of that playback throws the waiting one away and
	refuses any that comes later: after the stop there is no progress.

	The work handed in runs LATER, on the worker: whatever it says - which
	title, which playback - has to be read when it is handed in, not when it
	runs. By then the player may be busy with the next title.
	"""

	CLOSED_KEPT = 8  # playbacks whose late progress is still refused

	def __init__(self):
		self._lock = Lock()
		self._queue = deque()
		self._working = False
		self._waiting = {}  # playback -> its progress entry still in the queue
		self._closed = deque(maxlen=self.CLOSED_KEPT)

	def send(self, work):
		"""Queue a report that has to go out, after all those before it."""
		with self._lock:
			self._queue.append([None, work])
			self._wake()

	def sendProgress(self, playback, work):
		"""Queue a progress report of that playback. False when it is not
		going to be sent, because the playback has been closed."""
		if playback is None:
			self.send(work)
			return True

		with self._lock:
			if playback in self._closed:
				return False

			waiting = self._waiting.get(playback)
			if waiting is not None:
				# same place in the queue, newer position
				waiting[1] = work
				return True

			entry = [playback, work]
			self._waiting[playback] = entry
			self._queue.append(entry)
			self._wake()

		return True

	def close(self, playback):
		"""That playback is over: forget its progress report still waiting,
		refuse the ones to come. The one being sent right now is not undone -
		it left first, and whatever is queued next goes out after it."""
		if playback is None:
			return

		with self._lock:
			if playback not in self._closed:
				self._closed.append(playback)

			waiting = self._waiting.pop(playback, None)
			if waiting is not None:
				self._queue = deque(entry for entry in self._queue if entry is not waiting)

	def _wake(self):
		# the lock is held
		if self._working:
			return

		self._working = True
		thread = Thread(target=self._work)
		thread.daemon = True
		try:
			thread.start()
		except Exception as e:
			# no thread to be had: the queue keeps what it has, and the next
			# report handed in tries again
			self._working = False
			printl2(f"no worker for the session reports: {e}", "DPH_Common::SessionReports", "W")

	def _work(self):
		while True:
			with self._lock:
				if not self._queue:
					self._working = False
					return

				playback, work = self._queue.popleft()
				if playback is not None:
					self._waiting.pop(playback, None)

			try:
				work()
			except Exception as e:
				printl2(f"session report failed: {e}", "DPH_Common::SessionReports", "W")


sessionReports = SessionReports()


def getVersion():
	return __version__


def getSkinAuthors():
	return skinAuthors


def getSkinHighlightedColor():
	return skinHighlightedColor


def getSkinSelectedColor():
	"""Behind the selected line of a list, for skins that show it other than what is highlighted."""
	return skinSelectedColor


def getSkinNormalColor():
	return skinNormalColor


def getSkinResolution():
	return skinResolution


def revokeCacheFiles():
	for filename in glob(join(escape(config.plugins.dreamplex.cachefolderpath.value), "*.cache")):
		try:
			unlink(filename)
		except OSError as e:
			printl2(f"{filename} can not be deleted: {e}", "DPH_Common::revokeCacheFiles", "E")


class LogFile:
	"""
	dreamplex.log in the folder of the settings. Each start and each time the
	maximum size is reached begins a new one, the last ones stay as
	dreamplex_former.log, dreamplex_former2.log and so on.
	"""

	MOST_KEPT = 10

	def __init__(self):
		self.lock = RLock()  # the threads write as well
		self.handle = None
		self.size = 0
		self.day = None

	def getFolder(self):
		place = config.plugins.dreamplex.logPlace.value
		if place == "enigma2":
			crash = getattr(config, "crash", None)
			folder = crash.debug_path.value if hasattr(crash, "debug_path") else "/home/root/logs/"
		elif place == "own":
			folder = config.plugins.dreamplex.logfolderpath.value
		else:
			folder = place
		return folder

	def getPath(self, age):
		name = f"dreamplex_former{age if age > 1 else ''}.log" if age else "dreamplex.log"
		return join(self.getFolder(), name)

	def start(self):
		self.close()
		keep = int(config.plugins.dreamplex.logKeep.value)
		for age in range(max(keep, 1), self.MOST_KEPT + 1):
			if exists(self.getPath(age)):
				remove(self.getPath(age))
		for age in range(keep, 0, -1):
			if exists(self.getPath(age - 1)):
				replace(self.getPath(age - 1), self.getPath(age))
		self.handle = open(self.getPath(0), "w", encoding="utf-8", errors="replace")
		self.size = 0
		self.day = None

	def close(self):
		if self.handle is not None:
			self.handle.close()
			self.handle = None

	def write(self, dmode, out):
		"""
		@param dmode: see printl2()
		@param out: message string
		"""
		if config.plugins.dreamplex.writeDebugFile.value:
			with self.lock:
				try:
					limit = int(config.plugins.dreamplex.logMaxSize.value) * 1024 * 1024
					# the folder can be another one since the last line
					if self.handle is None or 0 < limit <= self.size or self.handle.name != self.getPath(0):
						self.start()
					now = datetime.now()
					line = f"{now:%H:%M:%S.%f}  >>> {dmode} <<<  {out}\n"
					if now.date() != self.day:
						self.day = now.date()
						line = f"===== {self.day} =====\n{line}"
					self.handle.write(line)
					self.handle.flush()
					self.size += len(line)

				except Exception as ex:
					# not saved: the folder may be there again after the next start
					config.plugins.dreamplex.writeDebugFile.value = False
					self.handle = None

					printl2(f"Exception({type(ex)}): {ex}", "LogFile::write", "E")


logFile = LogFile()


def testPlexConnectivity(ip, port):
	"""
	test if the plex server is online on the specified port

	@param ip: e.g. 192.168.0.1
	@param port: e.g. 32400
	@return: bool
	"""

	sock = socket()

	printl2(f"IP => {ip}", "DPH_Common::testPlexConnectivity", "I")
	printl2(f"PORT => {port}", "DPH_Common::testPlexConnectivity", "I")

	try:
		sock.settimeout(5)
		sock.connect((ip, port))
		sock.close()

		return True
	except (OSError, OverflowError) as e:  # OverflowError: a port past 65535, which the settings took up to 2.3.28 and is still loaded from there
		printl2(f"Strange error creating socket: {e}", "DPH_Common::testPlexConnectivity", "E")
		sock.close()

		return False


def registerPlexFonts():
	"""
	registers fonts for skins

	@param: none
	@return none
	"""

	printl2("adding fonts", "DPH_Common::registerPlexFonts", "D")

	tree = Singleton().getSkinParamsInstance()

	for font in tree.findall('font'):
		path = str(font.get('path'))
		printl2(f"path: {font.get('path')}", "DPH_Common::registerPlexFonts", "D")

		size = int(font.get('size'))
		printl2(f"size: {font.get('size')}", "DPH_Common::registerPlexFonts", "D")

		name = str(font.get('name'))
		printl2(f"name: {font.get('name')}", "DPH_Common::registerPlexFonts", "D")

		addFont(path, name, size, False)
		printl2(f"added => {name}", "DPH_Common::registerPlexFonts", "D")


def getBoxResolution():
	"""Asked each time: openATV can change its skin, and with it the size, without a restart."""
	width = getDesktop(0).size().width()
	resolution = "WQHD" if width >= 2560 else "FHD" if width >= 1920 else "HD"
	printl2(f"resolution => {resolution}", "DPH_Common::getBoxResolution", "D")

	return resolution


def boxSupportsHdr(root=""):
	"""True when HDR video would reach the screen as HDR: the box can output
	it, the user has not turned it off, and the TV takes it.

	A box without HDR cannot show an HDR stream: a transcode that keeps its
	BT.2020/HLG signalling comes out black (measured with Emby on a Zgemma
	H8.2H by the DreamFin fork, 2026-10-05; whether Plex tone-maps it depends
	on the server). A box that CAN do HDR is not necessarily DOING it: the
	settings and TV checks were suggested here and written and measured by
	DreamFin on an SF8008 with an HDR and an SDR monitor. Shared code with
	that fork (f278be2). root is for the tests."""
	if not _boxCanOutputHdr(root):
		return False
	if _userTurnedHdrOff(root):
		return False
	return _tvTakesHdr(root) is not False


def _readProc(path, binary=False):
	try:
		with open(path, "rb" if binary else "r") as handle:
			return handle.read()
	except OSError:
		return None


def _boxCanOutputHdr(root):
	"""What OpenATV 7.0 and 8.0 read to offer the HDR settings
	(Components/AVSwitch): Broadcom boxes have hlg_support_choices, Amlogic ones
	the amhdmitx config, HiSilicon ones hdmi_hdrtype (with its choices). And a
	box that offers no 2160p video mode does not count: the Zgemma H8.2H, a
	1080p chip (hi3716mv430), lists "dolby hdr10 hlg" in hdmi_hdrtype_choices
	all the same."""
	modes = _readProc(f"{root}/proc/stb/video/videomode_choices")
	if modes is not None and "2160p" not in modes:
		return False
	if exists(f"{root}/proc/stb/hdmi/hlg_support_choices"):
		return True
	if exists(f"{root}/sys/class/amhdmitx/amhdmitx0/config"):
		return True
	choices = _readProc(f"{root}/proc/stb/video/hdmi_hdrtype_choices")
	if choices is not None:
		return "hdr10" in choices.lower() or "hlg" in choices.lower()
	return exists(f"{root}/proc/stb/video/hdmi_hdrtype")


def _userTurnedHdrOff(root):
	"""The video settings the box obeys: HiSilicon's HDR type set to "none"
	(SDR in the menu), or Broadcom's HLG and HDR10 support both set to "no"."""
	hdrType = _readProc(f"{root}/proc/stb/video/hdmi_hdrtype")
	if hdrType is not None and hdrType.strip().lower() == "none":
		return True
	hlg = _readProc(f"{root}/proc/stb/hdmi/hlg_support")
	hdr10 = _readProc(f"{root}/proc/stb/hdmi/hdr10_support")
	return (hlg is not None and hdr10 is not None
			and hlg.strip().lower() == "no" and hdr10.strip().lower() == "no")


def _tvTakesHdr(root):
	"""Whether the TV's EDID announces HDR: True, False, or None when it cannot
	be told (no EDID, or a cut one). The paths are those eAVControl reads for
	OpenATV's own EDID page; Amlogic hands it over as hex text."""
	for path in ("/proc/stb/hdmi/raw_edid", "/sys/class/amhdmitx/amhdmitx0/rawedid"):
		raw = _readProc(root + path, binary=True)
		if raw:
			return edidTakesHdr(raw)
	return None


_HEX_TEXT = bytearray(b"0123456789abcdefABCDEF \t\r\n")


def edidTakesHdr(raw):
	"""True when an EDID announces HDR video - a CTA-861 HDR Static Metadata
	block with the PQ or HLG curve, or a Dolby Vision block -, False when it is
	complete and does not, None when it cannot be told."""
	edid = bytearray(raw)
	text = bytes(edid).strip()
	if text and all(c in _HEX_TEXT for c in bytearray(text)):
		try:
			edid = bytearray(unhexlify(b"".join(text.split())))
		except (TypeError, ValueError):  # binascii.Error is a ValueError
			return None
	if len(edid) < 128 or edid[:8] != bytearray(b"\x00\xff\xff\xff\xff\xff\xff\x00"):
		return None
	extensions = edid[126]
	if len(edid) < 128 * (1 + extensions):
		return None  # cut short: the blocks that would say are missing
	for number in range(1, extensions + 1):
		block = edid[128 * number:128 * (number + 1)]
		if block[0] != 0x02:  # not a CTA-861 extension
			continue
		end = min(block[2], 127)  # the data blocks end where the timings start
		index = 4
		while index < end:
			tag, length = block[index] >> 5, block[index] & 0x1f
			payload = block[index + 1:index + 1 + length]
			if tag == 7 and len(payload) >= 2:  # extended tag
				if payload[0] == 6 and payload[1] & 0x0c:  # HDR static metadata: PQ or HLG
					return True
				if payload[0] == 1 and len(payload) >= 4 and payload[1:4] == bytearray(b"\x46\xd0\x00"):
					return True  # Dolby Vision vendor block (OUI 00-D0-46)
			index += 1 + length
	return False


def gstVideoSinkMissing(root=""):
	"""True when the box has GStreamer but not its video sink for receivers:
	dvbvideosink, from the package gstreamer1.0-plugin-dvbmediasink.

	Without the sink nothing shows the video the 4097 service plays. GStreamer
	then reports a missing plugin for the video's own format, and the player
	passed that on as "H.265 decoder not available", which sent everyone to
	look at the codec. Reported from the fleet: Zgemma H8.2H boxes with OpenATV
	8.0.1 images built in December 2026. The Zgemma HiSilicon images built
	after 31 October 2026 no longer ship the package, and with servicehisilicon
	set aside nothing else plays the 4097.

	A box without a GStreamer plugin directory tells nothing. Shared code with
	the DreamFin fork (8f8afd4), which measured it on such a box. root is for
	the tests."""
	looked = False
	for libdir in ("/usr/lib", "/usr/lib64"):
		plugins = f"{root}{libdir}/gstreamer-1.0"
		if isdir(plugins):
			if exists(f"{plugins}/libgstdvbvideosink.so"):
				return False
			looked = True
	return looked


def isServiceAppInstalled():
	return isdir(resolveFilename(SCOPE_PLUGINS, "SystemPlugins/ServiceApp"))


def isMissingVideoSinkError(message, root=""):
	"""True when a plugin error of the 4097 service is GStreamer's "missing
	plugin" report - servicemp3 words it "GStreamer plugin <what> not
	available!" - on a box with no video sink: the report names the codec, but
	what is missing is the sink."""
	return (message or "").startswith("GStreamer plugin ") and gstVideoSinkMissing(root)


def loadSkinParams():
	global skinAuthors
	global skinResolution
	global skinHighlightedColor
	global skinSelectedColor
	global skinNormalColor

	tree = Singleton().getSkinParamsInstance()

	for skinParams in tree.findall('skinParams'):
		skinAuthors = str(skinParams.get('skinner'))
		skinResolution = str(skinParams.get('resolution'))
		skinHighlightedColor = str(skinParams.get('highlighted'))
		skinSelectedColor = skinParams.get('selected', skinHighlightedColor)
		skinNormalColor = str(skinParams.get('normal'))


def getSkinScale():
	"""@return: how much larger the picture of the box is than the one the skin was made for"""
	widths = {"HD": 1280, "FHD": 1920, "WQHD": 2560}
	return widths[getBoxResolution()] / widths[skinResolution] if skinResolution in widths else 1


def scaleSkinParams(params):
	"""Sizes and places in the params of a skin. Those in its screens are scaled by enigma2, see DP_SkinLoader.py."""
	scale = getSkinScale()
	for element in params.iter() if scale != 1 else ():
		for name, value in element.items():
			if name.lower().endswith(("height", "width", "coord")) and value.lstrip("-").isdigit():
				element.set(name, str(round(int(value) * scale)))


def checkDirectory(directory):
	"""
	checks if dir exists. if not it is added

	@param directory: e.g. /media/hdd/
	@return: none
	"""
	try:
		if not exists(directory):
			makedirs(directory)
			printl2(f"added: {directory}", "DPH_Common::checkDirectory", "D")

	except Exception as ex:
		printl2(f"Exception({type(ex)}): {ex}", "DPH_Common::checkDirectory", "E")


def getBoxInformation():
	"""
	@return: manu, model, arch, version
	"""

	if g_boxData is None:
		setBoxInformation()

	return g_boxData


def getUUID():
	"""
	What plex.tv and the servers know this receiver by. It stays the same, a
	new one at each start left a new device in the account every time.
	"""
	identifier = config.plugins.dreamplex.clientIdentifier
	if not identifier.value:
		identifier.value = str(uuid4())
		identifier.save()
	return identifier.value


def newPlaybackId():
	"""Fresh id for ONE playback, used as X-Plex-Session-Identifier.

	getUUID() identifies the box; this one has to change with every media
	started, because the server keys the session in its dashboard on it.
	"""
	return str(uuid4())


class PlaybackClock:
	"""Wall-clock estimate of the play position.

	enigma2 has no position to offer for a transcoded HLS stream -
	getPlayPosition() answers (-1, garbage) on every single tick - so
	somebody has to keep the time or the server can never be told where
	playback is. Seconds are counted while running and the caller syncs
	in the decoder position whenever that one IS valid, so plain files
	stay sample-accurate and HLS gets an honest estimate.
	"""

	def __init__(self, timeSource=None):
		self._time = timeSource or monotonic  # the clock of the box jumps when a channel or NTP sets it
		self._base = 0
		self._mark = None  # wall time the clock started running, None = paused

	def start(self, seconds=0):
		self._base = max(0, int(seconds))
		self._mark = self._time()

	def pause(self):
		if self._mark is not None:
			self._base = self.getPosition()
			self._mark = None

	def isPaused(self):
		return self._mark is None

	def resume(self):
		if self._mark is None:
			self._mark = self._time()

	def syncTo(self, seconds):
		"""Adopt a known-good position, keeping the running state."""
		self._base = max(0, int(seconds))
		if self._mark is not None:
			self._mark = self._time()

	def add(self, seconds):
		"""Follow a relative jump (skip keys); clamped at zero."""
		self._base = max(0, self.getPosition() + int(seconds))
		if self._mark is not None:
			self._mark = self._time()

	def getPosition(self):
		# not rounded: each pause and jump would lose up to a second
		return self._base if self._mark is None else self._base + self._time() - self._mark

	def tell(self):
		return int(self.getPosition())


def setBoxInformation():
	try:
		from Components.SystemInfo import BoxInfo
		manu = BoxInfo.getItem("displaybrand", "unknown")
		oe = BoxInfo.getItem("oe", "unknown")
		arch = BoxInfo.getItem("architecture", "unknown")
		model = BoxInfo.getItem("model", "unknown")
	except ImportError:
		from boxbranding import getMachineBuild
		model = getMachineBuild()
		arch = "unknown"
		oe = "unknown"
		manu = "unknown"

	global g_boxData
	g_boxData = (manu, model, arch, oe)


def checkXmlFile(location):
	"""An empty list, so that there is something to add to."""
	if not isfile(location):
		try:
			with open(location, "w", encoding="utf-8") as writefile:
				writefile.write("<xml></xml>")
		except OSError as e:
			printl2(f"{location} can not be written: {e}", "DPH_Common::checkXmlFile", "E")


def getXmlContent(location):
	checkXmlFile(location)

	tree = None

	try:
		# the old versions wrote the & of a name or a path as it was
		with open(location, encoding="utf-8", errors="replace") as xmlFile:
			tree = etree.fromstring(sub(r"&(?!#?\w+;)", "&amp;", xmlFile.read()))
	except (OSError, etree.ParseError) as e:
		printl2(f"{location} can not be read: {e}", __name__, "E")

	return tree


def writeXmlContent(content, location):
	indented = indentXml(content)
	xmlString = etree.tostring(indented)
	# a full disk or a power cut while it is written must not cost the old one
	with open(f"{location}.part", "wb") as xmlFile:
		xmlFile.write(xmlString)
	replace(f"{location}.part", location)


def indentXml(elem, level=0, more_sibs=False):
	i = "\n"
	if level:
		i += (level - 1) * '  '
	num_kids = len(elem)
	if num_kids:
		if not elem.text or not elem.text.strip():
			elem.text = f"{i}  "
			if level:
				elem.text += '  '
		for count, kid in enumerate(elem):
			indentXml(kid, level + 1, count < num_kids - 1)
		if not elem.tail or not elem.tail.strip():
			elem.tail = i
			if more_sibs:
				elem.tail += '  '
	else:
		if level and (not elem.tail or not elem.tail.strip()):
			elem.tail = i
			if more_sibs:
				elem.tail += '  '

	return elem


def durationToTime(duration):
	m, s = divmod(int(duration) // 1000, 60)
	h, m = divmod(m, 60)

	return f"{h}:{m:02d}:{s:02d}"


def getIpText(blocks):
	return ".".join(str(x) for x in blocks)


def isAtHome(address):
	"""
	@param address: of a server, with or without scheme and port. plex.tv names
	them after their address: 192-168-1-2.<hash>.plex.direct
	@return: True in the local network, False behind the internet, None for a name nobody has looked up
	"""
	host = urlparse(address if "://" in address else f"//{address}").hostname or ""
	if host.endswith(".plex.direct"):
		host = host.split(".")[0].replace("-", "." if host.count("-") == 3 else ":")
	try:
		return ip_address(host).is_private
	except ValueError:
		return None


def convertSize(size):
	try:
		size = int(size)
	except (TypeError, ValueError):
		size = 0

	if size <= 0:
		return '0 B'

	units = ("B", "KB", "MB", "GB", "TB", "PB", "EB", "ZB", "YB")
	exponent = min((size.bit_length() - 1) // 10, len(units) - 1)
	return f"{round(size / 1024 ** exponent, 2)} {units[exponent]}"


def buildMediaChoiceName(items):
	"""Display label for one entry of the "Select media to play" dialog.

	items is one entry of the parts list from getMediaOptionsToPlay():
	(key, file, container, size, duration[, videoResolution, videoCodec, mediaIndex, videoRange])
	videoRange is "" for SDR, else the HDR kind ("HLG", "HDR10", ...).
	"""

	if items[1] is not None:
		name = items[1].replace('\\', '/').split('/')[-1]  # a server on Windows
	else:
		size = convertSize(int(items[3]))
		duration = strftime('%H:%M:%S', gmtime(int(items[4] or 0) // 1000))
		# this is the case when there is no information of the real file name
		name = f"{items[0]} ({items[2]} / {size} / {duration})"

	# prefix the VERSION properties (resolution/codec/size) so
	# multi-version items are distinguishable
	versionBits = []
	if len(items) > 5 and items[5]:
		versionBits.append(f"{items[5]}")
	if len(items) > 6 and items[6]:
		versionBits.append(f"{items[6]}")
	if len(items) > 8 and items[8]:
		versionBits.append(f"{items[8]}")
	if versionBits:
		if items[3]:
			versionBits.append(convertSize(items[3]))
		name = f"[{' / '.join(versionBits)}]  {name}"

	return name


def getRatingValue(details):
	"""Return a 0-10 popularity score for a Plex item.

	Modern Plex Media Server reports the community score as "audienceRating";
	the legacy "rating" is only present when there is a separate critic score.
	Prefer the critic rating, then the audience rating, then the user's own
	rating, so the star widget is not left empty for items that do have a score.
	"""
	for key in ("rating", "audienceRating", "userRating"):
		try:
			value = float(details.get(key, 0) or 0)
		except (ValueError, TypeError):
			value = 0.0
		if value:
			return value
	return 0.0


def loadPicture(filename):
	ptr = None
	if filename is None:
		return ptr

	if filename.endswith(".png"):
		ptr = loadPNG(filename)
	elif filename.endswith(".jpg"):
		ptr = loadJPG(filename)
		if not ptr:
			# kind of fallback if filetype is declared wrong
			ptr = loadPNG(filename)
	elif filename.endswith(".svg"):
		ptr = loadSVG(filename, 1, 0, 0, getSkinScale())
	printl2(f"filename: {filename}", "DPH_Common::loadPicture", "D")
	return ptr


def saveLiveTv(currentService):
	global liveTv

	liveTv = currentService


def getLiveTv():
	printl2(f"liveTv: {liveTv}", "DPH_Common::getLiveTv", "D")

	return liveTv


def addNewScreen(screen):
	# those closed since then are of no use to closePlugin()
	screens[:] = [x for x in screens if not isScreenClosed(x)]
	screens.append(screen)


def closePlugin(session):
	for screen in screens[:]:
		if not isScreenClosed(screen):
			try:
				screen.close()
			except Exception:
				continue
		screens.remove(screen)  # else every opening of the plugin kept its screens in memory
	session.nav.playService(getLiveTv())


def headerText(text):
	"""The headers of a request only take latin-1: a name in Greek or Cyrillic
	letters made every request fail. The bytes of UTF-8 pass."""
	return text.encode("utf-8", "replace").decode("latin-1")


def getPlexHeader(g_sessionID):
	boxData = getBoxInformation()

	# the servers have no client profile for platform=Enigma, the transcoder
	# answered "Unable to find a matching profile": that is why it says iOS
	return {'X-Plex-Platform': "iOS",
			'X-Plex-Platform-Version': boxData[3],
			'X-Plex-Provides': "player",
			'X-Plex-Product': "DreamPlex",
			'X-Plex-Version': getVersion(),
			'X-Plex-Device': boxData[0],
			'X-Plex-Device-Name': headerText(config.plugins.dreamplex.boxName.value),
			'X-Plex-Model': boxData[1],
			'X-Plex-Client-Identifier': g_sessionID,
			'X-Plex-Client-Platform': "iOS"}


def getMyIp():

	try:
		with socket(AF_INET, SOCK_DGRAM) as s:
			# sends nothing, only picks the way out. An address, as a name has
			# to be looked up, and that fails at home without the internet
			s.connect(("192.0.2.1", 9))

			return str(s.getsockname()[0])
	except OSError:
		return False


class PictureFit:
	"""
	What ePicLoad.setPara() gets. Told to keep the shape it may end one pixel
	short, and leaves that line as it was in the memory: coloured dots.
	"""

	ROUNDING = 2  # pixels nobody sees

	def getShape(self, path):
		"""@return: width and height of a JPEG or PNG, None if the file does not say it"""
		shape = None
		try:
			with open(path, "rb") as handle:
				start = handle.read(24)
				if start.startswith(b"\x89PNG") and len(start) == 24:
					shape = unpack(">II", start[16:])
				elif start.startswith(b"\xff\xd8"):
					handle.seek(2)
					shape = self.getShapeOfJpeg(handle)
		except (OSError, TypeError, StructError):
			pass  # the decoder will say it
		return shape if shape and min(shape) > 0 else None

	def getShapeOfJpeg(self, handle):
		while True:
			marker, kind, length = unpack(">BBH", handle.read(4))
			if marker != 0xFF or length < 2:
				return None
			if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):  # these are tables
				height, width = unpack(">xHH", handle.read(5))
				return width, height
			handle.seek(length - 2, 1)

	def getPara(self, path, width, height, background="#00000000"):
		"""@return: fills the place if only the rounding is missing, else keeps the shape"""
		shape = self.getShape(path)
		missing = self.ROUNDING + 1
		if shape is not None:
			high = shape[1] * width / shape[0]
			missing = height - high if high <= height else width - shape[0] * height / shape[1]
		aspect = 0 if missing <= self.ROUNDING else 1
		return width, height, aspect, aspect, False, 1, background


pictureFit = PictureFit()


def getXMLHeader():
	return '<?xml version="1.0" encoding="utf-8"?>' + "\r\n"


def getOKMsg():
	return getXMLHeader() + '<Response code="200" status="OK" />'


def getPlexHeaders():
	return {
		"Content-type": "application/x-www-form-urlencoded",
		"X-Plex-Version": getVersion(),
		"X-Plex-Client-Identifier": getUUID(),
		"X-Plex-Provides": "player",
		"X-Plex-Product": "DreamPlex",
		"X-Plex-Device-Name": headerText(config.plugins.dreamplex.boxName.value),
		"X-Plex-Platform": "Enigma2",
		"X-Plex-Model": "Enigma2",
		"X-Plex-Device": "stb",
	}
