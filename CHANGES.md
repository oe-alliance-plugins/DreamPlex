DreamPlex
=========

V 3.0.2
==========
* films and home videos can be opened by folder, sorted by name in each folder
* the time for each photo of the slide show can be set
* LCD4linux finds the poster of the title that is playing without a setting of its own (/tmp/.cover)
* other plugins such as LCD4linux can ask the player for title, position and length (nowPlaying in DP_PlayerExtras.py); enigma2 only estimates the length of .ts files from the network
* DVD and Blu-ray as an image or a folder: where the receiver has them mounted (mappings of the server) the DVD player of enigma2 with the menus of the disc or the plugin BlurayPlayer plays them, also with "Streamed"
* the folder of a DVD on a network drive of the receiver (mappings of the server): its main film is played from there to its end, with jumps, resume point, chapters and the shape of the picture from the disc, without a conversion; the menus of the disc can be chosen in the settings instead
* the folder of a DVD starts sooner: the places for the jumps come from the disc's own list of times instead of about a thousand looks into the film
* Jellyfin and Emby: all other DVDs and Blu-rays are converted by the server, whatever playback type is set
* "use for Mapping" also finds the folder of a DVD or Blu-ray
* the player shows the speed in front of the title while it winds
* plex.tv: another account in the settings of a server replaces the one before; its libraries were still shown, as its tokens stayed
* plex.tv: the token for a server at home is fetched by itself when the settings are saved
* plex.tv: the list of the servers is left out when there is only one
* option: EXIT closes DreamPlex in the menu of a server with autostart, without the way over the main menu
* EXIT in the player takes the info bar away first, whatever it is set to
* OK hides the info bar of the player again, it came back as soon as the key was released; in a pause OK goes on without opening it
* the info bar no longer comes back when the description is closed
* options: EXIT in the player asks before it stops the playback; OK shows the info bar, the description and nothing one after the other
* two servers with the same name no longer show the pictures of each other
* the settings show a preview of the skins: OK on "Used Skin"
* all skins: nothing of the screen before shows through when a receiver does not draw the background
* Emby: a title without a known length that could not be played is no longer marked as watched
* Emby: trailers, extras and theme music of the server stayed black or silent, it was asked for a file that it does not know
* trailers and extras in AV1 and VP9 are converted by the server, they were always sent as they are
* trailers and extras have their own length in the player, and a message when the server can not send them
* another skin frees the pictures of the one before, the background could be missing after some changes
* the picture of the VIDEO key is also shown when the trailers come from YouTube
* theme music also for films, and in the views with covers and posters; Jellyfin and Emby: theme videos in place of the backdrop. Off at first, see the settings for the views; they no longer need "Stop Live TV on startup"
* winding: a pause at 2x or 4x no longer starts the title all over again, the remote control answers at 8x and backwards, and the winding stops before the end of the title, also of a converted one
* a jump that would go behind the end of a title stops just before it, the picture stayed black or the title did not count as watched
* players of ServiceApp: several jumps in a row add up, and winding a converted title ends before its end
* "delete Media" says when there is no picture to delete, and leaves those of other titles alone

V 3.0.1
==========
* a message instead of a black picture when the server refuses a title or can not read its file; such a title is not marked as watched and keeps its position
* Jellyfin and Emby: a title with several versions shows each track once, the chosen sound and subtitles are found in every version
* the SDR version comes first as well when the server would convert the HDR version
* option: convert DTS and TrueHD sound only in .ts and .m2ts files
* Jellyfin and Plex: recaps, commercials and previews can be skipped like the intro and the credits
* Jellyfin and Emby: "Search everywhere" no longer loses shows behind many films

