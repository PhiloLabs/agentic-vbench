# Agent image for noapp-studio-story-reel: no editing app, only shell media
# tools. Reproduces the record no-app sandbox (Ubuntu 24.04, ffmpeg 8.1, melt,
# sox, ImageMagick, Node 22 + hyperframes + headless Chrome, Python media
# stack). Agent CLIs are installed by Harbor, not here.
# Base images are pinned by tag (and the ffmpeg stage by digest); tools by version below.
FROM mwader/static-ffmpeg:8.1.2@sha256:33f770f812cbfc3de96c547157fc9faf8bd95a36481753439ffa761045167585 AS ffmpeg
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive PUPPETEER_CACHE_DIR=/opt/puppeteer
# Toolset pinned (versions as resolved on 2026-12-07) so every rebuild gives the agent the same tools.
ARG NODE_VERSION=22.23.5
ARG NODE_SHA256=cdeb8670a0c81f51b4dc4ac61919f9b1ad917b304bf8221eb939570663d240f8
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl ca-certificates xz-utils git jq unzip procps psmisc sox libsox-fmt-all imagemagick melt frei0r-plugins \
        fonts-dejavu fonts-liberation fontconfig bc libnss3 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libdrm2 \
        libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2t64 libpango-1.0-0 libcairo2 \
        python3-pip python3-venv file \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL -o /tmp/node.tar.xz https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-x64.tar.xz \
    && echo "${NODE_SHA256}  /tmp/node.tar.xz" | sha256sum -c - \
    && tar -xJf /tmp/node.tar.xz -C /usr/local --strip-components=1 --exclude CHANGELOG.md --exclude LICENSE --exclude README.md \
    && rm /tmp/node.tar.xz && node --version
COPY --from=ffmpeg /ffmpeg /ffprobe /usr/local/bin/
RUN npm i -g hyperframes@0.10.18 \
 && mkdir -p /opt/puppeteer && npx -y puppeteer@26.0.0 browsers install chrome-headless-shell && chmod -R a+rX /opt/puppeteer
RUN printf 'av<18\n' > /etc/pip_constraints.txt \
 && printf '[global]\nconstraint = /etc/pip_constraints.txt\nbreak-system-packages = true\n' > /etc/pip.conf \
 && pip install --no-cache-dir numpy==2.5.5 scipy==1.18.1 pillow==11.3.0 opencv-python-headless==5.1.0.95 moviepy==2.2.1 \
        psd-tools==1.27.0 jsonschema==4.26.0 librosa==1.0.1 soundfile==0.14.0 pydub==0.25.1 matplotlib==3.11.2 \
        imageio==2.38.2 imageio-ffmpeg==0.8.2
# /baked = the agent-visible task folder (brief, EDL schema + validator, media; no answer key), fetched from the
# dataset at the revision pinned in materials.json, every file SHA256-checked; the token for the private dataset is an
# optional build secret (hf_token).
COPY materials.json fetch_materials.py /opt/avb/
RUN --mount=type=secret,id=hf_token,required=false python3 /opt/avb/fetch_materials.py /opt/avb/materials.json /baked
WORKDIR /workspace
RUN mkdir -p /workspace/materials /workspace/output /workspace/work
