"""RQC-T6 — ongkir retur tanggungan pelanggan untuk retur qc2 (spec
`docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §2 RQ-3c/RQ-3d, §5.5(3)–(4), §6.1 `ongkir_bearer` /
`ongkir_pelanggan[]`, §7, §8, §14 P9).

* Penanggung — `bearer_for(kode, PT)` dari master alasan keluhan (`ongkir_ditanggung`; tanpa field = `kn`), dipotret saat
  retur qc2 dibuat (`return_service.create_return`) dan saat alasan diubah (`set_complaint` → `bearer_patch`) selama
  belum dikunci. Kunci (`ongkir_bearer_locked`, ditulis `return_qc2_approval.before_approve`) BERLAKU hanya bila status
  retur sudah lewat persetujuan (∉ draf / menunggu persetujuan): persetujuan yang gagal sesudah kunci ditulis tidak
  membekukan penanggung (CARRY T2). Penanggung berubah → entri kiriman yang sudah berbiaya disesuaikan
  (`after_bearer_patch` → `resync_bearer`); `sync_share` dan `plan_deduction` selalu membaca penanggung terkini.
* Entri `ongkir_pelanggan[]` (`{id, manifest_id, manifest_number, amount, status, settlement_id, billed_ref, at}`; satu
  per (kiriman, retur), id `"<kiriman>:<retur>"`) ditulis biaya kiriman (`sync_share`): `terbuka` bila uang pelanggan
  belum diproses penuh, sakelar `returns.ongkir_pelanggan_potong_retur` nyala, dan retur tidak sedang dikunci langkah
  lain; selain itu `perlu_ditagih` (P9: Finance membuat nota debit) → `ditagih` (`mark_billed`, rujukan wajib).
* Potongan — `plan_deduction` (rencana penyelesaian qc2, `plan_event`): Σ entri `terbuka` dipotong dari refund tunai →
  saldo → potong piutang (`deduct`, murni); jurnal nota kredit + Cr `retur.ongkir_pendapatan` (`credit_lines`). Langkah
  stok (`apply_deduction`, di bawah kunci saga penyelesaian): entri rencana → `dipotong` sebesar yang benar-benar
  dipotong; sisanya dipecah (`"<entri>:<penyelesaian>"`, `split_from`) — `perlu_ditagih` bila penyelesaian ini yang
  terakhir (semua roll diputus; pengembalian memang tidak cukup), selain itu tetap `terbuka` untuk penyelesaian
  berikutnya; penyelesaian terakhir juga mengubah entri `terbuka` lain → `perlu_ditagih`. Pembalikan
  (`undo_deductions`) mengembalikan perubahan penyelesaian itu: `dipotong` → `terbuka`, bagian pecahan digabung kembali,
  dan nominalnya mengikuti biaya kiriman SEKARANG (P2-C — biaya bisa sudah diubah sesudah dipotong).

Keputusan "tidak dipotong dua kali": entri `dipotong`/`ditagih` tidak pernah berubah nominal. Biaya kiriman diubah →
target = bagian baru − Σ yang sudah dipotong/ditagih; target > 0 masuk satu entri yang masih bisa diubah
(`terbuka`/`perlu_ditagih`, nominal diperbarui di tempat) atau entri selisih baru `"<kiriman>:<retur>:r<rev>"`; target ≤ 0
→ entri yang masih bisa diubah dihapus, kelebihan potong dilaporkan ke alokasi kiriman (`kelebihan`). Semua tulisan =
satu CAS (`ongkir_rev` + status + ada/tidaknya kunci saga) atas larik utuh.
"""
import copy
import inspect
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import from_cents, now_iso, to_cents
from db import db
from services import return_qc2_flow as qflow
from services import return_state as st
from services.atomic_claim import LOCK
from services.return_qc2_flow import galat

