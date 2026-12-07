# Grader for noapp-studio-story-reel (separate verifier): shot, sound, picture
# and text measures on CPU plus Gemini judge passes (key from GEMINI_API_KEY).
FROM mwader/static-ffmpeg:8.1.2@sha256:33f770f812cbfc3de96c547157fc9faf8bd95a36481753439ffa761045167585 AS ffmpeg
FROM python:3.12-slim-bookworm
COPY --from=ffmpeg /ffmpeg /ffprobe /usr/local/bin/
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates tesseract-ocr libgl1 libglib2.0-0 libsndfile1 procps \
    && rm -rf /var/lib/apt/lists/*
# data/ (the grader package: verifier/ with its measures, stored judgements and probe fixtures, GT/, assets/) is
# fetched from the dataset at the revision pinned in materials.json, every file SHA256-checked; the token for the
# private dataset is an optional build secret (hf_token).
COPY . /tests/
RUN --mount=type=secret,id=hf_token,required=false python3 /tests/fetch_materials.py /tests/materials.json /tests/data
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r /tests/data/verifier/lib/requirements.txt
# Models the measures load, fetched at build time so grading needs no download.
RUN python3 -c "import whisper; whisper.load_model('small')" \
 && python3 -c "from demucs.pretrained import get_model; get_model('htdemucs')"
ENV PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=8
