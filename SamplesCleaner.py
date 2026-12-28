"""Sample Sluffer: report-first audio sample review and reversible moves."""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

try:
    from colorama import just_fix_windows_console

    just_fix_windows_console()
except ImportError:
    pass

try:
    from mutagen import File as MutagenFile
    from mutagen import MutagenError
except ImportError:
    MutagenFile = None
    MutagenError = OSError


EXTENSIONS = {
    ".mp3",
    ".wav",
    ".flac",
    ".aiff",
    ".aif",
    ".m4a",
    ".aac",
    ".ogg",
    ".opus",
    ".wma",
}
KEYWORDS = {
    "sample",
    "samples",
    "sampler",
    "loop",
    "loops",
    "oneshot",
    "one shot",
    "kick",
    "snare",
    "clap",
    "hihat",
    "hi hat",
    "cymbal",
    "percussion",
    "shaker",
    "tambourine",
    "synth",
    "synthesizer",
    "stab",
    "pluck",
    "pad",
    "lead",
    "bass",
    "sub",
    "808",
    "chord",
    "arp",
    "riser",
    "sweep",
    "impact",
    "transition",
    "sfx",
    "fx",
    "effect",
    "sound effect",
    "drumkit",
    "drum kit",
    "sound kit",
    "construction kit",
    "vocal chop",
    "stem",
    "multitrack",
    "dj tool",
    "scratch",
    "midi",
}
PRODUCTION_KEYWORD_CATEGORIES = (
    {
        "sample",
        "samples",
        "sampler",
        "loop",
        "loops",
        "oneshot",
        "one shot",
        "stem",
        "multitrack",
    },
    {
        "kick",
        "snare",
        "clap",
        "hihat",
        "hi hat",
        "cymbal",
        "percussion",
        "shaker",
        "tambourine",
    },
    {
        "synth",
        "synthesizer",
        "stab",
        "pluck",
        "pad",
        "lead",
        "bass",
        "sub",
        "808",
        "chord",
        "arp",
        "brass",
        "horn",
        "vocal",
    },
    {
        "riser",
        "sweep",
        "impact",
        "transition",
        "sfx",
        "fx",
        "effect",
        "sound effect",
    },
    {
        "drumkit",
        "drum kit",
        "sound kit",
        "construction kit",
        "vocal chop",
    },
)
SONG_WORDS = {
    "remix",
    "radio edit",
    "extended mix",
    "original mix",
    "club mix",
    "album version",
    "single",
    "dj intro",
    "feat",
    "featuring",
    "official",
    "official audio",
    "full track",
    "full song",
    "live",
    "cover",
    "remastered",
    "remaster",
    "master",
    "lyric video",
    "instrumental",
    "dj mix",
    "album",
    "ep",
}
LONG_PRODUCTION_TERMS = {
    "sample",
    "samples",
    "sampler",
    "loop",
    "loops",
    "one shot",
    "oneshot",
    "stem",
    "stems",
    "sample pack",
    "sound library",
    "construction kit",
    "drum kit",
    "sound kit",
}
FOLDERS = {
    "samples",
    "sample packs",
    "loops",
    "stems",
    "production",
    "producer tools",
    "studio",
    "construction kits",
    "drum kits",
    "one shots",
    "fx",
    "sfx",
    "sound effects",
    "assets",
    "sound library",
}
CATEGORY_DJ = "HIGH-CONFIDENCE DJ MUSIC"
CATEGORY_UNCERTAIN = "UNCERTAIN - MANUAL REVIEW"
CATEGORY_PRODUCTION = "HIGH-CONFIDENCE PRODUCTION"
CATEGORIES = (CATEGORY_DJ, CATEGORY_UNCERTAIN, CATEGORY_PRODUCTION)
MENU_OPTION_COLORS = {
    "1": "36",
    "2": "35",
    "3": "32",
    "4": "33",
    "5": "34",
    "6": "37",
}
EXAMPLE_LIMIT = 75
FFPROBE = shutil.which("ffprobe")


@dataclass
class ScanRecord:
    path: Path
    duration: float | None
    artist: str
    album: str
    category: str
    score: int
    reasons: list[str]
    size: int
    error: str = ""
    modified_utc: str = ""
    genre: str = ""
    bpm: str = ""
    musical_key: str = ""
    audio_format: str = ""
    proposed_destination: str = ""
    action: str = "ANALYZED"
    title: str = ""
    comments: str = ""
    track_number: str = ""
    channels: int | None = None
    sample_rate: int | None = None


@dataclass
class FilePreparationSummary:
    files_checked: int = 0
    read_only_cleared: int = 0
    links_skipped: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ClassificationConfig:
    short_sample_seconds: float = 30
    short_track_investigation_seconds: float = 45
    minute_sample_seconds: float = 60
    short_duration_score: int = 40
    very_short_duration_bonus: int = 30
    short_track_duration_score: int = 25
    medium_duration_score: int = 10
    long_duration_score: int = -100
    keyword_score: int = 15
    instrument_score: int = 15
    folder_score: int = 25
    album_pack_score: int = 20
    contextual_score: int = 15
    production_evidence_override_score: int = 100
    high_confidence_threshold: int = 85
    possible_threshold: int = 65
    protected_score: int = 24


CLASSIFICATION_CONFIG = ClassificationConfig()


def color(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if sys.stdout.isatty() else text


def bar(done: int, total: int, label: str) -> None:
    if not sys.stdout.isatty():
        if done == 1 or done == total:
            ratio = done / total if total else 1
            print(f"{label}: {done}/{total} ({ratio:.0%})")
        return
    width = 28
    ratio = done / total if total else 1
    filled = int(width * ratio)
    print(
        color(
            f"\r{label} [{'#' * filled}{'-' * (width - filled)}] "
            f"{done}/{total} ({ratio:.0%})",
            "36",
        ),
        end="",
        flush=True,
    )
    if done >= total:
        print()


def filename_terms(name: str, terms: set[str]) -> list[str]:
    normalized = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    normalized = re.sub(r"[^a-z0-9]+", " ", normalized.casefold()).strip()
    matches: list[str] = []
    for term in terms:
        phrase = re.sub(r"[^a-z0-9]+", " ", term).strip()
        exact = rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])"
        concatenated = rf"{re.escape(phrase)}\d+(?![a-z0-9])"
        if phrase and (re.search(exact, normalized) or re.search(concatenated, normalized)):
            matches.append(term)
    return sorted(matches)


