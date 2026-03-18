from __future__ import annotations

import re
import importlib
import os
import sys
import threading
from dataclasses import dataclass
from typing import Iterable

def _load_external_yandex_music_client():
    """
    Import `Client` from the third-party `yandex_music` package.

    This repo also contains `yamus_bot/yandex_music.py`, so when running
    `python bot.py` from inside `yamus_bot/`, the local file can shadow the
    external package name. This helper prevents that collision.
    """

    local_dir = os.path.abspath(os.path.dirname(__file__))
    local_file = os.path.abspath(__file__)

    # If something previously imported our local module as top-level `yandex_music`,
    # clear that entry so we can import the external package.
    mod = sys.modules.get("yandex_music")
    if mod is not None and getattr(mod, "__file__", None):
        if os.path.abspath(mod.__file__) == local_file:
            del sys.modules["yandex_music"]

    old_sys_path = sys.path.copy()
    try:
        new_sys_path: list[str] = []
        for p in old_sys_path:
            if p in ("", ".", None):
                # '' is current working directory; it can contain our local file.
                continue
            try:
                if os.path.abspath(p) == local_dir:
                    continue
            except Exception:
                pass
            new_sys_path.append(p)

        sys.path = new_sys_path

        pkg = importlib.import_module("yandex_music")
        return getattr(pkg, "Client")
    finally:
        sys.path = old_sys_path


Client = _load_external_yandex_music_client()

_PROXY_ENV_VARS = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "NO_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "no_proxy",
)

_YAMUSIC_ENV_LOCK = threading.Lock()


class YandexMusicError(Exception):
    pass


class TrackNotFoundError(YandexMusicError):
    pass


class YandexUnauthorizedError(YandexMusicError):
    pass


class YandexLegalRestrictionError(YandexMusicError):
    pass


@dataclass(frozen=True)
class TrackInfo:
    track_id: str
    title: str | None
    artists: list[str]
    duration_ms: int | None
    album: str | None
    year: int | None
    cover_url: str | None


@dataclass(frozen=True)
class ArtistInfo:
    artist_id: str
    name: str | None
    cover_url: str | None


@dataclass(frozen=True)
class ArtistTopTrackInfo:
    track_id: str
    title: str | None
    artists: list[str]
    duration_ms: int | None


YAMUSIC_TRACK_LINK_RE = re.compile(
    r"(?:https?://)?music\.yandex\.ru/(?:album/\d+/)?track/(?P<track_id>\d+)",
    re.IGNORECASE,
)

YAMUSIC_ARTIST_LINK_RE = re.compile(
    r"(?:https?://)?music\.yandex\.ru/artist/(?P<artist_id>\d+)",
    re.IGNORECASE,
)


def parse_track_id(text: str) -> str | None:
    """
    Extract trackId from supported Yandex Music URL formats.
    Supported:
      - https://music.yandex.ru/album/{albumId}/track/{trackId}
      - https://music.yandex.ru/track/{trackId}
    """

    if not text:
        return None
    match = YAMUSIC_TRACK_LINK_RE.search(text)
    if not match:
        return None
    return match.group("track_id")


def parse_artist_id(text: str) -> str | None:
    if not text:
        return None
    match = YAMUSIC_ARTIST_LINK_RE.search(text)
    if not match:
        return None
    return match.group("artist_id")


def create_client(token: str | None) -> Client:
    # yandex-music Client supports anonymous access without token.
    return Client(token=token) if token else Client()


def _first_or_none(items: Iterable) -> object | None:
    for it in items:
        return it
    return None


