# Grader image for the Windows/macOS app tasks (Resolve: resolve-dinner-scene-cut, resolve-kitchen-scene-fine-cut; Premiere: premiere-padel-club-recap).
# graders read the delivered .drt (zipped XML) and the render. Build:  docker build -t avbp-grader-gui scripts/pro/images/grader-gui
FROM mwader/static-ffmpeg:8.1.2@sha256:33f770f812cbfc3de96c547157fc9faf8bd95a36481753439ffa761045167585 AS ffmpeg
FROM python:3.12-slim-bookworm
COPY --from=ffmpeg /ffmpeg /ffprobe /usr/local/bin/
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates procps && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.7.1 \
 && pip install --no-cache-dir numpy==2.2.6 opencv-python-headless==4.11.0.86 scikit-image==0.25.2 openai-whisper==20250625
# whisper models the graders use (det ASR: small.en; judge pack: small), cached at build time
RUN python -c "import whisper; whisper.load_model('small.en'); whisper.load_model('small')"
ENV PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=4
WORKDIR /w