TERBUKA, DIPOTONG, PERLU, DITAGIH = "terbuka", "dipotong", "perlu_ditagih", "ditagih"
TETAP = (DIPOTONG, DITAGIH)   # nominal tidak pernah berubah
UBAH = (TERBUKA, PERLU)       # masih bisa disesuaikan biaya kiriman
LABEL_SPLIT = "Dipotong ongkir retur (ditanggung pelanggan)"
LABEL_JURNAL = "Dipotong ongkir retur"
AKUN_PENDAPATAN = "retur.ongkir_pendapatan"
#: status retur yang tidak lagi menunggu uang pelanggan diproses (tidak ada penyelesaian yang bisa memotong)
UANG_SELESAI = tuple(sorted(st.SETTLED_STATES)) + qflow.END_STATUSES
PESAN_RUJUKAN = "Isi rujukan nota debit tagihan ongkir ke pelanggan."
PESAN_BUKAN_ANTRE = "Ongkir {id} berstatus {status} — hanya ongkir yang perlu ditagih yang bisa ditandai ditagih."
PESAN_BERUBAH = "Ongkir pelanggan retur ini baru saja berubah oleh langkah lain — muat ulang lalu ulangi."


# ─── Penanggung ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def bearer_for(complaint_code: str, entity_id: str) -> str:
    """`kn` / `pelanggan` menurut master alasan keluhan PT itu; kode kosong / tak dikenal / tanpa field = `kn`."""
    from services import master_registry as mr
    meta = await mr.complaint_reason_meta(complaint_code, entity_id or "")
    return (meta.get("ongkir_ditanggung") or "kn") if meta else "kn"


def bearer_locked(ret: Dict[str, Any]) -> bool:
    return bool(ret.get("ongkir_bearer_locked")) and ret.get("status") not in (st.DRAFT, st.PENDING_APPROVAL)


async def bearer_patch(ret: Dict[str, Any], complaint_code: str) -> Dict[str, Any]:
    """Field `$set` untuk `set_complaint`: retur qc2 yang penanggungnya belum terkunci dipotret ulang; selain itu {}."""
    if not qflow.is_qc2(ret) or bearer_locked(ret):
        return {}
    return {"ongkir_bearer": await bearer_for(complaint_code, ret.get("entity_id") or "")}


def bearer_of(ret: Dict[str, Any]) -> str:
    return "pelanggan" if (ret or {}).get("ongkir_bearer") == "pelanggan" else "kn"


async def potong_aktif(entity_id: str) -> bool:
    from services import config_resolver
    return bool(await config_resolver.value_of("returns.ongkir_pelanggan_potong_retur", qflow.ctx_pt(entity_id)))


# ─── Hitungan murni ─────────────────────────────────────────────────────────────────────────────────────────────────
def open_amount(ret: Dict[str, Any]) -> float:
    """Σ entri `ongkir_pelanggan` berstatus `terbuka`."""
    return from_cents(sum(to_cents(e.get("amount") or 0) for e in (ret or {}).get("ongkir_pelanggan") or []
                          if e.get("status") == TERBUKA))


def deduct(cash: float, saldo: float, bill: float, ongkir: float) -> Dict[str, float]:
    """Potong `ongkir` dari tunai → saldo → potong piutang (sen bulat). → `{cash, saldo, bill, potong, sisa}`."""
    awal = max(to_cents(ongkir), 0)
    sisa, out = awal, {}
    for nama, nilai in (("cash", cash), ("saldo", saldo), ("bill", bill)):
        ada = max(to_cents(nilai), 0)
        ambil = min(ada, sisa)
        out[nama], sisa = from_cents(ada - ambil), sisa - ambil
    out.update(potong=from_cents(awal - sisa), sisa=from_cents(sisa))
    return out


def credit_lines(plan: Dict[str, Any]) -> List[Tuple[Dict[str, str], float, str]]:
    """Sisi kredit jurnal nota kredit untuk potongan ongkir rencana (baris `account_key`, tanpa remap kode)."""
    potong = round(float((plan or {}).get("ongkir_potong") or 0), 2)
    return [({"account_key": AKUN_PENDAPATAN}, potong, LABEL_JURNAL)] if potong > 0 else []


