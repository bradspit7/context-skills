"""Builds hooks/marks.js: the small corner mark each project's background carries.

Run:  python preview/make-marks.py   (from the mod folder; needs Pillow, numpy
and opencv-python)

Every mark is a line drawing: paths and circles, nothing else. The app's
background drawing "runs no script and loads nothing", and a picture placed
inside it, even one written into the drawing itself, counts as something to
load: two logos that went in as pictures never showed (measured 2026-11-15),
while a browser preview of the same drawing showed them. So a project's own
logo, read from its repository under PROJECTS_DIR (set the PROJECTS_ROOT
environment variable; the default is ~/projects), is traced here into filled
outlines (traced_mark), and other marks are drawn here outright. The three
example projects in register.ts use drawn marks: the hub (picked by the user on
2026-12-06 from preview/accents.mjs's comparison), the rising chevrons from the
same comparison, and a shield. Each mark is SVG markup in a box of its own width
and height; register.ts places and fades it, and the whole background stays
under the 131,072-character limit for one drawing.
"""

import json
import math
import os
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Where the projects live, for traced logos: $PROJECTS_ROOT, else ~/projects.
PROJECTS_DIR = Path(os.environ.get("PROJECTS_ROOT") or Path.home() / "projects")
OUT = Path(__file__).resolve().parent.parent / "hooks" / "marks.ts"

# Tracing. The logo is enlarged before its edge is followed, so the outline runs
# between the original's pixels and not around each one.
ENLARGE = 4
# How far an outline may stray from the logo's edge, and the smallest patch kept,
# both in the mark's own units (its box is `width` wide).
STRAY = 0.2
SMALLEST = 0.6


def color_centres(pixels: np.ndarray, count: int) -> np.ndarray:
    """`count` colors that `pixels` (rows of red, green, blue) gather around, the same on every run."""
    by_brightness = pixels[np.argsort(pixels.sum(axis=1), kind="stable")]
    centres = np.array([by_brightness[int((i + 0.5) * len(by_brightness) / count)] for i in range(count)], dtype=np.float64)
    for _ in range(30):
        nearest = ((pixels[:, None, :] - centres[None, :, :]) ** 2).sum(axis=2).argmin(axis=1)
        settled = np.array([pixels[nearest == i].mean(axis=0) if (nearest == i).any() else centres[i] for i in range(count)])
        if np.allclose(settled, centres):
            break
        centres = settled
    return centres


def number(value: float) -> str:
    """A coordinate to one decimal place, without a trailing `.0`."""
    return f"{value:.1f}".rstrip("0").rstrip(".")


