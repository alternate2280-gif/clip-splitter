FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
# yt-dlp needs a JavaScript runtime for YouTube
COPY --from=denoland/deno:bin /deno /usr/local/bin/deno

RUN useradd -m -u 1000 user
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -U -r requirements.txt
COPY --chown=user . .
# Let the app user write its clips folder
RUN mkdir -p /app/web_clips && chown -R user:user /app
USER user

ENV PORT=7860
EXPOSE 7860
# One worker (jobs are kept in memory) with several threads so the page stays responsive
CMD gunicorn --workers 1 --threads 8 --timeout 0 --bind 0.0.0.0:${PORT} app:app