# ─── Rencana & langkah stok penyelesaian Finance ────────────────────────────────────────────────────────────────────
async def plan_deduction(ret: Dict[str, Any], cash: float, saldo: float, bill: float, *,
                         tetap: Optional[Dict[str, Any]] = None) -> Tuple[float, float, float, Dict[str, Any]]:
    """→ (tunai, saldo, potong piutang) sesudah potongan + tambahan rencana: `ongkir_potong`, `ongkir_sisa`,
    `ongkir_entries` [{id, manifest_id, manifest_number, amount, taken}], `_split`, `_credits` (dibuang pemanggil
    sebelum disimpan). Tanpa entri `terbuka` / penanggung bukan pelanggan / sakelar mati → angka apa adanya, {}.
    `tetap` (G6-C) = rencana yang potongannya sudah dicatat: nominal ongkirnya dipakai lagi, hanya pembagiannya dihitung."""
    if tetap is not None:
        potong = float(tetap.get("ongkir_potong") or 0)
        if potong <= 0:
            return cash, saldo, bill, {}
        d = deduct(cash, saldo, bill, potong)
        return d["cash"], d["saldo"], d["bill"], {
            **{k: tetap[k] for k in ("ongkir_potong", "ongkir_sisa", "ongkir_entries") if k in tetap},
            "_split": [{"kind": "ongkir", "label": LABEL_SPLIT, "amount": potong}], "_credits": credit_lines(tetap)}
    ent = sorted((e for e in ret.get("ongkir_pelanggan") or [] if e.get("status") == TERBUKA),
                 key=lambda e: (str(e.get("at") or ""), str(e.get("id") or "")))
    if not ent or bearer_of(ret) != "pelanggan" or not await potong_aktif(ret.get("entity_id", "")):
        return cash, saldo, bill, {}
    d = deduct(cash, saldo, bill, from_cents(sum(to_cents(e.get("amount") or 0) for e in ent)))
    sisa, rows = to_cents(d["potong"]), []
    for e in ent:
        ambil = min(to_cents(e.get("amount") or 0), sisa)
        sisa -= ambil
        rows.append({"id": e["id"], "manifest_id": e.get("manifest_id", ""),
                     "manifest_number": e.get("manifest_number", ""),
                     "amount": e.get("amount", 0.0), "taken": from_cents(ambil)})
    extra = {"ongkir_potong": d["potong"], "ongkir_sisa": d["sisa"], "ongkir_entries": rows}
    extra["_split"] = [{"kind": "ongkir", "label": LABEL_SPLIT, "amount": d["potong"]}] if d["potong"] > 0 else []
    extra["_credits"] = credit_lines(extra)
    return d["cash"], d["saldo"], d["bill"], extra


def _semua_diputus(ret: Dict[str, Any], plan: Dict[str, Any]) -> bool:
    klaim = [r for it in ret.get("items") or [] for r in it.get("roll_ids") or []]
    putus = set(ret.get("roll_outcomes") or {}) | {r["roll_id"] for r in plan.get("rolls") or []}
    return all(r in putus for r in klaim)


def _ke_antre(e: Dict[str, Any], sid: str) -> Dict[str, Any]:
    return {**e, "status": PERLU, "settlement_id": sid, "prev_status": TERBUKA}


