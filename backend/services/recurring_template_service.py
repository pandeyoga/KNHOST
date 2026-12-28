"""G6-A (VB-3; rancangan `docs/superpowers/specs/2026-11-29-vendor-biaya-design.md` §5.7; keputusan F7 "lahir draf tiap
bulan lalu disetujui, berhenti di akhir kontrak, nominal bisa diubah sebelum disetujui", F2, M23) — TEMPLAT BERULANG.

Koleksi `recurring_templates` (id `rtpl_…`, per PT): `kind` `tagihan` (tagihan biaya ke pemasok non-produk) | `jurnal`
(usulan jurnal, mis. akrual atau beban dibayar di muka — M19). Templat TIDAK pernah memposting: job `recurring_drafts`
(`lahirkan`) melahirkan DRAF dokumen asli — tagihan biaya `draft` (`expense_bill_service.terbit_dari_templat`) atau usulan
jurnal `draft` (`journal_proposal_service.draf_dari_templat`) — yang lalu diubah/diajukan/disetujui lewat pintunya sendiri.

Satu draf per templat × periode (ulang, serentak, mati di tengah, zona waktu):
  1. KLAIM templat: CAS `{status: aktif, next_period: P, lahir_klaim kosong/basi}` → `lahir_klaim {period, token, at}`;
  2. draf ber-id TETAP `<awalan>_rec_<sha1(templat:P)>` + `recurring_key = "<templat>:<P>"` (indeks unik wajib-ada
     `uq_recurring_key`); sudah ada (termasuk yang dibatalkan) → dianggap lahir;
  3. MAJUKAN `next_period` bersyarat token klaim + catat riwayat.
Hari = tanggal buku WIB (`book_date`). Periode P lahir bila hari terbit P ≤ hari ini dan P ≤ bulan `berakhir`; periode
yang terlewat (server mati) dilahirkan satu per periode, tertua dulu. Sesudah `berakhir` → `selesai`. Jeda → lanjut:
`next_period` = bulan berjalan, periode yang dilewati dicatat di riwayat (tidak menyusul).

M23 — tanggal lahir yang jatuh di periode TERTUTUP → tanggal terbuka pertama sesudahnya (`tanggal_terbuka`), dengan jejak
`dipindah_dari`; draf seperti itu tampil di butir tutup buku `draf_berulang`.
"""
from __future__ import annotations

import calendar
import hashlib
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso, safe_doc
from db import db

COLL = "recurring_templates"
TAGIHAN, JURNAL = "tagihan", "jurnal"
KINDS = (TAGIHAN, JURNAL)
AKTIF, JEDA, SELESAI = "aktif", "jeda", "selesai"
STATUS_LABEL = {AKTIF: "Aktif", JEDA: "Dijeda", SELESAI: "Selesai"}
NOMINAL_MODES = ("tetap", "perkiraan")
#: Batas teknis kunci lahir basi (detik) — proses yang mati sesudah klaim; bukan aturan bisnis.
KLAIM_BASI_DETIK = 300
#: Batas teknis periode yang dilahirkan per templat per jalan job (server mati sangat lama tetap menyusul bertahap).
BATAS_PERIODE_PER_JALAN = 24
_RX_BULAN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _galat(kode: int, pesan: str) -> HTTPException:
    return HTTPException(status_code=kode, detail=pesan)


# ─── Periode & tanggal ────────────────────────────────────────────────────────────────────────────────────────────
def bulan_dari(tgl: date) -> str:
    return f"{tgl.year:04d}-{tgl.month:02d}"


def periode_berikut(p: str) -> str:
    y, m = int(p[:4]), int(p[5:7])
    return f"{y + (m // 12):04d}-{(m % 12) + 1:02d}"


def tanggal_lahir(t: Dict[str, Any], period: str) -> date:
    y, m = int(period[:4]), int(period[5:7])
    return date(y, m, min(int(t.get("hari_terbit") or 1), calendar.monthrange(y, m)[1]))


def _hari_ini() -> date:
    from services.book_date import tanggal_buku
    return date.fromisoformat(tanggal_buku())


