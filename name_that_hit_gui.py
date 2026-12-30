"""
Name That Song - window version (tkinter)

Setup:
    pip install spotipy pillow

Run:
    python name_that_hit_gui.py           # real game (the Spotify app must be open)
    python name_that_hit_gui.py --demo    # try every screen without Spotify

The Spotify, stage and answer-checking logic comes from name_that_hit.py.

AI use: this whole file (the tkinter interface, timer, hints, clip replay,
rounded widgets and demo mode) was written with the help of an AI assistant
(Claude by Anthropic), following my instructions. name_that_hit.py was also
written and debugged with Claude's help (see the comment at the top of that file).
"""

import io
import math
import os
import random
import re
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import urllib.request

import spotipy
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageTk
from spotipy.oauth2 import SpotifyOAuth

from name_that_hit import (
    ROUNDS, SCOPE, STAGES, THRESHOLD,
    get_top_50, load_env, pick_device, play_clip, similarity,
)

# Shown on the cover screen (CS50 final project details)
PROJECT_TITLE = "Name That Song"
STUDENT_NAME = "Berk Kalfaoğlu"
GITHUB_USERNAME = "Berkoc55"
EDX_USERNAME = "berkoc799"
CITY_COUNTRY = "Istanbul, Türkiye"

GUESS_SECONDS = 15   # time to answer after each clip
HINT_COST = 1        # points taken off a correct answer per hint
BLUR = [22, 11, 4]   # album cover blur per stage (1s, 3s, 5s); 0 = sharp
COVER = 320          # cover size in pixels
RADIUS = 14          # corner radius for boxes and buttons

# Colours
BG = "#14110f"
PANEL = "#1f1a17"
PANEL_2 = "#2a231f"
LINE = "#3a322c"
CREAM = "#f3ead8"
MUTED = "#9c8f80"
DIM = "#5c524a"
INK = "#14110f"
ACCENT = "#ff5a36"
ACCENT_HOVER = "#ff7a5c"
GOLD = "#ffd23f"
GOOD = "#7bd389"


# ---------- Game rules (no window needed, easy to test) ----------

def title_shape(title):
    """'Blinding Lights (Remix)' -> 'B _ _ _ _ _ _ _   L _ _ _ _ _'"""
    base = re.sub(r"\(.*?\)|\[.*?\]", "", title).split(" - ")[0]
    return "   ".join(" ".join(word[0] + "_" * (len(word) - 1)) for word in base.split())


def points_for(stage, hints_used):
    """Points for a correct answer at this stage; every hint costs HINT_COST, but never below 1."""
    return max(STAGES[stage][1] - HINT_COST * hints_used, 1)


def is_correct(guess, title):
    return bool(guess.strip()) and similarity(guess, title) >= THRESHOLD


def verdict(score, max_score):
    share = score / max_score if max_score else 0
    if share >= 0.8:
        return "Walking jukebox. Nothing gets past you."
    if share >= 0.5:
        return "Solid ears. The charts know your name."
    if share >= 0.2:
        return "Some hits, some misses. Turn the radio up."
    return "Tough round. Give the Top 50 another spin."


def pts(n):
    return f"{n} pt" if n == 1 else f"{n} pts"


def shorten(text, limit):
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# ---------- Images ----------

def square(image, size):
    """Crop to a centred square and resize."""
    width, height = image.size
    side = min(width, height)
    left, top = (width - side) // 2, (height - side) // 2
    return image.crop((left, top, left + side, top + side)).resize((size, size), Image.LANCZOS).convert("RGB")


def blurred(image, radius):
    return image.filter(ImageFilter.GaussianBlur(radius)) if radius else image


def rounded(image, radius):
    """Same image with transparent rounded corners."""
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, image.width - 1, image.height - 1], radius, fill=255)
    result = image.convert("RGBA")
    result.putalpha(mask)
    return result