def metadata(
    path: Path,
) -> tuple[
    float | None,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    int | None,
    int | None,
    str,
]:
    duration: float | None = None
    artist = ""
    album = ""
    title = ""
    genre = ""
    bpm = ""
    musical_key = ""
    comments = ""
    track_number = ""
    audio_format = path.suffix.lstrip(".").upper()
    channels: int | None = None
    sample_rate: int | None = None
    errors: list[str] = []

    if FFPROBE:
        try:
            result = subprocess.run(
                [
                    FFPROBE,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration,format_name:format_tags=artist,album,"
                    "title,genre,bpm,tempo,key,initialkey,comment,track:"
                    "stream=channels,sample_rate:stream_tags=artist,album,"
                    "title,genre,bpm,tempo,key,initialkey,comment,track",
                    "-of",
                    "json",
                    str(path),
                ],
                capture_output=True,
                text=True,
                check=True,
                timeout=30,
            )
            probe = json.loads(result.stdout)
            raw_duration = probe.get("format", {}).get("duration")
            if raw_duration is not None:
                duration = float(raw_duration)
            audio_format = str(
                probe.get("format", {}).get("format_name", audio_format)
            ).upper()
            tags: dict[str, str] = {}
            format_tags = probe.get("format", {}).get("tags", {})
            tags.update(
                {key.casefold(): value for key, value in format_tags.items()}
            )
            for stream in probe.get("streams", []):
                if channels is None and stream.get("channels") is not None:
                    channels = int(stream["channels"])
                if sample_rate is None and stream.get("sample_rate") is not None:
                    sample_rate = int(stream["sample_rate"])
                stream_tags = stream.get("tags", {})
                tags.update(
                    {key.casefold(): value for key, value in stream_tags.items()}
                )
            artist = str(tags.get("artist", "") or "")
            album = str(tags.get("album", "") or "")
            title = str(tags.get("title", "") or "")
            genre = str(tags.get("genre", "") or "")
            bpm = str(tags.get("bpm", tags.get("tempo", "")) or "")
            musical_key = str(
                tags.get("initialkey", tags.get("key", "")) or ""
            )
            comments = str(tags.get("comment", "") or "")
            track_number = str(tags.get("track", "") or "")
        except (
            OSError,
            subprocess.SubprocessError,
            ValueError,
            json.JSONDecodeError,
        ) as exc:
            errors.append(f"ffprobe: {exc}")
    if MutagenFile is None:
        return (
            duration, artist, album, title, genre, bpm, musical_key,
            comments, track_number, audio_format, channels, sample_rate,
            "; ".join(errors),
        )

    try:
        audio = MutagenFile(path, easy=True)
        if audio is None:
            return (
                duration, artist, album, title, genre, bpm, musical_key,
                comments, track_number, audio_format, channels, sample_rate,
                "; ".join(errors),
            )
        tags = audio.tags or {}

        def tag(*keys: str) -> str:
            for key in keys:
                value = tags.get(key)
                if value:
                    return str(value[0] if isinstance(value, list) else value)
            return ""

        if duration is None:
            duration = float(audio.info.length)
        if channels is None:
            channels = getattr(audio.info, "channels", None)
        if sample_rate is None:
            sample_rate = getattr(audio.info, "sample_rate", None)
        return (
            duration,
            artist or tag("artist"),
            album or tag("album"),
            title or tag("title"),
            genre or tag("genre"),
            bpm or tag("bpm", "tempo"),
            musical_key or tag("initialkey", "key"),
            comments or tag("comment"),
            track_number or tag("tracknumber", "track"),
            audio_format,
            channels,
            sample_rate,
            "; ".join(errors),
        )
    except (MutagenError, OSError, AttributeError, TypeError, ValueError) as exc:
        errors.append(f"mutagen: {exc}")
        return (
            duration, artist, album, title, genre, bpm, musical_key,
            comments, track_number, audio_format, channels, sample_rate,
            "; ".join(errors),
        )


