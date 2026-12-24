"""Find and open the keyboard on this system.

Every system file offers discover_devices(), access(node) and open_device(node, patience).
An open device offers name, send_feature(report) and get_feature(report_id, size) for the
cable, and write(report) and read(seconds) for the wireless connections. It is lossy if most
replies get lost, and then identity changes with every new connection.
"""

import sys

if sys.platform == "darwin":
    from .mac import access, discover_devices, open_device
else:
    from .linux import access, discover_devices, open_device

__all__ = ["access", "discover_devices", "open_device"]
