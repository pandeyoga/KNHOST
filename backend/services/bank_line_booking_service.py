"""G3-E1 (RB-1, permintaan pemilik N6 + tambahan 29 Nov butir 2) — **Catat dari mutasi** di Rekonsiliasi Bank.

Satu tombol di baris mutasi yang belum cocok: pengguna memilih JENIS, sistem membuat dokumennya, memostingnya, dan
mencocokkan barisnya dalam satu aksi. Batal = jurnal balik + baris kembali belum cocok. Rencana:
`docs/superpowers/plans/2026-11-29-g3-e1-catat-mutasi.md`; sumber `docs/audit/permintaan-pemilik-2026-11-29/14_…` §1.

Golongan jenis (`JENIS`):
  * **langsung** — biaya bank, bunga, biaya berakun pilihan, pendapatan lain berakun pilihan, prive. Kas lewat pintu
    tunggal `cash_ledger.create_cash` (`ref_type="bank_statement_line"`, `ref_id` = id baris, `seq` per jenis) dengan
    lawan akun eksplisit (`contra_account_code`): akun dari Pemetaan Akun per PT (`kas_bank.beban_bank`,
    `kas_bank.pendapatan_bunga`, `ekuitas.prive`) atau dari daftar akun per PT yang diisi Finance
    (`bank.catat_mutasi_akun_keluar` / `…_masuk`, bawaan KOSONG — akun tidak ditebak, H4). Akun kontrol ditolak (P10).
  * **dokumen** — Pindah Dana, Setor pajak, setoran PPh 21 / BPJS: dokumen dibuat lewat layanannya sendiri dengan id tetap
    dari id baris, lalu baris ditautkan ke kas dokumen itu.
  * **nanti** — tagihan biaya (G4-C belum ada): tampil mati berpesan.

Wewenang per jenis = izin (`IZIN`), tidak pernah nama peran. Nilai aturan = Pusat Pengaturan
(`config_catalog_bank.py`, `config_catalog_kontrol.py`).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from services.bank_recon_service import HoldingConflict
from services.config_resolver import value_of

logger = logging.getLogger(__name__)

KUNCI_AKUN_KELUAR = "bank.catat_mutasi_akun_keluar"
KUNCI_AKUN_MASUK = "bank.catat_mutasi_akun_masuk"
KUNCI_LAMPIRAN = "bank.catat_mutasi_lampiran"
KUNCI_F8 = "kas.batas_biaya_tanpa_tagihan"
LETAK_PENGATURAN = "Pengaturan › Bank & uang yang nyangkut › Catat dari mutasi bank"

#: Katalog jenis. `akun`: ("peta", kunci Pemetaan Akun) | ("daftar", kunci daftar akun per PT). `seq` = penanda kas per
#: jenis (id kas tetap `cash_ledger.cash_id("bank_statement_line", id baris, arah, seq)`). Biaya bank & bunga memakai
#: `seq="charge"` dan kategori jalur lama `book_charge` supaya kasnya identik dengan yang sudah tercatat.
JENIS: Dict[str, Dict[str, Any]] = {
    "biaya_bank": {"label": "Biaya bank", "arah": "out", "golongan": "langsung", "kind": "charge", "seq": "charge",
                   "kategori": "biaya administrasi bank", "akun": ("peta", "kas_bank.beban_bank"),
                   "keterangan": "Biaya administrasi atau transfer yang dipotong bank."},
    "biaya": {"label": "Biaya (pilih akun)", "arah": "out", "golongan": "langsung", "seq": "biaya",
              "kategori": "biaya dari mutasi", "akun": ("daftar", KUNCI_AKUN_KELUAR), "tipe_akun": "expense",
              "keterangan": "Listrik, sewa, jasa, dan biaya lain yang dibayar dari rekening ini."},
    "prive": {"label": "Prive (diambil pemilik)", "arah": "out", "golongan": "langsung", "seq": "prive",
              "kategori": "prive", "akun": ("peta", "ekuitas.prive"),
              "keterangan": "Uang perusahaan yang diambil pemilik."},
    "bunga": {"label": "Bunga / jasa giro", "arah": "in", "golongan": "langsung", "kind": "interest", "seq": "charge",
              "kategori": "pendapatan bunga bank", "akun": ("peta", "kas_bank.pendapatan_bunga"),
              "keterangan": "Bunga atau jasa giro yang masuk sendiri ke rekening."},
    "pendapatan": {"label": "Pendapatan lain (pilih akun)", "arah": "in", "golongan": "langsung", "seq": "pendapatan",
                   "kategori": "pendapatan dari mutasi", "akun": ("daftar", KUNCI_AKUN_MASUK), "tipe_akun": "income",
                   "keterangan": "Klaim asuransi, penjualan barang bekas, dan pendapatan lain di luar penjualan."},
    "pindah_dana": {"label": "Pindah dana antar rekening sendiri", "arah": "both", "golongan": "dokumen",
                    "keterangan": "Setor tunai, isi kas kecil, atau pindah ke rekening lain PT ini (Pindah Dana)."},
    "setor_pajak": {"label": "Setor pajak (PPN, PPh 23, PPh 4(2))", "arah": "out", "golongan": "dokumen",
                    "keterangan": "Hutang pajak masa yang dipilih turun (dokumen Setor pajak)."},
    "setor_gaji": {"label": "Setor PPh 21 / BPJS", "arah": "out", "golongan": "dokumen",
                   "keterangan": "Setoran kewajiban gaji masa yang dipilih (Penggajian › Setoran & Pajak)."},
    "tagihan_biaya": {"label": "Tagihan biaya (pemasok tercatat)", "arah": "out", "golongan": "nanti",
                      "keterangan": "Biaya besar dengan pemasok tercatat."},
}
URUTAN = ("biaya_bank", "biaya", "prive", "bunga", "pendapatan", "pindah_dana", "setor_pajak", "setor_gaji",
          "tagihan_biaya")

#: Izin per jenis (semua pasangan wajib). Jenis dokumen = pola F1 kwitansi dari mutasi: `cash.create` (menautkan baris)
#: + izin dokumennya.
IZIN: Dict[str, Tuple[Tuple[str, str], ...]] = {
    "biaya_bank": (("bank_line", "post"),),
    "biaya": (("bank_line", "post"),),
    "prive": (("bank_line", "post"),),
    "bunga": (("bank_line", "post"),),
    "pendapatan": (("bank_line", "post"),),
    "pindah_dana": (("cash", "create"),),
    "setor_pajak": (("cash", "create"), ("tax_remittance", "create"), ("tax_remittance", "post")),
    "setor_gaji": (("cash", "create"), ("payroll", "pay")),
    "tagihan_biaya": (),
}

PESAN_NANTI = ("Belum tersedia: tagihan biaya dengan pemasok tercatat menyusul. Biaya kecil dicatat dengan jenis "
               "Biaya.")
PESAN_DAFTAR_KOSONG = ("Daftar akun {apa} untuk catat dari mutasi belum diisi untuk {pt}. Minta Finance mengisinya di "
                       f"{LETAK_PENGATURAN}.")
STATUS_BARIS = {"matched": "sudah dicocokkan", "holding": "sudah dititipkan", "ignored": "diabaikan"}
SETOR_GAJI = ({"kode": "bpjs", "nama": "BPJS"}, {"kode": "pph21", "nama": "PPh 21"})


def _r(v: Any) -> float:
    return round(float(v or 0), 2)


def _arah_cocok(jenis: str, arah: str) -> bool:
    a = JENIS[jenis]["arah"]
    return a == "both" or a == arah


async def _nama_pt(entity_id: str) -> str:
    from services.cash_ledger import _nama_pt as nama
    return await nama(entity_id)


async def _ent_baris(ln: Dict[str, Any], entity_ids: Optional[List[str]], active_entity: str = "") -> str:
    from services import bank_recon_service as brs
    if ln.get("entity_id"):
        return ln["entity_id"]
    acc = await brs._account(ln["bank_account_id"], entity_ids)
    return brs._stamp_entity(acc, active_entity)


# ── Pengaturan ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def akun_pilihan(entity_id: str, arah: str) -> List[Dict[str, Any]]:
    """Akun yang boleh dipilih untuk jenis berakun pilihan di PT itu: isi `bank.catat_mutasi_akun_keluar` (arah keluar,
    akun beban) / `…_masuk` (arah masuk, akun pendapatan), disaring: akun ada di bagan akun PT, aktif, bisa diposting,
    jenisnya sesuai, dan bukan akun kontrol (P10). → `[{code, name}]` (urutan daftar pengaturan)."""
    from services import gl_mapping_registry as reg
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    kunci = KUNCI_AKUN_KELUAR if arah == "out" else KUNCI_AKUN_MASUK
    tipe = "expense" if arah == "out" else "income"
    nilai = await value_of(kunci, {"entity_id": entity_id or ""})
    kode: List[str] = []
    for k in nilai if isinstance(nilai, list) else []:
        k = str(k or "").strip()
        if k and k not in kode:
            kode.append(k)
    if not kode:
        return []
    accs = await gl.effective_accounts(kode, entity_id or None)
    kontrol = await glm.control_accounts(entity_id or None)
    out = []
    for k in kode:
        a = accs.get(k) or {}
        if not a or a.get("is_active") is False or a.get("is_postable") is False:
            continue
        if reg.norm_type(a.get("type")) != tipe or k in kontrol:
            continue
        out.append({"code": k, "name": a.get("name") or ""})
    return out


async def wajib_lampiran(entity_id: str, butuh_orang_kedua: bool) -> bool:
    """`bank.catat_mutasi_lampiran` PT itu: `selalu` → wajib; `di_atas_batas` → wajib bila pencatatan butuh orang kedua
    (O5-5); `tidak` → tidak pernah."""
    v = str(await value_of(KUNCI_LAMPIRAN, {"entity_id": entity_id or ""}) or "").strip()
    return v == "selalu" or (v == "di_atas_batas" and bool(butuh_orang_kedua))


async def batas_f8(entity_id: str) -> float:
    """Batas biaya tanpa tagihan (F8) PT itu; 0 = tanpa batas."""
    try:
        return _r(await value_of(KUNCI_F8, {"entity_id": entity_id or ""}))
    except (TypeError, ValueError):
        import config_registry as registry
        return _r(registry.require(KUNCI_F8)["default"])


async def _akun_peta(kunci: str, entity_id: str) -> Dict[str, Any]:
    """Akun Pemetaan Akun PT itu + namanya; kode kosong bila belum dipetakan."""
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    kode = await glm.account_for(kunci, entity_id or None)
    if not kode:
        return {"code": "", "name": ""}
    a = (await gl.effective_accounts([kode], entity_id or None)).get(kode) or {}
    return {"code": kode, "name": a.get("name") or "", "aktif": bool(a) and a.get("is_active") is not False
            and a.get("is_postable") is not False}


# ── Izin ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def izin_kurang(jenis: str, actor: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Pasangan izin jenis ini yang TIDAK dipegang peran aktor."""
    from dependencies import has_permission
    return [(r, a) for r, a in IZIN.get(jenis, ()) if not await has_permission(actor or {}, r, a)]


