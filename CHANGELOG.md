# Changelog

All notable changes are listed here. Versions follow [semantic versioning](https://semver.org/).

## [Unreleased]

Changes on the `dev` branch that are not in a release yet.

### Breaking changes: who is affected and what to do

- **Who:** only setups on a Home Assistant older than 2026.6. Hegel Connect now needs Home Assistant 2026.6 or newer (it was 2025.4).
- **When it shows:** HACS and the Marketplace do not offer this version to an older Home Assistant; such setups stay on 0.8.0, which keeps working. The blueprints also say 2026.6, so an older Home Assistant refuses to import them.
- **What can break:** nothing on a Home Assistant that is new enough. Hegel Connect is tested in the CI against 2026.6.0 and the latest version; versions in between were not tried one by one.
- **What to do:** update Home Assistant (its updates also bring security fixes), then update Hegel Connect.
- **Why:** testing and keeping workarounds for versions of more than a year old costs time that goes to the amplifier instead. Search in the media browser no longer needs a check for Home Assistant versions without it.

### Added
- Four blueprints, each with a one-click import on the [blueprints page](docs/blueprints.md): *Switch the smart plug off after standby* (only after a long standby, an hour by default and at least 30 minutes, so a firmware update that starts at standby can finish, and only within the hours you choose), *Turntable or CD player on power* (a plug that measures power switches the amplifier on to the player's input, and to standby when the player stops, only while it is still on that input), *Rotary knob or buttons* (volume in steps, play/pause, next track, a long press for standby or an input; for the event entity or action sensor of a Zigbee knob or remote) and *Listening log* (each track written to the logbook when it ends, with the seconds really listened, why it ended and whether it was skipped). They ran in a test Home Assistant only, not yet with an amplifier.
- *Standby when idle or nobody is home* can start one of your radio favorites when the first person comes home within the hours you choose, if the amplifier is in standby. Off unless you pick a favorite; existing automations keep working as before. Not yet tried with an amplifier.
- The now-playing event has `content_type`: `music`, `radio` or `podcast`, so a listening log no longer has to guess podcasts from the service name. A podcast never counts as radio, also not when its stream says it is a station (`is_radio` is then `false`).
- Radio favorites beyond the first 50 are read too (up to 200); before, more were cut off. Not tried on an amplifier with that many favorites.

### Changed
- `media_player.search_media` gives, after the matching radio favorites, the stations of the country set in Home Assistant that have the search in their name (whole words, in that order: *NPO Radio 2* for "Radio 2", not *Radio 202*), then the rest in the amplifier's own order. Stations with the same name that are the same station (both from that country, or with the same slogan) come in order of bitrate, and a station of that country gets the country in brackets when the slogan and the bitrate are the same (*Qmusic (NL)*). Without a country in Home Assistant the order stays as before. **Who notices:** Assist's "play <station>" plays the first result, which can now be the station of your own country instead of one elsewhere. Tried with the integration's code on an H150 (not yet through Home Assistant or Assist): "Radio 2" now starts with NPO Radio 2 instead of Radio 21 Hannover, "Joe" with JOE Nederland instead of JOE België; *Classic FM* stays the UK station, also though one in Bulgaria has a higher bitrate. The search within the country runs next to the normal search: on an H150 a search took 0.2 to 0.9 seconds, as before.
- A search no longer leaves a search form behind in the amplifier: the result list is read directly (the amplifier kept every form until it lost power), and searches no longer wait for each other. On an H150 both ways gave the same results for 20 searches (radio and podcasts). The form is still used when an amplifier does not give the list directly.
- *Lower the maximum volume at night* finds the amplifier's *Maximum volume* by itself: pick the amplifier, and the *Start volume* numbers can no longer be picked by mistake. Automations that picked the number keep working. Ran in a test Home Assistant only.

### Fixed
- Radio texts with broken accents (`CafÃ©` for `Café`, UTF-8 that a stream sent as Latin-1 or Windows-1252) are repaired in the title, artist, album and station name of the media player and the now-playing event. Only radio, and only when the text turns back into valid UTF-8. Reported by a listening-log app on an H150; not in our own recording.
- Odd values from the amplifier no longer count as numbers (for example a sample rate sent as text, or `true` as a volume), and starting a station on an amplifier that does not answer waits for one timeout instead of two. Found in a review of the client; not seen on an H150.

### Documentation
- H400 confirmed working by a user on the [Home Assistant forum](https://community.home-assistant.io/t/hegel-connect-local-control-for-hegel-streaming-amplifiers-h150-h200-h400-h600/1027950): switching on, volume and browsing internet radio.

## [0.8.0] - 2026-12-18

### Breaking changes: who is affected and what to do

**One change can break something: entities are *unavailable* while the amplifier is gone.**

- **Who:** only setups where the amplifier is sometimes *switched off at the mains, unplugged or off the network* (for example a power strip that switches off at night, a smart plug, a Wi-Fi or network outage). If your amplifier is always on the network, standby included, nothing changes for you: standby is still *off*, as before.
- **When it shows:** while the amplifier does not answer. The media player, the six stream sensors, *Fixed volume* and the radio favorite select are then *unavailable* instead of *off* or *unknown*. They come back by themselves within a minute of the amplifier answering again.
- **What can break:**
  - an automation, script or template that uses `is_state('media_player.<name>', 'off')` or a state trigger `to: "off"` to mean "the amplifier is not in use": it no longer fires or matches when the amplifier is gone, only in standby;
  - a dashboard card or template that shows the stream sensors and does not expect *unavailable* (it then shows *Unavailable* instead of an empty value);
  - an automation that starts a radio favorite with `select.select_option` while the amplifier is gone: Home Assistant now skips the call (nothing is sent) instead of the call failing with an error, so an automation that relied on that error to stop or retry no longer sees it.
- **What to do:**
  - to ask "is the amplifier gone?", use `binary_sensor.<name>_network` (*off* when gone, *on* in standby and when on);
  - to ask "is it not playing or switched off?", accept both: `states('media_player.<name>') in ['off', 'unavailable']`, or a state trigger with `to: ["off", "unavailable"]`;
  - the five blueprints already handle *unavailable*: nothing to do there.
- **A second, smaller change, for internet radio only:** the media player's `media_title` is now the song title and `media_artist` the artist, split from the one text a station sends (as the now-playing event already did). **Who:** an automation or template that compares `media_title` with the whole text (`"Run - SNOW PATROL"`) while radio plays. **What to do:** compare `media_artist` and `media_title` separately, or use the now-playing event. Cards that show `media_title` and `media_artist` now show both; other services do not change. Tried on an H150 with Qmusic: `A Thousand Miles` and `VANESSA CARLTON` came out as title and artist (the artist in capitals, as the station sends it), and a card showed both.
- **Stays as it was:** the *Network* sensor, the radio favorites sensor (its list of stations), *Maximum volume*, the start volumes, *Remember volume per input* and the now-playing event stay available while the amplifier is gone. A normal start of Home Assistant does not show anything as unavailable, and `homeassistant.update_entity` still reconnects at once.

### Added
- Search podcasts ([#27](https://github.com/Elpea-byte/ha-hegel-connect/discussions/27)): `media_player.search_media` with `media_filter_classes: [podcast]` (or `episode`) searches the amplifier's podcasts; with radio and podcast classes together it gives stations first, then podcasts. Without a filter (or with `channel` or `music`) it still searches radio only, so Assist's "play <station>" keeps starting a station. A found podcast is a folder: open it to its *Episodes* and play one episode (the list then goes on with the next ones), or play the list as a whole. Tried on an H150: a search for podcasts (17 results), opening a podcast to its *Episodes* (998 episodes, about 5 seconds) and playing the whole list, with picture, stream sensors and the now-playing event. Starting one episode failed in a first test and is fixed below; after the fix, one episode started and the list went on with the next one at its end (tried on an H150). While an episode plays, the amplifier reports its title as `Title Placeholder Episode ID: <number>` (no artist, the podcast as the album); Hegel Connect shows the real title instead when it knows it (from the episode list when Home Assistant started it, or from the one report with the real title the amplifier sends at the change to the next episode), and otherwise no title rather than the placeholder, also in the now-playing event. Tried on an H150: an episode started from the media browser and the next one after it both showed their real titles, in the media player and in the event.

- Four blueprints (two automations, two scripts), each with a one-click import on the [blueprints page](docs/blueprints.md):
  - *Follow the TV*: when the TV switches on, the amplifier switches on and goes to the TV's input (optionally at a volume); when the TV switches off, it goes to standby only if it is still on that input. Works with the amplifier's own input name and with a name you gave it in the options.
  - *Switch on when the smart plug turns on*: waits until the amplifier answers (asking Hegel Connect to reconnect meanwhile), switches it on and optionally goes to an input and a volume.
  - *Sleep timer* (script): turns the volume down in steps over 30 minutes (or the `minutes` you pass), then standby, and sets the volume back for next time; it stops when you change the volume or switch off yourself.
  - *Announcement, then back to what played* (script): the announcement recipe, speaking `message` through the amplifier's Cast entity and waiting until it has played instead of a fixed pause.

  All four are valid in the tests, and they run in a test Home Assistant (*Follow the TV*, the sleep timer and the announcement). Tried on an H150 (Home Assistant 2026.11.3):
  - the sleep timer went 12 → 10 → 7 → 5 over two minutes, then standby, and set the volume back to 12 in standby. A change of one step by hand was not noticed in that test; after a fix it stops the timer (tried on an H150: 10 → 11 by hand stopped it within a second);
  - switching on with the smart plug: the amplifier answered 24 seconds after the plug turned on and was on Network at volume 12 after 30 seconds;
  - the announcement was heard and the volume and input came back, but the radio did not start again: the amplifier stayed on Cast's receiver (see *Fixed*). The script now starts what played before when it does not come back by itself, and has an optional language for the text-to-speech (automated tests only);
  - *Follow the TV* was not tried on a real amplifier. Hegel says the H150 itself wakes and selects the input when a digital input gets a signal, so the blueprint is mainly for a TV on an analog input, a set volume, or standby when the TV switches off.

- Two buttons, disabled until you enable them: *Reconnect* (`button.<name>_reconnect`, diagnostic) tries to reach the amplifier now, the same as `homeassistant.update_entity`, and stays available while the amplifier is gone; *Refresh radio favorites* (`button.<name>_refresh_radio_favorites`, config) reads the favorites now, so one added in the Hegel Control app shows without waiting up to six hours, and gives an error when the amplifier refuses. Tried on an H150: both enabled, *Refresh radio favorites* read the five favorites without an error, and *Reconnect* stayed available with the power strip off; once the amplifier had power again it connected 24 seconds later, as long as it takes to start ; pressed as soon as the amplifier answered again it was not faster, because Hegel Connect already connects as soon as the amplifier answers (23.5 seconds after the power came back). *Refresh radio favorites* with a favorite added and removed again (through the amplifier's own web page) went from five to six and back to five, with the select following.
- A repair issue under Settings > Repairs when the amplifier has not answered for 24 hours (a night or a weekend with the power strip off stays below that). It says what to check (power, network, address) and goes away by itself as soon as the amplifier answers again. Checked with automated tests; not yet tried on an H150.

- The now-playing event has `duration` (seconds; null for radio) and `playback_source` (the album or playlist name the service reports, as the media player already has); the blueprint *Log or announce what is playing* passes both on as variables for your own action. Tried on an H150: FLAC from a NAS gave `duration` (72 and 165 seconds) and `channels` (5, a 4.1 mix), and a podcast episode started by its path its `duration`; a NAS reports no album or playlist name for `playback_source`, so it stays empty there. With Spotify Connect (a playlist started from the Spotify app) the event had `playback_source` with the playlist name, and the track, album, artist and playlist URIs (tried on an H150).

- Search tells stations with the same name apart: when one search finds several stations with the same name (on an H150: three times *Classic FM*), each gets its slogan in brackets, or its bitrate when the slogans are the same or a station has none, for example `Classic FM (The World's Greatest Music)`. The search itself gives only the name, so Hegel Connect reads those few stations once more; a name that occurs once is not touched. A radio favorite with the same name as a found station is told apart the same way, the stations are read at once, and when the amplifier stops answering the names stay as they are without further waits. Where the amplifier reports nothing that differs, the names stay the same (on an H150: *Qmusic* in the Netherlands and in Belgium). Tried on an H150: two of the three *Classic FM* got their slogan and *Qmusic* stayed twice *Qmusic*; the third *Classic FM*, which has no slogan, stayed unlabelled in that test and now gets its bitrate (automated tests).

- The now-playing event has `channels` (the number of audio channels, when the amplifier reports it; in the H150 recording radio reports 2), also as a variable in the blueprint *Log or announce what is playing*.
- A tenth blueprint (the third script), *Save what is playing*: it adds the track that plays now to a to-do list as *Artist - Title*, with the station or service, the audio format and, for Spotify, the track link. It saves nothing when the amplifier is off or radio only shows the station. Tried on an H150 with Qmusic: the item was `VANESSA CARLTON - A Thousand Miles` with `Qmusic · MP3 · 16-bit/48kHz`, and nothing was saved while Radio 10 only showed its name. With Spotify the item was *Artist - Title* with `Spotify · spotify:track:...` (the Spotify URI, not an open.spotify.com address).

### Changed
- Marketplace: the manifest says Hegel Connect reaches the amplifier over the local network (`connectivity: network`), for the Marketplace's connectivity filter, and the README's installation section is left out of the Marketplace page (Home Assistant 2026.12 and newer), which has its own install button. GitHub shows the README as before.
- With debug logging on, Hegel Connect logs one line per track change and one per read of the play position, so a report about a wrong position shows what the amplifier answered. Nothing changes without debug logging.
- **Breaking for internet radio (see above):** the media player shows internet radio split into `media_artist` and `media_title`, with the same rule as the now-playing event (a hyphen, en dash or em dash; the station name at the end is dropped; Qmusic's `Title - ARTIST` order). A stream code such as `commercial-in` shows the station instead; programme names (`Qmusic nieuws`) and texts without a dash stay as they are. Tried on an H150 with Qmusic (songs split, and only `Qmusic` during the ads); a `commercial-in` title and Radio 10 songs were not seen in that test.
- The now-playing event knows more that is no song: the station's slogan (from the amplifier), whole radio titles for ads, news, weather, traffic and jingles in the six languages of the integration (for example `reclame`, `news`, `Werbung`, `Nyheter`, `Publicité`, `Publicidad`, `Station ID`; only the whole title, so `Huey Lewis & The News - Hip to Be Square` stays a song, and only on radio, so an album track called `Weather` stays one too; checked with automated tests), a bare web address, jingles of stations with a short name (`538: Nieuws`, `NPO 2 - Nieuws`), a station name with a programme (`Radio 10 - Ochtendshow`), and a podcast episode's placeholder title (`Title Placeholder Episode ID: ...`, which the media player already replaces by the real title; a safety net, automated tests only). Radio titles that differ only in capitals count as one track. The rules are in one place without Home Assistant (`metadata.py`), so they move with the library in 0.9. Checked with automated tests; the slogan and `Qmusic nieuws` forms were seen on an H150.
- The audio format (`audio_format`) shows the sample rate also when no bit depth is reported (`FLAC · 48kHz`), and DSD by its usual name (`DSD64`, `DSD128`, `DSD256`, `DSD512`) instead of `1-bit/2822.4kHz`. More codec names count as lossy (`mp4a`, `m4a`, `HE-AAC`, `AAC+`, `AC3`, `EAC3`, `DTS`) or lossless (`APE`, `WavPack`, `TTA`, `DXD`) when the amplifier reports them as the codec; a bare `audio/mp4` or `m4a` mime type is still not guessed. Checked with automated tests only (no such stream was played on an H150).
- The saved copy of the inputs, volume range and firmware (used to start while the amplifier is off at the mains) is now kept in its own file in Home Assistant's storage instead of in the config entry; it moves there by itself once (tried on an H150: after the update the copy was gone from the entry and in its own file, with the nine inputs), and goes with the entry when you remove it. It is also read again from the amplifier when it answers after a start without it, or after it was gone: new inputs (after a firmware update) reload the integration once, and a new firmware version shows on the device at once (before both waited for the next restart of Home Assistant); a failed read of the version keeps the one that is known. Nothing to do. Checked with automated tests; not yet tried on an H150.
- The now-playing event waits briefly for a new track's details: when the first report of a track lacks its audio quality or its album (seen in the H150 recording, and with podcast episodes on an H150), it waits up to 1.5 seconds and then fires once with what is known. Details that arrive later no longer fire it a second time (on an H150 a podcast episode gave two events, the first without the album). A track from a NAS also waits for its codec name: on an H150 the format (and so *Hi-Res*) came a moment before it, and the event had no codec. Tried on an H150 after the fix: four FLAC tracks from a NAS, also skipped with *next*, each gave one event with the codec. Spotify, which never reports a codec, fires at once as before. Tried on an H150: two podcast episodes each gave one event with the album, and Radio 10 and Qmusic one event per song.
- **Breaking (see above):** while the amplifier does not answer at all (switched off at the mains, unplugged, network down), the media player, the stream sensors (audio quality, codec, sample rate, bit depth, bitrate, streaming service), *Fixed volume* and the radio favorite select are now *unavailable*. Before, the media player showed *off* and the sensors *unknown*. Standby does not change: the amplifier still answers, the media player is *off* and everything stays available. The *Network* sensor (*off* when gone), the radio favorites sensor, *Maximum volume*, the start volumes, *Remember volume per input* and the now-playing event stay available. **What to do:** an automation, script, template or card that tests for `off` to mean "gone" should test `binary_sensor.<name>_network` instead, or also accept `unavailable`; the blueprints already do. A normal start does not show the entities as unavailable for a moment, and `homeassistant.update_entity` still reconnects at once. Announced in 0.7.0. Tried on an H150 (Home Assistant 2026.11.3) with the power strip switched off and on, twice: about 25 seconds after switching off, the entities above were *unavailable* and the *Network* sensor *off*, while the favorites sensor and *Maximum volume* stayed; about 25 seconds after switching on, everything was back with the favorites filled in. A restart of Home Assistant with the amplifier on showed nothing as unavailable, and standby stayed *off*.
- Renaming an input in the options now reloads the integration once, so its *Start volume* entity shows the new name at once (before it kept the old name until the next restart). Hiding or showing inputs still needs no reload. Tried on an H150: renaming *Network* reloaded once and its start volume showed the new name; hiding an input did not reload.
- `media_player.search_media` with a filter the amplifier cannot search (for example `album`, `artist` or `track`) now finds nothing. Before, 0.7 searched radio for any filter, so "play the album X" could start a radio station called X. No filter, `channel` and `music` search radio as before. Tried on an H150 (`album` gave an empty list).

### Fixed
- *Auto standby* changed back by another client to a value the amplifier had pushed before (for example 10 minutes, then 20 minutes from Home Assistant, then 10 minutes again) was ignored until the next read 15 minutes later; it now shows at once (automated tests). A value set in Home Assistant is not undone by an older push either: tried on an H150, 20 minutes set in Home Assistant stayed after other updates, and the amplifier went to standby after exactly 20 minutes.
- *Play* after paused cast music (music cast with a title and an artist) resumed Spotify or started the station that played before it, because cast music was treated like a Cast message. Cast music now counts like any other service, and *play* resumes it the way the web client resumes a paused stream; after a text-to-speech message *play* still resumes what played before. Checked with automated tests; not yet tried on an H150.
- A station name that could not be read (a network hiccup) was not read again until Home Assistant restarted; it is now tried again after the connection returns, and the list of such stations is limited in size. Checked with automated tests.
- Opening a large folder on a media server in the media browser could fail with *no answer* (seen on an H150 with a large NAS folder). Folders now get 30 seconds instead of the usual 10. Tried on an H150: that folder opened in 2 seconds; the earlier failure was not seen again, so whether the longer wait was what helped is not known.
- The now-playing event of a podcast episode had no `duration` (seen on an H150: null in the event while the media player had 1830 and 4554 seconds). Played from its *Episodes* list, an episode reports its length in its resource before the status has it; the length is now read from there too, and the event also waits for it (up to the same 1.5 seconds). Started by its own path an episode already had it (tried on an H150: 1800 seconds in the event). Tried on an H150 after the fix: an episode from its *Episodes* list gave one event with `duration` 1444, the same as the media player.
- A station played from *Recently played* (or a play queue that goes on from a NAS track to a station) fired an event with only the station name, and one with a programme name as the song (`NPO Klassiek - De Klassieken - AVROTROS` with *NPO Klassiek* as the artist), and `station` was empty: seen on an H150, where such a station reports the history list instead of itself, without a name. Hegel Connect now reads the station's name once from the station's own path (validated on an H150: that read gives *NPO Klassiek*), and the event waits for it up to 1.5 seconds. The media player's `media_channel` has the name too. Tried on an H150 after the fix: NPO Klassiek after a NAS track from *Recently played*, and Sublime from the radio history, each gave no event for the station name and a first event for the song with `station` filled in; a programme name did not come by during that test. Later on NPO Klassiek the programme title `NPO Klassiek - Avondconcert - NTR` gave no event either (tried on an H150).
- *Auto standby* shows a change made elsewhere at once: the amplifier pushes it (seen on an H150), so it no longer waits for the read every 15 minutes. Tried on an H150: a change from 20 minutes to off and back showed in Home Assistant within half a second.
- The now-playing event ignores a Cast message (text-to-speech through the amplifier's Cast entity, which an H150 reports as *Google Cast* from the *Casting Default Media Receiver*), and the track that carries on after the message does not fire again. A track that waited for its details does not fire when the connection is lost in the meantime. Tried on an H150: no event for *Google Cast* and none again for the song that carried on, after the announcement script and after a message straight to the Cast entity. Music cast to the amplifier with a title and an artist (Home Assistant's `media_player.play_media` on the Cast entity with metadata, tried on an H150) comes through the same receiver; it now fires the event like a song, while a cast link without a title and an artist still counts as a message. Tried on an H150 after the fix: a cast MP3 with title, artist and album gave one event, and a text-to-speech message right after it none.
- *Auto standby*: when its read right after a start or reconnect fails (the amplifier answers before that part is ready), it is read again after 45 seconds, up to three times, and the last known value and choices stay; before, the entity stayed unavailable until the next read an hour later. Tried on an H150: 35 seconds after the power strip came back the entity had its value again (5 minutes, which the amplifier kept through the power cut).
- Saving the options from a script or the API without `hidden_sources` no longer shows the hidden inputs again: they stay hidden. Sending an empty list still shows every input. The form in the interface always sends the list, so nothing changes there: tried on an H150, where hiding one input and then unticking every input sent the list each time (the last time an empty one), and all inputs came back. Through the API without `hidden_sources` (tried on an H150): only a name was sent, and the hidden inputs stayed hidden.
- *Play* after *stop* also starts a station again that was found with search or picked in the media browser, not only a radio favorite. Up to 20 such stations are remembered until Home Assistant restarts. The station is noted before the command is sent, so it is also kept when the amplifier reports it before it answers the command, and a station the amplifier refuses to start is not kept. A first version of this did not work on an H150: a station starts with a *buffering* report that does not yet say it is radio, and that report made the started station be forgotten. Only a track that really plays (or is paused) and is no radio does that now. Tried on an H150 after the fix: two searched stations started again after stop, also after standby and back on.
- Just after the amplifier is switched on, the radio favorites could come back empty (the amplifier answers before its cloud part is ready), and the list then stayed empty for up to six hours. An empty or failed answer is now read again after 45 seconds, up to three times; a list that was known stays until a new one arrives. An empty list still counts after those retries (for example when you removed every favorite), and an amplifier that has no favorites is then not asked again each time. A good answer stops the retries, and when the amplifier goes away they start afresh once it is back. Tried on an H150: after the power strip came back on, the five favorites were there at once.
- The now-playing event no longer turns *unavailable* for a moment when a read of the amplifier fails (for example a bad answer right after switching it on); coming back would look like a new event to a plain state trigger. The entities that stay available while the amplifier is gone now all follow one rule. On an H150 the event did not turn *unavailable* when the power strip went off or on, or at a restart (only while the integration reloads, as every entity does).
- Starting one podcast episode failed with `getRows 500` (seen on an H150, two podcasts): the amplifier calls an episode a folder but cannot open it. From the media browser an episode now plays as an item of its *Episodes* list, the way the whole list already played; `play_media` with the path of an episode plays that episode on its own. Tried on an H150 from the media browser (the list went on with the next episode) and with the path of one episode (it played on its own, with its real title).
- An error when the amplifier does not answer no longer has its address in it twice (in the log: `Lost connection to Hegel at <address>: <address>: TimeoutError()`); it now reads `no answer (TimeoutError)`. Seen on an H150.
- *Play* after a Cast message (for example text-to-speech through the amplifier's Cast entity) did nothing: the amplifier stays on Cast's receiver (*Casting Default Media Receiver*, "buffering") after the message, and that also made it forget the station that played before. A Cast message now leaves the last station and service as they were, and *play* then starts that station again or resumes Spotify (seen on an H150; the fix is checked with automated tests). A first version of this did not work on an H150: *play* after a message still said there was nothing to resume. Two more causes are fixed: the first report of a Cast message can come without its service name (the title *Google Cast* now counts too, and a report that is only buffering no longer forgets the station), and a station that was found with search was forgotten when Home Assistant restarted. *Play* now uses the path the amplifier reports for the station that played, so it works for any station, also after a restart. Because restoring *playing* in a scene presses *play*, the announcement script's scene step also failed; that step now carries on, so power, input and volume always come back. Checked with automated tests; not yet tried again on an H150.
- Podcasts in the media browser could not be opened past a podcast: its *Episodes* list is a folder that can also be played, and such a folder was only offered to play, so no single episode could be picked. It now opens as well (radio stations, which are also playable folders, still only play). Podcasts and episodes get their own media class (`podcast`, `episode`). An opened *Episodes* list keeps its play button. Tried on an H150.

Each item says what was tried on an H150; everything is also covered by automated tests.

### Tests and CI
- Test coverage is 96.8% (lines and branches) and the CI now requires 95% (it was 87%). The HTTP client is tested method by method against answers in the shape an H150 gives: device info, the full read, every command, playing tracks and folders, the radio favorites, the push queue and the check for older models. A new `pip-audit` job checks the test dependencies for known vulnerabilities; it warns for packages that Home Assistant itself pins (at this time Pillow 12.3.0) and fails for any other.

### Documentation
- A [Music Assistant](docs/music-assistant.md) page: the music over AirPlay, Cast or DLNA, power and volume through Hegel Connect (so the maximum volume applies). Written from the Music Assistant documentation; not tried on an H150 yet.
- [Examples](docs/examples.md#how-much-you-listen-in-hi-res): how many hours a week you listen in Hi-Res, lossless or lossy, and per streaming service, with template sensors and *History stats* ([#37](https://github.com/Elpea-byte/ha-hegel-connect/discussions/37)). Checked in a test Home Assistant with a recorder, not yet on a real one.
- Roadmap: the MAC address as a device connection is researched and not planned before the freeze (no own MAC in the web API; current Home Assistant no longer merges devices of different integrations by it).
- README: a new screenshot of the device page (the current icon, the radio favorite select, the now-playing event and the receiver icon of the media player), taken in English on an H150 playing FLAC from a media server.
- Roadmap: 0.9 becomes a short release before 1.0: the own library, announcements through the media player (with Home Assistant's Radio Browser and local media through `media-source://`), `snapshot` and `restore` actions if announcements work on an H150, the changes that could be breaking, and three more blueprints plus a return-home option in the standby blueprint (blueprints change no entity, so they fit the freeze). Everything else moves to *After 1.0* (optional, nothing existing changes). A `fade_volume` action and a firmware update entity are not planned: the H150 updates itself in standby. Staying in the Marketplace means a useful custom action no longer has to be avoided.
- *Auto standby*: the standby timer in the amplifier's own menu is a separate setting that Home Assistant does not see (15 minutes is its shortest time on an H150). Tried on an H150: with *Auto standby* at 20 minutes and the menu timer at 15, the amplifier went to standby after 15 minutes. The Hegel app has no setting for *Auto standby*; the earlier text said a change there is pushed.
- The roadmap follows Home Assistant's announcement of 1 December 2026 that core no longer accepts new integrations (new ones go to the Marketplace; core only invites the ones it picks): Hegel Connect stays in the Marketplace, 1.0 aims at core quality rather than a core submission, and the core questions are kept only for the case of an invitation.
- The H150 recording used by the tests still had a real Airable cloud id, hidden inside the encoded `airable:context:` values; those values are now a placeholder.

## [0.7.0] - 2026-11-26

Requires Home Assistant 2025.4 or newer (searching needs a newer one; older versions just do not offer it). Nothing needs to be done after updating: the new entities (the now-playing event, auto standby, the extra start volumes) are disabled until you enable them. Two small things you can notice are listed under *Changed*: the media type of the media player and the attributes that are no longer in the history. Version 0.8 will make the entities *unavailable* when the amplifier cannot be reached (announced under *Changed*).

### Added
- Now-playing event ([#36](https://github.com/Elpea-byte/ha-hegel-connect/discussions/36)): `event.<name>_now_playing` fires `track_changed` when a new track starts, with title, artist, album, service, input, audio quality, codec, sample rate, bit depth, bitrate and `is_radio`. Pause, resume and a repeating track do not fire it, and a track already playing at startup is not announced. Internet radio waits for the song (the station name alone is not a track) and splits `Artist - Title` into artist and title, with the station in `station`. Disabled until you enable it, because every track is stored in the Home Assistant database; nothing existing changes. Tried on an H150 with Spotify and internet radio; not with a media server.

- Auto standby ([#42](https://github.com/Elpea-byte/ha-hegel-connect/discussions/42)): `select.<name>_auto_standby` shows and changes the amplifier's own idle timer (off, or 5, 10 or 20 minutes without activity; the choices come from the amplifier). Disabled until you enable it, so nothing changes for existing setups. Tried on an H150: with 5 minutes it went to standby by itself after exactly 5 minutes idle on the network input, not while music played. Not tried: how it works together with the standby timer in the amplifier's own menu, pause, a power cut, and other models.

- A fifth blueprint, *Log or announce what is playing*, for the now-playing event: it writes each new track to the logbook and runs an action of your own (for example a notification) if you choose one. Optional filters on audio quality and on internet radio. Nothing is sent unless you choose an action. Valid as a blueprint and as an automation in the tests; its trigger and filters are run in a test as well. Not yet tried on Home Assistant with a real amplifier.
- Spotify tracks can be started again: while Spotify plays, the media player's `media_content_id` is the track URI (`spotify:track:...`), and the now-playing event has `spotify_uri`, `spotify_album_uri`, `spotify_artist_uri` and `spotify_playlist_uri` (the playlist it plays from, if any; null for other services). The track URI is also what tells two tracks with the same title apart for the event. Radio is unchanged (`media_id`). Tried on an H150 playing Spotify, including starting the same track and the playlist again with SpotifyPlus 1.0.225. Played from an artist and from an album on the same amplifier: the event carried the album and artist URIs (the album URI changed with the album), and `spotify_playlist_uri` stayed empty because neither is a playlist; the media player's `media_playlist` then shows the name of the artist's *Popular* list or of the album. Starting the album or artist URI again was not tried. Other services (TIDAL, Qobuz, AirPlay, UPnP) were not looked at on a real amplifier, nothing was built for them.

### Added (search)
- Search internet radio from the media browser ([#27](https://github.com/Elpea-byte/ha-hegel-connect/discussions/27)): the action `media_player.search_media` finds stations on the amplifier (up to 17 per search), and a found station starts like a favorite. Home Assistant 2026.11's own media browser has no search box yet, so it is used by cards, scripts and Assist; versions of Home Assistant without the action just do not offer it. Tried on an H150: searches, a search with no result, several at once, and starting a found station. Podcasts are planned for 0.8.
- Search puts matching radio favorites first, then all radio. Home Assistant's Assist ("play Qmusic on the amplifier", intent `HassMediaSearchAndPlay`) searches with `media_player.search_media` and plays the first result, so a spoken name now starts the favorite. Tried on an H150 with Assist (text): "play Radio 10 on the Hegel H150" started the favorite. Assist needs the name or an alias of the entity: "the Hegel" was not found for the entity *Hegel H150*.
- The amplifier keeps every search form until it loses power, so a search now reuses its form instead of making a new one each time. Tried on an H150: seven searches made one form, and after the amplifier lost power the next search worked again with a new form.
- The media browser no longer shows the *Search* folder of the radio section (it opened an empty page); seen on an H150.
- The now-playing event ignores what is not a song: the titles `commercial-in`, `commercial-out` and `Ad break` that some stations send around their commercials, station jingles that start with the station name (such as `Qmusic nieuws`), and an announcement played through the DLNA renderer (`Home Assistant` or `UPnP Renderer` on *Media Servers*). Seen on an H150 on Qmusic (`commercial-in`, `-out`, `Ad break` and `Qmusic nieuws` gave no event, in 25 minutes) and on Radio 10; the DLNA title is covered by tests only.
- Internet radio titles: Qmusic sends `Title - ARTIST` where most stations send `Artist - Title`. When only the second part is in capitals the event takes it as the artist, so `Take Me Back - KYGO & MAX MCNOWN` gives artist KYGO & MAX MCNOWN. Seen on an H150: four Qmusic songs and five Radio 10 songs came out in the right order (the order was wrong before); other stations unchanged. A title ending in `LIVE`, `REMIX` or `EDIT` is covered by tests only.

### Changed
- **Announcement for 0.8 (breaking):** when the amplifier cannot be reached at all (switched off at the mains, network down), its entities will become *unavailable* instead of showing *off*. Standby stays *off*, and the *Network* binary sensor keeps telling the two apart. Automations that test for `off` should also look at `unavailable`; the blueprints already do (see below).
- The media player is now a receiver (`device_class: receiver`) and reports `media_content_type: channel` and `media_channel` (the station) while internet radio plays, `music` for other network streams, and nothing on other inputs. Before it always said `music`. Seen on an H150 with Qmusic and Radio 10 (`channel` and the station while playing, `music` after stop, nothing in standby).
- Pictures that come over plain `http://` (radio logos, a NAS) are now fetched by Home Assistant instead of by the browser, so they also show on an https page (Nabu Casa, your own certificate) and outside the house. Only `https://` pictures on a public address still go straight to the browser (not https on a local address or name). Seen on an H150 with the radio logos: the picture comes through Home Assistant (200, PNG). Not tried over https from outside the house, and the local-address rule is covered by tests only.
- Attributes that only repeat or rarely change (`input_names`, `fixed_volume`, `max_volume`, `can_pause`, `volume_raw`) are no longer stored in the Home Assistant database. They are still on the entity; only their history is gone. Seen on an H150: the rows from before the restart have them, the rows after it do not.
- The *Maximum volume* number and the start volumes follow the volume range of the amplifier instead of a fixed 100; a saved or default 100 is shown as the top of the range, not above it (seen on an H150: top 100, value 70; a range below 100 is covered by tests only, no model with one is known). There is now a start volume entity for every input, also the hidden ones (all disabled until you enable them), so unhiding an input later finds it. Seen on an H150: nine entities for nine inputs, five of them hidden ones.
- The *Fixed volume* sensor is *unknown* while the amplifier does not answer, instead of keeping the last value. The diagnostics file no longer waits for a timeout when the amplifier is gone and lists a few more settings (`max_volume`, `remember_volume`, `fixed_inputs`, `favorites_count`, `started_offline`).
- Blueprints: the amplifier being *unavailable* or *unknown* now counts as not on in *Radio at a time* and *Standby when idle*; *Reconnect after the smart plug* also starts when the plug comes back from *unavailable*; *Log or announce what is playing* has the cover picture and the Spotify URIs as variables for your action.
- The now-playing event also has `image_url` (the cover or station logo, for example for a notification). A title ending in a capitalised version word (`LIVE`, `REMIX`, `EDIT` ...) is no longer taken for an artist.
- The diagnostics file now also lists the model, firmware, volume range, the auto-standby choices of the amplifier and the features of the media player, so a model report shows what the amplifier offers. Nothing that identifies the amplifier or its owner is added. Seen on an H150: no address, id or account name in the file.
- The text after setup now links to the README section that explains how to enable the optional entities.
- The automated tests also run against Home Assistant 2025.4, the oldest supported version.
- The auto-standby select is read again every 15 minutes (before: every 6 hours), because the amplifier does not report a change of the setting; a change in the Hegel app shows up within a quarter of an hour. One small read each time, and only while the entity is enabled.
- The auto-standby select no longer shows its old value for a moment when the connection returns; it stays unavailable until the amplifier has answered (seen on an H150 as 36 ms).
- After setup a text says that optional entities are off until you enable them, and for a model the maintainer has not tested (everything but the H150) it asks for a [model report](https://github.com/Elpea-byte/ha-hegel-connect/issues/new?template=model_report.yml). All six languages; tested with the fake amplifier, not seen in the interface yet.
- Setup: you can paste the address from your browser (for example `http://192.168.1.50/webclient/`); only the host (and an explicit port) is used, in setup and when changing the address. The error *Cannot reach the amplifier* now says how to check it (open the address followed by `/webclient/` in a browser), changing the address has a description, and the discovery confirmation shows the model. All six languages. Tested with the fake amplifier. An empty address (for example only `http://`) is refused with a clear message (before, it said the amplifier could not be reached). A port is kept for IPv4 and IPv6 alike (`[addr]:port`). IPv6 addresses typed by hand put brackets in the request URL (checked on the URL only, not with a real IPv6 amplifier); discovery stays IPv4-only.

### Fixed
- Answers with an integer of more than 19 digits are refused as invalid JSON instead of causing repeated errors. A normal answer is not affected (the largest integer in the recording of an H150 has 16 digits).
- A new internet radio search no longer makes a second search form when the amplifier does not answer at all.
- The saved volumes of "remember volume per input" are removed when you remove the integration from Home Assistant, instead of staying behind in its storage.
- "Remember volume per input" no longer saves a volume under an input the amplifier does not list.

These three were only checked with automated tests, not on a real amplifier.

### Documentation
- Roadmap, open question 1 before core: what core's brand files and documentation show about a second integration of one brand (Yamaha, Denon, LG), marked as fact or interpretation. No decision is made.
- The roadmap table is one line per version, with the items as a list per version below it (built, open), including the Spotify URIs and the text after setup.
- `docs/REFERENCE.md` now also has a table of the actions (what works and when it is refused), the standard attributes of the media player that dashboards use, and the attributes of the radio favorites sensor. A test checks that every key of the now-playing event is listed.
- Pages and README lines about features that are not released yet say so (*New in 0.7, not released yet*), and a test fails when such a marker names a version the manifest has reached, so the markers go with the release.
- New `docs/REFERENCE.md`: media player states, volume, every entity with its translation key, default and states, all attributes, `play_media` ids, every translated error, the rule about the amplifier's own input names, and which entity or attribute to use in a trigger ([#28](https://github.com/Elpea-byte/ha-hegel-connect/discussions/28)).
- README: the troubleshooting section lists the usual symptoms with cause and fix (not discovered, cannot reach, does not look like a Hegel, entity ids, Spotify controls, start volume, inputs not known, empty now playing). Two entries come from the code and were not tried on a real amplifier; they say so.
- The README is shorter and follows the order of a new user: is it for my model, install, set up, first steps, troubleshooting, features. The long sections moved to pages in `docs/` (now playing, volume per input, auto standby, announcements, blueprints, streaming services, examples, reference). Links in the README are absolute, so they also work where HACS and the Marketplace show the README (not checked there).
- README: the now-playing example no longer logs the previous track again when the integration reloads. The event entity goes *unavailable* and comes back with the time of the last event, so the example (and the new blueprint) ignore a change from or to *unavailable* or *unknown* (`not_from` and `not_to`). The README also says that entity ids follow the language of Home Assistant and where to find them, and that it was tried on Home Assistant 2026.11.
- README: how to put the amplifier back after an announcement with a scene ([#33](https://github.com/Elpea-byte/ha-hegel-connect/discussions/33)), tried on an H150 apart from the spoken message itself, and what to expect from the now-playing event per service.
- README: the install section leads with searching for *Hegel Connect* in HACS or the Marketplace now that it is in the HACS default list; the custom repository steps stay as the fallback. The platforms row lists `select`, `switch` and `event`.

## [0.6.0] - 2026-11-07

Requires Home Assistant 2025.4 or newer. Nothing needs to be done after updating: the new volume entities are disabled until you enable them.

### Added
- Four blueprints with import buttons ([#31](https://github.com/Elpea-byte/ha-hegel-connect/discussions/31)): reconnect after a smart plug turns on, radio favorite at a set time, standby when idle or nobody is home, and a lower maximum volume at night. They are checked in the tests (valid blueprint and automation, README buttons) and with yamllint in the CI.
- Optional volume per input ([#29](https://github.com/Elpea-byte/ha-hegel-connect/discussions/29)): a *Start volume* number for each input (0 = leave the volume alone) and a *Remember volume per input* switch. Both are disabled until you enable them, so nothing changes for existing setups. They apply when Home Assistant switches the input and stay within the maximum volume. An input with fixed volume is learned when you switch to it, and its start volume entity then turns unavailable. Turning the switch off clears the remembered volumes. The range of the start volume follows the maximum volume.

### Fixed
- The start volume entity of an input with fixed volume refuses a value with a clear, translated error (Home Assistant itself already skips service calls to it while it is unavailable).
- *Play* no longer pulls music over from another device or switches the amplifier away from the input it is on: it only resumes on the network input. On any other input, or in standby, it answers that there is nothing to resume. This also applies to resuming Spotify and live radio ([#30](https://github.com/Elpea-byte/ha-hegel-connect/discussions/30)).
- Lowering the *Maximum volume* below the current volume now brings the volume down at once, instead of leaving it above the new maximum until the next volume command.
- *Play* after you stopped live radio starts the same favorite again, instead of answering that there is nothing to resume (live radio cannot pause, so stopping is all there is). Only when radio was the last thing played and the station is one of your favorites ([#30](https://github.com/Elpea-byte/ha-hegel-connect/discussions/30)).
- *Volume up* from Home Assistant no longer turns the amplifier down when it is already above the maximum volume (for example after you turned the knob): *louder* now does nothing there, and *quieter* still goes down to the limit.
- The stream sensors (audio quality, bitrate, streaming service and the others) show what the amplifier reports while a track is starting, instead of going empty until it says "playing". Values it does not report yet stay empty.

### Changed
- Requires Home Assistant 2025.4 or newer (the old minimum of 2025.2 never worked: the integration cannot load there).
- `homeassistant.update_entity` on any Hegel Connect entity now makes a waiting connection retry at once and starts the back-off over, instead of waiting up to 60 seconds. Nothing changes while the connection is healthy.

### Development
- `AGENTS.md` and `CONTRIBUTING.md` describe the new files, the yamllint check and the rules for blueprints, optional features and renamed inputs.
- Minimum Home Assistant version in `hacs.json` is now 2025.4.0 (was 2025.2.0). The old value was never tested: 2025.2 cannot load the integration (`AddConfigEntryEntitiesCallback` is missing there). The full test suite passes on 2025.4.4.
- The manifest names a category (Speakers & audio), so the Marketplace can show Hegel Connect under it.

### Documentation
- README: that fixed volume is only learned when you switch to the input; where to find the optional (disabled) entities, that *0 = off*, when the volume is set and when not, the smart-plug example for `update_entity` and the start-up time of the amplifier.
- README: a note for the options (hide and rename inputs): saved through the API or a script, `hidden_sources` must be sent again, or hidden inputs show up again. The form in the interface fills it in.
- The "Maximum volume entity" field of the night blueprint says to pick the maximum volume, not a start volume (the list shows all numbers of the integration).
- README: installation steps for the Marketplace of Home Assistant 2026.11, next to HACS (which it replaces from that version).
- New [docs/ROADMAP.md](docs/ROADMAP.md): the direction towards 1.0 (plans, not promises).
- README: a note not to install Hegel Connect together with the similar `hegel_streaming` integration for the same amplifier (both would be offered by discovery).
- Ideas and feature requests now go in GitHub Discussions (Ideas) instead of issues, so the issue list (and the counter HACS shows) only holds bugs and model reports. The "Feature request" issue form is replaced by a link to Discussions.
- The README has "My Home Assistant" buttons: one to open the repository in HACS, one that asks to set up the integration, to enter the address by hand (usually not needed, because the amplifier is discovered automatically). Both were tried on a Home Assistant instance.
- The README now shows the radio favorite select as the one way to start a station; the older `play_media` example with a template on the favorites sensor is gone (it still works).

## [0.5.0] - 2026-10-20

### Added
- Radio favorite select (`select.<name>_radio_favorite`): choose one of the amplifier's radio favorites from a list to start it, in automations, scripts, voice assistants and dashboard cards. It shows the favorite that is playing, and keeps the station you chose selected while the amplifier switches to it (no flicker to unknown). The list follows the favorites in the Hegel Control app (#14).

### Fixed
- A number that is too large for Python (such as `1e999`) in an answer from the amplifier is skipped like other odd values, instead of restarting the push connection. A media id with a character like a superscript two instead of a digit now gives the normal "unknown media" error.
- A device answering with a non-finite number (such as 1e999) is now refused as invalid JSON instead of causing repeated errors.

### Documentation
- H200 confirmed working by a user (#17): status, artwork, track info and pause/play, also with Qobuz Connect.
- Tested on Home Assistant 2026.10.

### Security
- Discovery only connects to an IP address: the address in the _sues800device announcement is used only when it is an IPv4 address that the announcement came from, and a UPnP (SSDP) announcement with a host name or a broken address is ignored. Before, a device on your network could announce a different target for Home Assistant to contact. Manual setup is unchanged.
- Answers from the amplifier are read in chunks and refused above 8 MiB (a normal answer is a few KB), so a faulty or fake device cannot fill Home Assistant's memory.

### Development
- Tests now run on Python 3.14 against Home Assistant 2026.10 (pytest-homeassistant-custom-component 0.13.373, pytest-cov 7.1.0), with mypy 2.4.0. No change for users.
- The GitHub workflows run with read-only repository permissions, and every action is pinned to a commit (Dependabot keeps them current).

## [0.4.1] - 2026-10-08

### Fixed
- Play after pause no longer fails with "Directory is empty" (Qobuz Connect, media servers and other services, #17). Hegel Connect now resumes the way the Hegel web client does: by sending pause again, which the amplifier treats as a toggle. Spotify Connect keeps its own resume action.
- Play while nothing is paused now explains that there is nothing to resume, instead of sending a command that the amplifier refuses.
- Internet radio: pause gave an error (the amplifier has no pause for live radio and answered "Control is not supported"). Pause and play/pause now stop the station, like the Hegel web client; other services keep a real pause. New attribute `can_pause` tells cards when to show a stop button instead of pause.
- Media browser: placeholder rows of the amplifier (such as an empty media server list) are no longer shown as playable items.

## [0.4.0] - 2026-10-07

### Added
- Shuffle and repeat (`shuffle_set`, `repeat_set`), where the amplifier allows them (media server, USB), using the same play modes as the Hegel web client.
- Seeking within a track (media player `media_seek`), where the amplifier allows it: tracks from a media server or USB. Not for Spotify Connect or radio, like the Hegel web client.

### Fixed
- At a track change the position starts at 0 at once; before, the new track briefly showed the old track's position, so progress bars ran backwards.

## [0.3.3] - 2026-10-07

### Fixed
- Icon: no tile behind the knob any more, so it no longer shows as a white square in the integrations list on dark themes; light and dark variants now match other integrations.

## [0.3.2] - 2026-10-07

### Changed
- New icon in a calm black, white and grey style, with a variant for dark themes.
- Shorter, calmer texts when adding the amplifier (all six languages).

### Added
- Media player: `media_playlist` shows what the track plays from (a playlist or album), when the service reports it.

## [0.3.1] - 2026-10-07

### Changed
- Codec, sample rate, bit depth and bitrate sensors are on by default again: owners of a hi-fi amplifier want to see them. This reverts the change in 0.3.0.
- Sample rate, bit depth and bitrate no longer keep long-term statistics (an average sample rate means nothing). Their history is kept as before. Home Assistant may offer to delete the old statistics under *Developer tools > Statistics*; that is safe.

## [0.3.0] - 2026-10-07

### Fixed
- A manually entered IPv6 address now works: it is put in square brackets in URLs (it may also be typed as `[address]`). Discovery still uses IPv4 only.

### Changed
- Dependabot opens its pull requests against `dev`.
- Codec, sample rate, bit depth and bitrate sensors are disabled by default on new installs (enable them on the device page). Existing installs keep their current setting. Audio quality and streaming service stay on.

### Added
- Issue template for feature requests.
- `quality_scale.yaml`: honest self-assessment against Home Assistant's integration quality scale.
- CI: strict type check (mypy), coverage report with a floor, and 100% coverage required for the config flow.
- README: how to remove the integration, and a note on the built-in Hegel integration's discovery.
- README: "At a glance" summary and a plain-language disclaimer.
- `AGENTS.md` with checks and rules for AI coding agents.

## [0.2.1] - 2026-10-06

### Fixed
- Options: after an error (duplicate name) the form keeps what you typed instead of showing the stored values again.
- Options: a stored hidden input that the amplifier no longer has no longer breaks the form.
- Wrong input from the user (unknown input, fixed volume, item that cannot be played) is now reported as a service validation error instead of a general error.

### Tests
- The back-off test patches only the coordinator's own wait, not `asyncio.sleep` everywhere.
- Options keep typed input after an error and skip stale hidden inputs; an unknown input is a user error.

## [0.2.0] - 2026-10-06

### Added
- Options: hide inputs you do not use and give inputs your own name (shown in the source list and on dashboards; the amplifier's own names keep working in automations). Changes apply at once, without a reload.
- Attribute `input_names` (shown name -> amplifier name), so custom cards can keep icons for renamed inputs.

### Tests
- The back-off test now drives the listener itself with a failing poll and checks the waits (5, 10, 20, 40, 60 s); without back-off it fails.
- Options: hiding and renaming inputs, and refusing duplicate names.

## [0.1.2] - 2026-10-06

### Fixed
- Back-off when the event queue keeps failing now really works: the counter is only reset after a poll that succeeded.
- Play: the Spotify resume is only tried when the streaming service is unknown, not for other services.

### Documentation
- Known limitations (input named "Network", unauthenticated local API); CONTRIBUTING mentions `ruff format`.

## [0.1.1] - 2026-10-06

### Fixed
- Discovery: a new address announced over mDNS is only used after the device at that address confirms it is the same amplifier.
- The push listener can no longer stop on an unexpected answer; it logs it and reconnects. Backs off when the event queue keeps getting lost.
- Manual setup and reconfigure check the model and the amplifier's id (reconfigure refuses a different amplifier); no more IP address as fallback id.
- Radio favorites are also refreshed after starting while the amplifier was off at the mains.
- No double reload after reconfigure; `max_volume` attribute follows the number entity right away.
- Diagnostics also hide stream and artwork URLs (they can point to a NAS on your network).

### Added
- Error messages in all six languages; H200 in the Google Cast discovery.

## [0.1.0] - 2026-10-06

First release. Tested on the H150; H200, H400 and H600 are expected to work.

### Added
- Local push control: power, volume (with a maximum), mute, inputs, play/pause, next/previous and stop where the streaming service allows it.
- Now playing with artwork, track position and streaming format sensors (quality, codec, sample rate, bit depth, bitrate, service).
- Spotify Connect: play resumes the session instead of breaking it.
- Media browser: radio favorites, internet radio, media servers (UPnP/DLNA), USB stick and recently played. Albums play as a whole, like in the Hegel web client.
- Radio favorites sensor, network sensor and fixed-volume (home theater bypass) sensor.
- Automatic discovery, the same way the Hegel Control app finds the amplifier; older Hegel models are recognised during setup and pointed to the built-in integration.
- Diagnostics without IP address or device ids.
- English, Dutch, Norwegian (Bokmål), German, French and Spanish.

[Unreleased]: ../../compare/v0.8.0...dev
[0.8.0]: ../../compare/v0.7.0...v0.8.0
[0.7.0]: ../../compare/v0.6.0...v0.7.0
[0.6.0]: ../../compare/v0.5.0...v0.6.0
[0.5.0]: ../../compare/v0.4.1...v0.5.0
[0.4.1]: ../../compare/v0.4.0...v0.4.1
[0.4.0]: ../../compare/v0.3.3...v0.4.0
[0.3.3]: ../../compare/v0.3.2...v0.3.3
[0.3.2]: ../../compare/v0.3.1...v0.3.2
[0.3.1]: ../../compare/v0.3.0...v0.3.1
[0.3.0]: ../../compare/v0.2.1...v0.3.0
[0.2.1]: ../../compare/v0.2.0...v0.2.1
[0.2.0]: ../../compare/v0.1.2...v0.2.0
[0.1.2]: ../../compare/v0.1.1...v0.1.2
[0.1.1]: ../../compare/v0.1.0...v0.1.1
[0.1.0]: ../../releases/tag/v0.1.0
