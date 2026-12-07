"""Harbor's Modal environment, with the Hugging Face token handed to image builds as a build secret.

Task images fetch their materials from the private dataset at a pinned revision (environment/ and steps/solve/tests/
`fetch_materials.py`, reading /run/secrets/hf_token or $HF_TOKEN). Harbor 0.28 builds Modal images with
`Image.from_dockerfile(...)` and no secrets, so this module adds one: when HF_TOKEN is set in the launching shell, every
Dockerfile build gets it as an ephemeral Modal secret (build-time environment only; never written into a layer).
`./avb` selects this class for pro tasks on Modal when HF_TOKEN is set."""
import os

import modal
from harbor.environments.modal import ModalEnvironment

_from_dockerfile = modal.Image.from_dockerfile


def _with_hf_token(*args, **kwargs):
    tok = os.environ.get("HF_TOKEN", "").strip()
    if tok:
        kwargs["secrets"] = list(kwargs.get("secrets") or []) + [modal.Secret.from_dict({"HF_TOKEN": tok})]
    return _from_dockerfile(*args, **kwargs)


modal.Image.from_dockerfile = _with_hf_token


class ModalHF(ModalEnvironment):
    """ModalEnvironment; importing this module is what adds the build secret."""