def get_track_info(client: Client, track_id: str) -> TrackInfo:
    """
    Fetch track metadata via yandex-music.
    Note: yandex-music methods are synchronous; call this via asyncio.to_thread in async handlers.
    """

    # Security/network requirement:
    # We want Telegram to be able to use a local proxy, but avoid routing
    # Yandex requests through process proxy env vars (so yandex access stays
    # "direct"). The `yandex-music` library uses `requests`, which respects
    # proxy env vars when `proxies` is not explicitly set.
    #
    # We temporarily remove proxy env vars only for the duration of the call.
    with _YAMUSIC_ENV_LOCK:
        saved_env: dict[str, str] = {}
        for k in _PROXY_ENV_VARS:
            if k in os.environ:
                saved_env[k] = os.environ[k]
                os.environ.pop(k, None)

        try:
            tracks = client.tracks(track_id)
        except Exception as e:
            # Avoid importing `yandex_music.exceptions` directly here:
            # when running from inside `yamus_bot/`, local file name can shadow
            # the third-party `yandex_music` package.
            if e.__class__.__name__ == "UnauthorizedError":
                raise YandexUnauthorizedError("Unauthorized") from e

            msg = str(e)
            if "Unavailable For Legal Reasons" in msg or "(451" in msg or "451" in msg:
                raise YandexLegalRestrictionError("Unavailable For Legal Reasons (451)") from e

            raise YandexMusicError(f"Yandex Music API request failed: {e}") from e
        finally:
            for k, v in saved_env.items():
                os.environ[k] = v

    if not tracks:
        raise TrackNotFoundError(f"Track not found for id={track_id}")

    track = tracks[0]
    if track is None or getattr(track, "error", None):
        raise TrackNotFoundError(f"Track not found for id={track_id}")

    title = getattr(track, "title", None)
    duration_ms = getattr(track, "duration_ms", None)
    cover_url: str | None = None
    try:
        if hasattr(track, "getCoverUrl"):
            cover_url = track.getCoverUrl(size="200x200")
    except Exception:
        cover_url = None

    artists: list[str] = []
    for artist in getattr(track, "artists", []) or []:
        name = getattr(artist, "name", None)
        if name:
            artists.append(str(name))

    album_name: str | None = None
    year: int | None = None

    first_album = _first_or_none(getattr(track, "albums", []) or [])
    if first_album is not None:
        album_name = getattr(first_album, "title", None)

        # Different fields sometimes appear depending on track type.
        raw_year = getattr(first_album, "year", None) or getattr(first_album, "original_release_year", None)
        if raw_year is not None:
            try:
                year = int(raw_year)
            except (TypeError, ValueError):
                year = None

    return TrackInfo(
        track_id=str(track_id),
        title=str(title) if title is not None else None,
        artists=artists,
        duration_ms=int(duration_ms) if duration_ms is not None else None,
        album=str(album_name) if album_name is not None else None,
        year=year,
        cover_url=cover_url,
    )


def _run_without_proxy_env(fn, *args, **kwargs):
    """
    yandex-music uses `requests` and respects HTTP(S)_PROXY env vars.
    We want yandex access "direct", so temporarily remove proxy env vars.
    """
    with _YAMUSIC_ENV_LOCK:
        saved_env: dict[str, str] = {}
        for k in _PROXY_ENV_VARS:
            if k in os.environ:
                saved_env[k] = os.environ[k]
                os.environ.pop(k, None)
        try:
            return fn(*args, **kwargs)
        finally:
            for k, v in saved_env.items():
                os.environ[k] = v


