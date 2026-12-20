"""The blueprints in blueprints/ are valid Home Assistant blueprints and stay in step with docs/blueprints.md."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path
import re
import shutil
from urllib.parse import quote

from homeassistant.components.automation.config import async_validate_config_item
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.components.blueprint.schemas import BLUEPRINT_SCHEMA
from homeassistant.components.script.config import async_validate_config_item as async_validate_script
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

ROOT = Path(__file__).parent.parent
DIR = ROOT / "blueprints" / "automation" / "hegel_connect"
SCRIPT_DIR = ROOT / "blueprints" / "script" / "hegel_connect"
FILES = sorted(DIR.glob("*.yaml")) + sorted(SCRIPT_DIR.glob("*.yaml"))
REPO_BLOB = "https://github.com/Elpea-byte/ha-hegel-connect/blob/main/blueprints/"
# Inputs that pick an entity of another integration (the plug, the TV, Cast, text-to-speech).
OTHER_ENTITIES = {"plug", "tv", "cast_player", "tts_engine", "todo_list", "knob", "power_sensor"}


def _domain(path: Path) -> str:
    return path.parent.parent.name  # automation or script


# Values for every input, so each blueprint can be filled in and checked as an automation.
SAMPLE_INPUTS = {
    "amplifier": "media_player.hegel_h150",
    "favorite_select": "select.hegel_h150_radio_favorite",
    "station": "Radio 10",
    "at": "07:00:00",
    "days": ["mon", "tue"],
    "volume": 20,
    "only_when_off": True,
    "plug": "switch.audio_plug",
    "connected": "binary_sensor.hegel_h150_network",
    "give_up_after": 120,
    "idle_minutes": 30,
    "when_away": False,
    "max_volume": "number.hegel_h150_maximum_volume",
    "night_from": "22:00:00",
    "night_until": "07:00:00",
    "night_max": 30,
    "day_max": 100,
    "event_entity": "event.hegel_h150_now_playing",
    "logbook": True,
    "notify_action": [],
    "only_quality": [],
    "skip_radio": False,
    "skip_below": 30,
    "pause_timeout": 10,
    "finished_action": [],
    "tv": "media_player.tv",
    "source": "Optical 1",
    "standby_with_tv": True,
    "off_delay": 10,
    "default_minutes": 30,
    "steps": 10,
    "restore_volume": True,
    "cast_player": "media_player.hegel_h150_cast",
    "tts_engine": "tts.speech",
    "max_seconds": 60,
    "language": "nl",
    "todo_list": "todo.heard_on_the_radio",
    "off_after": 60,
    "off_from": "23:00:00",
    "off_until": "06:00:00",
    "knob": "sensor.knob_action",
    "turn_up": "rotate_right",
    "turn_down": "rotate_left",
    "click": "single",
    "double_click": "double",
    "long_press": "hold",
    "step": 1,
    "long_press_does": "power",
    "power_sensor": "sensor.turntable_power",
    "threshold": 5,
    "standby_after": 10,
    "welcome_station": "Radio 10",
    "welcome_from": "07:00:00",
    "welcome_until": "22:00:00",
    "welcome_volume": 20,
}


def _load(path: Path) -> Blueprint:
    return Blueprint(load_yaml_dict(str(path)), path=str(path), expected_domain=_domain(path), schema=BLUEPRINT_SCHEMA)


def test_the_blueprints_are_there() -> None:
    assert [f"{_domain(f)}/{f.stem}" for f in FILES] == [
        "automation/follow_the_tv",
        "automation/listening_log",
        "automation/night_volume_limit",
        "automation/now_playing",
        "automation/player_on_power",
        "automation/plug_off_after_standby",
        "automation/radio_at_time",
        "automation/rotary_knob",
        "automation/smart_plug_reconnect",
        "automation/standby_when_idle",
        "automation/switch_on_from_the_mains",
        "script/announcement",
        "script/save_track",
        "script/sleep_timer",
    ]


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_blueprint_is_valid(path: Path) -> None:
    blueprint = _load(path)
    meta = blueprint.data["blueprint"]
    assert meta["source_url"] == f"{REPO_BLOB}{_domain(path)}/hegel_connect/{path.name}"
    assert meta["name"].startswith("Hegel Connect")
    assert meta["description"]
    assert meta["homeassistant"]["min_version"]
    assert set(blueprint.inputs) <= set(SAMPLE_INPUTS)
    for name, option in blueprint.inputs.items():
        assert option and option.get("name"), f"{name} needs a name"
        selector = option["selector"]
        # Entity pickers show only this integration's entities (except the ones of other integrations).
        if "entity" in selector and name not in OTHER_ENTITIES:
            assert [f["integration"] for f in selector["entity"]["filter"]] == ["hegel_connect"], name


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
async def test_blueprint_makes_a_valid_automation(hass: HomeAssistant, path: Path) -> None:
    blueprint = _load(path)
    inputs = {name: SAMPLE_INPUTS[name] for name in blueprint.inputs}
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": path.name, "input": inputs}}).async_substitute()
    if _domain(path) == "script":
        validated = await async_validate_script(hass, "test", {"alias": "test", **config})
    else:
        validated = await async_validate_config_item(hass, "test", {"id": "test", "alias": "test", **config})
    assert validated is not None
    assert validated.validation_status == "ok", validated.validation_error


def test_the_blueprint_page_lists_every_blueprint_with_an_import_button() -> None:
    readme = (ROOT / "docs" / "blueprints.md").read_text(encoding="utf-8")
    assert "docs/blueprints.md" in (ROOT / "README.md").read_text(encoding="utf-8")  # the README links to the page
    for path in FILES:
        raw = (
            "https://raw.githubusercontent.com/Elpea-byte/ha-hegel-connect/main/blueprints/"
            f"{_domain(path)}/hegel_connect/{path.name}"
        )
        assert f"blueprint_import/?blueprint_url={quote(raw, safe='')}" in readme, path.name
    assert not re.search(r"blueprint_url=https:(//|%2F%2F)github\.com", readme)


EVENT = "event.hegel_h150_now_playing"


def _install_blueprint(hass: HomeAssistant) -> None:
    target = Path(hass.config.path("blueprints/automation/hegel_connect"))
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy(DIR / "now_playing.yaml", target / "now_playing.yaml")


async def _now_playing_automation(hass: HomeAssistant, **inputs) -> list:
    """Install the now-playing blueprint in a test Home Assistant and return the logbook entries it writes."""
    logbook = async_mock_service(hass, "logbook", "log")  # the real logbook needs the recorder and the frontend
    await hass.async_add_executor_job(_install_blueprint, hass)
    config = {
        "automation": {
            "alias": "now playing",
            "use_blueprint": {
                "path": "hegel_connect/now_playing.yaml",
                "input": {"event_entity": EVENT, **inputs},
            },
        }
    }
    assert await async_setup_component(hass, "automation", config)
    await hass.async_block_till_done()
    return logbook


def _track(hass: HomeAssistant, when: str, title: str, **attributes) -> None:
    hass.states.async_set(
        EVENT,
        when,
        {
            "event_type": "track_changed",
            "title": title,
            "artist": "Artist",
            "audio_quality": "hi_res",
            "is_radio": False,
        }
        | attributes,
    )


async def test_now_playing_blueprint_logs_each_new_track_and_ignores_a_reload(hass: HomeAssistant) -> None:
    entries = await _now_playing_automation(hass)
    _track(hass, "2026-11-09T20:00:00.000+00:00", "One")
    await hass.async_block_till_done()
    assert [c.data["message"] for c in entries] == ["Artist - One (hi_res)"]
    # The integration reloads: unavailable, then the old time again. Neither is a new track.
    hass.states.async_set(EVENT, "unavailable")
    await hass.async_block_till_done()
    _track(hass, "2026-11-09T20:00:00.000+00:00", "One")
    await hass.async_block_till_done()
    assert len(entries) == 1
    _track(hass, "2026-11-09T20:05:00.000+00:00", "Two")
    await hass.async_block_till_done()
    assert [c.data["message"] for c in entries] == ["Artist - One (hi_res)", "Artist - Two (hi_res)"]


async def test_now_playing_blueprint_filters(hass: HomeAssistant) -> None:
    entries = await _now_playing_automation(hass, only_quality=["hi_res", "lossless"], skip_radio=True)
    _track(hass, "2026-11-09T20:00:00.000+00:00", "Hi-res track")
    _track(hass, "2026-11-09T20:01:00.000+00:00", "Lossy track", audio_quality="lossy")
    _track(hass, "2026-11-09T20:02:00.000+00:00", "Radio song", is_radio=True)
    _track(hass, "2026-11-09T20:03:00.000+00:00", "Lossless track", audio_quality="lossless")
    await hass.async_block_till_done()
    assert [c.data["message"] for c in entries] == [
        "Artist - Hi-res track (hi_res)",
        "Artist - Lossless track (lossless)",
    ]


async def test_now_playing_blueprint_runs_the_action_of_the_user_and_sends_nothing_otherwise(
    hass: HomeAssistant,
) -> None:
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    await _now_playing_automation(
        hass,
        logbook=False,
        notify_action=[
            {"action": "notify.mobile_app_phone", "data": {"message": "{{ title }} by {{ artist }}"}},
        ],
    )
    _track(hass, "2026-11-09T20:00:00.000+00:00", "One")
    await hass.async_block_till_done()
    assert [c.data["message"] for c in calls] == ["One by Artist"]


# ------------------------------------------------------------------ behaviour of the 0.8 blueprints

AMP = "media_player.hegel_h150"
TV = "media_player.tv"


def _install(hass: HomeAssistant, domain: str, name: str) -> None:
    target = Path(hass.config.path(f"blueprints/{domain}/hegel_connect"))
    target.mkdir(parents=True, exist_ok=True)
    source = DIR if domain == "automation" else SCRIPT_DIR
    shutil.copy(source / name, target / name)


def _amp(hass: HomeAssistant, state: str, source: str = "Optical 1", **attributes) -> None:
    hass.states.async_set(
        AMP,
        state,
        {"source": source, "input_names": {"TV": "Optical 1", "Network": "Network"}, "volume_level": 0.3} | attributes,
    )


async def _follow_the_tv(hass: HomeAssistant, **inputs) -> dict[str, list]:
    names = ("turn_off", "select_source", "volume_set")
    calls = {name: async_mock_service(hass, "media_player", name) for name in names}
    calls["turn_on"] = []

    async def turn_on(call) -> None:
        calls["turn_on"].append(call)
        _amp(hass, "on", hass.states.get(AMP).attributes["source"])

    hass.services.async_register("media_player", "turn_on", turn_on)
    await hass.async_add_executor_job(_install, hass, "automation", "follow_the_tv.yaml")
    config = {
        "automation": {
            "alias": "follow the tv",
            "use_blueprint": {
                "path": "hegel_connect/follow_the_tv.yaml",
                "input": {"tv": TV, "amplifier": AMP, "source": "Optical 1", "off_delay": 0, **inputs},
            },
        }
    }
    assert await async_setup_component(hass, "automation", config)
    await hass.async_block_till_done()
    return calls


async def test_follow_the_tv_switches_on_to_the_tv_input(hass: HomeAssistant) -> None:
    _amp(hass, "off", "Network")
    hass.states.async_set(TV, "off")
    calls = await _follow_the_tv(hass, volume=25)
    hass.states.async_set(TV, "on")
    await hass.async_block_till_done()
    assert len(calls["turn_on"]) == 1
    assert [c.data["source"] for c in calls["select_source"]] == ["Optical 1"]
    assert [c.data["volume_level"] for c in calls["volume_set"]] == [0.25]


async def test_follow_the_tv_standby_only_on_the_tv_input(hass: HomeAssistant) -> None:
    """Shown name "TV" is the amplifier's "Optical 1" (renamed in the options): still the TV input."""
    _amp(hass, "on", "TV")
    hass.states.async_set(TV, "on")
    calls = await _follow_the_tv(hass)
    hass.states.async_set(TV, "off")
    await hass.async_block_till_done()
    assert len(calls["turn_off"]) == 1
    # Music started in the meantime: the TV going off leaves it playing.
    _amp(hass, "playing", "Network")
    hass.states.async_set(TV, "on")
    await hass.async_block_till_done()
    _amp(hass, "playing", "Network")
    hass.states.async_set(TV, "off")
    await hass.async_block_till_done()
    assert len(calls["turn_off"]) == 1