async def apply_deduction(return_id: str, settlement_id: str, plan: Dict[str, Any], *,
                          sekarang: Optional[str] = None) -> None:
    """Langkah stok penyelesaian qc2 (di bawah kunci saga penyelesaian; idempoten — lihat docstring modul)."""
    rencana = {e["id"]: e for e in plan.get("ongkir_entries") or []}
    at = sekarang or now_iso()

    def ubah(ret: Dict[str, Any], entries: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
        akhir = _semua_diputus(ret, plan)
        out, berubah, ada = [], False, set()
        for e in entries:
            ada.add(e.get("id"))
            p = rencana.get(e.get("id"))
            if e.get("status") != TERBUKA or not (p or akhir):
                out.append(e)
                continue
            ambil = to_cents((p or {}).get("taken") or 0)
            if ambil <= 0:
                out.append(_ke_antre(e, settlement_id) if akhir else e)
                berubah = berubah or akhir
                continue
            out.append({**e, "amount": from_cents(ambil), "status": DIPOTONG, "settlement_id": settlement_id})
            sisa = to_cents(e.get("amount") or 0) - ambil
            if sisa > 0:   # pengembalian tidak cukup, atau biaya naik di sela rencana & langkah ini
                out.append({**e, "id": f"{e['id']}:{settlement_id}", "amount": from_cents(sisa),
                            "split_from": e.get("split_from") or e["id"],   # selalu menunjuk entri akar
                            "status": PERLU if akhir else TERBUKA, "settlement_id": settlement_id, "at": at})
            berubah = True
        for pid, p in rencana.items():   # entri rencana sudah dihapus biaya kiriman di sela: potongannya tetap tercatat
            if pid not in ada and to_cents(p.get("taken") or 0) > 0:
                out.append({"id": pid, "manifest_id": p.get("manifest_id", ""),
                            "manifest_number": p.get("manifest_number", ""), "amount": p["taken"], "status": DIPOTONG,
                            "settlement_id": settlement_id, "billed_ref": "", "at": at})
                berubah = True
        return out if berubah else None

    await _tulis(return_id, ubah)


async def undo_deductions(return_id: str, settlement_ids: List[str]) -> None:
    """Pembalikan penyelesaian qc2 (`reverse_all`): setiap entri yang keadaannya ditulis penyelesaian itu (`dipotong`,
    dialihkan ke `perlu_ditagih`, atau bagian sisa `terbuka`) dan belum `ditagih` kembali `terbuka`; bagian pecahan
    digabung ke entri akarnya (`split_from`) sehingga satu (kiriman, retur) kembali satu entri. Yang sudah `ditagih`
    tetap. P2-C — nominal yang terbuka lagi = bagian biaya kiriman sekarang, bukan yang dulu dipotong. Idempoten."""
    sids = set(settlement_ids or [])

    async def ubah(ret: Dict[str, Any], entries: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
        balik = [e for e in entries if e.get("settlement_id") in sids and e.get("status") in (DIPOTONG, PERLU, TERBUKA)]
        if not balik:
            return None
        grup: Dict[str, List[Dict[str, Any]]] = {}
        for e in balik:
            grup.setdefault(e.get("split_from") or e["id"], []).append(e)
        induk: Dict[int, int] = {}   # id objek entri yang dipertahankan → nominal gabungan (sen)
        for akar, es in grup.items():
            pilih = next((e for e in es if e["id"] == akar), es[0])
            induk[id(pilih)] = sum(to_cents(e.get("amount") or 0) for e in es)
        dibalik = {id(e) for e in balik}
        out = []
        for e in entries:
            if id(e) in induk:
                bersih = {k: v for k, v in e.items() if k != "prev_status"}
                out.append({**bersih, "amount": from_cents(induk[id(e)]), "status": TERBUKA, "settlement_id": ""})
            elif id(e) not in dibalik:
                out.append(e)
        for mid, bagian in (await _bagian_kini(ret)).items():
            if any(e.get("manifest_id") == mid for e in balik):
                out = _setel(out, mid, bagian)[0]
        return out

    ret = await _tulis(return_id, ubah)
    for mid, bagian in (await _bagian_kini(ret)).items():   # kelebihan potong yang dulu dilaporkan ikut disamakan
        lebih = from_cents(max(-_setel(ret.get("ongkir_pelanggan") or [], mid, bagian)[1], 0))
        await db.return_manifests.update_one({"id": mid, "allocations": {"$elemMatch": {"return_id": return_id, "kelebihan": {"$ne": lebih}}}},
                                             {"$set": {"allocations.$.kelebihan": lebih}})


async def _bagian_kini(ret: Dict[str, Any]) -> Dict[str, int]:
    """{kiriman: bagian biaya yang ditanggung pelanggan retur ini sekarang, dalam sen} dari kiriman yang sudah berbiaya."""
    out: Dict[str, int] = {}
    async for m in db.return_manifests.find({"allocations.return_id": ret["id"], "status": {"$ne": "cancelled"}, "cost.rev": {"$gt": 0}},
                                            {"_id": 0, "id": 1, "allocations": 1}):
        a = next(x for x in m["allocations"] if x.get("return_id") == ret["id"])
        out[m["id"]] = to_cents(a.get("amount") or 0) if bearer_of(ret) == "pelanggan" else 0
    return out


def _setel(entries: List[Dict[str, Any]], mid: str, bagian: int, status: str = "") -> Tuple[List[Dict[str, Any]], int]:
    """Entri kiriman `mid` yang masih bisa diubah dijadikan satu, senilai `bagian` − yang sudah dipotong/ditagih (≤ 0 = dihapus);
    `status` kosong = tetap. → (larik, nilai itu; negatif = kelebihan potong)."""
    milik = [e for e in entries if e.get("manifest_id") == mid]
    target = bagian - sum(to_cents(e.get("amount") or 0) for e in milik if e.get("status") in TETAP)
    ubahan = [e for e in milik if e.get("status") in UBAH]
    buang = {id(e) for e in ubahan}
    pilih = ubahan[0] if ubahan and target > 0 else None
    return [{**e, "amount": from_cents(target), "status": status or e.get("status")} if e is pilih else e
            for e in entries if e is pilih or id(e) not in buang], target


# ─── Biaya kiriman & antrean tagih ──────────────────────────────────────────────────────────────────────────────────
async def sync_share(manifest: Dict[str, Any], return_id: str, share: float, *, rev: int,
                     sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Bagian biaya kiriman `manifest` satu retur (`share` = alokasi per roll) → entri `ongkir_pelanggan` (lihat docstring
    modul). Penanggung dibaca dari dokumen retur TERKINI di dalam CAS: bukan `pelanggan` → bagian pelanggan 0 (entri yang
    masih bisa diubah dihapus). → `{"kelebihan": nominal yang sudah dipotong/ditagih melebihi bagian pelanggan}`."""
    mid, at = manifest["id"], sekarang or now_iso()
    potong = await potong_aktif(manifest.get("entity_id", ""))
    info = {"kelebihan": 0.0}

    def ubah(ret: Dict[str, Any], entries: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
        bagian = to_cents(share) if bearer_of(ret) == "pelanggan" else 0
        selesai = not potong or ret.get("status") in UANG_SELESAI
        out, target = _setel(entries, mid, bagian, PERLU if selesai else "")   # di bawah kunci langkah lain: status tetap
        info["kelebihan"] = from_cents(max(-target, 0))
        if target > 0 and not any(e.get("manifest_id") == mid and e.get("status") in UBAH for e in entries):
            eid = f"{mid}:{return_id}"
            eid = f"{eid}:r{rev}" if any(e.get("id") == eid for e in entries) else eid
            boleh = not selesai and LOCK not in ret
            out = entries + [{"id": eid, "manifest_id": mid, "manifest_number": manifest.get("number", ""),
                              "amount": from_cents(target), "status": TERBUKA if boleh else PERLU, "settlement_id": "",
                              "billed_ref": "", "at": at}]
        return out if out != entries else None

    await _tulis(return_id, ubah)
    return info


async def resync_bearer(return_id: str, *, sekarang: Optional[str] = None) -> None:
    """Penanggung retur berubah (alasan diubah sebelum dikunci): entri ongkir tiap kiriman berbiaya yang memuat retur ini
    disesuaikan ke penanggung terkini (`sync_share`), alokasi kiriman diperbarui (`bearer`, `kelebihan`)."""
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0, "ongkir_bearer": 1}) or {}
    async for m in db.return_manifests.find({"rolls.return_id": return_id, "status": {"$ne": "cancelled"},
                                             "cost.rev": {"$gt": 0}}, {"_id": 0}):
        a = next((x for x in m.get("allocations") or [] if x.get("return_id") == return_id), None)
        if not a:
            continue
        info = await sync_share(m, return_id, float(a.get("amount") or 0), rev=int(m["cost"]["rev"]), sekarang=sekarang)
        await db.return_manifests.update_one(
            {"id": m["id"], "allocations.return_id": return_id},
            {"$set": {"allocations.$.bearer": bearer_of(ret), "allocations.$.kelebihan": info["kelebihan"]}})


async def after_bearer_patch(ret: Dict[str, Any], patch: Dict[str, Any]) -> None:
    """Dipasang di `return_service.set_complaint` SESUDAH penanggung ditulis: berubah → `resync_bearer`."""
    if patch.get("ongkir_bearer") and patch["ongkir_bearer"] != bearer_of(ret):
        await resync_bearer(ret["id"])


async def mark_billed(return_id: str, entry_id: str, reference: str, actor: Dict[str, Any], *,
                      sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Finance (`sales_return.post`) menandai ongkir `perlu_ditagih` → `ditagih` (rujukan nota debit wajib)."""
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    qflow.wajib_qc2(ret)
    rujukan = str(reference or "").strip()[:120]
    if not rujukan:
        raise galat(400, "ALASAN_WAJIB", PESAN_RUJUKAN)
    if not any(e.get("id") == entry_id for e in ret.get("ongkir_pelanggan") or []):
        raise HTTPException(status_code=404, detail="Ongkir pelanggan tidak ditemukan di retur ini.")
    at, who = sekarang or now_iso(), actor.get("name") or actor.get("email") or ""

    def ubah(r: Dict[str, Any], entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        cur = next((e for e in entries if e.get("id") == entry_id), {})
        if cur.get("status") != PERLU:
            raise HTTPException(status_code=409, detail=PESAN_BUKAN_ANTRE.format(id=entry_id, status=cur.get("status")))
        cur.update(status=DITAGIH, billed_ref=rujukan, billed_by=who, billed_at=at)
        return entries

    doc = await _tulis(return_id, ubah)
    return {"id": return_id, "number": doc.get("number", ""), "ongkir_pelanggan": doc.get("ongkir_pelanggan") or []}


async def _tulis(return_id: str, ubah: Callable[[Dict[str, Any], List[Dict[str, Any]]], Any]) -> Dict[str, Any]:
    """SATU penulis `ongkir_pelanggan`: baca → `ubah(retur, salinan larik)` → CAS `ongkir_rev` + status + ada/tidaknya
    kunci saga (keputusan `terbuka` bergantung keduanya). `None` = tanpa perubahan. `updated_at` sengaja tidak disentuh
    (CAS putusan T2 memakainya). Kalah 5× → 409."""
    for _ in range(5):
        ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
        if not ret:
            raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
        baru = ubah(ret, copy.deepcopy(ret.get("ongkir_pelanggan") or []))
        if inspect.isawaitable(baru):   # yang membaca dokumen lain dibaca ulang tiap percobaan
            baru = await baru
        if baru is None:
            return ret
        rev = ret.get("ongkir_rev")
        res = await db.sales_returns.update_one(
            {"id": return_id, "status": ret.get("status"), LOCK: {"$exists": LOCK in ret},
             "ongkir_rev": rev if rev is not None else {"$exists": False}},
            {"$set": {"ongkir_pelanggan": baru, "ongkir_rev": int(rev or 0) + 1}})
        if res.matched_count:
            return {**ret, "ongkir_pelanggan": baru, "ongkir_rev": int(rev or 0) + 1}
    raise HTTPException(status_code=409, detail=PESAN_BERUBAH)