def get_artist_top_info(client: Client, artist_id: str, top_n: int = 5) -> tuple[ArtistInfo, list[ArtistTopTrackInfo]]:
    """
    Fetch artist thumbnail and top-N tracks.
    Note: yandex-music methods are synchronous; call this via asyncio.to_thread in async handlers.
    """

    def _call():
        brief = client.artistsBriefInfo(artist_id)
        tracks_page = client.artistsTracks(artist_id, page=0, page_size=top_n)
        return brief, tracks_page

    try:
        brief, tracks_page = _run_without_proxy_env(_call)
    except Exception as e:
        if e.__class__.__name__ == "UnauthorizedError":
            raise YandexUnauthorizedError("Unauthorized") from e
        msg = str(e)
        if "Unavailable For Legal Reasons" in msg or "(451" in msg or "451" in msg:
            raise YandexLegalRestrictionError("Unavailable For Legal Reasons (451)") from e
        raise YandexMusicError(f"Yandex Music API request failed: {e}") from e

    if not brief or not getattr(brief, "artist", None):
        raise TrackNotFoundError(f"Artist not found for id={artist_id}")

    artist_obj = brief.artist
    name = getattr(artist_obj, "name", None)

    cover_url: str | None = None
    cover = getattr(artist_obj, "cover", None)
    if cover is not None:
        try:
            cover_url = cover.get_url(size="400x400")
        except Exception:
            cover_url = getattr(cover, "uri", None)

    tracks_raw = getattr(tracks_page, "tracks", []) if tracks_page else []

    top_tracks: list[ArtistTopTrackInfo] = []
    for tr in tracks_raw[:top_n]:
        artists: list[str] = []
        for art in getattr(tr, "artists", []) or []:
            nm = getattr(art, "name", None)
            if nm:
                artists.append(str(nm))

        top_tracks.append(
            ArtistTopTrackInfo(
                track_id=str(getattr(tr, "id", "")),
                title=getattr(tr, "title", None),
                artists=artists,
                duration_ms=getattr(tr, "duration_ms", None),
            )
        )

    return (
        ArtistInfo(artist_id=str(artist_id), name=str(name) if name is not None else None, cover_url=cover_url),
        top_tracks,
    )


def _track_to_artist_top_track_info(tr) -> ArtistTopTrackInfo:
    artists: list[str] = []
    for art in getattr(tr, "artists", []) or []:
        nm = getattr(art, "name", None)
        if nm:
            artists.append(str(nm))

    return ArtistTopTrackInfo(
        track_id=str(getattr(tr, "id", "")),
        title=getattr(tr, "title", None),
        artists=artists,
        duration_ms=getattr(tr, "duration_ms", None),
    )


def get_track_similar_page(
    client: Client,
    track_id: str,
    page: int = 0,
    page_size: int = 5,
) -> tuple[list[ArtistTopTrackInfo], int]:
    """
    Get similar tracks list with paging.
    Returns (items, total_items).
    """

    def _call():
        return client.tracksSimilar(track_id)

    try:
        similar = _run_without_proxy_env(_call)
    except Exception as e:
        if e.__class__.__name__ == "UnauthorizedError":
            raise YandexUnauthorizedError("Unauthorized") from e
        msg = str(e)
        if "Unavailable For Legal Reasons" in msg or "(451" in msg or "451" in msg:
            raise YandexLegalRestrictionError("Unavailable For Legal Reasons (451)") from e
        raise YandexMusicError(f"Yandex Music API request failed: {e}") from e

    items_raw = getattr(similar, "similar_tracks", None) or []
    if items_raw:
        total = len(items_raw)
        start = page * page_size
        end = start + page_size
        items = [_track_to_artist_top_track_info(tr) for tr in items_raw[start:end]]
        return items, total

    # Fallback: for some tracks `similar_tracks` can be empty.
    # Use the first artist's top tracks (artistsTracks) to show something useful.
    track_obj = getattr(similar, "track", None)
    artist_candidates = getattr(track_obj, "artists", []) if track_obj else []
    artist_id = None
    if artist_candidates:
        artist_id = getattr(artist_candidates[0], "id", None)
    if not artist_id:
        return [], 0

    def _call_artist_tracks():
        return client.artistsTracks(artist_id, page=page, page_size=page_size)

    try:
        tracks_page = _run_without_proxy_env(_call_artist_tracks)
    except Exception as e:
        if e.__class__.__name__ == "UnauthorizedError":
            raise YandexUnauthorizedError("Unauthorized") from e
        msg = str(e)
        if "Unavailable For Legal Reasons" in msg or "(451" in msg or "451" in msg:
            raise YandexLegalRestrictionError("Unavailable For Legal Reasons (451)") from e
        raise YandexMusicError(f"Yandex Music API request failed: {e}") from e

    tracks_raw = getattr(tracks_page, "tracks", []) if tracks_page else []
    pager = getattr(tracks_page, "pager", None)
    total = int(getattr(pager, "total", len(tracks_raw))) if pager is not None else len(tracks_raw)

    items = [_track_to_artist_top_track_info(tr) for tr in tracks_raw[:page_size]]
    return items, total


