"""PP-12 (INV-ISI-TAGIHAN-01) — SATU pemeriksa isi tagihan pemasok, dipakai semua cara mencatatnya.

Tagihan dari PO, faktur jasa makloon dan perbaikan, tagihan biaya (juga dari mutasi, templat bulanan, dan ongkir), tagihan
kampanye, biaya masuk, dan pencocokan ulang di kontrabon bertanya ke fungsi yang sama:

  pemasok & PT        → `pihak`, `kepala`            jumlah & harga lawan PO    → `cocokkan_po`
  nomor faktur        → `kunci_nomor`, `tolak_nomor_ganda`   beda kecil / besar → `ambang`, `ukuran_beda`
  tanggal, jatuh tempo → `tanggal_faktur`, `jatuh_tempo`     bulan ditutup      → `tanggal_buku_tagihan`, `periksa_bulan`
  PPN & status PKP    → `pajak`                      bukti                      → `periksa_lampiran`
  nomor seri pajak    → `periksa_nsfp`               yang dilihat penyetuju     → `teks_selisih`

Hasilnya potongan isi dokumen untuk pintu yang memanggil; satu-satunya yang ditulis di sini adalah tagihan barunya sendiri (`lahirkan`,
`lahirkan_biaya_masuk`). Ambangnya pengaturan (daftar `K_*`).

Tempat yang disediakan untuk paket berikutnya: PP-13 (nota debit dan uang muka yang ditawarkan saat membayar) membaca `teks_selisih` dan
isi `match_exceptions`; PP-15 (satu faktur satu catatan) menambah sumber di `SUMBER_NOMOR`. PPh atas tagihan pemasok belum dipakai (K-08):
tagihan yang membawanya ditolak, bukan disimpan diam-diam.
"""
from __future__ import annotations

import math
import re
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import rupiah
from db import db

K_BEDA_PALING_BESAR = "purchasing.bill_diff_max_rupiah"
K_HARI_LALU = "purchasing.bill_date_max_past_days"
K_HARI_DEPAN = "purchasing.bill_date_max_future_days"
K_LAMPIRAN = "tagihan_biaya.wajib_lampiran"
K_JASA = "makloon.toleransi_selisih_faktur_pct"
K_JASA_RP = "makloon.selisih_faktur_diabaikan_rp"
LETAK = "Pengaturan › Pembelian, makloon & tagihan pemasok"

#: Status PKP pemasok/mitra di datanya. Kosong = belum diisi (data lama): PPN tidak ditolak.
STATUS_PKP = ("", "pkp", "non_pkp")
#: Tempat nomor faktur pemasok dicatat → (kolom nama pemasok, kolom nomor dokumen, status aktif). PP-15 menambah sumber lain di sini.
SUMBER_NOMOR: Dict[str, Tuple[str, str, Tuple[str, ...]]] = {
    "vendor_bills": ("supplier_name", "bill_number", ("draft", "pending_approval", "posted", "paid")),
    "landed_cost_vouchers": ("provider_name", "voucher_number", ("draft", "pending_approval", "applied", "paid")),
}
KOLOM_TANGGAL = {"vendor_bills": "bill_date", "landed_cost_vouchers": "voucher_date"}
#: Jenis tagihan yang bebannya milik bulan tagihannya; barang dan jasa melunasi Barang Belum Ditagih pada hari dibukukan.
BEBAN = ("expense", "campaign_expense")


def sen(v: Any) -> int:
    return int(round(float(v or 0) * 100))


def tolak(pesan: str, kode: int = 400) -> HTTPException:
    return HTTPException(status_code=kode, detail=pesan)


# ── pemasok ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def pihak(pihak_id: str) -> Dict[str, Any]:
    """Pemasok atau mitra makloon menurut datanya HARI INI: nama, NPWP, status PKP, termin. Mitra yang tertaut ke data pemasok melengkapi
    isian yang kosong dari pemasoknya."""
    if not pihak_id:
        return {}
    d = await db.suppliers.find_one({"id": pihak_id}, {"_id": 0})
    if not d:
        d = await db.makloons.find_one({"id": pihak_id}, {"_id": 0}) or {}
        tautan = d.get("supplier_id") or ""
        if tautan and not all(d.get(k) for k in ("npwp", "status_pkp", "payment_term_code")):
            s = await db.suppliers.find_one({"id": tautan}, {"_id": 0}) or {}
            d = {**d, **{k: d.get(k) or s.get(k) or "" for k in ("npwp", "status_pkp", "payment_term_code")}}
    return d


def periksa_status_pkp(nilai: Any) -> str:
    """Isian "Status PKP" di data pemasok, vendor biaya, dan mitra makloon."""
    v = str(nilai or "").strip().lower()
    if v not in STATUS_PKP:
        raise tolak("Status PKP pemasok harus PKP, Bukan PKP, atau dikosongkan.")
    return v


# ── nomor faktur ───────────────────────────────────────────────────────────────────────────────────────────────────────
def kunci_nomor(nomor: Any) -> str:
    """Nomor faktur untuk dibandingkan: huruf besar, tanpa spasi dan tanda baca ("inv/12-001" = "INV 12 001"). Pemisah di antara dua angka
    tetap berarti: "1/12" bukan "11/2"."""
    return re.sub(r"(?<!\d)-|-(?!\d)", "", re.sub(r"[\W_]+", "-", str(nomor or "").strip())).upper()


def kunci_nama(nama: Any) -> str:
    """Nama pemasok atau penyedia untuk dibandingkan bila id-nya tidak ada: huruf besar, spasi, dan tanda baca tidak membedakan."""
    return re.sub(r"[\W_]+", "", str(nama or "")).upper()