async def test_follow_the_tv_ignores_a_tv_that_comes_back_after_a_restart(hass: HomeAssistant) -> None:
    """unavailable/unknown -> on (Home Assistant or the TV integration starting) is no "TV switched on"."""
    _amp(hass, "off", "Network")
    hass.states.async_set(TV, "unavailable")
    calls = await _follow_the_tv(hass)
    hass.states.async_set(TV, "on")
    await hass.async_block_till_done()
    assert calls["turn_on"] == []


async def _sleep_timer(hass: HomeAssistant, **inputs) -> dict[str, list]:
    calls: dict[str, list] = {}

    async def volume_set(call) -> None:
        calls["volume_set"].append(call)
        _amp(hass, hass.states.get(AMP).state, "Network", volume_level=call.data["volume_level"])

    async def turn_off(call) -> None:
        calls["turn_off"].append(call)
        _amp(hass, "off", "Network", volume_level=hass.states.get(AMP).attributes["volume_level"])

    calls["volume_set"], calls["turn_off"] = [], []
    hass.services.async_register("media_player", "volume_set", volume_set)
    hass.services.async_register("media_player", "turn_off", turn_off)
    await hass.async_add_executor_job(_install, hass, "script", "sleep_timer.yaml")
    config = {
        "script": {
            "sleep": {
                "use_blueprint": {
                    "path": "hegel_connect/sleep_timer.yaml",
                    "input": {"amplifier": AMP, **inputs},
                }
            }
        }
    }
    assert await async_setup_component(hass, "script", config)
    await hass.async_block_till_done()
    return calls