def get_artist_similar_page(
    client: Client,
    artist_id: str,
    page: int = 0,
    page_size: int = 5,
) -> tuple[ArtistInfo, list[ArtistTopTrackInfo], int]:
    """
    Get artist "similar" tracks (artistsTracks) with paging.
    Returns (artist_info, items, total_items).
    """

    def _call():
        brief = client.artistsBriefInfo(artist_id)
        tracks_page = client.artistsTracks(artist_id, page=page, page_size=page_size)
        return brief, tracks_page

    try:
        brief, tracks_page = _run_without_proxy_env(_call)
    except Exception as e:
        if e.__class__.__name__ == "UnauthorizedError":
            raise YandexUnauthorizedError("Unauthorized") from e
        msg = str(e)
        if "Unavailable For Legal Reasons" in msg or "(451" in msg or "451" in msg:
            raise YandexLegalRestrictionError("Unavailable For Legal Reasons (451)") from e
        raise YandexMusicError(f"Yandex Music API request failed: {e}") from e

    if not brief or not getattr(brief, "artist", None):
        raise TrackNotFoundError(f"Artist not found for id={artist_id}")

    artist_obj = brief.artist
    name = getattr(artist_obj, "name", None)

    cover_url: str | None = None
    cover = getattr(artist_obj, "cover", None)
    if cover is not None:
        try:
            cover_url = cover.get_url(size="400x400")
        except Exception:
            cover_url = getattr(cover, "uri", None)

    tracks_raw = getattr(tracks_page, "tracks", []) if tracks_page else []
    pager = getattr(tracks_page, "pager", None)
    total = int(getattr(pager, "total", len(tracks_raw))) if pager is not None else len(tracks_raw)

    items = [_track_to_artist_top_track_info(tr) for tr in (tracks_raw or [])]
    return (
        ArtistInfo(artist_id=str(artist_id), name=str(name) if name is not None else None, cover_url=cover_url),
        items,
        total,
    )


def get_artist_popular_page(
    client: Client,
    artist_id: str,
    page: int = 0,
    page_size: int = 5,
) -> tuple[ArtistInfo, list[ArtistTopTrackInfo], int]:
    """
    Get artist "popular" tracks from artistsBriefInfo (popular_tracks) with paging by slicing.
    Returns (artist_info, items, total_items).
    """

    def _call():
        brief = client.artistsBriefInfo(artist_id)
        return brief

    try:
        brief = _run_without_proxy_env(_call)
    except Exception as e:
        if e.__class__.__name__ == "UnauthorizedError":
            raise YandexUnauthorizedError("Unauthorized") from e
        msg = str(e)
        if "Unavailable For Legal Reasons" in msg or "(451" in msg or "451" in msg:
            raise YandexLegalRestrictionError("Unavailable For Legal Reasons (451)") from e
        raise YandexMusicError(f"Yandex Music API request failed: {e}") from e

    if not brief or not getattr(brief, "artist", None):
        raise TrackNotFoundError(f"Artist not found for id={artist_id}")

    artist_obj = brief.artist
    name = getattr(artist_obj, "name", None)

    cover_url: str | None = None
    cover = getattr(artist_obj, "cover", None)
    if cover is not None:
        try:
            cover_url = cover.get_url(size="400x400")
        except Exception:
            cover_url = getattr(cover, "uri", None)

    popular_raw = getattr(brief, "popular_tracks", None) or []
    total = len(popular_raw)
    start = page * page_size
    end = start + page_size

    items = [_track_to_artist_top_track_info(tr) for tr in popular_raw[start:end]]
    return (
        ArtistInfo(artist_id=str(artist_id), name=str(name) if name is not None else None, cover_url=cover_url),
        items,
        total,
    )

