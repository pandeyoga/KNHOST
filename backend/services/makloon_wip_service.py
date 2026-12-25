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
import logging
from typing import Any, Dict, List, Optional

from db import db

logger = logging.getLogger(__name__)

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


async def peta_tenggat(step: Dict[str, Any]) -> Optional[tuple]:
    """Peta lead time (kontrak, mitra) untuk tenggat langkah yang AKAN dikirim — dibaca `issue_step` SEBELUM klaim saga
    (G2-fix, tinjauan akhir makloon I2): di antara roll pindah ke mitra dan tulisan CAS SPK tidak boleh ada bacaan
    database yang bisa gagal. Galat → None (dicatat): tenggat bersifat informasi, tidak boleh menggagalkan pengiriman."""
    from services import makloon_order_service as _mos
    try:
        return await _mos.lead_time_maps([{"steps": [step]}])
    except Exception as exc:  # noqa: BLE001
        logger.warning("[makloon_wip] lead time langkah %s gagal dibaca, tenggat dikosongkan: %s",
                       step.get("issue_ref") or step.get("seq"), exc)
        return None


def pasang_tenggat(step: Dict[str, Any], peta: Optional[tuple]) -> bool:
    """Tulis tenggat ke dict langkah yang BARU dikirim (murni; dipanggil `issue_step` sesudah `issued_at` diisi dan
    sebelum tulisan CAS-nya, jadi tenggat tersimpan dalam tulisan yang sama dengan status `issued`). `peta` = hasil
    `peta_tenggat`; None (bacaan gagal) → tenggat kosong. → False bila tenggat tidak terbaca."""
    if peta is None:
        step.update({"due_date": "", "due_lead_days": 0, "due_basis": ""})
        return False
    contracts, partners = peta
    step.update(tenggat_untuk(step, contracts, partners, step.get("issued_at") or ""))
    return True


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
    if janji:
        from services.special_order_perkiraan import segarkan_dokumen
        await segarkan_dokumen(order)   # G6-A — janji mitra = perkiraan tahap makloon pesanan khususnya
    return {"catatan": cat, "teks": teks}


#: Bidang langkah yang dikirim jawaban catat progres — posisi, tenggat, progres; TANPA angka uang (G2-fix makloon
#: Minor 6: dulu rincian SPK penuh, termasuk nilai bahan & HPP, ke pemegang `makloon_order.update` tanpa `costing.view`).
_BIDANG_LANGKAH_PROGRES = ("seq", "status", "stage_label", "stage_code", "process_type", "makloon_id", "makloon_name",
                           "input_product_id", "input_name", "input_unit", "input_qty", "output_name", "output_unit",
                           "expected_output_qty", "issued_at", "due_date", "due_basis", "due_lead_days",
                           "promised_date", "progress_pct", "progress_qty_done", "progress_at", "progress_notes")


async def ringkasan_progres(mko_id: str) -> Dict[str, Any]:
    """Jawaban `POST /makloon-wip/{id}/steps/{seq}/progress`: SPK + langkah (bidang `_BIDANG_LANGKAH_PROGRES`) + posisi.
    Layar memuat ulang daftar posisi sesudahnya (nilai di sana mengikuti izin lihat HPP)."""
    from services.book_date import tanggal_buku
    o = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "timeline": 0}) or {}
    steps = sorted(o.get("steps") or [], key=lambda s: int(s.get("seq") or 0))
    return {"mko_id": o.get("id") or mko_id, "mko_number": o.get("mko_number") or "", "status": o.get("status") or "",
            "entity_id": o.get("entity_id") or "", "posisi": posisi_label(o, tanggal_buku()) if o else "",
            "steps": [{k: s.get(k) for k in _BIDANG_LANGKAH_PROGRES if k in s} for s in steps]}


# ─── Riwayat catatan progres + lampiran opsional (G4-D, N10-06 / O10-2) ─────────────────────────────────────────────

#: Batas teknis tampilan (bukan aturan bisnis): lampiran per catatan progres. Tipe/ukuran = batas bersama `storage_service`.
MAKS_LAMPIRAN_CATATAN = 3
PESAN_SPK_DIPROSES = ("SPK sedang diproses (bahan dikirim, hasil diterima, atau pembatalan dicatat) — lampiran belum "
                      "disimpan. Coba unggah lagi sebentar lagi.")
_BIDANG_LAMPIRAN = ("id", "filename", "content_type", "size", "uploaded_by", "uploaded_at")


def _lampiran_publik(a: Dict[str, Any]) -> Dict[str, Any]:
    """Bentuk lampiran yang dikirim ke layar — tanpa `path` penyimpanan server."""
    return {k: a.get(k) for k in _BIDANG_LAMPIRAN}


async def riwayat_progres(mko_id: str) -> Dict[str, Any]:
    """Semua catatan progres SPK (semua langkah), terbaru dulu: siapa, kapan, isi (persen, jumlah selesai, janji kirim,
    catatan) + lampiran opsionalnya. Tanpa angka uang. Router memeriksa izin lihat dan cakupan PT."""
    from fastapi import HTTPException
    o = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "timeline": 0})
    if not o:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    lampiran: Dict[str, List[Dict[str, Any]]] = {}
    for a in o.get("progress_attachments") or []:
        if not a.get("is_deleted"):
            lampiran.setdefault(a.get("note_id") or "", []).append(_lampiran_publik(a))
    catatan: List[Dict[str, Any]] = []
    for st in sorted(o.get("steps") or [], key=lambda x: int(x.get("seq") or 0)):
        for c in st.get("progress_notes") or []:
            catatan.append({"id": c.get("id") or "", "seq": int(st.get("seq") or 0),
                            "stage_label": st.get("stage_label") or st.get("process_type") or "",
                            "makloon_name": st.get("makloon_name") or "", "at": c.get("at") or "",
                            "by": c.get("by") or "", "pct": c.get("pct"), "qty_done": c.get("qty_done"),
                            "output_unit": st.get("output_unit") or "", "promised_date": c.get("promised_date") or "",
                            "note": c.get("note") or "", "lampiran": lampiran.get(c.get("id") or "", [])})
    catatan.sort(key=lambda c: (c["at"], c["id"]), reverse=True)
    return {"mko_id": o["id"], "mko_number": o.get("mko_number") or "", "catatan": catatan}


