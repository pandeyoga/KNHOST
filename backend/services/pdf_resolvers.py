"""
pdf_resolvers.py — Ubah dokumen sumber (per doc_type) menjadi CONTEXT ternormalisasi
yang dikonsumsi MASTER_TEMPLATE. Setiap resolver async(doc, db) -> dict.

DOC_REGISTRY = SSOT daftar jenis dokumen yang bisa dicetak/PDF/e-sign/kirim.
"""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from services.alamat_cetak import alamat_cetak, alamat_faktur, alamat_pemasok, teks_alamat
from services.pdf_engine import fmt_rp, status_label, terbilang

# UAT 24 Okt (audit UI tahap 2, G5-11) — dokumen cetak berbahasa Indonesia: dulu `strftime("%d %b %Y")` mencetak
# bulan Inggris ("25 Oct 2026") dalam zona server (UTC), dan angka `:g` bergaya Inggris ("353.79 yard", "5337.91").
_BULAN = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")
_WIB = timezone(timedelta(hours=7))


def fmt_date(s) -> str:
    """"25 Okt 2026" (WIB bila stempel berzona; tanggal polos apa adanya). Kosong → ""."""
    if not s:
        return ""
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return str(s)[:10]
    if d.tzinfo:
        d = d.astimezone(_WIB)
    return f"{d.day:02d} {_BULAN[d.month - 1]} {d.year}"


def fmt_now(seconds: bool = False) -> str:
    """Stempel "Dicetak" — "25 Okt 2026 14.30 WIB"."""
    d = datetime.now(_WIB)
    t = f"{d.hour:02d}.{d.minute:02d}" + (f".{d.second:02d}" if seconds else "")
    return f"{d.day:02d} {_BULAN[d.month - 1]} {d.year} {t} WIB"


def fmt_num(v, max_dec: int = 2) -> str:
    """Angka gaya Indonesia: ribuan bertitik, desimal berkoma, nol di belakang dibuang ("5.337,91", "12", "0,75")."""
    try:
        n = float(v or 0)
    except (TypeError, ValueError):
        return str(v)
    txt = f"{abs(n):,.{max_dec}f}"
    if "." in txt:
        txt = txt.rstrip("0").rstrip(".")
    txt = txt.replace(",", "\x00").replace(".", ",").replace("\x00", ".")
    return f"-{txt}" if n < 0 and txt != "0" else txt


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _uses_dpp_nilai_lain(doc, base: float) -> bool:
    """DPP nilai lain dipakai? Bendera dokumen bila ada (TX-T1: potret pajak dokumen lebih dulu); PO lama tanpa bendera
    → DPP ≈ 11/12 × harga."""
    dpp = _num(doc.get("dpp"))
    if dpp <= 0:
        return False
    snap = doc.get("tax_snapshot") or {}
    if snap.get("dpp_nilai_lain") is not None:
        return bool(snap.get("dpp_nilai_lain"))
    if doc.get("dpp_nilai_lain") is not None:
        return bool(doc.get("dpp_nilai_lain"))
    return base > 0 and abs(dpp - base * 11 / 12) <= 1 and abs(dpp - base) > 1


def _total_rows(doc, *, grand=None, rate_key: str = "ppn_rate", amount_key: str = "ppn_amount",
                default_rate=11) -> list:
    """Baris total dokumen. Keputusan pemilik K-03 (26 Okt): "Total" = TERMASUK PPN; DPP tampil sebagai rincian;
    PPN 12% atas DPP nilai lain → baris "DPP nilai lain (11/12)". Urutan:
    DPP (harga sebelum PPN) · [DPP nilai lain (11/12)] · PPN x% · Total (termasuk PPN).
    G5-11 (sebelumnya): "Subtotal · DPP nilai lain (11/12 × subtotal) · PPN 12% × DPP · Grand Total"."""
    grand = _num(doc.get("grand_total", doc.get("total_amount")) if grand is None else grand)
    ppn = _num(doc.get(amount_key))
    if ppn <= 0:
        return [{"label": "Total", "value": fmt_rp(grand), "strong": True}]
    base = round(grand - ppn, 2)   # harga sebelum PPN — benar untuk harga belum/sudah termasuk PPN
    rate = fmt_num(doc.get(rate_key, default_rate))
    rows = [{"label": "DPP (harga sebelum PPN)", "value": fmt_rp(base)}]
    if _uses_dpp_nilai_lain(doc, base):
        from services.tax_config_service import faktor_teks   # TX-T1 — pecahan dari potret dokumen
        rows.append({"label": f"DPP nilai lain ({faktor_teks(doc.get('tax_snapshot'))})", "value": fmt_rp(doc.get("dpp"))})
        label = f"PPN {rate}% × DPP nilai lain"
    else:
        label = f"PPN {rate}%"
    if doc.get("ppn_mode") == "included":
        label += " (sudah termasuk dalam harga)"
    rows.append({"label": label, "value": fmt_rp(ppn)})
    rows.append({"label": "Total (termasuk PPN)", "value": fmt_rp(grand), "strong": True})
    return rows


def _pihak(judul: str, dokumen: dict, nama: str = "", *, pelanggan: dict | None = None, telepon: bool = True) -> dict:
    """Kotak penerima cetakan untuk PELANGGAN — alamat & telepon dari satu pintu (`alamat_cetak`: potret dokumen dulu).
    `nama` kosong → nama penerima di alamat kirim, lalu nama pelanggan dokumen."""
    a = alamat_cetak(dokumen, pelanggan)
    out = {"title": judul, "name": nama or a["nama"] or dokumen.get("customer_name"), "address": a["alamat"]}
    return {**out, "phone": a["telepon"]} if telepon else out


async def _pihak_pesanan(judul: str, pesanan: dict, db, nama: str = "", *, tagih: bool = False) -> dict:
    """G2-A — kotak penerima cetakan PESANAN dan FAKTUR. Pesanan: alamat kirimnya. Faktur (`tagih`), dan pesanan yang tidak
    punya alamat kirim (ambil sendiri): alamat tagih, atau kota pelanggan dengan keterangan belum lengkap."""
    kirim = pesanan.get("shipping_address")
    if not tagih and (kirim.get("address") if isinstance(kirim, dict) else kirim):
        return _pihak(judul, pesanan, nama)
    cust = await db.customers.find_one({"id": pesanan.get("customer_id")}, {
        "_id": 0, "city": 1, "addresses": 1, "pic_name": 1, "phone": 1, "contacts": 1}) if pesanan.get("customer_id") else None
    pihak, faktur = _pihak(judul, pesanan, nama, pelanggan=cust), alamat_faktur(pesanan, cust)
    return {**pihak, "address": faktur["alamat"], "phone": faktur["telepon"] or pihak.get("phone")}


def _pihak_pemasok(judul: str, pemasok: dict, nama: str = "", telepon: str = "") -> dict:
    """Kotak penerima cetakan untuk PEMASOK / mitra (alamat + kota dari master)."""
    return {"title": judul, "name": nama or pemasok.get("name"), "address": alamat_pemasok(pemasok),
            "phone": pemasok.get("phone") or telepon}


def _nama_orang(val) -> str:
    """Nama penanda tangan: satu nama atau daftar nama (dulu daftar tercetak "['Budi Santoso']")."""
    if isinstance(val, (list, tuple)):
        return ", ".join(str(x) for x in dict.fromkeys(val) if x)
    return str(val or "")


#: Kode kondisi & alasan retur → kata di cetakan (alasan yang diketik bebas dicetak apa adanya).
_KONDISI_CETAK = {"ok": "Baik", "damaged": "Rusak", "rejected_qc": "Ditolak QC"}
_ALASAN_RETUR_BELI = {"cacat": "Barang cacat", "salah_kirim": "Salah kirim", "kelebihan": "Kelebihan kirim",
                      "lain": "Lain-lain"}


# UAT 24 Okt (P3.1) — surat perintah kerja sampel: SATU surat per supplier (dipilih lewat ?supplier_id= di rute).
import contextvars as _cv
WO_SUPPLIER: "_cv.ContextVar[str]" = _cv.ContextVar("wo_supplier", default="")


async def _design_print_image(db, design_id: str):
    """PNG cetak desain (atau artwork versi ACC) → data URI untuk ditanam di surat."""
    import base64
    d = await db.design_gallery.find_one({"id": design_id}, {"_id": 0}) if design_id else None
    if not d:
        return None, None
    files = d.get("files") or []
    pick = next((f for f in files if f.get("kind") == "print_png"), None) or next(
        (f for f in files if (f.get("kind") or "artwork") == "artwork" and str(f.get("content_type", "")).startswith("image/")
         and int(f.get("version") or 1) == int(d.get("approved_version") or d.get("version") or 1)), None)
    if not pick:
        return d, None
    try:
        from services import design_gallery_service as _g
        data, ctype = await _g.get_file_bytes(d["id"], pick["id"])
        return d, {"src": f"data:{ctype or 'image/png'};base64,{base64.b64encode(data).decode()}",
                   "caption": f"{d.get('code', '')} · {pick.get('filename', '')}"
                              + (" · PNG cetak" if pick.get("kind") == "print_png" else " · artwork ACC (PNG cetak belum ada)")}
    except Exception:  # noqa: BLE001 — surat tetap terbit, gambarnya ditandai tidak tersedia
        return d, None


#: Foto acuan warna di surat labdip: paling banyak sekian, dikecilkan supaya suratnya tetap ringan dikirim.
FOTO_SURAT, SISI_FOTO = 4, 1200


async def _foto_acuan_warna(foto: list) -> list:
    """Foto contoh kain/swatch pesanan → gambar di surat. Nama berkas tidak ikut (bisa memuat nama pelanggan)."""
    import base64
    import io
    from PIL import Image, ImageOps
    from services import storage_service as storage
    out = []
    for f in foto[:FOTO_SURAT]:
        try:
            data, _tipe = await storage.get_object(f["path"])
            with Image.open(io.BytesIO(data)) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((SISI_FOTO, SISI_FOTO))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=88)
            out.append({"src": f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode()}",
                        "caption": f"Contoh warna {len(out) + 1}", "kecil": True})
        except Exception:  # noqa: BLE001 — surat tetap terbit dan menyebut fotonya belum terbaca
            continue
    return out


async def resolve_md_sample_work_order(doc, db) -> dict:
    from services.design_studio_service import SAMPLE_STATUS_LABEL
    from services.penyaji_sample import pemasok_asli
    sid = pemasok_asli(doc, WO_SUPPLIER.get() or "")
    parts = doc.get("participants") or []
    part = next((p for p in parts if p.get("supplier_id") == sid), None) or (parts[0] if parts else {})
    sid = part.get("supplier_id") or sid
    sup = await db.suppliers.find_one({"id": sid}, {"_id": 0}) if sid else None
    rounds = [r for r in doc.get("rounds") or [] if r.get("supplier_id") == sid]
    types = list(doc.get("sample_types") or ([doc["sample_type"]] if doc.get("sample_type") else []))
    spec = await db.md_specs.find_one({"id": doc.get("spec_id")}, {"_id": 0}) if doc.get("spec_id") else {}
    spec = spec or {}
    tgt = spec.get("target") or {}
    due = max((r.get("due_date") or "" for r in rounds), default="") or doc.get("target_date") or ""
    idx = next((i for i, p in enumerate(parts, start=1) if p.get("supplier_id") == sid), 1)
    meta = [{"label": "No. sampel", "value": doc.get("number", "")},
            {"label": "Jenis", "value": " + ".join(t.capitalize() for t in types) or "—"},
            {"label": "Target selesai", "value": fmt_date(due) or "—"},
            {"label": "PIC MD", "value": doc.get("created_by", "") or "—"},
            {"label": "Spesifikasi", "value": spec.get("number", "") or "—"},
            {"label": "Kain dasar", "value": spec.get("base_fabric_name", "") or "—"}]
    if doc.get("special_order_number") or doc.get("so_number"):
        meta.append({"label": "Untuk pesanan", "value": doc.get("special_order_number") or doc.get("so_number")})
    if doc.get("color_batch_id"):
        meta.append({"label": "Kelompok labdip", "value": f"warna {doc.get('color_batch_index')} dari {doc.get('color_batch_size')}"})
    extra, swatches, images = [], [], []
    if "labdip" in types:
        from services import rnd_flow_service as _flow
        ct = doc.get("color_target") or {}
        pantone = ct.get("pantone_code") or ""
        if not pantone and ct.get("color_id"):
            col = await db.color_library.find_one({"id": ct["color_id"]}, {"_id": 0}) or {}
            pantone = col.get("pantone_code") or (col.get("code") if (col.get("system") or "") in ("TCX", "TPX", "C", "U") else "")
        foto = [] if pantone else _flow.foto_warna(doc)   # G6-A — tanpa Pantone, contohnya = foto pesanan
        images += await _foto_acuan_warna(foto)
        extra.append({"title": "LABDIP — warna target", "columns": [_col("code", "Kode KN"), _col("name", "Nama warna"),
                                                                      _col("pantone", "Pantone"), _col("hex", "Hex")],
                      "items": [{"code": ct.get("code") or "(baru — dibuat saat ACC)", "name": ct.get("name", ""),
                                 "pantone": pantone or "—", "hex": ct.get("hex", "") or "—"}],
                      "note": ("Cocokkan warna dengan kode Pantone di atas; kotak warna hanya acuan layar/cetak." if pantone
                               else "Cocokkan warna dengan foto contoh di surat ini." if images
                               else "Foto contohnya belum terbaca. Minta foto atau contoh kainnya ke PIC MD." if foto
                               else "Cocokkan warna dengan kode warna (hex) di atas; minta contoh fisik bila ragu.")})
        if pantone or ct.get("hex"):   # acuannya hanya foto → kotak putih kosong menyesatkan
            swatches.append({"hex": ct.get("hex") or "#ffffff", "label": ct.get("name") or "Warna target",
                             "sub": f"Pantone {pantone}" if pantone else "Pantone —"})
    if "handfeel" in types or "labdip" in types:
        keys = [("fabric_type", "Jenis kain"), ("construction", "Konstruksi"), ("gramasi", "Gramasi (gsm)"),
                ("lebar", "Lebar (cm)"), ("epi", "EPI"), ("ppi", "PPI"), ("yarn_warp", "Benang lusi"),
                ("yarn_weft", "Benang pakan"), ("yarn", "Benang"), ("composition", "Komposisi"), ("finishing", "Finishing")]
        from services.special_order_brief import JENIS_KAIN
        tgt = {**tgt, "fabric_type": "Belum ditentukan" if spec.get("jenis_kain_belum_tahu")   # G6-A — nilai sementara, bukan permintaan
               else JENIS_KAIN.get(tgt.get("fabric_type"), tgt.get("fabric_type"))}
        rows = [{"k": lbl, "v": f"{tgt[k]:g}" if isinstance(tgt[k], float) else str(tgt[k])} for k, lbl in keys if tgt.get(k) not in (None, "", [], {})]
        if rows:
            extra.append({"title": ("HANDFEEL — konstruksi" if "handfeel" in types else "Konstruksi kain dasar"),
                          "columns": [_col("k", "Parameter"), _col("v", "Target")], "items": rows})
    if "proofing" in types:
        d, img = await _design_print_image(db, doc.get("design_id") or "")
        d = d or {}
        extra.append({"title": "PROOFING — desain", "columns": [_col("k", "Parameter"), _col("v", "Nilai")], "items": [
            {"k": "Kode desain", "v": doc.get("design_code") or d.get("code", "—")},
            {"k": "Judul", "v": doc.get("design_title") or d.get("title", "")},
            {"k": "Versi ACC", "v": str(d.get("approved_version") or doc.get("design_version") or "—")},
            {"k": "Repeat (cm)", "v": str(d.get("repeat_cm") or "—")},
            {"k": "Jumlah warna / screen", "v": f"{d.get('color_count') or '—'} / {d.get('screen_count') or '—'}"},
            {"k": "Kain dasar", "v": spec.get("base_fabric_name", "") or "—"}]})
        if img:
            images.append(img)
        else:
            extra.append({"title": "Gambar pattern", "columns": [_col("v", "Keterangan")],
                          "items": [{"v": "PNG cetak desain belum tersedia — minta desainer mengunggah berkas PNG cetak."}]})
    from services.special_order_brief import teks_untuk_supplier   # G1-A — catatan pesanan hanya untuk orang dalam
    note = " · ".join(x for x in [teks_untuk_supplier(doc), (rounds[-1].get("note") if rounds else "") or ""] if x)
    return {
        "title": "SURAT PERINTAH KERJA SAMPEL R&D",
        "number": f"{doc.get('number', '')}/{idx:02d}",
        "date": fmt_date(part.get("invited_at") or doc.get("sent_at") or doc.get("created_at")),
        "status": SAMPLE_STATUS_LABEL.get(doc.get("status", ""), doc.get("status", "")),
        "party_to": {"title": "Kepada (Supplier)", "name": part.get("supplier_name") or (sup or {}).get("name", "—"),
                     "address": alamat_pemasok(sup), "phone": (sup or {}).get("phone", "")},
        "intro_text": (f"Mohon dikerjakan sampel {' + '.join(types)} untuk “{doc.get('title', '')}” sesuai rincian di bawah "
                       f"dan diserahkan paling lambat {fmt_date(due) or 'tanggal target'}."),
        "meta": meta, "extra_tables": extra, "swatches": swatches, "images": images,
        "notes": note,
        "signatures": [{"label": "Dibuat oleh (MD)", "name": doc.get("created_by", "")},
                       {"label": "Diterima (Supplier)", "name": ""}],
    }


def _col(key, label, align=""):
    return {"key": key, "label": label, "align": align}


# ═════════════════════════════════════════════════════════════════════════════
# FASE U — DUA SATUAN DI DOKUMEN CETAK (jumlah roll + ukuran)
# ═════════════════════════════════════════════════════════════════════════════
# Permintaan pemilik: *"catat roll dan yard/kg dan panel — jadi ada 2 satuan yang
# ditulis... dan ini seharusnya sudah ada di semuanya."*
#
# KEPUTUSAN PEMILIK 2026-08-20 — **DUA KOLOM TERPISAH** (`Roll` | `Jumlah`),
# BUKAN satu kolom gabungan "12 roll · 540 yard". Alasannya operasional: kolom
# yang berdiri sendiri bisa DIJUMLAH (di lembar kerja maupun dengan pensil di
# gudang) dan bisa dicocokkan langsung dengan hitungan fisik koli. Karena itu
# `core_utils.qty_dual()` tetap dipakai untuk KALIMAT satu baris (layar ringkas,
# baris total, notifikasi), sedangkan TABEL dokumen memakai dua kolom lewat
# helper di bawah. Keduanya membaca field yang sama (`qty_rolls` + `quantity`),
# jadi tetap satu sumber — yang berbeda hanya bentuk tampilannya.
#
# ATURAN "—" (sama dengan `<QtyDual/>` di layar; diuji POC U4)
# ----------------------------------------------------------
# `qty_rolls` yang BELUM PERNAH diisi (dokumen tahun lalu) TIDAK boleh dicetak
# sebagai "0". "0 roll" adalah PERNYATAAN bahwa tidak ada gulungan — pernyataan
# yang salah, dan salahnya tenang: manajer yang membuka dokumen lama akan
# menyimpulkan barangnya dikirim tanpa gulungan. Yang benar adalah "belum
# diketahui" → "—". Bedanya `None` vs `0` dijaga di lapisan data, bukan di sini.
def _rolls_cell(value) -> str:
    """Isi satu sel kolom **Roll** untuk PDF. `None`/"" → "—" (bukan "0")."""
    if value is None or value == "":
        return "—"
    try:
        return f"{int(float(value))}"
    except (TypeError, ValueError):
        return "—"


def _sum_rolls(values) -> str:
    """Total kolom Roll. Bila TAK SATU PUN baris menyebut roll → "—", bukan "0".

    Sengaja bukan `sum(... or 0)`: dokumen lama yang seluruh barisnya kosong akan
    menghasilkan total "0" yang terlihat seperti fakta, padahal artinya "tidak
    dicatat". Satu baris terisi sudah cukup untuk membuat totalnya bermakna.
    """
    nums = []
    for v in values:
        if v in (None, ""):
            continue
        try:
            nums.append(int(float(v)))
        except (TypeError, ValueError):
            continue
    return str(sum(nums)) if nums else "—"


# Label kolom dipakai berulang supaya judulnya TIDAK pernah berbeda antar dokumen
# (surat jalan bilang "Roll", faktur bilang "Gulungan" = dua nama untuk satu hal).
def _col_rolls(label: str = "Roll"):
    return _col("rolls", label, "num")


# ── Sales Order / Order Confirmation ─────────────────────────────────────────
async def _payment_instruction(doc) -> dict:
    """PM-T2 — blok "Instruksi Pembayaran" (satu per tagihan berkode yang belum lunas) + potret rekening tujuan untuk
    token naskah `{{rekening_bank}}`. Kunci `payment_instruction` tidak ikut hash isi e-sign (`canonical_content`)."""
    from services import payment_code_service as pcs
    return {"payment_instruction": await pcs.blocks_for_document(doc),
            "_receiving_account": (doc.get("receiving_account") or {}) if doc.get("receiving_account_id") else {}}


def _kiriman_pesanan(doc) -> dict:
    """PP-03 (PG-1386) — pesanan yang dikirim ke beberapa alamat: kota di kepala surat dan tabel tiap tujuan beserta barang dan tanggalnya.
    Satu tujuan: {} (alamatnya sudah di kotak penerima)."""
    from services.rencana_kirim import dipecah, semua_tujuan
    if not dipecah(doc):
        return {}
    semua = semua_tujuan(doc)
    kota = list(dict.fromkeys(k for r in doc.get("rencana_kirim") or [] if r.get("status") != "batal" for k in [
        "Ambil sendiri" if r.get("cara") == "ambil" else (r.get("alamat") or {}).get("city") or r.get("kota")] if k))
    return {"kota": f"{len(semua)} kiriman: {', '.join(kota)}", "tabel": tabel_kiriman(semua, barang=True)}


async def resolve_sales_order(doc, db):
    kiriman = _kiriman_pesanan(doc)
    items = []
    for i, it in enumerate(doc.get("items", []), 1):
        items.append({
            "no": i, "sku": it.get("sku", ""), "desc": it.get("product_name", ""),
            "rolls": _rolls_cell(it.get("qty_rolls")),
            "qty": f"{fmt_num(it.get('quantity', 0))} {it.get('unit', '')}",
            "price": fmt_rp(it.get("price")), "disc": f"{fmt_num(it.get('discount_percent', 0))}%",
            "total": fmt_rp(it.get("line_total", it.get("subtotal"))),
        })
    totals = _total_rows(doc)   # K-03 — DPP · [DPP nilai lain] · PPN · Total (termasuk PPN)
    return {
        "title": "Konfirmasi Pesanan Penjualan", "number": doc.get("number"),
        "date": fmt_date(doc.get("created_at")), "status": doc.get("status"),
        "party_to": await _pihak_pesanan("Kepada Yth", doc, db),
        "meta": [
            {"label": "Sales", "value": doc.get("sales_name", "-")},
            {"label": "Termin Bayar", "value": doc.get("payment_term_name", "-")},
            {"label": "Kota Kirim", "value": kiriman.get("kota") or doc.get("shipping_city", "-")},
            {"label": "Status Bayar", "value": doc.get("payment_status", "-")},
        ],
        "columns": [_col("no", "No", "num"), _col("sku", "SKU"), _col("desc", "Produk"),
                    _col_rolls(), _col("qty", "Jumlah", "num"), _col("price", "Harga", "num"),
                    _col("disc", "Disc", "num"), _col("total", "Subtotal", "num")],
        "items": items, "totals": totals,
        **({"extra_tables": [kiriman["tabel"]]} if kiriman else {}),
        "terbilang": terbilang(doc.get("grand_total", doc.get("total_amount"))),
        "notes": doc.get("notes"),
        "signatures": [{"label": "Dibuat", "role": "Sales", "name": doc.get("sales_name") or doc.get("created_by")},
                       {"label": "Disetujui", "role": "Manager", "name": doc.get("approved_by")},
                       {"label": "Diterima", "role": "Customer", "name": ""}],
        "_amount": doc.get("grand_total", doc.get("total_amount")),
        # Trial 22 Okt (E10) — harga khusus masih menunggu/ditolak → cetakan bukan harga final.
        "watermark": ("HARGA BELUM FINAL" if any(
            p.get("type") == "special_price" and p.get("status") in ("pending", "rejected")
            for p in doc.get("pending_approvals") or []) else None),
        **(await _payment_instruction(doc)),   # PM-T2
    }


