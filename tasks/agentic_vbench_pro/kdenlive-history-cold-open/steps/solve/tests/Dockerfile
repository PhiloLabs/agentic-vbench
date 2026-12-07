# Grader for kdenlive-history-cold-open (separate verifier). It re-renders the
# delivered project, so it carries the exact stack the task was calibrated on:
# Kdenlive 26.08.1 AppImage (melt 7.41, its ffmpeg 8.1, frei0r).
FROM python:3.12-slim-bookworm
ARG KDENLIVE_URL=https://download.kde.org/stable/kdenlive/26.08/linux/kdenlive-26.08.1-x86_64.AppImage
ARG KDENLIVE_SHA256=354570ab360fcc4e6ef2825754489a2f24ba73068ecd5b9dc911c72df20a25de
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl fontconfig fonts-dejavu \
        libgl1 libegl1 libopengl0 libglib2.0-0 libfontconfig1 libxkbcommon0 libdbus-1-3 libx11-6 libxext6 libxrender1 \
        libasound2 libpulse0 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libxcb-xkb1 \
        libxkbcommon-x11-0 libsm6 libice6 libharfbuzz0b libfreetype6 \
    && rm -rf /var/lib/apt/lists/*
RUN mkdir -p /opt/kdenlive/bin && cd /opt/kdenlive \
 && curl -fsSL --retry 3 -o kdenlive.AppImage "$KDENLIVE_URL" \
 && echo "$KDENLIVE_SHA256  kdenlive.AppImage" | sha256sum -c - \
 && chmod +x kdenlive.AppImage && ./kdenlive.AppImage --appimage-extract > /dev/null && rm kdenlive.AppImage \
 && for t in melt ffmpeg ffprobe; do \
      printf '#!/bin/bash\nthis_dir=/opt/kdenlive/squashfs-root\nsource /opt/kdenlive/squashfs-root/apprun-hooks/craft-runenv-hook.sh\nexport QT_QPA_PLATFORM=offscreen\nexec /opt/kdenlive/squashfs-root/usr/bin/%s "$@"\n' "$t" > bin/$t; \
      chmod +x bin/$t; done \
 && bin/melt -version | head -n 1 && bin/ffmpeg -version | head -n 1
ENV PATH=/opt/kdenlive/bin:$PATH \
    FREI0R_PATH=/opt/kdenlive/squashfs-root/usr/lib/frei0r-1 \
    PYTHONDONTWRITEBYTECODE=1
RUN pip install --no-cache-dir numpy==2.2.6 scipy==1.15.3 pillow==11.2.1
# data/ is fetched from the dataset at the revision pinned in materials.json, every file
# SHA256-checked; the token for the private dataset is an optional build secret (hf_token).
COPY . /tests/
RUN --mount=type=secret,id=hf_token,required=false python3 /tests/fetch_materials.py /tests/materials.json /tests/data
RUN mkdir -p /root/.fonts && cp /tests/data/tasks/*/assets/fonts/*.?tf /root/.fonts/ && fc-cache -f > /dev/null