def beda_pemasok(dok: Dict[str, Any], po: Dict[str, Any]) -> str:
    """Tagihan atau retur ini bukan milik pemasok PO-nya → kalimatnya ("" = sama). Dibandingkan id-nya; dokumen dan PO lama yang belum punya id
    dibandingkan namanya. PO bisa berganti pemasok sesudah dokumennya dicatat; hutang dan nota debit selalu ke pemasok PO-nya."""
    a, b = dok.get("supplier_id") or "", po.get("supplier_id") or ""
    if (a == b) if a and b else kunci_nama(dok.get("supplier_name")) == kunci_nama(po.get("supplier_name")):
        return ""
    return f"PO {po.get('po_number') or ''} atas nama {po.get('supplier_name') or 'pemasok lain'}, bukan {dok.get('supplier_name') or 'pemasok ini'}"


def _pola_nomor(kunci: str) -> str:
    """Pola pencari nomor yang kuncinya sama, untuk tagihan lama yang belum menyimpan kuncinya."""
    out = r"^[\W_]*"
    for i, c in enumerate(kunci):
        if c == "-":
            out += r"[\W_]+"
        else:
            out += c + (r"[\W_]*" if not (c.isdigit() and kunci[i + 1:i + 2].isdigit()) and kunci[i + 1:i + 2] != "-" else "")
    return out + "$"


def pesan_nomor_ganda(nomor: str, di: str = "", tertulis: str = "", draf: bool = False, saran: str = "") -> str:
    if not di:   # kalah menyimpan bersamaan: yang menang belum terbaca
        return f"No. invoice pemasok “{nomor}” sudah pernah ditagihkan." + (f" {saran}" if saran else "")
    beda = f", di sana tertulis “{tertulis}”" if tertulis and tertulis != nomor else ""
    return (f"No. invoice pemasok “{nomor}” sudah pernah ditagihkan di {'draf ' if draf else ''}{di}{beda}. "
            f"{saran or 'Buka tagihan itu, atau periksa lagi nomornya.'}")


async def tolak_nomor_ganda(entity_id: str, pihak_id: str, nomor: str, *, kecuali: str = "", koleksi: str = "vendor_bills",
                            nama_pihak: str = "", saran: str = "", tanggal: str = "") -> None:
    """Satu nomor faktur satu tagihan aktif per pemasok per PT. Huruf besar, spasi, dan tanda baca tidak membedakan nomor. Dicari di
    dokumennya sendiri, jadi tagihan lama ikut terbaca; dua orang bersamaan ditahan indeks `uq_supplier_invoice_kunci`. `nama_pihak` diisi bila
    pemasoknya bisa tanpa id (penyedia biaya masuk yang hanya diketik, PO lama): namanya ikut dibandingkan, jadi yang diketik dan yang dipilih
    dari data pemasok dikenali sebagai orang yang sama. Tanpa id dan tanpa nama tidak ada yang bisa dibandingkan."""
    k, nama = kunci_nomor(nomor), kunci_nama(nama_pihak)
    if not k or not (pihak_id or nama):
        return
    if ada := await _nomor_dipakai(entity_id, pihak_id, k, {nama} - {""}, koleksi, kecuali):
        kol_nomor, tgl = SUMBER_NOMOR[koleksi][1], str(ada.get(KOLOM_TANGGAL[koleksi]) or "")[:10]
        from services.book_date import tanggal_buku, tanggal_panjang
        tahun = (str(tanggal or "")[:10] or tanggal_buku())[:4]
        if not saran and tgl and tgl[:4] != tahun:   # pemasok yang mengulang nomornya tiap tahun: indeksnya tetap satu nomor satu tagihan
            saran = (f"Faktur di sana bertanggal {tanggal_panjang(tgl)}. Bila ini faktur lain yang nomornya diulang, tambahkan akhiran di nomornya, "
                     f"misalnya “-{tahun}”.")
        raise tolak(pesan_nomor_ganda(nomor, ada.get(kol_nomor) or "tagihan lain", ada.get("supplier_invoice_no") or "", ada.get("status") == "draft", saran), 409)
    # PP-15 (PG-514) — faktur yang sama dicatat di tempat lain (biaya masuk lawan tagihan biaya): namanya di data pemasok ikut dibandingkan,
    # karena penyedia biaya masuk bisa hanya diketik.
    nama_data = {nama, kunci_nama((await pihak(pihak_id)).get("name")) if pihak_id else ""} - {""}
    for lain in SUMBER_NOMOR:
        if lain != koleksi and (ada := await _nomor_dipakai(entity_id, pihak_id, k, nama_data, lain, kecuali)):
            raise tolak(_pesan_di_tempat_lain(nomor, lain, ada), 409)


async def _nomor_dipakai(entity_id: str, pihak_id: str, kunci: str, nama: set, koleksi: str, kecuali: str = "") -> Optional[Dict[str, Any]]:
    """Dokumen aktif di `koleksi` dari pihak yang sama (id, atau salah satu `nama`) dengan nomor faktur ini."""
    kol_nama, kol_nomor, aktif = SUMBER_NOMOR[koleksi]
    q: Dict[str, Any] = {"entity_id": entity_id, "status": {"$in": list(aktif)}, "supplier_invoice_no": {"$regex": _pola_nomor(kunci), "$options": "i"}}
    if not nama:
        q["supplier_id"] = pihak_id
    if kecuali:
        q["id"] = {"$ne": kecuali}
    async for x in db[koleksi].find(q, {"_id": 0, "id": 1, kol_nomor: 1, kol_nama: 1, KOLOM_TANGGAL[koleksi]: 1, "supplier_id": 1, "supplier_invoice_no": 1, "status": 1, "created_at": 1}):
        if not nama or (pihak_id and x.get("supplier_id") == pihak_id) or kunci_nama(x.get(kol_nama)) in nama:
            return x
    return None


def _pesan_di_tempat_lain(nomor: str, koleksi: str, ada: Dict[str, Any]) -> str:
    sebut = {"vendor_bills": "tagihan", "landed_cost_vouchers": "biaya masuk"}[koleksi]
    return (f"No. invoice “{nomor}” sudah dicatat sebagai {sebut} {ada.get(SUMBER_NOMOR[koleksi][1]) or ''}. Satu faktur dicatat sekali: biaya masuk bila ongkosnya masuk harga "
            "barang, tagihan biaya bila tidak. Bila fakturnya memang dibagi dua, tambahkan akhiran di nomornya, misalnya “-A”.")