def _catatan_dan_arahan(doc) -> str:
    """Catatan dokumennya + arahan pembuat dari pesanan khusus (G6-A). Catatan internal pesanan tidak pernah ikut."""
    from services.special_order_brief import arahan_untuk_pemasok
    return "\n".join(x for x in (doc.get("notes"), arahan_untuk_pemasok(doc)) if x)


# ── Purchase Order (ke supplier) ─────────────────────────────────────────────
async def resolve_purchase_order(doc, db):
    sup = await db.suppliers.find_one({"id": doc.get("supplier_id")}, {"_id": 0}) or {}
    items = []
    for i, it in enumerate(doc.get("items", []), 1):
        items.append({
            "no": i, "sku": it.get("sku", ""), "desc": it.get("product_name", ""),
            "rolls": _rolls_cell(it.get("qty_rolls")),
            "qty": f"{fmt_num(it.get('quantity', 0))} {it.get('unit', '')}",
            "price": fmt_rp(it.get("price")), "total": fmt_rp(it.get("line_total", it.get("subtotal"))),
        })
    totals = _total_rows(doc)   # K-03 — DPP · [DPP nilai lain] · PPN · Total (termasuk PPN)
    return {
        "title": "Pesanan Pembelian", "number": doc.get("po_number"),
        "date": fmt_date(doc.get("created_at")), "status": doc.get("status"),
        "party_to": _pihak_pemasok("Kepada Supplier", sup, doc.get("supplier_name"), doc.get("supplier_contact") or ""),
        "meta": [
            {"label": "Tgl Kirim Diharap", "value": fmt_date(doc.get("expected_delivery_date"))},
            {"label": "NPWP Supplier", "value": _npwp(doc.get("supplier_npwp"), sup.get("npwp"))},
            {"label": "Status Bayar", "value": doc.get("payment_status", "-")},
            {"label": "Dibuat oleh", "value": doc.get("created_by", "-")},
        ],
        "columns": [_col("no", "No", "num"), _col("sku", "SKU"), _col("desc", "Produk"),
                    _col_rolls("Roll Dipesan"), _col("qty", "Jumlah", "num"),
                    _col("price", "Harga", "num"), _col("total", "Subtotal", "num")],
        "items": items, "totals": totals,
        "terbilang": terbilang(doc.get("grand_total", doc.get("total_amount"))),
        "notes": _catatan_dan_arahan(doc),
        "signatures": [{"label": "Dibuat", "role": "Purchasing", "name": doc.get("created_by")},
                       {"label": "Disetujui", "role": "Manager", "name": ""},
                       {"label": "Supplier", "role": "", "name": ""}],
        "_amount": doc.get("grand_total", doc.get("total_amount")),
    }


# ── Quotation / Penawaran (dari sales_orders draft/quotation atau rfqs) ───────
async def resolve_quotation(doc, db):
    ctx = await resolve_sales_order(doc, db)
    ctx["title"] = "Penawaran Harga"
    ctx["signatures"] = [{"label": "Hormat Kami", "role": "Sales", "name": doc.get("sales_name") or doc.get("created_by")},
                         {"label": "Menyetujui", "role": "Customer", "name": ""}]
    return ctx


# ── Vendor Bill / Tagihan Supplier ───────────────────────────────────────────
def _npwp(*vals) -> str:
    """NPWP pertama yang terisi; kosong → "-" (dulu `sup.get("npwp", "-")` mencetak sel kosong bila field ada tapi "")."""
    return next((str(v).strip() for v in vals if str(v or "").strip()), "-")


async def resolve_vendor_bill(doc, db):
    """Pelatihan 18 Nov (audit dokumen cetak) — dulu satu baris ringkas "Tagihan atas pembelian po_…": DPP Rp 0 (field
    `net_amount` tidak ada di tagihan), Ref PO = id internal, tanpa rincian barang, jatuh tempo, maupun sisa hutang.
    Kini baris barang dari tagihan, total K-03 (`_total_rows`: DPP · DPP nilai lain · PPN · Total), nomor PO, jatuh
    tempo, terbayar & sisa. Tagihan lama tanpa `items` tetap satu baris ringkas."""
    sup = (await db.suppliers.find_one({"id": doc.get("supplier_id")}, {"_id": 0}) or {}) if db is not None else {}
    po_no = doc.get("po_number") or doc.get("makloon_order_number") or ""
    items = []
    beberapa = len(doc.get("po_ids") or []) > 1   # PP-12 — satu faktur beberapa PO: PO tiap baris ikut dicetak
    for i, it in enumerate(doc.get("items") or [], 1):
        # PP-12 — jumlah menurut faktur (satuan fakturnya); `billed_qty` = jumlah yang sama dalam satuan PO
        qty = it.get("quantity") if it.get("po_unit") else it.get("billed_qty", it.get("quantity", 0))
        items.append({"no": i, "sku": it.get("sku", ""), "desc": it.get("product_name") or it.get("description", ""), "po": it.get("po_number", ""),
                      "qty": f"{fmt_num(qty)} {it.get('unit', '')}".strip(), "price": fmt_rp(it.get("price")),
                      "disc": f"{fmt_num(it.get('discount_percent', 0))}%",
                      "total": fmt_rp(it.get("line_total", it.get("subtotal")))})
    if items:
        columns = [_col("no", "No", "num"), *([_col("po", "PO")] if beberapa else []), _col("sku", "SKU"), _col("desc", "Barang / Jasa"),
                   _col("qty", "Jumlah", "num"), _col("price", "Harga", "num"), _col("disc", "Disc", "num"),
                   _col("total", "Subtotal", "num")]
    else:
        base = _num(doc.get("grand_total")) - _num(doc.get("ppn_amount"))
        items = [{"no": 1, "desc": f"Tagihan atas {doc.get('bill_type') or 'pembelian'} {po_no}".strip(),
                  "ref": doc.get("supplier_invoice_no") or "-", "net": fmt_rp(base),
                  "ppn": fmt_rp(doc.get("ppn_amount")), "total": fmt_rp(doc.get("grand_total"))}]
        columns = [_col("no", "No", "num"), _col("desc", "Uraian"), _col("ref", "Ref"),
                   _col("net", "DPP", "num"), _col("ppn", "PPN", "num"), _col("total", "Total", "num")]
    # Terbayar/sisa/status dari `bill_financials` (sumber yang sama dengan layar Hutang). Field tersimpan
    # `outstanding`/`payment_status` tidak dipakai: pelunasan lewat kontrabon hanya menaikkan `amount_paid`.
    from services.vendor_bill_service import bill_financials
    fin = bill_financials(doc)
    grand, paid, sisa = fin["grand_total"], fin["amount_paid"], fin["outstanding"]
    totals = _total_rows(doc, grand=grand)   # K-03 — sama dengan PO/SO/Faktur
    totals += [{"label": "Sudah dibayar", "value": fmt_rp(paid)}, {"label": "Sisa hutang", "value": fmt_rp(sisa)}]
    return {
        "title": "Tagihan Supplier", "number": doc.get("bill_number"),
        "date": fmt_date(doc.get("bill_date") or doc.get("created_at")), "status": doc.get("status"),
        "party_to": _pihak_pemasok("Supplier", sup, doc.get("supplier_name")),
        "meta": [
            {"label": "No. Faktur Supplier", "value": doc.get("supplier_invoice_no") or "-"},
            {"label": "Ref PO", "value": po_no or "-"},
            {"label": "Jatuh Tempo", "value": fmt_date(doc.get("due_date")) or "-"},
            {"label": "NPWP Supplier", "value": _npwp(doc.get("supplier_npwp"), sup.get("npwp"))},
            {"label": "Status Bayar", "value": fin["payment_status"]},
        ],
        "columns": columns,
        "items": items,
        "totals": totals,
        "terbilang": terbilang(grand),
        "notes": doc.get("notes"),
        "signatures": [{"label": "Diperiksa", "role": "Accounting", "name": ""},
                       {"label": "Disetujui", "role": "Manager", "name": doc.get("approved_by") or ""}],
        "_amount": grand,
    }


# ── FASE G-7 — Tanda Terima Kontrabon (bukti tukar faktur untuk supplier) ────
async def resolve_contra_bon(doc, db):
    """Tanda terima yang DITANDATANGANI supplier: seluruh faktur & PO yang ditukar,
    potongan yang disepakati, dan nilai bersih yang akan dibayar."""
    sup = await db.suppliers.find_one({"id": doc.get("supplier_id")}, {"_id": 0}) or {}
    items = []
    for i, b in enumerate(doc.get("bills") or [], 1):
        items.append({
            "no": i,
            "inv": b.get("supplier_invoice_no") or b.get("bill_number", "-"),
            "bill": b.get("bill_number", "-"),
            "po": b.get("po_number", "-"),
            "date": fmt_date(b.get("bill_date")),
            "amount": fmt_rp(b.get("applied_amount")),
        })
    n = len(items)
    for j, d in enumerate(doc.get("deductions") or [], 1):
        items.append({
            "no": n + j, "inv": f"POTONGAN — {d.get('label', '')}",
            "bill": d.get("ref_number", "-"), "po": "-", "date": "",
            "amount": "(" + fmt_rp(d.get("amount")) + ")",
        })
    totals = doc.get("totals") or {}
    return {
        "title": "Tanda Terima Kontrabon", "number": doc.get("number"),
        "date": fmt_date(doc.get("cycle_date") or doc.get("created_at")),
        "status": doc.get("status"),
        "party_to": _pihak_pemasok("Supplier", sup, doc.get("supplier_name")),
        "meta": [
            {"label": "Tanggal Tukar Faktur", "value": fmt_date(doc.get("cycle_date"))},
            {"label": "Jatuh Tempo Bayar", "value": fmt_date(doc.get("due_date"))},
            {"label": "Jumlah Faktur", "value": str(len(doc.get("bills") or []))},
            {"label": "Termin", "value": doc.get("payment_term_code", "-")},
            {"label": "NPWP", "value": _npwp(doc.get("supplier_npwp"), sup.get("npwp"))},
            {"label": "Penyerah dari Supplier", "value": doc.get("supplier_pic") or "-"},
        ],
        "columns": [_col("no", "No", "num"), _col("inv", "No. Faktur Supplier"),
                    _col("bill", "No. Tagihan"), _col("po", "No. PO"),
                    _col("date", "Tanggal"), _col("amount", "Nilai", "num")],
        "items": items,
        "totals": [
            {"label": "Total Faktur", "value": fmt_rp(totals.get("bills_total"))},
            {"label": "Total Potongan", "value": fmt_rp(totals.get("deductions_total"))},
            {"label": "Nilai Bersih Dibayar", "value": fmt_rp(totals.get("net_payable")),
             "strong": True},
        ],
        "terbilang": terbilang(totals.get("net_payable")),
        "signatures": [{"label": "Diterima oleh", "role": "Accounting", "name": ""},
                       {"label": "Diserahkan oleh", "role": "Supplier",
                        "name": doc.get("supplier_pic", "")}],
        "_amount": totals.get("net_payable"),
    }


# ── Kwitansi / AR Receipt (Official Receipt) ──────────────────────────────────
async def resolve_ar_receipt(doc, db):
    allocs = doc.get("allocations", []) or []
    items = [{"no": i, "inv": a.get("invoice_number", a.get("order_number", a.get("target_id", "-"))),
              "amount": fmt_rp(a.get("amount", a.get("applied", 0)))} for i, a in enumerate(allocs, 1)]
    if doc.get("payment_method_code"):
        # PM-T3 — kwitansi ber-rekening: cara bayar (nama dari daftar induk), rekening penerima (potret saat kwitansi
        # dibuat), nomor referensi. Kwitansi lama (tanpa field ini) dicetak seperti dulu, supaya isi yang sudah
        # ditandatangani elektronik tidak berubah.
        from services import payment_method_service as _pms
        from services.ar_receipt_service import teks_potret
        cara = [{"label": "Cara bayar", "value": await _pms.nama(doc.get("entity_id") or "", doc["payment_method_code"])}]
        if doc.get("account_id"):
            cara.append({"label": "Rekening", "value": teks_potret(doc.get("account_snapshot")) or "-"})
        cara.append({"label": "No. referensi", "value": doc.get("reference_no") or "-"})
        if doc.get("giro_due_date"):
            cara.append({"label": "Jatuh tempo giro", "value": fmt_date(doc["giro_due_date"])})
    else:
        cara = [{"label": "Metode", "value": doc.get("method", "-")}]
    return {
        "title": "Kwitansi", "number": doc.get("number"),
        "date": fmt_date(doc.get("receipt_date") or doc.get("created_at")), "status": doc.get("status"),
        "party_to": {"title": "Telah diterima dari", "name": doc.get("customer_name")},
        "meta": [
            *cara,
            {"label": "Jumlah Diterima", "value": fmt_rp(doc.get("amount"))},
            {"label": "Dialokasikan", "value": fmt_rp(doc.get("applied_total"))},
            {"label": "Sisa/Deposit", "value": fmt_rp(doc.get("unapplied_amount"))},
        ],
        "columns": [_col("no", "No", "num"), _col("inv", "Untuk Pembayaran"), _col("amount", "Jumlah", "num")] if items else [],
        "items": items,
        "totals": [{"label": "Total Diterima", "value": fmt_rp(doc.get("amount")), "strong": True}],
        "terbilang": terbilang(doc.get("amount")),
        "notes": doc.get("notes"),
        "signatures": [{"label": "Penyetor", "role": doc.get("customer_name", ""), "name": ""},
                       {"label": "Penerima", "role": "Keuangan", "name": doc.get("created_by_name")}],
        "_amount": doc.get("amount"),
    }


# ── Nota Retur Penjualan ─────────────────────────────────────────────────────
async def resolve_sales_return(doc, db):
    items = [{"no": i, "desc": it.get("product_name", ""),
              "rolls": _rolls_cell(it.get("qty_rolls")),
              "qty": f"{fmt_num(it.get('quantity_returned', 0))} {it.get('unit', '')}",
              "reason": it.get("reason") or "-", "cond": _KONDISI_CETAK.get(it.get("condition"), it.get("condition") or "-")}
             for i, it in enumerate(doc.get("items", []), 1)]
    return {
        "title": "Nota Retur Penjualan", "number": doc.get("number"),
        "date": fmt_date(doc.get("created_at")), "status": doc.get("status"),
        "party_to": {"title": "Pelanggan", "name": doc.get("customer_name")},
        "meta": [{"label": "Ref Pesanan", "value": doc.get("order_number", "-")},
                 {"label": "Tipe Retur", "value": doc.get("return_type", "-")},
                 {"label": "Stok Disesuaikan", "value": "Ya" if doc.get("stock_adjusted") else "Belum"},
                 {"label": "Dibuat oleh", "value": doc.get("created_by", "-")}],
        "columns": [_col("no", "No", "num"), _col("desc", "Produk"),
                    _col_rolls("Roll Retur"), _col("qty", "Jumlah Retur", "num"),
                    _col("reason", "Alasan"), _col("cond", "Kondisi", "ctr")],
        "items": items, "notes": doc.get("notes"),
        "signatures": [{"label": "Dibuat", "role": "Sales", "name": doc.get("created_by")},
                       {"label": "Disetujui", "role": "Manager", "name": doc.get("approved_by")},
                       {"label": "Gudang", "role": "", "name": ""}],
        "_amount": 0,
    }


# ── Nota Retur Pembelian ─────────────────────────────────────────────────────
async def resolve_purchase_return(doc, db):
    items = [{"no": i, "desc": it.get("product_name", it.get("sku", "")),
              "rolls": _rolls_cell(it.get("qty_rolls")),
              "qty": f"{fmt_num(it.get('quantity', it.get('quantity_returned', 0)))} {it.get('unit', '')}",
              "reason": _ALASAN_RETUR_BELI.get(it.get("reason"), it.get("reason") or "-")}
             for i, it in enumerate(doc.get("items", []), 1)]
    sup = await db.suppliers.find_one({"id": doc.get("supplier_id")}, {
        "_id": 0, "name": 1, "address": 1, "city": 1, "phone": 1}) if doc.get("supplier_id") else None
    # Sudah dikirim ke pemasok → cara kirim, kurir, nomor resi, dan tanggal berangkat ikut tercetak.
    kirim = []
    if doc.get("shipped_at"):
        from services.purchase_return_service import CARA_KIRIM
        kirim = [{"label": "Cara Kirim", "value": CARA_KIRIM.get(doc.get("ship_method")) or "-"},
                 {"label": "Kurir / Pengantar", "value": doc.get("carrier") or "-"},
                 {"label": "No. Resi", "value": doc.get("tracking_no") or "-"},
                 {"label": "Tanggal Kirim", "value": fmt_date(doc.get("ship_date") or doc.get("shipped_at"))}]
        if doc.get("ship_notes"):
            kirim.append({"label": "Catatan Kirim", "value": doc["ship_notes"]})
    return {
        "title": "Nota Retur Pembelian", "number": doc.get("number", doc.get("return_number")),
        "date": fmt_date(doc.get("created_at")), "status": doc.get("status"),
        "party_to": _pihak_pemasok("Supplier", sup or {}, doc.get("supplier_name")),
        "meta": [{"label": "Ref PO", "value": doc.get("po_number") or "-"},
                 {"label": "Alasan Retur", "value": _ALASAN_RETUR_BELI.get(doc.get("reason"), doc.get("reason") or "-")},
                 *kirim,
                 {"label": "Dibuat oleh", "value": doc.get("created_by") or "-"}],
        "columns": [_col("no", "No", "num"), _col("desc", "Produk"),
                    _col_rolls("Roll Retur"), _col("qty", "Jumlah Retur", "num"),
                    _col("reason", "Alasan")],
        "items": items, "notes": doc.get("notes"),
        "signatures": [{"label": "Dibuat", "role": "Purchasing", "name": doc.get("created_by")},
                       {"label": "Disetujui", "role": "Manager", "name": doc.get("approved_by") or ""}],
        "_amount": 0,
    }


# ── SPK Makloon / Work Order ─────────────────────────────────────────────────
def _mko_partial_tables(steps):
    """Riwayat kiriman bertahap per langkah (ditahan / digabung / dibatalkan)."""
    rows = []
    for s in steps:
        unit = s.get("output_unit") or ""
        for r in s.get("partial_receipts") or []:
            st = f"Digabung ke {r.get('absorbed_by') or 'penerimaan akhir'}" if r.get("posted") else "Ditahan"
            if r.get("mode") == "per_kiriman":   # G6-B (O9-4) — kiriman langsung jadi stok & tagihan jasa
                st = f"Sudah jadi stok (kiriman ke-{r.get('n') or '-'})"
            rows.append((s, r, unit, st))
        for r in s.get("cancelled_partials") or []:
            rows.append((s, r, unit, f"Dibatalkan — {r.get('cancel_reason', '')} ({r.get('cancelled_by', '')})"))
    if not rows:
        return []
    items = [{"step": f"#{s.get('seq')}", "grn": r.get("grn_number") or r.get("grn_id", ""),
              "dn": r.get("dn_number") or "-", "qty": f"{fmt_num(float(r.get('out_qty') or 0))} {unit}",
              "rolls": str(len(r.get("rolls") or [])), "by": f"{r.get('by', '')} · {fmt_date(r.get('at'))}",
              "status": st} for s, r, unit, st in rows]
    notes = [f"Langkah #{s.get('seq')}: penerimaan akhir {a.get('final_ref')} menyerap {a.get('count')} kiriman sebagian "
             f"— {fmt_num(a.get('partial_qty'))} + {fmt_num(a.get('final_qty'))} = {fmt_num(a.get('total_qty'))} {s.get('output_unit') or ''}."
             for s in steps for a in [s.get("partial_absorption")] if a]
    return [{"title": "Riwayat Kiriman Bertahap", "note": " ".join(notes),
             "columns": [_col("step", "Langkah"), _col("grn", "Kedatangan"), _col("dn", "SJ"),
                         _col("qty", "Qty", "num"), _col("rolls", "Roll", "num"),
                         _col("by", "Diterima"), _col("status", "Status")],
             "items": items}]


MKO_MODE_LABEL = {"process_only": "Proses saja (bahan dari stok)", "buy_process": "Beli bahan + proses"}


def _process_label(step) -> str:
    """G5-13 — nama proses langkah SPK. Langkah baru hanya menyimpan `process_type` ("printing") sehingga kolom
    PROSES dulu tercetak "-"; labelnya diambil dari registri domain (sumber yang sama dengan layar)."""
    name = step.get("process_name") or step.get("name") or step.get("process") or step.get("stage_label")
    if name:
        return str(name)
    pt = str(step.get("process_type") or "").strip()
    if not pt:
        return "-"
    try:
        import domain_registry as dr
        return next((v.get("label") for v in dr.enum_items("process_type") if v.get("value") == pt), None) \
            or pt.replace("_", " ").capitalize()
    except Exception:  # noqa: BLE001 — registri gagal dimuat ≠ surat gagal terbit
        return pt.replace("_", " ").capitalize()


async def resolve_makloon_spk(doc, db):
    steps = doc.get("steps", []) or []
    items = [{"no": i, "proc": _process_label(s),
              "wh": s.get("makloon_name") or s.get("subcon_name") or s.get("vendor_name") or "-",
              "rolls": _rolls_cell(s.get("qty_rolls")),
              "rolls_out": _rolls_cell(s.get("qty_rolls_out")),
              "qty": f"{fmt_num(s.get('input_qty', s.get('qty', 0)))} {s.get('input_unit') or ''}".strip(),
              "tariff": fmt_rp(s.get("tariff", s.get("cost", 0)))}
             for i, s in enumerate(steps, 1)]
    mode = doc.get("mode") or ""
    return {
        "title": "SPK Makloon / Work Order", "number": doc.get("mko_number"),
        "date": fmt_date(doc.get("created_at")), "status": doc.get("status"),
        "meta": [{"label": "Material", "value": f"{doc.get('material_name', '-')} ({fmt_num(doc.get('material_qty', 0))} {doc.get('material_unit', '')})"},
                 {"label": "Output", "value": doc.get("final_output_name", "-")},
                 # G5-13 — dulu "Mode process_only" (kode mentah) tercetak di surat untuk mitra.
                 {"label": "Jenis order", "value": MKO_MODE_LABEL.get(mode) or (mode.replace("_", " ").capitalize() or "-")},
                 {"label": "Dibuat oleh", "value": doc.get("created_by") or doc.get("created_by_name") or "-"}],
        "columns": [_col("no", "No", "num"), _col("proc", "Proses"), _col("wh", "Pelaksana"),
                    _col_rolls("Roll Masuk"), _col("qty", "Jumlah Masuk", "num"),
                    _col("rolls_out", "Roll Keluar", "num"), _col("tariff", "Tarif", "num")],
        "items": items, "notes": _catatan_dan_arahan(doc),
        "extra_tables": _mko_partial_tables(steps),
        "signatures": [{"label": "Dibuat", "role": "PPIC", "name": doc.get("created_by")},
                       {"label": "Disetujui", "role": "Manager", "name": ""},
                       {"label": "Pelaksana", "role": "Makloon", "name": ""}],
        "_amount": (doc.get("costing") or {}).get("total_cost", 0),
    }


# ── Special Order ────────────────────────────────────────────────────────────
_LABEL_PERMINTAAN = {"printing": "Printing", "labdip": "Labdip", "handfeel": "Handfeel", "proofing": "Proofing"}