async def tolak_tanpa_izin(jenis: str, actor: Dict[str, Any]) -> None:
    """403 baku (`dependencies.denied`, pesan tanpa kode izin) bila aktor tidak memegang semua izin jenis ini."""
    from dependencies import denied
    kurang = await izin_kurang(jenis, actor)
    if kurang:
        raise denied(kurang)


# ── Pilihan jenis per baris ──────────────────────────────────────────────────────────────────────────────────────────
async def _rekening_lawan(ln: Dict[str, Any], entity_id: str) -> List[Dict[str, Any]]:
    from services import bank_service as bs
    out = []
    async for a in db.bank_accounts.find({"entity_id": entity_id, "id": {"$ne": ln.get("bank_account_id")}},
                                         {"_id": 0}):
        if bs._aktif(a):
            out.append({"id": a["id"], "name": a.get("name") or a["id"], "cash_type": bs.account_cash_type(a)})
    out.sort(key=lambda x: x["name"])
    return out


async def _satu_pilihan(jenis: str, ln: Dict[str, Any], ent: str, actor: Dict[str, Any],
                        alasan_baris: str) -> Dict[str, Any]:
    info = JENIS[jenis]
    row: Dict[str, Any] = {"id": jenis, "label": info["label"], "arah": info["arah"], "golongan": info["golongan"],
                           "keterangan": info.get("keterangan", ""), "tersedia": False, "alasan": ""}
    if info["golongan"] == "nanti":
        row["alasan"] = PESAN_NANTI
        return row
    alasan = alasan_baris
    if not alasan and await izin_kurang(jenis, actor):
        from dependencies import denied_message
        alasan = denied_message(list(await izin_kurang(jenis, actor)))
    sumber = info.get("akun")
    if sumber and sumber[0] == "peta":
        akun = await _akun_peta(sumber[1], ent)
        row["akun"] = [akun] if akun["code"] else []
        if not alasan and not akun["code"]:
            if jenis == "prive":
                from services.cash_ledger import PESAN_PRIVE_BELUM_DIPETAKAN
                alasan = PESAN_PRIVE_BELUM_DIPETAKAN.format(pt=await _nama_pt(ent))
            else:
                alasan = f"Akun {info['label'].lower()} belum ditetapkan di Pemetaan Akun {await _nama_pt(ent)}."
    elif sumber and sumber[0] == "daftar":
        row["akun"] = await akun_pilihan(ent, info["arah"])
        if not alasan and not row["akun"]:
            apa = "beban" if info["arah"] == "out" else "pendapatan"
            alasan = PESAN_DAFTAR_KOSONG.format(apa=apa, pt=await _nama_pt(ent))
    elif jenis == "pindah_dana":
        row["rekening"] = await _rekening_lawan(ln, ent)
        if not alasan and not row["rekening"]:
            alasan = f"{await _nama_pt(ent)} belum punya rekening aktif lain untuk tujuan pindah dana."
    elif jenis == "setor_pajak":
        from services import tax_remittance_service as trm
        row["pajak_jenis"] = await trm.jenis_untuk_layar(ent)
        if not alasan and not row["pajak_jenis"]:
            alasan = "Belum ada jenis setor pajak yang aktif untuk PT ini."
    elif jenis == "setor_gaji":
        row["gaji_jenis"] = [dict(x) for x in SETOR_GAJI]
    if jenis == "biaya":
        row["batas_f8"] = await batas_f8(ent)
    row["tersedia"] = not alasan
    row["alasan"] = alasan
    return row


