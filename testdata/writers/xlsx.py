"""Byte-for-byte reproducible xlsx files.

openpyxl stamps the current time into docProps/core.xml and every zip entry. We save to
memory, then rewrite the zip with fixed timestamps and fixed document properties.
"""

import io
import re
import zipfile
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook

FIXED_TIME = datetime(2025, 1, 1)  # noqa: DTZ001 (written into the file as naive local time)
_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
_W3CDTF = "2025-01-01T00:00:00Z"


def new_workbook() -> Workbook:
    wb = Workbook()
    wb.properties.creator = "gst-recon-agent testdata"
    wb.properties.lastModifiedBy = "gst-recon-agent testdata"
    wb.properties.created = FIXED_TIME
    wb.properties.modified = FIXED_TIME
    return wb


def _fix_core_xml(xml: bytes) -> bytes:
    text = xml.decode("utf-8")
    for tag in ("dcterms:created", "dcterms:modified"):
        text = re.sub(rf"(<{tag}[^>]*>)[^<]*(</{tag}>)", rf"\g<1>{_W3CDTF}\g<2>", text)
    return text.encode("utf-8")


def save_deterministic(wb: Workbook, path: Path) -> None:
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    out = io.BytesIO()
    with (
        zipfile.ZipFile(buffer) as src,
        zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as dst,
    ):
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "docProps/core.xml":
                data = _fix_core_xml(data)
            fixed = zipfile.ZipInfo(info.filename, date_time=_ZIP_TIME)
            fixed.compress_type = zipfile.ZIP_DEFLATED
            fixed.external_attr = 0o600 << 16
            dst.writestr(fixed, data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out.getvalue())