def _spesifikasi_khusus(ci: dict) -> str:
    """Spesifikasi pesanan khusus lama (`custom_item.specifications`: {"lebar": "1.5m"}) → "Lebar: 1.5m · …"."""
    sp = ci.get("specifications") or ci.get("spec") or ci.get("specification") or ""
    if isinstance(sp, dict):
        return " · ".join(f"{str(k).replace('_', ' ').capitalize()}: {v}" for k, v in sp.items() if v not in (None, ""))
    return str(sp)


async def resolve_special_order(doc, db):
    """G1-G — semua barang pesanan dicetak (`items[]`); dulu hanya barang pertama dari ringkasan `custom_item`, dan
    kolom spesifikasi selalu "-" karena dibaca dari kolom yang tidak pernah ditulis."""
    from services import special_order_nilai as sn
    from services import special_order_status as sos
    ci, kiriman = doc.get("custom_item") or {}, sos.keterangan_kiriman(doc)
    # G1-H — jumlah & nilai yang BERLAKU, sama dengan pesanan penjualan dan tagihannya. Barang batal tetap tercetak, nilainya nol.
    so = await sn.so_dari(doc)
    nilai = sn.hitung(doc, so)
    asal = doc.get("items") or [{"notes": ci.get("notes")}]
    items = []
    for i, b in enumerate(nilai["baris"], 1):
        it = asal[i - 1] if i <= len(asal) else {}
        jenis = ", ".join(_LABEL_PERMINTAAN.get(t, t) for t in it.get("request_types") or [])
        spec = " · ".join(x for x in (it.get("source_label"), jenis, it.get("notes"),
                                      _spesifikasi_khusus(ci) if i == 1 else "", b["keterangan"]) if x)
        items.append({"no": b["line_no"], "desc": (b["description"] or "Barang khusus") + (" (Batal)" if b["status"] == "batal" else ""),
                      "spec": spec or "-", "qty": f"{fmt_num(b['quantity'])} {b['unit']}".strip(), "total": fmt_rp(b["line_total"])})
    totals = _total_rows(so) if nilai["dari_so"] else [{"label": "Total", "value": fmt_rp(nilai["grand_total"]), "strong": True}]
    if abs(nilai["adjustment_amount"]) >= 1:
        totals.insert(0, {"label": "Diskon pesanan" if nilai["dari_so"] else "Penyesuaian harga", "value": fmt_rp(nilai["adjustment_amount"])})
    return {
        "title": "Pesanan Khusus", "number": doc.get("number"),
        "date": fmt_date(doc.get("created_at")), "status": sos.label(doc),
        "party_to": _pihak("Pelanggan", doc, doc.get("customer_name")),
        "meta": [{"label": "Judul", "value": doc.get("title") or ci.get("description") or "-"},
                 {"label": "Email", "value": doc.get("customer_email") or "-"},
                 {"label": "Estimasi Kirim", "value": fmt_date(doc.get("expected_delivery")) or "-"},
                 *([{"label": "Pengiriman", "value": kiriman}] if kiriman else []),
                 *([{"label": "Nilai pesanan", "value": f"Semula {fmt_rp(nilai['grand_total_before'])}, kini {fmt_rp(nilai['grand_total'])}"}]
                   if nilai["grand_total_before"] else []),
                 {"label": "Dibuat oleh", "value": doc.get("created_by") or "-"}],
        "columns": [_col("no", "No", "num"), _col("desc", "Barang"), _col("spec", "Spesifikasi"),
                    _col("qty", "Jumlah", "num"), _col("total", "Nilai", "num")],
        "items": items,
        "totals": totals,
        # G6-A — dokumen ini ditandatangani pelanggan: catatan internal tidak dicetak.
        "terbilang": terbilang(nilai["grand_total"]), "notes": doc.get("arahan") or "",
        "signatures": [{"label": "Dibuat", "role": "Sales", "name": doc.get("created_by")},
                       {"label": "Disetujui", "role": "Manager", "name": ""},
                       {"label": "Pelanggan", "role": "", "name": ""}],
        "_amount": nilai["grand_total"],
    }


async def _special_order_rows(rows, db):
    from services import special_order_nilai as sn
    return await sn.sebagai_dokumen(rows, db)


# ── Surat Jalan Transfer antar-gudang / inter-company ────────────────────────
async def resolve_transfer(doc, db):
    items = [{"no": i, "sku": it.get("sku", ""), "desc": it.get("product_name", ""),
              "rolls": _rolls_cell(it.get("qty_rolls")),
              "qty": f"{fmt_num(it.get('quantity', it.get('qty', 0)))} {it.get('unit', '')}"}
             for i, it in enumerate(doc.get("items", []), 1)]
    # MP-T5a (K-75) — surat jalan memuat daftar roll (packing list) bila transfer menyimpan rollnya.
    roll_rows = []
    for it in doc.get("items", []):
        for r in it.get("rolls") or []:
            roll_rows.append({"no": len(roll_rows) + 1, "sku": it.get("sku", ""), "desc": it.get("product_name", ""),
                              "roll": r.get("roll_no") or r.get("roll_id") or "-", "lot": r.get("lot") or "-",
                              "qty": f"{fmt_num(r.get('length', 0))} {it.get('unit', '')}".strip()})
    is_ic = doc.get("transfer_kind") == "inter_entity"
    from_name = doc.get("from_warehouse_name") or doc.get("source_warehouse_name")
    to_name = doc.get("to_warehouse_name") or doc.get("dest_warehouse_name")
    if not from_name:
        wid = doc.get("source_warehouse_id") or doc.get("from_warehouse_id")
        if wid:
            w = await db.warehouses.find_one({"id": wid}, {"_id": 0, "name": 1})
            from_name = (w or {}).get("name")
    if not to_name:
        wid = doc.get("dest_warehouse_id") or doc.get("to_warehouse_id")
        if wid:
            w = await db.warehouses.find_one({"id": wid}, {"_id": 0, "name": 1})
            to_name = (w or {}).get("name")
    from_name = from_name or doc.get("from_warehouse_id") or "-"
    to_name = to_name or doc.get("to_warehouse_id") or "-"
    # UAT 24 Okt (audit UI tahap 2, G5-12) — transfer antar-PT dulu mencetak NAMA GUDANG di baris "PT Asal/PT
    # Tujuan" (keduanya "Jakarta · Gudang Sukacita" untuk Sukacita → Kanda Fabric) dan "Dibuat oleh -" karena
    # pengajunya tersimpan di `requested_by`. Kini PT dari entitas sumber/tujuan, gudang di baris sendiri.
    creator = doc.get("created_by") or doc.get("requested_by") or doc.get("created_by_name") or "-"
    if is_ic:
        async def _pt(eid):
            if not eid:
                return "-"
            e = await db.business_entities.find_one({"id": eid}, {"_id": 0, "legal_name": 1, "short_name": 1})
            return (e or {}).get("legal_name") or (e or {}).get("short_name") or "-"
        meta = [{"label": "PT Asal", "value": await _pt(doc.get("source_entity_id"))},
                {"label": "Gudang Asal", "value": from_name},
                {"label": "PT Tujuan", "value": await _pt(doc.get("dest_entity_id"))},
                {"label": "Gudang Tujuan", "value": to_name},
                {"label": "Dibuat oleh", "value": creator}]
    else:
        meta = [{"label": "Dari Gudang", "value": from_name},
                {"label": "Ke Gudang", "value": to_name},
                {"label": "Dibuat oleh", "value": creator}]
    return {
        "title": "Surat Jalan Transfer Antar-PT" if is_ic else "Surat Jalan Transfer",
        "number": doc.get("number") or doc.get("transfer_number") or doc.get("code"),
        "date": fmt_date(doc.get("created_at")), "status": doc.get("status"),
        "meta": meta,
        "columns": ([_col("no", "No", "num"), _col("sku", "SKU"), _col("desc", "Produk"), _col("roll", "Roll", "ctr"),
                     _col("lot", "Lot"), _col("qty", "Jumlah", "num")] if roll_rows else
                    [_col("no", "No", "num"), _col("sku", "SKU"), _col("desc", "Produk"),
                     _col_rolls(), _col("qty", "Jumlah", "num")]),
        "items": roll_rows or items,
        "totals": [{"label": "Total Roll",
                    "value": str(len(roll_rows)) if roll_rows else
                    _sum_rolls([it.get("qty_rolls") for it in doc.get("items", [])])},
                   {"label": "Total Kuantitas",
                    "value": _sum_by_unit([(it.get("quantity", it.get("qty", 0)), it.get("unit", ""))
                                           for it in doc.get("items", [])]), "strong": True}],
        "notes": doc.get("notes"),
        "signatures": [{"label": "Pengirim", "role": "Gudang Asal", "name": ""},
                       {"label": "Pengangkut", "role": "Driver", "name": ""},
                       {"label": "Penerima", "role": "Gudang Tujuan", "name": ""}],
        "_amount": 0,
    }


# ── Laporan Stock Opname / Cycle Count ───────────────────────────────────────
#: Roll yang dirinci di kertas opname. Gudang berisi ribuan roll: yang perlu dilihat (selisih, hilang, temuan, …) didahulukan,
#: sisanya hanya dijumlahkan dan disebut di catatannya; membuat kertas ribuan baris menahan server beberapa menit.
_OPNAME_MAKS_BARIS = 1000


async def _opname_per_roll(doc, db) -> dict:
    """G3-A — isi kertas opname per roll: satu baris per roll (urut PT, produk, roll) dan ringkasan per PT, dari sumber yang sama
    dengan layarnya (`opname_per_pt.baris_hasil`)."""
    from services import opname_per_pt as opt
    from services import stock_count_roll_service as rcs
    from services.work_labels import entity_names
    rec = await rcs.reconcile(doc)
    putus, hasil = doc.get("status") in opt.DIPUTUS, await opt.rincian_hasil(doc, rec)
    baris = opt.baris_hasil(doc, rec)
    pt = await entity_names([b["pt"] for b in baris] + [r["entity_id"] for r in hasil["per_pt"]])
    prod = {p["id"]: p async for p in db.products.find({"id": {"$in": list({b["product_id"] for b in baris if b["product_id"]})}},
                                                       {"_id": 0, "id": 1, "sku": 1, "name": 1, "base_unit": 1})}

    def _nama(b):
        p = prod.get(b["product_id"]) or {}
        return p.get("name") or p.get("sku") or "-"

    def _beda(n):
        return ("+" if n > 0 else "") + fmt_num(n)

    def _angka(v, b):
        return "-" if v is None else f"{fmt_num(v)} {b['unit'] or (prod.get(b['product_id']) or {}).get('base_unit') or ''}".strip()

    tidak_dirinci = baris[:0]
    if len(baris) > _OPNAME_MAKS_BARIS:
        baris.sort(key=lambda b: {"cocok": 1, "belum_ketemu": 2}.get(b["keadaan"], 0))
        baris, tidak_dirinci = baris[:_OPNAME_MAKS_BARIS], baris[_OPNAME_MAKS_BARIS:]
    baris.sort(key=lambda b: (not b["pt"], pt.get(b["pt"], ""), _nama(b), b["kode"]))
    items = [{"no": i, "pt": pt.get(b["pt"]) or "-", "desc": _nama(b), "roll": b["kode"] or "-", "sys": _angka(b["sistem"], b),
              "count": _angka(b["hitung"], b), "diff": "-" if b["hitung"] is None or b["keadaan"] in ("kode", "bukan_roll", "tertahan") else _beda(b["beda"]), "ket": opt.keterangan(b, putus)}
             for i, b in enumerate(baris, 1)]
    jumlah = [("dihitung", "Dihitung"), ("belum_ketemu", "Belum ketemu"), ("cocok", "Cocok"), ("salah_tempat", "Rak lain"), ("selisih", "Selisih"),
              ("lebih", "Lebih"), ("kurang", "Kurang"), ("hilang", "Hilang"), ("temuan", "Roll temuan"), ("tertahan", "Belum diterapkan")]
    selalu = {"dihitung", "cocok", "selisih", "lebih", "kurang"}   # kolom lain hanya bila ada isinya, sama dengan layarnya
    jumlah = [(k, label) for k, label in jumlah if k in selalu or any(r[k] for r in hasil["per_pt"])]
    return {
        "columns": [_col("no", "No", "num"), _col("pt", "PT"), _col("desc", "Produk"), _col("roll", "Roll"), _col("sys", "Sistem", "num"),
                    _col("count", "Hitung", "num"), _col("diff", "Selisih", "num"), _col("ket", "Keterangan")],
        "items": items,
        "keterangan": " ".join(x for x in (hasil["tindak_lanjut"]["kalimat"], f"{fmt_num(len(tidak_dirinci))} roll lain tidak dirinci di kertas ini, "
                                           "jumlahnya tetap ada di Hasil per PT dan daftarnya di layar opname." if tidak_dirinci else "") if x),
        "berubah": len(rec.get("moved_after_cutoff") or []),
        "extra_tables": [{"title": "Hasil per PT", "note": "", "items": [
            {"pt": pt.get(r["entity_id"]) or "-", **{k: fmt_num(r[k]) for k, _ in jumlah}} for r in hasil["per_pt"]],
            "columns": [_col("pt", "PT"), *[_col(k, label, "num") for k, label in jumlah]]},
            *([{"title": "Ditutup sebagai bukan roll", "note": "", "items": [
                {**x, "diukur": "-" if x["diukur"] is None else fmt_num(x["diukur"])} for x in hasil["tindak_lanjut"]["ditutup"]],
                "columns": [_col("kode", "Kode"), _col("diukur", "Diukur", "num"), _col("alasan", "Alasan"), _col("oleh", "Ditutup oleh")]}]
              if hasil["tindak_lanjut"]["ditutup"] else [])],
    }


async def resolve_cycle_count(doc, db):
    import doc_status_registry as kamus
    per_roll = await _opname_per_roll(doc, db) if doc.get("roll_count") else {}
    lines = doc.get("lines", doc.get("items", [])) or []

    def _sys(ln):
        return ln.get("system_qty", ln.get("expected_qty", 0)) or 0

    def _baris(i, ln):
        # Barang yang belum dihitung dicetak "-", bukan 0: dulu setiap barang yang belum disentuh tercetak "Selisih
        # minus seluruh stoknya".
        fisik = ln.get("counted_qty", ln.get("actual_qty"))
        return {"no": i, "sku": ln.get("sku", ""), "desc": ln.get("product_name", ""), "sys": f"{fmt_num(_sys(ln))}",
                "count": "-" if fisik is None else fmt_num(fisik),
                "diff": "-" if fisik is None else fmt_num(fisik - _sys(ln))}

    items = [_baris(i, ln) for i, ln in enumerate(lines, 1)]
    return {
        "title": "Laporan Stock Opname",
        "number": doc.get("number") or doc.get("session_number") or doc.get("name") or doc.get("id", "-"),
        "date": fmt_date(doc.get("created_at")), "status": kamus.label("cycle_count", doc.get("status")),
        "meta": [{"label": "Gudang", "value": doc.get("warehouse_name", doc.get("warehouse_id", "-"))},
                 {"label": "Petugas", "value": doc.get("created_by", "-")},
                 *([{"label": "Tidak dihitung", "value": f"{per_roll['berubah']} roll sudah berpindah sejak opname dimulai"}]
                   if per_roll.get("berubah") else []),
                 *([{"label": "Keterangan", "value": f"{doc['barang_pt_lain']} barang milik badan usaha lain tidak ditampilkan"}]
                   if doc.get("barang_pt_lain") else [])],   # G3-A — pencetak bekerja per PT (`opname_per_pt.untuk_cetak`)
        "columns": per_roll.get("columns") or [
            _col("no", "No", "num"), _col("sku", "SKU"), _col("desc", "Produk"),
            _col("sys", "Sistem", "num"), _col("count", "Fisik", "num"), _col("diff", "Selisih", "num")],
        "items": per_roll.get("items") or items, "extra_tables": per_roll.get("extra_tables") or [],
        "notes": " ".join(x for x in (doc.get("notes"), per_roll.get("keterangan")) if x),
        "signatures": [{"label": "Penghitung", "role": "Gudang", "name": doc.get("created_by")},
                       {"label": "Disetujui", "role": "Manager", "name": doc.get("approved_by") or ""}],
        "_amount": 0,
    }


async def _opname_untuk(session, user):
    from services.opname_per_pt import untuk_cetak
    return await untuk_cetak(session, user)


# ═══════════════════════════════════════════════════════════════════════════
# GAP DOCUMENTS — dokumen operasional gudang + finance (ditambah S#2026-07-21)
# ═══════════════════════════════════════════════════════════════════════════

def _sum_by_unit(pairs) -> str:
    """pairs: list[(qty, unit)] → 'Rp gabungan per satuan', mis. '150 yard + 30 kg'."""
    agg: dict = {}
    for q, u in pairs:
        u = (u or "").strip()
        agg[u] = agg.get(u, 0.0) + float(q or 0)
    return " + ".join(f"{fmt_num(v)} {u}".strip() for u, v in agg.items() if v) or "0"


# Pelatihan 18 Nov (audit dokumen cetak) — entri scan yang hanya MENCATAT kejadian atas roll yang sudah terhitung
# (kirim = `dispatch`, serah terima potong = `cutting_handoff`) bukan kuantitas baru. Dulu ikut menjadi baris: Surat
# Jalan, Daftar Kemasan, dan Surat Pengambilan mencetak tiap roll DUA kali (pick + dispatch) → "Total Roll 2 ·
# 235,58 yard" untuk 1 roll 117,79 yard yang benar-benar dikirim.
_SCAN_EVENT_ONLY = frozenset({"dispatch", "cutting_handoff", "pick_batal"})


async def _wms_scan_rows(db, match: dict, flow_type: str):
    """Ratakan scan_log dari wms_tasks → satu baris per roll (fallback: satu baris per task).

    Return (rows, tasks). rows: [{product_name, sku, roll_id, roll_no, lot, bin_id, qty, unit, warehouse_name}].
    `roll_no` = nomor roll tercetak (RL-…) dari master roll; id internal hanya bila nomornya tidak ada.
    """
    tasks = await db.wms_tasks.find({**match, "flow_type": flow_type, "status": {"$ne": "cancelled"}},
                                    {"_id": 0}).to_list(2000)
    rows = []
    for t in tasks:
        logs = [lg for lg in (t.get("scan_log") or []) if lg.get("scan_type") not in _SCAN_EVENT_ONLY]
        if logs:
            for lg in logs:
                rows.append({
                    "product_name": t.get("product_name", ""), "sku": t.get("sku", ""),
                    "roll_id": lg.get("roll_id") or "-", "roll_no": lg.get("roll_no") or "",
                    "lot": lg.get("lot") or t.get("lot") or "-",
                    "bin_id": lg.get("bin_id") or t.get("bin_id") or "-",
                    "qty": float(lg.get("actual_qty") or 0), "unit": t.get("unit", ""),
                    "warehouse_name": t.get("warehouse_name", ""), "warehouse_id": t.get("warehouse_id", ""),
                    "product_id": t.get("product_id", ""),
                })
        else:
            rows.append({
                "product_name": t.get("product_name", ""), "sku": t.get("sku", ""),
                "roll_id": "-", "roll_no": "", "lot": t.get("lot") or "-", "bin_id": t.get("bin_id") or "-",
                "qty": float(t.get("picked_qty") or t.get("received_qty") or t.get("quantity") or 0),
                "unit": t.get("unit", ""), "warehouse_name": t.get("warehouse_name", ""),
                "warehouse_id": t.get("warehouse_id", ""), "product_id": t.get("product_id", ""),
            })
    ids = sorted({r["roll_id"] for r in rows if r["roll_id"] != "-" and not r["roll_no"]})
    nos = {x["id"]: x.get("roll_no") for x in await db.inventory_rolls.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "roll_no": 1}).to_list(len(ids))} if ids else {}
    for r in rows:
        r["roll_no"] = r["roll_no"] or nos.get(r["roll_id"]) or r["roll_id"]
    return await _beri_nama_rak(db, rows), tasks


async def _beri_nama_rak(db, rows: list) -> list:
    """Ganti kode dalam rak (`bin_id`) dengan nama rak yang tertempel di gudang ("A1-01")."""
    from services.placement_rules import flatten_nodes
    wids = list({r["warehouse_id"] for r in rows if r.get("warehouse_id") and r.get("bin_id") not in (None, "", "-")})
    nama = {}
    if wids:
        async for wh in db.warehouses.find({"id": {"$in": wids}}, {"_id": 0, "id": 1, "zones": 1}):
            nama.update({n["bin"].get("id"): n["bin"].get("code") or n["path"] for n in flatten_nodes(wh)})
    for r in rows:
        r["bin_id"] = nama.get(r.get("bin_id")) or r.get("bin_id") or "-"
    return rows


SUDAH_AMBIL, SUDAH_KIRIM, BELUM_AMBIL = "Sudah diambil", "Sudah dikirim", "Belum diambil"


async def _baris_ambil(db, doc) -> list:
    """PP-03 (PG-984, PG-1428) — baris Surat Pengambilan = daftar roll di layar: tiap roll sekali, yang sudah dan yang belum diambil, menurut
    gudang, kiriman, lalu raknya. Roll yang sudah berangkat tidak ikut, dan yang ditolak mutu ditandai. Sumbernya sama dengan daftar ambil
    gabungan (`trip_service.picking_list`). Pesanan yang semua barangnya sudah keluar dicetak dari catatan pindaiannya."""
    from services.trip_service import OPEN_TASK, picking_list
    terbuka = await db.wms_tasks.count_documents({"order_id": doc.get("id"), "flow_type": "outbound", "status": OPEN_TASK}, limit=1)
    d = await picking_list([doc.get("id")], []) if terbuka else {"warehouses": []}
    gudang = doc.get("gudang_pembaca")      # staf gudang mencetak barang di gudangnya saja, sama dengan picking list di layarnya
    out = []
    for w in d["warehouses"]:
        if gudang is not None and w["warehouse_id"] not in gudang:
            continue
        sku = {(x["product_id"], x["rencana_id"]): x["sku"] for x in w["lines"]}
        satu = {x["product_id"]: x["sku"] for x in w["lines"]}
        for r in sorted(w["rolls"], key=lambda x: (x["kiriman_ke"], x["bin"], x["roll_no"])):
            tolak = r.get("ditolak")
            ket = (f"JANGAN DIAMBIL: {tolak['label']}" if tolak and not tolak.get("izin") else SUDAH_AMBIL if r["picked"] else "Potong dulu" if r["potong"] else BELUM_AMBIL)
            out.append({"product_name": ", ".join(filter(None, [r["product_name"], r.get("contoh")])), "sku": sku.get((r["product_id"], r["rencana_id"])) or satu.get(r["product_id"]) or "", "warehouse_name": w["warehouse_name"],
                        "kiriman": f"Ke-{r['kiriman_ke']}" if r["kiriman_ke"] else "", "bin_id": r["bin"] or "-", "roll_no": r["roll_no"] or r["roll_id"], "lot": r["lot"] or "-",
                        "qty": float(r["length"] or 0), "unit": r["unit"] or "", "ket": ket})
        for x in w["tanpa_roll"]:
            out.append({"product_name": x["product_name"], "sku": x["sku"], "warehouse_name": w["warehouse_name"], "kiriman": f"Ke-{x['kiriman_ke']}" if x["kiriman_ke"] else "",
                        "bin_id": "-", "roll_no": "-", "lot": "-", "qty": x["qty"], "unit": x["unit"] or "", "ket": f"Potong contoh: {x['contoh']}" if x.get("contoh") else "Roll dipilih saat diambil"})
    if out:
        return out
    rows, _ = await _wms_scan_rows(db, {"order_id": doc.get("id"), **({"warehouse_id": {"$in": gudang}} if gudang is not None else {})}, "outbound")
    rows = await _isi_roll_dicadangkan(db, doc.get("id"), rows)      # data lama tanpa tugas terbuka
    kirim = set()
    async for x in db.shipments.find({"order_id": doc.get("id"), "status": {"$ne": "cancelled"}}, {"_id": 0, "rolls.roll_id": 1}):
        kirim |= {y.get("roll_id") for y in x.get("rolls") or []}
    return [{**r, "kiriman": "", "ket": SUDAH_KIRIM if r["roll_id"] in kirim else BELUM_AMBIL if r["roll_id"] == "-" else SUDAH_AMBIL} for r in rows]