async def _start_sleep_timer(hass: HomeAssistant) -> None:
    """Start the script without waiting for it (it runs for a minute of the frozen clock)."""
    await hass.services.async_call(
        "script", "turn_on", {"entity_id": "script.sleep", "variables": {"minutes": 1}}, blocking=True
    )


async def _tick(hass: HomeAssistant, freezer, seconds: int) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await _settle()


async def _settle() -> None:
    """Let the script run its next steps; async_block_till_done would also wait for its next delay."""
    for _ in range(50):
        await asyncio.sleep(0)


async def test_sleep_timer_fades_goes_to_standby_and_puts_the_volume_back(hass: HomeAssistant, freezer) -> None:
    _amp(hass, "playing", "Network")
    calls = await _sleep_timer(hass, steps=2)
    await _start_sleep_timer(hass)
    await _settle()
    await _tick(hass, freezer, 30)
    assert [c.data["volume_level"] for c in calls["volume_set"]] == [0.2]
    await _tick(hass, freezer, 30)
    assert len(calls["turn_off"]) == 1
    assert [c.data["volume_level"] for c in calls["volume_set"]] == [0.2, 0.3]  # back to the start


async def test_sleep_timer_stops_when_someone_sets_the_volume(hass: HomeAssistant, freezer) -> None:
    _amp(hass, "playing", "Network")
    calls = await _sleep_timer(hass, steps=2)
    await _start_sleep_timer(hass)
    await _settle()
    await _tick(hass, freezer, 30)
    _amp(hass, "playing", "Network", volume_level=0.5)  # turned up by hand
    await _tick(hass, freezer, 30)
    assert calls["turn_off"] == []
    assert [c.data["volume_level"] for c in calls["volume_set"]] == [0.2]


async def test_sleep_timer_on_fixed_volume_only_waits(hass: HomeAssistant, freezer) -> None:
    _amp(hass, "playing", "Optical 1", fixed_volume=True)
    calls = await _sleep_timer(hass, steps=2)
    await _start_sleep_timer(hass)
    await _settle()
    await _tick(hass, freezer, 30)
    await _tick(hass, freezer, 30)
    assert len(calls["turn_off"]) == 1
    assert calls["volume_set"] == []


