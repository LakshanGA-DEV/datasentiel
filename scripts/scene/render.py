"""Paint the landscape behind the DataSentinel interface.

    pip install numpy opencv-python-headless cairocffi pillow
    python scripts/scene/render.py

The artwork is original and fully procedural: ridges and clouds come from
fractal noise, trees from recursive branching, blossom from tens of thousands
of single petals. The random seed is fixed, so the output is reproducible.
"""

from __future__ import annotations

import itertools
import math
import sys
from pathlib import Path

import cairocffi as cairo
import cv2
import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parents[2] / "frontend" / "public" / "scene"
W, H = 2560, 1120
HORIZON = 700
SUN = (1735, 290)
SUN_R = 78
PORTAL = (1640, 470, 440, 505)  # centre x, centre y, radius x, radius y
rng = np.random.default_rng(20261223)


def rgb(text: str) -> np.ndarray:
    return np.array([int(text[i : i + 2], 16) for i in (1, 3, 5)], np.float32) / 255


def noise(w: int, h: int, sx: float, sy: float, octaves: int = 5) -> np.ndarray:
    """Fractal value noise in 0..1. sx and sy are the coarsest cell sizes."""
    total, amplitude, result = 0.0, 1.0, np.zeros((h, w), np.float32)
    for _ in range(octaves):
        grid = rng.random((max(2, int(h / sy) + 3), max(2, int(w / sx) + 3))).astype(np.float32)
        result += amplitude * cv2.resize(grid, (w, h), interpolation=cv2.INTER_CUBIC)
        total += amplitude
        amplitude *= 0.5
        sx, sy = max(2, sx / 2), max(2, sy / 2)
    result /= total
    low, high = np.percentile(result, [1, 99])
    return np.clip((result - low) / (high - low), 0, 1)


def ramp(position: np.ndarray, stops: list[tuple[float, str]]) -> np.ndarray:
    xs = [s[0] for s in stops]
    colours = np.stack([rgb(s[1]) for s in stops])
    return np.stack([np.interp(position, xs, colours[:, i]) for i in range(3)], -1).astype(np.float32)


def blend(base: np.ndarray, colour: np.ndarray, alpha: np.ndarray) -> None:
    base += (colour - base) * alpha[..., None]


def screen(base: np.ndarray, colour: np.ndarray, alpha: np.ndarray) -> None:
    np.subtract(1, (1 - base) * (1 - colour * alpha[..., None]), out=base)


def blur(image: np.ndarray, sigma: float) -> np.ndarray:
    """Wide blurs are computed at quarter size."""
    if sigma < 8:
        return cv2.GaussianBlur(image, (0, 0), sigma)
    h, w = image.shape[:2]
    small = cv2.resize(image, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(small, (0, 0), sigma / 4), (w, h), interpolation=cv2.INTER_LINEAR)


yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
sun_distance = np.hypot(xx - SUN[0], (yy - SUN[1]) * 1.15)


# ---------------------------------------------------------------- background