def classify(
    path: Path,
    root: Path,
    duration: float | None,
    artist: str,
    album: str,
    size: int,
    config: ClassificationConfig = CLASSIFICATION_CONFIG,
    contextual_evidence: bool = False,
    genre: str = "",
    title: str = "",
    comments: str = "",
) -> tuple[str, int, list[str]]:
    score = 0
    reasons: list[str] = []
    if duration is None:
        return (
            CATEGORY_UNCERTAIN,
            0,
            ["duration unavailable; manual review required; cannot approve for moving"],
        )

    name = path.stem
    normalized_name = re.sub(
        r"[_-]+",
        " ",
        re.sub(r"([a-z])([A-Z])", r"\1 \2", name),
    ).casefold()
    terms = filename_terms(name, KEYWORDS)
    keyword_categories = [
        filename_terms(name, category_terms)
        for category_terms in PRODUCTION_KEYWORD_CATEGORIES
    ]
    matched_keyword_categories = [
        index
        for index, category_terms in enumerate(keyword_categories)
        if category_terms
    ]
    song_terms = filename_terms(name, SONG_WORDS)
    long_production_terms = filename_terms(name, LONG_PRODUCTION_TERMS)
    if matched_keyword_categories:
        points = min(30, config.keyword_score * len(matched_keyword_categories))
        score += points
        reasons.append(
            f"filename production keyword categories +{points}: "
            + ", ".join(
                ", ".join(keyword_categories[index])
                for index in matched_keyword_categories
            )
        )

    folders = [
        term
        for part in path.relative_to(root).parts[:-1]
        for term in filename_terms(part, FOLDERS)
    ]
    if folders:
        score += config.folder_score
        reasons.append(
            f"sample-related folder +{config.folder_score}: "
            + "/".join(folders)
        )
    if contextual_evidence:
        score += config.contextual_score
        reasons.append(
            "corroborating production sample group "
            f"+{config.contextual_score}"
        )

    instrument_terms = {
        "synth",
        "pluck",
        "pad",
        "arp",
        "brass",
        "horn",
        "perc",
        "percussion",
        "vocal",
        "loop",
        "bass",
        "stab",
        "lead",
    }
    named_instruments = filename_terms(name, instrument_terms)
    if named_instruments:
        score += config.instrument_score
        reasons.append(
            f"instrument-related filename +{config.instrument_score}"
        )
    bpm_pattern = bool(
        re.search(r"(?<!\d)\d{2,3}\s*bpm(?![a-z])", normalized_name)
    )
    tempo_pack_pattern = (
        bool(re.search(r"\btxd\b.*\b\d{2,3}\b", normalized_name))
        or bpm_pattern
    ) and bool(named_instruments)
    key_pattern = bool(
        re.search(
            r"(?<![a-z0-9])[a-g](?:#|b)?(?:m|min|maj|minor|major)?"
            r"(?![a-z0-9])",
            normalized_name,
        )
    )
    key_instrument_pattern = key_pattern and bool(named_instruments)
    pack_pattern = tempo_pack_pattern or key_instrument_pattern
    if pack_pattern:
        score += 30
        pattern_name = (
            "production-pack filename pattern (tempo/key and instrument)"
            if tempo_pack_pattern
            else "instrument plus musical-key filename pattern"
        )
        reasons.append(f"{pattern_name} +30")
    album_pack = bool(
        filename_terms(
            " ".join((album, title, comments)),
            {"sample pack", "sound library", "construction kit", "drum kit"},
        )
    )
    if album_pack:
        score += config.album_pack_score
        reasons.append(f"sample-pack album metadata +{config.album_pack_score}")

    if duration < config.short_sample_seconds:
        shortness = max(
            0.0,
            min(
                1.0,
                (config.short_sample_seconds - duration)
                / config.short_sample_seconds,
            ),
        )
        duration_points = config.short_duration_score + round(
            config.very_short_duration_bonus * shortness
        )
        score += duration_points
        reasons.append(
            f"duration under {config.short_sample_seconds:g} seconds "
            f"+{duration_points} (shorter duration, stronger supporting clue)"
        )
    elif duration <= config.short_track_investigation_seconds:
        score += config.short_track_duration_score
        reasons.append(
            "short-track investigation range "
            f"({config.short_sample_seconds:g} seconds through "
            f"{config.short_track_investigation_seconds:g} seconds inclusive) "
            f"+{config.short_track_duration_score} (supporting clue only)"
        )
    elif duration < config.minute_sample_seconds:
        score += config.medium_duration_score
        reasons.append(
            "duration over "
            f"{config.short_track_investigation_seconds:g} and under "
            f"{config.minute_sample_seconds:g} seconds "
            f"+{config.medium_duration_score} (supporting clue only)"
        )
    else:
        score += config.long_duration_score
        reasons.append(
            f"duration {config.minute_sample_seconds:g} seconds or longer "
            f"{config.long_duration_score} (supporting clue only)"
        )

    if not artist:
        score += 5
        reasons.append("artist missing +5")
    if not album:
        score += 5
        reasons.append("album missing +5")
    if not genre:
        score += 5
        reasons.append("genre missing +5")
    if artist and album:
        score -= 20
        reasons.append("artist and album present -20")

    song_terms = filename_terms(name, SONG_WORDS)
    metadata_song_terms = filename_terms(
        " ".join((title, comments)),
        SONG_WORDS,
    )
    release_evidence = bool(song_terms or metadata_song_terms)
    if "dj intro" in song_terms:
        score -= 15
        reasons.append("legitimate DJ introduction wording -15")
    has_production_name_evidence = bool(terms or folders or album_pack)
    if (
        duration >= config.minute_sample_seconds
        and long_production_terms
        and (folders or album_pack or contextual_evidence)
        and not song_terms
        and not (artist and album and not album_pack)
    ):
        score += config.production_evidence_override_score
        reasons.append(
            "corroborated production evidence offsets long-duration penalty "
            f"+{config.production_evidence_override_score}"
        )
    protected = release_evidence or bool(
        artist and album and not album_pack
    )
    if (
        protected
        and not has_production_name_evidence
        and duration >= config.short_sample_seconds
    ):
        score = min(score, config.protected_score)
        protection_parts: list[str] = []
        if artist and album:
            protection_parts.append("artist and album")
        if song_terms:
            protection_parts.append(
                "release wording: " + ", ".join(
                    sorted(set(song_terms) | set(metadata_song_terms))
                )
            )
        reasons.append(
            "song protection applied: " + "; ".join(protection_parts)
        )

    score = max(0, min(100, score))
    independent_indicators = (
        bool(terms)
        + bool(folders)
        + bool(album_pack)
        + bool(contextual_evidence)
    )
    track_evidence = release_evidence or bool(
        artist and album and not album_pack
    )
    long_duration_supported = (
        duration < config.minute_sample_seconds
        or (
            bool(long_production_terms)
            and bool(
                folders
                or album_pack
                or contextual_evidence
            )
        )
    )
    if duration < config.short_sample_seconds and track_evidence:
        category = CATEGORY_DJ
        reasons.append(
            "explicit release wording protected short-duration track"
        )
    elif duration < config.short_sample_seconds:
        category = CATEGORY_PRODUCTION
        reasons.append(
            "under-30-second policy: high-confidence production; "
            "short-track false positives accepted"
        )
    elif (
        score >= config.high_confidence_threshold
        and independent_indicators >= 2
        and long_duration_supported
        and not track_evidence
    ):
        category = CATEGORY_PRODUCTION
    elif track_evidence:
        category = CATEGORY_DJ
    elif score >= config.possible_threshold:
        category = CATEGORY_UNCERTAIN
        if score >= config.high_confidence_threshold:
            reasons.append(
                "high-confidence requires two independent path/name indicators"
            )
    else:
        dj_evidence = (
            duration >= config.minute_sample_seconds
            and bool(artist or album or genre)
        )
        category = CATEGORY_DJ if dj_evidence else CATEGORY_UNCERTAIN
    return category, score, reasons


def get_root() -> Path | None:
    try:
        path = Path(
            input(
                color(
                    "Source folder to scan (subfolders ignored): ",
                    "1;33",
                )
            ).strip().strip('"')
        ).expanduser()
        path = path.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        print(color(f"Invalid source: {exc}", "31"))
        return None
    if not path.is_dir():
        print(color("Source must be a folder.", "31"))
        return None
    return path


def is_directory_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    return bool(is_junction and is_junction())


def prepare_source_files(
    root: Path,
    include_subfolders: bool = False,
) -> FilePreparationSummary:
    summary = FilePreparationSummary(errors=[])
    if os.name != "nt":
        summary.errors.append(
            "Clearing Windows read-only attributes is only supported on Windows."
        )
        return summary

    def report_walk_error(exc: OSError) -> None:
        summary.errors.append(f"Could not access directory: {exc}")

    for base, dirs, files in os.walk(
        root,
        followlinks=False,
        onerror=report_walk_error,
    ):
        base_path = Path(base)
        if include_subfolders:
            traversable_dirs = []
            for directory in dirs:
                if is_directory_link(base_path / directory):
                    summary.links_skipped += 1
                else:
                    traversable_dirs.append(directory)
            dirs[:] = traversable_dirs
        else:
            dirs[:] = []

        for filename in files:
            path = base_path / filename
            try:
                if path.is_symlink():
                    summary.links_skipped += 1
                    continue
                mode = path.stat().st_mode
                if not stat.S_ISREG(mode):
                    continue
                summary.files_checked += 1
                if not mode & stat.S_IWRITE:
                    path.chmod(mode | stat.S_IWRITE)
                    summary.read_only_cleared += 1
            except OSError as exc:
                summary.errors.append(
                    f"Could not clear read-only attribute on {path}: {exc}"
                )
    return summary