V 3.0
==========
* repairs for current Plex servers (libraries, transcoding, plex.tv, Plex Home), taken from the fork of jrodzar
* new folder structure as in the other oe-alliance-plugins, built with setuptools
* Python 3 only
* an installed plugin that is not used loads only its settings at the start of enigma2
* servers of Jellyfin and Emby next to those of Plex: several of different kinds at the same time, each with its own entry in the main menu
* Jellyfin and Emby: libraries, search, continue watching, watched marks, favourites, people, versions, tracks, converting at the server, sign in with name and password, an API key, Quick Connect (Jellyfin) or Emby Connect
* sign in without the remote control: the receiver shows a page for the phone or the PC to enter name and password, only in the home network and only with the code from the screen
* the main menu and the System menu explain the selected entry
* a coloured point beside each server in the main menu and in the list of the servers: online, not signed in or offline
* the main menu and the menu of a server can each be a list on the left, in the middle or on the right, a list that scrolls through the middle or a bar, in every skin and in its colours, with the TV
* a new server gets its address from a search in the home network
* the free TV channels of Plex with what is on now and next, for everybody with an account (menu of a Plex server); encrypted ones are left out
* main menu sorted anew: servers, live TV, System with everything else
* works without a hard disk, a broken skin falls back to the default one, another skin needs no restart
* the skins YouPlex (four colors) and Plex Experience by rossi2000 and stein17 are part of the plugin
* the skin Carousel by discovery81: menus as a list on the left, a banner with suggestions (continue watching, new) in the menu of a server
* the skin Glass: clear panels above the picture, list on the left, large posters, also with the banner
* the skins Plexi and BlackDon (after the ones by DonDavici) and Blockbuster (after the one by IamWar) for the screens of today
* new skins BlueLine (after Slyk Q by KiddaC and skyNEW by Chabs) and Elegance (after the one by Typhoon), Modern in the look of the player of E2iPlayer, Stream like the apps for televisions
* view "Large picture with covers": one row of covers, above it the title in front of its picture and in the colours of it
* the ground of a page in the colours of the picture, to be switched for each of the pages: large picture with covers, page of a title, details with covers, poster wall
* after a film: similar titles (can be switched off); while a title is playing the info key shows its description and cast
* the help key works in all menus and lists; the number keys jump to a letter in the menus, lists and walls
* poster wall, details and large picture with covers have the same functions of the colour keys as the lists
* channel up and down change the functions of the colour keys (it was 1 to 3); rewind and forward turn the pages; the letter filter (it was 4) is in the menu of a list: "Show only one letter"
* the bottom line of all skins shows the other keys that can be used as pictures, colour keys without a function are not shown, the others move up
* screen saver in the menus: after 5 minutes without a key live TV is seen, or a black screen with logo and clock; time and kind can be set, or switched off
* a server can be copied (menu key in the list of servers); "refresh library" loads the pictures again as well
* backdrop videos are made with ffmpeg, which most images have already (it was mjpegtools), and fit to the chosen title
* server menu: the red key (media sync) is shown; the sync says so when it can not write its pictures
* system check: names missing packages and installs them from the feed
* the cover, the song and the artist are shown while music is playing (can be switched off)
* converted titles come with 1080p and 8 Mbps (it was 1024x768 with 2), for servers without an own setting
* tested on openATV and OpenViX
* trailers of YouTube with yt-dlp (video button, page of a title); replaces the plugin YTTrailer, which no longer works
* the settings are sorted anew: the skin is with the user interface, servers and libraries have a group of their own
* the menu of a server can be arranged: hide libraries, change the order (menu key, to be switched on in the settings)
* the log says how long the server, a page and the start of a title took, with which player, and where an error came from
* the log can be written to /tmp, /home/root/logs, /hdd, the folder for the logs of enigma2 or an own folder
* display of the receiver: large pictures, times in a column, font size, scrolling titles, colors of the bar; the times are right for converted titles as well
* every skin fits HD, FHD and WQHD: it is in the package once, enigma2 scales it, simple pictures are SVG
* readable lists, pictures for TrueHD, DTS-HD, FLAC, PCM and 2.20
* player: cover of the current title, last title of a list, audio track in the language of the receiver, subtitles when streaming, standby and sleep timer, start and watched position
* player: skip intro and credits, countdown to the next title, chapters, choice of the player (gstreamer or exteplayer3)
* sign in to plex.tv with a code instead of the password, https connections to the own server
* search with the virtual keyboard, Home users can be asked for at the start
* plex.tv is only used with a valid certificate, no tokens in the log
* poster wall as a view for movies and shows, title page with seasons, extras and similar titles
* the info key opens the title page from the lists as well; with fast scrolling the first press loads the details, the second opens the page
* collections, playlists, sorting, more filters, play a list in random order
* photo libraries with slide show
* external subtitles without transcoding, conversion of the sound only
* remote control by the Plex app works again, also with live TV before and after
* folder mappings: suggestions, umlauts, repair of broken files
* stored pictures and lists can be deleted in the system menu
* a library opens with the view, the filter and the title used last
* option for the player: always show the whole picture (black bars)
* covers of the poster wall in three sizes, shows with their banners
* menu key in the player: jump to a time, chapters, picture format, menus in 3D
* the media sync reads a library once instead of twice and goes on after a damaged picture
* 3D films: marked in the lists, the menus are drawn in 3D (recognized by the name of the file)
* option: main menu and server menu as a list on the left
* option: pictures of new titles are loaded in the background when a server is opened
* option: selected title and what is playing on the display of the receiver, with poster on large displays
* the menu of a server says if it is reached in the local network or by internet
* two complete reviews of the code: well over 100 bugs fixed, 7000 lines of unused code and empty log calls removed
* another skin of the receiver, also with another resolution, needs no restart; its colors and panels are not changed any more
* menu key in the lists: mark as watched, refresh, play in random order
* number of watched episodes in the lists of shows, the setting had no effect before
* texts of the skins can be translated
* pictures a third smaller, unused ones removed
* new signs for resolution, sound, codec, aspect ratio and rating, sharp in every size; HDR, HDR10+, HLG, Dolby Vision, Atmos, DTS:X and the ratings of TV shows are new
* fonts Roboto 3.016 and Open Sans 3.003 instead of the ones of 2011
* new translations: Arabic, Croatian, Dutch, Finnish, Greek, Hungarian, Italian, Norwegian, Polish, Portuguese, Romanian, Russian, Serbian, Slovak, Slovenian, Swedish, Turkish, Ukrainian; German complete, Danish of 2015 restored
* the player shows the right time in a pause and while the server converts, chapter marks can be seen in the bar
* a stop shortly after resuming a converted title no longer loses the resume point