def download_cover(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return Image.open(io.BytesIO(response.read())).convert("RGB")


def placeholder_cover(seed):
    """Abstract artwork for songs without a cover (and for the demo)."""
    palettes = [
        ("#ff5a36", "#2b1055"), ("#ffd23f", "#c2410c"), ("#7bd389", "#0f3d3e"),
        ("#5b8cff", "#1b1033"), ("#f3ead8", "#9f1239"), ("#ff8fab", "#3d0c4f"),
    ]
    rng = random.Random(seed)
    top, bottom = (ImageColor.getrgb(c) for c in palettes[seed % len(palettes)])
    image = Image.new("RGB", (300, 300))
    draw = ImageDraw.Draw(image)
    for y in range(300):
        mix = y / 299
        draw.line([(0, y), (300, y)], fill=tuple(int(a + (b - a) * mix) for a, b in zip(top, bottom)))
    for _ in range(rng.randint(3, 6)):
        x, y, r = rng.randint(0, 300), rng.randint(0, 300), rng.randint(20, 110)
        colour = rng.choice([top, bottom, (243, 234, 216), (20, 17, 15)])
        if rng.random() < 0.5:
            draw.ellipse([x - r, y - r, x + r, y + r], fill=colour)
        else:
            draw.rectangle([x - r, y - r // 3, x + r, y + r // 3], fill=colour)
    return image


# ---------- Where the songs come from ----------

class GameError(Exception):
    """A problem the player can fix (shown on the cover screen)."""


class SpotifyBackend:
    def load_songs(self):
        load_env()
        if not os.environ.get("SPOTIPY_CLIENT_ID") or not os.environ.get("SPOTIPY_CLIENT_SECRET"):
            raise GameError("Fill in SPOTIPY_CLIENT_ID and SPOTIPY_CLIENT_SECRET in the .env file first.")

        self.sp = spotipy.Spotify(auth_manager=SpotifyOAuth(scope=SCOPE))
        self.device_id = pick_device(self.sp)
        if not self.device_id:
            raise GameError("No Spotify device found. Open the Spotify app and try again.")

        self.playlist_id, tracks = get_top_50(self.sp)
        if not tracks:
            raise GameError('Could not load the Top 50 playlist. In Spotify, copy "Top 50 - Global" '
                            'into a playlist of your own named "Top 50" and try again.')

        songs = []
        for i, track in enumerate(random.sample(tracks, min(ROUNDS, len(tracks)))):
            images = track["album"].get("images") or []
            try:
                cover = download_cover(images[0]["url"]) if images else placeholder_cover(i)
            except OSError:
                cover = placeholder_cover(i)
            songs.append({
                "uri": track["uri"],
                "title": track["name"],
                "artists": ", ".join(a["name"] for a in track["artists"]),
                "album": track["album"]["name"],
                "cover": square(cover, COVER),
            })
        return songs

    def play(self, song, seconds):
        return play_clip(self.sp, self.device_id, self.playlist_id, song["uri"], seconds)


class DemoBackend:
    """Fake songs and silent clips, so the screens can be tried without Spotify."""

    SONGS = [
        ("Blinding Lights", "The Weeknd", "After Hours"),
        ("Bohemian Rhapsody", "Queen", "A Night at the Opera"),
        ("Shape of You", "Ed Sheeran", "÷"),
        ("Billie Jean", "Michael Jackson", "Thriller"),
        ("Rolling in the Deep", "Adele", "21"),
        ("Levitating", "Dua Lipa", "Future Nostalgia"),
        ("Bad Guy", "Billie Eilish", "When We All Fall Asleep, Where Do We Go?"),
        ("Despacito", "Luis Fonsi, Daddy Yankee", "Vida"),
        ("Flowers", "Miley Cyrus", "Endless Summer Vacation"),
        ("Uptown Funk", "Mark Ronson, Bruno Mars", "Uptown Special"),
    ]

    def load_songs(self):
        time.sleep(0.6)
        picks = random.sample(self.SONGS, min(ROUNDS, len(self.SONGS)))
        return [
            {"uri": None, "title": t, "artists": a, "album": al, "cover": square(placeholder_cover(i), COVER)}
            for i, (t, a, al) in enumerate(picks)
        ]

    def play(self, song, seconds):
        time.sleep(seconds + 0.3)  # roughly how long a real clip takes, including the start delay
        return True


# ---------- Rounded widgets ----------

def pick_font(root, choices):
    available = {name.lower() for name in tkfont.families(root)}
    for name in choices:
        if name.lower() in available:
            return name
    return "TkDefaultFont"


def round_rect(canvas, x1, y1, x2, y2, r, **options):
    """Draw a rectangle with rounded corners on a canvas."""
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    points = []
    corners = [(x2 - r, y1 + r, -90), (x2 - r, y2 - r, 0), (x1 + r, y2 - r, 90), (x1 + r, y1 + r, 180)]
    for cx, cy, start in corners:
        for step in range(9):  # 8 segments per corner
            angle = math.radians(start + step * 90 / 8)
            points += [cx + r * math.cos(angle), cy + r * math.sin(angle)]
    return canvas.create_polygon(points, **options)


def paint(widget, bg):
    """Give a widget and everything inside it a new background colour."""
    if not isinstance(widget, tk.Entry):
        widget.configure(bg=bg)
    for child in widget.winfo_children():
        paint(child, bg)


class RoundedPanel(tk.Canvas):
    """A box with rounded corners. Put widgets inside panel.inner."""

    def __init__(self, parent, bg, radius=RADIUS, padx=14, pady=10, outline="", border=0):
        super().__init__(parent, bg=parent.cget("bg"), highlightthickness=0, bd=0)
        self.radius, self.padx, self.pady = radius, padx, pady
        self.fill, self.outline, self.border = bg, outline, border
        self.shape = None
        self.inner = tk.Frame(self, bg=bg)
        self.window = self.create_window(padx, pady, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.refit(), add="+")
        self.bind("<Configure>", self._redraw, add="+")

    def refit(self):
        """Grow or shrink to fit the widgets inside (call after changing their text)."""
        self.inner.update_idletasks()
        self.configure(width=self.inner.winfo_reqwidth() + 2 * self.padx,
                       height=self.inner.winfo_reqheight() + 2 * self.pady)

    def _redraw(self, event):
        self.itemconfig(self.window, width=max(1, event.width - 2 * self.padx),
                        height=max(1, event.height - 2 * self.pady))
        if self.shape:
            self.delete(self.shape)
        inset = self.border / 2 if self.border else 0
        self.shape = round_rect(self, inset, inset, event.width - 1 - inset, event.height - 1 - inset,
                                self.radius, fill=self.fill, outline=self.outline,
                                width=self.border or 1)
        self.tag_lower(self.shape)

    def set_colors(self, bg=None, outline=None):
        if bg:
            self.fill = bg
            paint(self.inner, bg)
        if outline is not None:
            self.outline = outline
        if self.shape:
            self.itemconfig(self.shape, fill=self.fill, outline=self.outline)


class FlatButton(tk.Canvas):
    """A rounded button that looks the same on Windows, macOS and Linux."""

    STYLES = {
        "primary": (ACCENT, INK, ACCENT_HOVER),
        "dark": (PANEL_2, CREAM, LINE),
        "ghost": (BG, MUTED, PANEL),
    }

    def __init__(self, parent, text, command, font, kind="primary", padx=20, pady=10, radius=12):
        super().__init__(parent, bg=parent.cget("bg"), highlightthickness=0, bd=0, cursor="hand2")
        self.bg, self.fg, self.hover = self.STYLES[kind]
        self.font = tkfont.Font(font=font)
        self.padx, self.pady, self.radius = padx, pady, radius
        self.command = command
        self.enabled = True
        self.fill, self.ink = self.bg, self.fg
        self.shape = None
        self.text_item = self.create_text(0, 0, font=self.font)
        self.set_text(text)
        self.bind("<Enter>", lambda e: self.enabled and self._colour(self.hover, self.fg))
        self.bind("<Leave>", lambda e: self.enabled and self._colour(self.bg, self.fg))
        self.bind("<Button-1>", lambda e: self.enabled and self.command())

    def set_text(self, text):
        width = self.font.measure(text) + 2 * self.padx
        height = self.font.metrics("linespace") + 2 * self.pady
        self.configure(width=width, height=height)
        if self.shape:
            self.delete(self.shape)
        self.shape = round_rect(self, 0, 0, width - 1, height - 1, self.radius, fill=self.fill, outline="")
        self.tag_lower(self.shape)
        self.coords(self.text_item, width / 2, height / 2)
        self.itemconfig(self.text_item, text=text, fill=self.ink)

    def _colour(self, fill, ink):
        self.fill, self.ink = fill, ink
        self.itemconfig(self.shape, fill=fill)
        self.itemconfig(self.text_item, fill=ink)

    def set_enabled(self, enabled):
        self.enabled = enabled
        if enabled:
            self._colour(self.bg, self.fg)
            self.configure(cursor="hand2")
        else:
            self._colour(PANEL, DIM)
            self.configure(cursor="arrow")


# ---------- The app ----------

class App(tk.Tk):
    def __init__(self, demo=False):
        super().__init__()
        self.demo = demo
        self.backend = DemoBackend() if demo else SpotifyBackend()
        self.title(PROJECT_TITLE + (" — demo" if demo else ""))
        self.configure(bg=BG)
        self.geometry("1060x760")
        self.minsize(1000, 740)

        sans = pick_font(self, ["Segoe UI", "Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"])
        mono = pick_font(self, ["Consolas", "Menlo", "DejaVu Sans Mono", "Courier New"])
        self.fonts = {
            "title": (sans, 56, "bold"),
            "score": (sans, 80, "bold"),
            "h1": (sans, 26, "bold"),
            "h2": (sans, 17, "bold"),
            "big": (sans, 15),
            "body": (sans, 12),
            "bold": (sans, 12, "bold"),
            "small": (sans, 10),
            "button": (sans, 13, "bold"),
            "entry": (sans, 16),
            "mono": (mono, 12),
            "mono_big": (mono, 20, "bold"),
            "eyebrow": (mono, 10, "bold"),
        }

        self.jobs = {}       # name -> after() id, so repeating loops can be cancelled
        self.screen = 0      # bumps on every screen change; stale background results are ignored
        self.photos = []     # keep PhotoImages alive (tkinter forgets them otherwise)
        self.body = tk.Frame(self, bg=BG)
        self.body.pack(fill="both", expand=True)
        self.show_cover()

    # ----- helpers -----

    def new_screen(self):
        for job in self.jobs.values():
            self.after_cancel(job)
        self.jobs.clear()
        self.photos.clear()
        self.unbind("<Return>")
        self.screen += 1
        for widget in self.body.winfo_children():
            widget.destroy()

    def later(self, name, ms, callback):
        if name in self.jobs:
            self.after_cancel(self.jobs[name])
        self.jobs[name] = self.after(ms, callback)

    def cancel(self, name):
        if name in self.jobs:
            self.after_cancel(self.jobs.pop(name))

    def background(self, work, done):
        """Run slow work (Spotify, downloads, playing a clip) without freezing the window."""
        token, box = self.screen, {}

        def target():
            try:
                box["value"] = work()
            except Exception as error:  # shown to the player instead of crashing the window
                box["error"] = error

        thread = threading.Thread(target=target, daemon=True)
        thread.start()

        def poll():
            if thread.is_alive():
                self.after(50, poll)
            elif token == self.screen:
                done(box.get("value"), box.get("error"))

        poll()

    def photo(self, image, radius=0):
        photo = ImageTk.PhotoImage(rounded(image, radius) if radius else image)
        self.photos.append(photo)
        return photo

    def label(self, parent, text, font, fg=CREAM, bg=None, **options):
        return tk.Label(parent, text=text, font=self.fonts[font], fg=fg,
                        bg=bg or parent.cget("bg"), **options)

    def make_disc(self, canvas, cx, cy, r):
        """Draw a vinyl record; returns a function that turns its label to an angle."""
        canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#0b0908", outline="#000000")
        for groove in range(r - 8, int(r * 0.36), -7):
            canvas.create_oval(cx - groove, cy - groove, cx + groove, cy + groove, outline="#211b17")
        for start in (25, 205):
            canvas.create_arc(cx - r + 14, cy - r + 14, cx + r - 14, cy + r - 14,
                              start=start, extent=38, style="arc", outline="#3b332d", width=3)
        label_r = r * 0.32
        canvas.create_oval(cx - label_r, cy - label_r, cx + label_r, cy + label_r, fill=ACCENT, outline="")
        canvas.create_oval(cx - 5, cy - 5, cx + 5, cy + 5, fill=BG, outline="")
        marker = canvas.create_oval(0, 0, 0, 0, fill=CREAM, outline="")

        def turn(angle):
            x = cx + math.cos(angle) * label_r * 0.62
            y = cy + math.sin(angle) * label_r * 0.62
            canvas.coords(marker, x - 6, y - 6, x + 6, y + 6)

        turn(0)
        return turn

    def spin(self, turn, speed, active):
        angle = [0.0]

        def step():
            if active():
                angle[0] += speed
                turn(angle[0])
            self.later("spin", 33, step)

        step()

    # ----- cover screen (kapak) -----

    def show_cover(self):
        self.new_screen()
        top = tk.Frame(self.body, bg=BG)
        top.pack(fill="x", padx=60, pady=(40, 0))

        left = tk.Frame(top, bg=BG)
        left.pack(side="left", anchor="n")
        self.label(left, "CS50 FINAL PROJECT" + ("   ·   DEMO MODE" if self.demo else ""),
                   "eyebrow", fg=ACCENT).pack(anchor="w")
        self.label(left, "Name", "title").pack(anchor="w", pady=(4, 0))
        row = tk.Frame(left, bg=BG)
        row.pack(anchor="w")
        self.label(row, "That", "title").pack(side="left")
        self.label(row, " Song", "title", fg=ACCENT).pack(side="left")
        self.label(left, f"{ROUNDS} songs from the Top 50. Tiny clips.\nHow fast can you name them?", "big",
                   fg=MUTED, justify="left").pack(anchor="w", pady=(8, 22))

        self.start_button = FlatButton(left, "Start game   ▶", self.start_game, self.fonts["h2"],
                                       padx=28, pady=14, radius=16)
        self.start_button.pack(anchor="w")
        self.status = self.label(left, "", "body", fg=MUTED, justify="left", wraplength=440)
        self.status.pack(anchor="w", pady=(12, 0))
        note = ("Demo mode: fake songs, no sound, no Spotify needed." if self.demo else
                "Open the Spotify app first — and don't peek at it, the title shows up there.")
        self.label(left, note, "small", fg=DIM, justify="left", wraplength=440).pack(anchor="w", pady=(4, 0))

        art = tk.Canvas(top, width=480, height=340, bg=BG, highlightthickness=0)
        art.pack(side="right", anchor="n")
        turn = self.make_disc(art, 318, 170, 145)
        round_rect(art, 10, 4, 340, 334, 22, fill=CREAM, outline="")
        art.create_rectangle(10, 240, 340, 252, fill=ACCENT, outline="")
        art.create_text(34, 26, anchor="nw", text="TOP\n50", fill=INK, font=(self.fonts["title"][0], 72, "bold"))
        art.create_text(34, 308, anchor="sw", text="side A  ·  33⅓ rpm", fill=INK, font=self.fonts["eyebrow"])
        self.spin(turn, 0.06, lambda: True)

        # Project details required by CS50
        about = RoundedPanel(self.body, bg=PANEL, padx=20, pady=14, outline=LINE, border=1)
        about.pack(fill="x", padx=60, pady=(20, 0))
        details = [("PROJECT", PROJECT_TITLE), ("NAME", STUDENT_NAME), ("GITHUB", GITHUB_USERNAME),
                   ("EDX", EDX_USERNAME), ("CITY, COUNTRY", CITY_COUNTRY)]
        for i, (key, value) in enumerate(details):
            column = tk.Frame(about.inner, bg=PANEL)
            column.pack(side="left", fill="x", expand=True)
            self.label(column, key, "eyebrow", fg=DIM).pack(anchor="w")
            self.label(column, value, "bold", fg=GOLD if i == 0 else CREAM).pack(anchor="w", pady=(2, 0))

        rules = tk.Frame(self.body, bg=BG)
        rules.pack(fill="x", padx=60, pady=(12, 30))
        tiles = [(f"{s}s", pts(p), f"clip {i}", GOLD) for i, (s, p) in enumerate(STAGES, 1)]
        tiles += [(f"{GUESS_SECONDS}s", "timer", "to answer each clip", ACCENT),
                  ("?", f"−{HINT_COST} pt", "per hint: artist or title shape", ACCENT)]
        for i, (big, worth, text, colour) in enumerate(tiles):
            tile = RoundedPanel(rules, bg=PANEL, padx=16, pady=12)
            tile.pack(side="left", fill="both", expand=True, padx=(0, 0 if i == len(tiles) - 1 else 10))
            self.label(tile.inner, big, "mono_big").pack(anchor="w")
            self.label(tile.inner, worth, "bold", fg=colour).pack(anchor="w")
            self.label(tile.inner, text, "small", fg=MUTED, wraplength=150, justify="left").pack(anchor="w")

    def start_game(self):
        self.start_button.set_enabled(False)
        self.status.config(text="Shuffling demo songs…" if self.demo else
                           "Loading the Top 50 from Spotify… (first time: log in from the browser window)", fg=MUTED)

        def done(songs, error):
            if error:
                print("Error while loading:", repr(error))
                self.start_button.set_enabled(True)
                message = str(error) if isinstance(error, GameError) else f"Something went wrong: {error}"
                self.status.config(text=message, fg=ACCENT)
                return
            self.songs, self.round, self.score, self.history = songs, 0, 0, []
            self.show_game()

        self.background(self.backend.load_songs, done)

    # ----- game screen -----

    def show_game(self):
        self.new_screen()
        self.playing = False
        self.guessing = False

        hud = tk.Frame(self.body, bg=BG)
        hud.pack(fill="x", padx=44, pady=(22, 0))
        self.label(hud, "●", "body", fg=ACCENT).pack(side="left")
        self.label(hud, " " + PROJECT_TITLE, "bold").pack(side="left")
        self.hud_score = self.label(hud, "", "mono", fg=GOLD)
        self.hud_score.pack(side="right")
        self.hud_round = self.label(hud, "", "mono", fg=MUTED)
        self.hud_round.pack(side="right", padx=(0, 24))

        main = tk.Frame(self.body, bg=BG)
        main.pack(fill="both", expand=True, padx=44, pady=(26, 30))

        # Left: blurred cover with a record peeking out
        left = tk.Frame(main, bg=BG)
        left.pack(side="left", anchor="n")
        self.art = tk.Canvas(left, width=COVER + 96, height=COVER, bg=BG, highlightthickness=0)
        self.art.pack(anchor="w")
        turn = self.make_disc(self.art, COVER - 60, COVER // 2, COVER // 2 - 14)
        self.cover_item = self.art.create_image(0, 0, anchor="nw")
        self.spin(turn, 0.22, lambda: self.playing)

        self.playbar = tk.Canvas(left, width=COVER, height=8, bg=BG, highlightthickness=0)
        self.playbar.pack(anchor="w", pady=(14, 0))
        self.playbar.create_line(4, 4, COVER - 4, 4, fill=PANEL_2, width=8, capstyle="round")
        self.playbar_fill = self.playbar.create_line(4, 4, 4, 4, fill=ACCENT, width=8,
                                                     capstyle="round", state="hidden")
        self.label(left, "The cover gets sharper with every clip.", "small", fg=DIM).pack(anchor="w", pady=(8, 0))

        # Right: stages, controls, guess, hints
        right = tk.Frame(main, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=(22, 0))

        stages = tk.Frame(right, bg=BG)
        stages.pack(fill="x")
        self.stage_tiles = []
        for i, (seconds, _) in enumerate(STAGES):
            tile = RoundedPanel(stages, bg=PANEL_2, padx=14, pady=8)
            tile.pack(side="left", fill="x", expand=True, padx=(0, 0 if i == len(STAGES) - 1 else 8))
            top_label = self.label(tile.inner, f"{seconds}s", "mono_big")
            top_label.pack(anchor="w")
            pts_label = self.label(tile.inner, "", "small")
            pts_label.pack(anchor="w")
            self.stage_tiles.append((tile, top_label, pts_label))

        self.worth = self.label(right, "", "big", fg=MUTED)
        self.worth.pack(anchor="w", pady=(14, 10))

        controls = tk.Frame(right, bg=BG)
        controls.pack(fill="x")
        self.play_button = FlatButton(controls, "Listen", self.listen, self.fonts["h2"],
                                      padx=26, pady=14, radius=16)
        self.play_button.pack(side="left", anchor="center")
        self.timer = tk.Canvas(controls, width=92, height=92, bg=BG, highlightthickness=0)
        self.timer.pack(side="right")
        self.timer.create_oval(8, 8, 84, 84, outline=PANEL_2, width=7)
        self.timer_arc = self.timer.create_arc(8, 8, 84, 84, start=90, extent=0, style="arc", outline=GOLD, width=7)
        self.timer_text = self.timer.create_text(46, 46, text="–", fill=CREAM, font=self.fonts["mono_big"])
        self.label(controls, "time to\nanswer", "small", fg=DIM, justify="right").pack(side="right", padx=(0, 6))

        guess_row = tk.Frame(right, bg=BG)
        guess_row.pack(fill="x", pady=(18, 0))
        self.entry_box = RoundedPanel(guess_row, bg=PANEL_2, padx=14, pady=8, outline=LINE, border=2)
        self.entry_box.pack(side="left", fill="x", expand=True)
        self.entry = tk.Entry(self.entry_box.inner, font=self.fonts["entry"], bg=PANEL_2, fg=CREAM, width=10,
                              disabledbackground=PANEL_2, disabledforeground=DIM, insertbackground=CREAM,
                              relief="flat", bd=0, highlightthickness=0)
        self.entry.pack(fill="x", expand=True, ipady=3)
        self.entry.bind("<Return>", lambda e: self.submit())
        self.entry.bind("<FocusIn>", lambda e: self.entry_box.set_colors(outline=ACCENT))
        self.entry.bind("<FocusOut>", lambda e: self.entry_box.set_colors(outline=LINE))
        self.guess_button = FlatButton(guess_row, "Guess", self.submit, self.fonts["button"], kind="dark", pady=12)
        self.guess_button.pack(side="left", padx=(8, 0))
        self.skip_button = FlatButton(guess_row, "Skip", self.skip, self.fonts["button"], kind="ghost", pady=12)
        self.skip_button.pack(side="left", padx=(4, 0))

        self.feedback = self.label(right, "", "body", fg=MUTED, anchor="w", justify="left", wraplength=440)
        self.feedback.pack(fill="x", pady=(10, 14))

        self.label(right, "HINTS", "eyebrow", fg=DIM).pack(anchor="w", pady=(0, 6))
        hints = tk.Frame(right, bg=BG)
        hints.pack(fill="x")
        self.hint_cards = {}
        for i, (kind, name, blurb) in enumerate([("artist", "Artist", "Reveal who sings it"),
                                                 ("shape", "Title shape", "First letters & length")]):
            card = RoundedPanel(hints, bg=PANEL, padx=14, pady=10)
            card.pack(side="left", fill="both", expand=True, padx=(0, 8 if i == 0 else 0))
            head = tk.Frame(card.inner, bg=PANEL)
            head.pack(fill="x")
            title = self.label(head, name, "bold")
            title.pack(side="left")
            cost = self.label(head, f"−{HINT_COST} pt", "small", fg=ACCENT)
            cost.pack(side="right")
            value = self.label(card.inner, blurb, "body", fg=MUTED, anchor="w", justify="left", wraplength=190)
            value.pack(fill="x", pady=(4, 0))
            for widget in (card, card.inner, head, title, cost, value):
                widget.bind("<Button-1>", lambda e, k=kind: self.use_hint(k))
                widget.configure(cursor="hand2")
            self.hint_cards[kind] = (card, cost, value, blurb)

        self.start_round()

    def song(self):
        return self.songs[self.round]

    def start_round(self):
        self.stage = 0
        self.hints = []
        self.revealed = False
        self.hud_round.config(text=f"SONG {self.round + 1}/{len(self.songs)}")
        self.hud_score.config(text=f"SCORE {self.score}")
        self.feedback.config(text="Press Listen when you're ready.", fg=MUTED)
        self.render_hints()
        self.update_stage()

    def update_stage(self):
        seconds = STAGES[self.stage][0]
        self.art.itemconfig(self.cover_item,
                            image=self.photo(blurred(self.song()["cover"], BLUR[self.stage]), radius=RADIUS + 4))
        self.render_points()
        self.play_button.set_text(f"▶  Listen {seconds} second{'s' if seconds > 1 else ''}")
        self.play_button.set_enabled(True)
        self.entry.config(state="normal")
        self.entry.delete(0, "end")
        self.set_guessing(False)
        self.draw_timer(None)
        self.set_playbar(0)

    def set_playbar(self, share):
        if share <= 0:
            self.playbar.itemconfig(self.playbar_fill, state="hidden")
        else:
            self.playbar.itemconfig(self.playbar_fill, state="normal")
            self.playbar.coords(self.playbar_fill, 4, 4, 4 + (COVER - 8) * min(share, 1), 4)

    def render_points(self):
        for i, (tile, top_label, pts_label) in enumerate(self.stage_tiles):
            if i < self.stage:
                bg, fg, note = PANEL, DIM, "played"
            elif i == self.stage:
                bg, fg, note = ACCENT, INK, f"{pts(points_for(i, len(self.hints)))} · now"
            else:
                bg, fg, note = PANEL_2, CREAM, pts(points_for(i, len(self.hints)))
            tile.set_colors(bg=bg)
            top_label.config(fg=fg)
            pts_label.config(fg=fg, text=note)
        self.worth.config(text=f"This clip is worth {pts(points_for(self.stage, len(self.hints)))}")

    def render_hints(self):
        song = self.songs[self.round]
        for kind, (card, cost, value, blurb) in self.hint_cards.items():
            used = kind in self.hints
            card.set_colors(bg=PANEL_2 if used else PANEL)
            cost.config(text="used" if used else f"−{HINT_COST} pt", fg=DIM if used else ACCENT)
            if not used:
                value.config(text=blurb, fg=MUTED, font=self.fonts["body"], wraplength=190)
            elif kind == "artist":
                value.config(text=song["artists"], fg=GOLD, font=self.fonts["h2"], wraplength=190)
            else:
                value.config(text=title_shape(song["title"]), fg=GOLD, font=self.fonts["mono"], wraplength=250)
            card.refit()

    def set_guessing(self, on):
        self.guessing = on
        self.entry.config(state="normal" if on else "disabled")
        self.guess_button.set_enabled(on)
        self.skip_button.set_enabled(on)

    def listen(self):
        """Play the clip for this stage. It can be replayed as often as you like;
        the answer timer starts after the first play and keeps running during replays."""
        seconds = STAGES[self.stage][0]
        song = self.song()
        replay = self.guessing
        stage, round_number = self.stage, self.round
        self.play_button.set_enabled(False)
        if not replay:
            self.feedback.config(text="Listen closely…", fg=MUTED)
        self.playing = True
        started_at = time.time()

        def grow():
            share = (time.time() - started_at) / seconds
            self.set_playbar(share)
            if share < 1 and self.playing:
                self.later("playbar", 30, grow)

        grow()

        def done(started, error):
            self.playing = False
            if self.revealed or (stage, round_number) != (self.stage, self.round):
                return  # the round moved on while the clip was playing
            self.play_button.set_enabled(True)
            if error:
                print("Spotify error while playing:", repr(error))
                self.feedback.config(text=f"Spotify error: {error}", fg=ACCENT)
                return
            if not started:
                self.feedback.config(text="Spotify did not start playing. Is the Spotify app open "
                                          "and logged in to the same account?", fg=ACCENT)
                return
            self.set_playbar(1)
            self.play_button.set_text(f"↻  Listen again · {seconds}s")
            self.entry.focus_set()
            if not replay:
                self.feedback.config(text="Type the song title and press Enter. You can replay the clip.", fg=MUTED)
                self.set_guessing(True)
                self.start_timer()

        self.background(lambda: self.backend.play(song, seconds), done)

    # ----- timer -----

    def start_timer(self):
        deadline = time.time() + GUESS_SECONDS

        def tick():
            left = max(0.0, deadline - time.time())
            self.draw_timer(left)
            if left <= 0:
                self.submit(timed_out=True)
            else:
                self.later("timer", 100, tick)

        tick()

    def draw_timer(self, left):
        if left is None:  # idle
            self.timer.itemconfig(self.timer_arc, extent=0)
            self.timer.itemconfig(self.timer_text, text="–", fill=DIM)
            return
        colour = ACCENT if left <= 5 else GOLD
        self.timer.itemconfig(self.timer_arc, extent=-min(359.9, 360 * left / GUESS_SECONDS), outline=colour)
        self.timer.itemconfig(self.timer_text, text=str(math.ceil(left)), fill=colour if left <= 5 else CREAM)

    # ----- guessing, hints, reveal -----

    def skip(self):
        self.entry.delete(0, "end")
        self.submit()

    def submit(self, timed_out=False):
        if not self.guessing:
            return
        if self.playing:  # a replay is still running; answer once it has finished
            if timed_out:
                self.later("timer", 100, lambda: self.submit(timed_out=True))
            else:
                self.feedback.config(text="Wait for the clip to finish, then guess.", fg=MUTED)
            return
        self.cancel("timer")
        guess = self.entry.get().strip()
        self.set_guessing(False)
        song = self.song()

        if is_correct(guess, song["title"]):
            points = points_for(self.stage, len(self.hints))
            self.score += points
            self.finish_round("correct", points)
            return
        if self.stage + 1 >= len(STAGES):
            self.finish_round("missed", 0)
            return

        self.stage += 1
        self.update_stage()
        if guess:
            message, colour = f"“{shorten(guess, 40)}” isn't it.", ACCENT
        else:
            message, colour = ("Time's up!" if timed_out else "Skipped."), MUTED
        self.feedback.config(text=f"{message} Next up: a {STAGES[self.stage][0]}-second clip.", fg=colour)

    def use_hint(self, kind):
        if kind in self.hints or self.revealed:
            return
        self.hints.append(kind)
        self.render_hints()
        self.render_points()

    def finish_round(self, result, points):
        self.revealed = True
        song = self.song()
        self.history.append({**song, "result": result, "points": points, "seconds": STAGES[self.stage][0]})
        self.hud_score.config(text=f"SCORE {self.score}")
        self.art.itemconfig(self.cover_item, image=self.photo(song["cover"], radius=RADIUS + 4))
        self.play_button.set_enabled(False)
        self.draw_timer(None)
        self.show_reveal(song, result, points)

    def show_reveal(self, song, result, points):
        overlay = RoundedPanel(self.body, bg=PANEL, radius=22, padx=34, pady=28, outline=LINE, border=1)
        overlay.place(relx=0.5, rely=0.5, anchor="center")
        card = overlay.inner
        tk.Label(card, image=self.photo(song["cover"].resize((190, 190)), radius=RADIUS), bg=PANEL).pack()
        if result == "correct":
            headline, colour = f"Correct!  +{pts(points)}", GOOD
        else:
            headline, colour = "Not this time", ACCENT
        self.label(card, headline.upper(), "eyebrow", fg=colour).pack(pady=(16, 4))
        self.label(card, song["title"], "h1", wraplength=420).pack()
        self.label(card, song["artists"], "big", wraplength=420).pack(pady=(2, 0))
        self.label(card, song["album"], "small", fg=MUTED, wraplength=420).pack(pady=(2, 18))

        last = self.round + 1 >= len(self.songs)

        def next_song():
            self.unbind("<Return>")
            overlay.destroy()
            self.round += 1
            if last:
                self.show_results()
            else:
                self.start_round()

        FlatButton(card, "See results  →" if last else "Next song  →", next_song,
                   self.fonts["button"], padx=26, pady=12).pack()
        self.bind("<Return>", lambda e: next_song())
        overlay.focus_set()

    # ----- results screen -----

    def show_results(self):
        self.new_screen()
        max_score = len(self.history) * STAGES[0][1]
        page = tk.Frame(self.body, bg=BG)
        page.pack(fill="both", expand=True, padx=60, pady=(34, 30))

        head = tk.Frame(page, bg=BG)
        head.pack(fill="x")
        text = tk.Frame(head, bg=BG)
        text.pack(side="left")
        self.label(text, "GAME OVER", "eyebrow", fg=ACCENT).pack(anchor="w")
        score_row = tk.Frame(text, bg=BG)
        score_row.pack(anchor="w")
        self.label(score_row, str(self.score), "score", fg=GOLD).pack(side="left")
        self.label(score_row, f"/{max_score}", "h1", fg=MUTED).pack(side="left", anchor="s", pady=(0, 18))
        correct = sum(item["result"] == "correct" for item in self.history)
        self.label(text, f"{verdict(self.score, max_score)}  ·  {correct}/{len(self.history)} named",
                   "big", fg=MUTED).pack(anchor="w")

        buttons = tk.Frame(head, bg=BG)
        buttons.pack(side="right", anchor="s")
        FlatButton(buttons, "Play again  ↻", self.play_again, self.fonts["button"], padx=24, pady=12).pack(side="left")
        FlatButton(buttons, "Cover", self.show_cover, self.fonts["button"], kind="ghost", pady=12).pack(side="left", padx=(6, 0))

        grid = tk.Frame(page, bg=BG)
        grid.pack(fill="both", expand=True, pady=(24, 0))
        grid.columnconfigure(0, weight=1, uniform="col")
        grid.columnconfigure(1, weight=1, uniform="col")
        half = math.ceil(len(self.history) / 2)
        for i, item in enumerate(self.history):
            row = RoundedPanel(grid, bg=PANEL, padx=12, pady=8)
            row.grid(row=i % half, column=i // half, sticky="ew", padx=(0, 10 if i < half else 0), pady=(0, 8))
            inner = row.inner
            self.label(inner, f"{i + 1:02d}", "mono", fg=DIM).pack(side="left")
            tk.Label(inner, image=self.photo(item["cover"].resize((46, 46)), radius=8), bg=PANEL).pack(side="left", padx=12)
            if item["result"] == "correct":
                badge, colour = f"+{item['points']} · {item['seconds']}s", GOOD
            else:
                badge, colour = "missed", ACCENT
            self.label(inner, badge, "mono", fg=colour).pack(side="right")
            words = tk.Frame(inner, bg=PANEL)
            words.pack(side="left", fill="x", expand=True)
            self.label(words, shorten(item["title"], 30), "bold").pack(anchor="w")
            self.label(words, shorten(item["artists"], 34), "small", fg=MUTED).pack(anchor="w")

    def play_again(self):
        self.show_cover()
        self.start_game()


def main():
    App(demo="--demo" in sys.argv[1:]).mainloop()


if __name__ == "__main__":
    main()