async def _isi_roll_dicadangkan(db, order_id: str, rows: list) -> list:
    """Surat pengambilan yang dicetak SEBELUM barang dipindai: baris tugas tanpa roll diganti roll yang sudah
    dicadangkan untuk pesanan ini, supaya petugas tahu roll mana yang diambil dan di rak mana."""
    pids = list({r["product_id"] for r in rows if r["roll_id"] == "-" and r.get("product_id")})
    if not pids:
        return rows
    per: dict = {}
    async for x in db.inventory_rolls.find(
            {"reserved_ref.type": "sales_order", "reserved_ref.id": order_id, "product_id": {"$in": pids},
             "status": {"$in": ["reserved", "committed"]}},
            {"_id": 0, "id": 1, "roll_no": 1, "lot": 1, "dye_lot": 1, "bin_id": 1, "length_remaining": 1, "unit": 1,
             "product_id": 1, "warehouse_id": 1}).sort([("roll_no", 1)]):
        per.setdefault((x["product_id"], x.get("warehouse_id") or ""), []).append(x)
    out = []
    for r in rows:
        rolls = per.pop((r.get("product_id"), r.get("warehouse_id") or ""), []) if r["roll_id"] == "-" else []
        out.extend([{**r, "roll_id": x["id"], "roll_no": x.get("roll_no") or x["id"],
                     "lot": x.get("dye_lot") or x.get("lot") or "-", "bin_id": x.get("bin_id") or "-",
                     "qty": float(x.get("length_remaining") or 0), "unit": x.get("unit") or r["unit"]} for x in rolls]
                   or [r])
    return await _beri_nama_rak(db, out)


def tabel_kiriman(kiriman: list, barang: bool = False) -> dict:
    """P1-B — tujuan tiap kiriman di surat gudang, supaya barang dua kiriman pesanan yang sama tidak tertukar. `barang` = isinya disebut."""
    kolom = [_col(k, label) for k, label in (("pesanan", "Kiriman" if barang else "Pesanan"), *((("barang", "Barang"),) if barang else ()), ("tujuan", "Kirim ke"), ("penerima", "Penerima"),
                                             ("tanggal", "Tanggal"), ("kurir", "Kurir"))]
    return {"title": "Tujuan kiriman", "columns": kolom, "items": [
        {**({"barang": ", ".join(f"{b['product_name']} {fmt_num(b['qty'])} {b['unit']}".strip() for b in k.get("baris") or [])} if barang else {}),
         "pesanan": " · ".join(x for x in (k.get("order_number"), f"kiriman {k['kiriman_ke']}" if k.get("kiriman_ke") else "") if x),
         "tujuan": "Diambil sendiri" if k["cara"] == "ambil" else k["alamat_tujuan"] or "Belum diisi",
         "penerima": k["penerima"] or ("-" if k["cara"] == "ambil" else "Belum diisi"), "tanggal": fmt_date(k["tanggal"]) or "Belum ditentukan",
         "kurir": k["kurir"] or ("-" if k["cara"] == "ambil" else "Belum ditentukan")} for k in kiriman]}


# ── Surat Pengambilan Barang (Picking List) — dari sales_orders ──────────────
async def _ambil_untuk(so, user):
    from services.lingkup_gudang import lingkup_gudang
    return {**so, "gudang_pembaca": await lingkup_gudang(user)}


async def resolve_picking_list(doc, db):
    from services import saringan_gudang as sg
    from services.rencana_kirim import semua_tujuan
    info = await sg.info_kirim([doc.get("id")])
    kiriman = [{"order_number": doc.get("number", ""), **sg.tujuan_kiriman(info, doc.get("id"), k["rencana_id"])} for k in semua_tujuan(doc)] if info else []
    rows = await _baris_ambil(db, doc)
    gudang = list(dict.fromkeys(r["warehouse_name"] for r in rows if r["warehouse_name"]))
    beberapa = len(kiriman) > 1
    # Nomor dibaca petugas di rak, jadi tidak patah di tengah. Yang luar biasa panjang tetap boleh patah; SKU dan lot utuh hanya selama kolomnya cukup.
    lapang = len(gudang) < 2 and not beberapa

    def utuh(kunci: str, rata: str, cukup: bool = True) -> str:
        return f"{rata} utuh".strip() if cukup and all(len(str(r[kunci] or "")) <= 24 for r in rows) else rata
    items = [{"no": i, "sku": r["sku"], "desc": r["product_name"], "gudang": r["warehouse_name"], "kiriman": r["kiriman"], "bin": r["bin_id"],
              "roll": r["roll_no"], "lot": r["lot"], "qty": f"{fmt_num(r['qty'])} {r['unit']}", "ket": r["ket"]}
             for i, r in enumerate(rows, 1)]
    wh = ", ".join(gudang) or "-"
    total = _sum_by_unit([(r["qty"], r["unit"]) for r in rows])
    belum = [r for r in rows if r["ket"] not in (SUDAH_AMBIL, SUDAH_KIRIM)]
    return {
        "title": "Surat Pengambilan Barang", "number": doc.get("number"),
        "date": fmt_date(doc.get("created_at")), "status": doc.get("status"),
        "party_to": _pihak("Untuk Pesanan", doc, doc.get("customer_name"), telepon=False),
        "meta": [{"label": "No. Pesanan Penjualan", "value": doc.get("number", "-")},
                 {"label": "Gudang", "value": wh},
                 {"label": "Pelanggan", "value": doc.get("customer_name", "-")},
                 {"label": "Dicetak", "value": fmt_now()}],
        "columns": [_col("no", "No", "num"), _col("sku", "SKU", utuh("sku", "", lapang)), _col("desc", "Nama Barang"),
                    *([_col("gudang", "Gudang")] if len(gudang) > 1 else []), *([_col("kiriman", "Kiriman", "ctr")] if beberapa else []),
                    _col("bin", "Lokasi Bin", "ctr"), _col("roll", "Roll ID", utuh("roll_no", "ctr")),
                    _col("lot", "Lot", utuh("lot", "ctr", lapang)), _col("qty", "Qty Ambil", "num"), _col("ket", "Keterangan")],
        "items": items, "extra_tables": [tabel_kiriman(kiriman)] if kiriman else [],
        "totals": [{"label": "Jumlah Baris", "value": str(len(rows))},
                   *([{"label": "Belum diambil", "value": f"{len(belum)} baris, {_sum_by_unit([(r['qty'], r['unit']) for r in belum])}"}] if belum and len(belum) < len(rows) else []),
                   {"label": "Total Kuantitas", "value": total, "strong": True}],
        "notes": (doc.get("picking_notes") or "Ambil sesuai lokasi bin & roll ID. Scan setiap roll saat pengambilan untuk validasi.") if items else "⚠ Belum ada alokasi pengambilan (outbound) untuk order ini. Konfirmasi & proses picking di gudang terlebih dahulu.",
        "signatures": [{"label": "Disiapkan", "role": "Picker Gudang", "name": ""},
                       {"label": "Diperiksa", "role": "Supervisor Gudang", "name": ""}],
        "_amount": 0,
    }


# ── G1-E (SJ-1, T8) — REKAP PENGIRIMAN per SO (pengganti "Surat Jalan Pengiriman" & "Daftar Kemasan" tingkat SO) ──
# Dulu jenis `delivery_note` mencetak SATU Surat Jalan per SO berisi semua roll yang pernah diambil dengan nomor SJ
# pertama (gap G1), dan `packing_list` merekap per barang tanpa nomor roll (G2). Kini setiap muatan punya SJ sendiri
# (jenis `shipment`, roll persis + lampiran); tingkat SO hanya REKAP: daftar SJ (ke-1 … ke-n) + sisa per barang + status
# setiap roll pesanan (diterima / di jalan / belum dikirim — "packing list induk", keputusan pemilik O13-8). Kunci jenis
# tetap `delivery_note` supaya tautan, templat, dan uji yang ada tidak putus. Tanpa harga.
_ROLL_DI_GUDANG = {"reserved": "Di gudang · belum diambil", "committed": "Di gudang · belum diambil",
                   "picked": "Di gudang · sudah diambil", "packed": "Di gudang · sudah diambil"}


def _unit_text(agg) -> str:
    """{satuan: jumlah} → "300 yard + 20 kg"; nol tetap ditulis bila satuannya dikenal ("0 yard")."""
    return " + ".join(f"{fmt_num(v)} {u}".strip() for u, v in agg.items()) if agg else "0"


async def resolve_delivery_note(doc, db):
    kiriman = _kiriman_pesanan(doc)
    from services import shipment_load_service as sls
    oid = doc.get("id")
    loads = [ld for ld in await sls.loads_for_order(oid) if ld["status"] != "cancelled"]
    docs = [d for d in await db.shipments.find({"order_id": oid}, {"_id": 0}).sort(
        [("created_at", 1), ("id", 1)]).to_list(None) if d.get("status") not in sls.INACTIVE]
    # ── per barang: dipesan (tugas gudang aktif + backorder terbuka) · terkirim · diterima · belum dikirim ──
    per: dict = {}

    def _row(pid, name, sku, unit):
        return per.setdefault(pid, {"nama": name, "kode": sku, "unit": unit or "", "dipesan": 0.0, "terkirim": 0.0,
                                    "diterima": 0.0})
    tasks = await db.wms_tasks.find({"order_id": oid, "flow_type": "outbound", "status": {"$ne": "cancelled"}},
                                    {"_id": 0, "product_id": 1, "product_name": 1, "sku": 1, "quantity": 1,
                                     "unit": 1}).to_list(500)
    names = {it.get("product_id"): it for it in doc.get("items") or []}
    for t in tasks:
        _row(t.get("product_id"), t.get("product_name"), t.get("sku"), t.get("unit"))["dipesan"] += float(
            t.get("quantity") or 0)
    for b in doc.get("backorders") or []:
        if b.get("status") != "fulfilled" and float(b.get("backorder_qty") or 0) > 0:
            it = names.get(b.get("product_id"), {})
            _row(b.get("product_id"), it.get("product_name"), it.get("sku"),
                 it.get("base_unit") or it.get("unit"))["dipesan"] += float(b.get("backorder_qty") or 0)
    if not tasks:   # pesanan belum dilepas ke gudang / data lama tanpa tugas: dari baris pesanan
        for it in doc.get("items") or []:
            _row(it.get("product_id"), it.get("product_name"), it.get("sku"),
                 it.get("base_unit") or it.get("unit"))["dipesan"] += float(
                it.get("base_quantity") or it.get("quantity") or 0)
    for d in docs:
        p = _row(d.get("product_id"), d.get("product_name"), d.get("sku"), d.get("unit"))
        p["terkirim"] += float(d.get("qty") or 0)
        if sls.stage_of(d) == "delivered":
            p["diterima"] += float(d.get("qty") or 0)

    def _by_unit(key):
        agg: dict = {}
        for p in per.values():
            agg[p["unit"]] = round(agg.get(p["unit"], 0.0) + p[key], 2)
        return agg
    sisa = {u: round(max(v - _by_unit("terkirim").get(u, 0.0), 0.0), 2) for u, v in _by_unit("dipesan").items()}
    # ── status setiap roll: roll muatan (tahap SJ-nya) + roll teralokasi yang belum dikirim ──
    stage = {d["id"]: sls.stage_of(d) for d in docs}
    shipped = await sls.roll_rows(docs)
    seen = {r["roll_id"] for r in shipped}
    roll_items = [{"roll": r["roll_no"], "barang": r["product_name"], "lot": r["lot"] or "-",
                   "panjang": f"{fmt_num(r['length'])} {r['unit']}".strip(),
                   "status": sls.STAGE_LABEL.get(stage.get(r["shipment_id"], ""), "-"), "sj": r["shipment_no"] or "-"}
                  for r in shipped]
    prod_names = {pid: p["nama"] for pid, p in per.items()}
    async for r in db.inventory_rolls.find(
            {"reserved_ref.type": "sales_order", "reserved_ref.id": oid, "status": {"$in": list(_ROLL_DI_GUDANG)}},
            {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "lot": 1, "length_remaining": 1, "unit": 1,
             "status": 1}).sort([("roll_no", 1)]):
        if r["id"] in seen:
            continue
        roll_items.append({"roll": r.get("roll_no") or r["id"], "barang": prod_names.get(r.get("product_id"), "-"),
                           "lot": r.get("lot") or "-",
                           "panjang": f"{fmt_num(r.get('length_remaining'))} {r.get('unit') or ''}".strip(),
                           "status": _ROLL_DI_GUDANG[r["status"]], "sj": "-"})
    for i, r in enumerate(roll_items, 1):
        r["no"] = i
    items = [{"no": i, "sj": ld["shipment_no"] or "-", "ke": f"ke-{ld['seq']}", "tgl": fmt_date(ld["created_at"]),
              "gudang": ld["warehouse_name"] or "-",
              "angkut": _carrier_text(ld.get("logistics")),
              "status": ld["stage_label"], "rolls": _rolls_cell(ld["qty_rolls"]), "jumlah": ld["qty_text"]}
             for i, ld in enumerate(loads, 1)]
    return {
        "title": "Rekap Pengiriman", "number": doc.get("number"),
        "date": fmt_date(datetime.now(_WIB).isoformat()), "status": None,
        "party_to": _pihak("Pelanggan", doc, doc.get("customer_name"), telepon=False),
        "meta": [{"label": "No. Pesanan Penjualan", "value": doc.get("number", "-")},
                 {"label": "Status Pesanan", "value": doc.get("status", "-")},
                 {"label": "Sales", "value": doc.get("sales_name") or "-"},
                 {"label": "Dicetak", "value": fmt_now()}],
        "columns": [_col("no", "No", "num"), _col("sj", "No. Surat Jalan"), _col("ke", "Pengiriman", "ctr"),
                    _col("tgl", "Tanggal", "ctr"), _col("gudang", "Gudang"), _col("angkut", "Pengangkut"),
                    _col("status", "Status"), _col_rolls(), _col("jumlah", "Jumlah", "num")],
        "items": items,
        "totals": [{"label": "Surat Jalan", "value": str(len(loads))},
                   {"label": "Roll terkirim", "value": _sum_rolls([ld["qty_rolls"] for ld in loads]) if loads else "0"},
                   {"label": "Dipesan", "value": _unit_text(_by_unit("dipesan"))},
                   {"label": "Terkirim", "value": _unit_text(_by_unit("terkirim"))},
                   {"label": "Diterima pelanggan", "value": _unit_text(_by_unit("diterima"))},
                   {"label": "Belum dikirim", "value": _unit_text(sisa), "strong": True}],
        "extra_tables": [
            *([kiriman["tabel"]] if kiriman else []),
            {"title": "Per barang",
             "columns": [_col("nama", "Barang"), _col("kode", "Kode Brg"), _col("dipesan", "Dipesan", "num"),
                         _col("terkirim", "Terkirim", "num"), _col("diterima", "Diterima", "num"),
                         _col("sisa", "Belum dikirim", "num")],
             "items": [{"nama": p["nama"] or "-", "kode": p["kode"] or "-",
                        **{k: f"{fmt_num(v)} {p['unit']}".strip() for k, v in (
                            ("dipesan", p["dipesan"]), ("terkirim", p["terkirim"]), ("diterima", p["diterima"]),
                            ("sisa", max(p["dipesan"] - p["terkirim"], 0.0)))}} for p in per.values()]},
            {"title": "Status per roll",
             "columns": [_col("no", "No", "num"), _col("roll", "No. Roll", "ctr"), _col("barang", "Barang"),
                         _col("lot", "Lot", "ctr"), _col("panjang", "Panjang", "num"), _col("status", "Status"),
                         _col("sj", "Surat Jalan")],
             "items": roll_items}],
        "notes": ("Rekap ini bukan Surat Jalan. Setiap pengiriman memakai Surat Jalan sendiri (nomor di tabel) yang "
                  "melampirkan daftar kemasan roll yang dimuat." if loads
                  else "Belum ada pengiriman untuk pesanan ini."),
        "signatures": [],
        "_amount": 0,
    }


# ── G1-E (SJ-1) — Surat Jalan per MUATAN + lampiran Daftar Kemasan ───────────────────────────────────────────────
# Keputusan pemilik §O13: satu SJ = satu SO × satu gudang × satu truk (T1/T2); nomor mandiri + "Pengiriman ke-n · SO"
# (T3); packing list = lampiran SJ "Lampiran x/y" berkolom no roll, lot, warna, grade & berat bila datanya ada (T4).
# Sumber = dokumen `shipments` bernomor sama (`shipment_load_service`); `source_id` = kepala nomor itu. SJ tidak
# memuat harga. Jumlah baris per lembar lampiran adalah TATA LETAK cetak (A4 tegak, huruf tabel 9 pt — setara ukuran
# huruf templat), bukan aturan bisnis (`02_STANDAR.md` §2). Angka ini hanya pembagian isi yang disidik tanda tangan (tidak
# boleh berubah); lembar yang benar-benar dicetak dibagi ulang menurut tinggi barisnya oleh `pdf_lampiran.susun`.
LAMPIRAN_BARIS = 30


def _kolom_barang_sj() -> list:
    """Kolom ringkasan per barang Surat Jalan (tanpa harga)."""
    return [_col("no", "No", "num"), _col("nama", "Nama Kain"), _col("warna", "Warna"), _col("kode", "Kode Brg"),
            _col_rolls(), _col("jumlah", "Jumlah", "num")]


def _daftar_kemasan(rolls, number, keterangan: str):
    """Baris roll + lampiran Daftar Kemasan per `LAMPIRAN_BARIS` — SATU pembangun untuk Surat Jalan per muatan
    (`resolve_shipment`) dan Surat Jalan Barang Keluar Manual (`resolve_manual_issue`). `rolls` berbentuk
    `shipment_load_service.roll_rows` (roll_no, sku, product_name, color, lot, grade, length, unit, weight_kg); kolom
    Grade / Berat hanya bila datanya ada. `keterangan` = ekor subjudul tiap lembar ("SO · Pengiriman ke-n" / tujuan).
    → (baris, jumlah lembar, lampiran)."""
    has_grade = any(r["grade"] for r in rolls)
    has_kg = any(r["weight_kg"] for r in rolls)
    cols = ([_col("no", "No", "num"), _col("roll", "No. Roll", "ctr"), _col("kode", "Kode Brg"), _col("nama", "Nama Kain"),
             _col("warna", "Warna"), _col("lot", "Lot", "ctr")]
            + ([_col("grade", "Grade", "ctr")] if has_grade else [])
            + [_col("panjang", "Panjang", "num")] + ([_col("kg", "Berat (kg)", "num")] if has_kg else []))
    rows = [{"no": i, "roll": r["roll_no"], "kode": r["sku"] or "-", "nama": r["product_name"],
             "warna": r["color"] or "-", "lot": r["lot"] or "-", "grade": r["grade"] or "-",
             "panjang": f"{fmt_num(r['length'])} {r['unit']}".strip(),
             "kg": fmt_num(r["weight_kg"]) if r["weight_kg"] else "-"} for i, r in enumerate(rolls, 1)]
    pages = max(1, -(-len(rows) // LAMPIRAN_BARIS)) if rows else 0
    appendix = []
    for p in range(pages):
        part = rows[p * LAMPIRAN_BARIS:(p + 1) * LAMPIRAN_BARIS]
        appendix.append({
            "title": f"Lampiran {p + 1}/{pages} · Daftar Kemasan {number}",
            "subtitle": f"Roll {part[0]['no']}–{part[-1]['no']} dari {len(rows)} · {keterangan}",
            "columns": cols, "items": part})
    return rows, pages, appendix


def _carrier_text(lg) -> str:
    if not lg:
        return "-"
    return " · ".join(x for x in (lg.get("number"), lg.get("carrier")) if x) or "-"


#: Surat jalan yang mengembalikan barang retur ke pelanggan — bukan "pengiriman ke-n" sebuah pesanan.
_KIRIM_BALIK = {"return_back": "Kirim balik retur", "cutloss_return": "Kirim balik potongan"}


async def _surat_siap(muatan_id: str):
    """ALUR-KIRIM — surat jalan yang nomornya sudah ada tetapi belum berlaku: satu muatan pengiriman yang belum berangkat. Bentuknya disamakan
    dengan perjalanannya, jadi pagar PT dan gudangnya sama."""
    from db import db
    from services.alamat_cetak import potret_alamat
    from services.rencana_kirim import satu
    p = await db.perjalanan_kirim.find_one({"muatan.id": muatan_id or "__none__"}, {"_id": 0, "timeline": 0, "photos": 0, "kode_ambil": 0})
    m = next((m for m in (p or {}).get("muatan") or [] if m["id"] == muatan_id and m.get("surat")), None)
    if not m:
        return None
    so = await db.sales_orders.find_one({"id": m["order_id"]}, {"_id": 0}) or {}
    r = satu(so, m["rencana_id"]) if so else None
    cust = await db.customers.find_one({"id": so.get("customer_id")}, {"_id": 0, "addresses": 1, "pic_name": 1, "phone": 1, "contacts": 1})
    return {**p, "id": muatan_id, "entity_id": m["entity_id"], "entity_ids": [m["entity_id"]], "muatan": [m], "order_id": m["order_id"], "customer_id": so.get("customer_id"), "customer_name": m.get("customer_name", ""),
            "ship_to": potret_alamat(r["alamat"], cust) if r and r["cara"] == "kirim" else {}, "cara": (r or {}).get("cara") or "kirim"}


async def resolve_surat_siap(doc, db):
    """Lembar yang sama dengan Surat Jalan, dari roll yang sekarang dipilih untuk truknya. Sudah berlaku → lembar surat jalannya sendiri."""
    from services.perjalanan_service import layanan, sebut
    m = doc["muatan"][0]
    s = m["surat"]
    sj = await db.shipments.find_one({"$or": [{"batch_id": s["batch_id"] or "__none__"}, {"id": {"$in": (m.get("surat_lama") or {}).get("shipment_ids") or []}}],
                                      "status": {"$nin": ["cancelled", "void"]}}, {"_id": 0})
    if sj:
        return await resolve_shipment(sj, db)
    ids = [x["roll_id"] for isi in (m.get("roll") or {}).values() for x in isi]
    wh = await db.warehouses.find_one({"id": doc.get("warehouse_id")}, {"_id": 0, "name": 1}) or {}
    per = {}
    for r in await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "product_id": 1, "length_remaining": 1, "unit": 1, "lot": 1}).sort("roll_no", 1).to_list(None):
        per.setdefault(r["product_id"], []).append(r)
    if not per:
        raise ValueError(f"{s['nomor']} belum berisi roll. Pilih dulu rollnya di pengirimannya.")
    nama = {p["id"]: p for p in await db.products.find({"id": {"$in": list(per)}}, {"_id": 0, "id": 1, "name": 1, "sku": 1}).to_list(len(per))}
    docs = [{"id": f"{s['batch_id']}:{pid}", "shipment_no": s["nomor"], "batch_id": s["batch_id"], "entity_id": m["entity_id"], "order_id": m["order_id"], "order_number": m["order_number"], "rencana_id": m["rencana_id"],
             "customer_id": doc.get("customer_id"), "customer_name": doc.get("customer_name"), "warehouse_id": doc.get("warehouse_id"), "warehouse_name": wh.get("name", ""), "product_id": pid,
             "product_name": (nama.get(pid) or {}).get("name", ""), "sku": (nama.get(pid) or {}).get("sku", ""), "qty": round(sum(float(r["length_remaining"]) for r in rs), 2), "unit": rs[0].get("unit") or "",
             "qty_rolls": len(rs), "ship_to": doc.get("ship_to") or {}, "fulfillment_method": doc.get("cara"), "status": "disiapkan", "created_at": s.get("dibuat_pada") or doc.get("created_at"), "created_by": s.get("oleh") or "",
             "rolls": [{"roll_id": r["id"], "lot": r.get("lot") or "", "length": float(r["length_remaining"]), "unit": r.get("unit") or ""} for r in rs]} for pid, rs in per.items()]
    return await _surat_jalan(docs, db, pengangkut={"number": doc.get("number"), "mode": doc.get("mode"), "carrier": sebut({**doc, "service_level": layanan(doc, m)}), "driver_name": doc.get("driver_name"), "courier_name": doc.get("courier_name")},
                              cetakan=int(s.get("cetakan") or 1))