V 2.3.2 to 2.3.28 (2026-07-14 to 2026-12-21)
==========
* versions of the fork of jrodzar, all of them are part of 3.0
* libraries of current Plex servers open again, the filter menu (all, unwatched, genre ...) is made by the plugin
* shared libraries of plex.tv open again
* transcoding works with Python 3, optional HEVC output with its own quality levels
* new setting per server: access token, for servers without a sign in to plex.tv
* very large libraries are loaded in parts
* choice of the version if a title has more than one, HDR10, HLG and Dolby Vision are named, SDR comes first if the receiver or the TV shows no HDR
* playback is reported to the server all the time, also when transcoding and in a pause, and shows up in its dashboard
* resume and seeking repaired for transcoded titles, a stop during a pause keeps the position
* a title is no longer marked as watched when it was not watched
* external forced subtitles start by themselves in every language, not only in English
* watched marks change right after the playback, trailers of the server play again
* the GUI no longer freezes while data is loaded, at Wake on LAN, at the search for servers and at the sign in to plex.tv
* spinner and hint while something is loaded
* plex.tv or a server out of reach gives a message, not a crash
* starts with Python 3.14, an error in the plugin no longer keeps enigma2 from booting
* the audio key in the player no longer crashes on openATV 7.6 and later
* going back a level no longer plays the wrong title
* letter filter: keeps the watched marks, the red key brings back the whole list, a letter without a match no longer empties it
* a list plays in the playback mode it shows
* tells which package is missing if GStreamer has no video sink
* settings of a server: closed without the pin, can be changed with only a token stored, a server set up by name is asked itself if it is online
* Plex Home and playback started by the app: messages instead of crashes or nothing at all
* default skin: menu of a server as a vertical list, plot of a movie visible again, rating stars filled
* new icons for 4K, HEVC, AV1, VP9, EAC3, AAC and OPUS
* Spanish translation reworked, many texts can be translated now

V 2.3.0, later changes (2022-01-27 to 2026-07-25)
==========
* no version number of their own
* fixed crashes in the main menu and in the menu of a server
* fixed a missing sign in header in the requests to the server
* default FHD skin updated by stein17
* fixed and improved subtitles (direct local, forced)
* no longer needs boxbranding
* fixed an import that no longer exists in Python 3.14

V 2.3.0 (2022-01-26)
==========
* new skin BlueMod by stein17 (HD and FHD)
* default HD skin improved
* menu navigation improved
* fixed plex.tv and the playback
* fixed the search for Plex servers in the network
* improved folder mappings (local / remote)
* fixed wrong or missing backdrops of episodes
* fixed several crashes (red key, transcoding, missing token, posters)
* fixes for images with Python 2

V 2.2.0 (2021-11-06)
==========
* PEP8
* Python3 compat fixes
* remove update
* remove dreambox specific functions
* rename myplex to plex.tv
* fixed restoring live tv when live tv is shown in the views
* new Spanish translation, German and French translation improved
* precompiled libraries removed

