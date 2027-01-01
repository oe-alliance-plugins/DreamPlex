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
from bisect import bisect_left, bisect_right
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from os import listdir
from os.path import getsize, isdir, join
from re import match
from struct import error as StructError, unpack_from
from threading import Thread

from .DPH_Common import newPlaybackId, printl2 as printl

Piece = namedtuple("Piece", "start size first count shift")  # place and size in the film, place and size on the disc, all in sectors, and what is added to its times


class MainFilm:
	"""
	The longest title of the folder of a DVD as one file. On the disc it is cut
	into several VOB files, its times start again in the middle, and it may have
	a note for old televisions by which some receivers draw it too flat. The
	sectors get the right times and the right shape while they are read.

	The players find a time by its share of the bytes, but a DVD has more of them
	for some scenes than for others. So each second of the film has the same number
	of sectors here, empty ones where the disc has less.
	"""
	SECTOR = 2048
	STEP = 15 * 90000  # how far apart the places are whose time is looked up, each takes a while on a drive of the network
	MAP_STEP = 5  # seconds, the same for the times in the IFO, they cost nothing
	RATE = 800  # sectors in a second, more than a DVD may have
	READERS = 8  # at the same time, a drive of the network takes a while for each
	CLOCK = 90000
	LEAD = 90000  # the clock of a DVD runs ahead of the picture, and nothing may be before 0
	WRAP = 1 << 33
	PACK, SEQUENCE, EXTENSION = b"\0\0\1\xba", b"\0\0\1\xb3", b"\0\0\1\xb5"
	NAVIGATION = b"\0\0\1\xbf"
	EMPTY = PACK + b"\x44\0\4\0\4\1\1\x89\xc3\xf8\0\0\1\xbe\x07\xec" + b"\xff" * 2028
	SHAPES = {0: 2, 3: 3}  # number in the IFO: number in the picture, 4:3 and 16:9
	TIMED = {0xBD, *range(0xC0, 0xF0)}  # kinds of packets with a time

	def __init__(self, path):
		"""Reads from the mounts of the network, so not on the main loop. ValueError or OSError if it can not be played like this."""
		folder = path if self.hasInfo(path) else next((join(path, x) for x in listdir(path) if x.upper() == "VIDEO_TS" and isdir(join(path, x))), path)
		self.names = {x.upper(): join(folder, x) for x in listdir(folder)}
		titles = []
		for number in sorted(int(x[4:6]) for x in self.names if match(r"VTS_\d\d_0\.IFO$", x)):
			try:
				titles += self.getTitles(number)
			except (IndexError, OSError, ValueError, StructError) as e:
				printl(f"title set {number} can not be read: {e}", self, "W")
		if not titles:
			raise ValueError("no title found")

		self.duration, number, cells, self.shape, self.languages, programs, units, known = max(titles, key=lambda x: x[0])
		self.files, begin = [], 0
		for part in range(1, 10):
			name = self.names.get(f"VTS_{number:02d}_{part}.VOB")
			if name is None:
				break
			self.files.append((begin, name))
			begin += getsize(name) // self.SECTOR
		self.sectors = begin
		times = self.setPieces([x[1:] for x in cells], units, known)
		numbers = [x[0] for x in cells]
		self.chapters = [times[numbers.index(x)] // self.CLOCK for x in programs if x in numbers]
		self.starts = [x.start for x in self.pieces]
		self.size = (self.starts[-1] + self.pieces[-1].size) * self.SECTOR
		printl(f"main film of {folder}: title set {number}, {len(self.files)} files, {len(cells)} parts, {self.duration:.0f} s, {len(self.pieces)} places with a time{' of the IFO' if known else ''}, {self.rate:.0f} sectors in a second, sound: {self.languages}", self, "I")

	def hasInfo(self, path):
		return any(match(r"VTS_\d\d_0\.IFO$", x.upper()) for x in listdir(path))

	def getTitles(self, number):
		"""@return: list of (length in seconds, number of the title set, its cells, shape, languages of the sound, first cell of each chapter, where the units start, known times of each cell)"""
		info = b""
		for ending in ("IFO", "BUP"):  # the second one is the copy of the first
			name = self.names.get(f"VTS_{number:02d}_0.{ending}")
			if name and not info.startswith(b"DVDVIDEO-VTS"):
				with open(name, "rb") as fd:
					info = fd.read()
		if not info.startswith(b"DVDVIDEO-VTS"):
			raise ValueError("no information about the titles")

		titles = []
		shape = self.SHAPES.get(info[0x200] >> 2 & 3)
		sounds = [info[0x204 + 8 * x:0x20C + 8 * x] for x in range(min(8, info[0x203]))]
		units = self.getUnits(info)
		table = unpack_from(">I", info, 0xCC)[0] * self.SECTOR
		for x in range(unpack_from(">H", info, table)[0]):
			chain = table + unpack_from(">I", info, table + 8 + 8 * x + 4)[0]
			cells = self.readCells(info, chain)
			if cells:
				titles.append((self.getSeconds(info[chain + 4:chain + 8]), number, cells, shape, self.getLanguages(info, chain, sounds), self.getPrograms(info, chain), units, self.getKnownTimes(info, x, cells)))
		return titles

	def getUnits(self, info):
		"""@return: the sectors where the units of about half a second start, [] if the disc has no list of them"""
		table = unpack_from(">I", info, 0xE4)[0] * self.SECTOR
		count = (unpack_from(">I", info, table)[0] - 3) // 4 if 0 < table < len(info) - 4 else 0
		return list(unpack_from(f">{count}I", info, table + 4)) if 0 < count <= (len(info) - table - 4) // 4 else []

	def getKnownTimes(self, info, title, cells):
		"""@return: for each cell a list of (sector, seconds after its start), [] if the disc has no list of times or one that does not fit"""
		table = unpack_from(">I", info, 0xD4)[0] * self.SECTOR
		try:
			if not table or title >= unpack_from(">H", info, table)[0]:
				return []
			table += unpack_from(">I", info, table + 8 + 4 * title)[0]
			step, count = unpack_from(">BxH", info, table)
			sectors = [x & 0x7FFFFFFF for x in unpack_from(f">{count}I", info, table + 4)]
		except StructError:
			return []

		known, begin, fitting = [], 0, 0
		for x, first, unit, last, seconds in cells:
			# the unit that is shown at this time, so it starts a little earlier
			inside = [(sector, x * step - 0.5 - begin) for x, sector in enumerate(sectors, 1) if first <= sector <= last]
			inside = [x for x in inside if -step - 1 <= x[1] <= seconds + step + 1]
			fitting += len(inside)
			known.append([x for x in inside[::max(1, self.MAP_STEP // max(1, step))] if x[0] <= unit])
			begin += seconds
		return known if step and fitting >= 0.9 * count and fitting * step >= 0.9 * begin - step else []

	def getPrograms(self, info, chain):
		offset = unpack_from(">H", info, chain + 0xE6)[0]
		return list(info[chain + offset:chain + offset + info[chain + 2]]) if offset else []

	def readCells(self, info, chain):
		"""@return: list of (number, first sector, start of its last unit, last sector, seconds), with one of several angles"""
		cells = []
		offset = unpack_from(">H", info, chain + 0xE8)[0]
		for x in range(info[chain + 3] if offset else 0):
			place = chain + offset + 24 * x
			kind, first, unit, last = info[place], *unpack_from(">I4xII", info, place + 8)
			if kind & 4:
				raise ValueError("the parts of several versions are mixed")
			if not (kind >> 4 & 3 == 1 and kind >> 6 > 1):  # the first angle only
				cells.append((x + 1, first, unit, last, self.getSeconds(info[place + 4:place + 8])))
		return cells

	def getLanguages(self, info, chain, sounds):
		"""@return: {number of the stream: language}, without the comments of the director where the disc says so"""
		languages = {}
		for x, sound in enumerate(sounds):
			control = info[chain + 0x0C + 2 * x]
			if control & 0x80:
				base = {0: 0x80, 2: 0xC0, 3: 0xC0, 4: 0xA0, 6: 0x88}.get(sound[0] >> 5)
				if base is not None:
					code = sound[2:4].decode("ascii", "ignore") if sound[0] >> 2 & 3 == 1 and sound[5] not in (3, 4) else ""
					languages[base + (control & 7)] = code
		return languages

	def getSeconds(self, value):
		"""@param value: hours, minutes, seconds, pictures, each digit has its own four bits"""
		hours, minutes, seconds, pictures = (10 * (x >> 4) + (x & 15) for x in (*value[:3], value[3] & 0x3F))
		return 3600 * hours + 60 * minutes + seconds + pictures / (30 if value[3] >> 6 == 3 else 25)

	def setPieces(self, cells, units, known):
		"""
		@param cells: list of (first sector, start of the last unit, last sector, seconds)
		@param known: see getKnownTimes()
		@return: when each of them starts
		"""
		for first, unit, last, x in cells:
			if not first <= unit <= last < self.sectors:
				raise ValueError("a part of the film is missing")
		with ThreadPoolExecutor(self.READERS) as readers:
			ends = list(readers.map(lambda x: (self.getTimes(x[0])[0], self.getTimes(x[1])[1]), cells))
			if known:
				wanted = [[x[0] for x in cell] for cell in known]
				found = [[begin + int(x[1] * self.CLOCK) for x in cell] for cell, (begin, end) in zip(known, ends)]
			else:
				wanted = [self.getPlaces(cell, begin, end, units) for cell, (begin, end) in zip(cells, ends)]
				found = [list(readers.map(self.getTimeOfUnit, x)) for x in wanted]

		starts, places, time = [], [], 0  # places: (sector, sectors, time, what is added to the times)
		for (first, unit, last, seconds), (begin, end), sectors, dues in zip(cells, ends, wanted, found):
			length = end - begin
			if not 0 < length < 2 * self.CLOCK * (seconds + 1):
				length = int(seconds * self.CLOCK)
			marks = [(first, 0)]
			for sector, due in zip(sectors, dues):
				if due is not None and marks[-1][0] < sector and marks[-1][1] < due - begin < length:
					marks.append((sector, due - begin))
			for (sector, due), after in zip(marks, [x[0] for x in marks[1:]] + [last + 1]):
				places.append((sector, after - sector, time + due, self.LEAD + time - begin))
			starts.append(time)
			time += length
		self.duration = time / self.CLOCK

		lengths = [after - x[2] for x, after in zip(places, [x[2] for x in places[1:]] + [time])]
		self.rate = min(self.RATE, max(x[1] * self.CLOCK / length for x, length in zip(places, lengths) if length > 0) + 1)
		self.pieces, start = [], 0
		for (sector, count, due, shift), length in zip(places, lengths):
			size = max(count, int((due + length) * self.rate / self.CLOCK) - start)
			self.pieces.append(Piece(start, size, sector, count, shift))
			start += size
		return starts

	def getPlaces(self, cell, begin, end, units):
		"""@return: some of the units inside a cell, about one for each step"""
		inside = units[bisect_right(units, cell[0]):bisect_left(units, cell[2])]
		count = max(0, end - begin) // self.STEP
		return inside[::max(1, len(inside) // count)] if count else []

	def getTimeOfUnit(self, sector):
		try:
			return self.getTimes(sector)[0]
		except (OSError, ValueError):  # the parts around it are enough
			return None

	def getTimes(self, sector):
		"""@return: when the first picture of a unit is due, and when the last one is over"""
		data = self.readDisc(sector, 1)
		if data[:4] != self.PACK or data[0x26:0x2A] != self.NAVIGATION:
			raise ValueError("a part does not start where it should")
		return unpack_from(">II", data, 0x39)

	def readDisc(self, sector, count):
		"""@return: sectors, also over the end of a file"""
		data = b""
		while count > 0:
			begin, name = self.files[bisect_right(self.files, sector, key=lambda x: x[0]) - 1]
			with open(name, "rb") as fd:
				fd.seek((sector - begin) * self.SECTOR)
				part = fd.read(count * self.SECTOR)
			part = part[:len(part) // self.SECTOR * self.SECTOR]
			if not part:
				raise OSError(f"{name} ends too early")
			data += part
			sector += len(part) // self.SECTOR
			count -= len(part) // self.SECTOR
		return data

	def read(self, sector, count, behind=0):
		"""
		@param sector: of the film
		@param behind: sectors, the times are those of a place that much later
		@return: up to count sectors with the right times
		"""
		piece = self.pieces[bisect_right(self.starts, sector) - 1]
		begin = sector - piece.start
		count = min(count, piece.size - begin)
		# the sectors of the disc are spread evenly over the piece
		numbers = [(x * piece.count + piece.size - 1) // piece.size for x in range(begin, begin + count)]
		numbers = [y if y < piece.count and y * piece.size // piece.count == x else None for x, y in enumerate(numbers, begin)]
		wanted = [x for x in numbers if x is not None]
		disc = memoryview(self.readDisc(piece.first + wanted[0], len(wanted))) if wanted else None
		data = bytearray(self.EMPTY * count)
		shift = piece.shift + int(behind * self.CLOCK / self.rate)
		for x, number in enumerate(numbers):
			offset = x * self.SECTOR
			if number is not None:
				place = (number - wanted[0]) * self.SECTOR
				data[offset:offset + self.SECTOR] = disc[place:place + self.SECTOR]
			if data[offset:offset + 4] == self.PACK:
				self.setTimes(data, offset, int((sector + x + behind) * self.CLOCK / self.rate), shift)
		self.setShape(data)
		return data

	def setTimes(self, data, offset, clock, shift):
		head = int.from_bytes(data[offset + 4:offset + 10], "big") & 1023
		head |= 1 << 46 | (clock >> 30 & 7) << 43 | 1 << 42 | (clock >> 15 & 0x7FFF) << 27 | 1 << 26 | (clock & 0x7FFF) << 11 | 1 << 10
		data[offset + 4:offset + 10] = head.to_bytes(6, "big")

		end = offset + self.SECTOR
		offset += 14 + (data[offset + 13] & 7)
		while offset + 9 <= end and data[offset:offset + 3] == b"\0\0\1":
			if data[offset + 3] in self.TIMED and data[offset + 6] >> 6 == 2:
				for x in range(data[offset + 7] >> 6 and (data[offset + 7] >> 6) - 1):  # when to show it, and when to decode it
					place = offset + 9 + 5 * x
					value = int.from_bytes(data[place:place + 5], "big")
					time = ((value >> 33 & 7) << 30 | (value >> 17 & 0x7FFF) << 15 | value >> 1 & 0x7FFF) + shift
					time %= self.WRAP
					value = value >> 36 << 36 | (time >> 30) << 33 | 1 << 32 | (time >> 15 & 0x7FFF) << 17 | 1 << 16 | (time & 0x7FFF) << 1 | 1
					data[place:place + 5] = value.to_bytes(5, "big")
			offset += 6 + (data[offset + 4] << 8 | data[offset + 5])

	def setShape(self, data):
		"""
		A player for discs takes the shape from the IFO. The picture itself may name only its middle for a
		television with 4:3, and receivers that take the shape for the one of this part draw all of it too flat.
		"""
		place = data.find(self.SEQUENCE) if self.shape else -1
		while place >= 0:
			end = place // self.SECTOR * self.SECTOR + self.SECTOR
			if place + 12 <= end:
				size = int.from_bytes(data[place + 4:place + 7], "big")
				data[place + 7] = self.shape << 4 | data[place + 7] & 15
				extension = data.find(self.EXTENSION, place, end)
				while extension >= 0 and extension + 12 <= end:
					if data[extension + 4] >> 4 == 2:
						start = extension + (8 if data[extension + 4] & 1 else 5)
						value = (size >> 12) << 18 | 1 << 17 | (size & 0xFFF) << 3 | data[start + 3] & 7
						data[start:start + 4] = value.to_bytes(4, "big")
						break
					extension = data.find(self.EXTENSION, extension + 4, end)
			place = data.find(self.SEQUENCE, place + 4)


class FilmHandler(BaseHTTPRequestHandler):
	protocol_version = "HTTP/1.1"
	COUNT = 64  # sectors at a time

	def do_HEAD(self):
		self.sendFilm(False)

	def do_GET(self):
		self.sendFilm(True)

	def sendFilm(self, withData):
		film = self.server.film
		if self.path != self.server.path:
			self.send_error(404)
			return

		wanted = match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range") or "")
		offset = 0
		if wanted and wanted[1]:
			offset = self.server.getOffset(int(wanted[1]) // film.SECTOR)
		size = film.size + offset * film.SECTOR
		start, end = 0, size - 1
		if wanted and wanted[1]:
			start, end = int(wanted[1]), min(end, int(wanted[2] or end))
		elif wanted and wanted[2]:
			start = max(0, size - int(wanted[2]))
		if start > end:
			self.send_response(416)
			self.send_header("Content-Range", f"bytes */{size}")
			self.send_header("Content-Length", "0")
			self.end_headers()
			return

		self.send_response(206 if wanted else 200)
		self.send_header("Content-Type", "video/mpeg")
		self.send_header("Accept-Ranges", "bytes")
		self.send_header("Content-Length", str(end - start + 1))
		if wanted:
			self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
		self.end_headers()
		if withData:
			self.sendSectors(film, start, end + 1, offset)

	def sendSectors(self, film, start, end, offset):
		try:
			while start < end:
				sector, skip = divmod(start, film.SECTOR)
				data = film.read(sector - offset, self.COUNT, offset)[skip:skip + end - start]
				self.wfile.write(data)
				start += len(data)
		except (BrokenPipeError, ConnectionResetError):  # the player jumps or is closed
			self.close_connection = True
		except OSError as e:
			printl(f"the film can not be read any more: {e}", self, "W")
			self.close_connection = True

	def log_message(self, text, *values):
		printl(f"{text % values} {self.headers.get('Range') or ''}" if hasattr(self, "headers") else text % values, self, "D")


class FilmHttpServer(ThreadingHTTPServer):
	daemon_threads = True
	film = path = None
	offset = 0  # sectors between the place that is asked for and the one that is sent
	position = None  # seconds, where the next one that asks has to go on

	def getOffset(self, sector):
		position, self.position = self.position, None
		if position is not None:
			self.offset = sector - min(int(position * self.film.rate), self.film.size // self.film.SECTOR - 1)
		return self.offset


class FilmServer:
	"""Gives a film to the player on this receiver, to nobody else."""

	def __init__(self):
		self.server = None

	def start(self, film):
		"""@return: address for the player"""
		self.stop()
		server = FilmHttpServer(("127.0.0.1", 0), FilmHandler)
		server.film, server.path = film, f"/{newPlaybackId()}.mpg"
		self.server = server
		Thread(target=server.serve_forever, name="DreamPlexFilm", daemon=True).start()
		return f"http://127.0.0.1:{server.server_address[1]}{server.path}"

	def onPause(self, position):
		"""
		For a pause enigma2 jumps to where it thinks the film is, after an earlier jump that is
		wrong or even behind the end. It gets the right place, with the times it asked for.
		"""
		if self.server is not None:
			self.server.position = position

	def onJump(self):
		"""What is asked for next is the right place."""
		if self.server is not None:
			self.server.position, self.server.offset = None, 0

	def stop(self):
		"""What a player still reads goes on until it hangs up."""
		server, self.server = self.server, None
		if server is not None:
			Thread(target=lambda: (server.shutdown(), server.server_close()), daemon=True).start()


filmServer = FilmServer()
