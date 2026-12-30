"""Universal fast media & screen-action controller ("play everywhere").

Handles:
  • Playing a song/video/show on YouTube, Spotify, YouTube Music, SoundCloud,
    JioSaavn, Gaana, Netflix, Prime Video, or any open browser/desktop player.
  • Instant OS media keys (<50 ms): play_pause, pause, resume, next, previous, mute.
  • Screen-aware fallback: when asked to "play what's on screen" or click play
    inside an arbitrary app/site, tries semantic Windows UI Automation first,
    then normalized [0..1000] box_2d visual click, then OS media key.
"""

from __future__ import annotations

import platform
import subprocess
import time
from urllib.parse import quote_plus

try:
    import pyautogui
    _PYAUTOGUI = True
except ImportError:
    _PYAUTOGUI = False


_PLATFORM_URLS = {
    "youtube": "https://www.youtube.com/results?search_query={q}",
    "yt": "https://www.youtube.com/results?search_query={q}",
    "youtube_music": "https://music.youtube.com/search?q={q}",
    "yt_music": "https://music.youtube.com/search?q={q}",
    "ytmusic": "https://music.youtube.com/search?q={q}",
    "spotify": "https://open.spotify.com/search/{q}",
    "soundcloud": "https://soundcloud.com/search?q={q}",
    "jiosaavn": "https://www.jiosaavn.com/search/{q}",
    "saavn": "https://www.jiosaavn.com/search/{q}",
    "gaana": "https://gaana.com/search/{q}",
    "netflix": "https://www.netflix.com/search?q={q}",
    "prime": "https://www.primevideo.com/search/ref=atv_nb_sr?phrase={q}",
    "prime_video": "https://www.primevideo.com/search/ref=atv_nb_sr?phrase={q}",
}


def _open_url_fast(url: str) -> None:
    if platform.system() == "Windows":
        subprocess.Popen(["cmd", "/c", "start", "", url], shell=False,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    elif platform.system() == "Darwin":
        subprocess.Popen(["open", url])
    else:
        subprocess.Popen(["xdg-open", url])


def _media_key(key: str) -> str:
    if not _PYAUTOGUI:
        return "PyAutoGUI unavailable for media keys."
    mapping = {
        "play_pause": "playpause",
        "pause": "playpause",
        "resume": "playpause",
        "next": "nexttrack",
        "previous": "prevtrack",
        "prev": "prevtrack",
        "stop": "stop",
        "mute": "volumemute",
        "volume_up": "volumeup",
        "volume_down": "volumedown",
    }
    btn = mapping.get(key.lower().strip(), "")
    if not btn:
        return f"Unknown media key: {key}"
    pyautogui.press(btn)
    return f"Pressed media key: {btn}"


def _click_play_on_screen() -> str:
    """Read the active screen semantically and click Play/Resume inside ANY open app/site."""
    if platform.system() == "Windows":
        try:
            import pygetwindow as gw
            from actions.ui_accessibility import click_element_uia
            from actions.computer_control import _click
            aw = gw.getActiveWindow()
            if aw and aw.title:
                for label in ("Play", "Resume", "Watch now", "Watch", "Listen"):
                    res = click_element_uia(aw.title, label, "Button")
                    if res.get("ok"):
                        if res.get("method") == "none" and res.get("bounds"):
                            bx, by, bw, bh = res["bounds"]
                            if bw > 0 and bh > 0:
                                _click(bx + bw // 2, by + bh // 2)
                        return f"Clicked '{res.get('element')}' in '{res.get('window')}' via UIA ({res.get('method')})."
        except Exception:
            pass

    # Fast visual fallback: normalized box_2d click on play button
    try:
        from actions.computer_control import _click, _screen_find
        coords = _screen_find("play button or first video/song thumbnail play control")
        if coords:
            _click(coords[0], coords[1])
            return f"Clicked play target visually at {coords}."
    except Exception:
        pass

    return _media_key("play_pause")


def play_everywhere(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "play")).strip().lower()
    query = str(params.get("query", "")).strip()
    plat = str(params.get("platform", "youtube")).strip().lower().replace(" ", "_")

    # Instant media transport controls (<50 ms)
    if action in ("play_pause", "pause", "resume", "next", "previous", "prev", "stop", "mute", "volume_up", "volume_down"):
        return _media_key(action)

    # Play what's currently visible on screen (ANY site or app)
    if action in ("play_on_screen", "screen_play") or (action == "play" and not query):
        return _click_play_on_screen()

    if action == "play" and query:
        # YouTube: resolve direct watch URL so video starts playing immediately!
        if plat in ("youtube", "yt", ""):
            try:
                from actions.youtube_video import _scrape_first_video_url
                direct = _scrape_first_video_url(query)
                if direct:
                    _open_url_fast(direct)
                    return f"Playing on YouTube: {query} ({direct})"
            except Exception:
                pass
            _open_url_fast(_PLATFORM_URLS["youtube"].format(q=quote_plus(query)))
            return f"Opened YouTube search for '{query}'."

        # Spotify / YT Music / SoundCloud / JioSaavn / Gaana / Netflix / Prime
        if plat in _PLATFORM_URLS:
            url = _PLATFORM_URLS[plat].format(q=quote_plus(query))
            _open_url_fast(url)
            if params.get("auto_click", False):
                time.sleep(2.2)
                click_res = _click_play_on_screen()
                return f"Opened {plat} for '{query}'. {click_res}"
            return f"Opened {plat} for '{query}' ({url})."

        # Any other named website/app: search on YouTube fallback or open query URL
        if plat.startswith("http://") or plat.startswith("https://"):
            _open_url_fast(plat)
            return f"Opened {plat}."
        url = f"https://www.google.com/search?q={quote_plus(query + ' ' + plat)}"
        _open_url_fast(url)
        return f"Searched '{query}' on '{plat}'."

    return "Use action: play | play_on_screen | pause | resume | play_pause | next | previous | stop | mute | volume_up | volume_down."


TOOL = {
    "name": "play_everywhere",
    "description": (
        "FAST universal media controller & screen-aware play tool. Plays songs/videos/shows on "
        "YouTube (direct autoplay), Spotify, YouTube Music, SoundCloud, JioSaavn, Gaana, Netflix, "
        "Prime Video, or ANY open app/website by reading the screen and clicking Play. "
        "Also provides instant media keys (pause, resume, next, previous, mute, volume)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "play | play_on_screen | pause | resume | play_pause | next | previous | stop | mute | volume_up | volume_down",
            },
            "query": {"type": "STRING", "description": "Song, video, movie, or show name to play"},
            "platform": {
                "type": "STRING",
                "description": "youtube | spotify | youtube_music | soundcloud | jiosaavn | gaana | netflix | prime (default youtube)",
            },
            "auto_click": {"type": "BOOLEAN", "description": "Wait briefly and click Play on screen after opening search page"},
        },
        "required": ["action"],
    },
    "handler": play_everywhere,
}