async def pilihan(line_id: str, actor: Dict[str, Any], entity_ids: Optional[List[str]] = None,
                  active_entity: str = "") -> Dict[str, Any]:
    """Jenis pencatatan untuk satu baris (sesuai arah, izin aktor, pengaturan PT baris) — untuk pop-up layar. Tanpa
    tulisan. Baris PT di luar cakupan → 403 (`bank_recon_service._line`)."""
    from services import bank_recon_service as brs
    ln = await brs._line(line_id, entity_ids)
    ent = await _ent_baris(ln, entity_ids, active_entity)
    arah = brs._norm_dir(ln.get("direction"))
    alasan_baris = ""
    if ln.get("status") in STATUS_BARIS:
        alasan_baris = f"Mutasi ini {STATUS_BARIS[ln['status']]}."
    acc = await db.bank_accounts.find_one({"id": ln.get("bank_account_id")}, {"_id": 0, "name": 1}) or {}
    jenis = [await _satu_pilihan(j, ln, ent, actor, alasan_baris) for j in URUTAN if _arah_cocok(j, arah)]
    return {
        "line": {"id": ln["id"], "amount": _r(ln.get("amount")), "direction": arah, "stmt_date": ln.get("stmt_date"),
                 "description": ln.get("description") or "", "entity_id": ent, "entity_name": await _nama_pt(ent),
                 "bank_account_id": ln.get("bank_account_id"), "bank_account_name": acc.get("name") or "",
                 "status": ln.get("status")},
        "jenis": jenis, "alasan_baris": alasan_baris,
        "batas": {"f8": await batas_f8(ent)},
    }


