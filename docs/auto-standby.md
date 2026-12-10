[← README](../README.md) · [Reference](REFERENCE.md) · [All pages](README.md)

# Auto standby

The amplifier can put itself in standby after a while without activity. That is a setting inside the streamer of the amplifier, and *Auto standby* (`select.hegel_h150_auto_standby`, under the device's disabled entities, off until you enable it) shows and changes it: Off, or after 5, 10 or 20 minutes, the choices the amplifier itself offers. The amplifier counts the time itself, so it also works when Home Assistant is not running.

Tried on an H150 (Home Assistant 2026.11, 5 minutes): on the network input without playing it went to standby exactly 5 minutes after the last activity, with Home Assistant doing nothing; while music plays or is paused it does not count, and after stopping the 5 minutes start again. Good to know:

- This is not the standby timer in the amplifier's own menu: that is a separate setting, with other choices (15 minutes is the shortest on an H150), and Home Assistant does not see it. Tried on an H150: with *Auto standby* at 20 minutes and the menu timer at 15 minutes, the amplifier went to standby after 15 minutes, while *Auto standby* still showed 20 minutes. The timer that runs out first wins, so set the one you do not use to its longest time or off.
- Home Assistant reads it when it connects and every 15 minutes, and the amplifier reports a change of this setting made by another client at once (seen on an H150, with a change sent from the web client page; shown at once from 0.8, not released yet). The Hegel app and the web client have no setting for it themselves.
- Pause does not count as idle: on an H150 a track paused for 28 minutes did not go to standby with 5 minutes set. Stopped, or switched on without playing, it went to standby after exactly 5 minutes.
- The setting survives a power cut (tried on an H150: still 5 minutes after the power strip was off and on).
- Not tried: a silent digital input, and other models. An amplifier that does not have the setting shows the entity as unavailable.
- The [blueprint](blueprints.md) *Standby when idle or nobody is home* is still the way to switch off when everybody has left, or after a time other than 5, 10 or 20 minutes.
