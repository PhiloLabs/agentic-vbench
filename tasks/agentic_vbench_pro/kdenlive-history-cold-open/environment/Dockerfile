# Agent image for kdenlive-history-cold-open: Kdenlive 26.08.1 (AppImage, melt
# 7.41, ffmpeg 8.1) on a virtual display (Xvfb + openbox, 1920x1200, Mesa
# llvmpipe), as on the record run machines. The agent drives Kdenlive through
# the desktop MCP server and also has this shell.
FROM ubuntu:24.04
ARG KDENLIVE_URL=https://download.kde.org/stable/kdenlive/26.08/linux/kdenlive-26.08.1-x86_64.AppImage
ARG KDENLIVE_SHA256=354570ab360fcc4e6ef2825754489a2f24ba73068ecd5b9dc911c72df20a25de
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        xvfb openbox wmctrl xdotool scrot x11-utils x11-xserver-utils dbus-x11 pulseaudio pulseaudio-utils \
        libgl1 libegl1 libopengl0 libglx-mesa0 libgl1-mesa-dri mesa-utils \
        libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-xinerama0 libxcb-xkb1 \
        libxcb-shape0 libxkbcommon-x11-0 libnss3 libasound2t64 libpulse0 libglib2.0-0t64 libfontconfig1 libdbus-1-3 \
        fonts-dejavu fonts-liberation fontconfig curl ca-certificates python3 python3-venv jq unzip \
    && rm -rf /var/lib/apt/lists/*
RUN mkdir -p /opt/kdenlive/bin && cd /opt/kdenlive \
 && curl -fsSL --retry 3 -o kdenlive.AppImage "$KDENLIVE_URL" \
 && echo "$KDENLIVE_SHA256  kdenlive.AppImage" | sha256sum -c - \
 && chmod +x kdenlive.AppImage && ./kdenlive.AppImage --appimage-extract > /dev/null && rm kdenlive.AppImage \
 && printf '#!/bin/bash\nexec /opt/kdenlive/squashfs-root/AppRun "$@"\n' > bin/kdenlive && chmod +x bin/kdenlive \
 && for t in melt ffmpeg ffprobe; do \
      printf '#!/bin/bash\nthis_dir=/opt/kdenlive/squashfs-root\nsource /opt/kdenlive/squashfs-root/apprun-hooks/craft-runenv-hook.sh\nexec /opt/kdenlive/squashfs-root/usr/bin/%s "$@"\n' "$t" > bin/$t; \
      chmod +x bin/$t; done \
 && bin/melt -version | head -n 1
ENV PATH=/opt/kdenlive/bin:$PATH DISPLAY=:1
# The desktop MCP server the agent drives Kdenlive with (stdio; pinned deps in its own venv).
RUN python3 -m venv /opt/avb/venv && /opt/avb/venv/bin/pip install --no-cache-dir mcp==1.26.0 pillow==11.2.1
COPY desktop/avb_desktop_mcp.py desktop/start_desktop.sh /opt/avb/
RUN printf '#!/bin/bash\nexec /opt/avb/venv/bin/python /opt/avb/avb_desktop_mcp.py "$@"\n' > /usr/local/bin/avb-desktop-mcp \
 && chmod +x /usr/local/bin/avb-desktop-mcp /opt/avb/start_desktop.sh
# /baked = the agent-visible task folder (brief, knowledge, starter project, assets + fonts; no answer key),
# fetched from the dataset at the revision pinned in materials.json, every file SHA256-checked; the token for the
# private dataset is an optional build secret (hf_token).
COPY materials.json fetch_materials.py /opt/avb/
RUN --mount=type=secret,id=hf_token,required=false python3 /opt/avb/fetch_materials.py /opt/avb/materials.json /baked
RUN mkdir -p /root/.fonts && cp /baked/assets/fonts/*.?tf /root/.fonts/ && fc-cache -f > /dev/null
WORKDIR /workspace
RUN mkdir -p /workspace/materials /workspace/output /workspace/work
