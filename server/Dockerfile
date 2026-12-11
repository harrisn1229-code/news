FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates util-linux \
 && rm -rf /var/lib/apt/lists/*

# Deno: external JS runtime YouTube extraction needs (yt-dlp[default] brings yt-dlp-ejs)
COPY --from=denoland/deno:bin /deno /usr/local/bin/deno

RUN pip install --no-cache-dir "yt-dlp[default]" mutagen

WORKDIR /app
COPY app.py entrypoint.sh ./
RUN chmod +x entrypoint.sh

ENV PORT=8765 DOWNLOAD_DIR=/downloads DATA_DIR=/data PYTHONUNBUFFERED=1
EXPOSE 8765
ENTRYPOINT ["/app/entrypoint.sh"]
