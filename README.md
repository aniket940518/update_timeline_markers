# Smart Timeline Marker Importer for DaVinci Resolve

A clean floating-panel utility for DaVinci Resolve that imports only the
timeline markers you actually need from an EDL.

Instead of importing the same full marker list again and again, this script
compares a new marker EDL against the markers already present on the current
timeline, then shows only:

- New markers
- Updated markers at existing timeline positions

You can preview the differences, choose the import color behavior, and apply
only the marker changes you want.

## Why This Exists

DaVinci Resolve already has:

```text
Timeline > Import > Timeline Markers from EDL
```

That import is useful, but when you receive a newer review EDL it can re-import
the entire marker set. In real editorial workflows, this quickly becomes noisy:
old notes appear again, markers duplicate in spirit, and it becomes harder to
see what actually changed.

This script adds a smarter comparison step before importing.

It is built for editors, assistants, and post teams who receive multiple rounds
of marker EDLs and need to bring in only the latest changes.

## What It Does

The script opens a resizable floating window inside DaVinci Resolve. From there
you can:

- Choose an EDL file
- Scan it before importing anything
- Compare EDL markers against the current timeline markers
- Preview only new and updated markers
- Import only new markers
- Import only updated markers
- Import both new and updated markers
- Preserve native EDL marker colors, or override all imported markers to one
  Resolve marker color

Already-matching markers are ignored.

## How Marker Comparison Works

The script compares markers in two stages.

1. Timeline position

The EDL marker timecode is converted into the matching timeline frame position.
The script then checks whether a marker already exists at that same position on
the active Resolve timeline.

2. Marker name and notes

If a marker already exists at that frame, the script compares the marker `Name`
and `Notes` fields.

The result is grouped into three categories:

- `NEW`: no marker exists at that timeline position
- `UPDATED`: a marker exists at that position, but the name or notes changed
- `Already present`: the timeline marker already matches the EDL marker

DaVinci Resolve supports one timeline marker per frame. Because of that, an
updated marker is applied by replacing the existing marker at that frame with
the latest EDL marker details.

## UI Guide

### EDL File Path

Paste the full path to the marker EDL here.

Use this when you already know where the EDL is saved, or when dragging/copying
the path from Finder.

### Browse

Opens a file picker for selecting the EDL.

Use this when you do not want to paste the file path manually.

### Import Color

Controls the color used for imported markers.

`Default` preserves each marker's native EDL color. For example, if the EDL
contains purple markers, they stay purple.

Choosing a Resolve color such as `Red`, `Yellow`, `Blue`, or `Purple` overrides
the EDL color and imports every new or updated marker using that selected color.

Use `Default` when marker color already has meaning in the EDL.

Use a specific color when you want to visually separate this import round from
previous review rounds.

### Scan EDL

Reads the selected EDL and compares it with the current timeline markers.

This does not import or modify anything. It only updates the preview panel with
the comparison results.

Use this first every time.

### Import New

Imports only markers that do not already exist at the same timeline position.

Use this when:

- You already trust the existing timeline markers
- You only want brand-new notes from the latest EDL
- You do not want same-position comments to replace existing marker details

Example workflow:

You imported yesterday's review notes. Today you receive a new EDL with one
additional note. `Import New` brings in only that one new marker.

### Import Updated

Imports only markers that already exist at the same timeline position but have
changed name or notes.

Use this when:

- A reviewer revised or expanded a comment
- A previous marker was imported with incomplete details
- You want to update same-position notes without adding new marker positions

Example workflow:

A marker already exists at `01:05:26:07`, but the newer EDL contains a fuller
comment at that same timecode. `Import Updated` replaces the old marker with
the latest name, notes, color, and duration from the EDL.

### Import New + Updated

Imports all pending changes shown in the preview: both new marker positions and
updated same-position marker details.

Use this when:

- You receive a full latest EDL from a reviewer
- You want the current timeline to match the latest review marker set
- You are comfortable applying both additions and comment updates in one pass

This is usually the best option when processing a fresh review round.

### Refresh Timeline

Reloads the current Resolve timeline marker state.

Use this when:

- You changed timelines
- You manually edited markers while the panel was open
- Another script or Resolve action changed timeline markers
- You imported markers and want the panel to re-check the current state

### Close

Closes the floating panel.

## When To Use Each Compare Option

Use `Scan EDL` first. It is always safe because it only previews differences.

Use `Import New` when you only want new marker positions and do not want to
touch existing markers.

Use `Import Updated` when the same marker positions already exist, but the
comments or names need to be refreshed from the newer EDL.

Use `Import New + Updated` when the EDL represents the latest review round and
you want to bring the timeline up to date in one step.

## Supported Marker EDL Patterns

The parser supports common Resolve marker EDL patterns, including event-based
entries like:

```text
008  001  C  V  01:05:26:07  01:05:26:07  01:05:26:07  01:05:26:07
@Maisie Frater, Jun 15 15 07:33am
Could we trim a couple of frames here? |C:ResolveColorPurple |M:Maisie Frater |D:0
```

For Resolve-style marker EDLs:

- `|M:` becomes the marker `Name`
- Free text before `|C:`, `|M:`, and `|D:` becomes the marker `Notes`
- `|C:` becomes the native marker color when `Import color` is `Default`
- `|D:` becomes marker duration, with zero-duration EDL markers imported as
  one-frame Resolve markers

It also supports simpler locator/comment patterns such as:

```text
* LOC: 01:00:20:00 RED Marker name
* COMMENT: Marker comment
```

## Installation

Copy the script into DaVinci Resolve's Utility scripts folder.

Main script:

```text
import_new_timeline_markers_from_edl.py
```

### macOS

```text
~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility
```

### Windows

```text
%APPDATA%\Blackmagic Design\DaVinci Resolve\Fusion\Scripts\Utility
```

### Linux

```text
~/.local/share/DaVinciResolve/Fusion/Scripts/Utility
```

Restart DaVinci Resolve after copying the script.

## Usage

1. Open DaVinci Resolve.
2. Open the project and timeline you want to update.
3. Launch the script from:

```text
Workspace > Scripts > Utility > import_new_timeline_markers_from_edl
```

4. Select or paste the EDL path.
5. Leave `Import color` set to `Default`, or choose a marker color override.
6. Click `Scan EDL`.
7. Review the preview panel.
8. Choose `Import New`, `Import Updated`, or `Import New + Updated`.

## Safety Notes

This script modifies timeline markers only after you click an import button.
`Scan EDL` is preview-only.

For updated markers, Resolve's one-marker-per-frame behavior means the script
replaces the marker at that frame with the newer EDL version.

For important projects, test on a duplicate timeline the first time you use a
new EDL format.

## Requirements

- DaVinci Resolve with scripting enabled
- A marker EDL exported from Resolve or a compatible review workflow
- Python scripting support available inside Resolve

Built and tested with DaVinci Resolve Studio 21 on macOS.

## Project File

```text
import_new_timeline_markers_from_edl.py
```

## License

Choose a license before publishing. MIT is a good fit if you want other editors
and assistants to freely use, modify, and share the script.

## Credits

Built for editorial workflows where markers are not just reminders, but a real
review, revision, and communication system.