async def test_sleep_timer_stops_at_one_step_by_hand(hass: HomeAssistant, freezer) -> None:
    """Seen on an H150: 10 -> 11 at the knob went unnoticed with a margin of two steps."""
    _amp(hass, "playing", "Network")
    calls = await _sleep_timer(hass, steps=2)
    await _start_sleep_timer(hass)
    await _settle()
    await _tick(hass, freezer, 30)
    _amp(hass, "playing", "Network", volume_level=0.21)  # one step up from the 0.2 the script set
    await _tick(hass, freezer, 30)
    assert calls["turn_off"] == []


CAST = "media_player.hegel_h150_cast"


async def test_announcement_starts_what_played_again_and_passes_the_language(hass: HomeAssistant, freezer) -> None:
    """Seen on an H150: after the message the amplifier stayed on Cast's receiver, buffering."""
    _amp(hass, "playing", "Network", service="Airable")
    hass.states.async_set(CAST, "idle")
    scene_calls = {name: async_mock_service(hass, "scene", name) for name in ("create", "turn_on")}
    play = async_mock_service(hass, "media_player", "media_play")
    spoken: list = []

    async def speak(call) -> None:
        spoken.append(call)
        hass.states.async_set(CAST, "playing")
        _amp(hass, "buffering", "Network", service="Casting Default Media Receiver")

    hass.services.async_register("tts", "speak", speak)
    await hass.async_add_executor_job(_install, hass, "script", "announcement.yaml")
    inputs = {"amplifier": AMP, "cast_player": CAST, "tts_engine": "tts.speech", "language": "nl"}
    config = {"script": {"say": {"use_blueprint": {"path": "hegel_connect/announcement.yaml", "input": inputs}}}}
    assert await async_setup_component(hass, "script", config)
    await hass.async_block_till_done()
    await hass.services.async_call(
        "script", "turn_on", {"entity_id": "script.say", "variables": {"message": "Eten!"}}, blocking=True
    )
    await _settle()
    assert [(c.data["message"], c.data["language"]) for c in spoken] == [("Eten!", "nl")]
    hass.states.async_set(CAST, "idle")  # the message has played
    await _settle()
    await _tick(hass, freezer, 1)
    assert len(scene_calls["turn_on"]) == 1
    assert play == []
    await _tick(hass, freezer, 5)  # still on Cast's receiver
    assert len(play) == 1


# ------------------------------------------------------------------ save what is playing

TODO = "todo.heard_on_the_radio"


async def _save_track(hass: HomeAssistant, state: str, **attributes) -> list:
    added = async_mock_service(hass, "todo", "add_item")
    hass.states.async_set(AMP, state, attributes)
    await hass.async_add_executor_job(_install, hass, "script", "save_track.yaml")
    inputs = {"amplifier": AMP, "todo_list": TODO}
    config = {"script": {"save": {"use_blueprint": {"path": "hegel_connect/save_track.yaml", "input": inputs}}}}
    assert await async_setup_component(hass, "script", config)
    await hass.async_block_till_done()
    await hass.services.async_call("script", "save", blocking=True)
    await hass.async_block_till_done()
    return added


async def test_save_track_saves_a_radio_song_split(hass: HomeAssistant) -> None:
    added = await _save_track(
        hass,
        "playing",
        media_title="Pamela",
        media_artist="Toto",
        media_channel="Radio 10",
        service="Airable",
        audio_format="MP3 · 48kHz",
    )
    assert [(c.data["item"], c.data["description"]) for c in added] == [("Toto - Pamela", "Radio 10 · MP3 · 48kHz")]
    assert added[0].data["entity_id"] == [TODO]


async def test_save_track_keeps_the_spotify_link(hass: HomeAssistant) -> None:
    added = await _save_track(
        hass,
        "paused",
        media_title="Marido Dansa",
        media_artist="Franky Rizardo",
        service="Spotify",
        media_content_id="spotify:track:1wceODcNiRPq4kwo9vh3oE",
    )
    assert [(c.data["item"], c.data["description"]) for c in added] == [
        ("Franky Rizardo - Marido Dansa", "Spotify · spotify:track:1wceODcNiRPq4kwo9vh3oE")
    ]


@pytest.mark.parametrize(
    ("state", "attributes"),
    [
        ("off", {"media_title": "Pamela", "media_artist": "Toto"}),
        ("playing", {"media_title": "Radio 10", "media_channel": "Radio 10"}),  # only the station
        ("playing", {}),
    ],
)
async def test_save_track_saves_nothing_without_a_track(hass: HomeAssistant, state: str, attributes: dict) -> None:
    assert await _save_track(hass, state, **attributes) == []


# ------------------------------------------------------------------ the 0.9 blueprints


async def _blueprint(hass: HomeAssistant, name: str, **inputs) -> dict[str, list]:
    """Set up an automation from one of the blueprints with the amplifier's actions recorded.

    Switching on puts the amplifier "on" at once, so the blueprints do not wait.
    """
    names = ("turn_off", "select_source", "volume_set", "media_play_pause", "media_next_track")
    calls = {name: async_mock_service(hass, "media_player", name) for name in names}
    calls["switch_off"] = async_mock_service(hass, "switch", "turn_off")
    calls["select_option"] = async_mock_service(hass, "select", "select_option")
    calls["turn_on"] = []

    async def turn_on(call) -> None:
        calls["turn_on"].append(call)
        _amp(hass, "on", hass.states.get(AMP).attributes.get("source", "Network"))

    hass.services.async_register("media_player", "turn_on", turn_on)
    await hass.async_add_executor_job(_install, hass, "automation", f"{name}.yaml")
    config = {
        "automation": {
            "alias": name,
            "use_blueprint": {"path": f"hegel_connect/{name}.yaml", "input": {"amplifier": AMP, **inputs}},
        }
    }
    assert await async_setup_component(hass, "automation", config)
    await hass.async_block_till_done()
    return calls


