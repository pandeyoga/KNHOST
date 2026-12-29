"""Tahanan roll: SATU pintu, dan tiap tahanan punya PEMILIK (G3-C putaran 4).

Satu roll bisa ditahan beberapa pihak sekaligus: MD Quality menahan karena warnanya, QC karena gagal 4 poin, gudang karena
alasannya sendiri. Tiap pihak hanya memasang dan melepas tahanannya sendiri; tahanan MD Quality hanya lepas lewat keputusan MD
Quality atau orang yang berizin melepasnya. Status roll DIHITUNG dari semua tahanan yang masih berlaku, dan ditulis bersama
tahanannya dalam satu tulisan ke dokumen roll (CAS atas status dan `tahanan_rev`; kalah cepat → dibaca lagi lalu dihitung ulang).
Dulu hanya ada satu tempat `hold`, dan QC menulis ulang warna serta tahanan dari bacaan lamanya: tolakan MD Quality yang masuk
bersamaan hilang, dan roll itu menjadi tersedia saat SPK-nya ditutup.

    pasang / lepas / tulis_mutu / selaraskan     satu-satunya penulis tahanan
    `roll_state.transition(..., "available")`    roll yang masih punya tahanan mendarat di `blocked` (dari jalur mana pun: pesanan
                                                 dilepas, karantina diputus, perbaikan, opname, retur, bahan makloon kembali)

Bentuk di dokumen roll: `inspection.hold` = tahanan MD Quality · `tahanan.{qc,periksa_acak,gudang,transfer}` = tahanan lain ·
`tahanan_aktif` = daftar pemiliknya · `hold` = ringkasan untuk layar dan pembaca lama (`prev_status` = status sesudah semua
tahanan lepas) · `qc_hold_pending` = gagal 4 poin selagi karantina: rollnya tetap karantina dan ditahan begitu karantinanya
diputus. Data lama tanpa `tahanan` tetap terbaca (`aktif`).

`blocked` = fisik di gudang, tidak dihitung tersedia, tidak bisa dialokasikan, tidak ikut keputusan karantina. Roll yang
disisihkan untuk pelanggan (`earmarked_for`) ikut aturan yang sama (putaran 5): sisihannya tetap tercatat dan pemiliknya
dikabari, tetapi barangnya baru bisa diambil sesudah tahanannya lepas. Roll `blocked` apa pun, juga data lama yang catatannya
tidak utuh, selalu punya pemilik tahanan, jadi selalu ada yang berhak melepasnya (`aktif`).

Tahanan baru pada roll yang sudah dipesan, disisihkan, atau sudah berubah menjadi roll lain diteruskan ke pemakainya
(`_teruskan`): pesanannya diganti roll lain atau ditandai (`roll_ditolak_pesanan`), roll hasilnya ikut ditahan (`ikutkan`).

G5-B: menahan roll tetap boleh walau rollnya sudah dijanjikan ke pesanan (kainnya memang bermasalah). Janjinya langsung pindah ke
barang lain dan salesnya dikabari; begitu lepas, rollnya ditawarkan lagi ke pesanan yang menunggu (`hak_roll.sesudah_fakta`).
"""
import logging
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from db import db
from core_utils import now_iso, safe_doc
from services import hak_roll
from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll (CAS + jejak + saldo)

logger = logging.getLogger(__name__)
HOLDABLE_STATUSES = ("available", "quarantine")
HOLD_STATUS = "blocked"
MASIH_DIURUS = [*HOLDABLE_STATUSES, HOLD_STATUS, "reserved", "committed", "picked", "packed", "in_transit_sales"]   # potongan yang ikut tolakan warna
#: PP-06 — roll pesanan yang kainnya ternyata bermasalah boleh ditahan juga; pesanannya langsung diganti roll lain (`_teruskan`).
DIPESAN = ("reserved", "committed", "picked", "packed")
INSPECTION_HOLD_SOURCE = "inspection"
MD, QC, ACAK, GUDANG, TRANSFER = "md_quality", "qc", "periksa_acak", "gudang", "transfer"
PEMILIK = {MD: "MD Quality", QC: "QC 4 poin", ACAK: "periksa acak", GUDANG: "gudang", TRANSFER: "aturan gudang tujuan"}
QC4_HOLD_PREFIX = "QC 4-point GAGAL"
RANDOM_CHECK_HOLD_PREFIX = "Random check QC"
_SUMBER = {MD: INSPECTION_HOLD_SOURCE, TRANSFER: "transfer_rule"}   # nama lama di `hold.source`
ADA_TAHANAN = _rs.ADA_TAHANAN
KOLOM_BACA = {"_id": 0, "id": 1, "status": 1, "hold": 1, "tahanan": 1, "tahanan_aktif": 1, "tahanan_rev": 1, "inspection.hold": 1,
              "qc_hold_pending": 1}
COBA = 20


