from __future__ import annotations

from telegram.helpers import escape_markdown

from .yandex_music import ArtistInfo, ArtistTopTrackInfo, TrackInfo


def _escape_md(text: str) -> str:
    # telegram.helpers.escape_markdown(version=1) corresponds to Markdown (not MarkdownV2).
    return escape_markdown(text, version=1)


def format_duration(duration_ms: int | None) -> str:
    if not duration_ms or duration_ms <= 0:
        return "—"
    total_seconds = duration_ms // 1000
    minutes = total_seconds // 60
    seconds = total_seconds % 60
    return f"{minutes}:{seconds:02d}"


def format_track_info(info: TrackInfo) -> str:
    """
    Format the response for Telegram (Markdown).
    Dynamic values are escaped to avoid Markdown parse errors.
    """

    title = _escape_md(info.title or "—")
    artists = _escape_md(", ".join(info.artists) if info.artists else "—")
    album = _escape_md(info.album or "—")
    year = _escape_md(str(info.year) if info.year is not None else "—")
    duration = _escape_md(format_duration(info.duration_ms))

    return (
        f"🎵 *Название:* {title}\n"
        f"🎤 *Артист:* {artists}\n"
        f"⏱ *Длительность:* {duration}\n"
        f"💿 *Альбом:* {album}\n"
        f"📅 *Год выпуска:* {year}"
    )


def format_artist_top_tracks(
    artist: ArtistInfo,
    tracks: list[ArtistTopTrackInfo],
    top_n: int = 5,
    page: int = 0,
) -> str:
    """
    Format artist reply for Telegram (Markdown).
    Sends a list of top tracks with direct links.
    """

    artist_name = _escape_md(artist.name or "—")

    start_index = page * top_n + 1
    lines: list[str] = []
    for i, tr in enumerate(tracks[:top_n], start=start_index):
        title = _escape_md(tr.title or "—")
        url = f"https://music.yandex.ru/track/{tr.track_id}"
        duration = _escape_md(format_duration(tr.duration_ms))
        artists = _escape_md(", ".join(tr.artists) if tr.artists else "—")
        # Markdown v1 link syntax: [text](url)
        lines.append(f"{i}. [{title}]({url}) — {duration} ({artists})")

    lines_text = "\n".join(lines) if lines else "—"
    range_start = page * top_n + 1
    range_end = range_start + len(tracks[:top_n]) - 1
    range_text = f"{range_start}-{range_end}" if lines else "—"

    return f"🎤 *{artist_name}*\n\nТреки {range_text}:\n{lines_text}"


def format_tracks_list(
    header: str,
    tracks: list[ArtistTopTrackInfo],
    top_n: int = 5,
    page: int = 0,
) -> str:
    start_index = page * top_n + 1
    lines: list[str] = []
    for i, tr in enumerate(tracks[:top_n], start=start_index):
        title = _escape_md(tr.title or "—")
        url = f"https://music.yandex.ru/track/{tr.track_id}"
        duration = _escape_md(format_duration(tr.duration_ms))
        artists = _escape_md(", ".join(tr.artists) if tr.artists else "—")
        lines.append(f"{i}. [{title}]({url}) — {duration} ({artists})")

    lines_text = "\n".join(lines) if lines else "—"
    range_start = page * top_n + 1
    range_end = range_start + len(tracks[:top_n]) - 1
    range_text = f"{range_start}-{range_end}" if lines else "—"
    return f"{header}\n\nТреки {range_text}:\n{lines_text}"