def show_file_preparation(summary: FilePreparationSummary) -> None:
    print(
        color(
            "File preparation: "
            f"checked {summary.files_checked}; "
            f"read-only attributes cleared {summary.read_only_cleared}; "
            f"links skipped {summary.links_skipped}; "
            f"errors {len(summary.errors)}.",
            "31" if summary.errors else "32",
        )
    )
    print("Windows download-origin security marks are left unchanged.")
    for error in summary.errors:
        print(color(f"  {error}", "31"))


def scan(
    root: Path,
    include_subfolders: bool = False,
    config: ClassificationConfig = CLASSIFICATION_CONFIG,
) -> list[ScanRecord]:
    paths: list[Path] = []
    def report_walk_error(exc: OSError) -> None:
        print(color(f"Could not scan directory: {exc}", "31"))

    for base, dirs, files in os.walk(
        root,
        followlinks=False,
        onerror=report_walk_error,
    ):
        base_path = Path(base)
        if include_subfolders:
            dirs[:] = [
                directory
                for directory in dirs
                if directory.casefold() != "samplecleaner-reports"
                and not is_directory_link(base_path / directory)
            ]
        else:
            dirs[:] = []
        for filename in files:
            path = base_path / filename
            if (
                path.suffix.casefold() in EXTENSIONS
                and not is_directory_link(path)
            ):
                paths.append(path)
    paths.sort(key=lambda path: str(path).casefold())
    context_counts: dict[Path, int] = {}
    for path in paths:
        stem = path.stem
        normalized_stem = stem.casefold()
        has_bpm = bool(
            re.search(
                r"(?<!\d)\d{2,3}\s*bpm(?![a-z])",
                normalized_stem,
            )
        )
        has_key = bool(
            re.search(
                r"(?<![a-z0-9])[a-g](?:#|b)?m?(?![a-z0-9])",
                normalized_stem,
            )
        )
        has_production_term = bool(filename_terms(stem, KEYWORDS))
        has_explicit_sample_term = bool(
            filename_terms(stem, LONG_PRODUCTION_TERMS)
        )
        numbered_sample = bool(
            has_production_term
            and re.search(r"(?:^|[\s_-])\d{1,3}$", stem)
        )
        sample_group_member = numbered_sample or (
            has_explicit_sample_term and (has_bpm or has_key)
        )
        if sample_group_member:
            context_counts[path.parent] = context_counts.get(path.parent, 0) + 1
    contextual_paths = {
        path
        for path in paths
        if context_counts.get(path.parent, 0) >= 3
    }

    records: list[ScanRecord] = []
    for index, path in enumerate(paths, 1):
        try:
            stat = path.stat()
            (
                duration,
                artist,
                album,
                title,
                genre,
                bpm,
                musical_key,
                comments,
                track_number,
                audio_format,
                channels,
                sample_rate,
                metadata_error,
            ) = metadata(path)
            category, score, reasons = classify(
                path,
                root,
                duration,
                artist,
                album,
                stat.st_size,
                config,
                path in contextual_paths,
                genre,
                title,
                comments,
            )
            modified_utc = datetime.fromtimestamp(
                stat.st_mtime,
                tz=timezone.utc,
            ).isoformat()
            records.append(
                ScanRecord(
                    path,
                    duration,
                    artist,
                    album,
                    category,
                    score,
                    reasons,
                    stat.st_size,
                    metadata_error,
                    modified_utc,
                    genre,
                    bpm,
                    musical_key,
                    audio_format,
                    title=title,
                    comments=comments,
                    track_number=track_number,
                    channels=channels,
                    sample_rate=sample_rate,
                )
            )
        except OSError as exc:
            records.append(
                ScanRecord(
                    path,
                    None,
                    "",
                    "",
                    CATEGORY_UNCERTAIN,
                    0,
                    [
                        "duration unavailable; manual review required; "
                        "cannot approve for moving"
                    ],
                    0,
                    str(exc),
                    audio_format=path.suffix.lstrip(".").upper(),
                )
            )
        bar(index, len(paths), "Scanning")
    return records


def unique_target(path: Path) -> Path:
    if not path.exists():
        return path
    for number in range(1, 100_000):
        candidate = path.with_name(
            f"{path.stem}__{number}{path.suffix}"
        )
        if not candidate.exists():
            return candidate
    raise FileExistsError(
        f"Could not find a free destination name for {path}"
    )


def safe_unique_target(path: Path) -> Path:
    """Reserve a collision-free report or journal name."""
    target = unique_target(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def save_report(
    root: Path,
    records: list[ScanRecord],
    report_kind: str = "sample-scan",
    target: Path | None = None,
) -> Path:
    folder = root / "SampleCleaner-Reports"
    folder.mkdir(exist_ok=True)
    if target is None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = safe_unique_target(folder / f"{report_kind}-{stamp}.csv")
    with target.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "Original Path",
                "File Name",
                "Duration",
                "File Size",
                "Modified UTC",
                "Artist",
                "Album",
                "Title",
                "Genre",
                "BPM",
                "Key",
                "Comments",
                "Track Number",
                "Audio Format",
                "Channels",
                "Sample Rate",
                "Classification",
                "Sample Score (0-100)",
                "Triggered Indicators",
                "Proposed Destination",
                "Action Taken",
                "Scan Error",
            ]
        )
        for record in records:
            writer.writerow(
                [
                    str(record.path),
                    record.path.name,
                    (
                        round(record.duration, 2)
                        if record.duration is not None
                        else ""
                    ),
                    record.size,
                    record.modified_utc,
                    record.artist,
                    record.album,
                    record.title,
                    record.genre,
                    record.bpm,
                    record.musical_key,
                    record.comments,
                    record.track_number,
                    record.audio_format,
                    record.channels if record.channels is not None else "",
                    (
                        record.sample_rate
                        if record.sample_rate is not None
                        else ""
                    ),
                    record.category,
                    record.score,
                    "; ".join(record.reasons),
                    record.proposed_destination,
                    record.action,
                    record.error,
                ]
            )
    return target


