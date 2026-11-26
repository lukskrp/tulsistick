# tulsistick — TulsiOS USB Stick Writer and Formatter

Write ISO images to USB sticks with verification, and format sticks for
carrying files — Mint's USB Image Writer and Formatter in one TulsiOS window,
plus `tulsi-stick` for terminals.

Only USB/removable drives are ever offered. Writing asks you to type the drive
name; formatting asks twice. Nothing is ever done to the system disk.

## Use

- Window: pick a drive, pick an ISO, write (verified); or format as FAT32
  (everywhere), exFAT (big files, everywhere), NTFS (Windows) or ext4 (Linux).
- Terminal: `tulsi-stick list`, `tulsi-stick write ISO DRIVE`,
  `tulsi-stick format DRIVE --as exfat --label STICK`.

## Develop

`pytest` in this directory. New drives are faked with files in tests; real
sticks are checked by hand before release.
