"""Repair the workspace compiler with genuine, checksum-verified Microsoft files.

Requires the installed VS 2022/MSVC 14.39 toolset and its installer catalog.
No system paths are modified and no dummy vcvars scripts are created.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import urllib.request
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=Path("C:/ProgramData/Microsoft/VisualStudio/Packages/_Instances/351a7283/catalog.json"))
    parser.add_argument("--download", action="store_true", help="Permit official Microsoft package downloads if absent")
    args = parser.parse_args()
    workspace = Path(__file__).resolve().parents[1]
    build = workspace / ".cuda-build"
    source = build / "vs2022/VC/Tools/MSVC/14.39.33519"
    root = (build / "compiler").resolve()
    if not source.is_dir():
        raise RuntimeError("Install the approved MSVC 14.39 toolset first")
    catalog = json.loads(args.catalog.read_text(encoding="utf-8-sig"))
    packages = []
    names = ("Microsoft.VisualCpp.Tools.Core.x86", "Microsoft.VisualCpp.Tools.HostX64.TargetX64")
    for name in names:
        package = next(p for p in catalog["packages"] if p["id"] == name)
        for payload in package["payloads"]:
            path = build / "downloads" / f"{name}.vsix"
            if not path.exists():
                if not args.download or not payload["url"].startswith("https://download.visualstudio.microsoft.com/"):
                    raise RuntimeError(f"Missing verified package {path}; use --download to fetch from Microsoft")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(urllib.request.urlopen(payload["url"], timeout=60).read())
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual.lower() != payload["sha256"].lower():
                raise RuntimeError(f"Microsoft catalog checksum mismatch: {path}")
            packages.append((name, path, actual))
    shutil.copytree(source, root / "VC/Tools/MSVC/14.39.33519", dirs_exist_ok=True)
    restored = []
    for name, path, checksum in packages:
        with zipfile.ZipFile(path) as archive:
            for entry in archive.namelist():
                if entry.startswith("Contents/VC/Auxiliary/Build/") and entry.endswith((".bat", ".props", ".txt")):
                    target = (root / entry.removeprefix("Contents/")).resolve()
                    if not target.is_relative_to(root):
                        raise RuntimeError("Archive entry escapes the workspace compiler")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    data = archive.read(entry)
                    target.write_bytes(data)
                    restored.append({"package": name, "package_sha256": checksum,
                                     "file": str(target), "file_sha256": hashlib.sha256(data).hexdigest()})
    output = Path(__file__).resolve().parent / "outputs/stage3_1/setup/compiler_script_repair.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(restored, indent=2) + "\n", encoding="utf-8")
    print(f"Prepared workspace compiler and {len(restored)} genuine Microsoft support files")


if __name__ == "__main__":
    main()
