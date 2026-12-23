"""The capsule at the top of the screen on Windows: Leo's face, which shows what Voice Desk is doing while you use other apps.

It looks and behaves like the one on a Mac (mac_pill.py): two glowing eyes that glide along the top edge while it waits, a
capsule that stretches open with a meter when it hears you, and a green or red edge when a command is done or goes wrong. A
click calls Leo and a right-click opens its menu; clicks beside the capsule go to whatever is underneath.
"""
import ctypes
import math
import random
import time
import tkinter as tk
from ctypes import wintypes
from functools import lru_cache
import numpy as np
from theme import meter_height
from win_layer import Layer, calm, rgb

# Outline colour, how strongly it glows, and the colour of the eyes, for each state. The same as on a Mac.
LOOKS = {
    'off': ('#3a4644', 0.0, '#6f8580'), 'loading': ('#8fa3d6', 0.25, '#b9c8ee'), 'waiting': ('#5dffb0', 0.0, '#c9fff0'),
    'awake': ('#5dffb0', 0.6, '#c9fff0'), 'working': ('#8a6bff', 0.45, '#c9fff0'), 'speaking': ('#8a6bff', 0.55, '#c9fff0'),
    'asking': ('#ffc44d', 0.65, '#ffe3a3'), 'done': ('#3ddc84', 0.65, '#7dffb5'), 'error': ('#ff5d4d', 0.65, '#ffb0a6')}
COMPACT = {'off', 'loading', 'waiting'}
WIDEST, GLOW, GAP = 460, 30, 8
PANEL_W, PANEL_H = WIDEST + 2*GLOW, 62 + 2*GLOW
SMALL = (96, 38)
BARS = (0.45, 0.8, 1.0, 0.7, 0.95, 0.6, 0.4)
BAR_W, BAR_GAP = 4, 3
METER = len(BARS)*BAR_W + (len(BARS)-1)*BAR_GAP
VIOLET, MINT = rgb('#8a6bff'), rgb('#5dffb0')


def short(text, length=46):
    text = ' '.join(text.split())
    return text if len(text) <= length else text[:length-1].rstrip() + '…'


def capsule_size(mode, text_width, bars):
    if mode in COMPACT:
        return SMALL
    inside = 16 + 30 + 14 + text_width + (14 + METER if bars else 0) + 18
    return round(min(WIDEST, max(220, inside))), (60 if mode == 'awake' else 52)


def eye_size(mode, number):
    width, height = {'awake': (11, 21), 'error': (11, 4), 'off': (10, 3), 'done': (12, 8)}.get(mode, (8, 14))
    return width, 8 if mode == 'asking' and number == 0 else height  # One eye squints while it waits for your answer.


def spring(share):
    """0 to 1 with a little overshoot, so it stretches open like something soft."""
    share = min(1.0, max(0.0, share)) - 1
    return 1 + 2.2 * share**3 + 1.2 * share**2


def glide(share):
    share = min(1.0, max(0.0, share))
    return share * share * (3 - 2*share)


@lru_cache(maxsize=16)
def face(size, bold):
    from PIL import ImageFont
    for name in (('seguisb.ttf', 'segoeuib.ttf') if bold else ('segoeui.ttf',)) + ('arial.ttf',):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


@lru_cache(maxsize=48)
def words(text, size, bold, widest):
    """The words as a picture of how much each pixel is covered, cut off with … when they don't fit."""
    from PIL import Image, ImageDraw
    font = face(size, bold)
    while text and font.getlength(text) > widest:
        text = text[:-2].rstrip() + '…' if len(text) > 2 else ''
    picture = Image.new('L', (max(1, math.ceil(font.getlength(text)) + 2), round(size * 1.6)))
    ImageDraw.Draw(picture).text((0, round(size * 1.25)), text, 255, font, anchor='ls')
    return np.asarray(picture, 'float32') / 255


def rounded(across, down, width, height, radius):
    """How far each pixel is outside a rounded box around 0, 0. Negative inside."""
    x, y = np.abs(across) - width/2 + radius, np.abs(down) - height/2 + radius
    return np.hypot(np.maximum(x, 0), np.maximum(y, 0)) + np.minimum(np.maximum(x, y), 0) - radius


def over(picture, shade, cover):
    """Paint a colour over the picture, as strongly as `cover` says for each pixel."""
    cover = cover[..., None]
    picture *= 1 - cover
    picture[..., :3] += shade * cover
    picture[..., 3:] += cover