async def _later(hass: HomeAssistant, freezer, **delta: float) -> None:
    await hass.async_block_till_done()  # a state set just before starts its wait now, before the clock moves
    freezer.tick(timedelta(**delta))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


ALWAYS = {"off_from": "00:00:00", "off_until": "23:59:59"}
PLUG = "switch.audio_plug"


@pytest.mark.parametrize("expected_lingering_timers", [True])  # the daily time trigger of the window
async def test_plug_off_after_a_long_standby(hass: HomeAssistant, freezer) -> None:
    _amp(hass, "on", "Network")
    hass.states.async_set(PLUG, "on")
    calls = await _blueprint(hass, "plug_off_after_standby", plug=PLUG, off_after=60, **ALWAYS)
    _amp(hass, "off", "Network")
    await _later(hass, freezer, minutes=59)
    assert calls["switch_off"] == []
    await _later(hass, freezer, minutes=2)
    assert [c.data["entity_id"] for c in calls["switch_off"]] == [[PLUG]]


@pytest.mark.parametrize("expected_lingering_timers", [True])  # the daily time trigger of the window
async def test_plug_off_waits_again_after_a_restart(hass: HomeAssistant, freezer) -> None:
    """A firmware update restarts the amplifier: unavailable in between, so the hour starts again."""
    _amp(hass, "off", "Network")
    hass.states.async_set(PLUG, "on")
    calls = await _blueprint(hass, "plug_off_after_standby", plug=PLUG, off_after=60, **ALWAYS)
    await _later(hass, freezer, minutes=30)
    hass.states.async_set(AMP, "unavailable")
    await _later(hass, freezer, minutes=5)
    _amp(hass, "off", "Network")
    await _later(hass, freezer, minutes=40)
    assert calls["switch_off"] == []  # 75 minutes since standby, but only 40 since the restart
    await _later(hass, freezer, minutes=21)
    assert len(calls["switch_off"]) == 1


@pytest.mark.parametrize("expected_lingering_timers", [True])  # the daily time trigger of the window
async def test_plug_off_only_in_its_hours(hass: HomeAssistant, freezer) -> None:
    now = dt_util.now()
    hours = {
        "off_from": (now + timedelta(hours=1)).strftime("%H:%M:00"),
        "off_until": (now + timedelta(hours=3)).strftime("%H:%M:00"),
    }
    _amp(hass, "on", "Network")
    hass.states.async_set(PLUG, "on")
    calls = await _blueprint(hass, "plug_off_after_standby", plug=PLUG, off_after=30, **hours)
    _amp(hass, "off", "Network")
    await _later(hass, freezer, minutes=31)
    assert calls["switch_off"] == []
    await _later(hass, freezer, minutes=30)  # the window opens: still in standby, so now
    assert len(calls["switch_off"]) == 1


KNOB = "sensor.knob_action"


async def _turn(hass: HomeAssistant, action: str, entity: str = KNOB) -> None:
    if entity.startswith("event."):
        hass.states.async_set(entity, dt_util.utcnow().isoformat(), {"event_type": action})
    else:
        hass.states.async_set(entity, action)
        await hass.async_block_till_done()
        hass.states.async_set(entity, "")  # Zigbee2MQTT empties the action sensor after each action
    await hass.async_block_till_done()


async def test_the_knob_sets_the_volume_in_steps(hass: HomeAssistant) -> None:
    _amp(hass, "playing", "Network")
    calls = await _blueprint(hass, "rotary_knob", knob=KNOB, step=2)
    await _turn(hass, "rotate_right")
    assert [c.data["volume_level"] for c in calls["volume_set"]] == [0.32]
    await _turn(hass, "volume_down")  # the second default name
    assert [c.data["volume_level"] for c in calls["volume_set"]] == [0.32, 0.28]


async def test_the_knob_leaves_a_fixed_volume_and_a_switched_off_amplifier_alone(hass: HomeAssistant) -> None:
    _amp(hass, "on", "Optical 1", fixed_volume=True)
    calls = await _blueprint(hass, "rotary_knob", knob=KNOB)
    await _turn(hass, "rotate_right")
    _amp(hass, "off", "Network")
    await _turn(hass, "rotate_right")
    await _turn(hass, "single")
    assert calls["volume_set"] == []
    assert calls["media_play_pause"] == []


async def test_the_buttons_of_an_event_entity(hass: HomeAssistant) -> None:
    _amp(hass, "playing", "Network")
    calls = await _blueprint(hass, "rotary_knob", knob="event.remote", click="short_release", double_click="double")
    await _turn(hass, "short_release", "event.remote")
    await _turn(hass, "double", "event.remote")
    await _turn(hass, "something_else", "event.remote")
    assert len(calls["media_play_pause"]) == 1
    assert len(calls["media_next_track"]) == 1
    assert calls["volume_set"] == calls["turn_off"] == []