async def resolve_shipment(doc, db):
    from services import shipment_load_service as sls
    return await _surat_jalan(await sls.siblings(doc), db)


async def _surat_jalan(docs, db, *, pengangkut=None, cetakan=1):
    """Isi lembar surat jalan. `pengangkut` = belum berlaku: truknya dari pengirimannya, dan nomor urutnya yang berikutnya."""
    from services import shipment_load_service as sls
    head = docs[0]
    # Kirim balik retur tidak punya pesanan sendiri (`order_id` ""), pesanannya ada di rujukan.
    so = await db.sales_orders.find_one({"id": head.get("order_id") or head.get("ref_order_id")}, {
        "_id": 0, "number": 1, "customer_id": 1, "customer_name": 1, "customer_phone": 1, "shipping_address": 1, "rencana_kirim": 1,
        "entity_id": 1, "items.category": 1}) or {}
    from services.return_policy_service import ketentuan_surat_jalan   # C43 — hari yang tercetak = batas yang dipakai
    balik = _KIRIM_BALIK.get(head.get("kind") or "")
    so_no = so.get("number") or head.get("order_number") or head.get("ref_order_number") or "-"
    seq = None if balik else await sls.nomor_berikut(head["order_id"]) if pengangkut else await sls.seq_of(head)
    pengiriman = f"{balik} · {head.get('return_number') or '-'}" if balik else f"Pengiriman ke-{seq} · {so_no}"
    lg = pengangkut or ((await sls.lg_info([head.get("logistics_id")])).get(head.get("logistics_id")) if head.get("logistics_id") else None)
    rolls = await sls.roll_rows(docs)
    load = sls.summarize(docs, seq=seq, rolls=rolls)
    lama = list(dict.fromkeys(d["menggantikan"].get("shipment_no") or "-" for d in docs if d.get("menggantikan")))
    # Alamat = potret saat barang berangkat (`ship_to`); dokumen lama memakai alamat pesanannya, lalu alamat utama
    # pelanggan. Surat yang sudah jalan tidak ikut berubah saat alamat pesanan / pelanggan diganti sesudahnya.
    potret = {**so, **({"ship_to": head["ship_to"]} if head.get("ship_to") else {})}
    cid = head.get("customer_id") or so.get("customer_id")
    cust = None if potret.get("ship_to") or potret.get("shipping_address") or not cid else await db.customers.find_one(
        {"id": cid}, {"_id": 0, "addresses": 1, "pic_name": 1, "phone": 1, "contacts": 1})
    potret["customer_name"] = so.get("customer_name") or head.get("customer_name")
    pids = [p["product_id"] for p in load["products"] if p.get("product_id")]
    colors = {p["id"]: p.get("color") or "" for p in await db.products.find(
        {"id": {"$in": pids}}, {"_id": 0, "id": 1, "color": 1}).to_list(len(pids) + 1)} if pids else {}
    items = [{"no": i, "nama": p["product_name"], "warna": colors.get(p["product_id"]) or "-", "kode": p["sku"] or "-",
              "rolls": _rolls_cell(p["rolls"]), "jumlah": f"{fmt_num(p['qty'])} {p['unit']}".strip()}
             for i, p in enumerate(load["products"], 1)]
    number = load["shipment_no"] or head["id"]
    keterangan = f"{so_no} · {pengiriman}" if balik else f"{so_no} · Pengiriman ke-{seq}"
    rows, pages, appendix = _daftar_kemasan(rolls, number, keterangan)
    return {
        "title": "Surat Jalan", "number": number,
        "date": fmt_date(head.get("dispatched_at") or head.get("created_at")),
        # Status tidak dicetak: isi yang ditandatangani tidak boleh berubah hanya karena barang sudah diterima.
        "status": None,
        "party_to": _pihak("Kepada Yth", potret, pelanggan=cust),
        "meta": [{"label": "No. Pesanan Penjualan", "value": so_no},
                 {"label": "Pengiriman", "value": pengiriman},
                 {"label": "Gudang Asal", "value": load["warehouse_name"] or "-"},
                 {"label": "Kendaraan / Pengangkut", "value": _carrier_text(lg)},
                 *([{"label": "Ongkos kirim", "value": "Dibayar penerima ke ekspedisi"}] if not balik and _ongkir_langsung(so, head, lg) else []),
                 {"label": "Lampiran", "value": (f"{pages} lembar daftar kemasan · {len(rows)} roll" if pages
                                                 else "-")},
                 # G4-A — surat jalan batal dan penggantinya saling menyebut
                 *([{"label": "Menggantikan", "value": ", ".join(lama)}] if lama else []),
                 *([{"label": "Status", "value": _tanda_sj_batal(docs)}] if _tanda_sj_batal(docs) else []),
                 *([{"label": "Cetakan", "value": f"ke-{cetakan}, menggantikan cetakan sebelumnya"}] if cetakan > 1 else []),
                 {"label": "Dicetak", "value": fmt_now(seconds=True)}],
        "columns": _kolom_barang_sj(),
        "items": items,
        "totals": [{"label": "Total Roll", "value": _sum_rolls([p["rolls"] for p in load["products"]])},
                   {"label": "Total Kuantitas", "value": load["qty_text"], "strong": True}],
        "notes": await ketentuan_surat_jalan({"customer_id": head.get("customer_id") or "", "entity_id": head.get("entity_id") or "", **so}, head.get("retur_hari")),
        "signatures": [{"label": "Dikirim Oleh", "role": "Gudang", "name": head.get("created_by") or ""},
                       {"label": "Pengemudi / Ekspedisi", "role": "Sopir",
                        "name": ((lg or {}).get("driver_name") or (lg or {}).get("courier_name") or "")},
                       {"label": "Diterima Oleh", "role": "Pelanggan", "name": ""}],
        "appendix": appendix, "_kemasan": {"number": number, "keterangan": keterangan},   # P1-E (N2) — dibagi ulang `pdf_lampiran`
        "_amount": 0,
    }


def _ongkir_langsung(so, head, lg) -> bool:
    """C4 — barangnya dibawa ekspedisi dan ongkirnya dibayar pelanggan ke kurirnya."""
    from services.rencana_kirim import dibayar_langsung
    return (lg or {}).get("mode") == "expedition" and dibayar_langsung(so, head.get("rencana_id") or "")


def _tanda_sj_batal(docs) -> str:
    from services.batal_sj import tanda_batal
    ganti = {x["id"]: x for d in docs for x in (d.get("batal") or {}).get("pengganti") or []}   # tiap barang bisa berbeda penggantinya
    return tanda_batal({**docs[0], "batal": {**(docs[0].get("batal") or {}), "pengganti": list(ganti.values())}})


# ── ADAPTASI P1b — Surat Jalan Barang Keluar Manual (BKL, K-75): dicetak dengan TEMPLAT Surat Jalan (`shipment`; registri
# `template_of`) dan tata letak yang SAMA dengan Surat Jalan per muatan (ringkasan per barang, lampiran Daftar Kemasan
# `_daftar_kemasan`, ketentuan SJ, tiga tanda tangan), tanpa harga. Isi = roll yang benar-benar keluar (`issued`); hanya
# dokumen `posted` yang dicetak (`_manual_issue_printable`). Label baris info "Gudang Asal" & "Kendaraan / Pengangkut"
# sama dengan SJ penjualan supaya token naskah templat Surat Jalan (`{{gudang_asal}}`, `{{ekspedisi}}`) ikut terisi.
#: Satu aturan "BKL boleh dicetak": kait per dokumen (`printable`) dan saringan kueri daftar (`printable_query`).
_MANUAL_ISSUE_DICETAK = "posted"


def _manual_issue_printable(doc) -> str:
    return "" if (doc or {}).get("status") == _MANUAL_ISSUE_DICETAK else (
        "Surat jalan Barang Keluar Manual baru bisa dicetak sesudah dokumennya diposting.")


async def resolve_manual_issue(doc, db):
    from services.return_policy_service import ketentuan_surat_jalan
    alasan = _manual_issue_printable(doc)
    if alasan:
        raise ValueError(alasan)
    src = doc.get("issued") or []
    ids = [x.get("roll_id") for x in src if x.get("roll_id")]
    master = {r["id"]: r for r in await db.inventory_rolls.find({"id": {"$in": ids}}, {
        "_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "lot": 1, "dye_lot": 1, "grade": 1, "unit": 1,
        "weight_kg": 1}).to_list(len(ids) + 1)} if ids else {}
    pids = sorted({r.get("product_id") for r in master.values() if r.get("product_id")})
    prods = {p["id"]: p for p in await db.products.find({"id": {"$in": pids}}, {
        "_id": 0, "id": 1, "name": 1, "sku": 1, "color": 1}).to_list(len(pids) + 1)} if pids else {}
    rolls, per_prod = [], {}
    for x in src:
        m = master.get(x.get("roll_id")) or {}
        p = prods.get(m.get("product_id")) or {}
        kg = m.get("weight_kg")
        r = {"roll_no": x.get("roll_no") or m.get("roll_no") or "-", "sku": p.get("sku") or "",
             "product_name": p.get("name") or "-", "color": p.get("color") or "",
             "lot": m.get("dye_lot") or m.get("lot") or "", "grade": m.get("grade") or "",
             "weight_kg": float(kg) if isinstance(kg, (int, float)) and kg else None,
             "length": float(x.get("qty") or 0), "unit": x.get("unit") or m.get("unit") or ""}
        rolls.append(r)
        g = per_prod.setdefault(m.get("product_id") or "-", {"product_name": r["product_name"] or "-", "sku": r["sku"],
                                                             "color": r["color"], "qty": 0.0, "rolls": 0,
                                                             "unit": r["unit"]})
        g["qty"] += r["length"]
        g["rolls"] += 1
    items = [{"no": i, "nama": g["product_name"], "warna": g["color"] or "-", "kode": g["sku"] or "-",
              "rolls": _rolls_cell(g["rolls"]), "jumlah": f"{fmt_num(g['qty'])} {g['unit']}".strip()}
             for i, g in enumerate(per_prod.values(), 1)]
    number = doc.get("number") or doc.get("id")
    keterangan = doc.get("tujuan_label") or "-"
    rows, pages, appendix = _daftar_kemasan(rolls, number, keterangan)
    wh = await db.warehouses.find_one({"id": doc.get("warehouse_id")}, {"_id": 0, "name": 1}) or {}
    # Alamat = potret `ship_to` dokumen; dokumen lama tanpa potret memakai alamat utama pelanggan (`addresses[]`).
    cust = await db.customers.find_one({"id": doc.get("customer_id")}, {
        "_id": 0, "name": 1, "addresses": 1, "pic_name": 1, "phone": 1, "contacts": 1}) \
        if doc.get("customer_id") else None
    angkut = " · ".join(x for x in (doc.get("vehicle"), doc.get("driver")) if x) or "-"
    return {
        "title": "Surat Jalan", "number": number,
        "date": fmt_date(doc.get("date") or doc.get("posted_at") or doc.get("created_at")),
        "status": None,   # sama dengan SJ penjualan: isi yang ditandatangani tidak berubah karena status
        "party_to": _pihak("Kepada Yth", doc, doc.get("recipient_name") or (cust or {}).get("name") or "-",
                           pelanggan=cust),
        "meta": [{"label": "Dokumen", "value": f"Barang Keluar Manual {number}"},
                 {"label": "Tujuan", "value": doc.get("tujuan_label") or doc.get("tujuan") or "-"},
                 {"label": "Gudang Asal", "value": wh.get("name") or "-"},
                 {"label": "Kendaraan / Pengangkut", "value": angkut},
                 {"label": "Lampiran", "value": (f"{pages} lembar daftar kemasan · {len(rows)} roll" if pages else "-")},
                 {"label": "Keterangan", "value": doc.get("note") or "-"},
                 {"label": "Dicetak", "value": fmt_now(seconds=True)}],
        "columns": _kolom_barang_sj(),
        "items": items,
        "totals": [{"label": "Total Roll", "value": _sum_rolls([g["rolls"] for g in per_prod.values()])},
                   {"label": "Total Kuantitas", "value": " · ".join(
                       f"{fmt_num(sum(g['qty'] for g in per_prod.values() if g['unit'] == u))} {u}".strip()
                       for u in dict.fromkeys(g["unit"] for g in per_prod.values())) or "-", "strong": True}],
        "notes": await ketentuan_surat_jalan({"customer_id": doc.get("customer_id") or "", "entity_id": doc.get("entity_id") or ""}),
        "signatures": [{"label": "Dikirim Oleh", "role": "Gudang", "name": (doc.get("posted_by") or {}).get("name") or ""},
                       {"label": "Pengemudi / Ekspedisi", "role": "Sopir", "name": doc.get("driver") or ""},
                       {"label": "Diterima Oleh", "role": "Penerima", "name": ""}],
        "appendix": appendix, "_kemasan": {"number": number, "keterangan": keterangan},   # P1-E (N2) — dibagi ulang `pdf_lampiran`
        "_amount": 0,
    }


# ── G1-E (SJ-2) — Manifest Kendaraan: dokumen resmi satu truk (dulu hanya cetak layar peramban, gap G9) ──────────────
async def resolve_delivery_manifest(doc, db):
    from services.trip_service import manifest
    from services.logistics_service import MODES
    m = await manifest(doc)
    items, roll_lines = [], []
    for o in m["orders"]:
        for s in o["shipments"]:
            items.append({"no": len(items) + 1, "sj": s["shipment_no"] or "-", "pesanan": o["order_number"] or "-",
                          "pelanggan": o.get("customer_name") or "-", "gudang": s["warehouse_name"] or "-",
                          "barang": s["product_name"] or "-", "rolls": _rolls_cell(len(s["rolls"]) if s["rolls"] else None),
                          "jumlah": s["qty_text"]})
            roll_lines.append({"sj": s["shipment_no"] or "-",
                               "roll": ", ".join(r.get("roll_no") or r["roll_id"] for r in s["rolls"]) or "-"})
    mode = doc.get("mode")
    angkut = ([{"label": "Ekspedisi", "value": doc.get("courier_name") or "-"},
               {"label": "No. Resi", "value": doc.get("tracking_no") or "-"}] if mode == "expedition" else
              [{"label": "Kendaraan", "value": doc.get("vehicle_plate") or "-"},
               {"label": "Sopir", "value": doc.get("driver_name") or "-"}] if mode == "own_fleet" else [])
    dests = list(dict.fromkeys(o.get("destination") for o in m["orders"] if o.get("destination")))
    return {
        "title": "Manifest Kendaraan", "number": doc.get("number") or doc["id"], "date": fmt_date(doc.get("created_at")),
        # Status tidak dicetak: manifest ditandatangani saat muat; tahap perjalanan sesudahnya bukan isi dokumen.
        "status": None,
        "meta": [{"label": "Moda", "value": MODES.get(mode, mode or "-")}, *angkut,
                 {"label": "Tujuan", "value": " | ".join(dests) or doc.get("destination") or "-"},
                 {"label": "Perkiraan tiba", "value": fmt_date(doc.get("eta")) or "-"},
                 {"label": "Dicetak", "value": fmt_now(seconds=True)}],
        "columns": [_col("no", "No", "num"), _col("sj", "No. Surat Jalan"), _col("pesanan", "Pesanan"),
                    _col("pelanggan", "Pelanggan"), _col("gudang", "Gudang"), _col("barang", "Barang"),
                    _col_rolls(), _col("jumlah", "Jumlah", "num")],
        "items": items,
        "totals": [{"label": "Pesanan", "value": str(m["totals"]["orders"])},
                   {"label": "Surat Jalan", "value": str(m["totals"]["shipments"])},
                   {"label": "Total Roll", "value": str(m["totals"]["rolls"]), "strong": True}],
        "extra_tables": [{"title": "Roll per Surat Jalan",
                          "columns": [_col("sj", "No. Surat Jalan"), _col("roll", "No. Roll")], "items": roll_lines,
                          "note": "Daftar kemasan lengkap (lot, warna, panjang) ada di lampiran setiap Surat Jalan."}],
        "notes": ("Setiap pesanan memakai Surat Jalannya sendiri; manifest ini memuat semua Surat Jalan yang naik "
                  "kendaraan yang sama. Periksa jumlah roll per Surat Jalan saat muat."),
        "signatures": [{"label": "Petugas Gudang", "role": "Gudang", "name": doc.get("created_by") or ""},
                       {"label": "Sopir / Pengangkut", "role": "Sopir",
                        "name": doc.get("driver_name") or doc.get("courier_name") or ""}],
        "_amount": 0,
    }


# ── G4-A — Surat Rekap Perjalanan: satu truk (boleh barang beberapa PT) = semua surat jalannya + total ──────────────────
async def resolve_trip_recap(doc, db):
    """Angkanya dari surat jalan yang benar-benar terbit untuk perjalanan ini, bukan dari rencananya. Tanpa harga."""
    from services import perjalanan_service, shipment_load_service as sls
    asal = (await perjalanan_service.sebut_gudang([doc]))[doc["id"]]["gudang_asal"]
    # Surat jalan yang kemudian diantar truk lain tetap pernah naik truk ini, jadi tetap tercetak di rekapnya.
    pindah = await db.logistics_deliveries.distinct("shipment_ids", {"perjalanan_id": doc["id"], "digantikan.id": {"$exists": True}})
    ships = await db.shipments.find({"$or": [{"perjalanan_id": doc["id"]}, {"id": {"$in": pindah}}], "status": {"$nin": list(sls.INACTIVE)},
                                     **({"order_id": {"$in": [m["order_id"] for m in doc["muatan"]]}} if doc.get("jumlah_lain") else {})},
                                    {"_id": 0}).to_list(2000)
    pts = {e["id"]: e.get("short_name") or e.get("name") or "-" async for e in db.business_entities.find(
        {"id": {"$in": list({s.get("entity_id") for s in ships})}}, {"_id": 0, "id": 1, "name": 1, "short_name": 1})}
    urut = {(m["order_id"], m["rencana_id"]): m.get("urut") or 0 for m in doc.get("muatan") or []}
    groups = sorted(sls.group_docs(ships), key=lambda g: (urut.get((g[0]["order_id"], g[0].get("rencana_id") or ""), 99),
                                                          g[0].get("shipment_no", "")))
    items, per = [], {}
    ekspedisi = doc.get("mode") == "expedition"      # C4 — layanan dan resinya per surat jalan
    antar = {d["id"]: d async for d in db.logistics_deliveries.find({"id": {"$in": [s.get("logistics_id") for s in ships if s.get("logistics_id")]}}, {"_id": 0, "id": 1, "service_level": 1, "tracking_no": 1})} if ekspedisi else {}
    for g in groups:
        head, load = sls.head_of(g), sls.summarize(g)
        tuju, kurir = head.get("ship_to") or {}, antar.get(head.get("logistics_id")) or {}
        items.append({"no": len(items) + 1, "sj": load["shipment_no"] or "-", "pt": pts.get(head.get("entity_id"), "-"),
                      "pelanggan": head.get("customer_name") or next((m["customer_name"] for m in doc.get("muatan") or [] if m["order_id"] == head["order_id"]), "-"),
                      "pesanan": head.get("order_number") or "-",
                      "tujuan": tuju.get("city") or next((m["kota"] for m in doc.get("muatan") or [] if m["order_id"] == head["order_id"]), "") or "-",
                      "layanan": kurir.get("service_level") or "-", "resi": kurir.get("tracking_no") or "-",
                      "rolls": _rolls_cell(load["qty_rolls"]), "jumlah": load["qty_text"]})
        for p in load["products"]:
            b = per.setdefault((p.get("product_id"), p["unit"]), {"nama": p["product_name"] or "-", "kode": p["sku"] or "-", "rolls": [], "qty": 0.0})
            b["rolls"].append(p["rolls"])
            b["qty"] = round(b["qty"] + float(p["qty"] or 0), 2)
    total: dict = {}
    for (_, unit), b in per.items():
        total[unit] = round(total.get(unit, 0.0) + b["qty"], 2)
    pengangkut = ([{"label": "Ekspedisi", "value": doc.get("courier_name") or "-"}] if ekspedisi else
                  [{"label": "Kendaraan", "value": doc.get("vehicle_plate") or "-"}, {"label": "Sopir", "value": doc.get("driver_name") or "-"}])
    return {
        "title": "Surat Rekap Perjalanan", "number": doc.get("number") or doc["id"], "date": fmt_date(doc.get("tanggal") or doc.get("created_at")),
        "status": None,
        "meta": [*pengangkut, {"label": "Gudang asal", "value": asal or "-"}, {"label": "Perjalanan", "value": perjalanan_service.STATUS.get(doc.get("status"), "-")},
                 {"label": "Catatan", "value": doc.get("catatan") or "-"},
                 *([{"label": "Keterangan", "value": f"{doc['jumlah_lain']} tujuan lain di kendaraan ini tidak ditampilkan"}] if doc.get("jumlah_lain") else []),
                 {"label": "Dicetak", "value": fmt_now(seconds=True)}],
        "columns": [_col("no", "No", "num"), _col("sj", "No. Surat Jalan"), *([_col("pt", "Milik PT")] if len(pts) > 1 else []),
                    _col("pelanggan", "Pelanggan"), _col("pesanan", "Pesanan"), _col("tujuan", "Tujuan"),
                    *([_col("layanan", "Layanan"), _col("resi", "No. Resi")] if ekspedisi else []), _col_rolls(), _col("jumlah", "Jumlah", "num")],
        "items": items,
        "totals": [{"label": "Surat Jalan", "value": str(len(groups))}, {"label": "Pelanggan", "value": str(len({i["pelanggan"] for i in items}))},
                   {"label": "Total Roll", "value": _sum_rolls([r for b in per.values() for r in b["rolls"]]) if per else "0"},
                   {"label": "Total Kuantitas", "value": _unit_text(total), "strong": True}],
        "extra_tables": [{"title": "Total per barang", "columns": [_col("nama", "Barang"), _col("kode", "Kode Brg"), _col_rolls(), _col("jumlah", "Jumlah", "num")],
                          "items": [{"nama": b["nama"], "kode": b["kode"], "rolls": _rolls_cell(_sum_int(b["rolls"])),
                                     "jumlah": f"{fmt_num(b['qty'])} {u}".strip()} for (_, u), b in per.items()]}],
        "notes": "Rekap semua surat jalan yang dibawa kendaraan ini. Barang diserahkan menurut surat jalan masing-masing pelanggan.",
        "signatures": [{"label": "Petugas Gudang", "role": "Gudang", "name": doc.get("created_by") or ""},
                       {"label": "Sopir / Pengangkut", "role": "Sopir", "name": doc.get("driver_name") or doc.get("courier_name") or ""}],
        "_amount": 0,
    }


async def _perjalanan_untuk(p, user):
    from services.perjalanan_service import untuk_pembaca
    return await untuk_pembaca(p, user)


def _sum_int(nilai):
    """Jumlah roll; None bila ada muatan lama yang rollnya tidak tercatat."""
    return None if any(n is None for n in nilai) else sum(nilai)


async def _shipment_head(doc):
    """Kepala muatan (dokumen `shipments` terawal bernomor sama) — sumber kanonik cetak & tanda tangan SJ."""
    from services import shipment_load_service as sls
    return (await sls.siblings(doc))[0]