async def tambah_lampiran(mko_id: str, seq: int, note_id: str, filename: str, content_type: str, data: bytes,
                          actor: Dict[str, Any]) -> Dict[str, Any]:
    """Lampirkan satu foto/PDF ke catatan progres milik langkah `seq` (opsional; diunggah sesudah catatan tersimpan).
    Tipe, ukuran, dan tanda-tangan isi diperiksa `storage_service.validate_upload`; paling banyak
    `MAKS_LAMPIRAN_CATATAN` per catatan. Tulisan `$push` ke larik tingkat dokumen + baris Riwayat SPK; tanpa jurnal.

    Tinjauan akhir G4 (MT I-1) — seperti catat progres, unggahan ditolak 409 selama SPK dipegang saga (kirim, terima,
    batal, catat jasa, retur): diperiksa sebelum berkas ditulis DAN menjadi syarat tulisan; kalah di tulisan → berkas
    yang baru ditulis dihapus lagi (tanpa berkas yatim)."""
    from fastapi import HTTPException
    from core_utils import new_id, now_iso
    from services import storage_service as storage
    o = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "timeline": 0})
    if not o:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    st = next((x for x in o.get("steps") or [] if int(x.get("seq") or 0) == int(seq)), None)
    if not st or not any(c.get("id") == note_id for c in st.get("progress_notes") or []):
        raise HTTPException(status_code=404, detail="Catatan progres tidak ditemukan di langkah ini.")
    if o.get("saga_lock"):
        raise HTTPException(status_code=409, detail=PESAN_SPK_DIPROSES)
    ada = [a for a in o.get("progress_attachments") or [] if a.get("note_id") == note_id and not a.get("is_deleted")]
    if len(ada) >= MAKS_LAMPIRAN_CATATAN:
        raise HTTPException(status_code=400, detail=(
            f"Satu catatan progres paling banyak {MAKS_LAMPIRAN_CATATAN} lampiran. Catat progres baru untuk "
            "lampiran berikutnya."))
    try:
        ct = storage.validate_upload(filename, content_type, len(data), data[:16])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    att_id = new_id("att")
    path = storage.build_path(f"makloon-progres/{mko_id}", storage.ext_of(filename))
    await storage.put_object(path, data, ct)
    at = now_iso()
    att = {"id": att_id, "note_id": note_id, "seq": int(seq), "filename": filename or "lampiran", "path": path,
           "content_type": ct, "size": len(data), "uploaded_by": actor.get("name") or "", "uploaded_by_id": actor.get("id") or "",
           "uploaded_at": at, "is_deleted": False}
    res = await db.makloon_orders.update_one(
        {"id": mko_id, "saga_lock": {"$exists": False}},
        {"$push": {"progress_attachments": att, "timeline": {
            "at": at, "event": "progress_attachment",
            "note": f"Langkah {seq}: lampiran progres \"{att['filename']}\" ditambahkan oleh {att['uploaded_by']}"}},
         "$set": {"updated_at": at}})
    if not res.matched_count:
        try:
            await storage.delete_object(path)
        except OSError:   # berkas yatim hanya tercatat di log; jawaban tetap menjelaskan penolakannya
            logger.warning("[makloon-wip] berkas lampiran %s gagal dihapus sesudah unggahan ditolak", path)
        if not await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
        raise HTTPException(status_code=409, detail=PESAN_SPK_DIPROSES)
    return _lampiran_publik(att)


async def ambil_lampiran(mko_id: str, note_id: str, att_id: str) -> tuple:
    """(lampiran, byte) — lampiran harus milik catatan `note_id` di SPK ini; selain itu 404."""
    from fastapi import HTTPException
    from services import storage_service as storage
    o = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "id": 1, "progress_attachments": 1})
    a = next((x for x in (o or {}).get("progress_attachments") or []
              if x.get("id") == att_id and x.get("note_id") == note_id and not x.get("is_deleted")), None)
    if not a:
        raise HTTPException(status_code=404, detail="Lampiran tidak ditemukan")
    try:
        data, _ = await storage.get_object(a["path"])
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Berkas lampiran tidak ditemukan di penyimpanan.")
    return a, data


# ─── Rantai artikel + posisi tiap mata rantai (G4-D, N10-05 / O10-3 / O11-1) ─────────────────────────────────────────

TAHAP_LABEL = {"yarn": "Benang", "grey": "Greige", "pfd": "PFD", "pfp": "PFP", "finished": "Jadi", "remnant": "Sisa"}
_TINGKAT_TURUNAN = 6


def _tahap(raw: Any) -> str:
    import domain_registry as dr
    return dr.normalize_stage(raw) or ""


async def _turunan(template_ids: List[str]) -> Dict[str, List[str]]:
    """{induk: [anak]} — template yang menyebut salah satu `template_ids` sebagai kain dasar utama atau pengganti,
    ditelusuri turun sampai `_TINGKAT_TURUNAN` tingkat (satu greige boleh jadi beberapa artikel jadi, O11-2)."""
    anak: Dict[str, List[str]] = {}
    seen = set(template_ids)
    frontier = list(template_ids)
    for _ in range(_TINGKAT_TURUNAN):
        if not frontier:
            break
        baru: List[str] = []
        async for t in db.product_templates.find(
                {"$or": [{"base_fabric_template_id": {"$in": frontier}},
                         {"base_fabric_alt_template_ids": {"$in": frontier}}]},
                {"_id": 0, "id": 1, "base_fabric_template_id": 1, "base_fabric_alt_template_ids": 1}):
            ibu = [i for i in ([t.get("base_fabric_template_id")] + list(t.get("base_fabric_alt_template_ids") or []))
                   if i in frontier]
            for i in ibu:
                anak.setdefault(i, [])
                if t["id"] not in anak[i]:
                    anak[i].append(t["id"])
            if t["id"] not in seen:
                seen.add(t["id"])
                baru.append(t["id"])
        frontier = baru
    return anak