V 2.1.4 to 2.1.6 (2020-10-27 to 2021-02-19)
==========
* versions of a separate fork for DreamOS (OE 2.5), taken over with 2.2.0
* 2.1.4: fixes for OE 2.5, dependencies added to the package
* 2.1.5: fixed a restart of the receiver after resuming a title
* 2.1.6: resolution 4K is recognized

V 2.1.3 (2015-04-03)
==========
* fixed resuming live tv

V 2.1.2 (2015-03-29)
==========
* fixed a crash when there is no ip address

V 2.1.1 (2015-03-22)
==========
* possible fix for restoring live tv

V 2.1.0 (2015-03-17)
==========
* stable version of the betas below: remote player, home users, FHD skin, subtitles and mapping helper for direct local, DM7080
* new since beta54: fixed a crash in the player

V 2.1.0-beta33 to beta54 (2015-02-01 to 2015-03-15)
==========
* filter in the menu of a server with the number keys
* new default skin in FHD, thx to iamwar, HD and FHD are switched automatically to fit the skin of the receiver
* icons for sound channels, thx to iamwar, new picons, thx to maggy
* mapping helper for direct local: finds the folder of a title and sets up the mapping (blue key, function level 3)
* servers of myPlex can be summarized
* refresh of the library for all types of content
* cache is deleted when the ip of a server changes, or by hand in the system check
* audio menu can be opened without an audio key
* several fixes for subtitles (OpenPLi, automatic selection, language of any length)
* fixed remote player with music
* fixed resume and progress, more time for hard disks to spin up
* fixed backdrop videos for movies and shows
* updates come from SourceForge
* new Danish translation

V 2.1.0-beta17 to beta32 (2014-10-12 to 2015-01-30)
==========
* Plex Home users with pin (with myPlex or local authentication)
* subtitles in direct local mode, option for forced subtitles
* works on the DM7080 and OE 2.2, package as deb
* transcoder stays alive during a pause
* new setting for what the exit key does in the player
* option: search while playing
* remote player sends its progress to the app, more commands, fixed resume
* fixed trailers with Plex Pass
* fixed restoring live tv
* fixed a boot loop when python-imaging is missing
* removed the option to show the infobar when the buffer is empty, it did not work
* new French translation

V 2.1.0-beta1 to beta16 (2014-09-12 to 2014-10-07)
==========
* new remote player: Plex apps and Plex web can start and control the playback, also with DreamPlex closed or the receiver in standby
* trailers and other extras (Plex Pass or YouTube)
* end time of the title in the player
* posters and backdrops in Full HD if the skin asks for it
* skins: global colors, mini tv can be turned off, screen for LCD displays, default skin as fallback if a skin is broken
* ok key shows and hides the infobar
* fixed several crashes, for example without internet or network
* can be built with bitbake

V 2.0.3 (2014-09-12)
==========
* more time for requests, so that hard disks can spin up

V 2.0.2 (2014-09-11)
==========
* works again on images with Python 2.6

V 2.0.1 (2014-09-11)
==========
* added the missing dependencies pyopenssl and textutils

V 2.0.0 (2014-09-10)
==========
* large parts rewritten, faster
* new default skin (big thx to IPMAN), skins for 1.x do not fit any more
* music libraries, play all
* media sync: downloads the pictures of a server in advance
* renderer: makes videos out of the backdrops
* live tv as small picture in the menus and views, or instead of the backdrops
* color keys with several levels of functions
* playback mode, resume and play all can be switched in the view
* on deck and new of all libraries in the menu of a server
* poster in the player, technical details in the view
* filter with the number keys can be active from the start
* delete the stored pictures of a title
* https without curl
* fixed watched marks, Wake on LAN, direct local, themes and many crashes
* new French translation, German translation updated

V 1.09.8 (2014-02-22)
==========
* removed a wrong folder from the skins of the package

V 1.09.7 (2014-02-01)
==========
* a title played to the end is marked as watched
* fixed progress reports that went on after the playback
* error messages say more and close by themselves
* fixed Wake on LAN

V 1.09.6 (2014-02-01)
==========
* added local authentication
* fixed watched marks
* fixed messages of Wake on LAN
* fixed gs

V 1.09.5 (2014-01-28)
==========
* fixed update function
* fixed fastScroll
* fixed audio selection
* fixed playback and live tv with backdrop videos
* fixed seen/unseen marks
* more information in error messages

