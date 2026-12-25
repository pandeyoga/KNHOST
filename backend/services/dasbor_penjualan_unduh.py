"""G5-A — unduhan Dasbor Penjualan: Excel (ringkasan berkop, tren, rincian, daftar dokumen) dan PDF berkop PT.

Isi = saringan yang sedang dipakai di layar, dibaca lewat fungsi yang sama dengan layar (`dasbor_penjualan`), jadi angka
berkas = angka layar. Nominal yang tersembunyi bagi pengunduh tidak ditulis; berkasnya mengatakan itu.
"""
from __future__ import annotations

import asyncio
import base64
import io
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from services import dasbor_penjualan as dp
from services import definisi_penjualan as defs
from services.analytics_time import now_wib

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
#: Dokumen per daftar di Excel. Lebih dari ini ditulis sebagian, dan lembarnya mengatakan jumlah yang tidak ikut.
MAKS_DOKUMEN = 20_000
MAKS_BARIS_PDF = 60
RP, ANGKA, PERSEN = '#,##0;[Red]-#,##0', '#,##0.##', '0.0"%"'
JUDUL = "Laporan Penjualan"
SEMBUNYI = "Nilai uang tidak ditampilkan untuk peran pengunduh."


#: Isi berkas: laporan utuh, atau satu daftar saja (tombol Unduh di bawah tabel rincian / daftar dokumen).
UTUH, RINCIAN, DOKUMEN = "", "rincian", "dokumen"
HANYA = (UTUH, RINCIAN, DOKUMEN)


@dataclass(frozen=True)
class Daftar:
    """Daftar yang sedang dilihat di layar: belahan rincian, atau ukuran/sebab daftar dokumen, beserta cari & urutnya."""
    belah: str = "pelanggan"
    ukuran: str = dp.PESANAN
    sebab: str = ""
    q: str = ""
    urut: str = ""


async def _kumpul(s: dp.Saringan, butir: str, lengkap: bool, hanya: str, dft: Daftar) -> Dict[str, Any]:
    ringkas, saringan, pt = await asyncio.gather(dp.ringkasan(s), dp.nama_saringan(s), dp._nama("pt", s.entity_ids))
    d: Dict[str, Any] = {"ringkas": ringkas, "saringan": saringan, "tren": None, "tren_kirim": None, "rincian": [],
                         "dokumen": [], "pt": [(pt.get(i) or {}).get("nama", i) for i in s.entity_ids]}
    if hanya == RINCIAN:
        d["rincian"] = [await dp.rincian(s, dft.belah, dft.q, dft.urut or "-pesanan")]
        d["cari"] = dft.q
        return d
    if hanya == DOKUMEN:
        d["dokumen"] = [await dp.dokumen(s, dft.ukuran, sebab=dft.sebab, q=dft.q, urut=dft.urut or "-tanggal", ambil=MAKS_DOKUMEN)]
        d["cari"] = dft.q
        return d
    d["tren"] = await dp.tren(s, dp.PESANAN, butir)
    d["tren_kirim"] = None if s.tersembunyi else await dp.tren(s, dp.TERKIRIM, butir)
    d["rincian"] = [await dp.rincian(s, dft.belah)]
    if lengkap:
        d["rincian"] += [await dp.rincian(s, b) for b in ("pelanggan", "barang", "kota", "sales") if b != dft.belah]
        d["dokumen"] = [await dp.dokumen(s, u, urut="tanggal", ambil=MAKS_DOKUMEN) for u in (dp.PESANAN, dp.TERKIRIM)]
    return d


def _jam_wib(iso: str) -> str:
    return f"{datetime.fromisoformat(iso).astimezone(now_wib().tzinfo).strftime('%d/%m/%Y %H:%M')} WIB"