@pytest.mark.parametrize("knob", [KNOB, "event.remote"])
async def test_the_knob_does_not_repeat_its_last_action_after_a_restart(hass: HomeAssistant, knob: str) -> None:
    """A restart or reload brings the entity back with its last action: that must not switch the amplifier."""
    _amp(hass, "playing", "Network")
    hass.states.async_set(knob, "unavailable")
    calls = await _blueprint(hass, "rotary_knob", knob=knob)
    if knob.startswith("event."):
        hass.states.async_set(knob, dt_util.utcnow().isoformat(), {"event_type": "hold"})
    else:
        hass.states.async_set(knob, "hold")
    await hass.async_block_till_done()
    assert calls["turn_off"] == calls["turn_on"] == []
    if not knob.startswith("event."):
        hass.states.async_set(knob, "")  # Zigbee2MQTT empties the action sensor
        await hass.async_block_till_done()
    await _turn(hass, "hold", knob)  # a real press afterwards still works
    assert len(calls["turn_off"]) == 1


async def test_a_long_press_switches_on_or_to_standby(hass: HomeAssistant) -> None:
    _amp(hass, "off", "Network")
    calls = await _blueprint(hass, "rotary_knob", knob=KNOB)
    await _turn(hass, "hold")
    assert len(calls["turn_on"]) == 1
    await _turn(hass, "hold")  # now on
    assert len(calls["turn_off"]) == 1


async def test_a_long_press_goes_to_an_input(hass: HomeAssistant) -> None:
    _amp(hass, "off", "Network")
    calls = await _blueprint(hass, "rotary_knob", knob=KNOB, long_press_does="input", source=" Analog 1 ")
    await _turn(hass, "hold")
    assert len(calls["turn_on"]) == 1
    assert [c.data["source"] for c in calls["select_source"]] == ["Analog 1"]


async def test_an_emptied_action_name_is_not_used(hass: HomeAssistant) -> None:
    _amp(hass, "playing", "Network")
    calls = await _blueprint(hass, "rotary_knob", knob=KNOB, click="", double_click=" ")
    await _turn(hass, "single")
    await _turn(hass, "double")
    assert calls["media_play_pause"] == calls["media_next_track"] == []


POWER = "sensor.turntable_power"


async def test_the_player_switches_the_amplifier_on_to_its_input(hass: HomeAssistant, freezer) -> None:
    _amp(hass, "off", "Network")
    hass.states.async_set(POWER, "0.4")
    calls = await _blueprint(hass, "player_on_power", power_sensor=POWER, source="Analog 1", volume=25)
    hass.states.async_set(POWER, "12.5")
    await _later(hass, freezer, seconds=1)
    assert calls["turn_on"] == []  # not on a short peak
    await _later(hass, freezer, seconds=3)
    assert len(calls["turn_on"]) == 1
    assert [c.data["source"] for c in calls["select_source"]] == ["Analog 1"]
    assert [c.data["volume_level"] for c in calls["volume_set"]] == [0.25]


async def test_the_player_off_puts_the_amplifier_in_standby_only_on_its_input(hass: HomeAssistant, freezer) -> None:
    _amp(hass, "on", "Analog 1")
    hass.states.async_set(POWER, "12")
    calls = await _blueprint(hass, "player_on_power", power_sensor=POWER, source="analog 1", standby_after=10)
    hass.states.async_set(POWER, "0.3")
    await _later(hass, freezer, minutes=11)
    assert len(calls["turn_off"]) == 1
    # Something else started on the network input: the player going off leaves it playing.
    _amp(hass, "playing", "Network")
    hass.states.async_set(POWER, "12")
    await _later(hass, freezer, seconds=5)
    _amp(hass, "playing", "Network")
    hass.states.async_set(POWER, "0.3")
    await _later(hass, freezer, minutes=11)
    assert len(calls["turn_off"]) == 1


async def test_standby_when_idle_still_does_what_it_did(hass: HomeAssistant, freezer) -> None:
    hass.states.async_set("zone.home", "1")
    _amp(hass, "playing", "Network")
    calls = await _blueprint(hass, "standby_when_idle", idle_minutes=30, when_away=True)
    _amp(hass, "idle", "Network")
    await _later(hass, freezer, minutes=31)
    assert len(calls["turn_off"]) == 1
    _amp(hass, "on", "Optical 1")
    hass.states.async_set("zone.home", "0")
    await _later(hass, freezer, minutes=6)
    assert len(calls["turn_off"]) == 2
    hass.states.async_set("zone.home", "1")  # no radio chosen: coming home does nothing
    await hass.async_block_till_done()
    assert calls["turn_on"] == []


WELCOME = {
    "welcome_station": "Radio 10",
    "favorite_select": "select.hegel_h150_radio_favorite",
    "welcome_from": "00:00:00",
    "welcome_until": "23:59:59",
    "welcome_volume": 18,
}


async def test_coming_home_starts_the_radio(hass: HomeAssistant) -> None:
    hass.states.async_set("zone.home", "0")
    _amp(hass, "off", "Optical 1")
    calls = await _blueprint(hass, "standby_when_idle", **WELCOME)
    hass.states.async_set("zone.home", "1")
    await hass.async_block_till_done()
    assert len(calls["turn_on"]) == 1
    assert [c.data["source"] for c in calls["select_source"]] == ["Network"]
    assert [c.data["volume_level"] for c in calls["volume_set"]] == [0.18]
    assert [(c.data["entity_id"], c.data["option"]) for c in calls["select_option"]] == [
        (["select.hegel_h150_radio_favorite"], "Radio 10")
    ]
    hass.states.async_set("zone.home", "2")  # a second person: nothing more
    await hass.async_block_till_done()
    assert len(calls["turn_on"]) == 1