def paint_sky() -> np.ndarray:
    sky = ramp(
        yy[:, 0] / HORIZON,
        [(0, "#160b2c"), (0.25, "#2f1455"), (0.5, "#6a2c86"), (0.72, "#b8508f"), (0.88, "#f2836f"), (1, "#ffbd7c")],
    )[:, None, :].repeat(W, 1)
    # Cooler and darker away from the sun.
    away = np.clip(np.abs(xx - SUN[0]) / 1700, 0, 1) ** 1.3
    blend(sky, rgb("#24103f"), away * 0.72)
    screen(sky, rgb("#ff9a62"), np.exp(-((sun_distance / 380) ** 2)) * 0.6)
    screen(sky, rgb("#d95fb0"), np.exp(-((sun_distance / 900) ** 2)) * 0.35)

    clouds = noise(W, H, 900, 130, 6)
    body = np.clip((clouds - 0.52) * 3.2, 0, 1) * np.clip(1.15 - yy / HORIZON, 0, 1)
    lit = np.clip(np.roll(clouds, 14, 0) - clouds + 0.02, 0, 0.12) / 0.12
    warm = np.exp(-((sun_distance / 760) ** 2))[..., None]
    tint = rgb("#5c2a80") * (1 - warm) + rgb("#ff9f86") * warm
    blend(sky, tint, body * 0.5)
    screen(sky, rgb("#ffc6a0"), lit * body * (0.15 + 0.6 * warm[..., 0]))

    for _ in range(420):
        x, y = rng.integers(0, W), int(rng.beta(1.1, 3) * HORIZON * 0.75)
        strength = rng.random() ** 3 * min(1.0, sun_distance[y, x] / 900)
        cv2.circle(sky, (int(x), y), 1 if rng.random() < 0.9 else 2, (sky[y, x] + strength).clip(0, 1).tolist(), -1, cv2.LINE_AA)

    halo = np.exp(-np.clip(sun_distance - SUN_R, 0, None) / 60)
    screen(sky, rgb("#ffc27a"), halo * 0.7)
    disc = np.clip((SUN_R - np.hypot(xx - SUN[0], yy - SUN[1])) + 0.5, 0, 1)
    face = ramp((yy[:, 0] - SUN[1] + SUN_R) / (2 * SUN_R), [(0, "#fff3cf"), (0.6, "#ffdf9c"), (1, "#ffbf74")])[:, None, :]
    blend(sky, face, disc)
    return sky


def ridge(base: float, height: float, cell: float, rough: int = 8) -> np.ndarray:
    line = noise(W, 4, cell, 4, rough)[1]
    return base - height * line


def paint_ridges(image: np.ndarray) -> None:
    layers = [
        (HORIZON - 70, 250, 620, "#a4528f", "#e88a8c", 0.62),
        (HORIZON - 40, 215, 470, "#6f3580", "#bf6390", 0.5),
        (HORIZON - 10, 175, 380, "#4a2468", "#8a4585", 0.42),
        (HORIZON + 8, 120, 300, "#301650", "#5b2c70", 0.35),
    ]
    for base, height, cell, dark, foot, rim in layers:
        line = ridge(base, height, cell)
        depth = yy - line[None, :]
        inside = np.clip(depth + 0.5, 0, 1)
        down = np.clip(depth / (height * 1.1), 0, 1)[..., None]
        colour = rgb(dark) * (1 - down) + rgb(foot) * down
        # Faces turned towards the sun catch light.
        slope = np.gradient(cv2.GaussianBlur(line[None, :], (0, 0), 28)[0])
        facing = np.clip(slope * np.tanh((xx[0] - SUN[0]) / 320) * 2.2 + 0.2, 0, 1)
        folds = noise(W, H, 170, 110, 6)
        light = facing[None, :] * np.exp(-np.clip(depth, 0, None) / 60) * (0.15 + 1.1 * folds)
        light *= np.exp(-((xx - SUN[0]) / 1300) ** 2) * rim
        colour = colour + (rgb("#ffb48a") - colour) * np.clip(light, 0, 1)[..., None]
        colour = colour * (0.88 + 0.24 * folds[..., None])
        blend(image, colour.clip(0, 1), inside)
        fog = np.exp(-(((yy - base - 25) / 60) ** 2)) * (0.35 + 0.65 * noise(W, H, 700, 90, 4))
        screen(image, rgb("#d9789d"), fog * 0.42 * np.exp(-((xx - SUN[0]) / 1500) ** 2))