async def _simpan_sekali(koleksi: str, dok: Dict[str, Any], tanya: bool = False) -> None:
    """Indeks unik hanya menjaga satu tempat. Faktur yang sama dicatat dua orang di dua tempat bersamaan → dinilai bergantian (kunci per PT dan
    nomor), jadi yang kedua melihat yang pertama dan ditolak. `tanya` = dicatat orang lewat formulirnya: yang mungkin sama ditanyakan lagi di dalam
    kunci per nilai, jadi dari dua orang yang bersamaan yang kedua juga ditanya."""
    from services import mungkin_kembar as mk
    from services.kunci_pesanan import kunci_pesanan
    k, ent, tanya = dok.get("nomor_kunci") or "", dok.get("entity_id") or "", tanya and not mk.dijawab_tetap()
    kunci = ([f"faktur:{ent}:{k}"] if k else []) + ([mk.kunci_nilai(ent, dok.get("grand_total"))] if tanya else [])
    async with kunci_pesanan(kunci, "mencatat tagihan yang mirip", sebutan="Faktur ini"):
        if tanya:
            await mk.tanya_tagihan(entity_id=ent, pihak_id=dok.get("supplier_id") or "", nama=dok.get(SUMBER_NOMOR[koleksi][0]) or "", nomor=dok.get("supplier_invoice_no") or "",
                                   tanggal=str(dok.get(KOLOM_TANGGAL[koleksi]) or ""), nilai=float(dok.get("grand_total") or 0))
        nama = {kunci_nama(dok.get(SUMBER_NOMOR[koleksi][0])), kunci_nama((await pihak(dok.get("supplier_id") or "")).get("name"))} - {""}
        for lain in SUMBER_NOMOR if k and (dok.get("supplier_id") or nama) else ():
            if lain != koleksi and (ada := await _nomor_dipakai(dok.get("entity_id") or "", dok.get("supplier_id") or "", k, nama, lain)):
                raise tolak(_pesan_di_tempat_lain(dok.get("supplier_invoice_no") or "", lain, ada), 409)
        await _simpan_baru(db[koleksi], dok, "nomor_kunci")


async def _simpan_baru(koleksi: Any, dok: Dict[str, Any], indeks: str) -> None:
    from pymongo.errors import DuplicateKeyError

    from indexes import is_duplicate_on
    if "nomor_kunci" not in dok:   # kesalahan kode, bukan kesalahan orang: isinya belum lewat `kepala`
        raise RuntimeError("Tagihan pemasok baru belum diperiksa isinya (isi_tagihan.kepala dan isi_tagihan.pajak).")
    try:
        await koleksi.insert_one(dict(dok))
    except DuplicateKeyError as exc:
        if is_duplicate_on(exc, indeks) or is_duplicate_on(exc, "supplier_invoice_no"):   # dua orang menyimpan nomor yang sama bersamaan
            raise tolak(pesan_nomor_ganda(dok.get("supplier_invoice_no") or ""), 409) from exc
        raise


async def lahirkan(tagihan: Dict[str, Any], *, tanya: bool = False) -> None:
    """Satu-satunya tempat tagihan pemasok baru disimpan (`tagihan_pemasok.lahir`), dari cara mencatat yang mana pun. Tagihan jasa yang masih
    menunggu faktur mitranya ikut lewat sini; nomor dan PPN-nya menyusul lewat pemeriksaan yang sama."""
    await _simpan_sekali("vendor_bills", tagihan, tanya)


async def lahirkan_biaya_masuk(voucher: Dict[str, Any]) -> None:
    """Biaya masuk = tagihan ekspedisi/pelabuhan yang nilainya masuk harga pokok barang; disimpan di koleksinya sendiri."""
    await _simpan_sekali("landed_cost_vouchers", voucher, tanya=True)


# ── tanggal, jatuh tempo, bulan ditutup ────────────────────────────────────────────────────────────────────────────────
async def tanggal_faktur(nilai: Any, entity_id: str, *, jarak: bool = True) -> str:
    """Tanggal di faktur (`YYYY-MM-DD`, kosong = hari ini). Yang terlalu jauh dari hari ini ditolak: hampir selalu salah ketik tahun."""
    from services.book_date import hari_ini, tanggal_buku, tanggal_panjang
    from services.config_resolver import value_of
    try:
        tgl = tanggal_buku(str(nilai or "").strip() or None)
    except ValueError as exc:
        raise tolak("Tanggal tagihan tidak dikenali. Pakai tahun-bulan-tanggal.") from exc
    if not jarak:
        return tgl
    ctx, beda = {"entity_id": entity_id or ""}, (date.fromisoformat(tgl) - hari_ini()).days
    for kunci, lewat, arah in ((K_HARI_DEPAN, beda, "sesudah"), (K_HARI_LALU, -beda, "sebelum")):
        batas = int(await value_of(kunci, ctx) or 0)
        if batas > 0 and lewat > batas:
            raise tolak(f"Tanggal tagihan {tanggal_panjang(tgl)} terlalu jauh {arah} hari ini ({lewat} hari, batasnya {batas}). Periksa "
                        f"tahunnya. Bila memang benar, batasnya diubah di {LETAK} › Isi & selisih tagihan pemasok.")
    return tgl


async def _hari_termin(pihak_id: str, entity_id: str, termin: Any) -> int:
    """`net_days` termin: yang disepakati di PO/kontraknya (`termin` = potret atau kode), selain itu termin di data pemasok/mitra."""
    from services.report_basis import hari_termin_pemasok
    from services.supplier_service import resolve_payment_term
    if isinstance(termin, dict) and termin.get("code"):
        return int(termin.get("net_days") or 0)
    if isinstance(termin, str) and termin.strip():
        t = await resolve_payment_term(termin, entity_id)
        if t:
            return int(t.get("net_days") or 0)
    return await hari_termin_pemasok(pihak_id, entity_id)


