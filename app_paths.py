"""Paths for writable local application data (never PyInstaller's _MEIPASS)."""

from pathlib import Path
import os
import struct
import sys
import zlib

APP_NAME = "Faustina Ramirez"
LEGACY_DATA_DIRECTORY_NAME = "Chazinado Ramirez"


def _local_data_directory(base: Path) -> Path:
    legacy = base / LEGACY_DATA_DIRECTORY_NAME
    return legacy if legacy.exists() else base / APP_NAME


def data_directory() -> Path:
    if getattr(sys, "frozen", False):
        executable_dir = Path(sys.executable).resolve().parent
        try:
            probe = executable_dir / ".faustina_write_test"
            probe.write_text("", encoding="utf-8")
            probe.unlink()
            return executable_dir
        except OSError:
            pass
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return _local_data_directory(Path(local_app_data))
    return _local_data_directory(Path.home() / "AppData" / "Local")


def resource_path(relative: str) -> Path:
    """Resolve bundled resources separately from writable data."""
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return root / relative


def fallback_logo(destination: str | Path) -> Path:
    """Create a small circular brand mark without requiring imaging packages."""
    path = Path(destination)
    if path.is_file():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    size = 192
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            distance = ((x - size / 2) ** 2 + (y - size / 2) ** 2) ** 0.5
            if distance > 91:
                row.extend((250, 248, 245))
            elif distance > 83:
                row.extend((197, 139, 42))
            else:
                row.extend((16, 42, 113))
        rows.append(bytes(row))

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(b"".join(rows))) +
           chunk(b"IEND", b""))
    path.write_bytes(png)
    return path
