# Operator image: where Harbor installs and runs the agent CLI. The app runs on the desktop (environment/desktop/,
# docs/PRO_WINDOWS.md); this image holds no materials. The agent reaches the desktop only through the stdio MCP servers
# `avb-desktop-mcp computer|shell`, which talk to the desktop's agent gate ($AVB_DESKTOP_URL, $AVB_DESKTOP_TOKEN).
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir mcp==1.26.0
COPY avb-desktop-mcp /usr/local/bin/avb-desktop-mcp
RUN chmod 755 /usr/local/bin/avb-desktop-mcp
WORKDIR /workspace
RUN mkdir -p /workspace/output