def show_report(
    records: list[ScanRecord],
    report: Path,
    color_code: str = "36",
) -> None:
    print(color(f"\nScanned {len(records)} audio files", f"1;{color_code}"))
    category_colors = {
        CATEGORY_PRODUCTION: "32",
        CATEGORY_UNCERTAIN: "33",
        CATEGORY_DJ: "31",
    }
    print(color("Category totals", f"1;{color_code}"))
    summary_categories = (
        ("DJ/music preserved", CATEGORY_DJ),
        ("Uncertain/manual review", CATEGORY_UNCERTAIN),
        ("High-confidence production", CATEGORY_PRODUCTION),
    )
    for label, category in summary_categories:
        count = sum(record.category == category for record in records)
        print(color(f" {label}: {count}", category_colors[category]))
    print(color(f"Report: {report}", color_code))

    detected_size = sum(
        record.size
        for record in records
        if record.category == CATEGORY_PRODUCTION
    )
    moved = sum(record.action == "MOVED" for record in records)
    skipped = sum(
        record.action in {"NOT MOVED - NOT APPROVED", "REVIEW - NOT MOVED"}
        for record in records
    )
    errors = sum(
        bool(record.error) or record.action.startswith("ERROR")
        for record in records
    )
    print(
        color(
            f"Moved: {moved}; skipped: {skipped}; errors: {errors}; "
            f"detected production storage: "
            f"{detected_size / (1024 * 1024):.2f} MB",
            color_code,
        )
    )
    categories = (
        (
            "Likely DJ/music files (preserved)",
            CATEGORY_DJ,
            "31",
            lambda _record: True,
        ),
        (
            "Less-certain files for review",
            CATEGORY_UNCERTAIN,
            "33",
            lambda record: record.action != "MOVED",
        ),
        (
            "Files ready to move",
            CATEGORY_PRODUCTION,
            "32",
            lambda record: record.action != "MOVED",
        ),
    )
    for label, category, category_color, include_record in categories:
        examples = [
            record
            for record in records
            if record.category == category and include_record(record)
        ]
        if category == CATEGORY_UNCERTAIN:
            examples.sort(key=lambda record: record.score, reverse=True)
        print(color(f"\n{label}: {len(examples)}", category_color))
        print(color(" LENGTH             | FILE PATH", category_color))
        for record in examples[:EXAMPLE_LIMIT]:
            duration = (
                f"{record.duration:.1f} s"
                if record.duration is not None
                else "unknown"
            )
            print(
                color(
                    f" {duration:<18} | {record.path}",
                    category_color,
                )
            )
        if len(examples) > EXAMPLE_LIMIT:
            print(
                color(
                    f" ... and {len(examples) - EXAMPLE_LIMIT} more",
                    category_color,
                )
            )


def is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def validate_destination(root: Path, dest: Path) -> str | None:
    if dest == root or is_within(dest, root) or is_within(root, dest):
        return (
            "Destination must be outside the source folder "
            "and must not contain it."
        )
    if dest.exists() and not dest.is_dir():
        return "Destination exists but is not a folder."
    return None


def preflight_move(
    root: Path,
    dest: Path,
    records: Iterable[ScanRecord],
    allow_uncertain: bool = False,
) -> tuple[list[tuple[ScanRecord, Path]], list[str]]:
    plan: list[tuple[ScanRecord, Path]] = []
    errors: list[str] = []
    for record in records:
        if record.category not in (
            CATEGORY_PRODUCTION,
            CATEGORY_UNCERTAIN if allow_uncertain else CATEGORY_PRODUCTION,
        ):
            errors.append(
                f"Refusing non-production classification: {record.path}"
            )
            record.action = "BLOCKED - SONG OR UNCERTAIN"
            continue
        release_metadata = filename_terms(
            " ".join((record.title, record.comments)),
            SONG_WORDS,
        )
        if release_metadata or (
            record.artist and record.album
            and not filename_terms(
                " ".join((record.album, record.title, record.comments)),
                {"sample pack", "sound library", "construction kit", "drum kit"},
            )
        ):
            errors.append(
                f"Refusing likely song metadata: {record.path}"
            )
            record.action = "BLOCKED - SONG METADATA"
            continue
        try:
            if record.path.is_symlink():
                errors.append(f"Refusing symlink source: {record.path}")
                continue
            source = record.path.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            errors.append(f"Missing source: {record.path}: {exc}")
            continue
        if source.is_symlink():
            errors.append(f"Refusing symlink source: {source}")
            continue
        if not is_within(source, root):
            errors.append(f"Source is outside root: {source}")
            continue
        target = unique_target(dest / source.relative_to(root))
        plan.append((record, target))
    return plan, errors


def move_without_overwrite(source: Path, target: Path) -> None:
    created_target = False
    source_mode = source.stat().st_mode
    try:
        with source.open("rb") as source_stream, target.open("xb") as target_stream:
            created_target = True
            shutil.copyfileobj(source_stream, target_stream)
            target_stream.flush()
            os.fsync(target_stream.fileno())
        shutil.copystat(source, target)
        if source.stat().st_size != target.stat().st_size:
            raise OSError("Copied file size does not match the source")
        if os.name == "nt" and not source_mode & stat.S_IWRITE:
            source.chmod(source_mode | stat.S_IWRITE)
            try:
                source.unlink()
            except OSError as exc:
                try:
                    source.chmod(source_mode)
                except OSError as restore_error:
                    raise OSError(
                        f"{exc}; source permissions could not be restored "
                        f"({source}): {restore_error}"
                    ) from exc
                raise
        else:
            source.unlink()
    except OSError as exc:
        if created_target and source.exists() and target.exists():
            try:
                if os.name == "nt":
                    target_mode = target.stat().st_mode
                    if not target_mode & stat.S_IWRITE:
                        target.chmod(target_mode | stat.S_IWRITE)
                target.unlink()
            except OSError as cleanup_error:
                raise OSError(
                    f"{exc}; incomplete destination could not be removed "
                    f"({target}): {cleanup_error}"
                ) from exc
        raise