def paint_city(image: np.ndarray) -> None:
    """Slender lit towers far away, half lost in the haze."""
    for x, tall in [(1448, 110), (1474, 160), (1497, 92), (1822, 98), (1846, 140), (1868, 78)]:
        top = HORIZON - 72 - tall
        for y in range(top, HORIZON - 50):
            half = 1.5 + 5 * ((y - top) / tall) ** 1.6
            image[y, int(x - half) : int(x + half)] = image[y, int(x - half) : int(x + half)] * 0.45 + rgb("#4c2470") * 0.55
        for _ in range(tall // 9):
            y = int(rng.integers(top + 12, HORIZON - 56))
            image[y : y + 2, x - 1 : x + 1] = rgb("#ffe0a0")
        cv2.circle(image, (x, top), 2, rgb("#fff1c8").tolist(), -1, cv2.LINE_AA)


def cliff_mask(points: list[tuple[float, float]], jag: float) -> np.ndarray:
    """A polygon with an eroded edge."""
    mask = np.zeros((H, W), np.uint8)
    cv2.fillPoly(mask, [np.array(points, np.int32)], 255)
    dx = ((noise(W, H, 90, 60, 5) - 0.5) * jag).astype(np.float32)
    dy = ((noise(W, H, 60, 90, 5) - 0.5) * jag).astype(np.float32)
    warped = cv2.remap(mask, xx + dx, yy + dy, cv2.INTER_LINEAR)
    return cv2.GaussianBlur(warped, (0, 0), 0.8).astype(np.float32) / 255


def paint_cliff(image: np.ndarray, points: list[tuple[float, float]], dark: str, light: str, jag: float) -> np.ndarray:
    mask = cliff_mask(points, jag)
    strata = noise(W, H, 26, 210, 5) * 0.65 + noise(W, H, 150, 34, 4) * 0.35
    relief = np.clip((strata - cv2.GaussianBlur(np.roll(strata, 5, 1), (0, 0), 3)) * 4 + 0.35, 0, 1)
    colour = rgb(dark) * (1 - relief[..., None]) + rgb(light) * relief[..., None]
    # Light the edges that face the sun.
    edge = np.clip(mask - np.roll(np.roll(blur(mask, 6), 7, 1), 5, 0), 0, 1) * mask
    colour = colour + (rgb("#ff9d86") - colour) * (edge * 0.75)[..., None]
    top = np.clip(1 - (yy - 330) / 420, 0, 1)
    moss = np.clip((noise(W, H, 70, 50, 4) - 0.55) * 4, 0, 1) * edge
    colour = colour + (rgb("#c04a9a") - colour) * (moss * top * 0.8)[..., None]
    blend(image, colour.clip(0, 1), mask)
    return mask


def paint_fall(image: np.ndarray, x: float, top: float, bottom: float, width: float, spread: float = 1.35) -> None:
    t = np.clip((yy - top) / (bottom - top), 0, 1)
    centre = x + 7 * np.sin(t * 5 + x) + (noise(W, H, 60, 260, 3) - 0.5) * 10
    half = width / 2 * (1 + (spread - 1) * t)
    across = (xx - centre) / half
    inside = np.clip((1 - np.abs(across)) * 5, 0, 1) * (yy >= top) * (yy <= bottom + 6)
    streak = noise(W, H, 7, 330, 4)
    # Bend the streaks a little so the water looks heavy.
    strength = np.clip(0.32 + 0.95 * streak - 0.25 * np.abs(across), 0, 1)
    colour = rgb("#8e6fd8") * (1 - strength[..., None]) + rgb("#fdf1ff") * strength[..., None]
    blend(image, colour, inside * (0.5 + 0.5 * strength))
    mist = np.exp(-(((xx - x) / (width * 1.5)) ** 2) - ((yy - bottom) / 42) ** 2)
    screen(image, rgb("#e9c9ff"), mist * 0.85)
    glow = np.exp(-(((xx - x) / (width * 2.6)) ** 2) - ((yy - (top + bottom) / 2) / (bottom - top)) ** 2 * 1.6)
    screen(image, rgb("#a06cff"), glow * 0.14)


def paint_portal(image: np.ndarray) -> None:
    """An open ring of worked metal, wider at one side, standing in the lake."""
    cx, cy, rx, ry = PORTAL
    angle = np.arctan2((yy - cy) / ry, (xx - cx) / rx)
    radius = np.hypot((xx - cx) / rx, (yy - cy) / ry)
    thickness = 0.058 + 0.022 * np.cos(angle - math.pi)
    across = (radius - 1) / thickness
    inside = np.clip((1 - np.abs(across)) * thickness * rx / 1.6, 0, 1)
    # Lit from the sun, violet in the shade.
    toward = np.cos(angle - math.atan2(SUN[1] - cy, SUN[0] - cx))
    metal = ramp(np.clip(toward * 0.5 + 0.5, 0, 1).ravel(), [(0, "#5a2aa0"), (0.45, "#a04bb0"), (0.75, "#ed945c"), (1, "#ffe0a6")])
    metal = metal.reshape(H, W, 3)
    bevel = np.exp(-(((across + 0.45) / 0.22) ** 2)) * 0.75 + np.exp(-(((across - 0.72) / 0.12) ** 2)) * 0.5
    groove = np.exp(-(((across - 0.15) / 0.07) ** 2)) * 0.6 + np.exp(-(((across - 0.4) / 0.05) ** 2)) * 0.35
    notches = (np.abs(((angle / (2 * math.pi) * 72) % 1) - 0.5) < 0.035) * (np.abs(across - 0.28) < 0.08)
    colour = metal * (0.55 + 0.35 * noise(W, H, 40, 40, 4)[..., None])
    colour = colour + (rgb("#fff0cf") - colour) * (bevel * (0.35 + 0.55 * np.clip(toward, 0, 1)))[..., None]
    colour = colour * (1 - groove[..., None] * 0.55) * (1 - notches[..., None] * 0.35)
    inner = np.exp(-(((radius - 0.925) / 0.012) ** 2))
    halo = np.exp(-(((radius - 1) / 0.12) ** 2))
    screen(image, rgb("#c65fd0"), halo * 0.34)
    blend(image, colour.clip(0, 1), inside)
    screen(image, rgb("#ffcf8d"), inner * 0.6)


def paint_water(image: np.ndarray) -> None:
    """Mirror the scene above the horizon with ripples that grow towards us."""
    depth = np.clip((yy - HORIZON) / (H - HORIZON), 0, 1)
    ripple = noise(W, H, 260, 9, 4) - 0.5
    fine = noise(W, H, 90, 4, 3) - 0.5
    source_y = HORIZON - (yy - HORIZON) * 1.35 + (ripple * 46 + fine * 16) * depth
    source_x = xx + (ripple * 60 + fine * 24) * depth
    mirror = cv2.remap(image, source_x.astype(np.float32), np.clip(source_y, 0, HORIZON - 2).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    mirror = mirror * (0.8 - 0.42 * depth[..., None]) + rgb("#2a1248") * (0.12 + 0.3 * depth[..., None])
    water = yy >= HORIZON
    image[water] = mirror[water]
    path = np.exp(-(((xx - SUN[0] - ripple * 260) / (70 + 210 * depth)) ** 2))
    glint = np.clip((noise(W, H, 70, 5, 3) - 0.58) * 4, 0, 1)
    screen(image, rgb("#ffcb8c"), path * glint * water * (0.95 - 0.4 * depth))
    shimmer = np.clip((noise(W, H, 120, 4, 3) - 0.72) * 4, 0, 1) * water
    screen(image, rgb("#c58bff"), shimmer * 0.3)
    shore = np.exp(-(((yy - HORIZON) / 10) ** 2)) * (0.5 + 0.5 * noise(W, H, 300, 20, 3))
    screen(image, rgb("#ffc4b0"), shore * 0.38)


# --------------------------------------------------------------- foreground


class Layer:
    """A transparent cairo canvas."""

    def __init__(self, w: int, h: int) -> None:
        self.w, self.h = w, h
        self.surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        self.ink = cairo.Context(self.surface)
        self.ink.set_line_cap(cairo.LINE_CAP_ROUND)

    def pixels(self) -> np.ndarray:
        """Straight-alpha RGBA in 0..1."""
        data = np.frombuffer(self.surface.get_data(), np.uint8).reshape(self.h, self.w, 4).astype(np.float32) / 255
        alpha = data[..., 3:]
        colour = np.where(alpha > 0, data[..., 2::-1] / np.maximum(alpha, 1e-4), 0)
        return np.concatenate([colour, alpha], -1)


def grow(layer: Layer, x: float, y: float, angle: float, length: float, width: float, level: int, tips: list, lean: float) -> None:
    """Draw one limb as short tapering strokes, then branch."""
    steps = max(4, int(length / 9))
    bend = rng.normal(0, 0.012)
    for i in range(steps):
        taper = width * (1 - 0.42 * i / steps)
        nx, ny = x + math.cos(angle) * length / steps, y + math.sin(angle) * length / steps
        shade = rng.uniform(0.8, 1.15)
        layer.ink.set_line_width(taper)
        layer.ink.set_source_rgb(0.115 * shade, 0.05 * shade, 0.15 * shade)
        layer.ink.move_to(x, y)
        layer.ink.line_to(nx, ny)
        layer.ink.stroke()
        if taper > 3:  # Warm light along the side that faces the sun.
            layer.ink.set_line_width(max(0.8, taper * 0.2))
            layer.ink.set_source_rgba(0.93, 0.5, 0.42, 0.5 * rng.random())
            ox, oy = -math.sin(angle) * taper * 0.36 * lean, math.cos(angle) * taper * 0.36 * lean
            layer.ink.move_to(x - ox, y - oy)
            layer.ink.line_to(nx - ox, ny - oy)
            layer.ink.stroke()
        x, y = nx, ny
        angle += bend + rng.normal(0, 0.032)
        if level <= 3 and rng.random() < 0.3:
            tips.append((x, y, 0.6))
    if level == 0:
        tips.append((x, y, 1.0))
        return
    for turn in rng.permutation([-1, 1, 0.25])[: 3 if level > 2 else 2]:
        spread = rng.uniform(0.32, 0.72) * turn
        # Boughs reach outwards and settle towards the horizontal.
        settle = 0.1 * math.sin(2 * (angle + math.pi / 2))
        grow(layer, x, y, angle + spread + settle, length * rng.uniform(0.66, 0.84), width * rng.uniform(0.5, 0.64), level - 1, tips, lean)


PETALS = ["#4a1244", "#7a1f63", "#b0357f", "#d9539b", "#ef7db5", "#ffb0d2", "#ffdcea"]


def blossom(layer: Layer, tips: list, per_tip: int, size: float, radius: float, sun_x: float) -> None:
    """Cover the twigs with petals: shade below and behind, light above and in front."""
    colours = np.stack([rgb(c) for c in PETALS])
    ink = layer.ink
    # Upper clusters first: the lit top of a lower cluster then overlaps the
    # shaded underside of the one above, which gives the crown its depth.
    for x, y, weight in sorted(tips, key=lambda tip: tip[1] + rng.normal(0, 14)):
        points = []
        count = int(per_tip * weight)
        r = radius * rng.uniform(0.6, 1.25) * (0.7 + 0.3 * weight)
        for _ in range(count):
            a, d = rng.uniform(0, 2 * math.pi), r * math.sqrt(rng.random())
            px, py = math.cos(a) * d * 1.25, math.sin(a) * d * 0.72
            height = -py / (r * 0.72)
            side = px / (r * 1.25) * (1 if sun_x > x else -1)
            tone = 0.37 + 0.33 * height + 0.13 * side + rng.normal(0, 0.12)
            points.append((tone, x + px, y + py))
        points.sort()
        for tone, x, y in points:
            level = min(max(tone, 0), 0.999) * (len(PETALS) - 1)
            i = int(level)
            c = colours[i] + (colours[i + 1] - colours[i]) * (level - i)
            ink.set_source_rgba(float(c[0]), float(c[1]), float(c[2]), 0.93)
            s = size * rng.uniform(0.6, 1.4)
            ink.save()
            ink.translate(x, y)
            ink.rotate(rng.uniform(0, math.pi))
            ink.scale(s, s * rng.uniform(0.45, 0.85))
            ink.arc(0, 0, 1, 0, 2 * math.pi)
            ink.restore()
            ink.fill()


def ledge(layer: Layer, points: list[tuple[float, float]], jag: float, rim: str = "#ff9a78") -> None:
    """A rocky bank with a lit edge, tufts of grass and fallen petals."""
    outline = []
    for (x0, y0), (x1, y1) in itertools.pairwise(points):
        n = max(2, int(math.hypot(x1 - x0, y1 - y0) / 16))
        for i in range(n):
            t = i / n
            outline.append((x0 + (x1 - x0) * t + rng.normal(0, jag * 0.3), y0 + (y1 - y0) * t + rng.normal(0, jag)))
    outline.append(points[-1])
    ink = layer.ink
    ink.move_to(*outline[0])
    for p in outline[1:]:
        ink.line_to(*p)
    ink.line_to(points[-1][0], layer.h + 10)
    ink.line_to(points[0][0], layer.h + 10)
    ink.close_path()
    shade = cairo.LinearGradient(0, min(p[1] for p in points), 0, layer.h)
    shade.add_color_stop_rgb(0, 0.17, 0.07, 0.2)
    shade.add_color_stop_rgb(0.5, 0.09, 0.04, 0.13)
    shade.add_color_stop_rgb(1, 0.06, 0.03, 0.1)
    ink.set_source(shade)
    ink.fill_preserve()
    ink.save()
    ink.clip()
    top = min(p[1] for p in points)
    for _ in range(int(layer.w * 0.9)):  # Facets.
        x, y = rng.uniform(points[0][0], points[-1][0]), rng.uniform(top, layer.h)
        w, h = rng.uniform(10, 70), rng.uniform(3, 16)
        ink.set_source_rgba(*(float(v) for v in rgb(rng.choice(["#5b2a5e", "#3a1a48", "#7c3560", "#160a22"]))), 0.16)
        ink.move_to(x, y)
        ink.line_to(x + w, y + rng.uniform(-6, 6))
        ink.line_to(x + w * 0.7, y + h)
        ink.close_path()
        ink.fill()
    ink.restore()
    colour = [float(v) for v in rgb(rim)]
    for (x0, y0), (x1, y1) in itertools.pairwise(outline):
        ink.set_source_rgba(*colour, float(rng.uniform(0.25, 0.8)))
        ink.set_line_width(rng.uniform(0.8, 2.6))
        ink.move_to(x0, y0)
        ink.line_to(x1, y1)
        ink.stroke()
    for x, y in outline:
        for _ in range(3):
            gx, tall = x + rng.normal(0, 9), rng.uniform(5, 22)
            ink.set_line_width(rng.uniform(0.7, 1.6))
            ink.set_source_rgba(*(float(v) for v in rgb(rng.choice(["#2a1038", "#6a2a66", "#b9568a"]))), 0.9)
            ink.move_to(gx, y + 3)
            ink.curve_to(gx, y - tall * 0.5, gx + rng.normal(0, 5), y - tall * 0.8, gx + rng.normal(0, 9), y - tall)
            ink.stroke()
        if rng.random() < 0.8:
            for _ in range(5):
                ink.set_source_rgba(*(float(v) for v in rgb(rng.choice(PETALS[2:6]))), 0.85)
                ink.arc(x + rng.normal(0, 12), y + rng.uniform(0, 16), rng.uniform(1, 2.6), 0, 2 * math.pi)
                ink.fill()


def finish(pixels: np.ndarray, glow: float = 0.05) -> np.ndarray:
    """Give a foreground layer a faint bloom without lighting the empty area."""
    colour, alpha = pixels[..., :3], pixels[..., 3:]
    bright = blur(np.clip(colour * alpha - 0.62, 0, 1), 14)
    return np.concatenate([np.clip(colour + bright * glow * 6, 0, 1), alpha], -1)


def save(pixels: np.ndarray, name: str, quality: int, size: tuple[int, int] | None = None) -> None:
    data = (np.clip(pixels, 0, 1) * 255 + rng.random(pixels.shape[:2])[..., None] * 0.9).astype(np.uint8)
    image = Image.fromarray(data, "RGBA" if pixels.shape[2] == 4 else "RGB")
    if size:
        image = image.resize(size, Image.Resampling.LANCZOS)
    OUT.mkdir(parents=True, exist_ok=True)
    image.save(OUT / name, "WEBP", quality=quality, method=6)
    print(f"{name}: {image.size[0]}x{image.size[1]}, {(OUT / name).stat().st_size // 1024} KB")


def background() -> np.ndarray:
    image = paint_sky()
    paint_ridges(image)
    paint_city(image)
    back = [(1870, 735), (1915, 560), (1985, 440), (2090, 372), (2240, 335), (2700, 270), (2700, 735)]
    paint_cliff(image, back, "#331650", "#84458c", 46)
    paint_fall(image, 2052, 402, 694, 58)
    paint_fall(image, 2150, 362, 684, 32)
    near = [(2190, 745), (2240, 570), (2320, 450), (2430, 372), (2700, 310), (2700, 745)]
    paint_cliff(image, near, "#1d0c33", "#5d2c70", 56)
    paint_fall(image, 2385, 408, 704, 88)
    left = [(-200, 740), (-200, 430), (60, 455), (220, 540), (360, 610), (520, 680), (600, 740)]
    paint_cliff(image, left, "#2a1246", "#6a3580", 60)
    paint_portal(image)
    paint_water(image)
    haze = np.exp(-(((yy - HORIZON + 8) / 46) ** 2)) * (0.3 + 0.7 * noise(W, H, 800, 60, 4))
    screen(image, rgb("#e78fb0"), haze * 0.36)
    bloom = blur(np.clip(image - 0.72, 0, 1), 34)
    # Screen instead of adding, so that the sun keeps its warm white.
    np.subtract(1, (1 - image.clip(0, 1)) * (1 - (bloom * 0.8).clip(0, 1)), out=image)
    shade = np.clip((yy - 900) / 240, 0, 1) * 0.6 + np.clip((420 - xx) / 900, 0, 1) * 0.3
    blend(image, rgb("#120b1b"), shade)
    return image


def foreground() -> np.ndarray:
    layer = Layer(W, H)
    ledge(layer, [(860, 1130), (930, 985), (1040, 905), (1190, 880), (1340, 900), (1440, 975), (1500, 1130)], 5)
    tips: list = []
    grow(layer, 1165, 905, -1.78, 170, 56, 6, tips, 1)
    grow(layer, 1190, 905, -1.0, 118, 34, 5, tips, 1)
    blossom(layer, tips, 30, 3.7, 27, SUN[0])
    ledge(layer, [(2010, 1130), (2110, 1030), (2250, 985), (2420, 955), (2580, 940), (2580, 1130)], 5)
    tips = []
    grow(layer, 2330, 980, -1.95, 112, 38, 5, tips, -1)
    grow(layer, 2362, 980, -1.15, 112, 34, 5, tips, -1)
    blossom(layer, tips, 34, 3.6, 26, SUN[0])
    for _ in range(150):  # Petals on the wind.
        x, y = rng.uniform(700, W), rng.uniform(200, 1000)
        s = rng.uniform(2, 6.5)
        layer.ink.save()
        layer.ink.translate(x, y)
        layer.ink.rotate(rng.uniform(0, math.pi))
        layer.ink.scale(s, s * 0.5)
        layer.ink.set_source_rgba(*(float(v) for v in rgb(rng.choice(PETALS[3:]))), float(rng.uniform(0.4, 0.95)))
        layer.ink.arc(0, 0, 1, 0, 2 * math.pi)
        layer.ink.restore()
        layer.ink.fill()
    return finish(layer.pixels())


def bough() -> np.ndarray:
    """A blossoming bough that hangs into a top-left corner."""
    layer = Layer(720, 520)
    tips: list = []
    grow(layer, -30, 70, -0.02, 185, 24, 5, tips, 1)
    grow(layer, -30, 40, 0.75, 120, 18, 4, tips, 1)
    blossom(layer, tips, 34, 4.4, 28, 900)
    return finish(layer.pixels())


def bank() -> np.ndarray:
    """A rocky bank with a blossoming shrub for a bottom-left corner."""
    layer = Layer(900, 620)
    tips: list = []
    grow(layer, 70, 420, -1.35, 105, 24, 5, tips, 1)
    grow(layer, 95, 425, -0.75, 85, 17, 4, tips, 1)
    blossom(layer, tips, 34, 4.2, 26, 1200)
    ledge(layer, [(-10, 400), (160, 392), (330, 420), (470, 470), (560, 545), (640, 640)], 4)
    return finish(layer.pixels())


def main() -> None:
    only = set(sys.argv[1:])
    back = background()
    if not only or "back" in only:
        save(back, "landscape.webp", 84)
        save(back[:, 1080:2200], "landscape-small.webp", 78, (900, 900))
    front = foreground()
    save(front, "foreground.webp", 82)
    save(front[:, 1080:2200], "foreground-small.webp", 78, (900, 900))
    save(bough(), "bough.webp", 82)
    save(bank(), "bank.webp", 82)


if __name__ == "__main__":
    main()
