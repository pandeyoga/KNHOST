"""PP-14 (C08, C42; PG-806, 1364) — rekening tujuan uang yang diganti: langsung berlaku, tetapi yang berwenang dikabari dan layar bayarnya menandai.

Tandanya ditulis bersama rekening barunya (satu tulisan, `tanda`), jadi tidak pernah hilang walau kabarnya gagal terkirim. Yang ditandai hanya
rekening yang DIGANTI: nomor, bank, atau pemiliknya berbeda dari yang TERAKHIR PERNAH BERLAKU. Rekening yang pertama kali diisi tidak ditandai. Di datanya nomor lama hanya tersamar; nomor utuh yang terakhir berlaku disimpan di `rekening_terakhir`, yang tidak
dibuka lewat layar atau unduhan mana pun."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from core_utils import now_iso
from db import db

logger = logging.getLogger(__name__)
KOLOM, K_HARI = "rekening_diganti", "kontrol.rekening_baru_hari"
COLL = "rekening_terakhir"
#: Koleksi → kolom rekeningnya. Pemasok menyimpannya di `bank`; karyawan di tiga kolomnya sendiri.
PEMASOK, KARYAWAN = "suppliers", "hr_employees"
KOLOM_REKENING = {PEMASOK: {"bank": "bank_name", "nomor": "account_no", "pemilik": "account_holder"},
                  KARYAWAN: {"bank": "bank_name", "nomor": "bank_acc_no", "pemilik": "bank_acc_name"}}


def rekening(jenis: str, dok: Dict[str, Any]) -> Dict[str, str]:
    """`{bank, nomor, pemilik}` dari dokumen pemasok atau karyawan, tanpa spasi berlebih."""
    asal = ((dok or {}).get("bank") or {}) if jenis == PEMASOK else (dok or {})
    return {k: " ".join(str(asal.get(v) or "").split()) for k, v in KOLOM_REKENING[jenis].items()}


def _sama(a: Dict[str, str], b: Dict[str, str]) -> bool:
    """Rekening yang sama walau spasi, tanda baca, atau huruf besarnya berbeda."""
    inti = lambda t: "".join(c for c in t.lower() if c.isalnum())   # noqa: E731
    return all(inti(a[k]) == inti(b[k]) for k in ("bank", "nomor", "pemilik"))


def sebut(r: Dict[str, str]) -> str:
    return " ".join(x for x in (r["bank"], samar(r["nomor"])) if x) if r["nomor"] else ""


def samar(nomor: str) -> str:
    n = "".join(c for c in str(nomor or "") if c.isalnum())
    return f"••••{n[-4:]}" if len(n) > 4 else ("••••" if n else "")


async def _terakhir(jenis: str, dok: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """Rekening yang terakhir pernah berlaku. Data sebelum catatan ini ada: jejak perubahan pemasok, atau slip gaji terakhir karyawannya.
    None = memang belum pernah punya."""
    if x := await db[COLL].find_one({"id": f"{jenis}:{dok['id']}"}, {"_id": 0}):
        return {k: x.get(k) or "" for k in KOLOM_REKENING[jenis]}
    if jenis == PEMASOK:
        x = await db.audit_logs.find_one({"entity_type": "supplier", "entity_id": dok["id"], "before.bank.account_no": {"$gt": ""}}, {"_id": 0, "before.bank": 1},
                                         sort=[("timestamp", -1)])
        return rekening(jenis, (x or {}).get("before")) if x else None
    x = await db.hr_payslips.find_one({"employee_id": dok["id"], "bank.acc_no": {"$gt": ""}}, {"_id": 0, "bank": 1}, sort=[("created_at", -1)])
    return dari_slip(x) if x else None


def dari_slip(slip: Dict[str, Any]) -> Dict[str, str]:
    b = (slip or {}).get("bank") or {}
    return {k: " ".join(str(b.get(v) or "").split()) for k, v in (("bank", "bank_name"), ("nomor", "acc_no"), ("pemilik", "acc_name"))}


async def tanda(jenis: str, dok: Dict[str, Any], baru: Dict[str, Any], aktor: Dict[str, Any]) -> Dict[str, Any]:
    """`{rekening_diganti: {...}}` untuk disimpan bersama rekening barunya; {} bila tidak ada yang diganti. `dok` = datanya sebelum diubah,
    `baru` = isian yang akan ditulis. Pembandingnya selalu rekening yang terakhir pernah berlaku; tanda yang masih baru tidak pernah hilang
    (`sebelum`)."""
    a, b = rekening(jenis, dok), rekening(jenis, {**dok, **baru})
    if _sama(a, b) or not (a["nomor"] or b["nomor"]):
        return {}
    kini = dok.get(KOLOM) or {}
    if a["nomor"]:   # sebelum rekeningnya berubah; rekening ini memang yang sedang berlaku, jadi benar walau penyimpanannya nanti ditolak
        await db[COLL].update_one({"id": f"{jenis}:{dok['id']}"}, {"$set": {**a, "at": now_iso()}}, upsert=True)
    else:
        lama = await _terakhir(jenis, dok)
        if not lama:
            return {}
        if _sama(lama, b):
            return {KOLOM: kini.get("sebelum") or None} if kini else {}
        a = lama
    t = {"at": now_iso(), "oleh": (aktor or {}).get("name") or "", "oleh_id": (aktor or {}).get("id") or "", "dulu": sebut(a), "kini": sebut(b)}
    if not b["nomor"] and kini.get("kini"):
        t["sebelum"] = {k: v for k, v in kini.items() if k != "sebelum"}
    return {KOLOM: t}


async def masih_baru(dok: Dict[str, Any], entity_id: str = "") -> Optional[Dict[str, Any]]:
    """Tandanya selama rekeningnya masih dianggap baru diganti (`kontrol.rekening_baru_hari`), selain itu None."""
    from services.config_resolver import value_of
    t = (dok or {}).get(KOLOM) or {}
    if not t.get("at"):
        return None
    hari = int(await value_of(K_HARI, {"entity_id": entity_id or ""}) or 0)
    if hari <= 0 or t["at"] < (datetime.now(timezone.utc) - timedelta(days=hari)).isoformat():
        return None
    return {k: t.get(k) or "" for k in ("at", "oleh", "dulu", "kini")}


async def _kirim(*, izin, ref: str, judul: str, isi: str, link: str, entity_id: Optional[str], juga=()) -> None:
    """Kabar sesudah rekeningnya tersimpan: gagal hanya dicatat, tidak menggagalkan penyimpanannya."""
    from services import notification_service as ns
    try:
        await ns.create_addressed(permission=izin, also_users=tuple(x for x in juga if x), notif_type="rekening_diganti", ref=ref, dedupe_scope="ever",
                                  title=judul, body=isi[:400], severity="warning", link=link, entity_id=entity_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[rekening_diganti] kabar gagal: %s", exc)


async def kabari_pemasok(sup: Dict[str, Any], t: Dict[str, Any]) -> None:
    """Kabar untuk semua yang boleh membayar tagihan di PT pemasok itu (bawaan: Manajer dan Keuangan)."""
    t = t.get(KOLOM)
    if not t:
        return
    ent = sup.get("entity_id") or ""
    await _kirim(izin=("vendor_bill", "pay"), ref=f"{sup['id']}:rekening:{t['at']}", judul=f"Rekening pemasok diganti: {sup.get('name') or ''}",
                 isi=(f"{t['oleh'] or 'Seseorang'} mengganti rekening {sup.get('name') or 'pemasok'} dari {t['dulu']} menjadi {t['kini'] or 'kosong'}. Pastikan ke "
                      "pemasoknya lewat nomor telepon yang sudah Anda kenal sebelum membayar."),
                 link="suppliers", entity_id=None if ent in ("", "all") else ent)


async def kabari_karyawan(emp: Dict[str, Any], t: Dict[str, Any]) -> None:
    """Kabar untuk karyawannya sendiri dan semua yang boleh membayar gaji di PT-nya."""
    t = t.get(KOLOM)
    if not t:
        return
    ref = f"{emp['id']}:rekening:{t['at']}"
    await _kirim(izin=("payroll", "pay"), ref=ref, judul=f"Rekening gaji diganti: {emp.get('name') or ''}",
                 isi=(f"{t['oleh'] or 'Seseorang'} mengganti rekening gaji {emp.get('name') or 'karyawan'} dari {t['dulu']} menjadi {t['kini'] or 'kosong'}. "
                      "Pastikan ke orangnya sebelum gajinya disahkan atau ditransfer."), link="hr-employees", entity_id=emp.get("entity_id") or None)
    if emp.get("user_id"):
        await _kirim(izin=None, juga=(emp["user_id"],), ref=ref + ":diri", judul="Rekening gaji Anda diganti",
                     isi=(f"Rekening gaji Anda diganti dari {t['dulu']} menjadi {t['kini'] or 'kosong'} oleh {t['oleh'] or 'bagian SDM'}. Bila bukan permintaan Anda, "
                          "hubungi bagian SDM sekarang juga."), link="me", entity_id=emp.get("entity_id") or None)


async def di_gaji(run_id: str, entity_id: str) -> List[Dict[str, Any]]:
    """Karyawan di penggajian ini yang rekeningnya baru diganti: `[{employee_id, name, at, oleh, dulu, kini, slip_lama}]`. `slip_lama` = slipnya
    dihitung sebelum rekeningnya diganti, jadi masih memuat rekening yang lama; `kini` = rekening di data karyawan sekarang, tersamar."""
    slip = {s["employee_id"]: dari_slip(s) async for s in db.hr_payslips.find({"run_id": run_id}, {"_id": 0, "employee_id": 1, "bank": 1})}
    out = []
    async for e in db.hr_employees.find({"id": {"$in": list(slip)}, f"{KOLOM}.at": {"$gt": ""}},
                                        {"_id": 0, "id": 1, "name": 1, KOLOM: 1, **{k: 1 for k in KOLOM_REKENING[KARYAWAN].values()}}).sort("name", 1):
        if t := await masih_baru(e, entity_id):
            r = rekening(KARYAWAN, e)
            out.append({"employee_id": e["id"], "name": e.get("name") or "", **t, "kini": sebut(r), "slip_lama": not _sama(slip[e["id"]], r)})
    return out
