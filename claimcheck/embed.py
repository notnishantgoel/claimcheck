"""Turn text into meaning vectors with all-MiniLM-L6-v2, on this computer.

The model (about 80 MB) is downloaded once and checked against a known fingerprint.
No bill text leaves the machine.
"""
import hashlib
import os
import tarfile
import urllib.request
from functools import lru_cache
from pathlib import Path

import numpy as np

URL = "https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz"
SHA256 = "913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3"
HOME = Path(os.environ.get("CLAIMCHECK_MODELS", Path.home() / ".cache" / "claimcheck"))


@lru_cache(maxsize=1)
def _model():
    import onnxruntime
    from tokenizers import Tokenizer
    folder = HOME / "onnx"
    if not (folder / "model.onnx").exists():
        HOME.mkdir(parents=True, exist_ok=True)
        archive = HOME / "model.tar.gz"
        urllib.request.urlretrieve(URL, archive)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
            archive.unlink()
            raise RuntimeError("The downloaded model does not match its fingerprint.")
        with tarfile.open(archive) as tar:
            tar.extractall(HOME, filter="data")
        archive.unlink()
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tokenizer.enable_truncation(64)
    tokenizer.enable_padding()
    return tokenizer, onnxruntime.InferenceSession(str(folder / "model.onnx"), providers=["CPUExecutionProvider"])


def embed(texts):
    tokenizer, session = _model()
    parts = []
    for start in range(0, len(texts), 64):
        batch = tokenizer.encode_batch([text.lower() for text in texts[start:start + 64]])
        ids = np.array([item.ids for item in batch], dtype=np.int64)
        mask = np.array([item.attention_mask for item in batch], dtype=np.int64)
        hidden = session.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
        weights = mask[..., None].astype(np.float32)
        mean = (hidden * weights).sum(1) / weights.sum(1)
        parts.append(mean / np.linalg.norm(mean, axis=1, keepdims=True))
    return np.concatenate(parts)
