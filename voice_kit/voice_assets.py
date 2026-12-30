"""Fetch or check pinned assets. This utility never imports or runs a model."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
FILES = json.loads((ROOT / "assets.json").read_text(encoding="utf-8"))
GROUPS = {"piper": ("rohan", "config"), "english": ("english",),
          "japanese": ("japanese",), "applio": ("applio",)}
CHUNK = 1024 * 1024


def location(item):
    path = (ROOT / item["path"]).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError("Asset path escapes the kit folder.")
    return path


def check(path, item):
    if path.stat().st_size != item["size"]:
        raise ValueError(f"Unexpected size for {path.name}. Keep the file separate and check its source.")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != item["sha256"]:
        raise ValueError(f"Checksum mismatch for {path.name}. Do not load this file.")
    return path


def fetch(item):
    path = location(item)
    if path.exists():
        return check(path, item)
    url = item["url"]
    if not url.startswith("https://huggingface.co/"):
        raise ValueError("Only the listed Hugging Face downloads are supported.")
    path.parent.mkdir(exist_ok=True, parents=True)
    if shutil.disk_usage(path.parent).free < item["size"]:
        raise OSError(f"Insufficient space for {path.name}")
    print(f"Getting {path.name} ({item['size']:,} bytes)", flush=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        part = Path(tmp) / "asset.partial"
        count = 0
        with urllib.request.urlopen(url, timeout=90) as response, part.open("xb") as out:
            while chunk := response.read(CHUNK):
                count += len(chunk)
                if count > item["size"]:
                    raise ValueError("File is larger than the pinned version.")
                out.write(chunk)
                if count // CHUNK % 256 == 0:
                    print(f"{count * 100 // item['size']}%", flush=True)
        check(part, item)
        if path.exists():
            return check(path, item)
        part.rename(path)
    return path


def stage(item):
    """Only copy the listed pair into an empty model folder. No deserialization."""
    archive = check(location(item), item)
    dest = ROOT / "sukuna"
    if dest.is_symlink() or dest.resolve() != dest or (dest.exists() and any(dest.iterdir())):
        raise ValueError("Keep just one model. Move existing files out of sukuna before staging another.")
    expected = item["members"]
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp, zipfile.ZipFile(archive) as z:
        files = z.infolist()
        if len(files) != 2 or {f.filename: f.file_size for f in files} != expected:
            raise ValueError("Unexpected archive layout.")
        for info in files:
            name = Path(info.filename).name
            if not name.endswith((".pth", ".index")) or ":" in name or info.flag_bits & 1:
                raise ValueError("Unexpected model entry.")
            with z.open(info) as source, (Path(tmp) / name).open("xb") as out:
                shutil.copyfileobj(source, out)
        dest.mkdir(exist_ok=True)
        for file in Path(tmp).iterdir():
            with file.open("rb") as source, (dest / file.name).open("xb") as out:
                shutil.copyfileobj(source, out)
    print("Staged the two model files. No model was loaded.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--fetch", choices=GROUPS, help="Download and verify one group.")
    actions.add_argument("--verify", choices=GROUPS, help="Check files without network access.")
    actions.add_argument("--stage", choices=("english", "japanese"), help="Extract an already reviewed RVC pair.")
    args = parser.parse_args()
    if args.stage:
        return stage(FILES[args.stage])
    group = args.fetch or args.verify
    if group is None:
        return parser.print_help()
    for key in GROUPS[group]:
        item = FILES[key]
        path = fetch(item) if args.fetch else check(location(item), item)
        print("SHA-256 matches:", path.name)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        raise SystemExit(str(exc)) from exc