async def rantai_artikel(product_id: str, *, query: Dict[str, Any], entity_ids: List[str], nilai_terlihat: bool,
                         gudang_terlihat: bool) -> Optional[Dict[str, Any]]:
    """Rantai artikel benang → greige → PFD/PFP → jadi untuk satu produk, dengan POSISI tiap mata rantai:
    * `gudang` — Σ roll `available` produk mata rantai itu di PT dalam cakupan (hanya `gudang_terlihat`);
    * `di_mitra` — baris posisi (`langkah_di_mitra`, SAMA dengan layar Stok di Mitra) yang bahannya produk mata rantai;
    * `menuju` — estimasi hasil langkah di mitra yang keluarannya masuk mata rantai itu dari mata rantai lain.
    Keluarga = leluhur (kain dasar + pengganti, `article_chain_service.leluhur`) + turunan dari produk itu; bukan tebakan
    nama. `None` bila produk tidak ada. Nilai hanya bila `nilai_terlihat` (kelompok harga pokok)."""
    from services import article_chain_service as ac
    from services.book_date import tanggal_buku
    prod = await db.products.find_one({"id": product_id}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "stage": 1,
                                                          "template_id": 1, "base_fabric_template_id": 1})
    if not prod:
        return None
    tpl_id = prod.get("template_id") or ""
    templates: Dict[str, Dict[str, Any]] = {}
    putus: List[Dict[str, Any]] = []
    lengkap = False
    if tpl_id:
        lel = await ac.leluhur(tpl_id, prod, dengan_putus=True)
        turun = await _turunan([tpl_id])
        ids = {tpl_id} | set(lel["ids"]) | {a for v in turun.values() for a in v} | set(turun)
        templates = await ac._induk(sorted(ids))
        putus = lel.get("putus") or []
        tahap_sendiri = ac.stage_of(prod) or _tahap(templates.get(tpl_id, {}).get("stage"))
        lengkap = (not putus) and (lel["filled"] or tahap_sendiri == "yarn")
    nodes: List[Dict[str, Any]] = []
    if templates:
        produk_per: Dict[str, List[Dict[str, Any]]] = {i: [] for i in templates}
        async for p in db.products.find({"template_id": {"$in": list(templates)}},
                                        {"_id": 0, "id": 1, "sku": 1, "name": 1, "template_id": 1}):
            produk_per[p["template_id"]].append(p)
        for i, t in templates.items():
            nodes.append({"template_id": i, "nama": t.get("name") or i, "tahap": _tahap(t.get("stage")),
                          "produk": produk_per.get(i, []), "titik": i == tpl_id})
    else:
        nodes.append({"template_id": "", "nama": prod.get("name") or prod["id"], "tahap": ac.stage_of(prod),
                      "produk": [{"id": prod["id"], "sku": prod.get("sku") or "", "name": prod.get("name") or "",
                                  "template_id": ""}], "titik": True})
    for n in nodes:
        n["tahap_label"] = TAHAP_LABEL.get(n["tahap"], n["tahap"] or "Tanpa tahap")
        if n["titik"] and not any(p["id"] == prod["id"] for p in n["produk"]):
            n["produk"].append({"id": prod["id"], "sku": prod.get("sku") or "", "name": prod.get("name") or "",
                                "template_id": tpl_id})
    # hubungan antar mata rantai (kain dasar utama/pengganti) di dalam keluarga ini
    ada = {n["template_id"] for n in nodes if n["template_id"]}
    anak_dari: Dict[str, List[str]] = {i: [] for i in ada}
    induk_dari: Dict[str, List[str]] = {i: [] for i in ada}
    for i, t in templates.items():
        for ibu in ([t.get("base_fabric_template_id")] + list(t.get("base_fabric_alt_template_ids") or [])):
            if ibu in ada and ibu != i:
                if i not in anak_dari[ibu]:
                    anak_dari[ibu].append(i)
                if ibu not in induk_dari[i]:
                    induk_dari[i].append(ibu)
    nodes.sort(key=lambda n: (ac._URUT_TAHAP.get(n["tahap"], 9), n["nama"].lower()))
    pids_all = sorted({p["id"] for n in nodes for p in n["produk"]})

    # posisi di mitra (satu sumber dengan layar Stok di Mitra) — hanya SPK dalam cakupan
    orders = [o async for o in db.makloon_orders.find(
        {**query, "status": {"$in": STATUS_SPK_DI_MITRA}, "steps.status": "issued"}, {"_id": 0, "timeline": 0})]
    rows = await langkah_di_mitra(orders)
    batal = {o["id"] for o in orders if o.get("status") == "cancelled"}
    gudang: Dict[str, Dict[str, Any]] = {}
    if gudang_terlihat and pids_all:
        async for g in db.inventory_rolls.aggregate([
                {"$match": {"product_id": {"$in": pids_all}, "status": "available",
                            "owner_entity_id": {"$in": list(entity_ids)}, "length_remaining": {"$gt": 0}}},
                {"$group": {"_id": {"p": "$product_id", "u": "$unit"}, "qty": {"$sum": "$length_remaining"},
                            "roll": {"$sum": 1}}}]):
            a = gudang.setdefault(g["_id"]["p"], {"qty": {}, "roll": 0})
            a["qty"][g["_id"]["u"] or ""] = round(float(g["qty"]), 3)
            a["roll"] += int(g["roll"])
    for n in nodes:
        pids = {p["id"] for p in n["produk"]}
        n["induk"] = sorted(induk_dari.get(n["template_id"], []))
        n["anak"] = sorted(anak_dari.get(n["template_id"], []))
        g = (agregat_posisi([r for r in rows if r["input_product_id"] in pids], "semua")
             or [{"sisa": [], "sisa_roll": 0, "spk": 0, "lewat": 0, "nilai_di_mitra": 0.0}])[0]
        n["di_mitra"] = {"qty": g["sisa"], "roll": g["sisa_roll"], "spk": g["spk"], "lewat": g["lewat"],
                         "nilai_di_mitra": g["nilai_di_mitra"] if nilai_terlihat else None}
        menuju: Dict[str, float] = {}
        spk_menuju = set()
        for r in rows:
            if r["output_product_id"] in pids and r["input_product_id"] not in pids and r["mko_id"] not in batal:
                menuju[r["output_unit"]] = round(menuju.get(r["output_unit"], 0.0) + r["estimasi_hasil"], 3)
                spk_menuju.add(r["mko_id"])
        n["menuju"] = {"qty": [{"unit": u, "qty": v} for u, v in sorted(menuju.items())], "spk": len(spk_menuju)}
        if gudang_terlihat:
            gg = [gudang[p] for p in pids if p in gudang]
            unit: Dict[str, float] = {}
            for x in gg:
                for u, q in x["qty"].items():
                    unit[u] = round(unit.get(u, 0.0) + q, 3)
            n["gudang"] = {"qty": [{"unit": u, "qty": v} for u, v in sorted(unit.items())],
                           "roll": sum(x["roll"] for x in gg)}
        else:
            n["gudang"] = None
    return {"product_id": product_id, "nodes": nodes, "lengkap": lengkap, "putus": putus,
            "nilai_terlihat": nilai_terlihat, "gudang_terlihat": gudang_terlihat, "hari_ini": tanggal_buku()}


# ─── Posisi WIP di mitra (tambahan pemilik 4) ───────────────────────────────────────────────────────────────────────

#: SPK yang mungkin punya kain di mitra: berjalan, sebagian diterima, atau batal dengan bahan belum diretur.
STATUS_SPK_DI_MITRA = ["in_process", "partially_received", "cancelled"]
STATUS_TENGGAT = {"lewat": "Lewat tenggat", "mendekati": "Mendekati tenggat", "aman": "Masih dalam tenggat",
                  "tanpa": "Tanpa tenggat"}
URUTAN = ("umur", "tenggat", "nilai", "mitra")
KUNCI_PERINGATAN = "makloon.peringatan_sebelum_tenggat_hari"


def _rp(sen: int) -> float:
    return round(int(sen) / 100.0, 2)


def _tgl(v: Any) -> str:
    from services.book_date import tanggal_buku
    try:
        return tanggal_buku(v) if v else ""
    except ValueError:
        return ""


def _selisih_hari(a: str, b: str) -> int:
    """Hari dari `a` ke `b` (b − a)."""
    return (_dt.date.fromisoformat(b) - _dt.date.fromisoformat(a)).days


def status_tenggat(due_date: str, today: str, hari_peringatan: int) -> str:
    """`lewat` (sudah lewat) · `mendekati` (0 … `hari_peringatan` hari lagi; 0 = tidak ada tahap mendekati) · `aman` ·
    `tanpa` (langkah tanpa tenggat)."""
    if not due_date:
        return "tanpa"
    sisa = _selisih_hari(today, due_date)
    if sisa < 0:
        return "lewat"
    if hari_peringatan > 0 and sisa <= hari_peringatan:
        return "mendekati"
    return "aman"


def posisi_label(order: Dict[str, Any], today: str) -> str:
    """Satu kalimat posisi SPK — dipakai daftar posisi, rantai, dan pop-up (satu fungsi, bukan tiap layar menyusun
    sendiri). Contoh: "Di Pencelup X · langkah 2/3 · 6 hari · tenggat 12 Desember 2026"."""
    from services.book_date import tanggal_panjang
    steps = sorted(order.get("steps") or [], key=lambda s: int(s.get("seq") or 0))
    n = len(steps)
    st = order.get("status") or ""
    if st == "draft":
        return "Draf — bahan belum dikirim"
    di_mitra = [s for s in steps if s.get("status") == "issued"]
    if st == "cancelled":
        return "Dibatalkan — bahan masih di mitra" if di_mitra else "Dibatalkan"
    if st == "completed":
        return "Selesai"
    if di_mitra:
        s = di_mitra[0]
        bagian = [f"Di {s.get('makloon_name') or 'mitra'}", f"langkah {s.get('seq')}/{n}"]
        kirim = _tgl(s.get("issued_at"))
        if kirim:
            bagian.append(f"{max(0, _selisih_hari(kirim, today))} hari")
        if s.get("promised_date"):
            bagian.append(f"janji kirim {tanggal_panjang(s['promised_date'])}")
        elif s.get("due_date"):
            bagian.append(f"tenggat {tanggal_panjang(s['due_date'])}")
        return " · ".join(bagian)
    if (order.get("completion_hold") or {}).get("reason") == "claim_unsettled":
        return "Semua langkah diterima — klaim selisih belum diputus"
    nxt = next((s for s in steps if s.get("status") == "pending"), None)
    if nxt:
        if str(nxt.get("material_flow") or "") == "service_only":
            return f"Menunggu jasa {nxt.get('stage_label') or 'mitra'} dicatat (langkah {nxt.get('seq')}/{n})"
        return f"Di gudang, menunggu dikirim ke {nxt.get('makloon_name') or 'mitra'} (langkah {nxt.get('seq')}/{n})"
    return "Diproses"