def _entry(action: str, reason: str, actor: Dict[str, Any], status_from: str, status_to: str) -> Dict[str, Any]:
    return {"action": action, "reason": reason, "by": actor.get("name", ""), "by_id": actor.get("id", ""),
            "at": now_iso(), "status_from": status_from, "status_to": status_to}


def _hold_md(roll: Dict[str, Any]) -> Dict[str, Any]:
    ins = roll.get("inspection")
    return (ins.get("hold") or {}) if isinstance(ins, dict) else {}


def _pemilik_ringkasan(hold: Dict[str, Any]) -> str:
    """Pemilik tahanan bentuk lama (satu `hold` untuk semua)."""
    sumber, alasan = str(hold.get("source") or ""), str(hold.get("reason") or "")
    if sumber in PEMILIK:
        return sumber
    dikenal = next((p for p, s in _SUMBER.items() if s == sumber), "")
    return dikenal or (QC if alasan.startswith(QC4_HOLD_PREFIX) else ACAK if alasan.startswith(RANDOM_CHECK_HOLD_PREFIX) else GUDANG)


def aktif(roll: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """`{pemilik: {reason, by, at, …}}` semua tahanan yang masih berlaku, menurut urutan `PEMILIK`; bentuk lama ikut terbaca."""
    ada = {p: v for p, v in (roll.get("tahanan") or {}).items() if v}
    if _hold_md(roll).get("held"):
        ada[MD] = _hold_md(roll)
    if roll.get("qc_hold_pending"):
        ada.setdefault(QC, roll["qc_hold_pending"])
    hold, st = roll.get("hold") or {}, roll.get("status")
    if st in (HOLD_STATUS, "wip") and hold.get("held") and roll.get("tahanan_rev") is None:   # bentuk lama (`wip` = sedang diperbaiki)
        if (p := _pemilik_ringkasan(hold)) != MD:
            ada.setdefault(p, {k: hold.get(k) for k in ("reason", "by", "at")})
    if st == HOLD_STATUS and not ada:   # diblokir tanpa catatan pemilik yang utuh (data lama): pemilik ringkasannya, atau gudang
        ditahan = bool(hold.get("held"))
        ada[_pemilik_ringkasan(hold) if ditahan else GUDANG] = {
            "reason": (hold.get("reason") if ditahan else "") or "Diblokir di gudang", "by": hold.get("by") or "", "at": hold.get("at") or ""}
    return {p: ada[p] for p in PEMILIK if p in ada}


def per_spk(tahanan: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Catatan tahanan satu pemilik, satu per SPK, yang terbaru di depan. Tahanan QC mencatat SPK lain di `lain`; roll baru bebas sesudah semuanya lepas."""
    return [{k: v for k, v in tahanan.items() if k != "lain"}, *(tahanan.get("lain") or [])] if tahanan else []


def semua(roll: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
    """`[(pemilik, catatan)]` semua tahanan yang berlaku, termasuk QC dari SPK yang berbeda."""
    return [(p, x) for p, v in aktif(roll).items() for x in per_spk(v)]


def _satukan(catatan: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {**catatan[0], **({"lain": catatan[1:]} if catatan[1:] else {})} if catatan else {}


def milik_spk(catatan: Dict[str, Any], spk: str) -> bool:
    """Catatan lama belum menyimpan nomor SPK-nya sendiri; nomornya tertulis di alasannya."""
    if catatan.get("spk") or not spk:
        return (catatan.get("spk") or "") == spk
    return bool(re.search(rf"(?<![\w/-]){re.escape(spk)}(?![\w/-])", str(catatan.get("reason") or "")))


def tahanan_spk(roll: Dict[str, Any], spk: str) -> Optional[Dict[str, Any]]:
    """Tahanan QC di roll ini yang dipasang SPK `spk`; None = SPK itu tidak menahannya."""
    return next((x for x in per_spk(aktif(roll).get(QC)) if milik_spk(x, spk)), None)


def _status(roll: Dict[str, Any], ada: Iterable[str]) -> Tuple[str, str]:
    """(status menurut tahanan yang berlaku, status sesudah semuanya lepas). Status di luar Tersedia/Karantina/Ditahan tetap."""
    st = roll.get("status") or ""
    asal = st
    if st == "quarantine" and (roll.get("supplier_return_ref") or {}).get("id"):
        return st, asal   # P2-A — dipegang retur ke pemasok: tahanannya tercatat, berlaku begitu returnya melepas rollnya
    if st == HOLD_STATUS:
        asal = "quarantine" if (roll.get("hold") or {}).get("prev_status") == "quarantine" else "available"
    if asal not in HOLDABLE_STATUSES:
        return st, asal
    menahan = [p for p in ada if not (p == QC and asal == "quarantine")]   # gagal 4 poin menunggu keputusan karantinanya
    return (HOLD_STATUS if menahan else asal), asal


def _kolom(roll: Dict[str, Any], ada: Dict[str, Dict[str, Any]], ke: str, asal: str, actor: Dict[str, Any], catatan: str) -> Dict[str, Any]:
    """Semua kolom tahanan sesudah perubahan (selain `inspection.hold`, yang ditulis pemanggilnya)."""
    lain = {p: v for p, v in ada.items() if p != MD}
    out: Dict[str, Any] = {"tahanan": lain, "tahanan_aktif": list(ada), "tahanan_rev": int(roll.get("tahanan_rev") or 0) + 1}
    hold = roll.get("hold") or {}
    if ada and (ke == HOLD_STATUS or (hold.get("held") and ke not in HOLDABLE_STATUSES)):
        utama = next(iter(ada))
        out["hold"] = {"held": True, "reason": " · ".join(dict.fromkeys(str(x.get("reason") or PEMILIK[p]) for p, v in ada.items() for x in per_spk(v))),
                       "source": _SUMBER.get(utama, utama), "by": ada[utama].get("by") or "", "at": ada[utama].get("at") or now_iso(),
                       "prev_status": asal if ke == HOLD_STATUS else hold.get("prev_status") or "available"}
    elif hold.get("held"):
        out["hold"] = {**hold, "held": False, "released_by": actor.get("name", ""), "released_at": now_iso(), "release_note": catatan}
    menunggu = ke == "quarantine" and QC in ada
    if menunggu or roll.get("qc_hold_pending"):
        out["qc_hold_pending"] = {k: ada[QC].get(k, "") for k in ("reason", "spk", "at")} if menunggu else None
    return out


def _saring_rev(roll: Dict[str, Any]) -> Dict[str, Any]:
    return {"tahanan_rev": roll.get("tahanan_rev")}


async def _tulis(roll_id: str, rancang: Callable[[Dict[str, Any]], Optional[Dict[str, Any]]], actor: Dict[str, Any]) -> Dict[str, Any]:
    """`rancang(roll)` → `{ada, set, catatan, aksi, sebab}` dari bacaan TERBARU, atau None bila tidak ada yang berubah. Tahanan,
    ringkasan, dan status ditulis sekaligus; bila rollnya keburu berubah, dibaca dan dirancang ulang. → roll sesudahnya."""
    for _ in range(COBA):
        roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
        if not roll:
            raise ValueError("Roll ini sudah tidak ada di gudang.")
        r = rancang(roll)
        if r is None:
            return safe_doc(roll)
        ada = {p: r["ada"][p] for p in PEMILIK if r["ada"].get(p)}
        st = roll.get("status") or ""
        ke, asal = _status(roll, ada)
        isi, saring = {**(r.get("set") or {}), **_kolom(roll, ada, ke, asal, actor, r["catatan"])}, _saring_rev(roll)
        if not isinstance(roll.get("inspection"), dict):   # belum pernah diperiksa: `inspection` kosong diganti utuh
            anak = {k.split(".", 1)[1]: isi.pop(k) for k in list(isi) if k.startswith("inspection.")}
            if anak:
                isi["inspection"], saring["inspection"] = _bertingkat(anak), roll.get("inspection")
        push = {"hold_history": _entry(r["aksi"][0], r["catatan"], actor, st, ke)} if r.get("aksi") else None
        if await _rs.transition(roll_id, ke, from_=st, extra_filter=saring, extra_set=isi, push=push, unset=r.get("buang"), reason=r["sebab"],
                                actor=actor.get("name", ""), action=(r.get("aksi") or ("", "hold_sync"))[1], rebuild=ke != st,
                                tahanan_dihitung=True):
            if ke != st and "available" in (st, ke):
                await hak_roll.sesudah_fakta([roll])
            if ke == "available" != st:
                await _pesanan_khusus(roll)
            if set(ada) - set(aktif(roll)):
                await _teruskan(roll_id, set(ada) - set(aktif(roll)), actor)
            return safe_doc(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}))
    raise ValueError("Roll ini sedang diubah orang lain. Muat ulang lalu coba lagi.")


async def _pesanan_khusus(roll: Dict[str, Any]) -> None:
    from services.special_order_phase2 import sesudah_tahanan_lepas
    try:
        await sesudah_tahanan_lepas(roll)
    except Exception:  # noqa: BLE001 — tahanannya sudah lepas; pesanannya bisa ditandai Siap dengan tangan
        logger.exception("[tahanan] pesanan khusus dari roll %s belum dinilai ulang", roll.get("id"))


async def _teruskan(roll_id: str, baru: Iterable[str], actor: Dict[str, Any]) -> None:
    """Tahanan `baru` sudah tersimpan: roll yang berasal dari roll ini ikut ditahan, dan pesanan atau sisihan yang memakainya
    diurus. Roll yang sudah menjadi roll lain (celup ulang) meneruskan semuanya; roll yang dipotong hanya meneruskan tolakan warna
    MD Quality (kainnya sama), bukan cacat di satu tempat. Yang gagal di sini tidak membatalkan tahanannya; job "Barang Pending
    Siap" mengulangnya."""
    try:
        from services import roll_ditolak_pesanan
        roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "id": 1, "status": 1, "child_roll_ids": 1}) or {}
        for anak in (roll.get("child_roll_ids") or []) if roll.get("status") == "consumed" else []:
            await ikutkan(roll_id, anak, actor)
        for anak in await db.inventory_rolls.distinct("id", {"parent_roll_id": roll_id, "status": {"$in": MASIH_DIURUS}}) if MD in baru else []:
            await ikutkan(roll_id, anak, actor, (MD,))
        await roll_ditolak_pesanan.tangani(roll_id, actor)
    except Exception:  # noqa: BLE001 — tahanannya sudah berlaku
        logger.exception("[tahanan] pemakai roll %s belum diurus", roll_id)