async def jatuh_tempo(tgl: str, isian: Any, *, pihak_id: str, entity_id: str, termin: Any = None) -> str:
    """Isian tangan, atau tanggal faktur + termin PO/kontraknya, atau termin pemasok. Tidak boleh sebelum tanggal fakturnya."""
    from services.book_date import tanggal_buku
    if not str(isian or "").strip():
        return (date.fromisoformat(tgl) + timedelta(days=await _hari_termin(pihak_id, entity_id, termin))).isoformat()
    try:
        jt = tanggal_buku(isian)
    except ValueError as exc:
        raise tolak("Jatuh tempo tidak dikenali. Pakai tahun-bulan-tanggal.") from exc
    if jt < tgl:
        raise tolak("Jatuh tempo tidak boleh sebelum tanggal tagihan.")
    return jt


def tanggal_buku_tagihan(bill: Dict[str, Any]) -> Optional[str]:
    """Tanggal jurnal hutangnya: biaya dan iklan = tanggal tagihannya (bebannya milik bulan itu); barang dan jasa = hari dibukukan (None)."""
    return (bill.get("bill_date") or None) if bill.get("bill_type") in BEBAN else None


async def periksa_bulan(bill: Dict[str, Any], jenis: str = "tagihan pemasok") -> None:
    """Bulan tempat jurnalnya dibukukan sudah ditutup → 409, tanpa tulisan."""
    from core_utils import DEFAULT_ENTITY_ID
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(bill.get("entity_id") or DEFAULT_ENTITY_ID, tanggal_buku_tagihan(bill), jenis=jenis)