def move_candidates(
    root: Path,
    records: list[ScanRecord],
    destination: Path | None = None,
    approval: str | None = None,
    confirm_move: bool = False,
    preview_only: bool = False,
    action_color: str | None = None,
    candidate_category: str = CATEGORY_PRODUCTION,
    candidate_label: str = "HIGH-CONFIDENCE PRODUCTION FILES",
) -> int:
    dest = destination.expanduser().resolve() if destination is not None else None

    candidates = [
        record
        for record in records
        if record.category == candidate_category
        and (
            candidate_category != CATEGORY_PRODUCTION
            or record.duration is not None
        )
        and record.action != "MOVED"
    ]
    if candidate_category == CATEGORY_PRODUCTION:
        for record in records:
            if (
                record.category == CATEGORY_UNCERTAIN
                and record.action != "MOVED"
            ):
                record.action = "REVIEW - NOT MOVED"
    if not candidates:
        message = (
            "No high-confidence production files are eligible to move."
            if candidate_category == CATEGORY_PRODUCTION
            else "No less-certain files are eligible to move to review."
        )
        print(
            color(
                message,
                action_color or "32",
            )
        )
        return 0

    print(
        color(
            f"\n{candidate_label} ({len(candidates)}):",
            f"1;{action_color or '32'}",
        )
    )
    for index, record in enumerate(candidates[:EXAMPLE_LIMIT], 1):
        duration = (
            f"{record.duration:.1f}s"
            if record.duration is not None
            else "duration unknown"
        )
        print(f" {index}. {duration}  {record.path.name}")
    if len(candidates) > EXAMPLE_LIMIT:
        print(f" ... and {len(candidates) - EXAMPLE_LIMIT} more")

    if approval is not None:
        if approval not in {"all", "none"}:
            print(
                color(
                    "CLI approval must be 'all' or 'none'; "
                    "use interactive mode for individual approval.",
                    "31",
                )
            )
            return 1
        selected = candidates if approval == "all" else []
    else:
        selected = candidates

    if not selected:
        for record in candidates:
            record.action = "NOT MOVED - NOT APPROVED"
        print(color("No files approved; nothing moved.", action_color or "32"))
        return 0

    if dest is None:
        destination_prompt = (
            "Review destination folder: "
            if candidate_category == CATEGORY_UNCERTAIN
            else "Destination folder: "
        )
        raw = input(
            color(
                destination_prompt,
                f"1;{action_color or '33'}",
            )
        ).strip().strip('"')
        if not raw:
            print(color("No destination entered; nothing moved.", action_color or "32"))
            return 0
        dest = Path(raw).expanduser().resolve()

    destination_error = validate_destination(root, dest)
    if destination_error:
        print(color(destination_error, "31"))
        return 1

    plan, preflight_errors = preflight_move(
        root,
        dest,
        selected,
        allow_uncertain=candidate_category == CATEGORY_UNCERTAIN,
    )
    for record, target in plan:
        record.proposed_destination = str(target)
    for record in selected:
        if not record.proposed_destination:
            record.action = "ERROR - PREFLIGHT FAILED"
    for error in preflight_errors:
        print(color(error, "31"))
    if not plan:
        for record in selected:
            record.action = "ERROR - PREFLIGHT FAILED"
        print("Preflight failed; no files moved.")
        return 1
    if preflight_errors:
        for record in selected:
            record.action = "ERROR - PREFLIGHT FAILED"
        print(
            color(
                "Preflight found errors; no files moved.",
                "31",
            )
        )
        return 1

    print(
        color(
            f"\nMove preview: {len(plan)} files",
            f"1;{action_color or '31'}",
        )
    )
    for record, target in plan[:EXAMPLE_LIMIT]:
        print(f"{record.path}  ->  {target}")
    if len(plan) > EXAMPLE_LIMIT:
        print(f" ... and {len(plan) - EXAMPLE_LIMIT} more")
    if preview_only:
        for record in selected:
            record.action = "PREVIEWED - NOT MOVED"
        print(color("Preview only; no files moved.", action_color or "34"))
        return 0
    if destination is not None:
        if not confirm_move:
            for record in selected:
                record.action = "PREVIEWED - CONFIRMATION REQUIRED"
            print(
                color(
                    "CLI move requires --confirm-move.",
                    "31",
                )
            )
            return 1
    elif input(
        color(
            "Type MOVE to confirm: ",
            f"1;{action_color or '33'}",
        )
    ).strip() != "MOVE":
        for record in selected:
            record.action = "PREVIEWED - NOT MOVED"
        print(color("No files moved.", action_color or "32"))
        return 0

    try:
        dest.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(color(f"Could not create destination: {exc}", "31"))
        return 1

    journal_dir = root / "SampleCleaner-Reports"
    journal_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    journal = safe_unique_target(
        journal_dir / f"moves-{stamp}.csv"
    )
    headers = [
        "Original Path",
        "Moved Path",
        "Status",
        "Source Root",
        "Destination Root",
    ]
    with journal.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=headers,
            extrasaction="ignore",
        )
        writer.writeheader()
        stream.flush()
        moved = 0
        for index, (record, target) in enumerate(plan, 1):
            try:
                if not record.path.is_file():
                    raise OSError("Source disappeared before move")
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    target = unique_target(target)
                    record.proposed_destination = str(target)
                move_without_overwrite(record.path, target)
                if not target.is_file() or record.path.exists():
                    raise OSError("Move verification failed")
                record.action = "MOVED"
                writer.writerow(
                    {
                        "Original Path": str(record.path),
                        "Moved Path": str(target),
                        "Status": "MOVED",
                        "Source Root": str(root),
                        "Destination Root": str(dest),
                    }
                )
                stream.flush()
                moved += 1
            except OSError as exc:
                record.action = f"ERROR: {exc}"
                record.error = str(exc)
                writer.writerow(
                    {
                        "Original Path": str(record.path),
                        "Moved Path": str(target),
                        "Status": f"ERROR: {exc}",
                        "Source Root": str(root),
                        "Destination Root": str(dest),
                    }
                )
                stream.flush()
                print(
                    color(
                        f"Could not move {record.path}: {exc}",
                        "31",
                    )
                )
            bar(index, len(plan), "Moving")
    print(
        color(
            f"Moved {moved} of {len(plan)} files. "
            f"Reversal log: {journal}",
            action_color or "32",
        )
    )
    return 0 if moved == len(plan) else 1


