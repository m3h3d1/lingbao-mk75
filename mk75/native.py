"""Use the system's own libraries."""

import ctypes


def load(path, functions):
    """Open a library and declare its functions as {name: (result, *arguments)}."""
    library = ctypes.CDLL(path)
    for name, (result, *arguments) in functions.items():
        getattr(library, name).restype = result
        getattr(library, name).argtypes = arguments
    return library


def framework(name, functions):
    """Open one of macOS's frameworks."""
    return load(f"/System/Library/Frameworks/{name}.framework/{name}", functions)
