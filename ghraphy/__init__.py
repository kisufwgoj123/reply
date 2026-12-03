from importlib import import_module
from typing import Any

from .add import add
from .subtract import subtract

_UPGRADE_EXPORTS = {"upgrade", "MultiError"}
_EXPONENT_EXPORTS = {
    "compute_auto_update",
    "auto_update",
    "ExponentTerm",
    "read_power_series",
    "sync_auto_update",
    "read_coeff_map",
    "ExponentError",
}
_TRANSFER_EXPORTS = {"download", "upload", "DownloadError"}

__all__ = [
    "add",
    "subtract",
    "upgrade",
    "MultiError",
    "download",
    "upload",
    "DownloadError",
    "compute_auto_update",
    "ExponentTerm",
    "read_power_series",
    "sync_auto_update",
    "read_coeff_map",
    "ExponentError",
]

def __getattr__(name: str) -> Any:
    if name == "auto_update":
        module = import_module(".auto_update", __name__)
        value = getattr(module, name)
        globals()[name] = value
        return value
    if name in _UPGRADE_EXPORTS:
        module = import_module(".upgrade", __name__)
        value = getattr(module, name)
        globals()[name] = value
        return value
    if name in _TRANSFER_EXPORTS:
        module = import_module(".devide", __name__)
        value = getattr(module, name)
        globals()[name] = value
        return value
    if name in _EXPONENT_EXPORTS:
        module = import_module(".auto_update", __name__)
        value = getattr(module, name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")