def _pesan_http(exc: Exception) -> str:
    if isinstance(exc, HTTPException):
        d = exc.detail
        return d.get("message", str(d)) if isinstance(d, dict) else str(d)
    return str(exc)


# ═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════
#  CATAT (pintu tunggal per jenis)
# ═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════
class CatatConflict(HoldingConflict):
    """Keadaan/pengaturan menahan pencatatan (router → 409, pola `HoldingConflict`). Pesan siap tampil."""


EPS = 0.005
PESAN_JENIS = "Jenis pencatatan tidak dikenal. Pilih salah satu jenis di pop-up Catat dari mutasi."
PESAN_STATUS = {"matched": "Baris sudah tertaut. Lepaskan dulu.",
                "holding": "Baris berstatus titipan. Batalkan titipan dulu.",
                "ignored": "Baris diabaikan. Batalkan abaikan dulu."}


def _periksa_status(ln: Dict[str, Any]) -> None:
    st = ln.get("status") or "unmatched"
    if st in PESAN_STATUS:
        raise ValueError(PESAN_STATUS[st])


def _label_kas(jenis: str) -> str:
    return {"biaya": "Biaya", "pendapatan": "Pendapatan lain"}.get(jenis, JENIS[jenis]["label"])


async def _preflight_jurnal(ent: str, ln: Dict[str, Any], arah: str, amount: float, kontra: str) -> None:
    """Baris jurnal kas yang AKAN terbit diperiksa tanpa tulisan (akun aktif & bisa diposting, periode) — sama dengan
    `gl.preflight_cash` untuk arah keluar; arah masuk memakai pasangan Dr kas / Cr lawan yang sama dengan jurnalnya."""
    from services import bank_service as bs
    from services import gl_service as gl
    acc = await db.bank_accounts.find_one({"id": ln.get("bank_account_id")}, {"_id": 0}) or {}
    txn = {"direction": arah, "amount": amount, "entity_id": ent, "account_id": ln.get("bank_account_id") or "",
           "cash_type": bs.account_cash_type(acc) if acc else "kas_besar", "ref_type": "bank_statement_line",
           "contra_account_code": kontra, "txn_date": ln.get("stmt_date") or ""}
    try:
        if arah == "out":
            await gl.preflight_cash(txn)
        else:
            kas = await gl._cash_account(txn, ent)
            await gl.preflight_entry(lines=gl._balanced_pair(kas, kontra, amount, "preflight"), entity_id=ent,
                                     date=ln.get("stmt_date") or "", source_type="cash_transaction")
    except gl.JournalValidationError as exc:
        raise ValueError(f"Mutasi ini belum bisa dicatat: {exc}") from exc


