"""
pdf_engine.py — Mesin render PDF asli (server-side) untuk semua dokumen bisnis.

Alur: context ternormalisasi + template config + branding entitas
      → Jinja2 (MASTER_TEMPLATE) → HTML → engine PDF (WeasyPrint→Playwright; keduanya tidak ada = galat).

Dipakai oleh services/pdf_service.py. Semua dokumen memakai SATU master template
yang dikendalikan oleh `cfg` (template config) sehingga bisa dikustomisasi penuh.
"""
from __future__ import annotations
import logging
from decimal import Decimal, ROUND_HALF_UP
from jinja2 import Environment, BaseLoader, select_autoescape
from markupsafe import Markup

logger = logging.getLogger("pdf_engine")

# ─── Format uang & terbilang (Bahasa Indonesia) ──────────────────────────────
# FASE G-0 — mata uang aktif untuk dokumen yang sedang dirender. Diisi `pdf_service`
# dari `finance.base_currency` (setting yang DULU tombol palsu tanpa consumer).
_ACTIVE_CURRENCY = ["IDR"]


def set_document_currency(currency: str) -> None:
    """Tetapkan mata uang untuk rendering dokumen berikutnya (dipakai pdf_service)."""
    _ACTIVE_CURRENCY[0] = (currency or "IDR").upper()


