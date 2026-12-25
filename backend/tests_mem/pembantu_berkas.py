"""G5-D — isi teks sebuah berkas unduhan (CSV, Excel, HTML) untuk dibandingkan dengan yang boleh terlihat."""
import html
import io
import re
import zipfile
from typing import Any


def isi_teks(badan: Any) -> str:
    if isinstance(badan, str):
        badan = badan.encode()
    if badan[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(badan))
        badan = b"\n".join(z.read(n) for n in z.namelist() if n.endswith((".xml", ".csv")))
    return html.unescape(re.sub(r"<[^>]+>", " ", badan.decode("utf-8", "replace")))
