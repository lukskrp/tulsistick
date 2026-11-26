"""Drive listing, image writing with verification, and formatting — faked."""

from __future__ import annotations

import json
import subprocess

import pytest

from tulsi_stick import cli, system


LSBLK = {
    "blockdevices": [
        {"name": "sda", "path": "/dev/sda", "size": 500107862016, "model": "System SSD",
         "label": "", "type": "disk", "rm": False, "tran": "sata"},
        {"name": "sdb", "path": "/dev/sdb", "size": 15630000000, "model": "USB Stick",
         "label": "STICK", "type": "disk", "rm": True, "tran": "usb"},
        {"name": "sdb1", "path": "/dev/sdb1", "size": 15620000000, "model": "",
         "label": "STICK", "type": "part", "rm": True, "tran": "usb"},
        {"name": "sr0", "path": "/dev/sr0", "size": 0, "model": "DVD",
         "label": "", "type": "rom", "rm": True, "tran": "usb"},
    ]
}

MOUNTS = (
    "/dev/sda1 / ext4 rw 0 0\n"
    "/dev/sdb1 /run/media/you/STICK vfat rw 0 0\n"
)


def test_parse_lsblk_offers_only_the_usb_stick(monkeypatch):
    monkeypatch.setattr(system.Path, "read_text", lambda self: MOUNTS)
    drives = system.parse_lsblk(json.dumps(LSBLK))
    assert [(d.node, d.model) for d in drives] == [("/dev/sdb", "USB Stick")]


def test_parse_lsblk_hides_the_system_disk(monkeypatch):
    system_disk = dict(LSBLK)
    system_disk["blockdevices"] = [
        {"name": "sda", "path": "/dev/sda", "size": 100, "model": "USB",
         "label": "", "type": "disk", "rm": True, "tran": "usb"},
    ]
    monkeypatch.setattr(system, "_mounts", lambda: "/dev/sda1 / ext4 rw 0 0\n")
    assert system.parse_lsblk(json.dumps(system_disk)) == []


def test_parse_lsblk_bad_json():
    assert system.parse_lsblk("not json") == []


def test_mounted_on(monkeypatch):
    monkeypatch.setattr(system, "_mounts", lambda: MOUNTS)
    assert system.mounted_on("/dev/sdb") == ["/run/media/you/STICK"]
    assert system.mounted_on("/dev/sr0") == []


def test_sha256_of(tmp_path):
    target = tmp_path / "f"
    target.write_bytes(b"abc" * 1000)
    assert system.sha256_of(str(target), 3000) == system.sha256_of(str(target), 3000)
    assert system.sha256_of(str(target), 3) != system.sha256_of(str(target), 3000)


def test_write_image_verifies(tmp_path, monkeypatch):
    iso = tmp_path / "tulsi.iso"
    iso.write_bytes(b"image-data" * 1000)
    dest = tmp_path / "stick"
    dest.write_bytes(b"\0" * 10000)
    monkeypatch.setattr(system.shutil, "which", lambda name: "/usr/bin/dd")
    monkeypatch.setattr(system, "mounted_on", lambda node: [])
    monkeypatch.setattr(system.subprocess, "Popen", _FakeDD(iso, dest))
    seen = []
    ok, message = system.write_image(str(iso), str(dest), progress=lambda d, t: seen.append((d, t)))
    assert ok, message
    assert "verified" in message
    assert seen and seen[-1][0] == seen[-1][1]
    assert dest.read_bytes()[:10000] == iso.read_bytes()


def test_write_image_refuses_mounted(tmp_path, monkeypatch):
    iso = tmp_path / "tulsi.iso"
    iso.write_bytes(b"x")
    monkeypatch.setattr(system, "mounted_on", lambda node: ["/mnt/x"])
    ok, message = system.write_image(str(iso), "/dev/sdb")
    assert not ok and "mounted" in message


def test_write_image_missing_iso(tmp_path):
    ok, message = system.write_image(str(tmp_path / "no.iso"), str(tmp_path / "d"))
    assert not ok and "not a file" in message


class _FakeDD:
    """Pretends to be dd: copies the ISO, then exits 0."""

    def __init__(self, iso, dest):
        self.iso, self.dest = iso, dest
        self.returncode = None

    def __call__(self, *cmd, **kwargs):
        assert cmd[0][0] == "dd"
        self.dest.write_bytes(self.iso.read_bytes())
        self.returncode = 0
        return self

    def poll(self):
        return self.returncode

    def kill(self):
        self.returncode = 1


def test_format_drive_runs_tools_in_order(monkeypatch):
    calls = []
    monkeypatch.setattr(system.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(system, "mounted_on", lambda node: [])
    monkeypatch.setattr(system, "_run", lambda *cmd: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", ""))
    ok, message = system.format_drive("/dev/sdb", "exfat", "STICK")
    assert ok, message
    assert calls[0][:2] == ("wipefs", "--all")
    assert calls[1][:3] == ("parted", "--script", "/dev/sdb")
    assert calls[2][0] == "mkfs.exfat" and "STICK" in calls[2]
    assert calls[2][-1] == "/dev/sdb1"


def test_format_drive_numbered_device_uses_p(monkeypatch):
    calls = []
    monkeypatch.setattr(system.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(system, "mounted_on", lambda node: [])
    monkeypatch.setattr(system, "_run", lambda *cmd: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", ""))
    ok, _ = system.format_drive("/dev/mmcblk0", "vfat", "SD")
    assert ok
    assert calls[-1][-1] == "/dev/mmcblk0p1"


def test_format_drive_rejects_bad_label(monkeypatch):
    monkeypatch.setattr(system, "mounted_on", lambda node: [])
    ok, message = system.format_drive("/dev/sdb", "ext4", "a/b")
    assert not ok and "Labels" in message


def test_cli_list(capsys, monkeypatch):
    monkeypatch.setattr(system, "list_drives", lambda: ([system.Drive("/dev/sdb", 16 * 10**9, "USB", "")], ""))
    assert cli.main(["list"]) == 0
    assert "/dev/sdb" in capsys.readouterr().out


def test_cli_list_none(capsys, monkeypatch):
    monkeypatch.setattr(system, "list_drives", lambda: ([], "No USB drives found."))
    assert cli.main(["list"]) == 1


def test_cli_write_refuses_self(capsys):
    assert cli.main(["write", "/dev/sdb", "/dev/sdb"]) == 1
