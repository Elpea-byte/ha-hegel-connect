[← README](../README.md) · [Reference](REFERENCE.md) · [All pages](README.md)

# Music Assistant with a Hegel amplifier

> **A plan, not tried on an H150 yet.** This page puts together what the [Music Assistant documentation](https://www.music-assistant.io/ha-plugin/) says (version 2.10) and what Hegel Connect offers. Tried it? Please tell how it went in a [discussion](https://github.com/Elpea-byte/ha-hegel-connect/discussions), so this page can say what works.

[Music Assistant](https://www.music-assistant.io/) plays your music library and streaming services to the speakers and players in your home. A Hegel H150, H200, H400 or H600 can be such a player. The idea is to split the work:

- **The music** goes from Music Assistant to the amplifier's built-in streamer, over AirPlay, Google Cast or DLNA (UPnP).
- **Power and volume** go through Hegel Connect, so the amplifier wakes from standby when Music Assistant starts to play, and the maximum volume of Hegel Connect still applies.

## 1. The player in Music Assistant

In Music Assistant, add a player provider for one of the ways the amplifier receives music (Settings > Player Providers). Music Assistant advises its own providers over the *Home Assistant Media Players* fallback.

| Provider | Notes |
| :---- | :---- |
| AirPlay | The amplifier supports AirPlay 2. |
| Google Cast | The amplifier has Cast built in. |
| DLNA | The amplifier is a UPnP renderer. |

Which one gives the best sound and the most reliable playback on a Hegel is exactly what has not been tried yet.

## 2. Power and volume through Hegel Connect

The Home Assistant plugin of Music Assistant can link Home Assistant entities to the power, volume and mute controls of any player ([its documentation](https://www.music-assistant.io/ha-plugin/#linking-home-assistant-entities-to-player-controls)):

1. In Music Assistant, Settings > Plugins > Home Assistant: add `media_player.hegel_h150` (the entity of Hegel Connect, see the [reference](REFERENCE.md)) to the lists for power, volume and mute.
2. Open the Hegel player (from step 1) in Settings > Players > Player Controls, and choose the Hegel Connect media player for power, volume and mute.

What to expect:

- **Power:** Music Assistant switches the amplifier on from standby (network standby keeps it on the network). Music Assistant notes that this cannot switch on a player that is switched off at the mains: an amplifier on a smart plug that is off has to get its power back first (see the blueprint *Switch on when the smart plug turns on* in [blueprints](blueprints.md)).
- **Volume:** set through Hegel Connect, so the [maximum volume](volume-per-input.md) applies, and an input with fixed volume is not changed.
- **Input:** expected to follow by itself: the amplifier goes to its network input when its streamer starts to play. If it does not, an automation that selects `Network` when Music Assistant starts to play does it.

## 3. What Hegel Connect shows meanwhile

While Music Assistant plays, Hegel Connect shows what the amplifier itself reports: AirPlay and Cast have their own labels in the [streaming services table](streaming-services.md), and the now-playing event fires for each new track if the amplifier sends the title along. Whether it does with Music Assistant is one of the things to find out.