def _sen(v) -> int:
    """Nominal → sen bulat (pembulatan setengah ke atas, bukan pembulatan bankir `format()`); tak terbaca → 0."""
    try:
        return int((Decimal(str(abs(float(v or 0)))) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (TypeError, ValueError, ArithmeticError):
        return 0


def fmt_rp(v, currency: str = "") -> str:
    """Format nominal mengikuti `finance.base_currency` (default Rupiah).

    Tetap menerima 1 argumen agar 30+ pemakaian lama tidak berubah.

    Pelatihan 18 Nov (audit dokumen cetak) — nominal BERSEN (PPN 12% × DPP nilai lain, pembulatan pajak `dua_desimal`)
    dulu dibulatkan `format(..., ".0f")` = pembulatan bankir: total SO Rp 3.381.337,50 tercetak "Rp 3.381.338" sedangkan
    terbilangnya "… tiga puluh tujuh rupiah" dan kwitansi Rp 3.268.672,50 tercetak "Rp 3.268.672". Kini mata uang tanpa
    desimal (Rupiah) mencetak sen HANYA bila nominalnya bersen ("Rp 3.381.337,50"); nominal bulat tetap "Rp 3.381.337".
    """
    from services.config_currency import CURRENCIES
    try:
        n = float(v or 0)
    except (TypeError, ValueError):
        n = 0.0
    cur = (currency or _ACTIVE_CURRENCY[0] or "IDR").upper()
    spec = CURRENCIES.get(cur, CURRENCIES["IDR"])
    sen = _sen(n)
    dec = int(spec["decimals"])
    if dec == 0 and sen % 100:
        dec = 2
    body = f"{Decimal(sen) / 100:,.{dec}f}"
    if spec["thousands"] != "," or spec["decimal"] != ".":
        body = body.replace(",", "\x00").replace(".", spec["decimal"]).replace("\x00", spec["thousands"])
    s = f"{spec['symbol']}{spec['space']}{body}"
    return f"-{s}" if n < 0 and sen else s


_SATUAN = ["", "satu", "dua", "tiga", "empat", "lima", "enam", "tujuh", "delapan", "sembilan", "sepuluh", "sebelas"]


def _terbilang(n: int) -> str:
    n = int(abs(n))
    if n < 12:
        return _SATUAN[n]
    if n < 20:
        return f"{_terbilang(n - 10)} belas"
    if n < 100:
        return f"{_terbilang(n // 10)} puluh {_terbilang(n % 10)}".strip()
    if n < 200:
        return f"seratus {_terbilang(n - 100)}".strip()
    if n < 1000:
        return f"{_terbilang(n // 100)} ratus {_terbilang(n % 100)}".strip()
    if n < 2000:
        return f"seribu {_terbilang(n - 1000)}".strip()
    if n < 1_000_000:
        return f"{_terbilang(n // 1000)} ribu {_terbilang(n % 1000)}".strip()
    if n < 1_000_000_000:
        return f"{_terbilang(n // 1_000_000)} juta {_terbilang(n % 1_000_000)}".strip()
    if n < 1_000_000_000_000:
        return f"{_terbilang(n // 1_000_000_000)} miliar {_terbilang(n % 1_000_000_000)}".strip()
    return f"{_terbilang(n // 1_000_000_000_000)} triliun {_terbilang(n % 1_000_000_000_000)}".strip()


def terbilang(n) -> str:
    """Nominal dalam huruf. Pelatihan 18 Nov — sen ikut dibaca ("… rupiah lima puluh sen") dan rupiahnya sama dengan
    angka yang tercetak (`fmt_rp`); dulu `int()` memotong sen sehingga angka & terbilang berbeda."""
    rupiah, sen = divmod(_sen(n), 100)
    words = " ".join(_terbilang(rupiah).split())
    out = f"{words} rupiah" if words else "nol rupiah"
    if sen:
        out += f" {' '.join(_terbilang(sen).split())} sen"
    return out[:1].upper() + out[1:]


# ─── MASTER TEMPLATE (Jinja2) ────────────────────────────────────────────────
MASTER_TEMPLATE = r"""
<!doctype html><html lang="id"><head><meta charset="utf-8"/>
<style>
  @page { size: {{ cfg.paper_size }} {{ cfg.orientation }}; margin: {{ cfg.margin_top }}mm {{ cfg.margin_right }}mm {{ cfg.margin_bottom }}mm {{ cfg.margin_left }}mm;
    {% if cfg.footer_text and cfg.footer_mode != 'none' and cfg.footer_mode != 'image' %}@bottom-center { content: "{{ cfg.footer_text | css_str }}"; font-size: 8pt; color:#888; }{% endif %}
    {% if cfg.show_page_numbers %}@bottom-right { content: "Hal. " counter(page) " / " counter(pages); font-size: 7.5pt; color:#999; }{% endif %}
  }
  * { box-sizing: border-box; }
  body { font-family: {{ cfg.font_family }}, Arial, sans-serif; color:#1a1a1a; font-size: {{ cfg.font_size }}pt; margin:0; position:relative; }
  {% if cfg.watermark_text or doc.watermark %}.watermark { position:fixed; top:42%; left:0; right:0; text-align:center; font-size:72pt; color:{{ cfg.color_primary }}; opacity:{{ ((cfg.watermark_opacity or 6) | float) / 100 }}; transform:rotate(-24deg); font-weight:800; z-index:0; }{% endif %}
  .kop-image img { width:100%; max-height:120px; object-fit:contain; display:block; }
  .kop-image { border-bottom:3px solid {{ cfg.color_primary }}; padding-bottom:6px; }
  .kop-none { height:{{ cfg.header_spacer_mm or 0 }}mm; }
  .footer-image { position:fixed; bottom:0; left:0; right:0; }
  .footer-image img { width:100%; max-height:60px; object-fit:contain; display:block; }
  .intro, .closing { font-size:9.5pt; color:#222; margin:10px 0; line-height:1.5; white-space:pre-wrap; }
  .closing { margin-top:12px; }
  .place-date { text-align:right; font-size:9.5pt; margin-top:14px; }
  .materai { font-size:8pt; color:#666; border:1px dashed #999; padding:2px 6px; display:inline-block; margin-top:4px; }
  .sign .space { position:relative; }
  .sign .space img.stamp { position:absolute; left:50%; top:50%; transform:translate(-40%,-50%) rotate(-8deg); max-height:64px; max-width:110px; opacity:.85; }
  .generated { font-size:7.5pt; color:#999; margin-top:14px; text-align:center; }
  {% set tb = cfg.table or {} %}
  table.items { font-size:{{ tb.font_size or 9 }}pt; }
  table.items th, table.items td { font-size:{{ tb.font_size or 9 }}pt;
    {% if tb.grid == 'none' %}border:none; border-bottom:1px solid transparent;{% elif tb.grid == 'horizontal' %}border:none; border-bottom:1px solid {{ tb.grid_color or '#bbb' }};{% else %}border:1px solid {{ tb.grid_color or '#bbb' }};{% endif %} }
  {% if not tb.header_fill %}table.items th { background:transparent; }{% endif %}
  {% if tb.zebra %}table.items tbody tr:nth-child(even) td { background:#F5F6F8; }{% endif %}
  {% if tb.total_highlight %}.totals .row.strong { background:{{ cfg.color_primary }}0F; padding:5px 6px; border-radius:4px; }{% endif %}
  .content { position:relative; z-index:1; }
  .kop { display:flex; align-items:center; gap:14px; border-bottom:3px solid {{ cfg.color_primary }}; padding-bottom:10px; }
  .kop img { max-width:64px; max-height:64px; object-fit:contain; }
  .kop .co { font-size:16pt; font-weight:800; color:{{ cfg.color_primary }}; line-height:1.1; }
  .kop .addr { font-size:8.5pt; color:#555; margin-top:2px; }
  .doctitle { text-align:right; text-transform:uppercase; letter-spacing:1px; font-size:15pt; font-weight:800; color:{{ cfg.color_accent }}; margin:10px 0 2px; }
  .docno { text-align:right; font-size:9.5pt; color:#444; margin-bottom:8px; }
  .parties { display:flex; justify-content:space-between; gap:20px; margin:10px 0; }
  /* P1-E (N1) — satu kata yang sangat panjang dipatahkan, tidak menimpa kolom sebelahnya; angka tetap utuh. */
  .party { font-size:9.5pt; flex:1 1 0; min-width:0; overflow-wrap:anywhere; }
  .party .lbl { font-size:8pt; text-transform:uppercase; color:#8a8a8a; letter-spacing:.4px; margin-bottom:2px; }
  .party .nm { font-weight:700; }
  .meta { display:grid; grid-template-columns:1fr 1fr; gap:2px 20px; margin:10px 0; font-size:9.5pt; }
  .meta .row { display:flex; gap:8px; min-width:0; }
  .meta .k { width:120px; color:#666; flex:0 0 auto; }
  .meta .v { font-weight:600; min-width:0; overflow-wrap:anywhere; }
  table.items { width:100%; border-collapse:collapse; margin:10px 0; }
  table.items th, table.items td { border:1px solid #bbb; padding:5px 7px; font-size:9pt; }
  table.items th { background: {{ cfg.color_primary }}14; text-transform:uppercase; font-size:7.5pt; letter-spacing:.3px; color:#333; }
  td.num, th.num { text-align:right; font-variant-numeric:tabular-nums; }
  /* Pelatihan 18 Nov — "Rp" dan angkanya dulu terpisah dua baris di kolom sempit (Harga, Subtotal). */
  td.num { white-space:nowrap; }
  table.items td:not(.num) { overflow-wrap:anywhere; }
  .sign .nm { overflow-wrap:anywhere; }
  td.ctr, th.ctr { text-align:center; }
  /* PP-03 — daftar roll beribu baris: nomor roll dibaca petugas di rak, jadi tidak patah dua baris; dan satu baris tidak terbelah dua halaman. */
  table.items td.utuh { white-space:nowrap; overflow-wrap:normal; }
  table.items tr { break-inside:avoid; page-break-inside:avoid; }
  .totals { margin-left:auto; width:46%; margin-top:6px; page-break-inside:avoid; }
  .totals .row { display:flex; justify-content:space-between; gap:10px; padding:3px 0; font-size:9.5pt; }
  .totals .row span + span { white-space:nowrap; text-align:right; }
  .totals .row.strong { border-top:2px solid #333; font-weight:800; font-size:11pt; margin-top:3px; padding-top:5px; color:{{ cfg.color_primary }}; }
  .terbilang { font-style:italic; color:#444; margin:8px 0; font-size:9pt; }
  .notes { margin-top:8px; font-size:9pt; color:#444; border-left:3px solid {{ cfg.color_primary }}44; padding-left:8px; white-space:pre-line; }
  .signs { display:flex; justify-content:space-around; gap:12px; margin-top:34px; page-break-inside:avoid; }
  .sign { text-align:center; font-size:8.5pt; flex:1; }
  .sign .role { font-weight:700; margin-bottom:2px; }
  .sign .space { height:56px; display:flex; align-items:center; justify-content:center; }
  .sign .space img { max-height:52px; max-width:120px; }
  .sign .nm { border-top:1px solid #333; padding-top:3px; }
  .esign { margin-top:16px; border:1.5px dashed {{ cfg.color_primary }}; border-radius:6px; padding:10px 12px; display:flex; gap:14px; align-items:center; background:{{ cfg.color_primary }}08; }
  .esign .qr img { width:84px; height:84px; }
  .esign .info { font-size:8.5pt; color:#333; }
  .esign .info b { color:{{ cfg.color_primary }}; }
  .status-chip { display:inline-block; border:1px solid #999; border-radius:4px; padding:1px 7px; font-size:8pt; text-transform:uppercase; letter-spacing:.4px; }
  /* FASE G-4 — kop wajib menyebut surat lain (blok jejak antar dokumen) */
  .refs { margin:8px 0 4px; border:1px solid {{ cfg.color_primary }}33; border-radius:6px; padding:7px 9px; display:flex; gap:10px; align-items:center; background:{{ cfg.color_primary }}0A; }
  .refs .qr img { width:60px; height:60px; display:block; }
  .refs .body { flex:1; font-size:8.5pt; color:#333; }
  .refs .ttl { font-size:7.5pt; text-transform:uppercase; letter-spacing:.4px; color:{{ cfg.color_primary }}; font-weight:800; margin-bottom:2px; }
  .refs .nums { font-weight:700; font-size:9.5pt; }
  .refs .rel { color:#666; }
  .refs .hint { color:#888; font-size:7.5pt; margin-top:2px; }
  /* PM-T2 — instruksi bayar berkode (rekening tujuan dari master, bukan naskah ketikan) */
  .payins { margin:10px 0 4px; border:1.5px solid {{ cfg.color_primary }}; border-radius:6px; padding:8px 10px; page-break-inside:avoid; }
  .payins .ttl { font-size:8pt; text-transform:uppercase; letter-spacing:.4px; color:{{ cfg.color_primary }}; font-weight:800; margin-bottom:4px; }
  .payins .blk { font-family:'DejaVu Sans Mono', monospace; font-size:9pt; white-space:pre; line-height:1.45; }
  .payins .blk + .blk { margin-top:6px; padding-top:6px; border-top:1px dashed #bbb; }
  .appendix { page-break-before:always; margin-top:18px; border-top:2px dashed #ccc; padding-top:6px; }
  .appendix .doctitle { font-size:12pt; }
  /* P1-E (N2) — lebar kolom dan tinggi baris dihitung `pdf_lampiran.susun`; tepi sel di sini harus sama dengan hitungannya. */
  .appendix table.pas { table-layout:fixed; }
  .appendix table.pas th, .appendix table.pas td { padding:5px 4px; }
  .appendix table.pas td.num { white-space:normal; }
</style></head><body>
  {% if cfg.watermark_text or doc.watermark %}<div class="watermark">{{ cfg.watermark_text or doc.watermark }}</div>{% endif %}
  <div class="content">
    {% if cfg.header_mode == 'image' and branding.header_image_src %}
    <div class="kop-image"><img src="{{ branding.header_image_src }}"/></div>
    {% elif cfg.header_mode == 'none' %}
    <div class="kop-none"></div>
    {% else %}
    <div class="kop">
      {% if cfg.show_logo and branding.logo_src %}<img src="{{ branding.logo_src }}"/>{% endif %}
      <div style="flex:1">
        <div class="co">{{ branding.company_name }}</div>
        {% if branding.tagline %}<div class="addr" style="font-style:italic">{{ branding.tagline }}</div>{% endif %}
        <div class="addr">{{ branding.address }}{% if branding.phone %} · Telp {{ branding.phone }}{% endif %}{% if branding.email %} · {{ branding.email }}{% endif %}{% if branding.website %} · {{ branding.website }}{% endif %}{% if branding.npwp %} · NPWP {{ branding.npwp }}{% endif %}</div>
      </div>
    </div>
    {% endif %}
    {% if cfg.footer_mode == 'image' and branding.footer_image_src %}<div class="footer-image"><img src="{{ branding.footer_image_src }}"/></div>{% endif %}
    <div class="doctitle">{{ doc.title }}</div>
    <div class="docno">{% if doc.number %}No. <b>{{ doc.number }}</b>{% endif %}{% if doc.date %}{% if doc.number %} · {% endif %}{{ doc.date }}{% endif %}{% if doc.status %} · <span class="status-chip">{{ doc.status }}</span>{% endif %}</div>

    {% if doc.refs_block and doc.refs_block['items'] %}
    <div class="refs">
      {% if doc.refs_block.qr_src %}<div class="qr"><img src="{{ doc.refs_block.qr_src }}"/></div>{% endif %}
      <div class="body">
        <div class="ttl">Referensi Dokumen</div>
        <div class="nums">Merujuk: {{ doc.refs_block.text }}{% if doc.refs_block.hidden %} <span class="rel">+{{ doc.refs_block.hidden }} lainnya</span>{% endif %}</div>
        <div class="rel">{% for it in doc.refs_block['items'] %}{{ it.rel_label }} {{ it.label }} <b>{{ it.number }}</b>{% if not loop.last %} · {% endif %}{% endfor %}</div>
        {# UAT 24 Okt (audit UI tahap 2, G5-11) — host localhost/127.x tidak ditulis: penerima surat tak bisa membukanya. #}
        {% if doc.refs_block.qr_src %}<div class="hint">Scan QR untuk membuka Jejak Dokumen (seluruh rantai surat terkait).{% if doc.refs_block.trace_host and not (doc.refs_block.trace_host.startswith('localhost') or doc.refs_block.trace_host.startswith('127.')) %} Atau buka {{ doc.refs_block.trace_host }} › Jejak Dokumen, cari nomor {{ doc.number }}.{% endif %}</div>{% endif %}
      </div>
    </div>
    {% endif %}

    {% if doc.party_to %}
    <div class="parties">
      <div class="party"><div class="lbl">Dari</div><div class="nm">{{ branding.company_name }}</div><div>{{ branding.address }}</div></div>
      <div class="party" style="text-align:right"><div class="lbl">{{ doc.party_to.title or 'Kepada' }}</div><div class="nm">{{ doc.party_to.name }}</div>{% if doc.party_to.address %}<div>{{ doc.party_to.address }}</div>{% endif %}{% if doc.party_to.phone %}<div>{{ doc.party_to.phone }}</div>{% endif %}</div>
    </div>
    {% endif %}

    {% if doc.intro_text %}<div class="intro">{{ doc.intro_text }}</div>{% endif %}

    {% if doc.meta %}
    <div class="meta">
      {% for m in doc.meta %}<div class="row"><span class="k">{{ m.label }}</span><span class="v">{{ m.value }}</span></div>{% endfor %}
    </div>
    {% endif %}

    {% if doc.columns and doc['items'] %}
    <table class="items">
      {% if (cfg.table or {}).get('show_header', True) %}<thead><tr>{% for c in doc.columns %}<th class="{{ c.align }}">{{ c.label }}</th>{% endfor %}</tr></thead>{% endif %}
      <tbody>
        {% for it in doc['items'] %}<tr>{% for c in doc.columns %}<td class="{{ c.align }}">{{ it.get(c.key, '') }}</td>{% endfor %}</tr>{% endfor %}
      </tbody>
    </table>
    {% endif %}

    {% if doc.totals %}
    <div class="totals">
      {% for t in doc.totals %}<div class="row {% if t.strong %}strong{% endif %}"><span>{{ t.label }}</span><span>{{ t.value }}</span></div>{% endfor %}
    </div>
    <div style="clear:both"></div>
    {% endif %}
    {# Pelatihan 18 Nov — terbilang tepat di bawah total yang dibacanya (dulu sesudah tabel tambahan). #}
    {% if cfg.show_terbilang and doc.terbilang %}<div class="terbilang">Terbilang: <b>{{ doc.terbilang }}</b></div>{% endif %}

    {% if doc.payment_instruction %}
    <div class="payins">
      <div class="ttl">Instruksi Pembayaran</div>
      {% for b in doc.payment_instruction %}<div class="blk">{{ b.lines | join('\n') }}</div>{% endfor %}
    </div>
    {% endif %}

    {% if doc.swatches %}
    <div style="margin-top:10px;display:flex;flex-wrap:wrap;gap:8px">
      {% for sw in doc.swatches %}<div style="width:120px;font-size:9px"><div style="height:44px;border:1px solid #999;background:{{ sw.hex or '#ffffff' }}"></div><div style="font-weight:700;margin-top:2px">{{ sw.label }}</div><div>{{ sw.sub }}</div></div>{% endfor %}
    </div>
    {% endif %}

    {% for im in doc.images or [] %}
    <div style="margin-top:10px;text-align:center;page-break-inside:avoid{% if im.kecil %};display:inline-block;vertical-align:top;width:48%{% endif %}"><img src="{{ im.src }}" style="max-width:100%;max-height:{{ '65mm' if im.kecil else '150mm' }};border:1px solid #ddd"/><div style="font-size:9px;color:#555;margin-top:2px">{{ im.caption }}</div></div>
    {% endfor %}

    {% for xt in doc.extra_tables or [] %}
    <div class="xt-title" style="margin-top:10px;font-weight:700;font-size:11px">{{ xt.title }}</div>
    <table class="items">
      <thead><tr>{% for c in xt.columns %}<th class="{{ c.align }}">{{ c.label }}</th>{% endfor %}</tr></thead>
      <tbody>{% for it in xt['items'] %}<tr>{% for c in xt.columns %}<td class="{{ c.align }}">{{ it.get(c.key, '') }}</td>{% endfor %}</tr>{% endfor %}</tbody>
    </table>
    {% if xt.note %}<div class="notes" style="margin-top:4px">{{ xt.note }}</div>{% endif %}
    {% endfor %}

    {% if doc.notes %}<div class="notes"><b>Catatan:</b> {{ doc.notes }}</div>{% endif %}
    {% if doc.closing_note %}<div class="closing">{{ doc.closing_note }}</div>{% endif %}
    {% if doc.place_date %}<div class="place-date">{{ doc.place_date }}</div>{% endif %}

    {% if doc.signatures %}
    <div class="signs">
      {% for s in doc.signatures %}
      <div class="sign"><div class="role">{{ s.label }}</div>{% if cfg.show_materai and loop.first %}<div class="materai">{{ cfg.materai_note or 'Bermeterai cukup' }}</div>{% endif %}<div class="space">{% if s.stamp_src %}<img class="stamp" src="{{ s.stamp_src }}"/>{% endif %}{% if s.signature_src %}<img src="{{ s.signature_src }}"/>{% endif %}</div><div class="nm">{{ s.name or '(&nbsp;.................&nbsp;)' | safe }}{% if s.role %}<br/><span style="color:#888">{{ s.role }}</span>{% endif %}</div></div>
      {% endfor %}
    </div>
    {% endif %}
    {% if cfg.show_generated_note %}<div class="generated">Dokumen ini dihasilkan oleh sistem Kain Nusantara{% if doc.number %} · {{ doc.number }}{% endif %}.</div>{% endif %}

    {% if doc.esign %}
    <div class="esign">
      {% if doc.esign.qr_src %}<div class="qr"><img src="{{ doc.esign.qr_src }}"/></div>{% endif %}
      <div class="info">
        <div><b>DOKUMEN TERVERIFIKASI ELEKTRONIK</b></div>
        {% if doc.esign.people %}
        {% for p in doc.esign.people %}
        <div>Ditandatangani oleh: <b>{{ p.name }}</b>{% if p.role %} — {{ p.role }}{% endif %}{% if p.at %} · {{ p.at }}{% endif %}</div>
        {% endfor %}
        {% else %}
        <div>Ditandatangani oleh: <b>{{ doc.esign.signers }}</b></div>
        {% endif %}
        <div>Kode Verifikasi: <b>{{ doc.esign.code }}</b> · {{ doc.esign.signed_at }}</div>
        <div>Hash: {{ doc.esign.hash_short }}</div>
        <div style="color:#777">Scan QR / kunjungi {{ doc.esign.verify_url }} untuk memverifikasi keaslian.</div>
      </div>
    </div>
    {% elif doc.esign_superseded %}
    <div class="generated" style="color:#B45309">BELUM DITANDATANGANI (versi baru) — {{ doc.esign_superseded.message }} Tanda tangan terakhir: {{ doc.esign_superseded.last_signed_at }}.</div>
    {% endif %}

    {# G1-E (SJ-1) — lampiran dokumen (mis. "Lampiran 1/3 · Daftar Kemasan SJ-…"): tiap blok mulai di lembar baru, sesudah
       tanda tangan. Bagian dari isi dokumen (ikut hash tanda tangan). #}
    {% for ap in doc.appendix or [] %}
    <div class="appendix">
      <div class="doctitle">{{ ap.title }}</div>
      {% if ap.subtitle %}<div class="docno">{{ ap.subtitle }}</div>{% endif %}
      <table class="items{% if ap.columns[0].lebar %} pas{% endif %}">
        <thead><tr>{% for c in ap.columns %}<th class="{{ c.align }}"{% if c.lebar %} style="width:{{ c.lebar }}%"{% endif %}>{{ c.label }}</th>{% endfor %}</tr></thead>
        <tbody>{% for it in ap['items'] %}<tr>{% for c in ap.columns %}<td class="{{ c.align }}">{{ it.get(c.key, '') }}</td>{% endfor %}</tr>{% endfor %}</tbody>
      </table>
      {% if ap.note %}<div class="notes">{{ ap.note }}</div>{% endif %}
    </div>
    {% endfor %}
  </div>
</body></html>
"""


def css_str(value) -> Markup:
    """Teks pengguna di dalam string CSS (`content: "…"` footer halaman).

    Pelatihan 18 Nov (audit naskah dokumen) — dulu teks footer di-escape HTML di dalam `<style>` (yang TIDAK di-decode
    peramban/WeasyPrint): "Kain & Co" tercetak "Kain &amp; Co", tanda kutip tercetak "&#34;". Kini di-escape menurut
    aturan string CSS; `<`/`>` ditulis sebagai escape CSS supaya `</style>` tidak bisa menutup blok gaya."""
    out = []
    for ch in str(value or ""):
        if ch in ('"', "\\"):
            out.append("\\" + ch)
        elif ch in ("\n", "\r", "\t"):
            out.append(" ")
        elif ch == "<":
            out.append("\\3C ")
        elif ch == ">":
            out.append("\\3E ")
        else:
            out.append(ch)
    return Markup("".join(out))


_env = Environment(loader=BaseLoader(), autoescape=select_autoescape(["html", "xml"]))
_env.filters["css_str"] = css_str
_tmpl = _env.from_string(MASTER_TEMPLATE)


# UAT 24 Okt (audit UI 106 — pratinjau Template PDF) — kode status mentah ("waiting_stock", "unpaid",
# "settled_by_return") dulu tercetak apa adanya di chip status & baris meta "Status …". Peta ini sejalan dengan
# `frontend/src/utils/docStatus.js`; kode tak dikenal dirapikan ("some_code" → "Some code").
PAYMENT_STATUS_LABEL = {
    "unbilled": "Belum ditagih", "unpaid": "Belum dibayar", "pending": "Belum dibayar", "partial": "Dibayar sebagian",
    "partially_paid": "Dibayar sebagian", "paid": "Lunas", "overpaid": "Lebih bayar", "overdue": "Lewat tempo",
    "settled_by_return": "Lunas via retur", "refunded": "Dikembalikan", "void": "Batal",
}
DOC_STATUS_LABEL = {
    "draft": "Draf", "pending": "Menunggu", "pending_approval": "Menunggu persetujuan",
    "waiting_approval": "Menunggu persetujuan", "approved": "Disetujui", "rejected": "Ditolak",
    "cancelled": "Dibatalkan", "confirmed": "Terkonfirmasi", "processing": "Diproses",
    "waiting_stock": "Pending (menunggu barang)", "ready_to_ship": "Siap kirim", "picking": "Sedang dipick", "picked": "Sudah dipick",
    "packed": "Dikemas", "dispatched": "Dikirim", "shipped": "Dikirim", "in_transit": "Dalam perjalanan",
    "delivered": "Terkirim", "received": "Diterima", "partially_received": "Diterima sebagian",
    "inspecting": "Sedang diinspeksi", "inspected": "Selesai inspeksi", "in_progress": "Sedang berjalan",
    "completed": "Selesai", "done": "Selesai", "closed": "Ditutup", "posted": "Diposting", "open": "Terbuka",
    "sent": "Terkirim", "expired": "Kedaluwarsa",
    # UAT 24 Okt (audit UI tahap 2, G5-10) — status giliran notifikasi (turn_notification_service) yang dulu
    # tercetak mentah ("tahap: refund_settled").
    "partially_shipped": "Dikirim sebagian", "receiving": "Sedang diterima",
    "reserved": "Dipesan", "submitted": "Diajukan", "refund_settled": "Selesai · pengembalian dana",
    "credit_settled": "Selesai · saldo pelanggan", "nego_settled": "Selesai · nego",
    "settled": "Selesai · per roll (campuran)",
    # G5-14 — status umum master/roll/pekerjaan yang ikut dilabeli Pusat Export (dulu "Active", "Ready").
    "active": "Aktif", "inactive": "Nonaktif", "archived": "Diarsipkan", "failed": "Gagal", "released": "Dilepas",
    "on_hold": "Ditahan", "hold": "Ditahan", "ready": "Siap", "scheduled": "Dijadwalkan", "verified": "Diverifikasi",
    "in_production": "Dalam produksi", "reversed": "Dibalik", "voided": "Dianulir", "waiting": "Menunggu",
    "new": "Baru", "available": "Tersedia", "quarantine": "Karantina", "sold": "Terjual", "scrapped": "Dibuang",
    "waiting_goods": "Menunggu barang",
    "qc_pending": "Menunggu QC", "escalated": "Dieskalasi", "created": "Dibuat",
}


def status_label(code, payment: bool = False) -> str:
    if code in (None, ""):
        return ""
    c = str(code)
    if payment and c in PAYMENT_STATUS_LABEL:
        return PAYMENT_STATUS_LABEL[c]
    if c in DOC_STATUS_LABEL:
        return DOC_STATUS_LABEL[c]
    if c in PAYMENT_STATUS_LABEL:
        return PAYMENT_STATUS_LABEL[c]
    if "_" in c or c.islower():
        t = c.replace("_", " ")
        return t[:1].upper() + t[1:]
    return c


def _label_statuses(doc: dict) -> dict:
    """Salinan dangkal `doc` dengan status & meta "Status …" berlabel Indonesia (dokumen asli tidak diubah)."""
    out = dict(doc)
    if out.get("status"):
        out["status"] = status_label(out["status"], payment=str(out.get("title") or "").lower().startswith("faktur"))
    meta = out.get("meta")
    if isinstance(meta, list):
        out["meta"] = [({**m, "value": status_label(m.get("value"), payment="bayar" in str(m.get("label") or "").lower())}
                        if isinstance(m, dict) and str(m.get("label") or "").lower().startswith("status")
                        and m.get("value") not in (None, "", "-") else m)
                       for m in meta]
    return out


def render_html(cfg: dict, branding: dict, doc: dict) -> str:
    return _tmpl.render(cfg=cfg, branding=branding, doc=_label_statuses(doc))


# ─── Engine PDF (fallback chain) ─────────────────────────────────────────────
_ENGINE_CACHE: dict = {}
TANPA_MESIN = "Mesin cetak PDF di server ini belum terpasang lengkap, jadi PDF tidak bisa dibuat. Hubungi Admin aplikasi."


def render_pdf(html: str) -> tuple[bytes, str]:
    """Return (pdf_bytes, engine_used)."""
    # 1) WeasyPrint (utama)
    try:
        from weasyprint import HTML
        pdf = HTML(string=html).write_pdf()
        if pdf and pdf[:4] == b"%PDF":
            return pdf, "weasyprint"
    except Exception as e:  # noqa: BLE001
        _ENGINE_CACHE["weasyprint_error"] = str(e)
    # 2) Playwright chromium (hanya di mesin pengembang)
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page()
            pg.set_content(html, wait_until="networkidle")
            pdf = pg.pdf(format="A4", print_background=True)
            b.close()
        if pdf and pdf[:4] == b"%PDF":
            return pdf, "playwright"
    except Exception as e:  # noqa: BLE001
        _ENGINE_CACHE["playwright_error"] = str(e)
    # Dulu di sini lahir satu halaman bertuliskan "PDF fallback": berkasnya tampak jadi dan bisa terkirim ke pelanggan.
    logger.error("[pdf_engine] tidak ada mesin cetak yang jalan: %s", _ENGINE_CACHE)
    raise RuntimeError(TANPA_MESIN)
