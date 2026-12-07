# Grader for the desktop-app tasks (separate verifier; no app, no GPU): reads the
# delivered project file (.prproj gzip XML / .drt zipped XML) and the render.
# Same recipe as scripts/pro/images/grader-gui.
FROM mwader/static-ffmpeg:8.1.2@sha256:33f770f812cbfc3de96c547157fc9faf8bd95a36481753439ffa761045167585 AS ffmpeg
FROM python:3.12-slim-bookworm
COPY --from=ffmpeg /ffmpeg /ffprobe /usr/local/bin/
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates procps && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.7.1 \
 && pip install --no-cache-dir numpy==2.2.6 opencv-python-headless==4.11.0.86 scikit-image==0.25.2 openai-whisper==20250625
RUN python -c "import whisper; whisper.load_model('small.en'); whisper.load_model('small')"
ENV PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=4
# data/ is fetched from the dataset at the revision pinned in materials.json, every file
# SHA256-checked; the token for the private dataset is an optional build secret (hf_token).
COPY . /tests/
RUN --mount=type=secret,id=hf_token,required=false python3 /tests/fetch_materials.py /tests/materials.json /tests/data