def traced_mark(path: Path, width: int, colors: int) -> dict:
    """A logo image traced into one filled outline per color, in a box `width` wide."""
    image = np.array(Image.open(path).convert("RGBA"))
    source_height, source_width = image.shape[:2]
    height = round(source_height * width / source_width)
    rgb = image[..., :3].astype(np.float64)
    alpha = image[..., 3]
    centres = color_centres(rgb[alpha >= 128], colors)
    nearest = ((rgb[..., None, :] - centres[None, None, :, :]) ** 2).sum(axis=3).argmin(axis=2)
    unit = width / (source_width * ENLARGE)
    paths = []
    for index, centre in enumerate(centres):
        # This color's share of the logo, enlarged, then cut at half coverage.
        share = np.where(nearest == index, alpha, 0).astype(np.uint8)
        enlarged = cv2.resize(share, (source_width * ENLARGE, source_height * ENLARGE), interpolation=cv2.INTER_CUBIC)
        solid = (enlarged >= 128).astype(np.uint8)
        outlines, _ = cv2.findContours(solid, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        pieces = []
        for outline in outlines:
            if cv2.contourArea(outline) * unit * unit < SMALLEST:
                continue
            points = cv2.approxPolyDP(outline, STRAY / unit, True).reshape(-1, 2)
            if len(points) < 3:
                continue
            pieces.append("M" + "L".join(f"{number(x * unit)} {number(y * unit)}" for x, y in points) + "Z")
        fill = "#" + "".join(f"{round(channel):02x}" for channel in centre)
        # evenodd: an outline inside another is a gap in it (the lines in a petal).
        paths.append(f'<path fill="{fill}" fill-rule="evenodd" d="{"".join(pieces)}"/>')
    return {"width": width, "height": height, "inner": "".join(paths)}


def hub_mark(bright: str, middle: str, dim: str) -> dict:
    """The central tooling repo: one bright centre wired to five rings inside a thin circle.

    The repository every project leans on. Picked by the user on 2026-12-06 from
    four new marks (preview/accents.mjs draws them), in place of an eye in a triangle.
    """

    def at(radius: float, degrees: float) -> tuple[str, str]:
        angle = math.radians(degrees)
        return two_places(32 + radius * math.cos(angle)), two_places(32 + radius * math.sin(angle))

    parts = [f'<circle cx="32" cy="32" r="29.5" fill="none" stroke="{dim}" stroke-width="1.4"/>']
    for spoke in range(5):
        degrees = -90 + spoke * 72
        (x1, y1), (x2, y2), (cx, cy) = at(10, degrees), at(16.2, degrees), at(21, degrees)
        parts.append(f'<path d="M{x1} {y1}L{x2} {y2}" stroke="{middle}" stroke-width="2.4" stroke-linecap="round"/>')
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="4.6" fill="none" stroke="{middle}" stroke-width="2.4"/>')
    parts.append(f'<circle cx="32" cy="32" r="6.8" fill="{bright}"/>')
    return {"width": 64, "height": 64, "inner": "".join(parts)}


def chevrons_mark(bright: str, middle: str, dim: str) -> dict:
    """Three stacked chevrons, brightest on top: the 'Rising chevrons' candidate of
    preview/accents.mjs, drawn the same way."""

    def chevron(y: int) -> str:
        return f"M8 {y + 14}L32 {y}L56 {y + 14}V{y + 23}L32 {y + 9}L8 {y + 23}Z"

    return {
        "width": 64,
        "height": 64,
        "inner": (
            '<g stroke-linejoin="round" stroke-width="2.2">'
            f'<path d="{chevron(38)}" fill="{dim}" stroke="{dim}"/>'
            f'<path d="{chevron(21)}" fill="{middle}" stroke="{middle}"/>'
            f'<path d="{chevron(4)}" fill="{bright}" stroke="{bright}"/>'
            "</g>"
        ),
    }


def shield_mark(bright: str, middle: str, dim: str) -> dict:
    """A shield with a keyhole: an example mark for a project that guards sensitive data."""
    return {
        "width": 64,
        "height": 64,
        "inner": (
            f'<path d="M32 12L49 18V30Q49 44 32 52Q15 44 15 30V18Z" fill="{dim}" fill-opacity="0.35"/>'
            f'<path d="M32 5L55 13V30Q55 49 32 59Q9 49 9 30V13Z" fill="none" stroke="{middle}" '
            'stroke-width="2.4" stroke-linejoin="round"/>'
            f'<circle cx="32" cy="28" r="5.5" fill="{bright}"/>'
            f'<path d="M29.6 31H34.4L36 43H28Z" fill="{bright}"/>'
        ),
    }


def two_places(value: float) -> str:
    """A coordinate to two decimal places, without trailing zeros (as the preview writes it)."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


MARKS = {
    # Keyed by each project's `name` in register.ts. A project's own logo can be
    # traced instead of drawn, from a PNG with transparency in its repository, e.g.
    #   "Website": traced_mark(PROJECTS_DIR / "website-main/public/logo-mark.png", 200, 2),
    # (box width 200, two colors). The three examples below are drawn.
    # The central tooling repo, which the other projects lean on: a hub, in three
    # tones of its orange (OKLCH L 0.80, 0.67, 0.55 at hue 50).
    "Dev tools": hub_mark("#ffa46e", "#d47b46", "#a45c31"),
    # A website project: rising chevrons in three tones of its purple
    # (OKLCH L 0.80, 0.67, 0.55 at hue 315).
    "Website": chevrons_mark("#dda4f7", "#b37bcc", "#8a5c9d"),
    # A project that handles sensitive personal data: a shield, in three tones of
    # its blue (OKLCH L 0.82, 0.68, 0.52 at hue 240).
    "Records app": shield_mark("#86cdff", "#51a1d5", "#27709c"),
}

HEADER = [
    "// Generated by preview/make-marks.py: do not edit by hand; run it again.",
    "// Each project's corner mark: SVG markup in a width x height box.",
]
OUT.with_suffix(".js").write_text(
    "\n".join([*HEADER, f"export const MARKS = {json.dumps(MARKS, indent=2)}", ""]),
    encoding="utf-8",
    newline="\n",
)
OUT.with_suffix(".d.ts").write_text(
    "\n".join(
        [
            *HEADER,
            "export type Mark = { width: number; height: number; inner: string }",
            "export declare const MARKS: Readonly<Record<string, Mark>>",
            "",
        ]
    ),
    encoding="utf-8",
    newline="\n",
)
OUT = OUT.with_suffix(".js")
for name, mark in MARKS.items():
    print(f"{name}: {mark['width']}x{mark['height']}, {len(mark['inner'])} characters")
print(f"wrote {OUT}")
