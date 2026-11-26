"""Listing drives, writing images with verification, and formatting (tulsistick).

Only removable USB drives are ever offered — the system disk cannot even be
named. Writing copies an ISO with dd and reads it back for a hash check;
formatting makes a fresh single partition. Anything missing (no lsblk, no
drive, no tools) is a plain message, not a crash.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


def _run(*cmd: str, timeout: int = 7200) -> subprocess.CompletedProcess:
    """Runs a command; a missing program is a failure, not a crash."""
    try:
        return subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout)
    except OSError as e:
        return subprocess.CompletedProcess(list(cmd), 127, "", f"{cmd[0]}: {e.strerror}")
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(list(cmd), 124, "", f"{cmd[0]}: timed out")


@dataclass
class Drive:
    node: str  # /dev/sda
    size: int  # bytes
    model: str
    label: str

    @property
    def gib(self) -> str:
        return f"{self.size / 1024 ** 3:.1f} GiB"


def parse_lsblk(output: str) -> list[Drive]:
    """Parses `lsblk --json -o NAME,PATH,SIZE,MODEL,LABEL,TYPE,RM,TRAN`.

    Offers whole disks (`type == "disk"`) that are removable or on USB, and
    never anything mounted at / or /boot (the running system).
    """
    try:
        data = json.loads(output)
    except ValueError:
        return []
    drives = []
    for dev in data.get("blockdevices", []):
        if dev.get("type") != "disk":
            continue
        if not dev.get("rm", False) and dev.get("tran") != "usb":
            continue
        node = dev.get("path") or ("/dev/" + str(dev.get("name", "")))
        if _is_system_disk(node):
            continue
        try:
            size = int(dev.get("size", 0))
        except (TypeError, ValueError):
            continue
        drives.append(Drive(node, size, str(dev.get("model") or "").strip(), str(dev.get("label") or "").strip()))
    return drives


def _mounts() -> str:
    try:
        return Path("/proc/mounts").read_text()
    except OSError:
        return ""


def _is_system_disk(node: str) -> bool:
    """True if any partition of node holds / or /boot."""
    mounts = _mounts()
    for line in mounts.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] in ("/", "/boot") and parts[0].startswith(node):
            return True
    return False


def list_drives() -> tuple[list[Drive], str]:
    """Removable USB drives, or ([], why not)."""
    if shutil.which("lsblk") is None:
        return [], "lsblk is not installed."
    done = _run("lsblk", "--json", "-o", "NAME,PATH,SIZE,MODEL,LABEL,TYPE,RM,TRAN")
    if done.returncode != 0:
        return [], (done.stderr.strip() or "lsblk failed.")
    drives = parse_lsblk(done.stdout)
    if not drives:
        return [], "No USB drives found — plug one in."
    return drives, ""


def mounted_on(node: str) -> list[str]:
    """Mount points of node or its partitions, if any."""
    found = []
    for line in _mounts().splitlines():
        parts = line.split()
        if len(parts) >= 2 and (parts[0] == node or parts[0].startswith(node)):
            found.append(parts[1])
    return found


def sha256_of(path: str, size: int) -> str:
    """SHA-256 of the first size bytes of path."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        remaining = size
        while remaining > 0:
            chunk = handle.read(min(1024 * 1024, remaining))
            if not chunk:
                break
            digest.update(chunk)
            remaining -= len(chunk)
    return digest.hexdigest()


def write_image(iso: str, device: str, progress=None) -> tuple[bool, str]:
    """Writes iso to device with dd, then verifies by reading it back.

    progress, when given, is called with (done_bytes, total_bytes) while the
    copy runs. Returns (ok, message).
    """
    iso_path = Path(iso)
    if not iso_path.is_file():
        return False, f"{iso} is not a file."
    total = iso_path.stat().st_size
    if mounted_on(device):
        return False, f"{device} is mounted — unmount it first."
    if shutil.which("dd") is None:
        return False, "dd is not installed."
    copy = subprocess.Popen(  # noqa: S603 — fixed dd binary with fixed flags
        ["dd", f"if={iso}", f"of={device}", "bs=4M", "conv=fsync", "status=none"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import time

        written = 0
        while copy.poll() is None:
            try:
                written = Path(device).stat().st_size if os.path.isfile(device) else 0
            except OSError:
                pass
            if progress is not None:
                progress(min(written, total), total)
            time.sleep(0.5)
        if progress is not None:
            progress(total, total)
    finally:
        if copy.poll() is None:
            copy.kill()
    if copy.returncode != 0:
        return False, "Writing failed — the stick may be unusable; try again."
    want = sha256_of(iso, total)
    got = sha256_of(device, total)
    if want != got:
        return False, "Verification failed — the copy does not match the image."
    return True, f"Wrote {iso_path.name} to {device} (verified)."


FORMATS = ("vfat", "exfat", "ntfs", "ext4")
FORMAT_LABELS = {
    "vfat": "FAT32 — everywhere",
    "exfat": "exFAT — big files, everywhere",
    "ntfs": "NTFS — Windows",
    "ext4": "ext4 — Linux",
}
FORMAT_TOOLS = {"vfat": "mkfs.vfat", "exfat": "mkfs.exfat", "ntfs": "mkfs.ntfs", "ext4": "mkfs.ext4"}


def format_drive(device: str, fstype: str, label: str = "") -> tuple[bool, str]:
    """Wipes device's partitions and makes one fresh partition. Returns (ok, message)."""
    if fstype not in FORMATS:
        return False, f"Unknown format: {fstype}."
    if label and not label.replace("_", "").replace("-", "").isalnum():
        return False, "Labels use letters, numbers, - and _."
    if mounted_on(device):
        return False, f"{device} is mounted — unmount it first."
    tool = FORMAT_TOOLS[fstype]
    if shutil.which(tool) is None:
        return False, f"{tool} is not installed."
    if shutil.which("parted") is None or shutil.which("wipefs") is None:
        return False, "Partition tools (parted, wipefs) are not installed."
    for cmd in (
        ["wipefs", "--all", device],
        ["parted", "--script", device, "mklabel", "msdos", "mkpart", "primary", "1MiB", "100%"],
    ):
        done = _run(*cmd)
        if done.returncode != 0:
            return False, (done.stderr.strip() or " ".join(cmd) + " failed.")
    part = device + ("p1" if device[-1].isdigit() else "1")
    cmd = [tool]
    if fstype == "vfat":
        cmd += ["-F", "32"]
    if fstype in ("vfat", "exfat", "ntfs") and label:
        cmd += ["-n", label[:11] if fstype == "vfat" else label]
    if fstype == "ext4" and label:
        cmd += ["-L", label]
    cmd.append(part)
    done = _run(*cmd)
    if done.returncode != 0:
        return False, (done.stderr.strip() or f"{tool} failed.")
    return True, f"Formatted {device} as {FORMAT_LABELS[fstype]}."
