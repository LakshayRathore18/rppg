"""Bounded-memory compressed persistent-label chunks and a Stage 4 iterator."""

import hashlib
import json
from pathlib import Path

import numpy as np


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class LabelChunkWriter:
    def __init__(self, directory, shape, chunk_size=50):
        if isinstance(chunk_size, bool) or not isinstance(chunk_size, int) or chunk_size < 1:
            raise ValueError("chunk_size must be positive")
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        if list(self.directory.glob("chunk_*.npz")) or (self.directory / "manifest.json").exists():
            raise ValueError("Refusing to overwrite existing label chunks; choose a fresh output directory")
        self.shape = tuple(shape)
        self.chunk_size = chunk_size
        self.buffer = []
        self.indices = []
        self.decoder = []
        self.nominal = []
        self.entries = []
        self.count = 0
        self.pixel_exact_reload = True

    def append(self, labels, frame_index, decoder_timestamp, nominal_timestamp):
        if labels.dtype != np.int32 or labels.shape != self.shape or np.any(labels < 0):
            raise ValueError("Stored labels must be fully assigned int32 with the configured shape")
        if frame_index != self.count:
            raise ValueError("Stored frame indices must start at zero and be consecutive")
        self.buffer.append(labels.copy())
        self.indices.append(int(frame_index))
        self.decoder.append(float(decoder_timestamp))
        self.nominal.append(float(nominal_timestamp))
        self.count += 1
        if len(self.buffer) == self.chunk_size:
            self.flush()

    def flush(self):
        if not self.buffer:
            return
        path = self.directory / f"chunk_{self.indices[0]:06d}_{self.indices[-1]:06d}.npz"
        arrays = {"maps": np.stack(self.buffer), "frame_indices": np.array(self.indices, dtype=np.int32),
                  "decoder_timestamps": np.array(self.decoder, dtype=np.float64),
                  "nominal_timestamps": np.array(self.nominal, dtype=np.float64)}
        frame_hashes = [hashlib.sha256(frame.tobytes()).hexdigest() for frame in arrays["maps"]]
        np.savez_compressed(path, **arrays)
        with np.load(path, allow_pickle=False) as saved:
            exact = all(saved[key].dtype == value.dtype and np.array_equal(saved[key], value)
                        for key, value in arrays.items())
        self.pixel_exact_reload &= exact
        if not exact:
            raise RuntimeError(f"Lossless chunk reload failed: {path}")
        self.entries.append({"filename": path.name, "first_frame": self.indices[0], "last_frame": self.indices[-1],
                             "frame_indices": self.indices.copy(), "decoder_timestamps": self.decoder.copy(),
                             "nominal_timestamps": self.nominal.copy(), "shape": list(arrays["maps"].shape),
                             "dtype": "int32", "bytes": path.stat().st_size, "file_sha256": sha256_file(path),
                             "frame_map_sha256": frame_hashes, "pixel_exact_reload": exact})
        self.buffer.clear()
        self.indices.clear()
        self.decoder.clear()
        self.nominal.clear()

    def close(self):
        self.flush()
        manifest = {"format": "temporal-superpixel-labels-v1", "total_frames": self.count,
                    "map_shape": list(self.shape), "dtype": "int32", "chunk_size": self.chunk_size,
                    "numeric_labels_are_data_video_is_visualization_only": True,
                    "all_chunks_pixel_exact_reload": self.pixel_exact_reload,
                    "compressed_bytes": sum(entry["bytes"] for entry in self.entries),
                    "uncompressed_map_bytes": self.count * int(np.prod(self.shape)) * 4,
                    "chunks": self.entries}
        (self.directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return manifest


def iter_label_maps(directory, verify_hashes=True):
    """Yield (frame_index, int32_map, decoder_seconds, nominal_seconds), one chunk at a time."""
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    expected_index = 0
    for entry in manifest["chunks"]:
        path = directory / entry["filename"]
        if verify_hashes and sha256_file(path) != entry["file_sha256"]:
            raise ValueError(f"Chunk file hash mismatch: {path}")
        with np.load(path, allow_pickle=False) as saved:
            maps, indices = saved["maps"], saved["frame_indices"]
            decoder, nominal = saved["decoder_timestamps"], saved["nominal_timestamps"]
            if (maps.dtype != np.int32 or list(maps.shape) != entry["shape"]
                    or indices.tolist() != entry["frame_indices"]
                    or decoder.tolist() != entry["decoder_timestamps"]
                    or nominal.tolist() != entry["nominal_timestamps"]):
                raise ValueError(f"Chunk index/shape/timestamp mismatch: {path}")
            for i, labels in enumerate(maps):
                if int(indices[i]) != expected_index or np.any(labels < 0):
                    raise ValueError("Nonconsecutive indices or invalid persisted IDs")
                if verify_hashes and hashlib.sha256(labels.tobytes()).hexdigest() != entry["frame_map_sha256"][i]:
                    raise ValueError("Map pixel hash mismatch")
                yield expected_index, labels, float(decoder[i]), float(nominal[i])
                expected_index += 1
    if expected_index != manifest["total_frames"]:
        raise ValueError("Incomplete persisted label sequence")
