"""G8-A — PDF e-katalog: isi yang sama persis dengan halaman umum (potret `publik`), ber-kop badan usaha."""
from __future__ import annotations

import asyncio
import base64
from typing import Any, Dict, Tuple

from jinja2 import Environment

from services.ekatalog_halaman import rak, spek
from services.ekatalog_publik import foto_kecil
from services.pdf_engine import render_pdf
from services.samar_berkas import html_terlihat
from services.pdf_resolvers import fmt_date
from services.pdf_service import get_branding
from services.penyimpanan_awan import PenyimpananTakTerhubung

_env = Environment(autoescape=True)
_TMPL = _env.from_string("""<!doctype html><html lang="id"><head><meta charset="utf-8"><style>
@page { size:A4; margin:15mm 13mm 17mm;
  @bottom-left { content:"Berlaku sampai {{ sampai }}"; font-size:8pt; color:#6b6b73; }
  @bottom-right { content:"Halaman " counter(page) " dari " counter(pages); font-size:8pt; color:#6b6b73; } }
body { font-family:'DejaVu Sans', Arial, sans-serif; color:#1c1c1e; font-size:9pt; margin:0; }
.kop { border-bottom:1.5pt solid #1c1c1e; padding-bottom:7pt; }
.kop img { max-height:42pt; max-width:120pt; float:right; }
.co { font-size:13pt; font-weight:700; } .addr { font-size:8pt; color:#6b6b73; }
h1 { font-size:18pt; margin:12pt 0 2pt; } .cat { margin:0 0 4pt; white-space:pre-line; } .ket { color:#6b6b73; font-size:8.5pt; margin:0; }
h2 { font-size:12pt; margin:14pt 0 5pt; break-after:avoid; }
.b { border:0.6pt solid #d8d8dc; border-radius:5pt; margin:0 0 7pt; padding:8pt; break-inside:avoid; }
.b:after { content:""; display:block; clear:both; }
.f { float:left; width:112pt; height:84pt; object-fit:cover; border-radius:3pt; margin-right:10pt; }
.n { font-size:11pt; font-weight:700; } .s { color:#6b6b73; font-size:8.5pt; } .h { font-weight:700; margin-top:2pt; }
table { width:100%; border-collapse:collapse; margin-top:5pt; } td { padding:2.6pt 4pt 2.6pt 0; border-top:0.5pt solid #ededf0; vertical-align:middle; }
.t { overflow:hidden; } .sw { display:inline-block; width:9pt; height:9pt; border-radius:50%; border:0.5pt solid #8e8e93; vertical-align:-1pt; margin-right:4pt; }
td:first-child { width:45%; } .r { text-align:right; } .g { color:#126e2c; } .o { color:#8c4a00; } .a { color:#6b6b73; }
</style></head><body>
<div class="kop">{% if branding.logo_src %}<img src="{{ branding.logo_src }}">{% endif %}<div class="co">{{ branding.company_name or p.penjual }}</div>
<div class="addr">{{ branding.address }}{% if branding.phone %} · Telp {{ branding.phone }}{% endif %}</div></div>
<h1>{{ p.judul }}</h1>{% if p.catatan %}<p class="cat">{{ p.catatan }}</p>{% endif %}
<p class="ket">Disiapkan oleh {{ p.kontak_nama }} (WhatsApp +{{ p.kontak_wa }}), {{ per }}. Berlaku sampai {{ sampai }}.</p>
{% for judul, isi in rak %}<h2>{{ judul }}</h2>
{% for b in isi %}<div class="b">{% if foto.get(b.kunci) %}<img class="f" src="{{ foto[b.kunci] }}">{% endif %}<div class="t">
<div class="n">{{ b.nama }}</div><div class="s">{{ spek(b) }}{% if b.ilustrasi %} · gambar ilustrasi{% endif %}</div>{% if b.harga %}<div class="h">{{ b.harga }}</div>{% endif %}
<table>{% for w in b.warna %}<tr><td>{% if w.hex %}<span class="sw" style="background:{{ w.hex }}"></span>{% endif %}{{ w.nama }}</td>
{% if p.dengan_harga %}<td>{% if w.harga != b.harga %}{{ w.harga }}{% endif %}</td>{% endif %}<td class="r {{ 'g' if w.stok == 'Tersedia' else 'o' if w.stok.startswith('Perkiraan') else 'a' }}">{{ w.stok }}</td></tr>{% endfor %}</table>
</div></div>{% endfor %}{% endfor %}
<p class="ket">{% if p.catatan_harga %}{{ p.catatan_harga }} {% endif %}Ketersediaan{% if p.dengan_harga %} dan harga{% endif %} per {{ per }}; pastikan lagi saat memesan. Warna cetakan bisa sedikit berbeda dari kain aslinya.</p>
</body></html>""")


async def pdf(d: Dict[str, Any]) -> Tuple[bytes, str]:
    """(isi PDF, nama berkas) dari potret katalog `d`."""
    p, foto = d["publik"], {}
    for kunci, jalan in ((d.get("dalam") or {}).get("foto") or {}).items():
        try:
            data = await foto_kecil(jalan)
        except PenyimpananTakTerhubung:   # G9-A — katalog tetap terbit; barangnya tampil tanpa foto
            data = None
        if data:
            foto[kunci] = "data:image/jpeg;base64," + base64.b64encode(data).decode()
    html = _TMPL.render(p=p, rak=rak(p["barang"]), spek=spek, foto=foto, branding=await get_branding(d["entity_id"]),
                        per=fmt_date(p["keadaan_per"]), sampai=fmt_date(p["berlaku_sampai"]))
    isi, _ = await asyncio.to_thread(render_pdf, await html_terlihat(html))
    nama = "-".join("".join(c if c.isascii() and c.isalnum() else " " for c in p["judul"]).lower().split())[:60]
    return isi, f"katalog-{nama or 'kain'}.pdf"