async def periksa_langsung(ln: Dict[str, Any], jenis: str, isi: Dict[str, Any], ent: str) -> Dict[str, Any]:
    """PERIKSA jenis langsung tanpa tulisan: status & arah baris, akun (pemetaan PT / daftar akun PT, bukan akun kontrol),
    batas F8 (jenis Biaya), periode tanggal mutasi, dan baris jurnal yang akan terbit. → niat pencatatan.
    Galat: `ValueError` (400), `CatatConflict` (409), `gl.ClosedPeriodError` (409)."""
    from core_utils import rupiah
    from services import bank_recon_service as brs
    from services import gl_mapping_registry as reg
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    from services.book_date import periksa_periode_dokumen
    info = JENIS[jenis]
    _periksa_status(ln)
    arah = brs._norm_dir(ln.get("direction"))
    if not _arah_cocok(jenis, arah):
        raise ValueError(f"{_label_kas(jenis)} hanya untuk dana {'KELUAR' if info['arah'] == 'out' else 'MASUK'} — "
                         f"baris ini dana {'masuk' if arah == 'in' else 'keluar'}.")
    amount = _r(ln.get("amount"))
    if amount <= EPS:
        raise ValueError("Nominal mutasi nol — tidak ada yang bisa dicatat.")
    pt = await _nama_pt(ent)
    sumber = info["akun"]
    if sumber[0] == "peta":
        akun = await _akun_peta(sumber[1], ent)
        if not akun["code"]:
            if jenis == "prive":
                from services.cash_ledger import PESAN_PRIVE_BELUM_DIPETAKAN
                raise CatatConflict(PESAN_PRIVE_BELUM_DIPETAKAN.format(pt=pt))
            raise CatatConflict(f"Akun {info['label'].lower()} belum ditetapkan di Pemetaan Akun {pt}. Minta Finance "
                                "memetakannya di Pengaturan › Keuangan & Pajak › Pemetaan Akun.")
        if not akun.get("aktif"):
            raise CatatConflict(f"Akun {akun['code']} ({info['label'].lower()}) di Pemetaan Akun {pt} tidak aktif atau "
                                "tidak bisa diposting. Perbaiki pemetaannya dulu.")
    else:
        kode = str(isi.get("account_code") or "").strip()
        apa = "beban" if info["arah"] == "out" else "pendapatan"
        if not kode:
            raise ValueError(f"Pilih akun {apa} untuk mencatat {_label_kas(jenis).lower()} dari mutasi ini.")
        kontrol = await glm.control_accounts(ent or None)
        if kode in kontrol:
            led = reg.CONTROL_LEDGERS[kontrol[kode]]
            raise ValueError(f"Akun {kode} adalah akun kontrol {led['label']} dan tidak menerima pencatatan dari "
                             f"mutasi. Catat lewat {led['dokumen']}.")
        pilih = {a["code"]: a for a in await akun_pilihan(ent, info["arah"])}
        if kode not in pilih:
            raise ValueError(f"Akun {kode} tidak ada di daftar akun {apa} untuk catat dari mutasi {pt}, atau tidak "
                             f"aktif. Pilih akun dari daftar, atau minta Finance menambahkannya di {LETAK_PENGATURAN}.")
        akun = {"code": kode, "name": pilih[kode]["name"]}
    if jenis == "biaya":   # F8 (O5-2) — biaya besar wajib lewat tagihan biaya (belum ada → ditolak berpesan)
        batas = await batas_f8(ent)
        if batas > EPS and amount > batas + EPS:
            raise CatatConflict(f"Biaya di atas {rupiah(batas)} wajib dicatat sebagai tagihan biaya dengan pemasok "
                                "tercatat. Tagihan biaya belum tersedia di aplikasi; bila biaya ini memang dicatat "
                                f"langsung, minta Admin menaikkan batasnya di {LETAK_PENGATURAN}.")
    await gl.seed_default_coa()   # akun bawaan ada (database baru) — jurnal tidak jatuh ke Suspense
    await periksa_periode_dokumen(ent, ln.get("stmt_date") or None, jenis="transaksi bank")   # PK-37 (K-03)
    await gl.preflight_posting(ent, ln.get("stmt_date") or "")                             # P2 (PK-15)
    await _preflight_jurnal(ent, ln, arah, amount, akun["code"])
    return {"jenis": jenis, "kind": info.get("kind", jenis), "label": _label_kas(jenis), "arah": arah,
            "seq": info["seq"], "kategori": info["kategori"], "account_code": akun["code"],
            "account_name": akun.get("name") or "", "amount": amount, "entity_id": ent,
            "note": str(isi.get("note") or "").strip()[:500]}