def undo(
    journal_path: Path | None = None,
    confirm_undo: bool = False,
    action_color: str | None = None,
) -> int:
    if journal_path is None:
        raw = input(
            color(
                "Path to moves-*.csv log: ",
                f"1;{action_color or '33'}",
            )
        ).strip().strip('"')
        journal = Path(raw).expanduser()
    else:
        journal = journal_path.expanduser()
    if not journal.is_file():
        print(color("Move log not found.", "31"))
        return 1

    try:
        with journal.open(
            newline="",
            encoding="utf-8-sig",
        ) as stream:
            reader = csv.DictReader(stream)
            fieldnames = reader.fieldnames or []
            rows = list(reader)
    except (OSError, csv.Error) as exc:
        print(color(f"Could not read move log: {exc}", "31"))
        return 1

    completed = [
        row for row in rows if row.get("Status") == "MOVED"
    ]
    if not completed:
        print("No completed moves in this log.")
        return 0

    ready: list[tuple[dict[str, str], Path, Path]] = []
    for row in completed:
        try:
            src_path = Path(row["Moved Path"]).expanduser()
            if src_path.is_symlink():
                print(
                    color(
                        f"Refusing symlink moved file; skipped: {src_path}",
                        "31",
                    )
                )
                continue
            src = src_path.resolve(strict=True)
            target = Path(row["Original Path"]).expanduser().resolve(strict=False)
        except (KeyError, OSError, RuntimeError, ValueError) as exc:
            print(color(f"Invalid journal path: {exc}", "31"))
            continue
        source_root_text = row.get("Source Root", "")
        destination_root_text = row.get("Destination Root", "")
        if source_root_text and destination_root_text:
            try:
                source_root = Path(source_root_text).resolve(strict=True)
                destination_root = (
                    Path(destination_root_text).resolve(strict=True)
                )
            except (OSError, RuntimeError, ValueError) as exc:
                print(
                    color(
                        f"Invalid journal roots: {exc}",
                        "31",
                    )
                )
                continue
            if not is_within(src, destination_root):
                print(
                    color(
                        f"Moved path is outside destination root; "
                        f"skipped: {src}",
                        "31",
                    )
                )
                continue
            if not is_within(target, source_root):
                print(
                    color(
                        f"Original path is outside source root; "
                        f"skipped: {target}",
                        "31",
                    )
                )
                continue
        if not src.is_file():
            print(
                color(
                    f"Missing moved file; skipped: {src}",
                    "31",
                )
            )
            continue
        if target.exists():
            print(
                color(
                    f"Original path already exists; "
                    f"skipped: {target}",
                    "33",
                )
            )
            continue
        ready.append((row, src, target))

    print(
        color(
            f"\nUndo preview: restore {len(ready)} files",
            f"1;{action_color or '33'}",
        )
    )
    for _, src, target in ready:
        print(f"{src}  ->  {target}")
    if not ready:
        print("No files restored.")
        return 0
    if journal_path is not None:
        if not confirm_undo:
            print(color("CLI undo requires --confirm-undo.", "31"))
            return 1
    elif input(
        color(
            "Type UNDO to confirm: ",
            f"1;{action_color or '33'}",
        )
    ).strip() != "UNDO":
        print("No files restored.")
        return 0

    restored = 0
    restored_rows: list[dict[str, str]] = []
    for index, (row, src, target) in enumerate(ready, 1):
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            move_without_overwrite(src, target)
            if not target.is_file() or src.exists():
                raise OSError("Undo verification failed")
            restored += 1
            restored_rows.append(row)
        except OSError as exc:
            print(
                color(
                    f"Could not restore {src}: {exc}",
                    "31",
                )
            )
        bar(index, len(ready), "Restoring")

    for row in rows:
        if row in restored_rows and row.get("Status") == "MOVED":
            row["Status"] = "UNDONE"

    if "Status" not in fieldnames:
        fieldnames.append("Status")
    try:
        with journal.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(
                stream,
                fieldnames=fieldnames,
                extrasaction="ignore",
            )
            writer.writeheader()
            writer.writerows(rows)
    except OSError as exc:
        print(
            color(
                f"Could not update undo log: {exc}",
                "31",
            )
        )

    print(
        color(
            f"Undo finished: restored {restored} of {len(ready)} files.",
            action_color or "34",
        )
    )
    return 0 if restored == len(ready) else 1


