"""Find and open the keyboard on this system.

Every system file offers discover_devices(), access(node) and open_device(node, patience).
An open device offers name, send_feature(report) and get_feature(report_id, size), and on
Linux also write(report) and read(seconds) for the wireless connections.
"""

import sys

if sys.platform == "darwin":
    from .mac import access, discover_devices, open_device
else:
    from .linux import access, discover_devices, open_device

__all__ = ["access", "discover_devices", "open_device"]
