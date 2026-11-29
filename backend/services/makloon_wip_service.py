"""G2-F (MK-4 dimajukan) — stok WIP di mitra makloon: tenggat langkah, catatan progres, posisi di mitra, rantai lintas
SPK, dan pengingat tenggat.

Sumber: `docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md` §3 (N10-03, N10-05, N10-06) dan §2 (nilai WIP
akrual); keputusan O10-1/O10-2 + tambahan pemilik 4 (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`).

Tidak ada koleksi, akun, atau jurnal baru:
* **tenggat** = field langkah SPK (`steps[].due_date` WIB, `due_lead_days`, `due_basis`) yang dipasang saat bahan dikirim
  (`makloon_order_service.issue_step`, juga lewat teruskan mitra → mitra) dari lead time langkah > kontrak > mitra —
  pembantu G1-D `_lead_days`. Langkah tanpa lead time tetap tanpa tenggat (perilaku sebelum paket ini);
* **progres** = `steps[].progress_notes[]` + ringkasan (`progress_pct`, `promised_date`, `progress_at`) + `timeline` SPK;
* **posisi di mitra** = roll `status: subcon` per `bucket_ref.id` langkah — sumber yang sama dengan jurnal kirim
  (Dr WIP makloon / Cr Persediaan), nilai per roll dari `roll_service.roll_value_cents`;
* **rantai** lintas SPK diturunkan dari roll: hasil SPK A (`acquired.via = subcon_receipt`, `acquired.ref_id = A`) yang
  dikirim ke langkah SPK B (`bucket_ref.type = subcon`, `bucket_ref.mko_id = B`). Keduanya ber-indeks (`ROLL_REF_FIELDS`).
"""
import datetime as _dt
from typing import Any, Dict, List, Optional

from db import db

#: Dasar tenggat langkah — dari mana lead time-nya diambil (urutan G1-D `_lead_days`).
DASAR_TENGGAT = {"langkah": "lead time langkah", "kontrak": "lead time kontrak", "mitra": "lead time mitra"}


def _hari(v: Any) -> int:
    try:
        n = int(float(v or 0))
    except (TypeError, ValueError):
        return 0
    return n if n > 0 else 0


def tenggat_untuk(step: Dict[str, Any], contracts: Dict[str, Dict[str, Any]], partners: Dict[str, Dict[str, Any]],
                  issued_at: str) -> Dict[str, Any]:
    """`{due_date, due_lead_days, due_basis}` langkah yang dikirim pada `issued_at` (ISO; tanggal kirim WIB).

    Lead time: langkah > kontrak > mitra — urutan yang sama dengan perkiraan tiba G1-D (`makloon_order_service.
    _lead_days`), supaya tenggat dan ETA "barang akan datang" tidak pernah memakai angka berbeda. Tanpa lead time →
    semua kosong (tidak ada tenggat yang dikarang)."""
    from services.book_date import tanggal_buku
    kandidat = (("langkah", step.get("lead_time_days")),
                ("kontrak", (contracts.get(step.get("contract_id") or "") or {}).get("lead_time_days")),
                ("mitra", (partners.get(step.get("makloon_id") or "") or {}).get("lead_time_days")))
    for dasar, nilai in kandidat:
        n = _hari(nilai)
        if n:
            kirim = tanggal_buku(issued_at)
            return {"due_date": (_dt.date.fromisoformat(kirim) + _dt.timedelta(days=n)).isoformat(),
                    "due_lead_days": n, "due_basis": dasar}
    return {"due_date": "", "due_lead_days": 0, "due_basis": ""}


async def pasang_tenggat(step: Dict[str, Any]) -> None:
    """Tulis tenggat ke dict langkah yang BARU dikirim (dipanggil `issue_step` sebelum tulisan CAS-nya, jadi tenggat
    tersimpan dalam tulisan yang sama dengan status `issued`)."""
    from services import makloon_order_service as _mos
    contracts, partners = await _mos.lead_time_maps([{"steps": [step]}])
    step.update(tenggat_untuk(step, contracts, partners, step.get("issued_at") or ""))


# ─── Catatan progres mitra (N10-06, O10-2) ──────────────────────────────────────────────────────────────────────────

PESAN_PROGRES_KOSONG = ("Isi paling sedikit satu: persen selesai, jumlah yang sudah selesai, janji kirim baru, atau "
                        "catatan.")


def angka(v: Any) -> str:
    """1200.0 → "1.200"; 12.5 → "12,5" (teks pesan untuk pengguna)."""
    s = f"{float(v or 0):,.2f}".rstrip("0").rstrip(".")
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


