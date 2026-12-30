"""
Name That Hit - guess the song from a 1, 3 or 5 second clip (terminal version)

Setup:
    pip install spotipy

Put your Spotify app settings in a .env file next to this script:
    SPOTIPY_CLIENT_ID, SPOTIPY_CLIENT_SECRET, SPOTIPY_REDIRECT_URI

The Spotify app must be open on your computer or phone before you play.

AI use (CS50 citation): this file was written with the help of an AI assistant
(Claude by Anthropic). Claude helped write and debug the .env loader, the title
cleaning and difflib comparison, the fallback to my own Top 50 playlist and the
fix for starting songs inside their playlist. The game idea and rules are mine.
"""

import logging
import os
import random
import re
import time
import unicodedata
from difflib import SequenceMatcher

import spotipy
from spotipy.oauth2 import SpotifyOAuth

GAME_NAME = "Name That Hit"
TOP_50_ID = "37i9dQZEVXbMDoHDwVN2tF"  # Spotify's official "Top 50 - Global"
TOP_50_NAME = "top 50"  # fallback: your own playlist whose name contains this

SCOPE = (
    "user-read-playback-state user-modify-playback-state "
    "playlist-read-private playlist-read-collaborative"
)
ROUNDS = 10
STAGES = [(1, 5), (3, 3), (5, 1)]  # (seconds played, points)
THRESHOLD = 0.8  # 0-1; a guess at least this similar counts as correct


def load_env():
    """Read KEY=value lines from .env so the secrets never live in the code."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"'))


def normalize(title):
    """Make a song title easier to compare."""
    title = title.replace("ı", "i").replace("I", "i").casefold()
    title = re.sub(r"\(.*?\)|\[.*?\]", "", title)  # (feat. X), [Remastered]
    title = title.split(" - ")[0]  # "Song - Remastered 2011"
    title = unicodedata.normalize("NFKD", title)
    title = "".join(c for c in title if not unicodedata.combining(c))  # é->e, ş->s
    title = re.sub(r"[^\w\s]", "", title)
    return " ".join(title.split())


def similarity(guess, title):
    return SequenceMatcher(None, normalize(guess), normalize(title)).ratio()


def pick_device(sp):
    devices = sp.devices()["devices"]
    for device in devices:
        if device["is_active"]:
            return device["id"]
    if not devices:
        return None

    # No device is active yet; wake one up so it accepts play/pause commands
    device_id = devices[0]["id"]
    sp.transfer_playback(device_id, force_play=False)
    time.sleep(1)
    return device_id


def get_tracks(sp, playlist_id):
    tracks = []
    results = sp.playlist_items(playlist_id, additional_types=("track",))
    while results:
        for item in results["items"]:
            track = item.get("track") or item.get("item")
            if track and track.get("type") == "track" and not track.get("is_local"):
                tracks.append(track)
        results = sp.next(results) if results["next"] else None
    return tracks


def find_own_top_50(sp):
    results = sp.current_user_playlists(limit=50)
    while results:
        for playlist in results["items"]:
            if playlist and TOP_50_NAME in playlist["name"].casefold():
                return playlist["id"]
        results = sp.next(results) if results["next"] else None
    return None


def get_top_50(sp):
    """Try the official Top 50 first; Spotify blocks it for new apps, so fall back to a copy."""
    logger = logging.getLogger("spotipy.client")
    level = logger.level
    logger.setLevel(logging.CRITICAL)
    try:
        return TOP_50_ID, get_tracks(sp, TOP_50_ID)
    except spotipy.SpotifyException:
        pass
    finally:
        logger.setLevel(level)

    playlist_id = find_own_top_50(sp)
    if playlist_id:
        return playlist_id, get_tracks(sp, playlist_id)
    return None, []


def play_clip(sp, device_id, playlist_id, uri, seconds):
    # Some Spotify desktop apps ignore a bare track URI, so start it inside its playlist
    sp.start_playback(
        device_id=device_id,
        context_uri=f"spotify:playlist:{playlist_id}",
        offset={"uri": uri},
        position_ms=0,
    )

    # The command travels over the internet; wait until the song has really started
    started = False
    progress = 0
    deadline = time.time() + 5
    while time.time() < deadline:
        state = sp.current_playback()
        if state and state.get("is_playing") and state.get("item") and state["item"]["uri"] == uri:
            started = True
            progress = state.get("progress_ms") or 0
            break
        time.sleep(0.1)

    if started:
        time.sleep(max(0, seconds - progress / 1000))
    else:
        print("(Spotify did not start playing. Is the Spotify app open?)")
    pause(sp, device_id)
    return started


def pause(sp, device_id):
    # Spotify answers 403 "Restriction violated" when nothing is playing; that's harmless
    logger = logging.getLogger("spotipy.client")
    level = logger.level
    logger.setLevel(logging.CRITICAL)
    try:
        sp.pause_playback(device_id=device_id)
    except spotipy.SpotifyException:
        pass
    finally:
        logger.setLevel(level)


def play_round(sp, device_id, playlist_id, track, number, total_rounds):
    title = track["name"]
    artists = ", ".join(a["name"] for a in track["artists"])
    print(f"\n=== Song {number}/{total_rounds} ===")

    for seconds, points in STAGES:
        input(f"Press Enter to listen for {seconds} second{'s' if seconds > 1 else ''}...")
        play_clip(sp, device_id, playlist_id, track["uri"], seconds)
        guess = input("Your guess (leave empty to skip): ").strip()
        if guess:
            if similarity(guess, title) >= THRESHOLD:
                print(f"Correct! {title} - {artists}  (+{points} points)")
                return points
            print("Wrong.")

    print(f"Answer: {title} - {artists}")
    return 0


def main():
    print(f"Welcome to {GAME_NAME}!")
    load_env()
    if not os.environ.get("SPOTIPY_CLIENT_ID") or not os.environ.get("SPOTIPY_CLIENT_SECRET"):
        print("Fill in SPOTIPY_CLIENT_ID and SPOTIPY_CLIENT_SECRET in the .env file first.")
        return

    sp =spotipy.Spotify(auth_manager=SpotifyOAuth(scope=SCOPE))

    device_id = pick_device(sp)
    if not device_id:
        print("No Spotify device found. Open the Spotify app and try again.")
        return

    playlist_id, tracks = get_top_50(sp)
    if not tracks:
        print(
            "Could not load the Top 50 playlist. Spotify does not let new apps read it,\n"
            "so in the Spotify app open \"Top 50 - Global\", select all songs (Ctrl+A),\n"
            "add them to a new playlist named \"Top 50\" and run the game again."
        )
        return

    total_rounds = min(ROUNDS, len(tracks))
    chosen = random.sample(tracks, total_rounds)

    print("\nTip: the song title shows up in the Spotify app, so don't look at it!")
    score = 0
    for number, track in enumerate(chosen, 1):
        score += play_round(sp, device_id, playlist_id, track, number, total_rounds)

    print(f"\nGame over! Your score: {score}/{total_rounds * STAGES[0][1]}")


if __name__ == "__main__":
    main()