async def ubah_jatuh_tempo(bill: Dict[str, Any], isian: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """PP-22 (PG-1353) — jatuh tempo yang salah atau disepakati mundur diganti dengan alasan, tanpa membatalkan tagihannya. Jurnalnya tidak
    berubah: jatuh tempo hanya menentukan umur hutang, pengingat, dan urutan bayar. Yang sudah dijadwalkan kontrabon diganti di kontrabonnya."""
    from core_utils import now_iso, timeline_entry
    from dependencies import audit
    from services.book_date import tanggal_buku
    from services.vendor_bill_service import bill_financials, pemegang_kontrabon
    nomor, alasan = bill.get("bill_number") or "ini", (alasan or "").strip()
    if len(alasan) < 5:
        raise tolak("Tulis alasannya (minimal 5 huruf), misalnya \"pemasok setuju mundur 14 hari\".")
    if bill.get("status") not in ("draft", "pending_approval", "awaiting_invoice", "posted") or (
            bill.get("status") == "posted" and bill_financials(bill)["outstanding"] <= 0.01):
        raise tolak(f"Tagihan {nomor} sudah selesai atau dibatalkan, jadi jatuh temponya tidak perlu diganti.", 409)
    if kb := (await pemegang_kontrabon([bill["id"]])).get(bill["id"]):
        if kb["jadwal"]:
            raise tolak(f"Tagihan {nomor} sudah dijadwalkan bayar {kb['jadwal']} di kontrabon {kb['number']}. Ganti jadwalnya di kontrabon itu.", 409)
    baru = await jatuh_tempo(tanggal_buku(sejak) if (sejak := bill.get("bill_date") or bill.get("created_at")) else "", isian, pihak_id=bill.get("supplier_id") or "", entity_id=bill.get("entity_id") or "")
    lama = str(bill.get("due_date") or "")[:10]
    if baru == lama:
        return bill
    res = await db.vendor_bills.find_one_and_update(
        {"id": bill["id"], "status": bill["status"], "due_date": bill.get("due_date")},
        {"$set": {"due_date": baru, "updated_at": now_iso()},
         "$push": {"timeline": timeline_entry("due_date_changed", "Jatuh tempo diganti", actor.get("name", ""), f"{lama or 'kosong'} menjadi {baru} · {alasan}")}},
        projection={"_id": 0}, return_document=True)
    if not res:
        raise tolak("Tagihan ini baru saja berubah. Muat ulang, lalu ulangi.", 409)
    await audit(actor.get("name", ""), "vendor_bill_due_date", "vendor_bill", bill["id"], {"bill_number": nomor, "from": lama, "to": baru}, reason=alasan)
    return res


async def kepala(*, entity_id: str, pihak_id: str, nomor: Any, tanggal: Any, jatuh_tempo_isian: Any = "", termin: Any = None, kecuali: str = "",
                 koleksi: str = "vendor_bills", nama_pihak: str = "", jarak: bool = True, pph: Any = 0, saran_ganda: str = "") -> Dict[str, Any]:
    """Bagian yang sama di setiap tagihan: PT, nomor faktur, tanggal, jatuh tempo, NPWP pemasok hari ini. → kolom dokumen + `pihak`."""
    if not entity_id or entity_id == "all":
        raise tolak("Pilih satu PT dulu. Tagihan harus milik satu PT.")
    if float(pph or 0) != 0:
        raise tolak("Potongan PPh belum dipakai di tagihan pemasok. Catat tagihannya tanpa potongan PPh dan tanyakan ke bagian pajak.")
    p = await pihak(pihak_id)
    nomor = str(nomor or "").strip()
    await tolak_nomor_ganda(entity_id, pihak_id, nomor, kecuali=kecuali, koleksi=koleksi, nama_pihak=nama_pihak, saran=saran_ganda, tanggal=str(tanggal or ""))
    tgl = await tanggal_faktur(tanggal, entity_id, jarak=jarak)
    return {"supplier_invoice_no": nomor, "nomor_kunci": kunci_nomor(nomor), "bill_date": tgl,
            "due_date": await jatuh_tempo(tgl, jatuh_tempo_isian, pihak_id=pihak_id, entity_id=entity_id, termin=termin),
            "supplier_npwp": p.get("npwp") or "", "pihak": p}


# ── PPN ────────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def pajak(entity_id: str, tanggal: Any, neto_sen: int, *, ppn: Any = None, tax_mode: str = "", mode_harga: str = "excluded",
                pemasok: Optional[Dict[str, Any]] = None, hitungan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """PPN tagihan menurut aturan pajak PT pada TANGGAL TAGIHAN, satu rumus (`config_service.ppn_breakdown`) untuk semua pintu.

    `neto_sen` = nilai sesudah diskon; `mode_harga` `included` = nilai itu sudah termasuk PPN. `ppn` = yang tertulis di faktur, None = dihitung.
    `tax_mode`: `ppn` (faktur ber-PPN), `non_ppn`, atau kosong (ikut PT dan pemasoknya). PPN hanya bila PT dan pemasoknya PKP, dan paling
    banyak sesuai tarif (dibulatkan ke atas ke rupiah penuh). `hitungan` = hasil hitung per baris yang sudah ada. → kolom pajak dokumen."""
    from services import tax_config_service as tcs
    from services.config_resolver import saat_tanggal
    from services.config_service import ppn_breakdown
    if tax_mode not in ("", "ppn", "non_ppn"):
        raise tolak("Jenis pajak tagihan harus tanpa PPN atau dengan PPN.")
    tertulis = None if ppn is None or ppn == "" else sen(ppn)
    if tertulis is not None and tertulis < 0:
        raise tolak("PPN tidak boleh negatif.")
    aturan = tcs.potret(await tcs.tax_settings(entity_id, saat_tanggal(tanggal)))
    aturan["ppn_mode"] = mode_harga
    neto, tarif = round(neto_sen / 100, 2), float(aturan.get("ppn_rate") or 0)
    sebab = ""
    if tarif <= 0 or not aturan.get("is_pkp", True):
        sebab = (f"PPN tidak bisa dikreditkan: pada {str(tanggal)[:10]} PT ini bukan PKP (tarif PPN-nya 0). Masukkan PPN di faktur ke nilai "
                 "barang atau biayanya.")
    elif (pemasok or {}).get("status_pkp") == "non_pkp":
        sebab = (f"{(pemasok or {}).get('name') or 'Pemasok ini'} tercatat bukan PKP, jadi fakturnya tidak boleh memuat PPN. Pilih tanpa PPN, "
                 "atau betulkan status PKP di data pemasoknya.")
    if tax_mode == "non_ppn" or (sebab and tax_mode == "" and not tertulis):
        if tertulis:
            raise tolak("Tagihan ini dipilih tanpa PPN, tetapi nominal PPN-nya terisi. Kosongkan PPN-nya, atau pilih dengan PPN.")
        aturan.update({"ppn_rate": 0.0, "is_pkp": False})
        return {"tax_snapshot": aturan, "ppn_mode": "excluded", "dpp": neto, "ppn_rate": 0.0, "dpp_nilai_lain": False, "is_pkp": False,
                "ppn_amount": 0.0, "net_amount": neto, "grand_total": neto, "ppn_hitungan": 0.0}
    if sebab:
        raise tolak(sebab)
    hit = hitungan or ppn_breakdown(neto, tarif, mode_harga, True, bool(aturan.get("dpp_nilai_lain")), aturan=aturan)
    efektif = float(hit["effective_rate"])
    if tertulis is None:
        tertulis = sen(hit["ppn_amount"])
    elif tertulis == 0:
        raise tolak("Isi nominal PPN sesuai faktur, atau pilih tanpa PPN.")
    dasar = neto * efektif / ((100 + efektif) if mode_harga == "included" else 100)
    batas = max(math.ceil(round(dasar, 4)), math.ceil(float(hit["ppn_amount"])))
    if tertulis > batas * 100:
        dpp = f"{tarif:g}% × DPP {'nilai lain ' if hit['dpp_nilai_lain'] else ''}{rupiah(hit['dpp'])}"
        raise tolak(f"PPN {rupiah(tertulis / 100)} melebihi PPN faktur yang sah ({dpp} = paling banyak {rupiah(batas)}, aturan pajak pada "
                    f"{str(tanggal)[:10]}).")
    ppn_rp = round(tertulis / 100, 2)
    harga = round(neto - ppn_rp, 2) if mode_harga == "included" else neto
    return {"tax_snapshot": aturan, "ppn_mode": mode_harga, "dpp": hit["dpp"], "ppn_rate": tarif, "dpp_nilai_lain": bool(hit["dpp_nilai_lain"]),
            "is_pkp": True, "ppn_amount": ppn_rp, "net_amount": harga, "grand_total": round(harga + ppn_rp, 2),
            "ppn_hitungan": round(float(hit["ppn_amount"]), 2)}


async def aturan_ppn_layar(entity_id: str, pemasok: Optional[Dict[str, Any]] = None, tax_mode: str = "", mode_harga: str = "") -> Dict[str, Any]:
    """Untuk layar menghitung perkiraan PPN sebelum disimpan: tarif efektif hari ini atas harga (0 = tanpa PPN) beserta sebabnya."""
    from services import tax_config_service as tcs
    from services.config_service import ppn_breakdown
    a = tcs.potret(await tcs.tax_settings(entity_id or ""))
    tarif, status = float(a.get("ppn_rate") or 0), (pemasok or {}).get("status_pkp") or ""
    sebab = ("PO tanpa PPN" if tax_mode == "non_ppn" else "PT ini bukan PKP" if tarif <= 0 or not a.get("is_pkp", True)
             else "pemasok bukan PKP" if status == "non_pkp" else "")
    ef = 0.0 if sebab else float(ppn_breakdown(100.0, tarif, "excluded", True, bool(a.get("dpp_nilai_lain")), aturan=a)["effective_rate"])
    return {"efektif": ef, "tarif": 0.0 if sebab else tarif, "mode": "included" if mode_harga == "included" else "excluded", "sebab": sebab,
            "satuan": a.get("pembulatan_satuan") or "", "status_pkp": status}


async def dpp_tagihan(bill: Dict[str, Any]) -> float:
    """DPP untuk faktur pajak masukannya. Tagihan jasa lama tidak menyimpan DPP: dihitung dari nilai fakturnya."""
    if float(bill.get("dpp") or 0) > 0:
        return round(float(bill["dpp"]), 2)
    ppn = round(float(bill.get("ppn_amount") or 0), 2)
    neto = round(float(bill.get("grand_total") or 0) - ppn, 2)
    if ppn <= 0 or neto <= 0:
        return neto
    from services import tax_config_service as tcs
    from services.config_resolver import saat_tanggal
    from services.config_service import ppn_breakdown
    a = tcs.potret(await tcs.tax_settings(bill.get("entity_id") or "", saat_tanggal(tanggal_di_faktur(bill) or None)))
    return float(ppn_breakdown(neto, float(a.get("ppn_rate") or 0), "excluded", True, bool(a.get("dpp_nilai_lain")), aturan=a)["dpp"])


def tanggal_di_faktur(bill: Dict[str, Any]) -> str:
    """Tanggal yang tertulis di faktur pemasok; tagihan jasa menyimpannya saat dicocokkan (`bill_date`-nya hari barang diterima)."""
    return str(bill.get("invoice_date") or bill.get("bill_date") or "")


async def periksa_nsfp(nsfp: Any, kecuali: str = "") -> str:
    """Nomor seri faktur pajak masukan → digitnya. Kosong ditolak, nomor yang masih dipakai faktur lain ditolak."""
    from services.input_tax_service import find_active_duplicate_nsfp, normalize_nsfp
    from services.tax_invoice_service import pesan_nsfp
    digit = normalize_nsfp(str(nsfp or ""))
    if not digit:
        raise tolak("Isi nomor seri faktur pajak dari pemasok.")
    ada = await find_active_duplicate_nsfp(digit, kecuali)
    if ada:
        raise tolak(pesan_nsfp(str(nsfp).strip(), ada.get("number")), 409)
    return digit


# ── beda kecil, beda besar ─────────────────────────────────────────────────────────────────────────────────────────────
async def ambang(entity_id: str, *, jasa: bool = False, tanggal: Any = None) -> Dict[str, float]:
    """Batas beda antara faktur dan pembandingnya. Cara menilainya satu (`ukuran_beda`), angkanya dua:
    barang = selisih receh kontrabon, persen, dan batas rupiah per faktur; jasa = pengaturannya sendiri, bawaan 0 semuanya, jadi setiap
    selisih di atas pembulatan Rp 1 menunggu persetujuan (O9-2). Longgarnya barang tidak pernah ikut melonggarkan jasa."""
    from services import three_way_policy as tw
    from services.config_resolver import nilai_pada, value_of
    ctx = {"entity_id": entity_id or ""}
    if jasa:
        return {"jumlah_pct": 0.0, "harga_pct": float(await nilai_pada(K_JASA, ctx, tanggal or None) or 0),
                "abaikan_rp": float(await value_of(K_JASA_RP, ctx) or 0), "paling_besar_rp": 0.0}
    t = await tw.tolerances(entity_id or "")
    return {"jumlah_pct": t["qty_pct"], "harga_pct": t["price_pct"], "abaikan_rp": t["value_rp"],
            "paling_besar_rp": float(await value_of(K_BEDA_PALING_BESAR, ctx) or 0)}


def ukuran_beda(selisih: float, dasar: float, a: Dict[str, float]) -> str:
    """"" = sama (pembulatan atau selisih receh) · "kecil" = di dalam batas, dicatat · "besar" = harus disetujui orang yang melihatnya."""
    s = abs(round(float(selisih or 0), 2))
    if s <= max(1.0, float(a.get("abaikan_rp") or 0)) + 0.005:
        return ""
    batas_pct = round(abs(float(dasar or 0)) * float(a.get("harga_pct") or 0) / 100.0, 2)
    batas_rp = float(a.get("paling_besar_rp") or 0)
    return "kecil" if s <= batas_pct + 0.005 and (batas_rp <= 0 or s <= batas_rp + 0.005) else "besar"


# ── tagihan barang lawan PO dan penerimaan ─────────────────────────────────────────────────────────────────────────────
def po_tagihan(bill: Dict[str, Any]) -> List[str]:
    """PO yang ditagih, berurutan. Satu faktur boleh memuat beberapa PO pemasok yang sama; tagihan lama hanya punya `po_id`."""
    ids = [it.get("po_id") or bill.get("po_id") for it in bill.get("items") or []] + [bill.get("po_id"), *(bill.get("po_ids") or [])]
    return [i for i in dict.fromkeys(ids) if i]


def saringan_po(po_ids: Iterable[str]) -> Dict[str, Any]:
    """Saringan `vendor_bills` untuk tagihan yang memuat salah satu PO ini."""
    ids = list(po_ids)
    return {"$or": [{"po_id": {"$in": ids}}, {"po_ids": {"$in": ids}}]}


def baris_po(bill: Dict[str, Any], po_id: str) -> List[Dict[str, Any]]:
    return [it for it in bill.get("items") or [] if (it.get("po_id") or bill.get("po_id")) == po_id]


def porsi_po(bill: Dict[str, Any], po_id: str) -> float:
    """Bagian PO ini dari nilai tagihannya (1 untuk tagihan satu PO)."""
    ids = po_tagihan(bill)
    if len(ids) <= 1:
        return 1.0 if ids == [po_id] else 0.0

    def nilai(rows):
        return sum(float(r.get("line_total", r.get("subtotal", 0)) or 0) for r in rows)
    semua = nilai(bill.get("items") or [])
    return nilai(baris_po(bill, po_id)) / semua if semua else 0.0


def bagi_per_po(bill: Dict[str, Any]) -> Dict[str, Dict[str, float]]:
    """SATU pembaca uang tagihan per PO: total, PPN, dibayar, ditutup, dan sisanya, menurut nilai baris tiap PO, tepat sampai sen (sisa
    pembulatannya di PO terakhir). Dipakai ringkasan PO, hutang per PO, Barang Belum Ditagih, dan nilai retur."""
    from services.vendor_bill_service import bill_financials
    f, ids = bill_financials(bill), po_tagihan(bill)
    out: Dict[str, Dict[str, float]] = {i: {} for i in ids}
    for k, v in (("grand_total", f["grand_total"]), ("ppn_amount", bill.get("ppn_amount")), ("amount_paid", f["amount_paid"]),
                 ("ditutup", bill.get("ap_variance_closed"))):
        sisa = sen(v)
        for n, i in enumerate(ids):
            bagian = sisa if n == len(ids) - 1 else int(round(sen(v) * porsi_po(bill, i)))
            sisa -= bagian
            out[i][k] = bagian / 100
    for x in out.values():
        x["outstanding"] = max(round(x["grand_total"] - x["amount_paid"] - x["ditutup"], 2), 0.0)
        x["neto"] = round(x["grand_total"] - x["ppn_amount"], 2)
    return out


def tagihan_dibukukan(po_ids: Iterable[str]) -> Dict[str, Any]:
    """Saringan tagihan PO ini yang benar-benar menjadi hutang. Draf, yang menunggu, dan yang jurnalnya sudah dibalik (sedang dibatalkan) tidak
    termasuk."""
    return {**saringan_po(po_ids), "status": {"$in": ["posted", "paid"]}, "void_gl_status": {"$ne": "posted"}}


async def po_yang_ditagih(po_ids: Iterable[str], status: Any) -> set:
    """PO mana saja yang sudah punya tagihan berstatus ini, juga yang ada di faktur gabungan. `status` = daftar, atau syarat Mongo."""
    ids = set(po_ids)
    if not ids:
        return set()
    q = {**saringan_po(ids), "status": status if isinstance(status, dict) else {"$in": sorted(status)}}
    return {p async for b in db.vendor_bills.find(q, {"_id": 0, "po_id": 1, "po_ids": 1}) for p in po_tagihan(b)} & ids


def _tanpa_ppn(bill: Dict[str, Any]) -> float:
    """Bagian nilai baris faktur yang bukan PPN: 1 bila harganya belum termasuk PPN."""
    g, ppn = float(bill.get("grand_total") or 0), float(bill.get("ppn_amount") or 0)
    return (g - ppn) / g if bill.get("ppn_mode") == "included" and g > ppn > 0 else 1.0


def faktor_neto(bill: Dict[str, Any]) -> float:
    """Pengali nilai baris faktur menjadi sesudah diskon pesanan dan sebelum PPN."""
    return (1 - float(bill.get("order_discount_percent") or 0) / 100.0) * _tanpa_ppn(bill)


def faktor_po(po: Dict[str, Any], bill: Dict[str, Any]) -> float:
    """PO yang tidak mencatat cara PPN-nya dihitung dibaca dengan cara tagihannya (`tagihan_po_service.mode_harga`): PPN dikeluarkan dari
    kedua harga, bukan dari satu. Yang mencatatnya sudah dibersihkan `harga_pembanding`."""
    from services.harga_beli import dasar_ppn
    return _tanpa_ppn(bill) if dasar_ppn(po) is None else 1.0


async def selisih_sebelumnya(po: Dict[str, Any], kecuali: str = "") -> float:
    """Selisih harga PO ini di faktur-faktur yang sudah menjadi hutang tanpa dilihat orang kedua. Yang sudah disetujui karena selisihnya
    tidak dihitung lagi. Dengan ini satu selisih besar tidak bisa lewat dengan dipecah ke banyak faktur."""
    from services.vendor_bill_service import AP_BILL_STATUSES, line_key, selisih_harga
    total = 0.0
    q = {**saringan_po([po["id"]]), "status": {"$in": sorted(AP_BILL_STATUSES)}, "approved_by": {"$in": [None, ""]}, "id": {"$ne": kecuali}}
    async for b in db.vendor_bills.find(q, {"_id": 0}):
        total += sum(selisih_harga(po, it, line_key(po, it), faktor_neto(b), faktor_po(po, b))[2] for it in baris_po(b, po["id"]))
    return round(total, 2)


async def cocokkan_po(bill: Dict[str, Any], *, kecuali: str = "", sertakan_po: Optional[Dict[str, Dict[str, Any]]] = None,
                      dibukukan: bool = False) -> Dict[str, Any]:
    """Isi tagihan barang dibandingkan dengan PO dan barang yang SUDAH DITERIMA, dikurangi yang sudah ditagih dan diretur. Dipakai saat
    dibuat, dikirim, disetujui, dan diperiksa lagi di kontrabon.

    → `{items, match_status, exceptions, within_tolerance, selisih_rp}`: `matched` boleh disahkan satu orang berapa pun nilainya (C12);
    `warning` menunggu orang yang melihat selisihnya; `blocked` = menagih lebih banyak dari yang diterima, atau pemasoknya bukan pemasok PO-nya
    (`beda_pemasok`), tidak bisa menjadi hutang. Selisih harga
    dinilai per baris, per PO bersama faktur sebelumnya, dan per faktur. `dibukukan` = keputusan untuk tagihan yang sudah menunggu: hanya
    tagihan lain yang sudah menjadi hutang yang mengurangi sisanya, supaya dua yang menunggu tidak saling menahan. Selain itu yang menunggu
    ikut dihitung, supaya barang yang sama tidak dicatat dua kali."""
    from services.harga_beli import tanpa_ppn
    from services.po_persetujuan import po_berlaku
    from services.vendor_bill_service import already_billed_map, evaluate_match, returned_unbilled_map
    a = await ambang(bill.get("entity_id") or "")
    faktor = faktor_neto(bill)
    hasil: Dict[int, Dict[str, Any]] = {}
    exc: List[Dict[str, Any]] = []
    catatan: List[str] = []
    status, selisih = [], 0.0
    pos = dict(sertakan_po or {})

    def lihat(pid: str, jenis: str, detail: str, nilai: float = 0.0) -> None:
        status.append("warning")
        exc.append({"po_id": pid, "type": jenis, "product_id": "", "sku": "", "product_name": "", "amount": round(nilai, 2), "detail": detail})

    def besar(nilai: float, dasar: float = 0.0) -> bool:
        """Melewati batas rupiah saja; persennya sudah dinilai per baris."""
        return ukuran_beda(nilai, dasar or nilai, {**a, "harga_pct": 100.0}) == "besar"
    for pid in po_tagihan(bill):
        po = pos.get(pid) or await db.purchase_orders.find_one({"id": pid}, {"_id": 0})
        nomor_baris = [i for i, it in enumerate(bill.get("items") or []) if (it.get("po_id") or bill.get("po_id")) == pid]
        if not po:
            for i in nomor_baris:
                hasil[i] = dict(bill["items"][i])
            continue
        po = po_berlaku(po)   # PP-11 — dibandingkan dengan yang sudah disetujui, bukan perubahan yang masih menunggu
        m = evaluate_match(po, [bill["items"][i] for i in nomor_baris], "received", await already_billed_map(pid, exclude_bill_id=kecuali or None, dibukukan=dibukukan),
                           a["jumlah_pct"], a["harga_pct"], value_tol=a["abaikan_rp"], returned_unbilled=await returned_unbilled_map(pid),
                           faktor_neto=faktor, faktor_po=faktor_po(po, bill))
        hasil.update(zip(nomor_baris, m["items"]))
        exc += [{**e, "po_id": pid} for e in m["exceptions"]]
        if beda := beda_pemasok(bill, po):
            lihat(pid, "supplier_mismatch", beda)
            status.append("blocked")
        catatan += m["notes"]
        status.append(m["match_status"])
        selisih += m["selisih_rp"]
        if m["selisih_rp"] > 1.005 and not any(e["type"] == "price_variance" for e in m["exceptions"]):
            lalu = await selisih_sebelumnya(po, kecuali or bill.get("id") or "")
            if lalu and besar(lalu + m["selisih_rp"]):
                lihat(pid, "value_variance", f"Selisih harga PO {po.get('po_number') or ''} {rupiah(m['selisih_rp'])}, bersama faktur PO ini yang sebelumnya "
                      f"{rupiah(lalu + m['selisih_rp'])}, di atas batas {rupiah(a['paling_besar_rp'])}", lalu + m["selisih_rp"])
        if tanpa_ppn(po.get("tax_mode")) and float(bill.get("ppn_amount") or 0) > 0:
            lihat(pid, "ppn_variance", f"PO {po.get('po_number') or ''} disepakati tanpa PPN, fakturnya memuat PPN {rupiah(bill['ppn_amount'])}")
    if besar(selisih) and not any(e["type"] in ("price_variance", "value_variance") for e in exc):
        lihat(bill.get("po_id") or "", "value_variance",
              f"Selisih harga seluruh tagihan {rupiah(selisih)}, di atas batas {rupiah(a['paling_besar_rp'])}", selisih)
    hitungan = float(bill.get("ppn_hitungan") or 0)   # tagihan dari sebelum aturan ini tidak menyimpannya: PPN-nya hitungan sistem sendiri
    if float(bill.get("ppn_amount") or 0) > 0 and hitungan and ukuran_beda(hitungan - float(bill["ppn_amount"]), hitungan, a) == "besar":
        lihat(bill.get("po_id") or "", "ppn_variance", f"PPN di faktur {rupiah(bill['ppn_amount'])}, hitungannya {rupiah(hitungan)}")
    st = "blocked" if "blocked" in status else "warning" if "warning" in status else "matched"
    return {"items": [hasil[i] for i in range(len(bill.get("items") or []))], "match_status": st, "exceptions": exc,
            "notes": catatan, "within_tolerance": st != "blocked", "selisih_rp": round(selisih, 2)}


def kalimat_selisih(e: Dict[str, Any]) -> str:
    """Satu selisih: "Kain A: ditagih 100, diterima 90". Yang menyangkut seluruh tagihannya (PPN, pemasok) tidak punya nama barang."""
    nama = e.get("product_name") or e.get("sku") or ""
    return f"{nama}: {e.get('detail') or ''}" if nama else str(e.get("detail") or "")


def teks_selisih(bill: Dict[str, Any]) -> str:
    """Selisih tagihan dalam satu kalimat, untuk setiap pintu yang memutusnya (layar Tagihan, Pusat Persetujuan, HP, beranda, lonceng)."""
    if (bill.get("invoice_variance_request") or {}).get("status") == "menunggu":
        return str(bill["invoice_variance_request"].get("keterangan") or "")
    out = [kalimat_selisih(e) for e in bill.get("match_exceptions") or []]
    return ". ".join(x.strip().rstrip(".") for x in out if x.strip())


# ── bukti ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
def lampiran_aktif(bill: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [a for a in bill.get("attachments") or [] if not a.get("is_deleted")]


async def wajib_lampiran(entity_id: str) -> bool:
    from services.config_resolver import value_of
    return bool(await value_of(K_LAMPIRAN, {"entity_id": entity_id or ""}))


async def periksa_lampiran(bill: Dict[str, Any]) -> None:
    """PT yang mewajibkan bukti: tagihan tanpa lampiran belum bisa disahkan, dari pintu mana pun."""
    if await wajib_lampiran(bill.get("entity_id") or "") and not lampiran_aktif(bill):
        raise tolak("Lampirkan bukti tagihan (faktur, nota, atau foto) dulu — di PT ini tagihan pemasok wajib berlampiran.", 409)