async def _shipment_list_rows(rows, db):
    """Pusat Dokumen — dokumen `shipments` per barang → satu baris per nomor SJ (kepala sesungguhnya, bukan kepala di
    halaman ini saja)."""
    from services import shipment_load_service as sls
    groups = sls.group_rows(rows)
    ors = [{"shipment_no": g["shipment_no"], **({"entity_id": g["entity_id"]} if g.get("entity_id")
                                                 else {"order_id": g.get("order_id")})}
           for g in groups if g.get("shipment_no")]
    heads = {}
    if ors:
        for d in sls.group_docs(await db.shipments.find({"$or": ors}, {
                "_id": 0, "id": 1, "entity_id": 1, "shipment_no": 1, "created_at": 1}).to_list(5000)):
            h = sls.head_of(d)
            heads[sls.load_key(h)] = h["id"]
    names = {o["id"]: o.get("customer_name", "") for o in await db.sales_orders.find(
        {"id": {"$in": list({g.get("order_id") for g in groups if g.get("order_id")})}},
        {"_id": 0, "id": 1, "customer_name": 1}).to_list(len(groups) + 1)}
    out = []
    for g in groups:
        hid = heads.get(sls.load_key(g), g["id"])
        out.append({**g, "id": hid, "number": g["shipment_no"] or g["id"],
                    "customer_name": names.get(g.get("order_id")) or g.get("customer_name") or "",
                    "status": g["stage_label"]})
    return out


async def _transfer_list_rows(rows, db):
    """Pusat Dokumen — nama gudang tujuan tidak tersimpan di dokumen transfer; diambil dari master gudang."""
    from services.handheld_tasks import wh_names
    names = await wh_names([r.get("dest_warehouse_id") for r in rows])
    return [{**r, "to_warehouse_name": r.get("to_warehouse_name") or names.get(r.get("dest_warehouse_id")) or ""}
            for r in rows]


# ── MP-T5a (K-75) — Surat Jalan Kirim Bahan Makloon: satu per pengiriman langkah, memuat daftar roll ─────────
async def resolve_makloon_sj(doc, db):
    from services.makloon_order_service import purpose_text
    prod = doc.get("product") or {}
    items = [{"no": i, "nama": prod.get("name") or "-", "warna": prod.get("color") or "-", "kode": prod.get("sku") or "-",
              "roll": r.get("roll_no") or r.get("roll_id") or "-", "lot": r.get("lot") or "-",
              "jumlah": f"{fmt_num(r.get('length'))} {r.get('unit') or doc.get('unit') or ''}".strip()}
             for i, r in enumerate(doc.get("rolls") or [], 1)]
    src = doc.get("from") or {}
    dari = (f"{src.get('name') or '-'} (mitra, diteruskan langsung)" if src.get("kind") == "mitra"
            else f"{src.get('name') or '-'} (gudang)")
    to = doc.get("to") or {}
    return {
        "title": "Surat Jalan Kirim Bahan Makloon", "number": doc.get("number") or "-",
        "date": fmt_date(doc.get("created_at")), "status": doc.get("kind"),
        "party_to": {"title": "Kepada Yth (mitra makloon)", "name": to.get("name") or "-",
                     "address": teks_alamat(to.get("address")), "phone": to.get("phone", "")},
        "meta": [{"label": "No. SPK Makloon", "value": doc.get("mko_number") or "-"},
                 {"label": "Langkah", "value": f"{doc.get('step_seq')} · {doc.get('stage_label') or '-'}"},
                 {"label": "Dikirim dari", "value": dari},
                 {"label": "Peruntukan", "value": purpose_text(doc.get("purpose") or {})},
                 {"label": "Dicetak", "value": fmt_now(seconds=True)}],
        "columns": [_col("no", "No", "num"), _col("nama", "Nama Kain"), _col("warna", "Warna"), _col("kode", "Kode Brg"),
                    _col("roll", "Roll", "ctr"), _col("lot", "Lot"), _col("jumlah", "Jumlah", "num")],
        "items": items,
        "totals": [{"label": "Total Roll", "value": str(len(items))},
                   {"label": "Total Kuantitas", "value": f"{fmt_num(doc.get('total_qty'))} {doc.get('unit') or ''}".strip(),
                    "strong": True}],
        "notes": "Barang dikirim untuk diproses mitra sesuai SPK. Mohon periksa jumlah roll & panjang saat menerima.",
        "signatures": [{"label": "Penerima", "role": "Mitra makloon / kurir", "name": ""},
                       {"label": "Pengirim", "role": "Gudang" if src.get("kind") != "mitra" else "Mitra pengirim", "name": ""},
                       {"label": "Dibuat Oleh", "role": "MD / Gudang", "name": doc.get("created_by", "")}],
        "_amount": 0,
    }


# ── Daftar Put-Away — dari purchase_orders (barang diterima → penempatan bin) ─
async def _roll_diterima(db, doc, rows: list) -> list:
    """Roll yang benar-benar lahir dari penerimaan PO ini beserta rak yang ditetapkan. Catatan pindai penerimaan tidak
    menyimpan rak (kolom "Bin Tujuan" dulu selalu "-") dan bisa lebih banyak dari roll yang jadi. Potongan sesudahnya
    (`parent_roll_id`) bukan roll penerimaan."""
    nama = {it.get("product_id"): it for it in doc.get("items") or []}
    gudang = {r.get("warehouse_id"): r["warehouse_name"] for r in rows if r.get("warehouse_name")}
    out = [{"roll_id": x["id"], "roll_no": x.get("roll_no") or x["id"], "lot": x.get("dye_lot") or x.get("lot") or "-",
            "bin_id": x.get("bin_id") or "-", "warehouse_id": x.get("warehouse_id") or "",
            "warehouse_name": gudang.get(x.get("warehouse_id")) or "", "product_id": x.get("product_id"),
            "sku": (nama.get(x.get("product_id")) or {}).get("sku", ""),
            "product_name": (nama.get(x.get("product_id")) or {}).get("product_name", ""),
            "qty": float(x.get("length_initial") or x.get("length_remaining") or 0), "unit": x.get("unit") or ""}
           async for x in db.inventory_rolls.find(
               {"po_id": doc.get("id"), "parent_roll_id": {"$in": [None, ""]}},
               {"_id": 0, "id": 1, "roll_no": 1, "lot": 1, "dye_lot": 1, "bin_id": 1, "warehouse_id": 1, "product_id": 1,
                "length_initial": 1, "length_remaining": 1, "unit": 1}).sort([("roll_no", 1)])]
    return await _beri_nama_rak(db, out)


async def resolve_put_away(doc, db):
    rows, _ = await _wms_scan_rows(db, {"po_id": doc.get("id")}, "inbound")
    # Tugas terima yang belum memindai apa pun bukan barang yang bisa ditempatkan (dulu tercetak satu baris "0 yard").
    rows = await _roll_diterima(db, doc, rows) or [r for r in rows if r["roll_id"] != "-"]
    items = [{"no": i, "sku": r["sku"], "desc": r["product_name"], "roll": r["roll_no"],
              "lot": r["lot"], "bin": r["bin_id"], "qty": f"{fmt_num(r['qty'])} {r['unit']}"}
             for i, r in enumerate(rows, 1)]
    wh = next((r["warehouse_name"] for r in rows if r["warehouse_name"]), "-")
    total = _sum_by_unit([(r["qty"], r["unit"]) for r in rows])
    return {
        "title": "Daftar Put-Away (Penempatan Barang)", "number": doc.get("po_number"),
        "date": fmt_date(doc.get("created_at")), "status": doc.get("status"),
        "meta": [{"label": "No. Pesanan Pembelian", "value": doc.get("po_number", "-")},
                 {"label": "Supplier", "value": doc.get("supplier_name", "-")},
                 {"label": "Gudang", "value": wh},
                 {"label": "Dicetak", "value": fmt_now()}],
        "columns": [_col("no", "No", "num"), _col("sku", "SKU"), _col("desc", "Nama Barang"),
                    _col("roll", "Roll ID", "ctr"), _col("lot", "Lot", "ctr"),
                    _col("bin", "Bin Tujuan", "ctr"), _col("qty", "Qty", "num")],
        "items": items,
        "totals": [{"label": "Jumlah Roll", "value": str(len(rows))},
                   {"label": "Total Kuantitas", "value": total, "strong": True}],
        "notes": "Tempatkan setiap roll ke bin tujuan lalu scan konfirmasi lokasi." if items else "⚠ Belum ada barang diterima (inbound) untuk PO ini.",
        "signatures": [{"label": "Ditempatkan", "role": "Petugas Put-Away", "name": ""},
                       {"label": "Diperiksa", "role": "Supervisor Gudang", "name": ""}],
        "_amount": 0,
    }


# ── Bukti Terima Barang / Goods Receipt Note (GRN) — dari purchase_orders ────
async def resolve_goods_receipt(doc, db):
    rows, _ = await _wms_scan_rows(db, {"po_id": doc.get("id")}, "inbound")
    # Jumlah roll = roll yang lahir dari penerimaan (`received_rolls`), sama dengan tabel di bawahnya; hitungan pindai
    # hanya untuk PO lama yang belum mencatatnya.
    jadi = [it.get("received_rolls") for it in doc.get("items", []) if it.get("received_rolls") is not None]
    total_rolls = sum(int(n) for n in jadi) if jadi else len([r for r in rows if r["roll_id"] != "-"])
    sudah_terima = any(float(it.get("received_qty") or 0) > 0 for it in doc.get("items", []))
    items = []
    for i, it in enumerate(doc.get("items", []), 1):
        ordered = float(it.get("quantity") or 0)
        received = float(it.get("received_qty") or 0)
        items.append({"no": i, "sku": it.get("sku", ""), "desc": it.get("product_name", ""),
                      "rolls_ord": _rolls_cell(it.get("qty_rolls")),
                      "ordered": f"{fmt_num(ordered)}",
                      "rolls_rcv": _rolls_cell(it.get("received_rolls")),
                      "received": f"{fmt_num(received)}",
                      "diff": f"{fmt_num((received - ordered))}", "unit": it.get("unit", "")})
    total_ord = _sum_by_unit([(float(it.get("quantity") or 0), it.get("unit", "")) for it in doc.get("items", [])])
    total_rcv = _sum_by_unit([(float(it.get("received_qty") or 0), it.get("unit", "")) for it in doc.get("items", [])])
    wh = next((r["warehouse_name"] for r in rows if r["warehouse_name"]), "-")
    return {
        "title": "Bukti Terima Barang (GRN)", "number": doc.get("po_number"),
        # Tanggal bukti = tanggal barang diterima. Dulu tanggal PO dibuat (`completed_at` tidak pernah ditulis).
        "date": fmt_date(doc.get("last_received_at") or doc.get("completed_at") or doc.get("created_at")),
        "status": doc.get("status"),
        "party_to": {"title": "Dari Supplier", "name": doc.get("supplier_name"),
                     "phone": doc.get("supplier_contact", "")},
        "meta": [{"label": "No. Pesanan Pembelian", "value": doc.get("po_number", "-")},
                 {"label": "Gudang Penerima", "value": wh},
                 {"label": "Total Roll Diterima", "value": str(total_rolls)},
                 {"label": "Dicetak", "value": fmt_now()}],
        "columns": [_col("no", "No", "num"), _col("sku", "SKU"), _col("desc", "Nama Barang"),
                    _col("rolls_ord", "Roll Dipesan", "num"), _col("ordered", "Dipesan", "num"),
                    _col("rolls_rcv", "Roll Diterima", "num"), _col("received", "Diterima", "num"),
                    _col("diff", "Selisih", "num"), _col("unit", "Satuan", "ctr")],
        "items": items,
        "totals": [{"label": "Roll Dipesan",
                    "value": _sum_rolls([it.get("qty_rolls") for it in doc.get("items", [])])},
                   {"label": "Total Dipesan", "value": total_ord},
                   {"label": "Roll Diterima",
                    "value": _sum_rolls([it.get("received_rolls") for it in doc.get("items", [])])},
                   {"label": "Total Diterima", "value": total_rcv, "strong": True}],
        "notes": doc.get("notes") or ("Barang telah diterima dan diperiksa sesuai jumlah di atas." if sudah_terima
                                      else "⚠ Belum ada barang yang diterima untuk PO ini."),
        "signatures": [{"label": "Diterima", "role": "Gudang", "name": ""},
                       {"label": "Diperiksa", "role": "QC", "name": ""},
                       {"label": "Pengirim", "role": "Supplier/Ekspedisi", "name": ""}],
        "_amount": 0,
    }


# ── Kedatangan Barang (GRN baru) — dari goods_receipts ───────────────────────
# UAT 24 Okt (P16.2): dulu doc_type `goods_receipt` membaca `purchase_orders` (bukti terima per PO), sehingga
# GRN baru (koleksi `goods_receipts`, jenis jejak `goods_receipt`) tidak bisa dicetak (404) dan tautan jejak
# dari Pusat Dokumen membawa id PO ke jejak GRN. Bukti terima per PO kini doc_type `po_receipt`.
async def resolve_grn(doc, db):
    wh = await db.warehouses.find_one({"id": doc.get("warehouse_id")}, {"_id": 0, "name": 1}) if doc.get("warehouse_id") else None
    dn = doc.get("dn") or {}
    items = []
    lines = [ln for ln in doc.get("lines") or [] if not ln.get("is_non_stock")]
    for ln in lines:
        tgt, dec, cnt, rc = ln.get("target") or {}, ln.get("declared") or {}, ln.get("counted") or {}, ln.get("recon") or {}
        unit = tgt.get("unit") or dec.get("unit") or ""
        items.append({"no": ln.get("line_no"), "sku": tgt.get("sku") or (ln.get("read") or {}).get("item_code", ""),
                      "desc": tgt.get("product_name") or (ln.get("read") or {}).get("description", ""),
                      "ref": tgt.get("po_number") or (ln.get("read") or {}).get("po_ref", ""),
                      "rolls_dn": _rolls_cell(dec.get("rolls")), "qty_dn": f"{fmt_num(float(dec.get('qty') or 0))}",
                      "rolls_cnt": _rolls_cell(cnt.get("rolls")), "qty_cnt": f"{fmt_num(float(cnt.get('qty') or 0))}",
                      "diff": f"{fmt_num(float(rc.get('diff_qty') or 0))}" if rc else "-", "unit": unit})
    discs = [d for d in doc.get("discrepancies") or [] if not d.get("superseded")]
    note = "; ".join(f"Baris {d.get('line_no')}: {d.get('detail', '')}"
                     + (f" — {(d.get('resolution') or {}).get('action')}" if d.get("resolution") else "") for d in discs)
    return {
        "title": "Bukti Kedatangan Barang (GRN)", "number": doc.get("number"),
        "date": fmt_date(doc.get("closed_at") or doc.get("created_at")), "status": doc.get("status"),
        "party_to": {"title": "Dari", "name": doc.get("partner_name", "")},
        "meta": [{"label": "No. Surat Jalan", "value": dn.get("number") or "-"},
                 {"label": "Rujukan", "value": ", ".join(dn.get("po_refs") or []) or "-"},
                 {"label": "Gudang Penerima", "value": (wh or {}).get("name", "-")},
                 {"label": "Dicetak", "value": fmt_now()}],
        "columns": [_col("no", "No", "num"), _col("sku", "SKU"), _col("desc", "Nama Barang"), _col("ref", "PO / SPK"),
                    _col("rolls_dn", "Roll SJ", "num"), _col("qty_dn", "Qty SJ", "num"),
                    _col("rolls_cnt", "Roll Dihitung", "num"), _col("qty_cnt", "Qty Dihitung", "num"),
                    _col("diff", "Selisih", "num"), _col("unit", "Satuan", "ctr")],
        "items": items,
        "totals": [{"label": "Total SJ", "value": _sum_by_unit([(float((ln.get("declared") or {}).get("qty") or 0),
                                                                   (ln.get("target") or {}).get("unit", "")) for ln in lines])},
                   {"label": "Total Dihitung", "strong": True,
                    "value": _sum_by_unit([(float((ln.get("counted") or {}).get("qty") or 0),
                                            (ln.get("target") or {}).get("unit", "")) for ln in lines])}],
        "notes": note or "Barang diterima sesuai hitungan fisik di atas.",
        "signatures": [{"label": "Diterima", "role": "Gudang", "name": _nama_orang(doc.get("counted_by"))},
                       {"label": "Diperiksa", "role": "Admin Gudang", "name": _nama_orang(doc.get("closed_by"))},
                       {"label": "Pengirim", "role": "Supplier/Ekspedisi", "name": ""}],
        "_amount": 0,
    }


# ── Purchase Requisition (PR) — dari purchase_requisitions ───────────────────
async def resolve_purchase_requisition(doc, db):
    items = []
    for i, it in enumerate(doc.get("items", []), 1):
        items.append({"no": i, "sku": it.get("sku", ""), "desc": it.get("product_name", it.get("description", "")),
                      "rolls": _rolls_cell(it.get("qty_rolls")),
                      "qty": f"{fmt_num(it.get('quantity', 0))} {it.get('unit', '')}",
                      "price": fmt_rp(it.get("est_price")), "total": fmt_rp(it.get("subtotal"))})
    return {
        "title": "Permintaan Pembelian", "number": doc.get("number"),
        "date": fmt_date(doc.get("created_at")), "status": doc.get("status") or doc.get("approval_status"),
        "meta": [{"label": "Gudang", "value": doc.get("warehouse_name", "-")},
                 {"label": "Supplier Disarankan", "value": doc.get("preferred_supplier_name", "-")},
                 {"label": "Alasan", "value": doc.get("reason", "-")},
                 {"label": "Dibuat oleh", "value": doc.get("created_by", "-")}],
        "columns": [_col("no", "No", "num"), _col("sku", "SKU"), _col("desc", "Nama Barang"),
                    _col_rolls(), _col("qty", "Jumlah", "num"),
                    _col("price", "Est. Harga", "num"), _col("total", "Estimasi", "num")],
        "items": items,
        "totals": [{"label": "Total Estimasi", "value": fmt_rp(doc.get("total_est_amount")), "strong": True}],
        "terbilang": terbilang(doc.get("total_est_amount")), "notes": doc.get("notes"),
        "signatures": [{"label": "Diajukan", "role": "Requester", "name": doc.get("created_by")},
                       {"label": "Disetujui", "role": "Manager", "name": doc.get("approved_by") or ""}],
        "_amount": doc.get("total_est_amount"),
    }


# ── Invoice Komersial — dari sales_orders ────────────────────────────────────
async def _invoice_due_lines(doc, db):
    """Pelatihan 18 Nov (audit dokumen cetak) — Faktur Komersial dulu tanpa jatuh tempo, terbayar, dan sisa. Baris
    tagihan TERBUKA pesanan dari sumber yang sama dengan Umur Piutang & Reminder Penagihan (`report_basis.baris_tagihan`:
    per surat jalan / cicilan, jatuh tempo = tanggal kirim + termin). `None` = tidak bisa dihitung (tanpa db, pelanggan
    tidak ada, galat) → faktur dicetak seperti dulu; `[]` = tidak ada sisa (lunas)."""
    if db is None or not doc.get("id") or not doc.get("customer_id"):
        return None
    try:
        from services import report_basis as rb
        if not rb.pesanan_piutang(doc):   # pesanan tunai / batal: tidak berpiutang → jangan dicetak "Lunas"
            return None
        cust = await db.customers.find_one({"id": doc["customer_id"]}, {"_id": 0})
        if not cust:
            return None
        return (await rb.baris_tagihan([doc], {cust["id"]: cust}, per=None)).get(doc["id"], [])
    except Exception:  # noqa: BLE001 — faktur tetap terbit tanpa blok jatuh tempo
        return None


async def resolve_invoice(doc, db):
    items = []
    for i, it in enumerate(doc.get("items", []), 1):
        items.append({"no": i, "sku": it.get("sku", ""), "desc": it.get("product_name", ""),
                      "rolls": _rolls_cell(it.get("qty_rolls")),
                      "qty": f"{fmt_num(it.get('quantity', 0))} {it.get('unit', '')}",
                      "price": fmt_rp(it.get("price")), "disc": f"{fmt_num(it.get('discount_percent', 0))}%",
                      "total": fmt_rp(it.get("line_total", it.get("subtotal")))})
    grand = doc.get("grand_total", doc.get("total_amount"))
    totals = _total_rows(doc, grand=grand)   # K-03 — DPP · [DPP nilai lain] · PPN · Total (termasuk PPN)
    # G4-A — ongkir yang ditagihkan sebelum fakturnya terbit menjadi baris faktur ini, bukan nota tersendiri
    ongkir = [x for x in doc.get("extra_billing_lines") or [] if x.get("jenis") == "ongkir" and x.get("di_faktur")]
    if ongkir:
        totals += [{"label": x.get("description") or "Ongkos kirim", "value": fmt_rp(x.get("gross"))} for x in ongkir]
        grand = round(_num(grand) + sum(_num(x.get("gross")) for x in ongkir), 2)
        totals.append({"label": "Total tagihan", "value": fmt_rp(grand), "strong": True})
    tagihan = await _invoice_due_lines(doc, db)
    meta_due, extra = [], []
    if tagihan is not None:
        paid = _num(doc.get("paid_total"))
        sisa = round(sum(_num(r.get("sisa")) for r in tagihan), 2)
        totals += [{"label": "Sudah dibayar", "value": fmt_rp(paid)}, {"label": "Sisa tagihan", "value": fmt_rp(sisa)}]
        due = sorted(r["jatuh_tempo"] for r in tagihan if r.get("jatuh_tempo"))
        meta_due = [{"label": "Jatuh Tempo", "value": fmt_date(due[0]) if due else ("Lunas" if sisa <= 0.01 else "-")}]
        if tagihan:
            extra = [{"title": "Jatuh Tempo & Sisa Tagihan",
                      "columns": [_col("tagihan", "Tagihan"), _col("jt", "Jatuh Tempo", "ctr"),
                                  _col("nilai", "Nilai", "num"), _col("bayar", "Sudah Dibayar", "num"),
                                  _col("sisa", "Sisa", "num")],
                      "items": [{"tagihan": r.get("label") or r.get("ref_number") or "-",
                                 "jt": fmt_date(r.get("jatuh_tempo")) or "belum dikirim",
                                 "nilai": fmt_rp(r.get("nilai")), "bayar": fmt_rp(r.get("terbayar")),
                                 "sisa": fmt_rp(r.get("sisa"))} for r in tagihan]}]
    return {
        "title": "Faktur", "number": (doc.get("number") or "").replace("SO-", "INV-"),
        "date": fmt_date(doc.get("created_at")), "status": doc.get("payment_status") or doc.get("status"),
        "party_to": await _pihak_pesanan("Tagihan Kepada", doc, db, doc.get("customer_name"), tagih=True),
        "meta": [{"label": "No. Pesanan Penjualan", "value": doc.get("number", "-")},
                 {"label": "Termin Bayar", "value": doc.get("payment_term_name", "-")},
                 *meta_due,
                 {"label": "Status Bayar", "value": doc.get("payment_status", "-")},
                 {"label": "Dicetak", "value": fmt_date(datetime.now(_WIB).isoformat())}],
        "columns": [_col("no", "No", "num"), _col("sku", "SKU"), _col("desc", "Produk"),
                    _col_rolls(), _col("qty", "Jumlah", "num"), _col("price", "Harga", "num"),
                    _col("disc", "Disc", "num"), _col("total", "Subtotal", "num")],
        "items": items, "totals": totals, "terbilang": terbilang(grand), "notes": doc.get("notes"),
        "extra_tables": extra,
        "signatures": [{"label": "Hormat Kami", "role": "Finance", "name": ""},
                       {"label": "Diterima", "role": "Customer", "name": ""}],
        "_amount": grand,
        **(await _payment_instruction(doc)),   # PM-T2
    }