V 1.09.4 (2014-01-26)
==========
* fixed division by zero in the player
* possible fixes for audio selection, restoring live tv and a gs on OE 1.6
* German translation updated

V 1.09.3 (2014-01-05)
==========
* new German and Czech translation

V 1.09.2 (2013-12-30)
==========
* fixed playback in onDeck
* fixed gs when selecting movies by genre
* fixed cache with an active filter
* more views and season information for onDeck

V 1.09.1 (2013-12-27)
==========
* fixed missing pictures in onDeck and recently added
* more information about the server for myPlex connections
* fixed sorting when returning to movies and tv shows
* seen/unseen icons are loaded only once
* possible fix for a gs after installing

V 1.09 (2013-12-04)
==========
* multiview: the skin describes its views itself, with views of their own for sub levels
* backdrops as still picture videos (option)
* faster scrolling
* icons in the menus
* partially seen shows are marked
* fixed stored default view
* fixed next / previous page
* fixed the stop key while a recording is running
* several bugfixes

V 1.08.3 (2013-11-10)
==========
* fixed page navigation

V 1.08.2 (2013-11-05)
==========
* no changes in the functions

V 1.08.1 (2013-10-29)
==========
* fixed gs in the filter section with folders

V 1.08 (2013-10-26)
==========
* more than one skin possible, new skin Plexi by IPMAN, additional skins have their own repositories now
* servers can be opened automatically at the start and turned off
* option: turn off the picture cache
* option: show infobar when the buffer is empty
* progress is reported in direct local mode and for more than one user
* fixed audio and subtitle selection
* fixed mark as watched / unwatched in the menu
* fixed gs with damaged or missing pictures
* fixed servers found by discovery that were not saved
* lots of clean ups

V 1.07 (2013-09-29)
==========
* cache for the data of the libraries
* refresh of a section with the menu key
* help texts in the settings
* new path selector
* update function: checks at the start (option), stable or beta versions
* new versions of the skins MetrixHD and PlatinumHD
* fixed seeking
* fixed selection if a title has more than one part or version

V 1.06 (2013-09-24)
==========
* fixed #56: theme stops playing on leave
* uses the universal transcoder of the Plex server
* audio and subtitle selection for transcoded titles
* search for servers in the network
* playback progress by the timeline of Plex 0.9.8
* new handling of tokens, several myPlex connections
* title of the movie or episode on the display of the receiver
* exit only hides the infobar, it does not end the playback
* fixed resume

V 1.05 (2013-06-29)
==========
* fixed direct play location check for windows server
* added some code to prevent misconfiguration in direct play ( slashes and backslashes)
* fixed order (plex defaults are untouched now :-)
* fixed newest and recently added in tv shows
* fixed gs when option live tv is enabled
* fixed streamed mode (buffer drained)
* fixed update function
* fixed media selection if more than one version is available
* fixed yellow button toggle name direct local mode
* added font details to xml for skinners
* several clean ups

V 1.04a (2013-05-23, bugfix release)
==========
* fixed gs in tvshow section

V 1.04 (2013-05-21)
==========
* fixed direct local with UNC path
* fixed direct local for plex on windows
* new choicebox if there is more than one version of the media in plex
* new function show location of file => menu key
* new views (long list and backdroplist) thx to tobi79ac for skinning :-) => blue key
* complete new mapping handler for direct local
* new show seen/unseen count for tvshows
* several bugfixes
* new update location => bintray

V 1.03 (2013-03-19)
==========
* UI tweaks
* added Help
* added About
* fixed when live tv stop is disabled

V 1.02 (2013-03-18)
==========
* added update function
* fixed navigation in tvshows
* removed buffer settings (didnt work)
* fixed quality issue playback mode "transcoded"
* options show up only when needed according to other options
* direct local mode is now also available for plex on windows
* added logrotator to have log even after greenscreen
* several bugfixes and tweaks

V 1.01
==========
* added fastScroll feature
* fixed onDeck and recentlyViewed in TvShows
* added option: stop live tv on startup
* added option: summarize Sections
* implemented media menu
* new feature media menu => mark as watched, unwatched and refresh library section
* small skin tweaks
* little bugfixes

V 1.00
==========
* new hd skin (big thx to IPMAN)
* removed sd and xd skin for now
* tons of bugfixes
* another tons of bugfixes