async def ikutkan(induk_id: str, anak_id: str, actor: Optional[Dict[str, Any]] = None, hanya: Iterable[str] = tuple(PEMILIK)) -> None:
    """Roll hasil disalin dari bacaan roll asalnya (potongan, belahan, hasil perbaikan atau celup ulang). Tahanan yang masuk ke
    roll asal sesudah bacaan itu dipasang juga di roll hasilnya, atas nama pemilik yang sama; `ikut` = roll asalnya, supaya
    tolakan warna yang dilepas di sana lepas juga di sini (`lepas`). Idempoten."""
    induk = await db.inventory_rolls.find_one({"id": induk_id}, {"_id": 0})
    anak = await db.inventory_rolls.find_one({"id": anak_id}, {"_id": 0, "id": 1})
    if not induk or not anak or not aktif(induk):
        return

    def rancang(roll: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        punya = aktif(roll)
        baru = {p: {**v, "ikut": induk_id} for p, v in aktif(induk).items() if p not in punya and p in hanya}
        ada_spk = {x.get("spk") or "" for x in per_spk(punya.get(QC))}
        if QC in punya and QC in hanya and (kurang := [{**x, "ikut": induk_id} for x in per_spk(aktif(induk).get(QC)) if (x.get("spk") or "") not in ada_spk]):
            baru[QC] = _satukan([*kurang, *per_spk(punya[QC])])
        if not baru:
            return None
        alasan = " · ".join(str(v.get("reason") or PEMILIK[p]) for p, v in baru.items())
        mutu = {f"inspection.{k}": v for k, v in (induk.get("inspection") or {}).items()} if MD in baru and isinstance(induk.get("inspection"), dict) else {}
        return {"ada": {**punya, **baru}, "set": {**mutu, **({"inspection.hold": baru[MD]} if MD in baru else {})}, "catatan": alasan,
                "aksi": ("hold", "hold"), "sebab": f"ikut ditahan bersama roll asalnya: {alasan}"}
    await _tulis(anak_id, rancang, actor or {"name": "Sistem"})


def _bertingkat(datar: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in datar.items():
        induk, _, anak = k.partition(".")
        if anak:
            out[induk] = {**(out.get(induk) or {}), anak: v}
        else:
            out[induk] = {**(out.get(induk) or {}), **v} if isinstance(v, dict) else v
    return out


async def pasang(roll_id: str, pemilik: str, reason: str, actor: Dict[str, Any], spk: str = "",
                 syarat: Optional[Callable[[Dict[str, Any]], None]] = None, pesanan: str = "") -> Dict[str, Any]:
    """Pasang (atau perbarui) tahanan satu pemilik; tahanan pemilik lain tidak disentuh. `syarat(roll)` melempar `ValueError` bila
    roll yang terbaru tidak boleh ditahan. Tahanan MD Quality lahir bersama hasilnya (`tulis_mutu`). `pesanan` = tidak lolos QC yang
    diminta pesanan itu: rollnya diganti sendiri di sana walau sudah disiapkan (`roll_ditolak_pesanan`). Tahanan QC dicatat per SPK."""
    def rancang(roll: Dict[str, Any]) -> Dict[str, Any]:
        if syarat:
            syarat(roll)
        isi = {"reason": reason, "by": actor.get("name", ""), "by_id": actor.get("id", ""), "at": now_iso(), **({"spk": spk} if spk else {}), **({"pesanan": pesanan} if pesanan else {})}
        ada = aktif(roll)
        if pemilik == QC:
            isi = _satukan([isi, *(x for x in per_spk(ada.get(QC)) if not milik_spk(x, spk))])
        return {"ada": {**ada, pemilik: isi}, "catatan": reason, "aksi": ("hold", "hold"), "sebab": f"ditahan: {reason}"}
    return await _tulis(roll_id, rancang, actor)


async def lepas(roll_id: str, pemilik: Iterable[str], note: str, actor: Dict[str, Any], spk: str = "") -> Dict[str, Any]:
    """Lepas tahanan milik `pemilik` saja; `spk` = hanya tahanan QC yang dipasang SPK itu. Roll kembali ke status semula hanya bila tidak ada
    tahanan lain yang tersisa."""
    milik = set(pemilik)

    def rancang(roll: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        ada = aktif(roll)
        sisa = [x for x in per_spk(ada.get(QC)) if not milik_spk(x, spk)] if spk else []
        if not milik & set(ada) or (spk and milik & set(ada) == {QC} and len(sisa) == len(per_spk(ada[QC]))):
            return None
        hanya_md = milik & set(ada) == {MD}
        isi = {f"inspection.hold.{k}": v for k, v in (("held", False), ("released_by", actor.get("name", "")), ("released_at", now_iso()),
                                                      ("release_reason", note))} if MD in milik & set(ada) else {}
        return {"ada": {**{p: v for p, v in ada.items() if p not in milik}, **({QC: _satukan(sisa)} if QC in milik and sisa else {})}, "set": isi, "catatan": note,
                "aksi": ("release_inspection_hold",) * 2 if hanya_md else ("release", "hold_release"),
                "sebab": f"tahanan {'inspeksi ' if hanya_md else ''}dilepas: {note}"}
    roll = await _tulis(roll_id, rancang, actor)
    from services.inspection_service import catat_tahanan_lepas
    lepas_ = {p for p in milik if p not in aktif(roll) or (p == QC and spk and not tahanan_spk(roll, spk))}
    await catat_tahanan_lepas(roll_id, lepas_, note, actor, spk)   # PP-06 — baris SPK-nya tidak lagi tertulis ditahan
    if MD in milik and MD not in aktif(roll):
        for anak in await db.inventory_rolls.distinct("id", {"inspection.hold.ikut": roll_id, "inspection.hold.held": True, "parent_roll_id": roll_id}):
            await lepas(anak, [MD], note, actor)
    if lepas_:
        try:
            from services import roll_ditolak_pesanan
            await roll_ditolak_pesanan.kabari_dilepas(roll_id)
        except Exception:  # noqa: BLE001 — tahanannya sudah lepas; job "Barang Pending Siap" mengabarinya
            logger.exception("[tahanan] yang menunggu roll %s belum dikabari", roll_id)
    return roll


async def tulis_mutu(roll_id: str, hasil: Dict[str, Any], hold: Dict[str, Any], actor: Dict[str, Any],
                     lain: Optional[Dict[str, Any]] = None, buang: Iterable[str] = ()) -> Dict[str, Any]:
    """Hasil warna dan handfeel (`inspection.<isian>`) berikut tahanan MD Quality-nya dalam satu tulisan. Hasil baru yang sesuai
    TIDAK melepas tahanan yang sudah ada; melepasnya lewat keputusan (`lepas`). `lain`/`buang` = kolom roll lain yang ikut
    ditulis/dihapus."""
    def rancang(roll: Dict[str, Any]) -> Dict[str, Any]:
        lama = _hold_md(roll)
        jadi = {**{k: lama[k] for k in ("md_quality_rejected", "rejected_by", "rejected_at", "reject_reason") if lama.get("held") and k in lama},
                **hold} if hold.get("held") else lama if lama.get("held") else hold
        ada = aktif(roll)
        ada.pop(MD, None)
        baru = bool(jadi.get("held")) and not lama.get("held")
        alasan = str(jadi.get("reason") or "Ditahan inspeksi (warna/handfeel beda dari sample)").strip()
        return {"ada": {MD: jadi, **ada} if jadi.get("held") else ada, "catatan": alasan, "sebab": f"ditahan inspeksi: {alasan}",
                "set": {**(lain or {}), **{f"inspection.{k}": v for k, v in hasil.items()}, "inspection.hold": jadi},
                "aksi": ("hold_inspection",) * 2 if baru else None, "buang": buang}
    return await _tulis(roll_id, rancang, actor)


async def tolak_mutu(roll_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """MD Quality menolak barangnya: tahanannya tetap berlaku dan bertanda ditolak. Roll yang tahanannya sudah keburu dilepas orang
    lain dari kartu roll ditahan lagi, selama rollnya masih ada di gudang."""
    def rancang(roll: Dict[str, Any]) -> Dict[str, Any]:
        ada, lama = aktif(roll), _hold_md(roll)
        lagi = MD not in ada and roll.get("status") in (*HOLDABLE_STATUSES, HOLD_STATUS)
        jadi = {**lama, **({"held": True, "reason": lama.get("reason") or "Ditolak MD Quality", "by": actor.get("name", ""), "at": now_iso()} if lagi else {}),
                "md_quality_rejected": True, "rejected_by": actor.get("name", ""), "rejected_at": now_iso(), "reject_reason": reason}
        return {"ada": {**ada, MD: jadi} if jadi.get("held") else ada, "set": {"inspection.hold": jadi}, "catatan": reason,
                "aksi": ("reject_inspection", "hold_inspection"), "sebab": f"ditolak MD Quality: {reason}"}
    return await _tulis(roll_id, rancang, actor)


async def selaraskan(roll_id: str, actor: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Hitung ulang status satu roll dari tahanannya (sesudah kolomnya diubah di luar pintu ini, atau roll kembali dari perbaikan).
    Idempoten; mengembalikan status baru bila berubah, selain itu None."""
    sebelum: List[str] = []

    def rancang(roll: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        ada = aktif(roll)
        if MD in ada and _hold_md(roll) and not _hold_md(roll).get("held"):   # sudah dilepas MD Quality, tinggal statusnya
            del ada[MD]
        sebelum[:] = [roll.get("status") or ""]
        if _status(roll, ada)[0] == sebelum[0]:
            return None
        note = "; ".join(str(v.get("reason") or "") for v in ada.values()) or _hold_md(roll).get("release_reason") or "Tahanan inspeksi dilepas"
        aksi = "hold_inspection" if MD in ada else "hold" if ada else "release_inspection_hold"
        return {"ada": ada, "catatan": note, "aksi": (aksi, aksi), "sebab": f"{'ditahan' if ada else 'tahanan dilepas'}: {note}"}
    try:
        roll = await _tulis(roll_id, rancang, actor or {"name": "Sistem"})
    except ValueError:
        return None
    return roll["status"] if roll.get("status") != sebelum[0] else None


sync_inspection_hold = selaraskan   # nama lama (FIX-2)


async def disisihkan_dan_ditahan(saring: Dict[str, Any]) -> List[str]:
    """Id roll bertahanan yang statusnya masih Tersedia (penyisihan lama, sebelum putaran 5). Sesudah sisihannya lepas, panggil
    `selaraskan` per roll."""
    return await db.inventory_rolls.distinct("id", {**saring, "status": "available", "$or": [*ADA_TAHANAN, {"hold.held": True}]})


def kolom_tetap_ditahan(roll: Dict[str, Any], *, tambah: Optional[Dict[str, Dict[str, Any]]] = None,
                        actor: Optional[Dict[str, Any]] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(kolom, saringan) untuk penulis status lain yang mendaratkan roll di `blocked` (`roll_state.transition`, transfer diterima
    ditahan, potongan roll): tahanan yang berlaku + `tambah`, kembali ke Tersedia sesudah semuanya lepas."""
    ada = {**aktif(roll), **(tambah or {})}
    ada = {p: ada[p] for p in PEMILIK if p in ada}
    return _kolom(roll, ada, HOLD_STATUS, "available", actor or {}, ""), _saring_rev(roll)


def kolom_ditolak(roll: Dict[str, Any], actor: Dict[str, Any], note: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(kolom, saringan) roll ditahan yang DITOLAK keputusan QC: tahanan lain selesai karena barangnya dikeluarkan, sedangkan
    tahanan MD Quality tetap tercatat, supaya barang yang batal diretur tidak kembali sebagai stok bebas."""
    return _kolom(roll, {p: v for p, v in aktif(roll).items() if p == MD}, "quarantine", "quarantine", actor, note), _saring_rev(roll)


def lahirkan(roll: Dict[str, Any]) -> Dict[str, Any]:
    """Roll baru yang menyalin roll lain (potongan, hasil celup ulang): bila tahanannya masih berlaku, lahir ditahan."""
    if roll.get("status") != "available" or not aktif(roll):
        return roll
    return {**roll, "status": HOLD_STATUS, **kolom_tetap_ditahan(roll)[0]}


def status_kembali(roll: Dict[str, Any], semula: str) -> str:
    """Status roll yang pulang dari perbaikan yang batal: status semula, kecuali semua tahanannya sudah dilepas selagi di luar."""
    if semula != HOLD_STATUS or aktif(roll) or not (roll.get("hold") or {}).get("released_at"):
        return semula
    return _status({**roll, "status": HOLD_STATUS}, ())[0]


async def hold_roll(roll: Dict[str, Any], reason: str, actor: Dict[str, Any], pemilik: str = GUDANG, spk: str = "") -> Dict[str, Any]:
    """QC-06 — tahan satu roll yang ada di gudang: tersedia, karantina, atau sudah dipesan (`bisa_ditahan`)."""
    reason = (reason or "").strip()
    if len(reason) < 5:   # keputusan K-14 (26 Okt) — alasan minimum seragam 5 huruf
        raise ValueError("Alasan tahan wajib diisi (min. 5 karakter).")

    def syarat(kini: Dict[str, Any]) -> None:
        if not bisa_ditahan(kini):
            raise ValueError("Status roll berubah bersamaan — muat ulang lalu coba lagi.")
    if roll.get("status") == HOLD_STATUS:
        from services import pemegang_roll
        await _segarkan_saldo(roll)
        raise ValueError(f"Roll {roll.get('roll_no') or roll['id']} sudah ditahan" + (f" ({s})" if (s := pemegang_roll._sebab_tahan(roll)) else "") + ".")
    if not bisa_ditahan(roll):
        from services import pemegang_roll
        raise ValueError(await pemegang_roll.alasan([roll], abaikan=("tahanan", "sisihan", "pesanan"))
                         or f"Roll berstatus '{_rs.label(roll.get('status') or '')}' tidak dapat ditahan (hanya yang ada di gudang).")
    syarat(roll)
    return await pasang(roll["id"], pemilik, reason, actor, spk, syarat)


async def _segarkan_saldo(roll: Dict[str, Any]) -> None:
    """Ditekan lagi sesudah berhasil: percobaan pertama bisa mati tepat sebelum saldonya dihitung, jadi dihitung di sini."""
    await _rs.rebuild_segments({(roll.get("product_id") or "", roll.get("warehouse_id") or "", roll.get("owner_entity_id") or "")})


def bisa_ditahan(roll: Dict[str, Any]) -> bool:
    """Roll yang boleh ditahan orang gudang. Yang dipesan utuh diperlakukan sama dengan yang dipesan sebagian (PG-924): keduanya ditahan, pesanannya
    diganti roll lain, dan salesnya dikabari. Roll yang dipegang pindah gudang, retur, atau dokumen lain diurus di dokumennya."""
    return roll.get("status") in HOLDABLE_STATUSES or (
        roll.get("status") in DIPESAN and (roll.get("reserved_ref") or {}).get("type") == "sales_order" and not roll.get("transfer_ref"))


async def tandai_aksi(rolls: Iterable[Dict[str, Any]]) -> None:
    """Untuk layar: `aksi_tahan` = {aksi: "hold"|"release"|"", minimal: huruf alasannya}. Layar tidak menilai sendiri status rollnya. `opname` = nama opname
    yang sedang menghitungnya (PP-18, PG-1328)."""
    from input_rules import MIN_REASON_LETTERS
    from services.inspection_service import min_reason_len
    from services.opname_aturan import sedang_dihitung
    lepas, rolls = await min_reason_len(), list(rolls)
    dihitung = await sedang_dihitung(r.get("id") or "" for r in rolls)
    for r in rolls:
        if r.get("id") in dihitung:
            r["opname"] = dihitung[r["id"]]
        aksi = "release" if tertahan(r) else "hold" if bisa_ditahan(r) else ""
        r["aksi_tahan"] = {"aksi": aksi, "minimal": lepas if aksi == "release" else MIN_REASON_LETTERS}


def cara_lama(roll: Dict[str, Any]) -> bool:
    """Roll yang ditahan atau "diproses" menurut jumlah di Stok terinci sebelum cara itu ditutup (PP-06). Bukan `wip` milik perbaikan, bukan `hold`
    penghapusan BS atau potongan retur. Juga `hold` yang tidak menunjuk siapa pun: tanpa ini tidak ada layar yang bisa melepasnya."""
    st, ember = roll.get("status"), (roll.get("bucket_ref") or {}).get("type")
    if st == "hold" and not ember:
        from services import pemegang_roll
        return not any(c["jenis"] != "tahanan" for c in pemegang_roll.catatan(roll))
    return st in ("hold", "wip") and ember == st and not roll.get("repair_open")


async def _lepas_cara_lama(roll: Dict[str, Any], note: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    ember, st = roll.get("bucket_ref") or {}, roll["status"]
    if not await _rs.transition(roll["id"], "available", from_=st, reason=f"dilepas dari {'tahanan' if st == 'hold' else 'proses'}{' menurut jumlah' if ember else ' yang tidak menunjuk dokumen'}: {note}",
                                actor=actor.get("name", ""), action="hold_release" if st == "hold" else "wip_complete", ref={"type": st, "id": ember.get("id") or ""},
                                extra_filter={"bucket_ref.id": ember.get("id"), "repair_open": {"$in": [None, ""]}, "bs_hapus_id": {"$exists": False}}, extra_set={"bucket_ref": None}):
        raise ValueError("Roll ini baru saja diubah orang lain. Muat ulang lalu coba lagi.")
    await hak_roll.sesudah_fakta([roll])
    return safe_doc(await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}))


def tertahan(roll: Dict[str, Any]) -> bool:
    """Kartu roll (komputer dan HP) menawarkan Lepas, bukan Tahan. Roll pesanan yang ditahan gudang tidak berganti status, jadi dibaca dari tahanannya."""
    return roll.get("status") == HOLD_STATUS or bool(_hold_md(roll).get("held")) or cara_lama(roll) or GUDANG in aktif(roll)


def _dari_spk(roll: Dict[str, Any]) -> bool:
    """Roll yang tidak berganti status saat ditahan (dipesan, sudah diambil, di truk): dari kartunya hanya lepas yang dipasang dari kartu itu; tahanan
    QC dan periksa acaknya lepas dari SPK-nya."""
    return roll.get("status") != HOLD_STATUS and not ((roll.get("hold") or {}).get("held") or _hold_md(roll).get("held"))


def yang_bisa_dilepas(roll: Dict[str, Any], milik: Iterable[str]) -> List[str]:
    """Pemilik tahanan yang lepas bila orang ini menekan Lepas di kartu roll. `milik` = tahanan yang izinnya ia punya (`izin_lepas`). Satu-satunya
    tahanan di roll itu cukup dengan izin membuka pintu ini, kecuali tahanan MD Quality. Lebih dari satu: masing-masing menurut izinnya."""
    if cara_lama(roll):
        return [GUDANG]
    ada = aktif(roll)
    if _dari_spk(roll):
        return [GUDANG] if GUDANG in ada else []
    return [p for p in ada if p in milik or (len(ada) == 1 and p != MD)]


async def release_roll(roll: Dict[str, Any], note: str, actor: Dict[str, Any], milik: Iterable[str] = tuple(PEMILIK)) -> Dict[str, Any]:
    """QC-06 — lepas tahanan roll dari kartu roll: hanya yang memang boleh dilepas pelakunya (`yang_bisa_dilepas`), sisanya tetap menahan. PP-06 — alasannya sepanjang alasan melepas di
    SPK (`qc.hold_reason_min_chars`), jadi pintu ini tidak lebih longgar."""
    from services.inspection_service import KIND_RANDOM_CHECK, OPEN_STATUSES, min_reason_len
    note, minimal = (note or "").strip(), await min_reason_len()
    if len(note) < minimal:
        raise ValueError(f"Alasan melepas wajib diisi (min. {minimal} huruf).")
    if cara_lama(roll):
        return await _lepas_cara_lama(roll, note, actor)
    bisa = yang_bisa_dilepas(roll, milik)
    if not bisa:
        await _segarkan_saldo(roll)
        raise ValueError(pesan_belum_bisa(roll))
    if ACAK in bisa and (spk := await db.inspections.find_one({"kind": KIND_RANDOM_CHECK, "status": {"$in": list(OPEN_STATUSES)}, "lines.roll_id": roll["id"]},
                                                              {"_id": 0, "number": 1})):
        bisa = [p for p in bisa if p != ACAK]   # PG-316 — sama dengan di SPK: lepasnya bersama putusan SPK-nya
        if not bisa:
            raise ValueError(f"Roll ini sedang diperiksa acak di {spk.get('number') or 'SPK-nya'}. Putuskan SPK itu di Inspeksi; roll yang lulus lepas sendiri.")
    return await lepas(roll["id"], bisa, note, actor)


PESAN_MILIK_MD = ("Roll ini ditahan MD Quality karena warna atau handfeel-nya. Yang bisa melepas: MD Quality, atau orang dengan izin "
                  "melepas tahanan barang.")


def pesan_belum_bisa(roll: Dict[str, Any]) -> str:
    """Kenapa tidak ada yang lepas, beserta siapa yang bisa. Sama di komputer dan HP."""
    ada = aktif(roll)
    sebut = " dan ".join(PEMILIK[p] for p in ada)
    if not ada:
        return "Roll tidak sedang ditahan."
    if list(ada) == [MD]:
        return PESAN_MILIK_MD
    if _dari_spk(roll):
        return f"Roll ini ditahan {sebut}, bukan dari kartu rollnya. Lepaskan dari SPK inspeksinya."
    return (f"Roll ini ditahan {sebut}. Tiap tahanan dilepas sendiri oleh yang berhak: orang dengan izin melepas tahanan barang"
            + (", atau MD Quality untuk tahanannya sendiri." if MD in ada else "."))


async def izin_lepas(actor: Dict[str, Any]) -> set:
    """Tahanan yang izinnya dimiliki orang ini, sama dengan pintu asalnya: gudang dan aturan gudang tujuan = pintu kartu roll; QC dan periksa acak =
    `inspection.release`, seperti di SPK; MD Quality = `boleh_lepas_mutu`."""
    from services.inspection_service import _may_release
    return {GUDANG, TRANSFER} | ({QC, ACAK} if await _may_release(actor) else set()) | ({MD} if await boleh_lepas_mutu(actor) else set())


async def boleh_lepas_mutu(actor: Dict[str, Any]) -> bool:
    """Izin melepas tahanan MD Quality: `inspection.release`, atau pemutus MD Quality (`md_quality.decide`)."""
    from dependencies import has_permission
    return await has_permission(actor or {}, "inspection", "release") or await has_permission(actor or {}, "md_quality", "decide")


async def held_rolls_for_task(task_id: str) -> list:
    return await db.inventory_rolls.find({"qc_task_id": task_id, "status": HOLD_STATUS},
                                         {"_id": 0, "id": 1, "roll_no": 1}).to_list(None)