def export_uncertain(
    root: Path,
    records: list[ScanRecord],
    action_color: str = "34",
) -> Path:
    uncertain = [
        record for record in records
        if record.category == CATEGORY_UNCERTAIN
    ]
    report = save_report(root, uncertain, "uncertain-review")
    print(
        color(
            f"Exported {len(uncertain)} uncertain files; none were moved. "
            f"Review report: {report}",
            action_color,
        )
    )
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scan an audio folder for likely samples."
    )
    parser.add_argument(
        "--mode",
        choices=(
            "report",
            "preview",
            "move",
            "move-uncertain",
            "uncertain",
            "undo",
        ),
        help="Run non-interactively",
    )
    parser.add_argument("--source", type=Path, help="Source folder")
    parser.add_argument(
        "--destination",
        type=Path,
        help="External destination folder for moved samples",
    )
    parser.add_argument(
        "--undo-log",
        type=Path,
        help="Move journal to restore",
    )
    parser.add_argument(
        "--approval",
        choices=("all", "none"),
        help="CLI candidate approval for move mode",
    )
    parser.add_argument(
        "--confirm-move",
        action="store_true",
        help="Confirm the move preview",
    )
    parser.add_argument(
        "--confirm-undo",
        action="store_true",
        help="Confirm restoration of journal entries",
    )
    parser.add_argument(
        "--high-confidence-threshold",
        type=int,
        default=CLASSIFICATION_CONFIG.high_confidence_threshold,
        help="Minimum score for high-confidence production classification",
    )
    parser.add_argument(
        "--possible-threshold",
        type=int,
        default=CLASSIFICATION_CONFIG.possible_threshold,
        help="Minimum score for uncertain production classification",
    )
    parser.add_argument(
        "--short-track-investigation-seconds",
        type=float,
        default=CLASSIFICATION_CONFIG.short_track_investigation_seconds,
        help=(
            "Duration breakpoint for the short-track investigation clue; "
            "does not classify a file by itself"
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if MutagenFile is None:
        print(
            color(
                "Mutagen is missing. Run: "
                "py -3 -m pip install -r requirements.txt",
                "31",
            )
        )
        return 1

    if args.mode:
        if args.mode == "undo":
            if args.undo_log is None:
                print(
                    color(
                        "The --undo-log file is required in undo mode.",
                        "31",
                    )
                )
                return 1
            return undo(args.undo_log, args.confirm_undo)

        if args.source is None:
            print(
                color(
                    "The --source folder is required.",
                    "31",
                )
            )
            return 1
        try:
            root = args.source.expanduser().resolve(strict=True)
        except (OSError, RuntimeError, ValueError) as exc:
            print(color(f"Invalid source: {exc}", "31"))
            return 1
        if not root.is_dir():
            print(color("Source must be a folder.", "31"))
            return 1

        if not (
            0 <= args.possible_threshold
            <= args.high_confidence_threshold
            <= 100
        ):
            print(
                color(
                    "Classification thresholds must satisfy "
                    "0 <= possible <= high-confidence <= 100.",
                    "31",
                )
            )
            return 1
        if not (
            CLASSIFICATION_CONFIG.short_sample_seconds
            < args.short_track_investigation_seconds
            < CLASSIFICATION_CONFIG.minute_sample_seconds
        ):
            print(
                color(
                    "The short-track investigation duration must be "
                    f"greater than {CLASSIFICATION_CONFIG.short_sample_seconds:g} "
                    f"and less than {CLASSIFICATION_CONFIG.minute_sample_seconds:g} "
                    "seconds.",
                    "31",
                )
            )
            return 1
        config = replace(
            CLASSIFICATION_CONFIG,
            high_confidence_threshold=args.high_confidence_threshold,
            possible_threshold=args.possible_threshold,
            short_track_investigation_seconds=(
                args.short_track_investigation_seconds
            ),
        )
        show_file_preparation(
            prepare_source_files(root, include_subfolders=False)
        )
        try:
            records = scan(root, include_subfolders=False, config=config)
            report = save_report(root, records)
        except OSError as exc:
            print(color(f"Scan or report failed: {exc}", "31"))
            return 1
        mode_color = {
            "report": MENU_OPTION_COLORS["1"],
            "preview": MENU_OPTION_COLORS["2"],
            "move": MENU_OPTION_COLORS["3"],
            "move-uncertain": MENU_OPTION_COLORS["4"],
            "uncertain": MENU_OPTION_COLORS["4"],
        }
        show_report(records, report, mode_color[args.mode])
        if args.mode in {"move", "move-uncertain", "preview"}:
            if args.destination is None:
                print(
                    color(
                        "The --destination folder is required in this mode.",
                        "31",
                    )
                )
                return 1
            if args.mode == "preview":
                try:
                    result = move_candidates(
                        root,
                        records,
                        args.destination,
                        preview_only=True,
                        action_color=MENU_OPTION_COLORS["2"],
                    )
                    save_report(root, records, target=report)
                except OSError as exc:
                    print(color(f"Preview or report failed: {exc}", "31"))
                    return 1
                show_report(records, report)
                return result
            if args.approval is None:
                print(
                    color(
                        "The --approval all or --approval none "
                        "option is required in move mode.",
                        "31",
                    )
                )
                return 1
            try:
                result = move_candidates(
                    root,
                    records,
                    args.destination,
                    args.approval,
                    args.confirm_move,
                    action_color=mode_color[args.mode],
                    candidate_category=(
                        CATEGORY_UNCERTAIN
                        if args.mode == "move-uncertain"
                        else CATEGORY_PRODUCTION
                    ),
                    candidate_label=(
                        "LESS-CERTAIN FILES FOR REVIEW"
                        if args.mode == "move-uncertain"
                        else "HIGH-CONFIDENCE PRODUCTION FILES"
                    ),
                )
                save_report(root, records, target=report)
            except OSError as exc:
                print(color(f"Move or report failed: {exc}", "31"))
                return 1
            show_report(records, report)
            return result
        if args.mode == "uncertain":
            try:
                export_uncertain(
                    root,
                    records,
                    action_color=MENU_OPTION_COLORS["4"],
                )
            except OSError as exc:
                print(color(f"Could not export uncertain report: {exc}", "31"))
                return 1
            return 0
        print(
            color(
                "Report-only scan complete; no files moved.",
                "32",
            )
        )
        return 0

    current_root: Path | None = None
    current_records: list[ScanRecord] | None = None
    current_report: Path | None = None
    while True:
        print(color("\n SAMPLE SLUFFER ", "1;36"))
        print(
            color(
                " 1  Scan and report all classification groups",
                MENU_OPTION_COLORS["1"],
            )
        )
        print(
            color(
                " 2  Preview separation",
                MENU_OPTION_COLORS["2"],
            )
        )
        print(
            color(
                " 3  Move high-confidence production files",
                MENU_OPTION_COLORS["3"],
            )
        )
        print(
            color(
                " 4  Move less-certain files to a review folder",
                MENU_OPTION_COLORS["4"],
            )
        )
        print(
            color(
                " 5  Undo all files in a previous move log",
                MENU_OPTION_COLORS["5"],
            )
        )
        print(color(" 6  Exit", MENU_OPTION_COLORS["6"]))
        choice = input(
            color("\nChoose [1-6]: ", "1;33")
        ).strip()
        if choice == "5":
            undo(action_color=MENU_OPTION_COLORS["5"])
            continue
        if choice == "6":
            return 0
        if choice not in {"1", "2", "3", "4"}:
            print("Choose 1, 2, 3, 4, 5, or 6.")
            continue

        if choice == "1":
            current_root = None
            current_records = None
            current_report = None
            root = get_root()
            if root is None:
                continue
            show_file_preparation(
                prepare_source_files(root, include_subfolders=False)
            )
            try:
                records = scan(root, include_subfolders=False)
                report = save_report(root, records)
            except OSError as exc:
                print(color(f"Scan or report failed: {exc}", "31"))
                continue
            current_root = root
            current_records = records
            current_report = report
            show_report(records, report, MENU_OPTION_COLORS["1"])
            continue

        if (
            current_root is None
            or current_records is None
            or current_report is None
        ):
            print("Scan a source folder with option 1 before moving files.")
            continue

        root = current_root
        records = current_records
        report = current_report
        if choice == "4":
            try:
                move_candidates(
                    root,
                    records,
                    candidate_category=CATEGORY_UNCERTAIN,
                    candidate_label="LESS-CERTAIN FILES FOR REVIEW",
                    action_color=MENU_OPTION_COLORS["4"],
                )
            except OSError as exc:
                print(color(f"Could not move files for review: {exc}", "31"))
            try:
                save_report(root, records, target=report)
            except OSError as exc:
                print(color(f"Could not update scan report: {exc}", "31"))
            continue

        try:
            if choice == "2":
                move_candidates(
                    root,
                    records,
                    preview_only=True,
                    action_color=MENU_OPTION_COLORS["2"],
                )
            else:
                move_candidates(
                    root,
                    records,
                    approval="all",
                    action_color=MENU_OPTION_COLORS["3"],
                )
            save_report(root, records, target=report)
        except OSError as exc:
            print(color(f"Operation failed: {exc}", "31"))


if __name__ == "__main__":
    raise SystemExit(main())