def _kepala(s: dp.Saringan, d: Dict[str, Any], oleh: str, cakupan: str, segar: Dict[str, Any]) -> List[Tuple[str, str]]:
    out = [("Periode", d["ringkas"]["periode"]["teks"])]
    if s.banding:
        out.append(("Dibandingkan dengan", f"{dp.BANDING[s.cara_banding]} ({d['ringkas']['pembanding']['teks']})"))
    out.append(("PT", ", ".join(d["pt"])))
    out += [(x["label"], x["nilai"]) for x in d["saringan"]]
    if d.get("cari"):
        out.append(("Dicari", d["cari"]))
    out.append(("Cakupan", cakupan))
    out.append(("Dibuat", f"{now_wib().strftime('%d/%m/%Y %H:%M')} WIB" + (f" oleh {oleh}" if oleh else "")))
    if not segar.get("siap"):
        out.append(("Catatan", "Angka sedang disiapkan ulang dan mungkin belum lengkap. Unduh lagi beberapa menit kemudian."))
    elif segar.get("disusul"):
        out.append(("Catatan", f"Angka sedang disusul: perubahan sesudah {_jam_wib(segar['per'])} belum terhitung. Unduh lagi "
                               "beberapa menit kemudian."))
    return out


def _kartu(d: Dict[str, Any], s: dp.Saringan) -> List[Dict[str, Any]]:
    out = []
    for k in ("pesanan", "terkirim", "jumlah_pesanan", "rata_rata", "pelanggan_aktif"):
        c = d["ringkas"]["kartu"][k]
        uang = c["satuan"] == "rupiah"
        if uang and s.tersembunyi:
            continue
        out.append({"label": c["label"], "uang": uang, "kini": c.get("nilai") if uang else c.get("angka"),
                    "dulu": c.get("banding") if uang else c.get("angka_banding"),
                    "pct": c.get("pct") if uang else c.get("angka_naik_pct"), "ket": c["keterangan"]})
    return out


def _kolom_rincian(r: Dict[str, Any], s: dp.Saringan) -> List[Tuple[str, str, str]]:
    kol = [("nama", r["judul"], "teks")]
    if r["belah"] in ("pelanggan", "barang"):
        kol.append(("kode", "Kode", "teks"))
        kol.append(("ket", "Kota" if r["belah"] == "pelanggan" else "Warna", "teks"))
    if not s.tersembunyi:
        kol.append(("pesanan", "Pesanan", "uang"))
        if s.banding:
            kol += [("banding", "Pesanan pembanding", "uang"), ("pct", "Naik/turun", "persen")]
        kol += [("porsi_pct", "Porsi", "persen"), ("terkirim", "Terkirim", "uang")]
    kol.append(("jumlah_pesanan", "Jumlah pesanan", "angka"))
    if r["belah"] == "barang":
        kol += [("qty", "Banyaknya", "angka"), ("satuan_qty", "Satuan", "teks")]
    return kol


# ── Excel ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _tgl(v: Any) -> Any:
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return v


_LEMBAR_DOKUMEN: Dict[str, Tuple[str, List[Tuple[str, str, str]]]] = {
    dp.PESANAN: ("Pesanan", [("tanggal", "Tanggal", "tanggal"), ("nomor", "Nomor pesanan", "teks"),
                             ("pelanggan", "Pelanggan", "teks"), ("status_label", "Status", "teks")]),
    dp.TERKIRIM: ("Pengiriman dan retur", [("tanggal", "Tanggal", "tanggal"), ("jenis_label", "Jenis", "teks"),
                                           ("nomor", "Nomor", "teks"), ("nomor_pesanan", "Nomor pesanan", "teks"),
                                           ("pelanggan", "Pelanggan", "teks")]),
}