async def _kas_langsung(ln: Dict[str, Any], niat: Dict[str, Any], pembuat: str) -> Dict[str, Any]:
    """EFEK + JURNAL: kas ber-id tetap (`seq` jenis) lewat pintu tunggal; kas yang sudah ada (jurnal gagal tadi)
    dipakai ulang. Jurnal gagal → `CatatConflict` (kas tersimpan `failed`, tampil di Posting Gagal "Transaksi Kas")."""
    from services import cash_ledger
    prior = None
    if niat["kind"] in ("charge", "interest"):
        # PK-20 — kas biaya/bunga bank lama ber-id acak untuk rujukan + kategori yang sama dipakai lewat `txn_id`.
        prior = await db.cash_transactions.find_one(
            {"ref_type": "bank_statement_line", "ref_id": ln["id"], "category": niat["kategori"],
             "status": {"$ne": "void"}}, {"_id": 0, "id": 1})
    desc = (ln.get("description") or "")[:80]
    if niat["kind"] in ("charge", "interest"):
        teks = f"{niat['label']} — {desc}"                      # bentuk lama `book_charge` (jurnal identik)
    else:
        teks = f"{niat['label']} {niat['account_name'] or niat['account_code']} — {desc}"
    if niat.get("note"):
        teks += f" · {niat['note']}"
    try:
        return await cash_ledger.create_cash(
            entity_id=niat["entity_id"], direction=niat["arah"], amount=niat["amount"], ref_type="bank_statement_line",
            ref_id=ln["id"], seq=niat["seq"], txn_id=(prior or {}).get("id", ""), account_id=ln["bank_account_id"],
            txn_date=ln.get("stmt_date") or "", category=niat["kategori"], contra_account_code=niat["account_code"],
            actor=pembuat, description=teks, extra={"reconciled_amount": 0.0, "catat_mutasi_jenis": niat["jenis"]})
    except cash_ledger.CashPostingError as exc:
        raise CatatConflict(f"Kas {exc.txn.get('number', '')} sudah tercatat, tetapi jurnalnya gagal: {exc.error}. "
                            "Perbaiki sebabnya lalu catat lagi dari baris ini.") from exc