async def tanggal_terbuka(entity_id: str, tgl: str) -> Tuple[str, str]:
    """M23 — tanggal ≥ `tgl` di luar periode tertutup PT. → (tanggal, `dipindah_dari` = `tgl` bila dipindah, else "")."""
    from services import closing_service as cs
    kini = tgl
    for _ in range(36):   # batas teknis: paling banyak 3 tahun periode tertutup berturut-turut
        st = await cs.status_for_date(kini, entity_id)
        if not st.get("closed"):
            return kini, ("" if kini == tgl else tgl)
        _mulai, akhir = await cs.period_bounds(st["period_type"], st["period_key"], entity_id)
        kini = (date.fromisoformat(akhir) + timedelta(days=1)).isoformat()
    return kini, ("" if kini == tgl else tgl)


def id_draf(kind: str, recurring_key: str) -> str:
    awalan = "vbill" if kind == TAGIHAN else "jprop"
    return f"{awalan}_rec_{hashlib.sha1(recurring_key.encode()).hexdigest()[:16]}"


# ─── Validasi isi templat ─────────────────────────────────────────────────────────────────────────────────────────
def _nama(v: Any) -> str:
    s = str(v or "").strip()
    if not 3 <= len(s) <= 120:
        raise _galat(400, "Nama templat wajib diisi (3–120 huruf).")
    return s


def _hari_terbit(v: Any) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        n = 0
    if not 1 <= n <= 28:
        raise _galat(400, "Tanggal terbit tiap bulan harus 1–28 (supaya ada di setiap bulan).")
    return n


def _mulai(v: Any, *, boleh_lampau: bool = False) -> str:
    s = str(v or "").strip()
    if not _RX_BULAN.match(s):
        raise _galat(400, "Bulan mulai harus berbentuk TTTT-BB, mis. 2026-12.")
    if not boleh_lampau and s < bulan_dari(_hari_ini()):
        raise _galat(400, "Bulan mulai tidak boleh sebelum bulan ini — draf bulan lalu dibuat sebagai dokumen biasa.")
    return s


def _berakhir(v: Any, kind: str, mulai: str) -> str:
    s = str(v or "").strip()
    if not s:
        if kind == TAGIHAN:
            raise _galat(400, "Isi tanggal berakhir kontrak — templat tagihan berhenti pada bulan itu.")
        return ""
    try:
        d = date.fromisoformat(s)
    except ValueError as exc:
        raise _galat(400, "Tanggal berakhir tidak dikenali (TTTT-BB-HH).") from exc
    if bulan_dari(d) < mulai:
        raise _galat(400, "Tanggal berakhir tidak boleh sebelum bulan mulai.")
    return s


def _mode(v: Any) -> str:
    m = str(v or "tetap")
    if m not in NOMINAL_MODES:
        raise _galat(400, "Jenis nominal harus tetap atau perkiraan (perkiraan = sesuaikan dengan tagihan nyata).")
    return m


def _jatuh_tempo_hari(v: Any) -> int:
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        n = -1
    if not 0 <= n <= 365:
        raise _galat(400, "Jatuh tempo 0–365 hari sesudah tanggal tagihan (0 = ikut termin pemasok).")
    return n


async def _isi_tagihan(body: Dict[str, Any], entity_id: str, mulai: str) -> Dict[str, Any]:
    """Isi tagihan templat diperiksa dengan aturan tagihan biaya (pemasok non-produk aktif, akun beban aktif, PPN pada
    tanggal terbit pertama) — `expense_bill_service._isi` tanpa tulisan."""
    from services import expense_bill_service as ebs
    await ebs.periksa_aktif(entity_id)
    contoh = tanggal_lahir({"hari_terbit": body["hari_terbit"]}, mulai).isoformat()
    isi = await ebs._isi({"vendor_id": body.get("vendor_id"), "supplier_invoice_no": "", "bill_date": contoh,
                          "lines": body.get("lines") or [], "tax_mode": body.get("tax_mode") or "non_ppn",
                          "ppn_amount": body.get("ppn_amount") or 0}, entity_id, jarak=False)   # terbit pertama boleh jauh di depan
    return {"vendor_id": isi["supplier_id"], "vendor_name": isi["supplier_name"],
            "lines": [{"description": it["description"], "expense_account_code": it["expense_account_code"],
                       "expense_account_name": it.get("expense_account_name", ""), "amount": it["line_total"]}
                      for it in isi["items"]],
            "tax_mode": isi["tax_mode"], "ppn_amount": isi["ppn_amount"], "total": isi["grand_total"]}