def _tulis_excel(s: dp.Saringan, d: Dict[str, Any], kepala: List[Tuple[str, str]], kop: Dict[str, Any]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook(write_only=True)
    tebal, besar, kelabu = Font(bold=True), Font(bold=True, size=14), Font(color="666666")
    isi_judul = PatternFill("solid", fgColor="EDEFF2")

    def sel(ws, v: Any, fmt: str = "", font: Optional[Font] = None, fill=None, bungkus: bool = False):
        c = WriteOnlyCell(ws, value=v)
        if isinstance(v, str):
            c.data_type = "s"      # teks berawalan "=" tetap teks, bukan rumus
        if fmt:
            c.number_format = fmt
        if font:
            c.font = font
        if fill:
            c.fill = fill
        if bungkus:
            c.alignment = Alignment(wrap_text=True, vertical="top")
        return c

    def lembar(judul: str, lebar: List[int], beku: str = ""):
        ws = wb.create_sheet(judul[:31])
        for i, w in enumerate(lebar, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        if beku:
            ws.freeze_panes = beku
        return ws

    def baris_judul(ws, teks: List[str]):
        ws.append([sel(ws, t, font=tebal, fill=isi_judul) for t in teks])

    FMT = {"uang": RP, "angka": ANGKA, "persen": PERSEN, "tanggal": "dd/mm/yyyy", "teks": ""}

    # 1. Ringkasan
    ws = lembar("Ringkasan", [26, 22, 22, 14, 80])
    ws.append([sel(ws, kop.get("company_name") or "", font=besar)])
    for t in (kop.get("address"), " · ".join(x for x in (kop.get("phone"), kop.get("email")) if x)):
        if t and t != "-":
            ws.append([sel(ws, t, font=kelabu)])
    ws.append([])
    ws.append([sel(ws, JUDUL, font=besar)])
    for k, v in kepala:
        ws.append([sel(ws, k, font=tebal), sel(ws, v)])
    ws.append([])
    baris_judul(ws, ["Angka", "Periode ini"] + (["Pembanding", "Naik/turun"] if s.banding else ["", ""]) + ["Artinya"])
    for c in _kartu(d, s):
        f = RP if c["uang"] else ANGKA
        ws.append([sel(ws, c["label"], font=tebal), sel(ws, c["kini"], f),
                   sel(ws, c["dulu"] if s.banding else None, f), sel(ws, c["pct"] if s.banding else None, PERSEN),
                   sel(ws, c["ket"], bungkus=True)])
    if s.tersembunyi:
        ws.append([sel(ws, SEMBUNYI, font=kelabu)])
    laris = d["ringkas"]["kartu"].get("barang_terlaris")
    if laris:
        ws.append([sel(ws, "Barang terlaris", font=tebal), sel(ws, laris["nama"]), sel(ws, laris.get("nilai"), RP)])
    if d["ringkas"].get("isi_terkirim"):
        ws.append([])
        baris_judul(ws, ["Isi angka Terkirim", "Nilai"])
        for x in d["ringkas"]["isi_terkirim"]:
            ws.append([sel(ws, x["label"]), sel(ws, x["nilai"], RP)])
    if d["ringkas"]["tidak_dihitung"]:
        ws.append([])
        baris_judul(ws, ["Tidak dihitung", "Jumlah pesanan"] + ([] if s.tersembunyi else ["Nilai"]))
        for x in d["ringkas"]["tidak_dihitung"]:
            ws.append([sel(ws, x["label"]), sel(ws, x["jumlah"], ANGKA)] +
                      ([] if s.tersembunyi else [sel(ws, x["nilai"], RP)]))

    # 2. Tren
    t, tk = d["tren"], d["tren_kirim"]
    if t:
        ws = lembar("Tren", [30, 20, 30, 20, 20], "A2")
        kv, kb = ("nilai", "banding") if t["satuan"] == "rupiah" else ("angka", "angka_banding")
        f = RP if t["satuan"] == "rupiah" else ANGKA
        baris_judul(ws, ["Tanggal", t["label"]] + (["Tanggal pembanding", f"{t['label']} pembanding"] if s.banding else []) +
                    (["Terkirim"] if tk else []))
        for i, x in enumerate(t["titik"]):
            row = [sel(ws, x["label_panjang"]), sel(ws, x.get(kv), f)]
            if s.banding:
                row += [sel(ws, x.get("label_banding") or ""), sel(ws, x.get(kb), f)]
            if tk:
                row.append(sel(ws, tk["titik"][i].get("nilai"), RP))
            ws.append(row)

    # 3. Rincian
    for r in d["rincian"]:
        kol = _kolom_rincian(r, s)
        ws = lembar(f"Per {r['judul']}", [38 if k == "nama" else 20 for k, _l, _t in kol], "B2")
        baris_judul(ws, [lbl for _k, lbl, _t in kol])
        for x in r["rows"]:
            ws.append([sel(ws, x.get(k), FMT[tp]) for k, _l, tp in kol])
        if not s.tersembunyi:
            j = {**r["jumlah"], "nama": "Jumlah"}
            ws.append([sel(ws, j.get(k), FMT[tp], tebal) for k, _l, tp in kol])

    # 4. Dokumen
    for dok in d["dokumen"]:
        judul, kol = _LEMBAR_DOKUMEN[dok["ukuran"]]
        judul = f"Tidak dihitung ({dp.TIDAK_DIHITUNG[dok['sebab']]})" if dok["sebab"] else judul
        kol = kol + ([("pt", "PT", "teks")] if len(s.entity_ids) > 1 else []) + \
            ([] if s.tersembunyi else [("nilai", "Nilai", "uang")])
        ws = lembar(judul, [14] + [26] * (len(kol) - 1), "A2")
        baris_judul(ws, [lbl for _k, lbl, _t in kol])
        for x in dok["items"]:
            ws.append([sel(ws, _tgl(x.get(k)) if tp == "tanggal" else x.get(k), FMT[tp]) for k, _l, tp in kol])
        if not s.tersembunyi:
            ws.append([sel(ws, "Jumlah", font=tebal)] + [sel(ws, None)] * (len(kol) - 2) +
                      [sel(ws, dok["jumlah_nilai"], RP, tebal)])
        if dok["total"] > len(dok["items"]):
            ws.append([sel(ws, f"{dok['total'] - len(dok['items']):,} dokumen lain tidak ditulis; persempit periodenya. Jumlah "
                               "di atas sudah termasuk semuanya.".replace(",", ".", 1), font=kelabu)])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── PDF ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _rp(v: Any) -> str:
    """Rupiah bulat dengan tanda minus; kosong = tanda hubung."""
    if v is None:
        return "–"
    n = int(round(float(v)))
    return f"{'-' if n < 0 else ''}Rp {abs(n):,}".replace(",", ".")


def _bulat(v: Any) -> str:
    return "–" if v is None else f"{float(v):,.2f}".rstrip("0").rstrip(".").replace(",", "\0").replace(".", ",").replace("\0", ".")


def _persen(v: Optional[float]) -> str:
    """Naik/turun; di atas 1.000% angka di belakang koma tidak berarti."""
    if v is None:
        return "–"
    teks = f"{v:,.0f}".replace(",", ".") if abs(v) >= 1000 else f"{v:.1f}".replace(".", ",")
    return f"{'+' if v > 0 else ''}{teks}%"


def _gambar_tren(t: Dict[str, Any], warna: str) -> str:
    """Grafik garis SVG (satu sumbu): periode ini garis penuh, pembanding garis abu putus-putus."""
    kv, kb = ("nilai", "banding") if t["satuan"] == "rupiah" else ("angka", "angka_banding")
    titik = t["titik"]
    semua = [x[k] for x in titik for k in (kv, kb) if x.get(k) is not None]
    if len(titik) < 2 or not any(semua):
        return ""
    lebar, tinggi, kiri, bawah, atas = 720, 210, 62, 24, 26
    maks, mins = max(max(semua), 0), min(min(semua), 0)
    langkah = _langkah((maks - mins) / 4)
    maks = -(-maks // langkah) * langkah
    mins = (mins // langkah) * langkah
    X = lambda i: kiri + (lebar - kiri - 14) * i / (len(titik) - 1)   # noqa: E731
    Y = lambda v: atas + (tinggi - atas - bawah) * (1 - (v - mins) / (maks - mins))   # noqa: E731

    def garis(k: str) -> List[str]:
        out: List[str] = []
        seg: List[str] = []
        for i, x in enumerate(titik):
            if x.get(k) is None:
                if len(seg) > 1:
                    out.append(" ".join(seg))
                seg = []
            else:
                seg.append(f"{X(i):.1f},{Y(x[k]):.1f}")
        if len(seg) > 1:
            out.append(" ".join(seg))
        return out
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {lebar} {tinggi}" width="{lebar}" height="{tinggi}" '
         'font-family="Arial, sans-serif" font-size="9" fill="#555">']
    v = mins
    while v <= maks + langkah / 2:
        p.append(f'<line x1="{kiri}" x2="{lebar - 14}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="#E3E5E8" stroke-width="1"/>'
                 f'<text x="{kiri - 6}" y="{Y(v) + 3:.1f}" text-anchor="end">{_singkat(v)}</text>')
        v += langkah
    lompat = max(1, -(-len(titik) // 10))
    for i in range(0, len(titik), lompat):
        if titik[i]["label"]:
            jangkar = "end" if i and X(i) > lebar - 40 else "middle"
            p.append(f'<text x="{X(i):.1f}" y="{tinggi - 8}" text-anchor="{jangkar}">{titik[i]["label"]}</text>')
    p += [f'<polyline points="{g}" fill="none" stroke="#8A8F98" stroke-width="1.5" stroke-dasharray="5 4"/>' for g in garis(kb)]
    p += [f'<polyline points="{g}" fill="none" stroke="{warna}" stroke-width="2" stroke-linejoin="round"/>' for g in garis(kv)]
    p.append(f'<line x1="{kiri}" x2="{kiri + 20}" y1="10" y2="10" stroke="{warna}" stroke-width="2"/>'
             f'<text x="{kiri + 25}" y="13">{t["label"]} {t["periode"]["teks"]}</text>')
    if t.get("pembanding"):
        x0 = kiri + 235
        p.append(f'<line x1="{x0}" x2="{x0 + 20}" y1="10" y2="10" stroke="#8A8F98" stroke-width="1.5" stroke-dasharray="5 4"/>'
                 f'<text x="{x0 + 25}" y="13">Pembanding {t["pembanding"]["teks"]}</text>')
    p.append("</svg>")
    return "data:image/svg+xml;base64," + base64.b64encode("".join(p).encode()).decode()


def _langkah(v: float) -> float:
    """Jarak garis bantu yang bulat (1, 2, 5 × pangkat sepuluh)."""
    if v <= 0:
        return 1.0
    pangkat = 10 ** (len(str(int(v))) - 1) if v >= 1 else 1
    return float(next(k * pangkat for k in (1, 2, 5, 10) if k * pangkat >= v))


def _singkat(v: float) -> str:
    for batas, nama in ((1e12, " T"), (1e9, " M"), (1e6, " jt"), (1e3, " rb")):
        if abs(v) >= batas:
            return f"{v / batas:.1f}".rstrip("0").rstrip(".").replace(".", ",") + nama
    return f"{v:.0f}"


async def _html(s: dp.Saringan, d: Dict[str, Any], kepala: List[Tuple[str, str]], kop_pt: str) -> str:
    from services import pdf_service
    from services.pdf_engine import render_html
    cfg = {**await pdf_service.get_template_cfg(pdf_service.DEFAULT_CODE, kop_pt), "show_terbilang": False,
           "show_materai": False, "watermark_text": "", "show_page_numbers": True}
    kol = lambda daftar: [{"key": k, "label": lbl, "align": "num" if num else ""} for k, lbl, num in daftar]   # noqa: E731
    angka = [{"label": c["label"], "kini": (_rp if c["uang"] else _bulat)(c["kini"]),
              "dulu": (_rp if c["uang"] else _bulat)(c["dulu"]), "pct": _persen(c["pct"])} for c in _kartu(d, s)]
    r = d["rincian"][0]
    # Selebar kertas A4 tegak: kode, warna, dan porsi hanya di Excel, begitu juga kota dan jumlah pesanan bila ada kolom
    # pembanding; satuan ditulis di belakang banyaknya.
    buang = {"porsi_pct", "kode", "satuan_qty"}
    if r["belah"] == "barang":
        buang |= {"ket", "jumlah_pesanan"} if s.banding else {"ket"}
    elif s.banding:
        buang.add("ket")
    kr = [(k, lbl, tp) for k, lbl, tp in _kolom_rincian(r, s) if k not in buang]
    ubah = {"uang": _rp, "angka": _bulat, "persen": _persen, "teks": lambda v: v or ""}
    baris = [{k: ubah[tp](x.get(k)) for k, _l, tp in kr} for x in r["rows"][:MAKS_BARIS_PDF]]
    if r["belah"] == "barang":
        for b, x in zip(baris, r["rows"]):
            b["qty"] = f"{b['qty']} {x.get('satuan_qty') or ''}".strip()
    if not s.tersembunyi:
        j = {**r["jumlah"], "nama": "Jumlah"}
        baris.append({k: (ubah[tp](j[k]) if k in j else "") for k, _l, tp in kr})
    tabel = [{"title": f"Per {r['judul'].lower() if r['belah'] != 'pt' else 'PT'}", "columns": kol([(k, lbl, tp != "teks") for k, lbl, tp in kr]),
              "items": baris, "note": (f"{len(r['rows']) - MAKS_BARIS_PDF} baris lain tidak dicetak; jumlahnya sudah termasuk. "
                                       "Daftar lengkap ada di unduhan Excel.") if len(r["rows"]) > MAKS_BARIS_PDF else ""}]
    if d["ringkas"]["tidak_dihitung"]:
        tabel.append({"title": "Tidak dihitung sebagai penjualan",
                      "columns": kol([("label", "Sebab", False), ("jumlah", "Jumlah pesanan", True)] +
                                     ([] if s.tersembunyi else [("nilai", "Nilai", True)])),
                      "items": [{"label": x["label"], "jumlah": _bulat(x["jumlah"]), "nilai": _rp(x.get("nilai"))}
                                for x in d["ringkas"]["tidak_dihitung"]], "note": ""})
    svg = _gambar_tren(d["tren"], cfg.get("color_primary") or "#1F2937")
    catatan = [f"{defs.NAMA[dp.PESANAN]}: {defs.KETERANGAN[dp.PESANAN]}", f"{defs.NAMA[dp.TERKIRIM]}: {defs.KETERANGAN[dp.TERKIRIM]}"]
    if s.tersembunyi:
        catatan = [SEMBUNYI]
    return render_html(cfg, await pdf_service.get_branding(kop_pt), {
        "title": JUDUL, "number": "", "date": d["ringkas"]["periode"]["teks"],
        "meta": [{"label": k, "value": v} for k, v in kepala],
        "columns": kol([("label", "Angka", False), ("kini", "Periode ini", True)] +
                       ([("dulu", "Pembanding", True), ("pct", "Naik/turun", True)] if s.banding else [])),
        "items": angka, "images": [{"src": svg, "caption": ""}] if svg else [], "extra_tables": tabel,
        "notes": " ".join(catatan)})


async def buat(s: dp.Saringan, format: str, *, butir: str, oleh: str, cakupan: str, segar: Dict[str, Any],
               kop: str, hanya: str = UTUH, daftar: Daftar = Daftar()) -> Tuple[bytes, str, str]:
    """(isi berkas, nama berkas, tipe) laporan penjualan menurut saringan `s`; `hanya` = satu daftar saja (Excel)."""
    if hanya not in HANYA or (hanya and format != "xlsx"):
        raise dp.SaringanSalah("Pilihan unduhan tidak dikenal.")
    d = await _kumpul(s, butir, format == "xlsx", hanya, daftar)
    kepala = _kepala(s, d, oleh, cakupan, segar)
    awal = {UTUH: "laporan-penjualan", RINCIAN: f"penjualan-per-{daftar.belah}", DOKUMEN: "penjualan-dokumen"}[hanya]
    nama = f"{awal}-{s.periode.date_from.isoformat()}-sd-{s.periode.date_to.isoformat()}.{format}"
    if format == "xlsx":
        from services import pdf_service
        kepala_pt = await pdf_service.get_branding(kop)
        return await asyncio.to_thread(_tulis_excel, s, d, kepala, kepala_pt), nama, XLSX
    from services.pdf_engine import render_pdf
    from services.samar_berkas import html_terlihat
    isi, _mesin = await asyncio.to_thread(render_pdf, await html_terlihat(await _html(s, d, kepala, kop)))
    return isi, nama, "application/pdf"