class Pill:
    def __init__(self, root, on_click=None, menu=None, roam=True, scale=1.0):
        """on_click() runs on a click; menu() gives [(title, action) or None for a line] for a right-click."""
        self.root, self.on_click, self.menu_items, self.roam, self.scale = root, on_click, menu, roam, scale
        self.layer = Layer(root)
        self.layer.window.bind('<Button-1>', lambda event: self.clicked())
        self.layer.window.bind('<Button-3>', self.open_menu)
        self.wide, self.tall = round(PANEL_W * scale), round(PANEL_H * scale)
        self.kept, self.at, self.nudge = (None, None, None), None, 0
        self.shown, self.mode, self.size, self.loudness, self.closed = None, '', SMALL, 0.0, False
        self.since = self.flashed = 0.0
        self.was = (SMALL, LOOKS['loading'])
        self.bars = [6.0] * len(BARS)
        self.still, self.last = calm(), None
        left, _, right, _ = self.area()
        self.centre = (left + right) / 2
        self.route = (self.centre, self.centre, 0.0, 0.0)
        self.next_move, self.menu = time.monotonic() + 6, None
        self.show('loading', 'Voice Desk', 'Starting…')
        self.frame()

    # ---- where it is ----

    @staticmethod
    def area():
        """The part of the main screen that apps can use: (left, top, right, bottom)."""
        box = wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(box), 0)
        return box.left, box.top, box.right, box.bottom

    def place(self, centre, seconds):
        """Move the capsule's middle to this point along the top edge, keeping all of it on the screen."""
        left, _, right, _ = self.area()
        margin = (self.size[0]/2 + 12) * self.scale
        self.route = (self.middle(), min(max(centre, left + margin), right - margin), time.monotonic(), 0 if self.still else seconds)

    def middle(self):
        start, end, since, seconds = self.route
        return end if seconds <= 0 else start + (end - start) * glide((time.monotonic() - since) / seconds)

    def corner(self):
        return round(self.middle() - self.wide/2 + self.nudge), round(self.area()[1] + (GAP - GLOW) * self.scale)

    def capsule_on_screen(self):
        """((left, top), (width, height)) in pixels."""
        width, height = (value * self.scale for value in self.size)
        return (self.middle() - width/2, self.area()[1] + GAP * self.scale), (width, height)

    # ---- what it shows ----

    def show(self, mode, title, detail=''):
        """Change what it says and how it looks. Does nothing when that is already showing."""
        if self.shown == (mode, title, detail):
            return
        changed = mode != self.mode
        self.was = (self.now_size(), LOOKS.get(self.mode, LOOKS['waiting']))
        self.shown, self.mode = (mode, title, detail), mode
        self.title, self.detail = short(title), short(detail, 60)
        widest = max(face(self.px(14), True).getlength(self.title), face(self.px(11.5), False).getlength(self.detail)) / self.scale
        self.size = capsule_size(mode, widest + 2, mode in ('awake', 'speaking'))
        self.since = time.monotonic()
        if changed:
            self.still = calm()
            if mode not in COMPACT:
                left, _, right, _ = self.area()
                self.place((left + right) / 2, 0.45)

    def px(self, value):
        return round(value * self.scale)

    def now_size(self):
        share = 1 if self.still else spring((time.monotonic() - self.since) / 0.5)
        return tuple(a + (b - a) * share for a, b in zip(self.was[0], self.size))

    def flash(self):
        """Take in the light of the wake-up: a mint glow that swells and settles, and a small bounce."""
        if not self.still:
            self.flashed = time.monotonic()

    def level(self, loudness):
        """Move the meter with the microphone, so you can see that it hears you."""
        self.loudness = loudness

    def tick(self):
        """Every tenth of a second: gliding along the top, the meter, and whether clicks land on the capsule."""
        now, mode = time.monotonic(), self.mode
        if mode in ('awake', 'speaking'):
            reach = meter_height(self.loudness) if mode == 'awake' else random.uniform(0.35, 1.0)
            self.bars = [6 + 26 * reach * share * random.uniform(0.75, 1.0) for share in BARS]
        if mode == 'waiting' and self.roam and now >= self.next_move and not self.still:
            left, _, right, _ = self.area()
            low, high, here = left + 140*self.scale, right - 140*self.scale, self.middle()
            goal = random.uniform(low, high)
            if abs(goal - here) < 220*self.scale:
                goal = low if goal > here else high
            seconds = min(9.0, max(3.0, abs(goal - here) / (110*self.scale)))
            self.place(goal, seconds)
            self.next_move = now + seconds + random.uniform(4, 10)
        elif mode != 'waiting':
            self.next_move = now + 6
        (x, y), (width, height) = self.capsule_on_screen()
        mouse = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(mouse))
        self.layer.ignore_mouse(not (x <= mouse.x <= x + width and y <= mouse.y <= y + height))

    # ---- drawing ----

    def frame(self):
        """Draw the next picture, but only when something changed, and rest in between."""
        if self.closed:
            return
        try:
            now = time.monotonic()
            look = self.moment(now)
            corner = self.corner()
            if look != self.last:
                self.layer.draw(self.picture(look), *corner)
            elif corner != self.at:
                self.layer.move(*corner)
            self.last, self.at = look, corner
            moving = now - self.since < 0.6 or now - self.flashed < 1 or self.route[3] and now - self.route[2] < self.route[3] or self.mode in ('working', 'loading') or look[4] < 1
        except tk.TclError:
            return  # The app is closing.
        self.root.after(33 if moving else 80, self.frame)

    def moment(self, now):
        """Everything that can change from one picture to the next, rounded so that a still capsule isn't drawn again."""
        mode, age = self.mode, now - self.since
        width, height = self.now_size()
        blink, look, lift, bounce, shine, dim = 1.0, 0.0, 0.0, 1.0, -1.0, 1.0
        self.nudge = 0
        if not self.still:
            beat = now % 3.8 / 3.8
            if mode in ('waiting', 'awake', 'working', 'speaking') and beat > 0.93:
                blink = 1 - 0.88 * max(0.0, 1 - abs(beat - 0.965) / 0.03)
            if mode == 'waiting':
                look = float(np.interp(now % 6 / 6, [0, 0.45, 0.52, 0.65, 0.72, 0.88, 1], [0, 0, -4, -4, 4, 4, 0]))
            elif mode == 'loading':
                dim = 0.675 + 0.325 * math.cos(now * math.pi / 0.8)
            elif mode == 'working':
                lift, shine = -4.0, now % 1.3 / 1.3
            elif mode == 'error' and age < 0.5:
                self.nudge = 6 * self.scale * math.sin(age * 6 * math.pi / 0.5) * (1 - age / 0.5)
            elif mode == 'done' and age < 0.45:
                bounce = float(np.interp(age / 0.45, [0, 0.33, 0.66, 1], [1, 1.06, 0.98, 1]))
        flash = float(np.interp(now - self.flashed, [0, 0.22, 0.9], [0, 1, 0])) if self.flashed else 0.0
        bars = tuple(round(b) for b in self.bars) if mode in ('awake', 'speaking') else ()
        return (self.shown, round(width * bounce, 1), round(height * bounce, 1), round(min(1.0, age / 0.3), 2), round(blink, 2), round(look, 1), lift,
                round(shine, 3), round(dim, 2), round(flash, 2), bars)

    def region(self, left, top, right, bottom):
        """A part of the window, in points: (its place in the picture, how far each pixel is across from the middle and down)."""
        k = self.scale
        x0, y0 = max(0, math.floor((left + PANEL_W/2) * k)), max(0, math.floor(top * k))
        x1, y1 = min(self.wide, math.ceil((right + PANEL_W/2) * k)), min(self.tall, math.ceil(bottom * k))
        across = (np.arange(x0, x1, dtype='float32')[None, :] + 0.5) / k - PANEL_W/2
        down = (np.arange(y0, y1, dtype='float32')[:, None] + 0.5) / k
        return (slice(y0, y1), slice(x0, x1)), across, down

    def capsule(self, mode, width, height, share, flash, middle):
        """The capsule without a face. Kept, because it stays the same while the eyes and the meter move."""
        key = (self.shown, width, height, share, flash)
        if self.kept[0] == key:
            return self.kept[1], self.kept[2]
        picture = np.zeros((self.tall, self.wide, 4), 'float32')
        place, across, down = self.region(-width/2 - GLOW, middle - height/2 - GLOW, width/2 + GLOW, middle + height/2 + GLOW)
        part = picture[place]
        outside = rounded(across, down - middle, width, height, height/2)
        beyond = np.maximum(outside, 0)
        old, new = self.was[1], LOOKS.get(mode, LOOKS['waiting'])
        shade = rgb(old[0]) * (1 - share) + rgb(new[0]) * share
        strength = old[1] + (new[1] - old[1]) * share
        fade = np.clip((GLOW - beyond) / 8, 0, 1)  # Nothing is cut off at the edge of the window.
        if strength:
            over(part, shade, strength * 0.75 * np.exp(-(beyond / 11)**2) * fade)
        if flash:
            over(part, MINT, flash * 0.9 * np.exp(-(beyond / 15)**2) * fade)
        inside = np.clip(0.5 - outside * self.scale, 0, 1)
        thick = 2 if mode in ('asking', 'done', 'error') else 1
        over(part, rgb('#000000'), inside * 0.96)
        line = inside * np.clip(0.5 + (outside + thick) * self.scale, 0, 1)
        over(part, shade if strength > 0.02 else rgb('#ffffff'), line * (max(0.35, min(1, strength * 1.6)) if strength > 0.02 else 0.12))
        edge = np.zeros((self.tall, self.wide), 'float32')
        edge[place] = inside
        if mode not in COMPACT and share > 0.35:
            self.text(picture, width, middle, mode in ('awake', 'speaking'), (share - 0.35) / 0.65, edge)
        self.kept = key, picture, edge
        return picture, edge

    def picture(self, look):
        (mode, _, _), width, height, share, blink, gaze, lift, shine, dim, flash, bars = look
        compact, middle = mode in COMPACT, GLOW + self.now_size()[1]/2
        base, edge = self.capsule(mode, width, height, share, flash, round(middle, 1))
        picture = base.copy()
        if shine >= 0:
            place, across, _ = self.region(-width/2, middle - height/2, width/2, middle + height/2)
            band = np.exp(-((across - (-0.8 + 1.6*shine) * width) / (width * 0.14))**2)
            over(picture[place], rgb('#ffffff'), band * edge[place] * 0.16)
        self.eyes(picture, mode, width, middle, compact, rgb(LOOKS.get(mode, LOOKS['waiting'])[2]), blink, gaze, lift, dim)
        for number, tall in enumerate(bars):
            x = width/2 - 18 - METER + number * (BAR_W + BAR_GAP) + BAR_W/2
            place, across, down = self.region(x - 3, middle - 20, x + 3, middle + 20)
            down = down - middle
            cover = np.clip(0.5 - rounded(across - x, down, BAR_W, tall, BAR_W/2) * self.scale, 0, 1) * share
            over(picture[place], VIOLET + (MINT - VIOLET) * np.clip(0.5 - down/32, 0, 1)[..., None], cover)
        return picture

    def eyes(self, picture, mode, width, middle, compact, shade, blink, gaze, lift, dim):
        sizes = [eye_size(mode, number) for number in range(2)]
        gap = 7 if mode == 'done' else 9
        whole = sizes[0][0] + gap + sizes[1][0]
        left = (0 if compact else -width/2 + 16 + 15) - whole/2 + gaze
        for eye_w, eye_h in sizes:
            x, y = left + eye_w/2, middle + lift
            place, across, down = self.region(x - 18, y - 22, x + 18, y + 22)
            across, down = across - x, down - y
            if mode == 'done':  # Happy: two little arches.
                ring = np.abs(np.hypot(across, down - 3) - 5) - 1.5
                away = np.where(down <= 3, ring, np.hypot(np.abs(across) - 5, down - 3) - 1.5)
            else:
                eye_h = max(2.0, eye_h * blink)
                away = rounded(across, down, eye_w, eye_h, min(eye_w, eye_h)/2)
            if mode != 'off':
                over(picture[place], shade, np.exp(-(np.maximum(away, 0) / 4)**2) * 0.4 * dim)
            over(picture[place], shade, np.clip(0.5 - away * self.scale, 0, 1) * dim)
            left += eye_w + gap

    def text(self, picture, width, middle, bars, strength, edge):
        room = width - 60 - 18 - (14 + METER if bars else 0)
        x = round((PANEL_W/2 - width/2 + 60) * self.scale)
        lines = [(words(self.title, self.px(14), True, self.px(room)), -20 if self.detail else -13, '#ffffff')]
        if self.detail:
            lines.append((words(self.detail, self.px(11.5), False, self.px(room)), 0, '#9fb6b0'))
        for cover, y, shade in lines:
            top = round((middle + y) * self.scale)
            part = picture[top:top + cover.shape[0], x:x + cover.shape[1]]
            if part.size:
                over(part, rgb(shade), cover[:part.shape[0], :part.shape[1]] * strength * edge[top:top + part.shape[0], x:x + part.shape[1]])

    # ---- clicks ----

    def clicked(self):
        if self.on_click:
            self.on_click()

    def open_menu(self, event):
        if not self.menu_items:
            return
        self.menu = menu = tk.Menu(self.root, tearoff=False)
        for entry in self.menu_items():
            menu.add_separator() if entry is None else menu.add_command(label=entry[0], command=entry[1])
        menu.tk_popup(event.x_root, event.y_root)

    def close(self):
        self.closed = True
        self.layer.close()
