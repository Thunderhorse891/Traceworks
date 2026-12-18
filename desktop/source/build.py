"""Build the portable Windows x64 app in desktop/ using stock Python 3.12+.

    python source/build.py
    python source/build.py --assets-only
    python source/build.py --launcher-only --zig /path/to/zig

Run from a clean checkout (short path recommended on Windows). No package
installation, credentials, model execution or startup registration. Downloads
are pinned by digest. Only the native compiler runs, from a temporary folder
unless a trusted local --zig is explicitly supplied. Preserve THIRD-PARTY.txt.
"""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import Request, urlopen
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PYTHON = (
    "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
    "cpython-3.13.18%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz",
    22419587, "8eeb270d51cc9cd544cb6c314719f170b251859b61016ec7915494d016ef5932"
)
MODEL = "https://huggingface.co/minishlab/potion-base-8M/resolve/bf8b056651a2c21b8d2565580b8569da283cab23/"
FILES = {
    "model.safetensors": (30236760, "f65d0f325faadc1e121c319e2faa41170d3fa07d8c89abd48ca5358d9a223de2"),
    "config.json": (202, "2a6ac0e9aaa356a68a5688070db78fc3a464fefe85d2f06a1905ce3718687553"),
    "tokenizer.json": (683666, "e67e803f624fb4d67dea1c730d06e1067e1b14d830e2c2202569e3ef0f70bb50"),
    "README.md": (5203, "de8ec91bf63c5f4c0e20751c227b2d049953e1cab5f8d5d44211c59a44795bdd"),
}
ICONS = {
    "rook.ico": "9b8293a56c6797516a6b952ea406333c594a63c597df898e0118ed3b3ff6a7d1",
    "rook.png": "b644ec5f6542afd79d144dc3dc9eccbbb070365c88488dd2b3e44cc80b383010",
    "small.png": "ad096b1affd4500c76c055d5fb81c533df9c98ce5b8029d56943b738477c2bcb",
}
# PyPI ziglang wheels, pinned exactly. The wheel is unpacked as data, never installed.
WHEELS = {
    ("Linux", "x86_64"): (
        "https://files.pythonhosted.org/packages/9d/ef/494f128ea7ec3345850bbd75d2cb7b987006fb5601c37543e8fa83e5e3d4/"
        "ziglang-0.14.1-py3-none-manylinux_2_12_x86_64.manylinux2010_x86_64.musllinux_1_1_x86_64.whl",
        83184072, "6eb9d4d759b292c83810dbee2e9e8e3fbfbf01d864e6e9811bae711fd74e1c2f",
    ),
    ("Linux", "aarch64"): (
        "https://files.pythonhosted.org/packages/94/84/2ca431d4f7984a260b5115a5ab130c1459d0b0ed08c5ae7d4093e52cb4a3/"
        "ziglang-0.14.1-py3-none-manylinux_2_17_aarch64.manylinux2014_aarch64.musllinux_1_1_aarch64.whl",
        80233732, "7994b27f3cbfcedea43f9b7552e38b45857bdf0e9a45065474092dd74e7048cf",
    ),
    ("Windows", "x86_64"): (
        "https://files.pythonhosted.org/packages/9d/53/b15661c6f4442c0e1ec1223c17f7a47e5cc108cb171bbdadbc675479582d/"
        "ziglang-0.14.1-py3-none-win_amd64.whl",
        83574233, "e4f7e089a44d5ce34181853a90cdb8456e63c6640f5d44b844a117055326c375",
    ),
    ("Windows", "aarch64"): (
        "https://files.pythonhosted.org/packages/83/55/ba6235dfcaf5c64524615786031b69af2323ac55242433fc01089badf7bf/"
        "ziglang-0.14.1-py3-none-win_arm64.whl",
        79290101, "f9e13d3e3778a850acf20115b0193a9ae0569c5ca2f71c8e690c4110746b6993",
    ),
}


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def fetch(dest, url, size, expected):
    print("Fetching", dest.name, flush=True)
    request = Request(url, headers={"User-Agent": "Rook-build/1"})
    with urlopen(request, timeout=100) as stream, dest.open("xb") as out:
        if not stream.geturl().startswith("https://"):
            raise ValueError("Refusing insecure redirect")
        while block := stream.read(1024 * 1024):
            if out.tell() + len(block) > size:
                raise ValueError(f"Oversized download of {dest.name}")
            out.write(block)
    if dest.stat().st_size != size or digest(dest) != expected:
        raise ValueError(f"Integrity check failed for {dest.name}")
    return dest


def safe_path(base, name):
    parts = name.split("/")
    if any(p in {"", ".", ".."} or ":" in p or "\\" in p or p.endswith((" ", ".")) for p in parts):
        raise ValueError(f"Unexpected archive path {name!r}")
    return base.joinpath(*parts)