async def _isi_jurnal(body: Dict[str, Any], entity_id: str, mulai: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import journal_proposal_service as jps
    return await jps.periksa_isi_templat(body, entity_id, tanggal_lahir({"hari_terbit": body["hari_terbit"]}, mulai),
                                         actor)


async def _isi(kind: str, body: Dict[str, Any], entity_id: str, mulai: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    return await (_isi_tagihan(body, entity_id, mulai) if kind == TAGIHAN
                  else _isi_jurnal(body, entity_id, mulai, actor))


def _jejak(aksi: str, actor: Dict[str, Any], **lain: Any) -> Dict[str, Any]:
    return {"at": now_iso(), "aksi": aksi, "oleh": actor.get("name", "Sistem"), "oleh_id": actor.get("id", ""), **lain}


# ─── Buat · ubah · jeda · lanjut · akhiri ─────────────────────────────────────────────────────────────────────────
async def buat(kind: str, body: Dict[str, Any], actor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    from dependencies import audit
    if kind not in KINDS:
        raise _galat(400, "Jenis templat tidak dikenal.")
    b = dict(body or {})
    b["hari_terbit"] = _hari_terbit(b.get("hari_terbit"))
    nama = _nama(b.get("name"))
    mulai = _mulai(b.get("mulai"))
    doc = {"id": new_id("rtpl"), "kind": kind, "entity_id": entity_id, "name": nama,
           "nominal_mode": _mode(b.get("nominal_mode")), "hari_terbit": b["hari_terbit"],
           "jatuh_tempo_hari": _jatuh_tempo_hari(b.get("jatuh_tempo_hari")) if kind == TAGIHAN else 0,
           "mulai": mulai, "berakhir": _berakhir(b.get("berakhir"), kind, mulai),
           **await _isi(kind, b, entity_id, mulai, actor),
           "status": AKTIF, "next_period": mulai, "versi": 1, "editors": [],
           "created_by_id": actor.get("id", ""), "created_by_name": actor.get("name", ""),
           "created_at": now_iso(), "updated_at": now_iso(), "riwayat": [_jejak("dibuat", actor)]}
    await db[COLL].insert_one(dict(doc))
    await audit(actor.get("name", ""), "recurring_template_created", COLL, doc["id"],
                {"kind": kind, "name": nama, "total": doc.get("total"), "mulai": mulai, "berakhir": doc["berakhir"]})
    return tampil(doc)


async def ambil(tid: str) -> Optional[Dict[str, Any]]:
    d = await db[COLL].find_one({"id": tid or "__none__"}, {"_id": 0})
    return safe_doc(d) if d else None


def tampil(t: Dict[str, Any]) -> Dict[str, Any]:
    out = safe_doc(dict(t))
    out.pop("lahir_klaim", None)
    out["status_label"] = STATUS_LABEL.get(out.get("status"), out.get("status") or "")
    return out


_UBAH = ("name", "lines", "tax_mode", "ppn_amount", "nominal_mode", "hari_terbit", "jatuh_tempo_hari", "berakhir",
         "vendor_id", "description")


async def ubah(t: Dict[str, Any], body: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Ubah templat aktif/dijeda: hanya draf yang BELUM lahir yang memakai isi baru (draf yang ada tidak disentuh)."""
    from dependencies import audit
    from pymongo import ReturnDocument
    if t.get("status") == SELESAI:
        raise _galat(409, "Templat sudah selesai — buat templat baru.")
    b = {k: v for k, v in (body or {}).items() if k in _UBAH}
    if not b:
        return tampil(t)
    gabung = {**t, **b}
    gabung["hari_terbit"] = _hari_terbit(gabung.get("hari_terbit"))
    sesudah: Dict[str, Any] = {"name": _nama(gabung.get("name")), "nominal_mode": _mode(gabung.get("nominal_mode")),
                               "hari_terbit": gabung["hari_terbit"]}
    if t["kind"] == TAGIHAN:
        sesudah["jatuh_tempo_hari"] = _jatuh_tempo_hari(gabung.get("jatuh_tempo_hari"))
    sesudah["berakhir"] = _berakhir(gabung.get("berakhir"), t["kind"], t["mulai"])
    if sesudah["berakhir"] and bulan_dari(date.fromisoformat(sesudah["berakhir"])) < _periode_sebelum(t["next_period"]):
        raise _galat(400, "Tanggal berakhir tidak boleh sebelum bulan draf terakhir yang sudah lahir.")
    sesudah.update(await _isi(t["kind"], gabung, t["entity_id"], max(t["next_period"], bulan_dari(_hari_ini())), actor))
    sebelum = {k: t.get(k) for k in sesudah}
    baru = await db[COLL].find_one_and_update(
        {"id": t["id"], "versi": t.get("versi", 1), "status": {"$ne": SELESAI}},
        {"$set": {**sesudah, "updated_at": now_iso(),
                  # tanggal berakhir berubah (kontrak diperpanjang) → pengingat akhir bisa terkirim lagi
                  **({"pengingat_akhir_at": ""} if sesudah["berakhir"] != t.get("berakhir") else {})},
         "$inc": {"versi": 1},
         "$addToSet": {"editors": actor.get("id", "")},
         "$push": {"riwayat": _jejak("ubah", actor, versi=int(t.get("versi", 1)) + 1,
                                     sebelum={k: sebelum[k] for k in ("total", "name", "hari_terbit") if k in sebelum},
                                     sesudah={k: sesudah[k] for k in ("total", "name", "hari_terbit") if k in sesudah})}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:
        raise _galat(409, "Templat baru saja diubah orang lain. Muat ulang lalu ulangi.")
    await audit(actor.get("name", ""), "recurring_template_updated", COLL, t["id"],
                {k: sesudah.get(k) for k in ("name", "total", "berakhir")},
                before={k: sebelum.get(k) for k in ("name", "total", "berakhir")})
    return tampil(baru)


def _periode_sebelum(p: str) -> str:
    y, m = int(p[:4]), int(p[5:7])
    return f"{y - (1 if m == 1 else 0):04d}-{12 if m == 1 else m - 1:02d}"


async def _ganti_status(t: Dict[str, Any], dari: Tuple[str, ...], ke: str, actor: Dict[str, Any], jejak: Dict[str, Any],
                        lain: Optional[Dict[str, Any]] = None, pesan: str = "") -> Dict[str, Any]:
    from dependencies import audit
    from pymongo import ReturnDocument
    if t.get("status") not in dari:
        raise _galat(409, pesan or f"Templat berstatus {STATUS_LABEL.get(t.get('status'), t.get('status'))}.")
    baru = await db[COLL].find_one_and_update(
        {"id": t["id"], "status": {"$in": list(dari)}},
        {"$set": {"status": ke, "updated_at": now_iso(), **(lain or {})}, "$push": {"riwayat": jejak}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:
        raise _galat(409, "Templat baru saja berubah. Muat ulang lalu ulangi.")
    await audit(actor.get("name", ""), f"recurring_template_{jejak['aksi']}", COLL, t["id"], {"status": ke})
    return tampil(baru)


async def jeda(t: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    return await _ganti_status(t, (AKTIF,), JEDA, actor, _jejak("jeda", actor), pesan="Hanya templat aktif yang bisa "
                                                                                       "dijeda.")


async def lanjut(t: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Jeda → aktif. `next_period` = bulan berjalan (tidak menyusul); periode yang dilewati dicatat di riwayat."""
    kini = bulan_dari(_hari_ini())
    nxt = t.get("next_period") or kini
    dilewati: List[str] = []
    p = nxt
    while p < kini:
        dilewati.append(p)
        p = periode_berikut(p)
    return await _ganti_status(t, (JEDA,), AKTIF, actor, _jejak("lanjut", actor, dilewati=dilewati),
                               {"next_period": max(nxt, kini)}, pesan="Hanya templat yang dijeda bisa dilanjutkan.")


async def akhiri(t: Dict[str, Any], actor: Dict[str, Any], alasan: str) -> Dict[str, Any]:
    alasan = (alasan or "").strip()
    if len(alasan) < 5:
        raise _galat(400, "Alasan mengakhiri templat wajib diisi (min. 5 karakter).")
    return await _ganti_status(t, (AKTIF, JEDA), SELESAI, actor, _jejak("akhiri", actor, alasan=alasan),
                               pesan="Templat sudah selesai.")


async def daftar(kind: str, scope: Dict[str, Any], status: str = "", page: int = 1,
                 page_size: int = 20) -> Dict[str, Any]:
    q: Dict[str, Any] = {**(scope or {}), "kind": kind}
    if status:
        q["status"] = status
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 20), 100))
    total = await db[COLL].count_documents(q)
    rows = await db[COLL].find(q, {"_id": 0}).sort([("status", 1), ("name", 1), ("id", 1)]).skip((page - 1) * page_size) \
        .to_list(page_size)
    ids = [r["id"] for r in rows]
    draf = await _draf_terakhir(kind, ids)
    items = [{**tampil(r), "draf_terakhir": draf.get(r["id"])} for r in rows]
    return {"items": items, "total": total, "page": page, "page_size": page_size, "has_more": page * page_size < total}


async def _draf_terakhir(kind: str, ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """Draf/dokumen terakhir yang lahir per templat (nomor, periode, status) untuk kolom "draf bulan ini" di layar."""
    out: Dict[str, Dict[str, Any]] = {}
    if not ids:
        return out
    coll = "vendor_bills" if kind == TAGIHAN else "journal_proposals"
    async for d in db[coll].find({"recurring_template_id": {"$in": ids}},
                                 {"_id": 0, "id": 1, "recurring_template_id": 1, "period": 1, "status": 1,
                                  "bill_number": 1}).sort("period", -1):
        # Usulan jurnal tidak bernomor (nomor jurnal lahir saat disetujui) → layar menulis bulan & status saja.
        out.setdefault(d["recurring_template_id"], {"id": d["id"], "nomor": d.get("bill_number") or "",
                                                    "period": d.get("period") or "", "status": d.get("status") or ""})
    return out


async def draf_templat(t: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Riwayat draf satu templat (terbaru dulu)."""
    coll = "vendor_bills" if t["kind"] == TAGIHAN else "journal_proposals"
    proj = {"_id": 0, "id": 1, "period": 1, "status": 1, "bill_number": 1, "bill_date": 1, "grand_total": 1,
            "total_debit": 1, "dipindah_dari": 1, "payload.date": 1}
    return [safe_doc(d) async for d in db[coll].find({"recurring_template_id": t["id"]}, proj).sort("period", -1)]


# ─── Job: lahirkan draf ───────────────────────────────────────────────────────────────────────────────────────────
async def _klaim(t: Dict[str, Any], period: str) -> Optional[str]:
    token = new_id("rlk")
    basi = (datetime.now(timezone.utc) - timedelta(seconds=KLAIM_BASI_DETIK)).isoformat()
    res = await db[COLL].update_one(
        {"id": t["id"], "status": AKTIF, "next_period": period,
         "$or": [{"lahir_klaim": {"$exists": False}}, {"lahir_klaim.at": {"$lt": basi}}]},
        {"$set": {"lahir_klaim": {"period": period, "token": token, "at": now_iso()}}})
    return token if res.modified_count else None


async def _lepas(t: Dict[str, Any], token: str, catatan: Optional[Dict[str, Any]] = None) -> None:
    await db[COLL].update_one({"id": t["id"], "lahir_klaim.token": token},
                              {"$unset": {"lahir_klaim": ""}, **({"$set": catatan} if catatan else {})})


async def _beri_tahu(t: Dict[str, Any], judul: str, pesan: str, *, jenis: str, ref: str,
                     severity: str = "info") -> None:
    """Pemberitahuan ke PEMBUAT templat (akun tertentu, bukan nama peran). Satu kali per `ref`. Gagal kirim tidak
    menggagalkan job."""
    if not t.get("created_by_id"):
        return
    try:
        from services import notification_service as ns
        await ns.create_notification(
            notif_type=jenis, title=judul, body=pesan, severity=severity,
            link="recurring-bills" if t["kind"] == TAGIHAN else "recurring-journals", entity_id=t.get("entity_id"),
            recipient_role="", recipient_user=t["created_by_id"], ref=ref, dedupe_scope="ever")
    except Exception:  # noqa: BLE001
        pass


async def _lahirkan_satu(t: Dict[str, Any], period: str, tgl: date) -> str:
    """→ `lahir` | `dipegang` (proses lain sedang melahirkan) | `dilewati` (PT mematikan tagihan biaya) | `gagal`."""
    from services.periodic_posting import label_periode
    token = await _klaim(t, period)
    if not token:
        return "dipegang"
    key = f"{t['id']}:{period}"
    try:
        if t["kind"] == TAGIHAN:
            from services import expense_bill_service as ebs
            if not await ebs.aktif(t["entity_id"]):
                await _lepas(t, token, {"terakhir_dilewati": {"period": period, "at": now_iso(),
                                                              "alasan": "Tagihan biaya dimatikan di PT ini."}})
                return "dilewati"
            tanggal, dipindah = await tanggal_terbuka(t["entity_id"], tgl.isoformat())
            doc = await ebs.terbit_dari_templat(t, period, tanggal, bill_id=id_draf(TAGIHAN, key), recurring_key=key,
                                                dipindah_dari=dipindah)
            nomor = doc.get("bill_number") or doc["id"]
        else:
            from services import journal_proposal_service as jps
            from services.periodic_posting import journal_date
            tanggal, dipindah = await tanggal_terbuka(t["entity_id"], await journal_date(t["entity_id"], period))
            doc = await jps.draf_dari_templat(t, period, tanggal, prop_id=id_draf(JURNAL, key), recurring_key=key,
                                              dipindah_dari=dipindah)
            nomor = doc["id"]
    except HTTPException as exc:   # isi templat tidak lagi sah (pemasok/akun nonaktif, PPN, periode) — coba lagi besok
        await _lepas(t, token, {"terakhir_gagal": {"period": period, "at": now_iso(), "alasan": str(exc.detail)[:300]}})
        return "gagal"
    except Exception as exc:  # noqa: BLE001 — satu templat gagal tidak menghentikan templat lain
        await _lepas(t, token, {"terakhir_gagal": {"period": period, "at": now_iso(), "alasan": str(exc)[:300]}})
        return "gagal"
    res = await db[COLL].update_one(
        {"id": t["id"], "lahir_klaim.token": token},
        {"$set": {"next_period": periode_berikut(period), "updated_at": now_iso()},
         "$unset": {"lahir_klaim": "", "terakhir_gagal": "", "terakhir_dilewati": ""},
         "$push": {"riwayat": _jejak("lahir", {"name": "Sistem"}, period=period, dokumen_id=doc["id"], nomor=nomor,
                                     tanggal=tanggal, dipindah_dari=dipindah)}})
    if res.modified_count:
        await _beri_tahu(t, "Draf berulang siap diperiksa",
                         f"{t.get('name')}: draf {label_periode(period)} ({nomor}) lahir"
                         + (f", tanggal dipindah dari {dipindah} karena periodenya sudah ditutup" if dipindah else "")
                         + ". Periksa nominalnya lalu ajukan.", jenis="recurring_draft", ref=f"recurring_draft:{key}")
    return "lahir"


async def _selesaikan(t: Dict[str, Any], period: str) -> bool:
    res = await db[COLL].update_one(
        {"id": t["id"], "status": AKTIF, "next_period": period},
        {"$set": {"status": SELESAI, "updated_at": now_iso()},
         "$push": {"riwayat": _jejak("selesai", {"name": "Sistem"}, alasan="Melewati tanggal berakhir kontrak.")}})
    if res.modified_count:
        await _beri_tahu(t, "Templat berulang selesai",
                         f"{t.get('name')}: kontrak berakhir {t.get('berakhir')} — tidak ada draf baru.",
                         jenis="recurring_end", ref=f"recurring_end:{t['id']}")
    return bool(res.modified_count)


K_PENGINGAT = "tagihan_biaya.pengingat_akhir_templat_hari"


async def ingatkan_akhir(t: Dict[str, Any], hari: date) -> bool:
    """09-NL-07 — pengingat SATU kali ke pembuat templat bila `berakhir` ≤ n hari lagi (n = `K_PENGINGAT` PT templat;
    0 = tanpa pengingat). Klaim `pengingat_akhir_at` bersyarat kosong → tidak ganda walau job jalan berkali-kali."""
    from services.nilai_pengaturan import nilai
    if not t.get("berakhir") or t.get("pengingat_akhir_at"):
        return False
    n = int(await nilai(K_PENGINGAT, t.get("entity_id") or ""))
    sisa = (date.fromisoformat(t["berakhir"]) - hari).days
    if n <= 0 or sisa > n or sisa < 0:
        return False
    res = await db[COLL].update_one({"id": t["id"], "pengingat_akhir_at": {"$in": [None, ""]}},   # None = belum ada
                                    {"$set": {"pengingat_akhir_at": now_iso()}})
    if not res.modified_count:
        return False
    await _beri_tahu(t, "Templat berulang segera berakhir",
                     f"{t.get('name')}: berakhir {t['berakhir']} ({sisa} hari lagi). Perpanjang tanggal berakhirnya "
                     "atau buat templat baru bila kontraknya diperpanjang.", jenis="recurring_end_soon",
                     ref=f"recurring_end_soon:{t['id']}", severity="warning")
    return True


async def lahirkan(tanggal: Optional[date] = None) -> Dict[str, Any]:
    """Job `recurring_drafts`: lahirkan draf semua templat aktif sampai `tanggal` (bawaan hari ini WIB). Idempoten."""
    hari = tanggal or _hari_ini()
    bulan = bulan_dari(hari)
    hasil: Dict[str, int] = {"lahir": 0, "dipegang": 0, "dilewati": 0, "gagal": 0, "selesai": 0, "diingatkan": 0}
    dipindai = 0
    async for t in db[COLL].find({"status": AKTIF}, {"_id": 0}):
        dipindai += 1
        hasil["diingatkan"] += int(await ingatkan_akhir(t, hari))
        for _ in range(BATAS_PERIODE_PER_JALAN):
            p = t.get("next_period") or t.get("mulai")
            if not p or p > bulan or tanggal_lahir(t, p) > hari:
                break
            if t.get("berakhir") and p > t["berakhir"][:7]:
                hasil["selesai"] += int(await _selesaikan(t, p))
                break
            r = await _lahirkan_satu(t, p, tanggal_lahir(t, p))
            hasil[r] += 1
            if r != "lahir":
                break
            t = await db[COLL].find_one({"id": t["id"]}, {"_id": 0}) or t
    return {**hasil, "scanned": dipindai,
            "detail": f"{hasil['lahir']} draf berulang lahir dari {dipindai} templat aktif"
                      + (f", {hasil['gagal']} gagal (lihat templatnya)" if hasil["gagal"] else "")}


async def job_recurring_drafts() -> Dict[str, Any]:
    """Job penjadwal `recurring_drafts` (06:40 WIB): lahirkan draf yang jatuh tempo."""
    return await lahirkan()