@pytest.mark.parametrize("state", ["on", "playing", "unavailable"])
async def test_coming_home_leaves_an_amplifier_that_is_not_in_standby(hass: HomeAssistant, state: str) -> None:
    hass.states.async_set("zone.home", "0")
    _amp(hass, state, "Optical 1")
    calls = await _blueprint(hass, "standby_when_idle", **WELCOME)
    hass.states.async_set("zone.home", "1")
    await hass.async_block_till_done()
    assert calls["turn_on"] == calls["select_option"] == []


async def test_coming_home_after_a_restart_does_nothing(hass: HomeAssistant) -> None:
    """zone.home that comes back after a restart (from unknown) is nobody coming home."""
    hass.states.async_set("zone.home", "unknown")
    _amp(hass, "off", "Optical 1")
    calls = await _blueprint(hass, "standby_when_idle", **WELCOME)
    hass.states.async_set("zone.home", "1")
    await hass.async_block_till_done()
    assert calls["turn_on"] == calls["select_option"] == []


async def test_coming_home_outside_the_hours_does_nothing(hass: HomeAssistant) -> None:
    now = dt_util.now()
    hours = {
        "welcome_from": (now + timedelta(hours=3)).strftime("%H:00:00"),
        "welcome_until": (now + timedelta(hours=4)).strftime("%H:00:00"),
    }
    hass.states.async_set("zone.home", "0")
    _amp(hass, "off", "Network")
    calls = await _blueprint(hass, "standby_when_idle", **{**WELCOME, **hours})
    hass.states.async_set("zone.home", "1")
    await hass.async_block_till_done()
    assert calls["turn_on"] == []


async def test_standby_when_idle_with_only_the_amplifier_is_valid(hass: HomeAssistant) -> None:
    """Existing automations fill in none of the new inputs: their defaults must validate."""
    path = DIR / "standby_when_idle.yaml"
    config = BlueprintInputs(
        _load(path), {"use_blueprint": {"path": path.name, "input": {"amplifier": AMP}}}
    ).async_substitute()
    validated = await async_validate_config_item(hass, "test", {"id": "test", "alias": "test", **config})
    assert validated is not None
    assert validated.validation_status == "ok", validated.validation_error


# ------------------------------------------------------------------ lower maximum volume at night (0.9)


async def _night(hass: HomeAssistant, **inputs) -> None:
    await hass.async_add_executor_job(_install, hass, "automation", "night_volume_limit.yaml")
    night = {"night_from": "00:00:00", "night_until": "23:59:59", "night_max": 30}  # always night
    config = {
        "automation": {
            "alias": "night",
            "use_blueprint": {"path": "hegel_connect/night_volume_limit.yaml", "input": night | inputs},
        }
    }
    assert await async_setup_component(hass, "automation", config)
    await hass.async_block_till_done()
    await hass.services.async_call(
        "automation", "trigger", {"entity_id": "automation.night", "skip_condition": False}, blocking=True
    )
    await hass.async_block_till_done()


