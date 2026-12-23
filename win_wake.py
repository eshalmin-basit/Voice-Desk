"""The wake-up on Windows: light rises in waves up the sides of every screen and flows into Leo's capsule, breathing as it goes.

The same light as on a Mac (mac_wake.py), with the same timing. It is drawn in see-through strips along the edges, above every
window, ignores clicks, reads nothing, and closes itself after under five seconds. When animations are turned off in Windows,
the edge only fades in and out.
"""
import ctypes
import math
import threading
import time
from ctypes import wintypes
import numpy as np
from win_layer import Layer, bytes_of, calm, rgb

MINT, CYAN, VIOLET = rgb('#5dffb0'), rgb('#3fd6ff'), rgb('#8a6bff')
SECONDS = 4.6
FLOWS = (0.3, 2.2)  # When each streak of light leaves the bottom corners.
LAG, TRAVEL = 0.28, 1.5
ARRIVALS = tuple(start + TRAVEL for start in FLOWS)  # When the capsule takes the light in: see Pill.flash.
DEEP = 64  # How far the light reaches in from the edge.
COARSE = 2  # Light is soft, so it is worked out for every other pixel and smoothed. That is four times as fast.
_showing = []


def screens():
    """(left, top, right, bottom) of every display."""
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wintypes.RECT), ctypes.c_void_p)
    def visit(_, __, box, ___):
        found.append((box[0].left, box[0].top, box[0].right, box[0].bottom))
        return True
    ctypes.windll.user32.EnumDisplayMonitors(None, None, visit, 0)
    return found


def ease(share):
    share = min(1.0, max(0.0, share))
    return share * share * (3 - 2 * share)


def follow(now, times, values):
    """A value that glides from one point in time to the next."""
    for start, end, a, b in zip(times, times[1:], values, values[1:]):
        if now <= end:
            return a + (b - a) * ease((now - start) / (end - start))
    return values[-1]


def streak(now):
    """[(tail, head)] of the light running along its path, both from 0 to 1."""
    found = []
    for start in FLOWS:
        head, tail = ease((now - start) / (TRAVEL - 0.05)), ease((now - start - LAG) / (TRAVEL - LAG * 0.5))
        if 0 < head and tail < 1:
            found.append((tail, head))
    return found