async def _tautkan_langsung(lid: str, cdoc: Dict[str, Any], niat: Dict[str, Any], actor_name: str,
                            ekstra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Potret pencatatan di baris (`charge`) lalu tautan 1:1 ke kasnya (`match_type="charge"`, pembaliknya satu:
    `_unlink → _reverse_charge`). Gagal menaut → potret dicabut lagi (pemanggil melepas klaim)."""
    from core_utils import now_iso
    from services import bank_recon_service as brs
    je = await db.journal_entries.find_one(
        {"source_type": "cash_transaction", "source_id": cdoc["id"], "status": {"$ne": "void"}},
        {"_id": 0, "id": 1, "number": 1})
    charge = {"kind": niat["kind"], "jenis": niat["jenis"], "label": niat["label"], "cash_txn_id": cdoc["id"],
              "cash_number": cdoc.get("number", ""), "je_id": (je or {}).get("id", ""),
              "je_number": (je or {}).get("number", ""), "account_code": niat["account_code"],
              "account_name": niat.get("account_name") or "", "at": now_iso(), "by": actor_name,
              "note": niat.get("note") or "", **(ekstra or {})}
    await db.bank_statement_lines.update_one({"id": lid}, {"$set": {"charge": charge, "suggestions": [],
                                                                     "updated_at": now_iso()}})
    try:
        ln = await brs._line(lid, None)
        await brs._link(ln, [{"txn_id": cdoc["id"], "amount": niat["amount"]}], actor_name, "charge", "1:1")
    except Exception:
        await db.bank_statement_lines.update_one({"id": lid, "status": {"$ne": "matched"}},
                                                 {"$set": {"charge": {}, "updated_at": now_iso()}})
        raise
    return charge


async def bukukan_langsung(ln: Dict[str, Any], niat: Dict[str, Any], actor_name: str, *, pembuat: str = "",
                           ekstra: Optional[Dict[str, Any]] = None,
                           syarat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """KLAIM baris → kas + jurnal → tautan → SELESAI. Gagal di tengah → klaim dicabut (bisa diulang tanpa admin);
    kas yang sudah tercatat dipakai ulang saat diulang (id tetap)."""
    from core_utils import now_iso, safe_doc
    from services import atomic_claim as _saga
    lid = ln["id"]
    lk = await _saga.claim("bank_statement_lines", lid, "catat_mutasi", actor=actor_name,
                           precondition={"status": "unmatched", **(syarat or {})})
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    try:
        cdoc = await _kas_langsung(lk, niat, pembuat or actor_name)
        charge = await _tautkan_langsung(lid, cdoc, niat, actor_name, ekstra)
    except Exception:
        await _saga.release("bank_statement_lines", lid, token)
        raise
    await db.bank_statement_lines.update_one({"id": lid}, _saga.finish_set({"updated_at": now_iso()}))
    out = safe_doc(await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0}))
    return {**out, "hasil": "dicatat", "jenis": niat["jenis"], "kind": niat["kind"], "label": niat["label"],
            "cash_number": charge["cash_number"], "je_number": charge["je_number"],
            "account_code": niat["account_code"],
            "pesan": f"{niat['label']} dicatat: kas {charge['cash_number']}, jurnal {charge['je_number'] or '—'}."}


async def catat(line_id: str, isi: Dict[str, Any], actor: Dict[str, Any], entity_ids: Optional[List[str]] = None,
                active_entity: str = "") -> Dict[str, Any]:
    """Pintu tunggal "Catat dari mutasi": jenis → izin jenis (403) → baris (cakupan PT) → alur jenisnya."""
    from services import bank_recon_service as brs
    jenis = str((isi or {}).get("jenis") or "").strip()
    if jenis not in JENIS:
        raise ValueError(PESAN_JENIS)
    if JENIS[jenis]["golongan"] == "nanti":
        raise ValueError(PESAN_NANTI)
    await tolak_tanpa_izin(jenis, actor)
    ln = await brs._line(line_id, entity_ids)
    ent = await _ent_baris(ln, entity_ids, active_entity)
    nama = (actor or {}).get("name") or (actor or {}).get("email") or ""
    if JENIS[jenis]["golongan"] == "langsung":
        niat = await periksa_langsung(ln, jenis, isi or {}, ent)
        return await bukukan_langsung(ln, niat, nama)
    raise ValueError(PESAN_JENIS)


# ── Ulang dari Posting Gagal ─────────────────────────────────────────────────────────────────────────────────────────
def _jenis_dari_kas(kas: Dict[str, Any]) -> str:
    if kas.get("catat_mutasi_jenis") in JENIS:
        return kas["catat_mutasi_jenis"]
    lama = {("out", "biaya administrasi bank"): "biaya_bank", ("in", "pendapatan bunga bank"): "bunga"}
    return lama.get((kas.get("direction"), kas.get("category")), "")


async def lanjut_dari_kas(kas: Dict[str, Any]) -> None:
    """Kait panel Posting Gagal (`posting_registry._retry_cash`) SESUDAH jurnal kas diulang: kas catat-dari-mutasi
    (`ref_type="bank_statement_line"`) yang jurnalnya kini terbit menautkan barisnya bila baris masih belum cocok dan
    tidak sedang diproses. Efek samping: galat dicatat di log, tidak menggagalkan ulang jurnal."""
    from services import atomic_claim as _saga
    if (kas or {}).get("ref_type") != "bank_statement_line" or not kas.get("ref_id"):
        return
    try:
        fresh = await db.cash_transactions.find_one({"id": kas.get("id")}, {"_id": 0}) or {}
        jenis = _jenis_dari_kas(fresh)
        ln = await db.bank_statement_lines.find_one({"id": kas["ref_id"]}, {"_id": 0})
        if not jenis or not ln or fresh.get("status") == "void" or fresh.get("gl_status") != "posted":
            return
        if ln.get("status") != "unmatched" or ln.get(_saga.LOCK) or abs(_r(ln.get("amount"))
                                                                         - _r(fresh.get("amount"))) > EPS:
            return
        kode = fresh.get("contra_account_code") or ""
        a = await _akun_nama(kode, fresh.get("entity_id") or "")
        niat = {"jenis": jenis, "kind": JENIS[jenis].get("kind", jenis), "label": _label_kas(jenis),
                "arah": fresh.get("direction"), "seq": JENIS[jenis]["seq"], "kategori": fresh.get("category") or "",
                "account_code": kode, "account_name": a, "amount": _r(fresh.get("amount")),
                "entity_id": fresh.get("entity_id") or "", "note": ""}
        await bukukan_langsung(ln, niat, "Sistem (ulang Posting Gagal)", pembuat=fresh.get("created_by") or "")
    except Exception as exc:  # noqa: BLE001 — jurnal sudah terbit; tautan bisa diulang dari baris
        logger.warning("[G3-E1] tautan baris mutasi sesudah ulang kas %s gagal: %s", kas.get("id"), exc)


async def _akun_nama(kode: str, ent: str) -> str:
    from services import gl_service as gl
    if not kode:
        return ""
    return ((await gl.effective_accounts([kode], ent or None)).get(kode) or {}).get("name") or ""