# ── Faktur Pajak — dari tax_invoices ─────────────────────────────────────────
async def resolve_tax_invoice(doc, db):
    items = []
    is_retur = doc.get("doc_kind") == "retur"
    for i, it in enumerate(doc.get("items", []), 1):
        # Dokumen pajak retur hanya mencatat nilai baris (harga satuan 0) → harga = nilai ÷ jumlah, bukan "Rp 0".
        harga, qty = _num(it.get("price")), _num(it.get("quantity"))
        if not harga and qty:
            harga = _num(it.get("line_total", it.get("subtotal"))) / qty
        items.append({"no": i, "sku": it.get("sku", ""), "desc": it.get("product_name", ""),
                      "rolls": _rolls_cell(it.get("qty_rolls")),
                      "qty": f"{fmt_num(it.get('quantity', 0))} {it.get('unit', '')}",
                      "price": fmt_rp(harga), "total": fmt_rp(it.get("line_total", it.get("subtotal")))})
    grand = doc.get("grand_total", doc.get("total_amount"))
    # FASE P2 — faktur pajak INTERNAL antar-PT (G-6): beri judul & catatan tegas supaya
    # tidak tertukar dengan Faktur Pajak DJP resmi (nomor internal, bukan NSFP Coretax).
    is_internal = bool(doc.get("is_internal"))
    title = ("Dokumen Pajak Retur" if is_retur else
             "Faktur Pajak Internal (Antar-PT)" if is_internal else "Faktur Pajak")
    meta = [{"label": "NSFP", "value": doc.get("nsfp") or ("— (internal, tanpa NSFP)" if is_internal else "(belum diisi)")},
            {"label": "Kode Transaksi", "value": doc.get("kode_transaksi", "-")},
            {"label": "Penjual", "value": f"{doc.get('seller_name', '-')} · NPWP {doc.get('seller_npwp', '-')}"},
            {"label": "No. Referensi SO", "value": doc.get("order_number") or "-"}]
    if is_retur:   # sama dengan cetakan resmi (`tax_invoice_service`): atas nota kredit mana, faktur asal mana
        meta += [{"label": "Atas Nota Kredit", "value": doc.get("credit_note_number") or "-"},
                 {"label": "Faktur Asal", "value": doc.get("ref_tax_invoice_number") or "-"}]
    if is_internal:
        meta.insert(0, {"label": "Jenis", "value": "INTERNAL antar-PT · BUKAN Faktur Pajak DJP"})
    _notes = doc.get("notes")
    if is_internal:
        _internal_note = ("Dokumen INTERNAL untuk pencatatan PPN antar-PT dalam satu grup. "
                          "BUKAN Faktur Pajak resmi DJP/Coretax — nomor seri resmi (NSFP) "
                          "ditambahkan terpisah bila diperlukan.")
        _notes = f"{_notes}\n{_internal_note}" if _notes else _internal_note
    return {
        "title": title, "number": doc.get("number"),
        "date": fmt_date(doc.get("faktur_date") or doc.get("created_at")), "status": doc.get("status"),
        "watermark": ("INTERNAL" if is_internal else None),
        "party_to": {"title": "Pembeli", "name": doc.get("customer_name"),
                     "address": doc.get("customer_address", ""),
                     "phone": ("NPWP " + doc.get("customer_npwp")) if doc.get("customer_npwp") else "NPWP: -"},
        "meta": meta,
        "columns": [_col("no", "No", "num"), _col("sku", "SKU"), _col("desc", "Nama BKP/JKP"),
                    _col_rolls(), _col("qty", "Jumlah", "num"),
                    _col("price", "Harga", "num"), _col("total", "Total", "num")],
        "items": items,
        # K-03 — sama dengan Faktur/SO/PO: DPP · [DPP nilai lain (11/12)] · PPN · Total (termasuk PPN).
        "totals": _total_rows(doc, grand=grand, default_rate=12),
        "terbilang": terbilang(grand), "notes": _notes,
        "signatures": [{"label": "Penjual / PKP", "role": doc.get("seller_name", ""), "name": doc.get("created_by", "")}],
        "_amount": grand,
    }


# ── Permintaan Penawaran (RFQ) — dari rfqs ───────────────────────────────────
async def resolve_rfq(doc, db):
    items = [{"no": i, "sku": it.get("sku", ""), "desc": it.get("product_name", it.get("description", "")),
              "rolls": _rolls_cell(it.get("qty_rolls")),
              "qty": f"{fmt_num(it.get('quantity', 0))} {it.get('unit', '')}"}
             for i, it in enumerate(doc.get("items", []), 1)]
    # Satu lembar RFQ dikirim ke semua pemasok yang diundang: nama hanya dicetak bila pemasoknya satu, supaya pemasok
    # tidak membaca siapa saingannya. Dulu kolom namanya salah dan selalu tercetak "-".
    undangan = [x.get("supplier_name") or x.get("name") for x in doc.get("suppliers") or []]
    sup = doc.get("supplier_name") or (undangan[0] if len(undangan) == 1 else
                                       f"{len(undangan)} pemasok yang diundang" if undangan else "-")
    return {
        "title": "Permintaan Penawaran (RFQ)", "number": doc.get("number") or doc.get("rfq_number"),
        "date": fmt_date(doc.get("created_at")), "status": doc.get("status"),
        "party_to": {"title": "Kepada Supplier", "name": sup},
        "meta": [{"label": "Batas Penawaran", "value": fmt_date(doc.get("deadline") or doc.get("due_date"))},
                 {"label": "Dibuat oleh", "value": doc.get("created_by", "-")}],
        "columns": [_col("no", "No", "num"), _col("sku", "SKU"), _col("desc", "Nama Barang"),
                    _col_rolls(), _col("qty", "Jumlah", "num")],
        "items": items, "notes": doc.get("notes") or "Mohon kirimkan penawaran harga terbaik beserta ketersediaan stok.",
        "signatures": [{"label": "Dibuat", "role": "Purchasing", "name": doc.get("created_by")},
                       {"label": "Disetujui", "role": "Manager", "name": ""}],
        "_amount": 0,
    }


# ── Voucher Biaya Masuk (landed cost) — dari landed_cost_vouchers ─────────────
#: Kategori & dasar pembagian biaya masuk → kata yang sama dengan layar Biaya Masuk (`LandedCostCreateModal.jsx`).
_KATEGORI_BIAYA_MASUK = {"freight": "Ongkos angkut", "duty": "Bea masuk", "insurance": "Asuransi",
                         "handling": "Bongkar muat", "other": "Lainnya"}
_DASAR_BIAYA_MASUK = {"value": "Nilai barang", "quantity": "Jumlah barang"}


async def resolve_landed_cost(doc, db):
    """G1-G (SKM-03) — isi = kolom yang benar-benar ditulis `landed_cost_service` (`cost_lines`, `total_cost`,
    `voucher_date`, `po_numbers`, `provider_name`). Dulu dibaca dari kolom yang tidak pernah ditulis: total Rp 0, tanpa
    baris biaya, dan nomor PO berupa kode dalam."""
    basis = doc.get("effective_basis") or doc.get("basis") or ""
    lines = doc.get("cost_lines") or []
    items = [{"no": i, "jenis": _KATEGORI_BIAYA_MASUK.get(c.get("category"), c.get("category") or "Biaya"),
              "desc": c.get("description") or "-", "amount": fmt_rp(c.get("amount"))} for i, c in enumerate(lines, 1)]
    biaya = _num(doc.get("total_cost")) or round(sum(_num(c.get("amount")) for c in lines), 2)
    ppn = _num(doc.get("ppn_amount"))
    total = round(biaya + ppn, 2)   # PP-12 — PPN faktur penyedia ikut dibayar
    meta = [{"label": "PO Terkait", "value": ", ".join(doc.get("po_numbers") or []) or "-"},
            {"label": "Penyedia Jasa", "value": doc.get("provider_name") or "-"},
            {"label": "No. Invoice Penyedia", "value": doc.get("supplier_invoice_no") or "-"},
            {"label": "Jatuh Tempo", "value": fmt_date(doc.get("due_date")) or "-"},
            {"label": "Dibagi Menurut", "value": _DASAR_BIAYA_MASUK.get(basis, basis or "-")},
            {"label": "Dibuat oleh", "value": doc.get("created_by") or "-"}]
    return {
        "title": "Voucher Biaya Masuk", "number": doc.get("voucher_number") or doc.get("number"),
        "date": fmt_date(doc.get("voucher_date") or doc.get("created_at")), "status": doc.get("status"),
        "meta": meta,
        "columns": [_col("no", "No", "num"), _col("jenis", "Jenis Biaya"), _col("desc", "Keterangan"),
                    _col("amount", "Nilai", "num")],
        "items": items,
        "totals": ([{"label": "Biaya dibebankan ke barang", "value": fmt_rp(biaya)}, {"label": "PPN", "value": fmt_rp(ppn)}] if ppn else [])
        + [{"label": "Total Biaya Masuk", "value": fmt_rp(total), "strong": True}],
        "terbilang": terbilang(total), "notes": doc.get("notes"),
        "signatures": [{"label": "Dibuat", "role": "Finance", "name": doc.get("created_by")},
                       {"label": "Disetujui", "role": "Manager", "name": doc.get("approved_by") or ""}],
        "_amount": total,
    }


# ── Nota Retur / Nota Kredit Antar-PT (FASE P2 · G-6b) ───────────────────────
async def resolve_interco_return(doc, db):
    """Dokumen kembar retur antar-PT (satu koleksi `interco_returns`, dibedakan `role`):

    * role="returner" → **Nota Retur Antar-PT** — diterbitkan PT PEMBELI yang
      mengembalikan barang, ditujukan ke PT PENJUAL asal.
    * role="receiver" → **Nota Kredit Antar-PT** — diterbitkan PT PENJUAL asal
      sebagai pengurang piutang antar-PT, ditujukan ke PT PEMBELI.

    Keduanya INTERNAL dalam satu grup (BUKAN dokumen pajak DJP) — diberi watermark
    "ANTAR-PT" agar tidak tertukar dengan nota retur pelanggan/supplier biasa.
    """
    is_returner = doc.get("role") == "returner"
    seller = doc.get("seller_entity_name") or "-"
    buyer = doc.get("buyer_entity_name") or "-"
    if is_returner:
        title = "Nota Retur Antar-PT"
        issuer, party_title, party_name = buyer, "Kepada Yth (PT Penjual Asal)", seller
        made_role = "PT Pembeli (Pengirim Retur)"
    else:
        title = "Nota Kredit Antar-PT"
        issuer, party_title, party_name = seller, "Kepada Yth (PT Pembeli)", buyer
        made_role = "PT Penjual (Penerbit Nota Kredit)"

    items = []
    for i, it in enumerate(doc.get("items", []), 1):
        items.append({
            "no": i, "sku": it.get("sku", ""), "desc": it.get("product_name", ""),
            "rolls": _rolls_cell(it.get("qty_rolls")),
            "qty": f"{fmt_num(it.get('quantity', 0))} {it.get('unit', '')}",
            "price": fmt_rp(it.get("unit_price", it.get("price"))),
            "total": fmt_rp(it.get("line_subtotal", it.get("subtotal"))),
        })
    totals = [{"label": "Subtotal (DPP)", "value": fmt_rp(doc.get("subtotal"))}]
    if doc.get("tax_apply"):
        totals.append({"label": f"PPN {fmt_num(doc.get('tax_rate', 11))}%", "value": fmt_rp(doc.get("tax_amount"))})
    grand = doc.get("grand_total")
    totals.append({"label": "Total Nilai Retur", "value": fmt_rp(grand), "strong": True})

    _notes = doc.get("notes")
    _base = ("Dokumen INTERNAL antar-PT dalam satu grup — pengurang saldo antar-PT "
             "(IC-AR/IC-AP). BUKAN Nota Retur/Kredit pajak resmi DJP.")
    _notes = f"{_notes}\n{_base}" if _notes else _base
    return {
        "title": title, "number": doc.get("number"),
        "date": fmt_date(doc.get("doc_date") or doc.get("created_at")), "status": doc.get("status"),
        "watermark": "ANTAR-PT",
        "party_to": {"title": party_title, "name": party_name},
        "meta": [
            {"label": "Jenis", "value": "INTERNAL Antar-PT · BUKAN dokumen pajak DJP"},
            {"label": "PT Penerbit", "value": issuer},
            {"label": "Transaksi Asal", "value": doc.get("origin_number", "-")},
            {"label": "Dokumen Kembar", "value": doc.get("counterpart_number", "-")},
            {"label": "Surat Jalan Balik", "value": doc.get("warehouse_transfer_code", "-")},
            {"label": "Alasan Retur", "value": doc.get("reason", "-")},
        ],
        "columns": [_col("no", "No", "num"), _col("sku", "SKU"), _col("desc", "Produk"),
                    _col_rolls("Roll Retur"), _col("qty", "Jumlah Retur", "num"),
                    _col("price", "Harga", "num"), _col("total", "Subtotal", "num")],
        "items": items, "totals": totals,
        "terbilang": terbilang(grand), "notes": _notes,
        "signatures": [
            {"label": "Dibuat", "role": made_role, "name": doc.get("created_by")},
            {"label": "Disetujui", "role": "Manager", "name": doc.get("approved_by")},
            {"label": "Diterima", "role": party_name, "name": ""},
        ],
        "_amount": grand,
    }


# ── FASE I — SPK INSPEKSI & QC (dokumen kerja + hasilnya) ────────────────────
async def resolve_inspection_spk(doc, db):
    """SPK Inspeksi: siapa memeriksa, atas dasar apa, hasil per roll, keputusannya.

    Dicetak sebagai SATU lembar kerja karena begitulah pemilik memakainya: petugas
    membawa lembar ini ke gudang, mengisi kolomnya, lalu lembar yang sama menjadi
    bukti keputusan. Kolom **Roll** berdiri sendiri (keputusan pemilik 2026-08-20)
    supaya bisa dicocokkan dengan hitungan fisik koli.

    Acuan sample ikut dicetak dengan sengaja: tanpa menyebut NAMA sample yang
    di-ACC, kolom "warna sesuai?" hanya berisi pendapat yang tak bisa diperiksa
    ulang oleh siapa pun.
    """
    lines = doc.get("lines") or []
    _color = {"sesuai": "Sesuai", "beda_shade": "Beda shade", "tolak": "Tolak"}
    _hand = {"sesuai": "Sesuai", "beda": "Beda", "tolak": "Tolak"}
    _kind = {"po_receipt": "Inspeksi Penerimaan PO",
             "makloon_output": "Inspeksi Hasil Makloon",
             "return_customer": "Inspeksi Retur Pelanggan",
             "return_supplier": "Inspeksi Retur ke Supplier",
             "replacement": "Inspeksi Barang Pengganti"}
    items = []
    for i, ln in enumerate(lines, 1):
        items.append({
            "no": i,
            "roll_no": ln.get("roll_no") or "—",
            "desc": ln.get("article") or ln.get("sku") or "—",
            "rolls": _rolls_cell(ln.get("qty_rolls")),
            "qty": f"{fmt_num(float(ln.get('quantity') or 0))} {ln.get('unit', '')}".strip(),
            "points": ("—" if ln.get("points_snapshot") in (None, "")
                       else f"{fmt_num(float(ln['points_snapshot']))}"),
            "grade": (f"{ln.get('grade_before') or '—'} → {ln.get('grade_after') or '—'}"
                      if ln.get("grade_after") else (ln.get("grade_before") or "—")),
            "color": _color.get(ln.get("color_result") or "", "—"),
            "handfeel": _hand.get(ln.get("handfeel_result") or "", "—"),
            "note": (("DITAHAN — " + (ln.get("hold_reason") or "")) if ln.get("hold")
                     else (ln.get("remark") or "")),
        })
    party = (doc.get("supplier_name") or doc.get("customer_name") or "")
    party_title = "Supplier" if doc.get("supplier_name") else (
        "Pelanggan" if doc.get("customer_name") else "Pihak")
    summary = doc.get("summary") or {}
    acuan = doc.get("baseline_sample_number") or ""
    if acuan and doc.get("baseline_color"):
        acuan = f"{acuan} · {doc['baseline_color']}"
    return {
        "title": _kind.get(doc.get("kind", ""), "SPK Inspeksi & QC"),
        "number": doc.get("number"),
        "date": fmt_date(doc.get("spk_date") or doc.get("created_at")),
        "status": doc.get("status"),
        "party_to": {"title": party_title, "name": party or "—"},
        "meta": [
            {"label": "Dokumen sumber", "value": doc.get("ref_doc_number") or "—"},
            {"label": "Petugas inspect", "value": doc.get("assigned_name") or "belum ditugaskan"},
            {"label": "Bagian", "value": doc.get("bagian") or "Bagian Inspect"},
            {"label": "Acuan sample (ACC)", "value": acuan or "belum ada sample ACC"},
            {"label": "Total roll", "value": _sum_rolls([ln.get("qty_rolls") for ln in lines])},
            {"label": "Total poin cacat", "value": f"{fmt_num(summary.get('points_total', 0))}"},
            {"label": "Keputusan", "value": doc.get("decision_label") or "belum diputuskan"},
        ],
        "columns": [_col("no", "No", "num"), _col("roll_no", "No. Roll"),
                    _col("desc", "Artikel"), _col_rolls("Roll"),
                    _col("qty", "Jumlah", "num"), _col("points", "Poin", "num"),
                    _col("grade", "Grade"), _col("color", "Warna"),
                    _col("handfeel", "Handfeel"), _col("note", "Catatan")],
        "items": items,
        "notes": (doc.get("reject_reason") or doc.get("remark") or ""),
        "signatures": [
            {"label": "Diperiksa", "role": "Petugas Inspect", "name": doc.get("assigned_name")},
            {"label": "Diputuskan", "role": "Manager", "name": doc.get("decided_by") or ""},
            {"label": "Diterima", "role": "Gudang", "name": ""},
        ],
        "_amount": 0,
    }



# ── Nota Kredit / Nota Debit Penjualan (G3-D) — dari credit_notes ───────────────────────────────────────────────────
_SUMBER_NOTA = {"sales_return": "Retur penjualan", "sales_return_roll": "Retur penjualan (per roll)",
                "amendment": "Amandemen pesanan", "od_item_cancel": "Batal item pesanan khusus",
                "perubahan_pesanan": "Permintaan perubahan pesanan", "ongkir_kirim": "Ongkos kirim"}


async def resolve_credit_note(doc, db):
    """Nota kredit / nota debit penjualan (`credit_notes`, dibedakan `kind`) yang dikirim ke pelanggan. Hanya MEMBACA dokumen
    terbit; nilai (DPP, PPN, total) = yang sudah tertulis di nota, tidak dihitung ulang."""
    debit = doc.get("kind") == "debit_note"
    items = []
    for i, ln in enumerate(doc.get("lines") or [], 1):
        qty = ln.get("quantity", ln.get("qty"))
        desc = ln.get("product_name") or ln.get("description") or ln.get("product_id") or "-"
        ket = ln.get("label") or ln.get("reason") or ln.get("field") or ""
        total = ln.get("line_total", ln.get("net"))
        items.append({"no": i, "desc": desc, "ket": ket or "-",
                      "qty": f"{fmt_num(qty)} {ln.get('unit') or ''}".strip() if qty not in (None, "") else "-",
                      "harga": fmt_rp(ln["unit_price"]) if ln.get("unit_price") not in (None, "") else "-",
                      "total": fmt_rp(total) if total not in (None, "") else "-"})
    net, ppn, gross = _num(doc.get("net_amount")), _num(doc.get("ppn_amount")), _num(doc.get("gross_amount"))
    totals = [{"label": "DPP", "value": fmt_rp(net)}]
    if ppn > 0:
        totals.append({"label": "PPN", "value": fmt_rp(ppn)})
    totals.append({"label": "Total Nota Debit" if debit else "Total Nota Kredit", "value": fmt_rp(gross), "strong": True})
    meta = [{"label": "No. Pesanan Penjualan", "value": doc.get("order_number") or "-"},
            {"label": "Sumber", "value": _SUMBER_NOTA.get(doc.get("source"), doc.get("source") or "-")}]
    if doc.get("reason_label"):
        meta.append({"label": "Alasan", "value": doc["reason_label"]})
    if debit and doc.get("due_date"):
        meta.append({"label": "Jatuh Tempo", "value": fmt_date(doc.get("due_date"))})
    meta.append({"label": "Dibuat oleh", "value": doc.get("created_by") or "-"})
    return {
        "title": "Nota Debit" if debit else "Nota Kredit", "number": doc.get("number"),
        "date": fmt_date(doc.get("issued_at") or doc.get("created_at")), "status": doc.get("status"),
        "party_to": {"title": "Kepada Yth (Pelanggan)", "name": doc.get("customer_name")},
        "meta": meta,
        "columns": [_col("no", "No", "num"), _col("desc", "Produk / Uraian"), _col("ket", "Keterangan"),
                    _col("qty", "Jumlah", "num"), _col("harga", "Harga", "num"), _col("total", "Nilai", "num")],
        "items": items, "totals": totals, "terbilang": terbilang(gross), "notes": doc.get("notes"),
        "signatures": [{"label": "Diterbitkan", "role": "Finance", "name": doc.get("created_by")},
                       {"label": "Diterima", "role": "Pelanggan", "name": ""}],
        "_amount": gross,
    }


# ── Nota Denda Keterlambatan (G3-D) — dari penalties ───────────────────────────────────────────────────────────────
async def resolve_penalty(doc, db):
    """Nota denda keterlambatan bayar. Angka denda = yang sudah dihitung & tersimpan (`amount`, `explain[]`); resolver tidak
    menghitung ulang."""
    rows = [("Tagihan", doc.get("line_label") or "-"), ("Jatuh tempo tagihan", fmt_date(doc.get("due_date")) or "-"),
            ("Dasar denda", fmt_rp(doc.get("base_amount"))), ("Hari terlambat", f"{int(_num(doc.get('days_late')))} hari"),
            ("Hari kena denda", f"{int(_num(doc.get('billable_days')))} hari (tenggang {int(_num(doc.get('grace_days')))} hari)"),
            ("Tarif", f"{fmt_num(doc.get('rate_pct_per_month'))}% per bulan")]
    items = [{"no": i, "uraian": k, "nilai": v} for i, (k, v) in enumerate(rows, 1)]
    amount = _num(doc.get("amount"))
    expl = [str(x) for x in (doc.get("explain") or []) if x]
    return {
        "title": "Nota Denda Keterlambatan", "number": doc.get("number"),
        "date": fmt_date(doc.get("created_at")), "status": doc.get("status_label") or doc.get("status"),
        "party_to": {"title": "Kepada Yth (Pelanggan)", "name": doc.get("customer_name")},
        "meta": [{"label": "No. Pesanan Penjualan", "value": doc.get("doc_number") or "-"},
                 {"label": "Rencana Bayar", "value": doc.get("plan_number") or "-"},
                 {"label": "Jatuh Tempo", "value": fmt_date(doc.get("due_date")) or "-"},
                 {"label": "Dibuat oleh", "value": doc.get("created_by") or "-"}],
        "columns": [_col("no", "No", "num"), _col("uraian", "Uraian"), _col("nilai", "Nilai", "num")],
        "items": items,
        "totals": [{"label": "Total Denda", "value": fmt_rp(amount), "strong": True}],
        "terbilang": terbilang(amount), "notes": " ".join(expl) or doc.get("decision_note") or None,
        "signatures": [{"label": "Diterbitkan", "role": "Finance", "name": doc.get("created_by")},
                       {"label": "Diterima", "role": "Pelanggan", "name": ""}],
        "_amount": amount,
    }


# ── Jurnal (G3-D) — dari journal_entries; biasanya dicetak auditor ───────────────────────────────────────────────────
async def resolve_journal_entry(doc, db):
    """Voucher jurnal: baris debit/kredit apa adanya (sudah berimbang saat diposting)."""
    items = [{"no": i, "kode": ln.get("account_code") or "-", "akun": ln.get("account_name") or "-",
              "ket": ln.get("description") or "-",
              "debit": fmt_rp(ln["debit"]) if _num(ln.get("debit")) else "-",
              "kredit": fmt_rp(ln["credit"]) if _num(ln.get("credit")) else "-"}
             for i, ln in enumerate(doc.get("lines") or [], 1)]
    td, tk = _num(doc.get("total_debit")), _num(doc.get("total_credit"))
    return {
        "title": "Voucher Jurnal", "number": doc.get("number"), "date": fmt_date(doc.get("date") or doc.get("created_at")),
        "status": doc.get("status"),
        "meta": [{"label": "Uraian", "value": doc.get("description") or "-"},
                 {"label": "Sumber", "value": doc.get("source_label") or doc.get("source_type") or "-"},
                 {"label": "Dibuat oleh", "value": doc.get("created_by") or "-"}],
        "columns": [_col("no", "No", "num"), _col("kode", "Kode Akun"), _col("akun", "Nama Akun"), _col("ket", "Keterangan"),
                    _col("debit", "Debit", "num"), _col("kredit", "Kredit", "num")],
        "items": items,
        "totals": [{"label": "Total Debit", "value": fmt_rp(td)}, {"label": "Total Kredit", "value": fmt_rp(tk), "strong": True}],
        "notes": None,
        "signatures": [{"label": "Dibuat", "role": "Finance", "name": doc.get("created_by")},
                       {"label": "Diperiksa", "role": "Manager Keuangan", "name": ""},
                       {"label": "Disetujui", "role": "Direksi", "name": ""}],
        "_amount": td,
    }


