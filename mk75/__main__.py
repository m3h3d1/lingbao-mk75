"""Start the MK75 web page, the command line or the one-time setup."""

import os
import subprocess
import sys
from pathlib import Path

from mk75 import cli, server

RULE = Path(cli.__file__).resolve().parent.parent / "udev/70-lingbao-mk75.rules"
INSTALLED = Path("/etc/udev/rules.d") / RULE.name


def setup():
    if sys.platform == "darwin":
        print("A Mac needs no setup. If macOS asks, allow Input Monitoring for your terminal.")
        return 0
    if INSTALLED.exists() and INSTALLED.read_bytes() == RULE.read_bytes():
        print("Keyboard access is already set up.")
        return 0
    print(f"This adds {INSTALLED}, so the logged-in user can talk to the keyboard. It needs your password.", flush=True)
    for command in (["install", "-D", "-m", "644", str(RULE), str(INSTALLED)], ["udevadm", "control", "--reload"]):
        try:
            if subprocess.run(["sudo", *command]).returncode:
                print("Setup did not finish.")
                return 1
        except FileNotFoundError:
            print("Setup needs sudo.")
            return 1
    print("Done. Unplug the keyboard or receiver and plug it in again. For Bluetooth, reconnect it.")
    return 0


def main():
    if getattr(sys, "frozen", False):
        # Other programs must use the system's libraries, not the packed ones.
        original = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        os.environ.pop("LD_LIBRARY_PATH", None)
        if original:
            os.environ["LD_LIBRARY_PATH"] = original
    options = sys.argv[1:]
    if options == ["setup"]:
        return setup()
    if not options or options[0] == "web":
        return server.main(options[1:])
    return cli.main(options)


if __name__ == "__main__":
    raise SystemExit(main())
