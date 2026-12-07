"""Harbor's Docker environment, with the Hugging Face token handed to image builds as a build secret.

The Docker counterpart of modal_hf.py: task images fetch their materials from the private dataset at a pinned revision
(`fetch_materials.py` reads /run/secrets/hf_token). Harbor 0.28 builds Docker images through compose with no secrets, so
when HF_TOKEN is set in the launching shell this class adds a compose overlay that mounts it as the build secret `hf_token`
(compose reads it from the environment; it is never written into a layer or a file). `./avb` selects this class for pro
tasks on Docker when HF_TOKEN is set."""
import os
from pathlib import Path

from harbor.environments.docker.docker import DockerEnvironment

OVERLAY = Path(__file__).with_name("docker_hf_secret.yaml")


class DockerHF(DockerEnvironment):
    def __init__(self, *args, extra_docker_compose=None, **kwargs):
        extra = list(extra_docker_compose or [])
        if os.environ.get("HF_TOKEN", "").strip():
            extra.append(OVERLAY)
        super().__init__(*args, extra_docker_compose=extra, **kwargs)
