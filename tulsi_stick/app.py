"""tulsi-stick: the Mint USB Image Writer and Formatter, Tulsi-style.

usage: tulsi-stick-app

Write an ISO to a USB stick with verification, or wipe a stick and make one
fresh partition. Only removable USB drives are ever listed; writing and
formatting both ask for the drive by name first. The terminal way is
`tulsi-stick`.
"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, Gtk  # noqa: E402

APP_ID = "org.tulsi.Stick"


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.window = None

    def do_activate(self):
        from .window import Window

        if self.window is None:
            self.window = Window(self)
        self.window.show_all()
        self.window.present()


def main(argv: list[str] | None = None) -> int:
    return App().run([__import__("sys").argv[0]])


if __name__ == "__main__":
    import sys

    sys.exit(main())