class Screen:
    """The strips along the edges of one display. The left half is worked out, and mirrored for the right."""
    def __init__(self, root, box, leo, scale):
        self.left, self.top, self.right, self.bottom = box
        self.scale = scale
        self.wide, self.tall, deep = self.right - self.left, self.bottom - self.top, round(DEEP * scale)
        inside = leo and self.left <= leo[0][0] <= self.right and self.top <= leo[0][1] <= self.bottom
        self.leo = (leo[0][0] + leo[1][0]/2 - self.left, leo[0][1] + leo[1][1]/2 - self.top) if inside else (self.wide/2, 27*scale)
        self.layers = [Layer(root) for _ in range(4)]  # Left, right, top, bottom.
        self.deep, self.next = deep, None
        # Along each strip and in from the edge, in points.
        step = COARSE / scale
        self.up = self.tall / scale - (np.arange(math.ceil(self.tall / COARSE), dtype='float32') + 0.5)[:, None] * step
        self.into = (np.arange(math.ceil(deep / COARSE), dtype='float32') + 0.5)[None, :] * step
        self.x = (np.arange(math.ceil(self.wide / COARSE), dtype='float32') + 0.5)[None, :] * step
        self.shades = self.mix(self.up * scale / self.tall)
        self.leave = np.clip((DEEP - self.into) / 24, 0, 1)

    @staticmethod
    def mix(share):
        """Violet at the bottom, then cyan, and mint at the top."""
        share = share[..., None]
        return np.where(share < 0.5, VIOLET + (CYAN - VIOLET) * share * 2, CYAN + (MINT - CYAN) * (share - 0.5) * 2)

    def light(self, shade, strength):
        """A colour as see-through light."""
        strength = np.minimum(strength, 1)
        return np.concatenate([shade * strength[..., None], strength[..., None]], axis=2)

    @staticmethod
    def add(first, second):
        return first * (1 - second[..., 3:]) + second

    def edge(self, now, still):
        """The soft glow all round, which breathes in as the light reaches Leo and out in between."""
        first, second = ARRIVALS
        times = [0, first - 0.55, first, first + 0.75, second - 0.3, second, SECONDS]
        breath = 0.45 if still else follow(now, times, [0.15, 0.45, 0.95, 0.3, 0.45, 0.95, 0.25])
        reach = 14 if still else follow(now, times, [9, 13, 24, 12, 14, 26, 10])
        return lambda into: 0.5 * breath * np.exp(-(into / reach)**2) + 0.5 * np.exp(-(into / 1.6)**2)

    def pictures(self, now, still):
        """Work out the four strips for this moment: [(pixels, x, y)]. Runs on its own thread."""
        fade = follow(now, [0, 0.46, SECONDS * 0.86, SECONDS], [0, 1, 1, 0])
        edge, runs = self.edge(now, still), [] if still else streak(now)
        height, half = self.tall / self.scale, self.leo[0] / self.scale
        path = height + half
        into, up = self.into, self.up
        sides = []
        for mirrored in (False, True):
            strip = self.light(self.shades, edge(into) * self.leave * np.ones_like(up))
            if not still:
                high = up / height
                for wavelength, swing, width, glow, seconds, shade, strength in ((240, 7, 1.6, 7, 1.3, MINT + (CYAN - MINT) * high[..., None], high),
                                                                                (170, 4, 1.0, 5, 0.95, VIOLET + (MINT - VIOLET) * high[..., None], high * 0.9)):
                    line = into - 3 - swing * (1 + np.sin((up - now * wavelength / seconds) / wavelength * 2 * math.pi))
                    strip = self.add(strip, self.light(shade, strength * (np.exp(-(line / width)**2) + 0.35 * np.exp(-(line / glow)**2)) * self.leave))
                for tail, head in runs:
                    strip = self.run(strip, up, into, tail * path, head * path, VIOLET if mirrored else MINT, self.leave)
            sides.append(strip)
        top = self.above(now, still, edge, runs, height, half, path)
        below = self.light(VIOLET, (edge(into) * self.leave).T[::-1] * np.ones_like(self.x))
        right, bottom = self.right - self.deep, self.bottom - self.deep
        found = []
        for upright, picture, x, y in zip((True, True, False, False), (sides[0], sides[1][:, ::-1], top, below), (self.left, right, self.left, self.left), (self.top, self.top, self.top, bottom)):
            found.append((self.smooth(picture * fade, upright), x, y))
        return found

    def smooth(self, picture, upright):
        from PIL import Image
        return np.asarray(Image.fromarray(bytes_of(picture)).resize((self.deep, self.tall) if upright else (self.wide, self.deep), Image.BILINEAR))

    def run(self, strip, along, into, tail, head, shade, leave):
        lit = np.clip((along - tail) / 30, 0, 1) * np.clip((head - along) / 8, 0, 1)
        strip = self.add(strip, self.light(shade, lit * (np.exp(-((into - 4) / 2.4)**2) + 0.5 * np.exp(-((into - 4) / 11)**2)) * leave))
        return self.add(strip, self.light(np.ones(3, 'float32'), lit * np.exp(-((into - 4) / 1.1)**2) * leave))

    def above(self, now, still, edge, runs, height, half, path):
        into, leave = self.into.T, self.leave.T
        strip = self.light(MINT, edge(into) * leave * np.ones_like(self.x))
        if still:
            return strip
        # Waves drift in from both corners, always towards Leo.
        away = np.abs(self.x - half)
        share = np.clip(1 - away / max(half, 1), 0, 1)
        line = into - 3 - 5 * (1 + np.sin((away + now * 200 / 1.2) / 200 * 2 * math.pi))
        strip = self.add(strip, self.light(MINT + (CYAN - MINT) * share[..., None], share * 0.9 * (np.exp(-(line / 1.4)**2) + 0.35 * np.exp(-(line / 7)**2)) * leave))
        # The streaks run along the top and curve down into Leo.
        bend = 4 + (self.leo[1] / self.scale - 4) * np.clip(1 - away / 70, 0, 1)**2
        for tail, head in runs:
            along = height + half - away
            for shade, side in ((MINT, self.x <= half), (VIOLET, self.x > half)):
                strip = self.run(strip, np.where(side, along, -1e6), into - bend + 4, tail * path, head * path, shade, leave)
        for arrival in ARRIVALS:  # A soft burst where the light meets Leo.
            burst = follow(now, [0, arrival - 0.12, arrival, arrival + 0.5, SECONDS + 1], [0, 0, 1, 0, 0])
            if burst > 0.01:
                spot = np.exp(-((self.x - half) / 75)**2 - ((into - self.leo[1] / self.scale) / 24)**2)
                strip = self.add(strip, self.light(CYAN, 0.6 * burst * spot * leave))
        return strip

    def close(self):
        for layer in self.layers:
            layer.close()


def play(root, leo=None, scale=1.0):
    """Play on every display. `leo` is the capsule on screen ((x, y), (width, height)), where the light flows in."""
    finish_all()
    show = [Screen(root, box, leo, scale) for box in screens()]
    _showing.extend(show)
    began, still = time.monotonic(), calm()

    def work():
        while (now := time.monotonic() - began) < SECONDS and show[0] in _showing:
            for screen in show:
                screen.next = screen.pictures(now, still)
            time.sleep(0.012)

    def frame():
        if not show or show[0] not in _showing:
            return
        if time.monotonic() - began >= SECONDS:
            finish_all()
            return
        for screen in show:
            pictures, screen.next = screen.next, None
            for layer, picture in zip(screen.layers, pictures or ()):
                layer.draw(*picture)
        root.after(20, frame)
    threading.Thread(target=work, daemon=True).start()
    frame()


def finish_all():
    """Take away any light still on screen. Normally it closes itself."""
    for screen in list(_showing):
        screen.close()
    _showing.clear()
