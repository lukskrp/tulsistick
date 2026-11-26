"""tulsi-stick: the terminal way (the window does the same with confirmations).

usage: tulsi-stick list
       tulsi-stick write ISO DRIVE
       tulsi-stick format DRIVE --as {vfat,exfat,ntfs,ext4} [--label LABEL]
"""

from __future__ import annotations

import argparse
import sys

from . import system


def _list(args: argparse.Namespace) -> int:
    drives, reason = system.list_drives()
    if not drives:
        print(reason)
        return 1
    for drive in drives:
        name = f"{drive.model} {drive.label}".strip() or "(no name)"
        print(f"{drive.node}  {drive.gib}  {name}")
    return 0


def _write(args: argparse.Namespace) -> int:
    if args.device == args.iso:
        print("The image and the drive are the same path — refusing.")
        return 1
    ok, message = system.write_image(args.iso, args.device)
    print(message)
    return 0 if ok else 1


def _format(args: argparse.Namespace) -> int:
    ok, message = system.format_drive(args.device, args.as_, args.label or "")
    print(message)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tulsi-stick", description="Write ISOs and format USB sticks.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="list USB drives").set_defaults(func=lambda a: _list(a))
    write = sub.add_parser("write", help="write an ISO to a drive (verified)")
    write.add_argument("iso")
    write.add_argument("device")
    write.set_defaults(func=_write)
    fmt = sub.add_parser("format", help="wipe a drive and make one fresh partition")
    fmt.add_argument("device")
    fmt.add_argument("--as", dest="as_", choices=system.FORMATS, required=True)
    fmt.add_argument("--label", default="")
    fmt.set_defaults(func=_format)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