def stage_assets(tmp):
    archive = fetch(tmp / "cpython.tar.gz", *PYTHON)
    runtime = tmp / "runtime"
    with tarfile.open(archive, "r:gz") as bundle:
        for member in bundle:
            if not member.name.startswith("python/") or not member.isfile() or member.issym() or member.islnk():
                raise ValueError("Unexpected runtime archive member")
            dst = safe_path(runtime, member.name[len("python/"):])
            dst.parent.mkdir(exist_ok=True, parents=True)
            with bundle.extractfile(member) as src, dst.open("xb") as out:
                shutil.copyfileobj(src, out)
    for name in ("pythonw.exe", "python.exe", "LICENSE.txt", "DLLs/_tkinter.pyd", "tcl/tk8.6/tk.tcl"):
        if not (runtime / name).is_file():
            raise ValueError(f"Missing runtime component {name}")
    model = tmp / "model"
    model.mkdir()
    for name, spec in FILES.items():
        dst = model / ("MODEL-CARD.md" if name == "README.md" else name)
        fetch(dst, MODEL + name, *spec)


def compiler(tmp, override):
    if override:
        return override.resolve(strict=True)
    arch = platform.machine().lower()
    key = (platform.system(), {"amd64": "x86_64", "arm64": "aarch64"}.get(arch, arch))
    if key not in WHEELS:
        raise ValueError("No pinned Zig for this host. Supply --zig PATH to Zig 0.14.1.")
    wheel = fetch(tmp / "ziglang.whl", *WHEELS[key])
    with zipfile.ZipFile(wheel) as bundle:
        for entry in bundle.infolist():
            if not entry.filename.startswith("ziglang/") or entry.is_dir():
                continue
            if stat.S_ISLNK(entry.external_attr >> 16):
                raise ValueError("Unsupported symlink in compiler wheel")
            target = safe_path(tmp, entry.filename)
            target.parent.mkdir(exist_ok=True, parents=True)
            with bundle.open(entry) as src, target.open("xb") as out:
                shutil.copyfileobj(src, out)
    exe = tmp / "ziglang" / ("zig.exe" if os.name == "nt" else "zig")
    exe.chmod(0o700)
    return exe


def launch_build(tmp, override):
    zig = compiler(tmp, override)
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(tmp / "global"), ZIG_LOCAL_CACHE_DIR=str(tmp / "local"))
    env.pop("ZIG_LIB_DIR", None)
    def run(*args):
        return subprocess.run([str(zig), *args], cwd=ROOT / "source", env=env,
                              stdout=subprocess.PIPE, check=True, text=True).stdout.strip()
    if run("version") != "0.14.1":
        raise ValueError("Zig 0.14.1 is required")
    print("Compiling the Windows x64 launcher", flush=True)
    res = str(tmp / "rook.res")
    run("rc", "-I", ".", "--", "rook.rc", res)
    exe = tmp / "Rook.exe"
    run("cc", "-target", "x86_64-windows-gnu", "-std=c11", "-O2", "-s", "-Wl,--subsystem,windows",
        "launcher.c", res, "-luser32", "-o", str(exe))
    with exe.open("rb") as f:
        if f.read(2) != b"MZ":
            raise ValueError("Invalid launcher")
        f.seek(60)
        header = int.from_bytes(f.read(4), "little")
        f.seek(header)
        if f.read(6) != b"PE\x00\x00\x64\x86":
            raise ValueError("Expected a Windows x64 executable")
        # PE signature and COFF header precede the optional PE32+ header.
        f.seek(header + 24 + 68)
        if int.from_bytes(f.read(2), "little") != 2:
            raise ValueError("Expected the Windows GUI subsystem")


def manifest(folder):
    files = {}
    for p in folder.rglob("*"):
        if p.is_symlink() or p.is_junction():
            raise ValueError(f"Unexpected link in {folder}")
        if p.is_file():
            files[p.relative_to(folder)] = digest(p)
    return files


def main():
    if sys.version_info < (3, 12):
        raise SystemExit("Python 3.12+ required")
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--assets-only", action="store_true", help="Build runtime and model only")
    group.add_argument("--launcher-only", action="store_true", help="Build Rook.exe only")
    parser.add_argument("--zig", type=Path, help="Use a trusted local Zig 0.14.1 instead of the pinned download")
    args = parser.parse_args()
    for name, expected in ICONS.items():
        if digest(ROOT / "app" / name) != expected:
            raise ValueError(f"Checked-in icon does not match {name}")
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".rook-") as staging:
        tmp = Path(staging)
        dirs = []
        if not args.launcher_only:
            stage_assets(tmp)
            dirs = [(tmp / "runtime", ROOT / "runtime"), (tmp / "model", ROOT / "app/model")]
        if not args.assets_only:
            launch_build(tmp, args.zig)
        # Never delete or merge an unknown directory on repeat builds.
        for source, dest in dirs:
            if dest.is_symlink() or dest.is_junction() or (dest.exists() and manifest(dest) != manifest(source)):
                raise ValueError(f"Existing {dest} differs. Build in a clean checkout.")
        for source, dest in dirs:
            if not dest.exists():
                source.rename(dest)
        if not args.assets_only:
            (tmp / "Rook.exe").replace(ROOT / "Rook.exe")
    print("Build complete in", ROOT)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Build failed: {exc}") from None