def tenggat_terdekat(order: Dict[str, Any]) -> str:
    """Tanggal tenggat (atau janji kirim mitra bila ada) paling awal di antara langkah yang kainnya sedang di mitra; kosong
    bila tidak ada langkah di mitra atau tidak bertenggat. Dipakai Tanya KN."""
    tgl = [_tgl(s.get("promised_date") or s.get("due_date")) for s in order.get("steps") or []
           if s.get("status") == "issued"]
    tgl = [t for t in tgl if t]
    return min(tgl) if tgl else ""


async def _hari_peringatan(entity_ids: List[str]) -> Dict[str, int]:
    from services import reminder_policy as rp
    ambang = rp.per_pt(KUNCI_PERINGATAN)
    out: Dict[str, int] = {}
    for eid in entity_ids:
        try:
            out[eid] = max(0, int(float(await ambang(eid) or 0)))
        except (TypeError, ValueError):
            out[eid] = 0
    return out


async def _roll_di_mitra(refs: List[str]) -> Dict[str, Dict[str, Any]]:
    """{issue_ref: {qty, roll, nilai_sen, jasa_sen}} roll `subcon` aktif — satu kueri (indeks `bucket_ref.id`).

    G2-fix (tinjauan akhir makloon I3) — `jasa_sen` = bagian jasa yang MELEKAT pada roll yang kini di mitra (nilai roll ×
    pecahan jasa langkah asalnya, `PenilaiJasa`), bukan jasa semua langkah sebelumnya di SPK ini."""
    from services.roll_service import roll_value_cents
    out: Dict[str, Dict[str, Any]] = {}
    if not refs:
        return out
    penilai = PenilaiJasa()
    async for r in db.inventory_rolls.find(
            {"bucket_ref.id": {"$in": refs}, "status": "subcon"},
            {"_id": 0, "id": 1, "bucket_ref.id": 1, "length_remaining": 1, "unit_cost": 1, "base_unit_cost": 1,
             "acquired": 1, "lot_id": 1, "lot": 1}):
        ref = (r.get("bucket_ref") or {}).get("id") or ""
        a = out.setdefault(ref, {"qty": 0.0, "roll": 0, "nilai_sen": 0, "jasa_sen": 0})
        if float(r.get("length_remaining") or 0) <= 0:
            continue
        nilai = roll_value_cents(r)
        a["qty"] += float(r.get("length_remaining") or 0)
        a["roll"] += 1
        a["nilai_sen"] += nilai
        a["jasa_sen"] += int(round(nilai * await penilai.pecahan_roll(r)))
    return out


#: Batas kedalaman penelusuran asal jasa (langkah → bahan → langkah asal …); rantai nyata ≤ 5 langkah.
_BATAS_ASAL = 12


