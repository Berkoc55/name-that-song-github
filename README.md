# Name That Song

#### Video Demo: <(https://youtu.be/BZmYCisaZa0)>

#### Description:

Name That Song is a music guessing game written in Python. It picks 10 random songs from Spotify's "Top 50 - Global" playlist and plays a very short clip of each one through your own Spotify app. First you hear 1 second, then 3 seconds, then 5 seconds. The faster you guess the title, the more points you get: 5 points after the 1 second clip, 3 points after the 3 second clip and 1 point after the 5 second clip. If you can't guess it after all three clips, you get nothing and the answer is shown.

I use Spotify a lot and I like trying to recognise a song from its first few notes, so I wanted to turn that into a game. I also wanted a project that works with a real online service, so I could learn how a Python program talks to an API.

The game has two versions. The first one runs in the terminal. The second one opens a window with a cover screen, a blurred album cover, a timer and hints.

![Cover screen](screenshots/cover.png)

## How it works

The game uses the Spotify Web API through the `spotipy` library. Spotify does not let you download songs, so the game can't play the audio itself. Instead it sends commands to the Spotify app that is open on your computer or phone: "start this song at 0 seconds", then waits, then "pause". Because these commands go over the internet, there is a small delay before the song really starts. To fix this, the game checks the playback state again and again until the song is actually playing, and only then starts counting the seconds.

Song titles on Spotify are often messy, for example `Song Name (feat. Someone) - Remastered 2011`. So before comparing my guess with the real title, the game removes everything in brackets, everything after " - ", accents and punctuation, and makes everything lowercase. Then it uses `SequenceMatcher` from `difflib` to measure how similar the two strings are. If the similarity is 0.8 or more, the guess counts as correct. This way a small typo does not cost you the points, but a completely different title is still wrong. I also had to handle the Turkish "ı" and "I" letters separately, because `casefold()` does not turn them into a normal "i".

## Files

**name_that_hit.py** is the main game logic and the terminal version. It reads the Spotify keys from the `.env` file, finds an active Spotify device, loads the Top 50 playlist, plays the clips and checks the answers. Important functions:

- `load_env()` reads `KEY=value` lines from `.env` so the secret keys are not written in the code.
- `normalize()` and `similarity()` clean up song titles and compare a guess with the real title.
- `pick_device()` finds the Spotify app to play on. If no device is active, it wakes one up.
- `get_top_50()` loads the official playlist. New Spotify apps are not allowed to read Spotify's own playlists anymore, so if that fails the game looks for a playlist in your account with "top 50" in its name.
- `play_clip()` starts the song inside its playlist, waits until it really plays, then pauses after the right number of seconds.
- `play_round()` and `main()` run the game in the terminal.

**name_that_hit_gui.py** is the window version, made with `tkinter`. It does not repeat the Spotify code. It imports the functions above from `name_that_hit.py`. It adds:

- a cover screen with the project details and the rules,
- the album cover of the song, which starts very blurred and gets sharper after every clip,
- a 15 second timer to answer after each clip,
- two hints: the artist name, or the "shape" of the title (first letters and length). Each hint costs 1 point,
- a replay button, so you can listen to the same clip again,
- a results screen with every song and how many points you got,
- a `--demo` mode with fake songs, so the screens can be tried without Spotify.

![Game screen](screenshots/game.png)

**requirements.txt** lists the libraries to install. **.env.example** shows which Spotify keys are needed. **.gitignore** makes sure the real `.env` file and the `.cache` login token are never uploaded.

## Design choices

I wanted the whole project to be in Python, so the window version uses `tkinter` instead of a website with HTML and JavaScript. Playing a clip takes a few seconds, so in the window version the clip plays in a background thread. This way the window does not freeze while the music is playing.

Short clips with decreasing points (5, 3, 1) reward players who recognise a song quickly. Hints cost a point each, so using one is a real choice and not a free answer, and a correct answer is never worth less than 1 point.

The hardest problem was that my Spotify desktop app accepted the "play this song" command without any error but never actually played anything. After testing different ways of starting playback, I found that starting the same song inside its playlist (a `context_uri` with an `offset`) works every time, so `play_clip()` uses that method. I also decided not to let the game crash when Spotify refuses to share its official Top 50 playlist. Instead it falls back to a copy of the playlist in my own account. The downside is that this copy has to be updated by hand from time to time.

Another choice was where to keep the Spotify keys. I put them in a `.env` file that is ignored by Git, so they never end up on GitHub.

## How to run

1. Create an app on the Spotify Developer Dashboard and add `http://127.0.0.1:8888/callback` as a Redirect URI.
2. Copy `.env.example` to `.env` and fill in your Client ID and Client Secret.
3. Install the libraries: `pip install -r requirements.txt`
4. Open the Spotify app (Spotify Premium is needed to control playback).
5. Run `python name_that_hit_gui.py` for the window version, or `python name_that_hit.py` for the terminal version.

To try the screens without Spotify: `python name_that_hit_gui.py --demo`

## Use of AI

CS50 allows AI tools for the final project as long as they are cited. I used an AI assistant (Claude by Anthropic) throughout this project. The game idea and its rules (1, 3 and 5 second clips, 5/3/1 points, songs only from the Top 50) are mine. For `name_that_hit.py`, Claude helped me write and debug the code: the `.env` loader, the title cleaning and `difflib` comparison, the fallback to my own Top 50 playlist and the fix for playing songs inside their playlist, which we found by testing together on my computer. The window version, `name_that_hit_gui.py`, was also written with Claude's help based on my instructions: I asked for the cover screen, the blurred album cover, the timer, the hints and the replay button, and tested and changed it until it worked the way I wanted. Claude also helped me write this README. This is noted in comments at the top of both Python files as well.

**Name:** Berk Kalfaoğlu
**GitHub:** Berkoc55
**edX:** berkoc799
**City, Country:** Istanbul, Türkiye
