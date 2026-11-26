"""The USB Stick window: write an image, or format a stick for files."""

from __future__ import annotations

import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import system  # noqa: E402


def _label(markup: str, dim: bool = False, wrap: bool = True) -> Gtk.Label:
    label = Gtk.Label(xalign=0, wrap=wrap, max_width_chars=72)
    label.set_markup(markup)
    if dim:
        label.get_style_context().add_class("dim-label")
    return label


def _esc(text: str) -> str:
    return GLib.markup_escape_text(text)


class Window(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application):
        super().__init__(application=app, title="USB Stick Writer", default_width=680, default_height=560)
        self.set_icon_name("org.tulsi.Stick")
        header = Gtk.HeaderBar(show_close_button=True, title="USB Stick Writer")
        self.set_titlebar(header)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(outer)

        drive_row = Gtk.Box(spacing=8, margin=12)
        drive_row.pack_start(Gtk.Label(label="Drive:"), False, False, 0)
        self.drives = Gtk.ComboBoxText(hexpand=True)
        drive_row.pack_start(self.drives, True, True, 0)
        refresh = Gtk.Button(label="Rescan")
        refresh.connect("clicked", lambda _b: self.load())
        drive_row.pack_start(refresh, False, False, 0)
        outer.pack_start(drive_row, False, False, 0)
        outer.pack_start(Gtk.Separator(), False, False, 0)

        self.tabs = Gtk.Notebook(margin=12, vexpand=True)
        outer.pack_start(self.tabs, True, True, 0)
        self.tabs.append_page(self._write_tab(), Gtk.Label(label="Write Image"))
        self.tabs.append_page(self._format_tab(), Gtk.Label(label="Format"))

        outer.pack_start(Gtk.Separator(), False, False, 0)
        actions = Gtk.Box(spacing=8, margin=12)
        self.progress = Gtk.ProgressBar(hexpand=True, show_text=True)
        actions.pack_start(self.progress, True, True, 0)
        self.spinner = Gtk.Spinner()
        actions.pack_start(self.spinner, False, False, 0)
        self.status = _label("", dim=True)
        actions.pack_start(self.status, True, True, 0)
        outer.pack_start(actions, False, False, 0)

        self.busy = False
        self.load()

    # ------------------------------------------------------------ drives

    def drive(self) -> str:
        return self.drives.get_active_text() or ""

    def load(self) -> None:
        self.drives.remove_all()
        drives, reason = system.list_drives()
        for drive in drives:
            name = f"{drive.model} {drive.label}".strip() or "(no name)"
            self.drives.append_text(f"{drive.node}  —  {drive.gib}  {name}")
        if drives:
            self.drives.set_active(0)
            self.status.set_markup("")
        else:
            self.status.set_markup(_esc(reason))

    def _node(self) -> str:
        return self.drive().split()[0] if self.drive() else ""

    def _confirm_drive(self, action: str) -> bool:
        node = self._node()
        if not node:
            return False
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text=f"{action} {node}?",
        )
        dialog.format_second_markup(
            f"Everything on <b>{_esc(node)}</b> is erased. Type the drive name "
            f"(<tt>{_esc(node)}</tt>) to go on:")
        entry = Gtk.Entry(placeholder_text=node)
        dialog.get_content_area().pack_start(entry, False, False, 0)
        dialog.show_all()
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        go = dialog.add_button(action, Gtk.ResponseType.ACCEPT)
        go.get_style_context().add_class("destructive-action")
        response = dialog.run()
        typed = entry.get_text().strip()
        dialog.destroy()
        return response == Gtk.ResponseType.ACCEPT and typed == node

    # ------------------------------------------------------------ write

    def _write_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=18)
        box.pack_start(_label("Write a TulsiOS (or any) ISO to the drive, then read it back to prove it."), False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(Gtk.Label(label="Image:"), False, False, 0)
        self.image = Gtk.FileChooserButton(title="Choose an image", action=Gtk.FileChooserAction.OPEN)
        image_filter = Gtk.FileFilter()
        image_filter.set_name("Disk images")
        for pattern in ("*.iso", "*.img"):
            image_filter.add_pattern(pattern)
        self.image.add_filter(image_filter)
        row.pack_start(self.image, True, True, 0)
        box.pack_start(row, False, False, 0)
        go = Gtk.Button(label="Write")
        go.get_style_context().add_class("suggested-action")
        go.connect("clicked", lambda _b: self._write())
        box.pack_start(go, False, False, 0)
        box.pack_start(_label("The stick boots like the image (hybrid ISOs boot straight away).", dim=True), False, False, 0)
        return box

    def _write(self) -> None:
        iso = self.image.get_filename() or ""
        if not iso or not self._node():
            return
        if not self._confirm_drive("Write"):
            return
        self._run(f"Writing {Path(iso).name}…", system.write_image, iso, self._node(), self._progress)

    # ------------------------------------------------------------ format

    def _format_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=18)
        box.pack_start(_label("Wipe the drive and make one fresh partition for carrying files."), False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(Gtk.Label(label="As:"), False, False, 0)
        self.fstype = Gtk.ComboBoxText()
        for key in system.FORMATS:
            self.fstype.append_text(f"{key} — {system.FORMAT_LABELS[key].split(' — ')[1]}")
        self.fstype.set_active(1)
        row.pack_start(self.fstype, True, True, 0)
        box.pack_start(row, False, False, 0)
        row2 = Gtk.Box(spacing=8)
        row2.pack_start(Gtk.Label(label="Name:"), False, False, 0)
        self.label = Gtk.Entry(placeholder_text="STICK")
        row2.pack_start(self.label, True, True, 0)
        box.pack_start(row2, False, False, 0)
        go = Gtk.Button(label="Format")
        go.get_style_context().add_class("destructive-action")
        go.connect("clicked", lambda _b: self._format())
        box.pack_start(go, False, False, 0)
        return box

    def _format(self) -> None:
        if not self._node():
            return
        if not self._confirm_drive("Format"):
            return
        fstype = system.FORMATS[self.fstype.get_active()]
        self._run(f"Formatting {self._node()}…", system.format_drive, self._node(), fstype, self.label.get_text().strip())

    # ------------------------------------------------------------ running

    def _run(self, label: str, fn, *args) -> None:
        self.busy = True
        self.spinner.start()
        self.progress.set_fraction(0.0)
        self.status.set_markup(_esc(label))

        def progress(done: int, total: int) -> None:
            GLib.idle_add(self.progress.set_fraction, done / total if total else 0.0)

        def work() -> None:
            try:
                if fn is system.write_image:
                    ok, message = fn(*args, progress=progress)
                else:
                    ok, message = fn(*args)
                result: object = (ok, message)
            except Exception as e:  # noqa: BLE001 — shown, never crashes
                result = e
            GLib.idle_add(self._done, result)

        threading.Thread(target=work, daemon=True).start()

    def _done(self, result: object) -> bool:
        self.busy = False
        self.spinner.stop()
        self.progress.set_fraction(0.0)
        if isinstance(result, Exception):
            self.status.set_markup(f"Failed: {_esc(str(result))}")
        else:
            ok, message = result  # type: ignore[misc]
            self.status.set_markup(_esc(message if ok else f"Failed: {message}"))
        self.load()
        return GLib.SOURCE_REMOVE