@pytest.mark.parametrize("expected_lingering_timers", [True])  # the daily time triggers
async def test_the_night_limit_finds_the_maximum_volume_itself(hass: HomeAssistant, fake_hegel, config_entry) -> None:
    """Only the amplifier is picked: the blueprint sets the Maximum volume, not an enabled Start volume."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, config_entry.entry_id)
    maximum = next(e.entity_id for e in entries if e.translation_key == "max_volume")
    start = next(e.entity_id for e in entries if e.translation_key == "start_volume")
    registry.async_update_entity(start, disabled_by=None)
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    start_before = hass.states.get(start).state
    # The difference the blueprint relies on: the maximum is a slider, the start volumes are boxes.
    assert hass.states.get(maximum).attributes["mode"] == "slider"
    assert hass.states.get(start).attributes["mode"] == "box"

    await _night(hass, amplifier=AMP)
    assert float(hass.states.get(maximum).state) == 30
    assert hass.states.get(start).state == start_before


@pytest.mark.parametrize("expected_lingering_timers", [True])  # the daily time triggers
async def test_the_night_limit_still_uses_a_picked_number(hass: HomeAssistant) -> None:
    calls = async_mock_service(hass, "number", "set_value")
    await _night(hass, max_volume="number.hegel_h150_maximum_volume")
    assert [(c.data["entity_id"], c.data["value"]) for c in calls] == [(["number.hegel_h150_maximum_volume"], 30)]


@pytest.mark.parametrize("expected_lingering_timers", [True])  # the daily time triggers
async def test_the_night_limit_without_an_amplifier_or_number_does_nothing(hass: HomeAssistant) -> None:
    calls = async_mock_service(hass, "number", "set_value")
    await _night(hass)
    assert calls == []


# ------------------------------------------------------------------ listening log (0.9)


async def _listening_log(hass: HomeAssistant, **inputs) -> list:
    logbook = async_mock_service(hass, "logbook", "log")
    await hass.async_add_executor_job(_install, hass, "automation", "listening_log.yaml")
    config = {
        "automation": {
            "alias": "listening log",
            "use_blueprint": {
                "path": "hegel_connect/listening_log.yaml",
                "input": {"event_entity": EVENT, "amplifier": AMP, **inputs},
            },
        }
    }
    assert await async_setup_component(hass, "automation", config)
    await hass.async_block_till_done()
    return logbook


async def _let_runs_go(hass: HomeAssistant) -> None:
    """Let the runs go as far as they can. Not async_block_till_done: the run of the track that plays
    waits for the next track, so it never finishes."""
    for _ in range(50):
        await asyncio.sleep(0)


async def _wait(hass: HomeAssistant, freezer, seconds: float) -> None:
    await _let_runs_go(hass)  # first let the runs handle what just happened, at the time it happened
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await _let_runs_go(hass)


def _song(hass: HomeAssistant, title: str, duration: int | None = 200, **attributes) -> None:
    """The now-playing event fires (its state is the time of the event)."""
    _amp(hass, "playing", "Network")
    _track(hass, dt_util.utcnow().isoformat(), title, duration=duration, **attributes)


def _messages(logbook: list) -> list[str]:
    return [c.data["message"] for c in logbook]


@pytest.mark.parametrize("expected_lingering_timers", [True])  # the run of the track that still plays
async def test_the_listening_log_leaves_pauses_out(hass: HomeAssistant, freezer) -> None:
    logbook = await _listening_log(hass)
    _song(hass, "One")
    await _let_runs_go(hass)
    await _wait(hass, freezer, 60)
    _amp(hass, "paused", "Network")
    await _wait(hass, freezer, 120)
    _amp(hass, "playing", "Network")
    await _wait(hass, freezer, 30)
    _song(hass, "Two")
    await _let_runs_go(hass)
    assert _messages(logbook) == ["Artist - One: 1:30 of 3:20 (next track)"]


@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_the_listening_log_marks_a_skip_and_caps_at_the_length(hass: HomeAssistant, freezer) -> None:
    calls = async_mock_service(hass, "notify", "phone")
    logbook = await _listening_log(
        hass,
        finished_action=[
            {
                "action": "notify.phone",
                "data": {"message": "{{ title }} {{ listened }} {{ paused }} {{ skipped }} {{ reason }}"},
            }
        ],
    )
    _song(hass, "Short")
    await _wait(hass, freezer, 10)
    _song(hass, "Long", duration=100)
    await _wait(hass, freezer, 300)  # played on past its length (a repeat, a wrong length)
    _song(hass, "Interlude", duration=40)
    await _wait(hass, freezer, 5)  # shorter than a minute: never a skip
    _song(hass, "Last")
    await _let_runs_go(hass)
    assert _messages(logbook) == [
        "Artist - Short: 0:10 of 3:20 (next track, skipped)",
        "Artist - Long: 1:40 of 1:40 (next track)",
        "Artist - Interlude: 0:05 of 0:40 (next track)",
    ]
    assert [c.data["message"] for c in calls] == [
        "Short 10 0 True next_track",
        "Long 100 0 False next_track",
        "Interlude 5 0 False next_track",
    ]


@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_the_listening_log_ends_a_track_on_a_long_pause_standby_or_another_input(
    hass: HomeAssistant, freezer
) -> None:
    logbook = await _listening_log(hass, pause_timeout=1)
    _song(hass, "Paused")
    await _wait(hass, freezer, 20)
    _amp(hass, "paused", "Network")
    await _wait(hass, freezer, 61)
    _song(hass, "Standby")
    await _wait(hass, freezer, 40)
    _amp(hass, "off", "Network")
    await _let_runs_go(hass)
    _song(hass, "Other input")
    await _wait(hass, freezer, 50)
    _amp(hass, "on", "Optical 1")
    await _let_runs_go(hass)
    assert _messages(logbook) == [
        "Artist - Paused: 0:20 of 3:20 (paused timeout, skipped)",
        "Artist - Standby: 0:40 of 3:20 (standby)",
        "Artist - Other input: 0:50 of 3:20 (source changed)",
    ]


@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_the_listening_log_rides_out_a_reload(hass: HomeAssistant, freezer) -> None:
    """A reload: the event entity comes back with its old time and the player is briefly unavailable."""
    logbook = await _listening_log(hass)
    _song(hass, "One")
    when = hass.states.get(EVENT).state
    await _wait(hass, freezer, 30)
    hass.states.async_set(EVENT, "unavailable")
    _amp(hass, "unavailable", "Network")
    await _wait(hass, freezer, 10)
    _track(hass, when, "One", duration=200)
    _amp(hass, "playing", "Network")
    await _wait(hass, freezer, 20)
    assert logbook == []  # no new track, nothing ended
    _song(hass, "Two")
    await _let_runs_go(hass)
    assert _messages(logbook) == ["Artist - One: 0:50 of 3:20 (next track)"]


@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_the_listening_log_on_the_radio(hass: HomeAssistant, freezer) -> None:
    logbook = await _listening_log(hass)
    _song(hass, "Song", duration=None, is_radio=True, station="Radio 10")
    await _wait(hass, freezer, 15)
    _song(hass, "Next song", duration=None, is_radio=True, station="Radio 10")
    await _wait(hass, freezer, 200)
    _song(hass, "Other station", duration=None, is_radio=True, station="Qmusic")
    await _let_runs_go(hass)
    assert _messages(logbook) == [
        "Artist - Song: 0:15 (next track)",  # radio is never skipped
        "Artist - Next song: 3:20 (station changed)",
    ]
