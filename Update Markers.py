#!/usr/bin/env python3
"""
Import only new or updated timeline markers from an EDL in DaVinci Resolve.

Install location for menu use on macOS:
  ~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility

The script reads marker/locator entries from an EDL file, compares them with
the active timeline markers by timeline frame, and applies only entries that
are new or whose name/comment changed.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path


SCRIPT_ID = "com.harpoon.resolve.ImportNewTimelineMarkersFromEdl"
WINDOW_TITLE = "Import New Timeline Markers from EDL"
PANEL_WIDTH = 980
PANEL_HEIGHT = 620
MIN_PANEL_WIDTH = 860
MIN_PANEL_HEIGHT = 540
BUTTON_SIZE = [132, 30]
PATH_FIELD_SIZE = [640, 30]
BROWSE_BUTTON_SIZE = [104, 30]
PREVIEW_MIN_SIZE = [720, 190]
BOTTOM_SAFE_GAP = 36
CUSTOM_DATA_PREFIX = "edl-marker-diff-import:"
BLANK_MARKER_NAME = "\u200b"

MODULE_DIR = (
    "/Library/Application Support/Blackmagic Design/"
    "DaVinci Resolve/Developer/Scripting/Modules"
)

MARKER_COLORS = [
    "Blue",
    "Cyan",
    "Green",
    "Yellow",
    "Red",
    "Pink",
    "Purple",
    "Fuchsia",
    "Rose",
    "Lavender",
    "Sky",
    "Mint",
    "Lemon",
    "Sand",
    "Cocoa",
    "Cream",
]
COLOR_OVERRIDE_OPTIONS = ["Default"] + MARKER_COLORS
COLOR_LOOKUP = {color.upper(): color for color in MARKER_COLORS}
DEFAULT_MARKER_COLOR = "Blue"

TIMECODE_PATTERN = r"\d{2}:\d{2}:\d{2}[:;]\d{2}"
EDL_EVENT_RE = re.compile(
    rf"^\s*\d+\s+\S+\s+\S+\s+\S+\s+"
    rf"({TIMECODE_PATTERN})\s+({TIMECODE_PATTERN})\s+"
    rf"({TIMECODE_PATTERN})\s+({TIMECODE_PATTERN})"
)
LOC_RE = re.compile(rf"^\s*\*?\s*LOC(?:ATOR)?\s*:\s*({TIMECODE_PATTERN})(.*)$", re.I)
COMMENT_RE = re.compile(r"^\s*\*?\s*COMMENTS?\s*:\s*(.*)$", re.I)
NAME_RE = re.compile(
    r"^\s*\*?\s*(?:FROM CLIP NAME|CLIP NAME|MARKER NAME|NAME|TITLE)\s*:\s*(.*)$",
    re.I,
)
PIPE_TAG_RE = re.compile(r"\|([A-Za-z])\s*:\s*([^|]+)")


# ---------------------------------------------------------------------------
# Resolve bootstrap


def load_resolve():
    try:
        import DaVinciResolveScript as dvr_script
    except ImportError:
        if MODULE_DIR not in sys.path:
            sys.path.append(MODULE_DIR)
        import DaVinciResolveScript as dvr_script

    resolve_obj = globals().get("resolve") or dvr_script.scriptapp("Resolve")
    if not resolve_obj:
        raise RuntimeError("Could not connect to DaVinci Resolve.")

    return resolve_obj, dvr_script


def get_ui(resolve_obj, dvr_script):
    fusion_obj = globals().get("fusion") or resolve_obj.Fusion()
    if not fusion_obj:
        raise RuntimeError("Could not connect to Fusion UIManager.")

    ui_manager = getattr(fusion_obj, "UIManager", None)
    if not ui_manager:
        raise RuntimeError("Fusion UIManager is unavailable.")

    if callable(ui_manager) and not hasattr(ui_manager, "VGroup"):
        ui_manager = ui_manager()

    bmd_module = globals().get("bmd") or dvr_script
    dispatcher_factory = getattr(bmd_module, "UIDispatcher", None)
    if not dispatcher_factory:
        raise RuntimeError("Could not create Resolve UIDispatcher.")

    return fusion_obj, ui_manager, dispatcher_factory(ui_manager)


def current_project_timeline(resolve_obj):
    project_manager = resolve_obj.GetProjectManager()
    if not project_manager:
        return None, None

    project = project_manager.GetCurrentProject()
    if not project:
        return None, None

    return project, project.GetCurrentTimeline()


# ---------------------------------------------------------------------------
# Timecode helpers


def parse_frame_rate(value) -> float:
    match = re.search(r"\d+(?:\.\d+)?", str(value or ""))
    if not match:
        raise ValueError(f"Unsupported frame rate value: {value!r}")
    return float(match.group(0))


def nominal_fps(rate: float) -> int:
    if abs(rate - 23.976) < 0.02:
        return 24
    if abs(rate - 29.97) < 0.02:
        return 30
    if abs(rate - 47.952) < 0.04:
        return 48
    if abs(rate - 59.94) < 0.04:
        return 60
    return int(round(rate))


def is_drop_frame_setting(value) -> bool:
    return "DF" in str(value or "").upper()


def is_drop_frame_timecode(tc: str, rate: float) -> bool:
    return ";" in tc and nominal_fps(rate) in (30, 60)


def drop_frames_for_rate(rate: float) -> int:
    fps = nominal_fps(rate)
    if fps == 30:
        return 2
    if fps == 60:
        return 4
    return 0


def parse_timecode_to_frames(tc: str, rate: float, drop_frame: bool = False) -> int:
    match = re.match(r"^(\d{2}):(\d{2}):(\d{2})[:;](\d{2})$", tc or "")
    if not match:
        raise ValueError(f"Unsupported timecode: {tc!r}")

    hh, mm, ss, ff = (int(part) for part in match.groups())
    fps = nominal_fps(rate)
    total = ((hh * 3600) + (mm * 60) + ss) * fps + ff

    if (drop_frame or is_drop_frame_timecode(tc, rate)) and fps in (30, 60):
        drop = drop_frames_for_rate(rate)
        total_minutes = hh * 60 + mm
        total -= drop * (total_minutes - total_minutes // 10)

    return total


def frames_to_timecode(frames: int, rate: float, drop_frame: bool = False) -> str:
    fps = nominal_fps(rate)
    frames = max(0, int(round(frames)))
    sep = ";" if drop_frame else ":"

    if drop_frame and fps in (30, 60):
        drop = drop_frames_for_rate(rate)
        frames_per_minute = fps * 60 - drop
        frames_per_10_minutes = fps * 600 - drop * 9
        ten_min_chunks = frames // frames_per_10_minutes
        remainder = frames % frames_per_10_minutes
        if remainder >= drop:
            frames += drop * 9 * ten_min_chunks
            frames += drop * ((remainder - drop) // frames_per_minute)
        else:
            frames += drop * 9 * ten_min_chunks

    ff = frames % fps
    total_seconds = frames // fps
    ss = total_seconds % 60
    total_minutes = total_seconds // 60
    mm = total_minutes % 60
    hh = total_minutes // 60
    return f"{hh:02d}:{mm:02d}:{ss:02d}{sep}{ff:02d}"


def timeline_context(project, timeline):
    rate_setting = timeline.GetSetting("timelineFrameRate") or project.GetSetting(
        "timelineFrameRate"
    )
    rate = parse_frame_rate(rate_setting)
    start_tc = timeline.GetStartTimecode() or "00:00:00:00"
    drop_frame = is_drop_frame_setting(rate_setting) or is_drop_frame_timecode(
        start_tc, rate
    )
    start_frame_count = parse_timecode_to_frames(start_tc, rate, drop_frame)

    return {
        "rate": rate,
        "drop_frame": drop_frame,
        "start_tc": start_tc,
        "start_frame_count": start_frame_count,
    }


# ---------------------------------------------------------------------------
# EDL marker parsing


def normalize_frame(frame_id) -> int:
    return int(round(float(frame_id)))


def clean_text(value) -> str:
    text = str(value or "").replace(BLANK_MARKER_NAME, "").replace("\r", " ")
    return re.sub(r"\s+", " ", text).strip()


def clean_note_text(value) -> str:
    text = str(value or "").replace("\r", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def normalize_compare_text(value) -> str:
    return clean_note_text(value).casefold()


def parse_duration(value, rate: float, drop_frame: bool) -> int:
    value = clean_text(value)
    if not value:
        return 1
    if re.match(rf"^{TIMECODE_PATTERN}$", value):
        return max(1, parse_timecode_to_frames(value, rate, drop_frame))
    match = re.search(r"\d+", value)
    if match:
        return max(1, int(match.group(0)))
    return 1


def marker_from_timecode(
    tc: str,
    rate: float,
    drop_frame: bool,
    timeline_start_frames: int,
):
    absolute_frame = parse_timecode_to_frames(tc, rate, drop_frame)
    timeline_frame = absolute_frame - timeline_start_frames
    return {
        "frame": timeline_frame,
        "timecode": tc,
        "name": "",
        "note": "",
        "color": DEFAULT_MARKER_COLOR,
        "duration": 1,
        "customData": "",
        "has_data": False,
    }


def apply_pipe_tags(marker, text: str, rate: float, drop_frame: bool) -> bool:
    changed = False
    for tag, raw_value in PIPE_TAG_RE.findall(text or ""):
        value = clean_text(raw_value)
        tag = tag.upper()
        if tag == "C":
            color_key = value.replace("ResolveColor", "").upper()
            marker["color"] = COLOR_LOOKUP.get(color_key, marker["color"])
            changed = True
        elif tag == "M":
            marker["name"] = value
            marker["has_data"] = True
            changed = True
        elif tag == "D":
            marker["duration"] = parse_duration(value, rate, drop_frame)
            changed = True
    return changed


def parse_edl_markers(path, rate: float, drop_frame: bool, timeline_start_frames: int):
    edl_path = Path(os.path.expanduser(str(path))).resolve()
    if not edl_path.exists():
        raise FileNotFoundError(f"EDL file does not exist: {edl_path}")

    lines = edl_path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    markers = []
    current = None
    pending_event = None

    def flush():
        nonlocal current
        if not current:
            return
        if current.get("frame", -1) < 0:
            current = None
            return
        if current.get("has_data") or current.get("from_locator"):
            marker = dict(current)
            marker["name"] = clean_text(marker.get("name"))
            marker["note"] = clean_note_text(marker.get("note"))
            markers.append(marker)
        current = None

    def ensure_current_from_pending():
        nonlocal current
        if current is None and pending_event is not None:
            current = dict(pending_event)
        return current

    def append_note_line(marker, note_line: str):
        note_line = clean_note_text(note_line)
        if not marker or not note_line:
            return
        if marker.get("note"):
            marker["note"] = f"{marker['note']}\n{note_line}"
        else:
            marker["note"] = note_line
        marker["has_data"] = True

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue

        event_match = EDL_EVENT_RE.match(line)
        if event_match:
            flush()
            record_in = event_match.group(3)
            record_out = event_match.group(4)
            pending_event = marker_from_timecode(
                record_in, rate, drop_frame, timeline_start_frames
            )
            pending_event["duration"] = max(
                1,
                parse_timecode_to_frames(record_out, rate, drop_frame)
                - parse_timecode_to_frames(record_in, rate, drop_frame),
            )
            current = None
            continue

        loc_match = LOC_RE.match(line)
        if loc_match:
            flush()
            marker = marker_from_timecode(
                loc_match.group(1), rate, drop_frame, timeline_start_frames
            )
            marker["from_locator"] = True
            rest = clean_text(loc_match.group(2))
            if rest:
                parts = rest.split(None, 1)
                color = COLOR_LOOKUP.get(parts[0].upper())
                if color:
                    marker["color"] = color
                    marker["name"] = clean_text(parts[1] if len(parts) > 1 else "")
                else:
                    marker["name"] = rest
                marker["has_data"] = True
            current = marker
            pending_event = None
            continue

        if PIPE_TAG_RE.search(line):
            current = ensure_current_from_pending()
            if current is not None:
                note_before_tags = clean_note_text(line.split("|", 1)[0])
                append_note_line(current, note_before_tags)
                apply_pipe_tags(current, line, rate, drop_frame)
            continue

        comment_match = COMMENT_RE.match(line)
        if comment_match:
            current = ensure_current_from_pending()
            if current is not None:
                append_note_line(current, comment_match.group(1))
            continue

        name_match = NAME_RE.match(line)
        if name_match:
            current = ensure_current_from_pending()
            if current is not None:
                name = clean_text(name_match.group(1))
                if name:
                    current["name"] = name
                    current["has_data"] = True
            continue

        if pending_event is not None:
            current = ensure_current_from_pending()
            append_note_line(current, line)
            continue

    flush()
    return collapse_duplicate_edl_markers(markers)


def collapse_duplicate_edl_markers(markers):
    by_frame = {}
    for marker in markers:
        frame = normalize_frame(marker["frame"])
        if frame not in by_frame:
            by_frame[frame] = marker
            continue

        existing = by_frame[frame]
        if marker.get("note"):
            if existing.get("note") and marker["note"] not in existing["note"]:
                existing["note"] = f"{existing['note']} {marker['note']}"
            elif not existing.get("note"):
                existing["note"] = marker["note"]
        if marker.get("name"):
            existing["name"] = marker["name"]
        if marker.get("color"):
            existing["color"] = marker["color"]
        existing["duration"] = max(
            int(round(float(existing.get("duration", 1)))),
            int(round(float(marker.get("duration", 1)))),
        )
    return [by_frame[frame] for frame in sorted(by_frame)]


# ---------------------------------------------------------------------------
# Marker diff and apply


def marker_sort_key(item):
    frame, _marker = item
    return normalize_frame(frame)


def existing_marker_index(timeline):
    markers = timeline.GetMarkers() or {}
    return {
        normalize_frame(frame): marker
        for frame, marker in sorted(markers.items(), key=marker_sort_key)
    }


def marker_name(marker) -> str:
    return clean_text(marker.get("name"))


def marker_note(marker) -> str:
    return clean_note_text(marker.get("note"))


def marker_name_for_add(marker) -> str:
    return marker_name(marker) or BLANK_MARKER_NAME


def marker_has_changed(edl_marker, existing_marker) -> bool:
    return (
        normalize_compare_text(edl_marker.get("name"))
        != normalize_compare_text(existing_marker.get("name"))
        or normalize_compare_text(edl_marker.get("note"))
        != normalize_compare_text(existing_marker.get("note"))
    )


def diff_markers(edl_markers, existing_by_frame):
    new_markers = []
    updated_markers = []
    unchanged_markers = []

    for marker in edl_markers:
        frame = normalize_frame(marker["frame"])
        existing = existing_by_frame.get(frame)
        if not existing:
            new_markers.append(marker)
        elif marker_has_changed(marker, existing):
            pair = dict(marker)
            pair["existing"] = existing
            updated_markers.append(pair)
        else:
            unchanged_markers.append(marker)

    return {
        "new": new_markers,
        "updated": updated_markers,
        "unchanged": unchanged_markers,
    }


def delete_marker(timeline, frame_id) -> bool:
    candidates = [frame_id, normalize_frame(frame_id)]
    tried = set()
    for candidate in candidates:
        key = repr(candidate)
        if key in tried:
            continue
        tried.add(key)
        if timeline.DeleteMarkerAtFrame(candidate):
            return True
    return False


def add_edl_marker(timeline, marker, edl_path: str, color_override=None) -> bool:
    frame = normalize_frame(marker["frame"])
    color = color_override or marker.get("color") or DEFAULT_MARKER_COLOR
    name = marker_name_for_add(marker)
    note = marker_note(marker)
    duration = max(1, int(round(float(marker.get("duration", 1)))))
    custom_data = f"{CUSTOM_DATA_PREFIX}{Path(edl_path).name}:{frame}"
    return timeline.AddMarker(frame, color, name, note, duration, custom_data)


def apply_marker_import(
    timeline,
    diff,
    edl_path: str,
    include_new=True,
    include_updated=True,
    color_override=None,
):
    applied_new = 0
    applied_updated = 0
    failed = []

    if include_new:
        for marker in diff["new"]:
            if add_edl_marker(timeline, marker, edl_path, color_override):
                applied_new += 1
            else:
                failed.append(f"Frame {normalize_frame(marker['frame'])}: could not add marker.")

    if include_updated:
        for marker in diff["updated"]:
            frame = normalize_frame(marker["frame"])
            original = marker.get("existing", {})
            if not delete_marker(timeline, frame):
                failed.append(f"Frame {frame}: could not delete existing marker.")
                continue
            if add_edl_marker(timeline, marker, edl_path, color_override):
                applied_updated += 1
                continue
            if timeline.AddMarker(
                frame,
                original.get("color") or DEFAULT_MARKER_COLOR,
                marker_name_for_add(original),
                marker_note(original),
                max(1, int(round(float(original.get("duration", 1))))),
                str(original.get("customData") or ""),
            ):
                failed.append(f"Frame {frame}: update failed; original marker restored.")
            else:
                failed.append(f"Frame {frame}: update failed; original marker was not restored.")

    return {
        "new": applied_new,
        "updated": applied_updated,
        "failed": failed,
    }


def preview_lines(diff, context, limit=200):
    rate = context["rate"]
    drop_frame = context["drop_frame"]
    start = context["start_frame_count"]
    lines = []
    shown = 0

    def describe(kind, marker):
        frame = normalize_frame(marker["frame"])
        tc = frames_to_timecode(start + frame, rate, drop_frame)
        name = marker_name(marker) or "(no name)"
        note = marker_note(marker)
        if kind == "UPDATED":
            old_note = marker_note(marker.get("existing", {}))
            if old_note:
                return f"{kind:7} {tc}  {name}  | {old_note} -> {note or '(blank)'}"
        return f"{kind:7} {tc}  {name}" + (f"  | {note}" if note else "")

    if diff["new"]:
        lines.append("NEW MARKERS")
        for marker in diff["new"][:limit]:
            lines.append(describe("NEW", marker))
            shown += 1
    if diff["updated"]:
        if lines:
            lines.append("")
        lines.append("UPDATED MARKERS")
        remaining = max(0, limit - shown)
        for marker in diff["updated"][:remaining]:
            lines.append(describe("UPDATED", marker))
            shown += 1

    total = len(diff["new"]) + len(diff["updated"])
    if total > shown:
        lines.append("")
        lines.append(f"... {total - shown} more pending marker(s) not shown.")
    if not lines:
        lines.append("No new or updated markers found.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# UI


def set_status(items, text):
    items["StatusLabel"].Text = text


def set_preview(items, text):
    try:
        items["PreviewText"].PlainText = text
    except Exception:
        items["PreviewText"].Text = text


def get_path_text(items) -> str:
    return str(getattr(items["EdlPath"], "Text", "") or "").strip()


def set_path_text(items, text: str) -> None:
    items["EdlPath"].Text = text


def request_edl_file(fusion_obj):
    request_file = getattr(fusion_obj, "RequestFile", None)
    if not request_file:
        return ""
    attempts = [
        lambda: request_file("Select marker EDL", "", "*.edl"),
        lambda: request_file("Select marker EDL", "", {"*.edl"}),
        lambda: request_file(),
    ]
    for attempt in attempts:
        try:
            result = attempt()
        except Exception:
            continue
        if result:
            return str(result)
    return ""


def build_window(resolve_obj, fusion_obj, ui, dispatcher):
    existing = ui.FindWindow(SCRIPT_ID)
    if existing:
        existing.Close()

    window = dispatcher.AddWindow(
        {
            "ID": SCRIPT_ID,
            "Geometry": [120, 120, PANEL_WIDTH, PANEL_HEIGHT],
            "MinimumSize": [MIN_PANEL_WIDTH, MIN_PANEL_HEIGHT],
            "WindowTitle": WINDOW_TITLE,
        },
        ui.VGroup(
            {"Spacing": 7, "Margin": 14},
            [
                ui.Label(
                    {
                        "ID": "HeaderLabel",
                        "Text": "Import New Timeline Markers from EDL",
                        "Font": ui.Font({"PixelSize": 18, "Bold": True}),
                        "Weight": 0,
                    }
                ),
                ui.Label({"ID": "TimelineLabel", "Text": "", "Weight": 0}),
                ui.HGroup(
                    {"Weight": 0, "Spacing": 8},
                    [
                        ui.LineEdit(
                            {
                                "ID": "EdlPath",
                                "PlaceholderText": "EDL file path",
                                "FixedSize": PATH_FIELD_SIZE,
                                "Weight": 0,
                            }
                        ),
                        ui.Button(
                            {
                                "ID": "BrowseButton",
                                "Text": "Browse",
                                "FixedSize": BROWSE_BUTTON_SIZE,
                                "Weight": 0,
                            }
                        ),
                        ui.HGap(0, 1),
                    ],
                ),
                ui.HGroup(
                    {"Weight": 0, "Spacing": 8},
                    [
                        ui.Label({"Text": "Import color", "Weight": 0.18}),
                        ui.ComboBox({"ID": "MarkerColor", "Weight": 0.32}),
                        ui.Label(
                            {
                                "Text": "Default keeps each EDL marker color.",
                                "Weight": 0.5,
                            }
                        ),
                    ],
                ),
                ui.HGroup(
                    {"Weight": 0, "Spacing": 8},
                    [
                        ui.Button({"ID": "ScanButton", "Text": "Scan EDL", "FixedSize": BUTTON_SIZE, "Weight": 0}),
                        ui.Button({"ID": "ApplyNewButton", "Text": "Import New", "FixedSize": BUTTON_SIZE, "Weight": 0}),
                        ui.Button({"ID": "ApplyUpdatedButton", "Text": "Import Updated", "FixedSize": BUTTON_SIZE, "Weight": 0}),
                        ui.Button({"ID": "ApplyAllButton", "Text": "Import New + Updated", "FixedSize": [170, 30], "Weight": 0}),
                        ui.HGap(0, 1),
                    ],
                ),
                ui.Label({"ID": "SummaryLabel", "Text": "", "Weight": 0}),
                ui.HGroup(
                    {"Weight": 1, "Spacing": 0},
                    [
                        ui.TextEdit(
                            {
                                "ID": "PreviewText",
                                "ReadOnly": True,
                                "MinimumSize": PREVIEW_MIN_SIZE,
                                "Weight": 1,
                            }
                        ),
                        ui.HGap(18, 0),
                    ],
                ),
                ui.Label({"ID": "StatusLabel", "Text": "", "WordWrap": True, "Weight": 0}),
                ui.HGroup(
                    {"Weight": 0, "Spacing": 8},
                    [
                        ui.Button({"ID": "RefreshButton", "Text": "Refresh Timeline", "FixedSize": [150, 30], "Weight": 0}),
                        ui.Button({"ID": "CloseButton", "Text": "Close", "FixedSize": [104, 30], "Weight": 0}),
                        ui.HGap(0, 1),
                    ],
                ),
                ui.Label({"Text": "Cubie Color © 2026", "Weight": 0}),
                ui.VGap(BOTTOM_SAFE_GAP, 0),
            ],
        ),
    )

    items = window.GetItems()
    items["MarkerColor"].AddItems(COLOR_OVERRIDE_OPTIONS)
    items["MarkerColor"].CurrentIndex = 0

    state = {
        "project": None,
        "timeline": None,
        "context": None,
        "existing": {},
        "edl_markers": [],
        "diff": {"new": [], "updated": [], "unchanged": []},
    }

    def enable_apply_buttons():
        diff = state["diff"]
        items["ApplyNewButton"].Enabled = len(diff["new"]) > 0
        items["ApplyUpdatedButton"].Enabled = len(diff["updated"]) > 0
        items["ApplyAllButton"].Enabled = len(diff["new"]) + len(diff["updated"]) > 0

    def selected_color_override():
        color = str(items["MarkerColor"].CurrentText or "Default")
        if color == "Default":
            return None
        return color

    def refresh_timeline(ev=None):
        project, timeline = current_project_timeline(resolve_obj)
        state["project"] = project
        state["timeline"] = timeline
        state["existing"] = {}
        state["context"] = None

        if not project:
            items["TimelineLabel"].Text = "No project is open."
            items["SummaryLabel"].Text = ""
            set_status(items, "Open a Resolve project, then click Refresh Timeline.")
            enable_apply_buttons()
            return False

        if not timeline:
            items["TimelineLabel"].Text = f"Project: {project.GetName()}"
            items["SummaryLabel"].Text = ""
            set_status(items, "No active timeline is open.")
            enable_apply_buttons()
            return False

        state["context"] = timeline_context(project, timeline)
        state["existing"] = existing_marker_index(timeline)
        timeline_name = timeline.GetName() if hasattr(timeline, "GetName") else "Current timeline"
        items["TimelineLabel"].Text = (
            f"Timeline: {timeline_name}  |  "
            f"Start: {state['context']['start_tc']}  |  "
            f"Existing markers: {len(state['existing'])}"
        )
        set_status(items, "Ready. Choose an EDL, then scan.")
        return True

    def scan_edl(ev=None):
        if not state["timeline"] and not refresh_timeline():
            return

        edl_path = get_path_text(items)
        if not edl_path:
            set_status(items, "Choose or paste an EDL file path first.")
            return

        try:
            markers = parse_edl_markers(
                edl_path,
                state["context"]["rate"],
                state["context"]["drop_frame"],
                state["context"]["start_frame_count"],
            )
            diff = diff_markers(markers, state["existing"])
        except Exception as exc:
            state["edl_markers"] = []
            state["diff"] = {"new": [], "updated": [], "unchanged": []}
            items["SummaryLabel"].Text = "Scan failed."
            set_preview(items, "")
            enable_apply_buttons()
            set_status(items, f"Could not scan EDL: {exc}")
            return

        state["edl_markers"] = markers
        state["diff"] = diff
        pending = len(diff["new"]) + len(diff["updated"])
        items["SummaryLabel"].Text = (
            f"EDL markers: {len(markers)}  |  "
            f"New: {len(diff['new'])}  |  "
            f"Updated name/comment: {len(diff['updated'])}  |  "
            f"Already present: {len(diff['unchanged'])}"
        )
        set_preview(items, preview_lines(diff, state["context"]))
        enable_apply_buttons()
        set_status(items, f"Scan complete. {pending} marker(s) ready to import.")

    def apply_import(include_new, include_updated):
        if not state["timeline"]:
            if not refresh_timeline():
                return
        if not state["edl_markers"]:
            scan_edl()
            if not state["edl_markers"]:
                return

        edl_path = get_path_text(items)
        result = apply_marker_import(
            state["timeline"],
            state["diff"],
            edl_path,
            include_new=include_new,
            include_updated=include_updated,
            color_override=selected_color_override(),
        )

        refresh_timeline()
        scan_edl()

        message = (
            f"Imported {result['new']} new marker(s) and "
            f"{result['updated']} updated marker(s)."
        )
        if result["failed"]:
            message += " " + " ".join(result["failed"][:3])
            if len(result["failed"]) > 3:
                message += " More failures occurred."
        set_status(items, message)

    def browse(ev=None):
        selected = request_edl_file(fusion_obj)
        if selected:
            set_path_text(items, selected)
            scan_edl()
        else:
            set_status(items, "Browse was not available; paste the EDL path into the field.")

    def close(ev=None):
        dispatcher.ExitLoop()

    window.On[SCRIPT_ID].Close = close
    window.On["CloseButton"].Clicked = close
    window.On["RefreshButton"].Clicked = refresh_timeline
    window.On["BrowseButton"].Clicked = browse
    window.On["ScanButton"].Clicked = scan_edl
    window.On["ApplyNewButton"].Clicked = lambda ev: apply_import(True, False)
    window.On["ApplyUpdatedButton"].Clicked = lambda ev: apply_import(False, True)
    window.On["ApplyAllButton"].Clicked = lambda ev: apply_import(True, True)

    refresh_timeline()
    state["diff"] = {"new": [], "updated": [], "unchanged": []}
    enable_apply_buttons()
    set_preview(items, "Choose an EDL file and click Scan EDL.")
    return window


def main():
    try:
        resolve_obj, dvr_script = load_resolve()
        fusion_obj, ui, dispatcher = get_ui(resolve_obj, dvr_script)
        window = build_window(resolve_obj, fusion_obj, ui, dispatcher)
        window.Show()
        dispatcher.RunLoop()
    except Exception as exc:
        print(f"ERROR: {exc}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
