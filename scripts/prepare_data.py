"""Download a dataset once and save it locally for offline use.

Run from the repository root, on a machine with access to Hugging Face and Zenodo:

    uv run python scripts/prepare_data.py                      # every dataset
    uv run python scripts/prepare_data.py --dataset organamnist
    uv run python scripts/prepare_data.py --data-dir /srv/fl-workshop/data

Each dataset is saved to a single file `<data-dir>/<name>.pt` holding uint8 tensors
(N×C×H×W images and labels). The Flower app then reads these files without ever
contacting Hugging Face; partitioning (IID, Dirichlet...) is computed at launch, from the
labels only.
"""

import argparse
import hashlib
import io
import urllib.request
from pathlib import Path

import numpy as np
import torch

DATASETS = {
    # local name -> Hugging Face id, or Zenodo file (MedMNIST v2)
    "organamnist": "https://zenodo.org/records/10519652/files/organamnist.npz?download=1",
    "fashion_mnist": "zalando-datasets/fashion_mnist",
    "cifar10": "uoft-cs/cifar10",
}

# MedMNIST v2 (Yang et al., Scientific Data 2023), CC BY 4.0. OrganAMNIST: axial CT
# slices of 11 abdominal organs, 1×28×28. Class names and MD5 from the medmnist package.
MEDMNIST = {
    "organamnist": {
        "md5": "68e3f8846a6bd62f0c9bf841c0d9eacc",
        "classes": ["bladder", "femur-left", "femur-right", "heart", "kidney-left",
                    "kidney-right", "liver", "lung-left", "lung-right", "pancreas",
                    "spleen"],
    },
}

DEFAULT_DATA_DIR = Path.home() / ".cache" / "fl-workshop"


def _image_column(split) -> str:
    """Return the name of the column holding images (differs between datasets)."""
    for name, feature in split.features.items():
        if type(feature).__name__ == "Image":
            return name
    raise ValueError(f"No image column found in {list(split.features)}")


def _to_uint8(split) -> tuple[torch.Tensor, torch.Tensor]:
    col = _image_column(split)
    images = np.stack([np.asarray(img, dtype=np.uint8) for img in split[col]])
    if images.ndim == 3:  # grayscale: N×H×W -> N×1×H×W
        images = images[:, None, :, :]
    else:  # RGB: N×H×W×C -> N×C×H×W
        images = images.transpose(0, 3, 1, 2)
    labels = np.asarray(split["label"], dtype=np.int64)
    return torch.from_numpy(np.ascontiguousarray(images)), torch.from_numpy(labels)


def _load_medmnist(name: str):
    """Download a MedMNIST .npz from Zenodo, check its MD5, return tensors and classes.

    The official train and validation splits are merged into our training set (each
    client keeps its own 20 % for validation); the official test set stays the test set.
    """
    with urllib.request.urlopen(DATASETS[name], timeout=120) as resp:
        raw = resp.read()
    md5 = hashlib.md5(raw).hexdigest()
    if md5 != MEDMNIST[name]["md5"]:
        raise SystemExit(f"[{name}] MD5 mismatch: got {md5}, expected {MEDMNIST[name]['md5']}")
    npz = np.load(io.BytesIO(raw))

    def images(*keys):  # N×28×28 uint8 -> N×1×28×28
        return torch.from_numpy(np.concatenate([npz[k] for k in keys])[:, None, :, :].copy())

    def labels(*keys):  # N×1 -> N
        return torch.from_numpy(np.concatenate([npz[k] for k in keys]).reshape(-1).astype(np.int64))

    return (images("train_images", "val_images"), labels("train_labels", "val_labels"),
            images("test_images"), labels("test_labels"), MEDMNIST[name]["classes"])


def _load_hf(name: str):
    from datasets import load_dataset  # imported here: only this script needs the Hub

    ds = load_dataset(DATASETS[name])
    train_x, train_y = _to_uint8(ds["train"])
    test_x, test_y = _to_uint8(ds["test"])
    return train_x, train_y, test_x, test_y, ds["train"].features["label"].names


def prepare(name: str, data_dir: Path) -> Path:
    out = data_dir / f"{name}.pt"
    if out.exists():
        print(f"[{name}] already present: {out}")
        return out

    print(f"[{name}] downloading {DATASETS[name]} ...")
    loader = _load_medmnist if name in MEDMNIST else _load_hf
    train_x, train_y, test_x, test_y, classes = loader(name)

    data_dir.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    torch.save(
        {
            "name": name,
            "source": DATASETS[name],
            "classes": classes,
            "train_x": train_x,
            "train_y": train_y,
            "test_x": test_x,
            "test_y": test_y,
        },
        tmp,
    )
    tmp.rename(out)

    digest = hashlib.sha256(out.read_bytes()).hexdigest()[:16]
    size_mb = out.stat().st_size / 1e6
    print(
        f"[{name}] saved {out} ({size_mb:.0f} MB, sha256 {digest}) | "
        f"train {tuple(train_x.shape)} | test {tuple(test_x.shape)} | {len(classes)} classes"
    )
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", choices=[*DATASETS, "all"], default="all")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    args = parser.parse_args()

    names = list(DATASETS) if args.dataset == "all" else [args.dataset]
    for name in names:
        prepare(name, args.data_dir.expanduser())


if __name__ == "__main__":
    main()