# ── Pindah Dana antar rekening (G3-D) — dari fund_transfers ──────────────────────────────────────────────────────────
async def resolve_fund_transfer(doc, db):
    nominal, biaya = _num(doc.get("nominal")), _num(doc.get("biaya"))
    items = [{"no": 1, "uraian": "Rekening asal", "nilai": doc.get("rekening_asal_nama") or "-"},
             {"no": 2, "uraian": "Rekening tujuan", "nilai": doc.get("rekening_tujuan_nama") or "-"},
             {"no": 3, "uraian": "Tanggal kirim", "nilai": fmt_date(doc.get("tanggal_kirim")) or "-"},
             {"no": 4, "uraian": "Tanggal terima", "nilai": fmt_date(doc.get("tanggal_terima")) or "-"}]
    totals = [{"label": "Nominal dipindahkan", "value": fmt_rp(nominal), "strong": True}]
    if biaya > 0:
        totals.append({"label": "Biaya bank", "value": fmt_rp(biaya)})
    return {
        "title": "Bukti Pindah Dana", "number": doc.get("number"), "date": fmt_date(doc.get("tanggal_kirim") or doc.get("created_at")),
        "status": doc.get("status"),
        "meta": [{"label": "Dibuat oleh", "value": doc.get("created_by") or "-"}],
        "columns": [_col("no", "No", "num"), _col("uraian", "Uraian"), _col("nilai", "Keterangan")],
        "items": items, "totals": totals, "terbilang": terbilang(nominal), "notes": doc.get("catatan") or None,
        "signatures": [{"label": "Dibuat", "role": "Kasir", "name": doc.get("created_by")},
                       {"label": "Disetujui", "role": "Finance", "name": ""}],
        "_amount": nominal,
    }


# ── Bukti Kas Keluar / Masuk (G5-C BK-1) — dari cash_vouchers ────────────────────────────────────────────────────────
_JENIS_KAS_CETAK = {"kas_kecil": "Kas Kecil", "kas_kasir": "Kas Kasir", "kas_besar": "Kas Besar / Bank"}


async def resolve_cash_voucher(doc, db):
    """BKK/BKM: satu baris per transaksi kas (tanggal, nomor kas, uraian, akun lawan dari jurnal kasnya, nominal).
    Kas yang batal sesudah masuk bukti ditandai di uraian (bukti tidak menjurnal; kertasnya tetap utuh). G5-C R1 (T5 M4)
    — Total & terbilang hanya kas yang hidup; kas batal ditulis di baris total tersendiri "(tidak dihitung)"."""
    from services import cash_voucher_service as cvs
    r = await cvs.rincian(doc["id"])
    keluar = r.get("direction") == "out"
    items = []
    for i, it in enumerate(r.get("items") or [], 1):
        lawan = ", ".join(f"{a['code']} {a.get('name') or ''}".strip() for a in it.get("akun_lawan") or []) or "-"
        uraian = it.get("description") or it.get("category") or "-"
        if it.get("kas_batal"):
            uraian = f"{uraian} (transaksi kas dibatalkan)"
        items.append({"no": i, "tgl": fmt_date(it.get("txn_date")) or "-", "kas": it.get("number") or "-",
                      "uraian": uraian, "akun": lawan, "nilai": fmt_rp(it.get("amount"))})
    batal = sum(_num(it.get("amount")) for it in r.get("items") or [] if it.get("kas_batal"))
    total = round(sum(_num(it.get("amount")) for it in r.get("items") or [] if not it.get("kas_batal")), 2)
    totals = [{"label": "Total", "value": fmt_rp(total), "strong": True}]
    if batal:
        totals.append({"label": "Transaksi kas batal (tidak dihitung)", "value": fmt_rp(batal)})
    return {
        "title": r.get("judul") or ("Bukti Kas Keluar" if keluar else "Bukti Kas Masuk"), "number": r.get("number"),
        "date": fmt_date(r.get("tanggal") or r.get("created_at")), "status": r.get("status"),
        "meta": [{"label": "Rekening", "value": r.get("account_name") or "-"},
                 {"label": "Jenis kas", "value": _JENIS_KAS_CETAK.get(r.get("cash_type") or "", "-")},
                 {"label": "Jumlah transaksi", "value": str(len(items))},
                 {"label": "Dibuat oleh", "value": r.get("dibuat_oleh") or "-"}],
        "columns": [_col("no", "No", "num"), _col("tgl", "Tanggal", "ctr"), _col("kas", "No. Transaksi"),
                    _col("uraian", "Uraian"), _col("akun", "Akun"), _col("nilai", "Nominal", "num")],
        "items": items, "totals": totals,
        "terbilang": terbilang(total), "notes": r.get("alasan_batal") or None,
        "signatures": [{"label": "Dibuat", "role": "Kasir", "name": r.get("dibuat_oleh")},
                       {"label": "Diperiksa", "role": "Finance", "name": ""},
                       {"label": "Disetujui", "role": "Pimpinan", "name": ""},
                       {"label": "Diterima oleh" if keluar else "Disetor oleh", "role": "", "name": ""}],
        "_amount": total,
    }


async def _cash_voucher_rows_out(rows, db):
    """Pusat Dokumen jenis BKK: hanya bukti arah keluar (BKK & BKM satu koleksi)."""
    return [r for r in rows if r.get("direction") == "out"]


async def _cash_voucher_rows_in(rows, db):
    return [r for r in rows if r.get("direction") == "in"]


# ── Rencana Pembayaran (G3-D) — dari payment_plans ───────────────────────────────────────────────────────────────────
async def resolve_payment_plan(doc, db):
    items = [{"no": ln.get("seq") or i, "label": ln.get("label") or "-", "jt": fmt_date(ln.get("due_date")) or "-",
              "nilai": fmt_rp(ln.get("amount")), "status": status_label(ln.get("status"), payment=True) or "-"}
             for i, ln in enumerate(doc.get("lines") or [], 1)]
    total = _num(doc.get("total_amount"))
    return {
        # Jadwal yang lahir otomatis dari termin tidak bernomor sendiri (`number` "") — dulu tercetak "No." kosong.
        "title": "Rencana Pembayaran", "number": doc.get("number") or f"Jadwal tagihan {doc.get('doc_number') or '-'}",
        "date": fmt_date(doc.get("created_at")),
        "status": doc.get("status"),
        "party_to": {"title": "Pelanggan", "name": doc.get("customer_name")},
        "meta": [{"label": "No. Pesanan Penjualan", "value": doc.get("doc_number") or "-"},
                 {"label": "Skema", "value": doc.get("mode_label") or doc.get("mode") or "-"},
                 {"label": "Dibuat oleh", "value": doc.get("created_by") or "-"}],
        "columns": [_col("no", "No", "num"), _col("label", "Tagihan"), _col("jt", "Jatuh Tempo", "ctr"),
                    _col("nilai", "Nilai", "num"), _col("status", "Status", "ctr")],
        "items": items, "totals": [{"label": "Total Rencana", "value": fmt_rp(total), "strong": True}],
        "terbilang": terbilang(total), "notes": doc.get("note") or doc.get("notes") or None,
        "signatures": [{"label": "Dibuat", "role": "Finance", "name": doc.get("created_by")},
                       {"label": "Disetujui", "role": "Pelanggan", "name": ""}],
        "_amount": total,
    }


# ─── KODE (R-10, P-4) — dokumen untuk PELANGGAN: kode produk format baru tersamar ──────────────────────────────────────
#: Segmen kode yang disamarkan di dokumen pelanggan = tampilan sales (asal •, pemasok •••, grade selalu -••), SIAPA PUN
#: pencetaknya (admin sales pun mencetak versi pelanggan). Pemasok bukan untuk sales/pelanggan.
KODE_TERSEMBUNYI_PELANGGAN = frozenset({"origin", "supplier", "grade"})
#: Jenis dokumen yang diserahkan ke pelanggan/penerima luar: penawaran, SO, faktur komersial & pajak, surat jalan (+ lampiran
#: daftar kemasan) termasuk SJ Barang Keluar Manual, rekap pengiriman, retur & nota kredit/denda, kwitansi, rencana bayar,
#: pesanan khusus. Dokumen internal & ke pemasok (PO, GRN, bukti terima PO, transfer, picking, put-away, opname, SPK
#: makloon, label roll) TIDAK di sini → mencetak kode lengkap.
DOKUMEN_PELANGGAN = frozenset({"quotation", "sales_order", "invoice", "tax_invoice", "shipment", "surat_jalan_siap", "manual_issue",
                               "delivery_note", "sales_return", "credit_note", "penalty", "ar_receipt", "payment_plan",
                               "special_order"})


def samarkan_kode_pelanggan(obj):
    """Samarkan SEMUA kode produk format baru di isi cetak (kolom SKU/Kode Brg, lampiran, catatan) dengan
    `KODE_TERSEMBUNYI_PELANGGAN` — penyusun yang sama dengan `kode_produk_service.samarkan_kode`, dipakai pada teks supaya
    kode di dalam kalimat ikut tersamar. Kode format lama TIDAK diubah (perilaku sekarang: disamarkan menurut peran
    pencetak saja, `pdf_service.render_document`)."""
    from services import kode_produk_service as kps
    if isinstance(obj, str):
        return kps.samarkan_teks(obj, KODE_TERSEMBUNYI_PELANGGAN) if "-" in obj else obj
    if isinstance(obj, dict):
        return {k: samarkan_kode_pelanggan(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [samarkan_kode_pelanggan(v) for v in obj]
    return obj


# ─── SSOT Registry ───────────────────────────────────────────────────────────
def _tok(label: str, meta: str, doc: str = "") -> dict:
    """Token naskah milik satu jenis (G3-D): nilai = baris info (`meta`) berlabel `meta` pada dokumen yang tercetak. Tanpa uang.
    ADAPTASI P1b — `doc` (opsional) = jalur field dokumen tercetak (mis. `number`, `party_to.name`) sebagai sumber nilai
    pengganti baris info: dipakai jenis peminjam templat untuk token jenis pemilik templat yang tidak punya baris infonya."""
    return {"label": label, "meta": meta, **({"doc": doc} if doc else {})}


DOC_REGISTRY = {
    "sales_order":     {"label": "Pesanan Penjualan",        "collection": "sales_orders",    "module": "order",          "esignable": True,  "resolver": resolve_sales_order},
    "quotation":       {"label": "Penawaran","collection": "sales_orders",    "module": "order",          "esignable": True,  "resolver": resolve_quotation},
    "purchase_order":  {"label": "Pesanan Pembelian",     "collection": "purchase_orders", "module": "purchase_order", "esignable": True,  "resolver": resolve_purchase_order},
    "vendor_bill":     {"label": "Tagihan Supplier",   "collection": "vendor_bills",    "module": "vendor_bill",    "esignable": True,  "resolver": resolve_vendor_bill},
    "contra_bon":      {"label": "Tanda Terima Kontrabon", "collection": "contra_bons", "module": "contra_bon",     "esignable": True,  "resolver": resolve_contra_bon},
    "ar_receipt":      {"label": "Kwitansi Penerimaan", "collection": "ar_receipts",     "module": "ar_receipt",     "esignable": True,  "resolver": resolve_ar_receipt},
    "sales_return":    {"label": "Nota Retur Jual",    "collection": "sales_returns",   "module": "sales_return",   "esignable": True,  "resolver": resolve_sales_return},
    "purchase_return": {"label": "Nota Retur Beli",    "collection": "purchase_returns","module": "purchase_return","esignable": True,  "resolver": resolve_purchase_return},
    "interco_return":  {"label": "Nota Retur / Kredit Antar-PT", "collection": "interco_returns", "module": "interco", "esignable": True,  "resolver": resolve_interco_return},
    "makloon_spk":     {"label": "SPK Makloon",        "collection": "makloon_orders",  "module": "makloon_order",  "esignable": True,  "resolver": resolve_makloon_spk},
    "makloon_sj":      {"label": "Surat Jalan Kirim Bahan Makloon", "collection": "makloon_shipments", "module": "makloon_order", "esignable": True, "resolver": resolve_makloon_sj},   # MP-T5a
    "special_order":   {"label": "Pesanan Khusus",      "collection": "special_orders",  "module": "order",          "esignable": True,  "resolver": resolve_special_order,
                        "list_rows": _special_order_rows},
    "transfer":        {"label": "Surat Jalan Transfer","collection": "warehouse_transfers","module": "transfer",   "esignable": False, "resolver": resolve_transfer,
                        "list_rows": _transfer_list_rows},
    # G3-A — satu sesi memuat barang beberapa PT: izin lihatnya = layar opname (`aksi_lihat`), isinya disaring per pencetak
    # (`untuk_pembaca`), sama dengan layarnya.
    "cycle_count":     {"label": "Stock Opname",       "collection": "cycle_count_sessions","module": "inventory",  "esignable": False, "resolver": resolve_cycle_count,
                        "aksi_lihat": "cycle_count", "untuk_pembaca": _opname_untuk},
    # ── GAP documents (ditambah 2026-07-21) ──────────────────────────────────
    "picking_list":    {"label": "Surat Pengambilan Barang", "collection": "sales_orders",    "module": "wms",            "esignable": False, "resolver": resolve_picking_list,
                        "untuk_pembaca": _ambil_untuk},
    # G1-E (SJ-1) — "Daftar Kemasan" tingkat SO dicabut: daftar roll kini lampiran tiap Surat Jalan per muatan dan tabel
    # status roll di Rekap. "Surat Jalan Pengiriman" tingkat SO menjadi REKAP PENGIRIMAN (bukan SJ; tidak ditandatangani).
    # G1-fix (Z-I2, keputusan lead) — Rekap = dokumen PELACAKAN pesanan tanpa harga yang ditanyakan pelanggan ke sales:
    # modul `order` (dulu `wms`: sales harus diberi Operasi Gudang untuk mencetaknya). SJ, Daftar Kemasan, Surat
    # Pengambilan tetap `wms`.
    "delivery_note":   {"label": "Rekap Pengiriman",      "collection": "sales_orders",  "module": "order",          "esignable": False, "resolver": resolve_delivery_note},
    # G1-E (SJ-1) — Surat Jalan per muatan (gabungan dokumen bernomor sama; `source_id` = kepala nomor itu). Kunci =
    # jenis jejak kanonik `shipment`, sehingga Jejak Dokumen bisa mencetaknya. `list_rows` = satu baris per nomor.
    # G1-fix (Z-M2) — `canonical` = dokumen kepala nomor itu: cetak/tanda tangan lewat id anggota (kartu Jejak Dokumen)
    # memakai tanda tangan & rujukan kepala (`pdf_service.canonical_source`).
    "shipment":        {"label": "Surat Jalan",          "collection": "shipments",       "module": "wms",            "esignable": True,  "resolver": resolve_shipment,
                        "list_rows": _shipment_list_rows, "canonical": _shipment_head,
                        "tokens": {"no_pesanan": _tok("Nomor pesanan penjualan", "No. Pesanan Penjualan"),
                                   "pengiriman_ke": _tok("Pengiriman ke-n", "Pengiriman"),
                                   "gudang_asal": _tok("Gudang asal", "Gudang Asal"),
                                   "ekspedisi": _tok("Kendaraan / ekspedisi pengangkut", "Kendaraan / Pengangkut")}},
    # ALUR-KIRIM — surat jalan yang sudah bernomor sebelum truknya berangkat, dibawa sopir. Naskah dan kopnya dari templat Surat Jalan.
    "surat_jalan_siap": {"label": "Surat Jalan (disiapkan)", "collection": "perjalanan_kirim", "module": "logistics", "esignable": False,
                         "resolver": resolve_surat_siap, "sumber": _surat_siap, "template_of": "shipment",
                         "tokens": {"no_pesanan": _tok("Nomor pesanan penjualan", "No. Pesanan Penjualan"), "pengiriman_ke": _tok("Pengiriman ke-n", "Pengiriman"),
                                    "gudang_asal": _tok("Gudang asal", "Gudang Asal"), "ekspedisi": _tok("Kendaraan / ekspedisi pengangkut", "Kendaraan / Pengangkut")}},
    # G1-E (SJ-2) — manifest satu kendaraan (nomor LG, semua SJ + roll), ditandatangani gudang & sopir.
    # ADAPTASI P1b — surat jalan + daftar kemasan Barang Keluar Manual (BKL). K-75 "bukan templat baru": `template_of` =
    # naskah/kop/tanda tangan dibaca dari templat Surat Jalan (`pdf_service.template_type`; tidak tampil & tidak bisa
    # disimpan sendiri di Desainer PDF); tanda tangan elektronik seperti SJ; `printable` = hanya dokumen `posted`. Izin
    # lihat = `inventory.view` (pintu rincian BKL).
    "manual_issue":    {"label": "Surat Jalan Barang Keluar Manual", "collection": "manual_issues", "module": "inventory",
                        "esignable": True, "resolver": resolve_manual_issue, "template_of": "shipment",
                        "printable": _manual_issue_printable, "printable_query": {"status": _MANUAL_ISSUE_DICETAK},
                        # token khusus SJ penjualan di naskah templat Surat Jalan → nilai BKL (tanpa pesanan/pengiriman ke-n)
                        "tokens": {"no_pesanan": _tok("Nomor Barang Keluar Manual (di SJ penjualan: nomor pesanan)",
                                                      "Dokumen", doc="number"),
                                   "pengiriman_ke": _tok("Penerima barang (di SJ penjualan: pengiriman ke-n)",
                                                         "Kepada Yth", doc="party_to.name")}},
    "delivery_manifest": {"label": "Manifest Kendaraan", "collection": "logistics_deliveries", "module": "logistics", "esignable": True, "resolver": resolve_delivery_manifest,
                          "tokens": {"ekspedisi": _tok("Ekspedisi (mode ekspedisi)", "Ekspedisi"),
                                     "kendaraan": _tok("Plat kendaraan (mode armada sendiri)", "Kendaraan"),
                                     "sopir": _tok("Sopir (mode armada sendiri)", "Sopir")}},
    "trip_recap":      {"label": "Surat Rekap Perjalanan", "collection": "perjalanan_kirim", "module": "logistics", "esignable": True,   # G4-A
                        "resolver": resolve_trip_recap, "untuk_pembaca": _perjalanan_untuk, "kop_beberapa_pt": True},
    "put_away":        {"label": "Daftar Put-Away",     "collection": "purchase_orders", "module": "wms",            "esignable": False, "resolver": resolve_put_away},
    "md_sample_work_order": {"label": "Surat Perintah Kerja Sampel R&D", "collection": "md_samples", "module": "rnd",
                             "esignable": False, "resolver": resolve_md_sample_work_order},   # UAT 24 Okt (P3.1)
    "po_receipt":      {"label": "Bukti Terima per PO","collection": "purchase_orders","module": "wms",              "esignable": True,  "resolver": resolve_goods_receipt},
    "goods_receipt":   {"label": "Bukti Kedatangan Barang (GRN)","collection": "goods_receipts","module": "wms",     "esignable": True,  "resolver": resolve_grn},
    "purchase_requisition": {"label": "Permintaan Pembelian","collection": "purchase_requisitions","module": "purchase_order","esignable": True, "resolver": resolve_purchase_requisition},
    "invoice":         {"label": "Faktur Komersial",   "collection": "sales_orders",    "module": "order",          "esignable": True,  "resolver": resolve_invoice,
                        "tokens": {"jatuh_tempo": _tok("Tanggal jatuh tempo tagihan pertama", "Jatuh Tempo"),
                                   "no_pesanan": _tok("Nomor pesanan penjualan", "No. Pesanan Penjualan"),
                                   "termin_bayar": _tok("Termin pembayaran", "Termin Bayar")}},
    "tax_invoice":     {"label": "Faktur Pajak",        "collection": "tax_invoices",    "module": "tax_invoice",    "esignable": True,  "resolver": resolve_tax_invoice},
    "rfq":             {"label": "Permintaan Penawaran (RFQ)","collection": "rfqs",       "module": "purchase_order", "esignable": True,  "resolver": resolve_rfq},
    "landed_cost":     {"label": "Voucher Biaya Masuk", "collection": "landed_cost_vouchers","module": "purchase_order","esignable": True, "resolver": resolve_landed_cost},
    # ── FASE I — SPK Inspeksi & QC (2026-08-23) ──────────────────────────────
    # `esignable=True`: lembar ini dipakai sebagai bukti keputusan terima/tolak yang
    # dibaca supplier & mitra makloon, jadi tanda tangannya bermakna.
    # ── G3-D (N3-a) — jenis yang datanya sudah siap cetak: naskah/kop/tanda tangan diatur di Desainer PDF ──────────────
    # Izin lihat = pintu rincian dokumennya (nota kredit dibuka dari Retur Jual; nota denda dari Rencana Pembayaran).
    "credit_note":     {"label": "Nota Kredit / Debit Penjualan", "collection": "credit_notes", "module": "sales_return", "esignable": True,
                        "resolver": resolve_credit_note,
                        "tokens": {"no_pesanan": _tok("Nomor pesanan penjualan", "No. Pesanan Penjualan"),
                                   "jatuh_tempo": _tok("Tanggal jatuh tempo (nota debit)", "Jatuh Tempo")}},
    "penalty":         {"label": "Nota Denda Keterlambatan", "collection": "penalties", "module": "penalty", "esignable": True,
                        "resolver": resolve_penalty,
                        "tokens": {"no_pesanan": _tok("Nomor pesanan penjualan", "No. Pesanan Penjualan"),
                                   "jatuh_tempo": _tok("Jatuh tempo tagihan yang terlambat", "Jatuh Tempo")}},
    "journal_entry":   {"label": "Voucher Jurnal", "collection": "journal_entries", "module": "accounting", "esignable": False,
                        "resolver": resolve_journal_entry},
    "fund_transfer":   {"label": "Bukti Pindah Dana", "collection": "fund_transfers", "module": "cash", "esignable": False,
                        "resolver": resolve_fund_transfer},
    # G5-C (BK-1, O7-3/O7-4) — Bukti Kas Keluar / Masuk (satu koleksi `cash_vouchers`, dipisah per arah supaya naskah &
    # tanda tangan BKK dan BKM diatur sendiri di Desainer PDF). Izin lihat = `cash_voucher.view`.
    "cash_voucher_out": {"label": "Bukti Kas Keluar (BKK)", "collection": "cash_vouchers", "module": "cash_voucher",
                         "esignable": False, "resolver": resolve_cash_voucher, "list_rows": _cash_voucher_rows_out},
    "cash_voucher_in":  {"label": "Bukti Kas Masuk (BKM)", "collection": "cash_vouchers", "module": "cash_voucher",
                         "esignable": False, "resolver": resolve_cash_voucher, "list_rows": _cash_voucher_rows_in},
    "payment_plan":    {"label": "Rencana Pembayaran", "collection": "payment_plans", "module": "payment_plan", "esignable": True,
                        "resolver": resolve_payment_plan,
                        "tokens": {"no_pesanan": _tok("Nomor pesanan penjualan", "No. Pesanan Penjualan"),
                                   "skema": _tok("Skema pembayaran", "Skema")}},
    "inspection_spk":  {"label": "SPK Inspeksi & QC",   "collection": "inspections",     "module": "inspection",     "esignable": True,  "resolver": resolve_inspection_spk},
}