class PenilaiJasa:
    """G2-fix (tinjauan akhir makloon I3) — pecahan JASA di nilai roll hasil makloon (akrual: nilai kain bertambah saat
    jasa diterima). Untuk hasil langkah `k` SPK X:

        jasa_k = bahan_k × p_masuk_k + jasa langkah k (tarif + biaya lain) + jasa murni yang diserap − nilai sisa × p_masuk_k
        p_hasil_k = jasa_k ÷ nilai hasil_k

    `p_masuk_k` = pecahan jasa bahan yang dikirim ke langkah k (rata-rata tertimbang nilai roll yang dikirim, dari mutasi
    `subcon_issue` langkah itu, tiap roll dinilai dari langkah asalnya — juga SPK lain, O10-3). Bahan dari gudang/beli =
    0. Nilai sisa (barang sisa) dinilai HPP bahan, jadi membawa pecahan bahan masuk. Semua angka dari dokumen tersimpan
    (`material_value`, `service_value`, `absorbed_service_value`, `byproduct_value`, `output_value`) — sumber yang sama
    dengan jurnal langkah; satu penilai per permintaan (singgah)."""

    def __init__(self) -> None:
        self._order: Dict[str, Optional[Dict[str, Any]]] = {}
        self._hasil: Dict[tuple, float] = {}
        self._masuk: Dict[str, float] = {}

    async def _spk(self, mko_id: str) -> Optional[Dict[str, Any]]:
        if mko_id not in self._order:
            self._order[mko_id] = await db.makloon_orders.find_one(
                {"id": mko_id}, {"_id": 0, "id": 1, "steps": 1}) if mko_id else None
        return self._order[mko_id]

    @staticmethod
    def _langkah_asal(roll: Dict[str, Any], order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Langkah SPK `order` yang melahirkan roll ini (id roll, lot hasil, atau pola id `roll_mko_<mko>_<seq>_<i>`)."""
        rid, lot_id, lot = roll.get("id") or "", roll.get("lot_id") or "", roll.get("lot") or ""
        steps = order.get("steps") or []
        for s in steps:
            if any(x.get("roll_id") == rid for x in s.get("lots") or []):
                return s
        for s in steps:
            if lot_id and (lot_id in (s.get("output_lot_ids") or []) or
                           any(x.get("lot_id") == lot_id for x in s.get("lots") or [])):
                return s
        awal = f"roll_mko_{order.get('id')}_"
        if rid.startswith(awal):
            seq = rid[len(awal):].split("_", 1)[0]
            return next((s for s in steps if str(s.get("seq")) == seq), None)
        if lot and any(s.get("byproduct_lot") == lot for s in steps):
            return next(s for s in steps if s.get("byproduct_lot") == lot)
        return None

    async def pecahan_roll(self, roll: Dict[str, Any], kedalaman: int = 0) -> float:
        acq = roll.get("acquired") or {}
        via = acq.get("via") or ""
        if via not in ("subcon_receipt", "subcon_receipt_byproduct") or kedalaman > _BATAS_ASAL:
            return 0.0
        order = await self._spk(acq.get("ref_id") or "")
        s = self._langkah_asal(roll, order) if order else None
        if not s:
            return 0.0
        if via == "subcon_receipt_byproduct":
            return await self.pecahan_masuk(order, s, kedalaman + 1)
        return await self.pecahan_hasil(order, s, kedalaman + 1)

    async def pecahan_hasil(self, order: Dict[str, Any], s: Dict[str, Any], kedalaman: int = 0) -> float:
        key = (order.get("id"), int(s.get("seq") or 0))
        if key in self._hasil:
            return self._hasil[key]
        self._hasil[key] = 0.0   # pengaman siklus
        nilai = float(s.get("output_value") or 0)
        if s.get("status") != "received" or nilai <= 0:
            return 0.0
        p_masuk = await self.pecahan_masuk(order, s, kedalaman + 1)
        jasa = (float(s.get("material_value") or 0) * p_masuk + float(s.get("service_value") or 0)
                + float(s.get("absorbed_service_value") or 0) - float(s.get("byproduct_value") or 0) * p_masuk)
        self._hasil[key] = min(1.0, max(0.0, jasa / nilai))
        return self._hasil[key]

    async def pecahan_masuk(self, order: Dict[str, Any], s: Dict[str, Any], kedalaman: int = 0) -> float:
        ref = s.get("issue_ref") or f"{order.get('id')}:{s.get('seq')}"
        if ref in self._masuk:
            return self._masuk[ref]
        self._masuk[ref] = 0.0   # pengaman siklus
        if kedalaman > _BATAS_ASAL:
            return 0.0
        qty: Dict[str, float] = {}
        async for m in db.inventory_movements.find({"source_document": ref, "movement_type": "subcon_issue"},
                                                   {"_id": 0, "roll_id": 1, "quantity": 1}):
            if m.get("roll_id"):
                qty[m["roll_id"]] = qty.get(m["roll_id"], 0.0) + float(m.get("quantity") or 0)
        if not qty:
            return 0.0
        bobot = jasa = 0.0
        async for r in db.inventory_rolls.find({"id": {"$in": list(qty)}},
                                               {"_id": 0, "id": 1, "unit_cost": 1, "base_unit_cost": 1, "acquired": 1,
                                                "lot_id": 1, "lot": 1}):
            w = qty[r["id"]] * float(r.get("unit_cost") or r.get("base_unit_cost") or 0)
            bobot += w
            jasa += w * await self.pecahan_roll(r, kedalaman + 1)
        self._masuk[ref] = jasa / bobot if bobot > 0 else 0.0
        return self._masuk[ref]


def _baris(order: Dict[str, Any], s: Dict[str, Any], roll: Dict[str, Any], today: str, hari_peringatan: int,
           eta: tuple) -> Dict[str, Any]:
    steps = order.get("steps") or []
    kirim = _tgl(s.get("issued_at"))
    # Kiriman yang sudah kembali: ditahan (belum diposting) + G6-B (O9-4) kiriman per kiriman (sudah jadi stok).
    pend = [x for x in s.get("partial_receipts") or [] if not x.get("posted") or x.get("mode") == "per_kiriman"]
    due = _tgl(s.get("due_date"))
    janji = _tgl(s.get("promised_date"))
    notes = s.get("progress_notes") or []
    last = notes[-1] if notes else {}
    return {
        "mko_id": order.get("id"), "mko_number": order.get("mko_number") or "", "entity_id": order.get("entity_id") or "",
        "spk_status": order.get("status") or "", "seq": int(s.get("seq") or 0), "step_count": len(steps),
        "stage_label": s.get("stage_label") or s.get("process_type") or "", "stage_code": s.get("stage_code") or "",
        "makloon_id": s.get("makloon_id") or "", "makloon_name": s.get("makloon_name") or "",
        "input_product_id": s.get("input_product_id") or "", "input_name": s.get("input_name") or "",
        "input_sku": s.get("input_sku") or "", "input_unit": s.get("input_unit") or "",
        "output_name": s.get("output_name") or "", "output_unit": s.get("output_unit") or "",
        "final_output_name": order.get("final_output_name") or "", "final_output_unit": order.get("final_output_unit") or "",
        # G4-D — artikel = artikel jadi SPK (kelompok "per artikel"); produk keluaran langkah untuk MK-1/MK-5 & rantai artikel.
        "artikel_id": order.get("final_output_product_id") or "", "artikel_nama": order.get("final_output_name") or "",
        "output_product_id": s.get("output_product_id") or "",
        "dikirim_qty": round(float(s.get("input_qty") or 0), 3),
        "dikirim_roll": (len(s.get("issued_roll_ids") or []) or None),
        "sisa_qty": round(roll.get("qty", 0.0), 3), "sisa_roll": int(roll.get("roll", 0)),
        "kembali_qty": round(sum(float(x.get("out_qty") or 0) for x in pend), 3),
        "kembali_roll": sum(len(x.get("rolls") or []) for x in pend),
        "retur_qty": round(sum(float(x.get("qty") or 0) for x in s.get("material_returns") or []), 3),
        "susut_qty": round(sum(float(x.get("qty") or 0) for x in s.get("material_losses") or []
                               if x.get("status") == "posted"), 3),
        "menunggu_retur": bool(s.get("awaiting_return")),
        "kirim_tanggal": kirim, "umur_hari": (max(0, _selisih_hari(kirim, today)) if kirim else None),
        "due_date": due, "due_basis": s.get("due_basis") or "", "due_lead_days": int(s.get("due_lead_days") or 0),
        "sisa_hari": (_selisih_hari(today, due) if due else None),
        "status_tenggat": status_tenggat(due, today, hari_peringatan),
        "promised_date": janji, "progress_pct": s.get("progress_pct"), "progress_at": s.get("progress_at") or "",
        "progress_note": last.get("note") or "", "progress_by": last.get("by") or "",
        "progress_count": len(notes),
        "eta_langkah": janji or due, "eta": eta[0], "eta_basis": eta[1],
        "estimasi_hasil": round(float(s.get("expected_output_qty") or 0), 3),
        "estimasi_akhir": round(float((order.get("forecast") or {}).get("expected_finished_qty") or 0), 3),
        "posisi": posisi_label(order, today),
        # G2-fix (I3) — nilai di mitra = Σ nilai roll langkah ini = bahan + jasa yang melekat pada porsi itu (bagian dari
        # akun WIP makloon; rekonsiliasi akun = `buku_besar_wip`, lihat `agregat_posisi`).
        "nilai_di_mitra": _rp(roll.get("nilai_sen", 0)),
        "nilai_bahan_dikirim": _rp(roll.get("nilai_sen", 0) - roll.get("jasa_sen", 0)),
        "jasa_diterima": _rp(roll.get("jasa_sen", 0)),
    }


NILAI_KOLOM = ("nilai_di_mitra", "nilai_bahan_dikirim", "jasa_diterima")


# ─── Rantai lintas SPK (N10-05, O10-3) ─────────────────────────────────────────────────────────────────────────────

#: Batas penelusuran rantai (jumlah SPK) — rantai nyata benang → jadi = 4–5 SPK; batas hanya pengaman.
BATAS_RANTAI = 60


async def hubungan_spk(mko_ids: List[str], orders: Optional[List[Dict[str, Any]]] = None) -> tuple:
    """({mko: {induk}}, {mko: {anak}}) dari roll, dua kueri ber-indeks:
    * induk SPK X = asal (`acquired.ref_id`) roll HASIL makloon (`acquired.via = subcon_receipt`) yang dikirim ke langkah
      X (`bucket_ref.id = "<X>:<seq>"`);
    * anak SPK X = SPK tujuan (`bucket_ref.mko_id`) roll hasil X yang dikirim ke mitra (`bucket_ref.type = subcon`).
    Roll hasil SPK X yang diteruskan ke langkah berikut SPK X sendiri tidak dihitung (bukan rantai lintas SPK)."""
    ids = sorted({m for m in mko_ids if m})
    induk: Dict[str, set] = {m: set() for m in ids}
    anak: Dict[str, set] = {m: set() for m in ids}
    if not ids:
        return induk, anak
    if orders is None:
        orders = [o async for o in db.makloon_orders.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "steps.seq": 1,
                                                                                 "steps.issue_ref": 1})]
    refs = [s.get("issue_ref") or f"{o['id']}:{s.get('seq')}" for o in orders for s in o.get("steps") or []]
    if refs:
        async for r in db.inventory_rolls.find({"bucket_ref.id": {"$in": refs}, "acquired.via": "subcon_receipt"},
                                               {"_id": 0, "acquired.ref_id": 1, "bucket_ref.id": 1}):
            ke = str((r.get("bucket_ref") or {}).get("id") or "").rsplit(":", 1)[0]
            dari = (r.get("acquired") or {}).get("ref_id") or ""
            if dari and ke in induk and dari != ke:
                induk[ke].add(dari)
    async for r in db.inventory_rolls.find({"acquired.ref_id": {"$in": ids}, "acquired.via": "subcon_receipt",
                                            "bucket_ref.type": "subcon"},
                                           {"_id": 0, "acquired.ref_id": 1, "bucket_ref.mko_id": 1}):
        dari = (r.get("acquired") or {}).get("ref_id") or ""
        ke = (r.get("bucket_ref") or {}).get("mko_id") or ""
        if ke and dari in anak and ke != dari:
            anak[dari].add(ke)
    return induk, anak


async def rantai(mko_id: str, allowed_entity_ids: List[str]) -> Dict[str, Any]:
    """Satu tampilan rantai (benang → greige → PFD/PFP → jadi) untuk SPK terpisah per tahap, dengan posisi saat ini tiap
    SPK. Ditelusuri naik (induk) dan turun (anak) dari roll; `tingkat` 0 = SPK paling hulu. SPK di luar cakupan PT
    pelaku tidak dikirim (dihitung di `tersembunyi`)."""
    from services.book_date import tanggal_buku
    today = tanggal_buku()
    tingkat: Dict[str, int] = {mko_id: 0}
    induk_all: Dict[str, set] = {}
    anak_all: Dict[str, set] = {}
    antre = [mko_id]
    while antre and len(tingkat) < BATAS_RANTAI:
        induk, anak = await hubungan_spk(antre)
        induk_all.update(induk)
        anak_all.update(anak)
        baru: List[str] = []
        for m in antre:
            for p in induk.get(m, ()):
                if p not in tingkat:
                    tingkat[p] = tingkat[m] - 1
                    baru.append(p)
            for c in anak.get(m, ()):
                if c not in tingkat:
                    tingkat[c] = tingkat[m] + 1
                    baru.append(c)
        antre = baru
    docs = {o["id"]: o async for o in db.makloon_orders.find({"id": {"$in": list(tingkat)}}, {"_id": 0, "timeline": 0})}
    boleh = set(allowed_entity_ids or [])
    dasar = min(tingkat.values()) if tingkat else 0
    nodes: List[Dict[str, Any]] = []
    tersembunyi = 0
    for m, lv in tingkat.items():
        o = docs.get(m)
        if not o:
            continue
        if boleh and (o.get("entity_id") or "") not in boleh:
            tersembunyi += 1
            continue
        fc = o.get("forecast") or {}
        nodes.append({
            "mko_id": m, "mko_number": o.get("mko_number") or "", "entity_id": o.get("entity_id") or "",
            "tingkat": lv - dasar, "status": o.get("status") or "", "material_name": o.get("material_name") or "",
            "material_qty": o.get("material_qty"), "material_unit": o.get("material_unit") or "",
            "final_output_name": o.get("final_output_name") or "", "final_output_unit": o.get("final_output_unit") or "",
            "estimasi_akhir": fc.get("expected_finished_qty"),
            "langkah": [{"seq": s.get("seq"), "stage_label": s.get("stage_label") or s.get("process_type") or "",
                         "makloon_name": s.get("makloon_name") or "", "status": s.get("status") or "",
                         "due_date": s.get("due_date") or "", "promised_date": s.get("promised_date") or "",
                         "actual_output_qty": s.get("actual_output_qty"), "output_unit": s.get("output_unit") or ""}
                        for s in sorted(o.get("steps") or [], key=lambda x: int(x.get("seq") or 0))],
            "posisi": posisi_label(o, today),
            "induk": sorted(induk_all.get(m, set()) & set(tingkat)),
            "anak": sorted(anak_all.get(m, set()) & set(tingkat)),
            "created_at": o.get("created_at") or ""})
    nodes.sort(key=lambda n: (n["tingkat"], n["created_at"], n["mko_number"]))
    for n in nodes:
        n.pop("created_at", None)
    return {"mko_id": mko_id, "nodes": nodes, "tersambung": len(tingkat) > 1, "tersembunyi": tersembunyi}


async def buku_besar_wip(entity_ids: List[str]) -> List[Dict[str, Any]]:
    """Per PT: Σ nilai SEMUA roll `subcon` milik PT (termasuk yang tidak terikat langkah berjalan) + jasa murni yang belum
    menempel ke kain vs saldo akun WIP makloon (pemetaan `makloon.wip_subcon`, bawaan 1-1350). INFORMASI saja —
    rekonsiliasi penuh & butir tutup buku = MK-1 (G6). Hubungannya dengan agregat posisi per PT: lihat `agregat_posisi`."""
    from services import gl_mapping_service as gms
    from services import gl_service as gl
    from services.roll_service import roll_value_cents
    out: List[Dict[str, Any]] = []
    for eid in sorted({e for e in entity_ids if e}):
        roll_sen = 0
        async for r in db.inventory_rolls.find({"owner_entity_id": eid, "status": "subcon"},
                                               {"_id": 0, "length_remaining": 1, "unit_cost": 1, "base_unit_cost": 1}):
            roll_sen += roll_value_cents(r)
        tertunda = 0.0
        async for o in db.makloon_orders.find({"entity_id": eid, "service_absorption_pending": {"$gt": 0}},
                                              {"_id": 0, "service_absorption_pending": 1}):
            tertunda += float(o.get("service_absorption_pending") or 0)
        codes = await gms.known_codes("makloon.wip_subcon", eid)
        saldo_sen = await gl.accounts_balance_cents(codes, eid)
        hitung_sen = roll_sen + int(round(tertunda * 100))
        out.append({"entity_id": eid, "akun": codes[0] if codes else "", "nilai_di_mitra": _rp(roll_sen),
                    "jasa_murni_tertunda": round(tertunda, 2), "saldo_akun": _rp(saldo_sen),
                    "selisih": _rp(saldo_sen - hitung_sen)})
    return out


#: Pengelompok baris posisi — SATU-SATUNYA fungsi pengelompokan (layar Stok di Mitra; nanti MK-1 rekonsiliasi G6-A dan
#: MK-5 hasil/susut G5-D memakai ini, bukan menghitung ulang dari roll/langkah). kunci → (id, nama) dari satu baris.
#: `pt` (tinjauan akhir G4 M-2) = PT SPK (`entity_id` baris) — kunci rekonsiliasi per PT MK-1; nama = id PT (pemanggil
#: memetakan ke nama PT).
KUNCI_AGREGAT = {
    "pt": (lambda r: r.get("entity_id") or "", lambda r: r.get("entity_id") or ""),
    "mitra": (lambda r: r.get("makloon_id") or "", lambda r: r.get("makloon_name") or ""),
    "artikel": (lambda r: r.get("artikel_id") or "", lambda r: r.get("artikel_nama") or "Tanpa artikel"),
    "tahap": (lambda r: r.get("stage_label") or "", lambda r: r.get("stage_label") or "Tanpa tahap"),
    "spk": (lambda r: r.get("mko_id") or "", lambda r: r.get("mko_number") or r.get("mko_id") or ""),
    "semua": (lambda r: "", lambda r: "Semua"),   # satu kelompok (jumlah total, mis. satu mata rantai artikel)
}
#: Nama bidang kunci lama yang dipertahankan di keluaran supaya `per_mitra` tidak berubah bentuk.
_BIDANG_KUNCI_LAMA = {"mitra": ("makloon_id", "makloon_name"), "artikel": ("artikel_id", "artikel_nama"),
                      "pt": ("entity_id",)}


def agregat_posisi(rows: List[Dict[str, Any]], kunci: str = "mitra") -> List[Dict[str, Any]]:
    """Kelompokkan baris posisi (`_baris` / `langkah_di_mitra`) per `kunci` ∈ pt | mitra | artikel | tahap | spk | semua.
    Keluaran per kelompok: `{kunci_id, kunci_nama, baris, spk, sisa: [{unit, qty}], sisa_roll, lewat, umur_tertua,
    nilai_di_mitra}` (+ bidang kunci lama untuk mitra/artikel/pt). `umur_tertua` = hari terlama sejak kirim di kelompok
    (`None` bila tidak ada tanggal kirim) — ringkas kartu mitra "Barang kita di mitra ini" (tinjauan akhir G4 R-1). Urut:
    nilai terbesar, lalu nama. Fungsi murni (tanpa I/O).

    `nilai_di_mitra` = Σ nilai roll `subcon` yang TERIKAT langkah berjalan (`steps.status = issued` pada SPK berstatus
    `STATUS_SPK_DI_MITRA`; bahan + jasa yang melekat) — nilai selalu dihitung, pemanggil menyamarkannya tanpa
    `costing.view`. Ini BUKAN saldo akun WIP makloon (tinjauan akhir G4 M-2): rekonsiliasi akun per PT = `buku_besar_wip`
    (Σ SEMUA roll `subcon` milik PT + jasa murni tertunda vs saldo akun `makloon.wip_subcon`). Untuk satu PT:
    `buku_besar_wip.nilai_di_mitra + jasa_murni_tertunda − Σ agregat kunci pt` = nilai roll `subcon` yatim (tidak terikat
    langkah berjalan) + jasa murni tertunda — bahan yang dicari rekonsiliasi MK-1 (G6-A), bukan selisih salah."""
    if kunci not in KUNCI_AGREGAT:
        raise ValueError(f"Kunci pengelompokan tidak dikenal: {kunci}")
    kid, knama = KUNCI_AGREGAT[kunci]
    per: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        k = kid(r)
        m = per.setdefault(k, {"kunci_id": k, "kunci_nama": knama(r), "baris": 0, "spk": set(), "sisa": {},
                               "sisa_roll": 0, "lewat": 0, "umur_tertua": None, "nilai_di_mitra": 0.0})
        m["baris"] += 1
        m["spk"].add(r.get("mko_id"))
        unit = r.get("input_unit") or ""
        m["sisa"][unit] = round(m["sisa"].get(unit, 0.0) + float(r.get("sisa_qty") or 0), 3)
        m["sisa_roll"] += int(r.get("sisa_roll") or 0)
        m["lewat"] += 1 if r.get("status_tenggat") == "lewat" else 0
        if r.get("umur_hari") is not None:
            m["umur_tertua"] = max(int(r["umur_hari"]), m["umur_tertua"] if m["umur_tertua"] is not None else 0)
        m["nilai_di_mitra"] = round(m["nilai_di_mitra"] + float(r.get("nilai_di_mitra") or 0), 2)
    keluar: List[Dict[str, Any]] = []
    for m in per.values():
        o = {**m, "spk": len(m["spk"]), "sisa": [{"unit": u, "qty": v} for u, v in sorted(m["sisa"].items())]}
        for lama, baru in zip(_BIDANG_KUNCI_LAMA.get(kunci, ()), ("kunci_id", "kunci_nama")):
            o[lama] = o[baru]
        keluar.append(o)
    keluar.sort(key=lambda m: (-m["nilai_di_mitra"], m["kunci_nama"].lower()))
    return keluar


async def posisi_di_mitra(query: Dict[str, Any], *, nilai_terlihat: bool, q: str = "", makloon_id: str = "",
                          tenggat: str = "", sort: str = "umur", active_entity: str = "",
                          artikel: str = "") -> Dict[str, Any]:
    """Daftar kain di mitra: satu baris per (SPK × langkah) yang kainnya sedang di mitra. `query` = saringan PT & lini
    dari router (cakupan pelaku). Nilai hanya dikirim bila `nilai_terlihat` (izin lihat HPP `costing.view`)."""
    from services import makloon_order_service as _mos
    from services.book_date import tanggal_buku
    today = tanggal_buku()
    mq = {**query, "status": {"$in": STATUS_SPK_DI_MITRA}, "steps.status": "issued"}
    orders = [o async for o in db.makloon_orders.find(mq, {"_id": 0, "timeline": 0})]
    refs = [s.get("issue_ref") or f"{o['id']}:{s.get('seq')}" for o in orders for s in o.get("steps") or []
            if s.get("status") == "issued"]
    rolls = await _roll_di_mitra(refs)
    contracts, partners = await _mos.lead_time_maps(orders)
    peringatan = await _hari_peringatan(sorted({o.get("entity_id") or "" for o in orders} | {active_entity or ""}))
    rows: List[Dict[str, Any]] = []
    for o in orders:
        eta = _mos.perkiraan_tiba(o, contracts, partners, today) if o.get("status") != "cancelled" else ("", "")
        for s in sorted(o.get("steps") or [], key=lambda x: int(x.get("seq") or 0)):
            if s.get("status") != "issued":
                continue
            ref = s.get("issue_ref") or f"{o['id']}:{s.get('seq')}"
            rows.append(_baris(o, s, rolls.get(ref, {}), today, peringatan.get(o.get("entity_id") or "", 0), eta))
    induk, anak = await hubungan_spk([o["id"] for o in orders], orders)
    nomor = {o["id"]: o.get("mko_number") or "" for o in orders}
    kenal = sorted({x for v in (*induk.values(), *anak.values()) for x in v} - set(nomor))
    if kenal:
        async for o in db.makloon_orders.find({"id": {"$in": kenal}}, {"_id": 0, "id": 1, "mko_number": 1}):
            nomor[o["id"]] = o.get("mko_number") or ""
    for r in rows:
        r["rantai"] = {k: [{"mko_id": m, "mko_number": nomor.get(m, "")} for m in sorted(src.get(r["mko_id"], ()))]
                       for k, src in (("induk", induk), ("anak", anak))}
    teks = (q or "").strip().lower()
    if teks:
        from services.cari_dokumen import baris_cocok
        rows = await baris_cocok(rows, teks, isian=("mko_number", "makloon_name", "input_name", "input_sku", "output_name",
                                                    "final_output_name", "stage_label"))
    if makloon_id:
        rows = [r for r in rows if r["makloon_id"] == makloon_id]
    if artikel:
        rows = [r for r in rows if r["artikel_id"] == artikel]
    ringkasan = {"baris": len(rows), **{k: sum(1 for r in rows if r["status_tenggat"] == k) for k in STATUS_TENGGAT}}
    if tenggat in STATUS_TENGGAT:
        rows = [r for r in rows if r["status_tenggat"] == tenggat]
    urut = sort if sort in URUTAN else "umur"
    if urut == "nilai" and not nilai_terlihat:
        urut = "umur"
    kunci = {
        "umur": lambda r: (-(r["umur_hari"] or 0), r["mko_number"], r["seq"]),
        "tenggat": lambda r: (r["sisa_hari"] is None, r["sisa_hari"] if r["sisa_hari"] is not None else 0,
                              r["mko_number"], r["seq"]),
        "nilai": lambda r: (-r["nilai_di_mitra"], r["mko_number"], r["seq"]),
        "mitra": lambda r: (r["makloon_name"].lower(), -(r["umur_hari"] or 0), r["mko_number"], r["seq"]),
    }[urut]
    rows.sort(key=kunci)
    per_mitra = agregat_posisi(rows, "mitra")
    per_artikel = agregat_posisi(rows, "artikel")
    if not nilai_terlihat:
        for r in rows:
            for k in NILAI_KOLOM:
                r[k] = None
        for kel in (per_mitra, per_artikel):
            for m in kel:
                m["nilai_di_mitra"] = None
        # G3-C — urutan "nilai terbesar" membocorkan peringkat nilai yang disembunyikan: tanpa izin nilai, kelompok
        # diurut nama (sama dengan pemutus seri urutan bawaan).
        per_mitra.sort(key=lambda m: m["kunci_nama"].lower())
        per_artikel.sort(key=lambda m: m["kunci_nama"].lower())
    ents = sorted({o.get("entity_id") or "" for o in orders} | ({active_entity} if active_entity else set()))
    return {"items": rows, "total": len(rows), "ringkasan": ringkasan, "per_mitra": per_mitra, "per_artikel": per_artikel,
            "nilai_terlihat": nilai_terlihat, "urut": urut,
            "buku_besar": (await buku_besar_wip(ents)) if nilai_terlihat else None,
            "hari_peringatan": peringatan, "hari_ini": today}


# ─── Pengingat tenggat (O10-1) ──────────────────────────────────────────────────────────────────────────────────────

NOTIF_TENGGAT = "makloon_tenggat"
PENGINGAT_TENGGAT = "makloon_tenggat"   # `reminder_policy.PENGINGAT` — penerima bisa diatur per PT


async def job_tenggat_reminder() -> Dict[str, Any]:
    """Penjadwal `makloon_tenggat_reminder` — langkah yang kainnya di mitra dan tenggatnya dalam
    `makloon.peringatan_sebelum_tenggat_hari` (per PT, bawaan 2; 0 = tanpa tahap mendekati) atau sudah lewat → satu
    pemberitahuan per langkah per jenis (`dekat`/`lewat`) per tenggat per orang (`dedupe_scope="ever"`; aman diulang).
    Penerima dari tabel penerima pengingat (bawaan: semua pemegang izin `makloon_order.update` di PT itu). Gagal memberi
    tahu satu langkah → hanya log."""
    import logging
    from services import reminder_policy as rp
    from services.book_date import tanggal_buku, tanggal_panjang
    log = logging.getLogger("makloon_wip")
    today = tanggal_buku()
    ambang = rp.per_pt(KUNCI_PERINGATAN)
    calon: List[tuple] = []
    async for o in db.makloon_orders.find(
            {"status": {"$in": ["in_process", "partially_received"]},
             "steps": {"$elemMatch": {"status": "issued", "due_date": {"$nin": ["", None]}}}},
            {"_id": 0, "id": 1, "mko_number": 1, "entity_id": 1, "final_output_name": 1, "steps": 1}):
        eid = o.get("entity_id") or ""
        try:
            hari = max(0, int(float(await ambang(eid) or 0)))
        except (TypeError, ValueError):
            hari = 0
        for s in o.get("steps") or []:
            due = _tgl(s.get("due_date"))
            if s.get("status") != "issued" or not due:
                continue
            jenis = {"mendekati": "dekat", "lewat": "lewat"}.get(status_tenggat(due, today, hari))
            calon.append((o, s, due, jenis))
    rolls = await _roll_di_mitra([s.get("issue_ref") or f"{o['id']}:{s.get('seq')}" for o, s, _d, j in calon if j])
    dibuat = gagal = 0
    for o, s, due, jenis in calon:
        if not jenis:
            continue
        sisa_hari = _selisih_hari(today, due)
        ref = s.get("issue_ref") or f"{o['id']}:{s.get('seq')}"
        sisa = rolls.get(ref, {})
        nomor = o.get("mko_number") or ""
        kapan = (f"{sisa_hari} hari lagi" if sisa_hari > 0 else "hari ini") if jenis == "dekat" \
            else f"lewat {-sisa_hari} hari"
        body = (f"{s.get('stage_label') or s.get('process_type') or 'Proses'} di {s.get('makloon_name') or 'mitra'} "
                f"untuk {nomor}" + (f" ({o['final_output_name']})" if o.get("final_output_name") else "")
                + f": tenggat {tanggal_panjang(due)}, {kapan}. Di mitra {angka(sisa.get('qty', 0))} "
                + f"{s.get('input_unit') or ''}".rstrip() + f" ({int(sisa.get('roll', 0))} roll)."
                + (f" Janji kirim mitra: {tanggal_panjang(s['promised_date'])}." if s.get("promised_date") else "")
                + " Catat progres atau janji kirim baru di Stok di Mitra.")
        judul = "mendekati" if jenis == "dekat" else "lewat"
        try:
            dibuat += len(await rp.notify(
                PENGINGAT_TENGGAT, o.get("entity_id") or None, notif_type=NOTIF_TENGGAT,
                ref=f"mko_tenggat:{o['id']}:{s.get('seq')}:{jenis}:{due}",
                title=f"Makloon {judul} tenggat — {nomor} langkah {s.get('seq')}", body=body,
                severity="warning" if jenis == "lewat" else "info", link="makloon-wip", dedupe_scope="ever"))
        except Exception as exc:  # noqa: BLE001 — satu pemberitahuan gagal tidak menghentikan yang lain
            gagal += 1
            log.warning("[makloon_tenggat] pemberitahuan %s langkah %s gagal: %s", nomor, s.get("seq"), exc)
    detail = f"{dibuat} pemberitahuan tenggat makloon" + (f", {gagal} gagal (lihat log)" if gagal else "")
    return {"created": dibuat, "scanned": len(calon), "gagal": gagal, "detail": detail}


# ─── Antrean meja (G3-A, N10-04) ────────────────────────────────────────────────────────────────────────────────────

async def langkah_di_mitra(orders: List[Dict[str, Any]], today: str = "") -> List[Dict[str, Any]]:
    """G3-A (N10-04) — baris posisi (bentuk `_baris`, SAMA dengan layar Stok di Mitra) untuk setiap langkah SPK `orders` yang
    kainnya sedang di mitra (`steps[].status = issued`): umur sejak dikirim, tenggat + `status_tenggat` (H-n per PT dari
    `makloon.peringatan_sebelum_tenggat_hari`), sisa qty/roll dan nilai roll di mitra. Untuk antrean makloon Meja MD dan
    Meja Saya; tanpa ETA, rantai, dan buku besar. Nilai SELALU dihitung — pemanggil menyembunyikannya tanpa `costing.view`."""
    from services.book_date import tanggal_buku
    today = today or tanggal_buku()
    issued = [(o, s) for o in orders for s in sorted(o.get("steps") or [], key=lambda x: int(x.get("seq") or 0))
              if s.get("status") == "issued"]
    rolls = await _roll_di_mitra([s.get("issue_ref") or f"{o['id']}:{s.get('seq')}" for o, s in issued])
    peringatan = await _hari_peringatan(sorted({o.get("entity_id") or "" for o, _s in issued}))
    return [_baris(o, s, rolls.get(s.get("issue_ref") or f"{o['id']}:{s.get('seq')}", {}), today,
                   peringatan.get(o.get("entity_id") or "", 0), ("", "")) for o, s in issued]
