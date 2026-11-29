#!/bin/sh
# Open Spotify and start playing, with the command-line tool inside Spotify.app.
spotify=/Applications/Spotify.app/Contents/MacOS/spotify_cli
"$spotify" open && sleep 3 && "$spotify" play
