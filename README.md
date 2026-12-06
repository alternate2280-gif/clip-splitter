---
title: Clip Splitter
emoji: ✂️
colorFrom: red
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# Clip Splitter

Paste a YouTube link (one you own or have permission to use) and get it cut into
61 or 62 second clips you can download.

Settings (optional, under the Space's Settings > Variables and secrets):

- `YOUTUBE_COOKIES` (secret): contents of a cookies.txt file, if YouTube blocks the server.
- `MAX_VIDEO_MINUTES`: longest video allowed (default 120).
- `KEEP_HOURS`: how long clips are kept before being deleted (default 2).