async def catat_progres(mko_id: str, seq: int, data: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Catat progres mitra untuk langkah yang kainnya sedang di mitra (`issued`): persen selesai, jumlah selesai (satuan
    hasil), janji kirim baru (memperbarui perkiraan tiba), catatan. Tanpa jurnal dan tanpa mengubah stok.

    Tulisan bersyarat: langkah masih `issued`, SPK tidak batal, dan tidak sedang dikunci proses lain (`saga_lock`) —
    progres tidak boleh menimpa penerimaan yang sedang berjalan. Satu catatan = satu baris `progress_notes` + satu baris
    Riwayat SPK (`timeline`)."""
    from fastapi import HTTPException
    from core_utils import new_id, now_iso
    from services.book_date import tanggal_buku, tanggal_panjang
    order = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "timeline": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    step = next((s for s in order.get("steps") or [] if int(s.get("seq") or 0) == int(seq)), None)
    if not step:
        raise HTTPException(status_code=404, detail=f"Langkah {seq} tidak ada di {order.get('mko_number') or 'SPK ini'}.")
    if order.get("status") == "cancelled" or step.get("status") != "issued":
        raise HTTPException(status_code=409, detail=(
            f"Langkah {seq} tidak sedang dikerjakan mitra (kain belum dikirim, sudah diterima, atau SPK dibatalkan) — "
            "progres hanya dicatat untuk kain yang sedang di mitra."))
    pct = data.get("progress_pct")
    qty = data.get("qty_done")
    note = str(data.get("note") or "").strip()
    janji = str(data.get("promised_date") or "").strip()
    if pct is None and qty is None and not janji and not note:
        raise HTTPException(status_code=400, detail=PESAN_PROGRES_KOSONG)
    if janji:
        try:
            janji = tanggal_buku(janji)
        except ValueError:
            raise HTTPException(status_code=400, detail="Janji kirim harus berupa tanggal (contoh 2026-12-12).")
        kirim = tanggal_buku(step["issued_at"]) if step.get("issued_at") else ""
        if kirim and janji < kirim:
            raise HTTPException(status_code=400, detail=(
                f"Janji kirim tidak boleh sebelum tanggal bahan dikirim ({tanggal_panjang(kirim)})."))
    at = now_iso()
    name = actor.get("name") or ""
    pct_v: Any = None
    if pct is not None:
        pct_v = round(float(pct), 1)
        pct_v = int(pct_v) if float(pct_v).is_integer() else pct_v
    cat = {"id": new_id("mkp"), "at": at, "by": name, "by_id": actor.get("id") or "", "pct": pct_v,
           "qty_done": (round(float(qty), 3) if qty is not None else None), "promised_date": janji, "note": note}
    bagian: List[str] = []
    if pct_v is not None:
        bagian.append(f"progres {angka(pct_v)}%")
    if cat["qty_done"] is not None:
        bagian.append(" ".join(x for x in (angka(cat["qty_done"]), step.get("output_unit") or "", "selesai") if x))
    if janji:
        lama = step.get("promised_date") or step.get("due_date") or ""
        asal = "janji" if step.get("promised_date") else "tenggat"
        bagian.append(f"janji kirim {tanggal_panjang(janji)}"
                      + (f" (sebelumnya {asal} {tanggal_panjang(lama)})" if lama and lama != janji else ""))
    teks = (f"Langkah {seq} ({step.get('stage_label') or step.get('process_type') or 'proses'}) · "
            f"{step.get('makloon_name') or 'mitra'}: " + (" · ".join(bagian) or "catatan") + f" oleh {name}"
            + (f" — {note}" if note else ""))
    ringkas: Dict[str, Any] = {"steps.$.progress_at": at, "updated_at": at}
    if pct_v is not None:
        ringkas["steps.$.progress_pct"] = pct_v
    if cat["qty_done"] is not None:
        ringkas["steps.$.progress_qty_done"] = cat["qty_done"]
    if janji:
        ringkas["steps.$.promised_date"] = janji
    res = await db.makloon_orders.update_one(
        {"id": mko_id, "status": {"$ne": "cancelled"}, "saga_lock": {"$exists": False},
         "steps": {"$elemMatch": {"seq": step["seq"], "status": "issued"}}},
        {"$set": ringkas,
         "$push": {"steps.$.progress_notes": cat, "timeline": {"at": at, "event": "progress", "note": teks}}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="SPK berubah bersamaan (sedang diterima atau dikirim) — muat ulang.")
    return {"catatan": cat, "teks": teks}
