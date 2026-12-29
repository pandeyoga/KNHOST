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
  * **dokumen** — Pindah Dana, Setor pajak, setoran PPh 21 / BPJS: dokumen dibuat lewat layanannya sendiri dengan id
    tetap dari id baris, lalu baris ditautkan ke kas dokumen itu.
  * **dokumen (G6-C, RB-2)** — `tagihan_biaya_baru`: tagihan biaya DIBUAT dari baris (pemasok non-produk, baris
    beban/aset, PPN, lampiran baris) lalu DIBAYAR dari baris yang sama dalam satu alur; di atas batas orang kedua
    tagihan menunggu persetujuan dan dibayar dari baris itu sesudah disetujui (`tautkan_dokumen("vendor_bill", …)`).
  * **arahan** — tagihan biaya yang SUDAH ada (G4-C): TIDAK dicatat di pintu ini. Pilihan mengarahkan ke jalur yang ada — buat/pilih
    Tagihan Biaya lalu bayar dari mutasi ini lewat Bayar pemasok (`POST /vendor-bills/{id}/pay` dengan `bank_line_id`,
    klaim `match_lock` G3 U-I2). Tersedia bila `tagihan_biaya.aktif` PT mutasi dan izin `expense_bill.view` + `.pay`
    (perbaikan tinjauan akhir G4, I-3).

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
    "biaya_bank": {"label": "Biaya bank", "arah": "out", "golongan": "langsung", "dua_orang": True, "kind": "charge",
                   "seq": "charge",
                   "kategori": "biaya administrasi bank", "akun": ("peta", "kas_bank.beban_bank"),
                   "keterangan": "Biaya administrasi atau transfer yang dipotong bank."},
    "biaya": {"label": "Biaya (pilih akun)", "arah": "out", "golongan": "langsung", "dua_orang": True, "seq": "biaya",
              "kategori": "biaya dari mutasi", "akun": ("daftar", KUNCI_AKUN_KELUAR), "tipe_akun": "expense",
              "keterangan": "Listrik, sewa, jasa, dan biaya lain yang dibayar dari rekening ini."},
    "prive": {"label": "Prive (diambil pemilik)", "arah": "out", "golongan": "langsung", "dua_orang": True,
              "seq": "prive",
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
    "tagihan_biaya_baru": {"label": "Buat tagihan biaya dari mutasi ini", "arah": "out", "golongan": "dokumen",
                           "keterangan": ("Sewa, listrik, jasa, atau aset dari pemasok tercatat: tagihan biaya dibuat dari "
                                          "mutasi ini lalu langsung dibayar dari mutasi yang sama. Di atas batas orang "
                                          "kedua, tagihan menunggu persetujuan dan dibayar sesudah disetujui.")},
    "tagihan_biaya": {"label": "Bayar tagihan biaya yang sudah ada", "arah": "out", "golongan": "arahan",
                      "keterangan": ("Tagihan biaya yang sudah tercatat: pilih tagihannya (dibuat di Keuangan › Hutang › "
                                     "Tagihan › Buat tagihan biaya), lalu bayar dari mutasi ini."),
                      "arahan": {"aksi": "bayar_pemasok", "ledger": "biaya"}},
}
URUTAN = ("biaya_bank", "biaya", "prive", "bunga", "pendapatan", "pindah_dana", "setor_pajak", "setor_gaji",
          "tagihan_biaya_baru", "tagihan_biaya")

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
    "tagihan_biaya": (("expense_bill", "view"), ("expense_bill", "pay")),   # arahan: izin jalur Bayar pemasok
    # G6-C (RB-2) — buat + ajukan + bayar tagihan biaya (izin pintu-pintu tagihan biaya yang dipakai).
    "tagihan_biaya_baru": (("expense_bill", "create"), ("expense_bill", "update"), ("expense_bill", "pay")),
}

LETAK_TAGIHAN_BIAYA = "Keuangan › Hutang › Tagihan › Buat tagihan biaya"
#: Perbaikan G4 (I-3) — tagihan biaya tidak dicatat dari pintu ini: arahkan ke jalur yang ada.
PESAN_ARAHAN = ("Tagihan biaya tidak dicatat dari sini: pilih tagihan biayanya (atau buat dulu di "
                f"{LETAK_TAGIHAN_BIAYA}), lalu bayar dari mutasi ini lewat Bayar pemasok — kas pembayarannya langsung "
                "tertaut ke mutasi.")
PESAN_TAGIHAN_MATI = ("Tagihan biaya belum dipakai di {pt}. Pemegang izin kelola pengaturan bisa menyalakannya di "
                      "Pengaturan › Pembelian, makloon & tagihan pemasok › Tagihan biaya (pemasok non-produk).")
PESAN_DAFTAR_KOSONG = ("Daftar akun {apa} untuk catat dari mutasi belum diisi untuk {pt}. Minta Finance mengisinya di "
                       f"{LETAK_PENGATURAN}.")
STATUS_BARIS = {"matched": "sudah dicocokkan", "holding": "sudah dititipkan", "ignored": "diabaikan"}
#: Aksi kontrol dua orang (`kontrol_aksi.py`, `config_catalog_kontrol.py`) — beban dari mutasi bank keluar.
AKSI = "catat_mutasi"
MENUNGGU = "menunggu"
PESAN_ADA_AJUAN = ("Mutasi ini punya pengajuan pencatatan yang menunggu persetujuan. Setujui, tolak, atau batalkan "
                   "pengajuannya dulu.")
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


async def pesan_f8(entity_id: str, batas: float) -> str:
    """Kalimat penolakan F8: biaya di atas batas dicatat sebagai tagihan biaya. Menunjuk jalur yang ada (buat tagihan
    biaya lalu bayar dari mutasi), atau cara menyalakan tagihan biaya bila PT belum memakainya — tidak pernah menyuruh
    menaikkan batas (kontrol pemilik O5-2; perbaikan tinjauan akhir G4, I-3)."""
    from core_utils import rupiah
    from services import expense_bill_service as ebs
    awal = f"Biaya di atas {rupiah(batas)} wajib dicatat sebagai tagihan biaya dengan pemasok tercatat"
    if not await ebs.aktif(entity_id):
        return f"{awal}. {PESAN_TAGIHAN_MATI.format(pt=await _nama_pt(entity_id))} Sesudah itu buat tagihan biayanya " \
               "lalu bayar dari mutasi ini lewat Bayar pemasok."
    return (f"{awal}: pilih Buat tagihan biaya dari mutasi ini (tagihan dibuat dan dibayar sekaligus), atau buat "
            f"tagihannya di {LETAK_TAGIHAN_BIAYA} / pilih yang sudah ada lalu bayar dari mutasi ini lewat Bayar pemasok "
            "— kas pembayarannya langsung tertaut ke mutasi.")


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
    alasan = alasan_baris
    kurang = await izin_kurang(jenis, actor) if not alasan else []
    if kurang:
        from dependencies import denied_message
        alasan = denied_message(list(kurang))
    if info["golongan"] == "arahan":   # perbaikan G4 (I-3) — tagihan biaya: arahkan ke Bayar pemasok
        from services import expense_bill_service as ebs
        if not alasan and not await ebs.aktif(ent):
            alasan = PESAN_TAGIHAN_MATI.format(pt=await _nama_pt(ent))
        if not alasan:
            row["arahan"] = dict(info["arahan"])
        row["tersedia"] = not alasan
        row["alasan"] = alasan
        return row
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
        # Perbaikan putaran 1 (I-3) — Pindah Dana yang sudah ada untuk sisi rekening ini (dibuat dari mutasi rekening
        # lawan, atau dari menu Pindah Dana): baris menaut ke kasnya, bukan membuat dokumen kedua.
        terbuka = await pdn_terbuka(ln, ent)
        row["pdn_terbuka"] = [_ringkas_pdn(ln, d) for d in terbuka]
        if not alasan and terbuka:
            alasan = _alasan_pdn_terbuka(terbuka)
    elif jenis == "setor_pajak":
        from services import tax_remittance_service as trm
        row["pajak_jenis"] = await trm.jenis_untuk_layar(ent)
        if not alasan and not row["pajak_jenis"]:
            alasan = "Belum ada jenis setor pajak yang aktif untuk PT ini."
    elif jenis == "setor_gaji":
        row["gaji_jenis"] = [dict(x) for x in SETOR_GAJI]
    elif jenis == "tagihan_biaya_baru":   # G6-C (RB-2) — isian form tagihan biaya (sama dengan form di menu Hutang)
        from services import expense_bill_service as ebs
        if not alasan and not await ebs.aktif(ent):
            alasan = PESAN_TAGIHAN_MATI.format(pt=await _nama_pt(ent))
        if not alasan:
            m = await ebs.meta(ent)
            row.update({k: m[k] for k in ("pemasok", "akun_beban", "wajib_lampiran", "ppn_rate", "ppn_efektif",
                                          "kontrol", "kategori_aset", "adp", "adp_siap", "lokasi")})
            if not row["pemasok"]:
                alasan = "Belum ada pemasok non-produk yang aktif. Tambahkan dulu di Keuangan › Vendor biaya."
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
    aj = ln.get("ajuan_catat") or {}
    if not alasan_baris and aj.get("status") == MENUNGGU:
        alasan_baris = PESAN_ADA_AJUAN
    jenis = [await _satu_pilihan(j, ln, ent, actor, alasan_baris) for j in URUTAN if _arah_cocok(j, arah)]
    tertinggal = await kas_tertinggal(ln["id"]) if not alasan_baris else None
    if tertinggal:   # perbaikan putaran 1 (I-1) — hanya jenis & akun kas yang sudah tercatat
        jt = _jenis_dari_kas(tertinggal)
        for row in jenis:
            if row["id"] != jt:
                row.update({"tersedia": False, "alasan": _pesan_kas_tertinggal(tertinggal)})
            elif (JENIS[jt].get("akun") or ("",))[0] == "daftar":
                kode = tertinggal.get("contra_account_code") or ""
                row["akun"] = [{"code": kode, "name": await _akun_nama(kode, ent)}]
    from services import dual_control
    dua = await dual_control.butuh_orang_kedua(AKSI, ent, _r(ln.get("amount")))
    for row in jenis:
        kena = bool(JENIS[row["id"]].get("dua_orang"))
        row["dua_orang"] = kena and dua
        row["lampiran_wajib"] = kena and await wajib_lampiran(ent, dua)
    return {
        "line": {"id": ln["id"], "amount": _r(ln.get("amount")), "direction": arah, "stmt_date": ln.get("stmt_date"),
                 "description": ln.get("description") or "", "entity_id": ent, "entity_name": await _nama_pt(ent),
                 "bank_account_id": ln.get("bank_account_id"), "bank_account_name": acc.get("name") or "",
                 "status": ln.get("status"),
                 # G6-C putaran perbaikan 1 — dokumen dari baris ini yang belum selesai (lanjutkan tanpa isian ulang)
                 "dari_mutasi": {k: (ln.get("dari_mutasi") or {}).get(k) for k in (
                     "jenis", "doc_id", "doc_number", "status", "menunggu_bayar", "pesan")
                     if (ln.get("dari_mutasi") or {}).get(k) not in (None, "")}},
        "jenis": jenis, "alasan_baris": alasan_baris,
        "batas": {"f8": await batas_f8(ent),
                  "orang_kedua": (await dual_control.nilai_aksi(AKSI, ent))["batas_nominal"]},
        "ajuan": aj if aj.get("status") == MENUNGGU else None,
        "kas_tertinggal": ({"id": tertinggal["id"], "number": tertinggal.get("number", ""),
                            "jenis": _jenis_dari_kas(tertinggal), "account_code": tertinggal.get("contra_account_code"),
                            "gl_status": tertinggal.get("gl_status"), "pesan": _pesan_kas_tertinggal(tertinggal)}
                           if tertinggal else None),
        "lampiran": [_lampiran_publik(a) for a in ln.get("lampiran_catat") or []],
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


class CatatNotFound(ValueError):
    """Lampiran tidak ada (router → 404)."""


EPS = 0.005
PESAN_JENIS = "Jenis pencatatan tidak dikenal. Pilih salah satu jenis di pop-up Catat dari mutasi."
PESAN_STATUS = {"matched": "Baris sudah tertaut. Lepaskan dulu.",
                "holding": "Baris berstatus titipan. Batalkan titipan dulu.",
                "ignored": "Baris diabaikan. Batalkan abaikan dulu."}


def _periksa_status(ln: Dict[str, Any]) -> None:
    st = ln.get("status") or "unmatched"
    if st in PESAN_STATUS:
        raise ValueError(PESAN_STATUS[st])
    if ln.get("match_lock") and str(ln.get("match_lock_at") or "") >= _basi_sebelum():   # tinjauan akhir G3 (M-1)
        raise CatatConflict(PESAN_DICOCOKKAN)


PESAN_DICOCOKKAN = "Mutasi ini sedang dicocokkan proses lain. Tunggu sebentar lalu muat ulang."


def _basi_sebelum() -> str:
    from services import bank_recon_service as brs
    return brs._stale_before()


def bebas_kunci_cocok() -> Dict[str, Any]:
    """Tinjauan akhir G3 (M-1) — prasyarat klaim/CAS: baris tidak sedang dipegang pencocokan lain (`match_lock` kosong
    atau basi, aturan yang sama dengan `bank_recon_service._link`). Dulu klaim "catat" hanya memeriksa `saga_lock`:
    pencocokan yang sudah memasang `match_lock` dan catat yang berjalan bersamaan sama-sama membuat gerak buku (dua kas
    hidup untuk satu mutasi)."""
    from services import bank_recon_service as brs
    return brs.bebas_kunci_cocok()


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
    """PERIKSA jenis langsung tanpa tulisan: status & arah baris, akun (pemetaan PT / daftar akun PT, bukan akun
    kontrol), batas F8 (jenis Biaya), periode tanggal mutasi, dan baris jurnal yang akan terbit. → niat pencatatan.
    Galat: `ValueError` (400), `CatatConflict` (409), `gl.ClosedPeriodError` (409)."""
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
    if jenis == "biaya":   # F8 (O5-2) — biaya besar wajib lewat tagihan biaya (perbaikan G4 I-3: tunjuk jalurnya)
        batas = await batas_f8(ent)
        if batas > EPS and amount > batas + EPS:
            raise CatatConflict(await pesan_f8(ent, batas))
    await gl.seed_default_coa()   # akun bawaan ada (database baru) — jurnal tidak jatuh ke Suspense
    await periksa_periode_dokumen(ent, ln.get("stmt_date") or None, jenis="transaksi bank")   # PK-37 (K-03)
    await gl.preflight_posting(ent, ln.get("stmt_date") or "")                             # P2 (PK-15)
    await _preflight_jurnal(ent, ln, arah, amount, akun["code"])
    return {"jenis": jenis, "kind": info.get("kind", jenis), "label": _label_kas(jenis), "arah": arah,
            "seq": info["seq"], "kategori": info["kategori"], "account_code": akun["code"],
            "account_name": akun.get("name") or "", "amount": amount, "entity_id": ent,
            "note": str(isi.get("note") or "").strip()[:500]}


async def _kas_langsung(ln: Dict[str, Any], niat: Dict[str, Any], pembuat: str,
                       kas_ekstra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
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
            actor=pembuat, description=teks, extra={"reconciled_amount": 0.0, "catat_mutasi_jenis": niat["jenis"],
                                                    **(kas_ekstra or {})})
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
                           syarat: Optional[Dict[str, Any]] = None,
                           akhir: Optional[Dict[str, Any]] = None,
                           kas_ekstra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """KLAIM baris → kas + jurnal → tautan → SELESAI. Gagal di tengah → klaim dicabut (bisa diulang tanpa admin);
    kas yang sudah tercatat dipakai ulang saat diulang (id tetap). `kas_ekstra` = isian tambahan kas baru (mis. jejak
    persetujuan pengajuan, supaya ulang dari Posting Gagal bisa menyelesaikan pengajuannya)."""
    from core_utils import now_iso, safe_doc
    from services import atomic_claim as _saga
    lid = ln["id"]
    lk = await _saga.claim("bank_statement_lines", lid, "catat_mutasi", actor=actor_name,
                           precondition={"status": "unmatched", "ajuan_catat.status": {"$ne": MENUNGGU},
                                         **(syarat or {}), **bebas_kunci_cocok()})
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    try:
        # Perbaikan putaran 2 — diperiksa ULANG di bawah klaim: kas hidup baris ini harus jenis & akun yang sama.
        kt = await kas_tertinggal(lid)
        if kt and (_jenis_dari_kas(kt) != niat["jenis"]
                   or (kt.get("contra_account_code") or "") != niat["account_code"]):
            raise CatatConflict(_pesan_kas_tertinggal(kt))
        cdoc = await _kas_langsung(lk, niat, pembuat or actor_name, kas_ekstra)
        charge = await _tautkan_langsung(lid, cdoc, niat, actor_name, ekstra)
    except Exception:
        await _saga.release("bank_statement_lines", lid, token)
        raise
    selesai = _saga.finish_set({"updated_at": now_iso()})
    for op, isi in (akhir or {}).items():   # mis. pengajuan dicabut + riwayatnya, dalam tulisan akhir yang sama
        selesai.setdefault(op, {}).update(isi)
    await db.bank_statement_lines.update_one({"id": lid}, selesai)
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
    if JENIS[jenis]["golongan"] == "arahan":   # perbaikan G4 (I-3) — tagihan biaya dibayar lewat Bayar pemasok
        raise ValueError(PESAN_ARAHAN)
    await tolak_tanpa_izin(jenis, actor)
    ln = await brs._line(line_id, entity_ids)
    ent = await _ent_baris(ln, entity_ids, active_entity)
    if JENIS[jenis]["golongan"] == "langsung":
        return await catat_langsung(ln, jenis, isi or {}, actor, ent)
    _periksa_status(ln)
    ln = await _tolak_bila_dokumen_lain(ln, jenis)
    _tolak_bila_ada_ajuan(ln)
    await tolak_bila_kas_tertinggal(ln, jenis, isi or {}, ent)
    if not _arah_cocok(jenis, brs._norm_dir(ln.get("direction"))):
        raise ValueError(f"{JENIS[jenis]['label']} hanya untuk dana KELUAR — baris ini dana masuk.")
    if jenis == "pindah_dana":
        return await _catat_pindah_dana(ln, isi or {}, actor, ent)
    if jenis == "setor_pajak":
        return await _catat_setor_pajak(ln, isi or {}, actor, ent)
    if jenis == "setor_gaji":
        return await _catat_setor_gaji(ln, isi or {}, actor, ent)
    if jenis == "tagihan_biaya_baru":
        return await _catat_tagihan_biaya(ln, isi or {}, actor, ent)
    raise ValueError(PESAN_JENIS)


def _nama(actor: Dict[str, Any]) -> str:
    return (actor or {}).get("name") or (actor or {}).get("email") or ""


def _tolak_bila_ada_ajuan(ln: Dict[str, Any], jenis: str = "",
                          isi: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Pengajuan yang menunggu menahan pencatatan lain di baris itu (409). Kiriman ulang yang SAMA (jenis, akun) →
    pengajuan itu dikembalikan (jawaban sama, tanpa pengajuan kedua)."""
    aj = ln.get("ajuan_catat") or {}
    if aj.get("status") != MENUNGGU:
        return None
    kode = str((isi or {}).get("account_code") or "").strip()
    if jenis and aj.get("jenis") == jenis and (aj.get("akun_dipilih") or "") == kode:
        return aj
    raise CatatConflict(PESAN_ADA_AJUAN)


async def catat_langsung(ln: Dict[str, Any], jenis: str, isi: Dict[str, Any], actor: Dict[str, Any],
                         ent: str) -> Dict[str, Any]:
    """Jenis langsung: PERIKSA → bukti wajib → di atas batas orang kedua → PENGAJUAN tanpa kas; selain itu catat.
    Dipakai juga pintasan lama `bank_recon_service.book_charge`."""
    from core_utils import rupiah, safe_doc
    from services import dual_control
    _periksa_status(ln)
    ln = await _tolak_bila_dokumen_lain(ln, jenis)
    sama = _tolak_bila_ada_ajuan(ln, jenis, isi)
    if sama is not None:
        return {**safe_doc(ln), "hasil": "diajukan", "jenis": jenis, "pesan": _pesan_diajukan(sama)}
    await tolak_bila_kas_tertinggal(ln, jenis, isi, ent)   # perbaikan putaran 1 (I-1)
    niat = await periksa_langsung(ln, jenis, isi, ent)
    kena = bool(JENIS[jenis].get("dua_orang"))
    dua = kena and await dual_control.butuh_orang_kedua(AKSI, ent, niat["amount"])
    if kena and await wajib_lampiran(ent, dua) and not (ln.get("lampiran_catat") or []):
        sebab = (f"nominal {rupiah(niat['amount'])} perlu persetujuan orang kedua" if dua
                 else f"{await _nama_pt(ent)} mewajibkan bukti untuk setiap pencatatan dari mutasi")
        raise ValueError(f"Lampirkan bukti transfer atau nota dulu: {sebab}. Unggah lewat Lampiran di pop-up Catat "
                         "dari mutasi.")
    if dua:
        return await ajukan(ln, niat, str(isi.get("account_code") or "").strip(), actor)
    return await bukukan_langsung(ln, niat, _nama(actor),
                                  ekstra={"lampiran": [a["id"] for a in ln.get("lampiran_catat") or []]})


def _pesan_diajukan(aj: Dict[str, Any]) -> str:
    from core_utils import rupiah
    return (f"{aj.get('label')} {rupiah(aj.get('nominal'))} diajukan: kas dan jurnalnya tercatat sesudah disetujui "
            "orang lain yang berizin.")


# ═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════
#  ORANG KEDUA (keputusan pemilik O5-1, O0-1) — pengajuan di baris mutasi, tanpa kas sampai disetujui
# ═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════
async def ajukan(ln: Dict[str, Any], niat: Dict[str, Any], akun_dipilih: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Simpan niat pencatatan sebagai `ajuan_catat` di baris (CAS: baris belum cocok, tanpa pengajuan, tidak sedang
    diproses). Penilaian "butuh orang kedua" DIBEKUKAN di pengajuan (pola pengajuan kas keluar §7.8.3)."""
    from core_utils import new_id, now_iso, safe_doc
    from services import atomic_claim as _saga
    aj = {"id": new_id("cdma"), "status": MENUNGGU, "jenis": niat["jenis"], "label": niat["label"],
          "account_code": niat["account_code"], "account_name": niat["account_name"], "akun_dipilih": akun_dipilih,
          "nominal": niat["amount"], "note": niat["note"], "dua_orang": True,
          "lampiran": [a["id"] for a in ln.get("lampiran_catat") or []],
          "diajukan_oleh": _nama(actor), "diajukan_oleh_id": (actor or {}).get("id", ""), "diajukan_pada": now_iso()}
    res = await db.bank_statement_lines.update_one(
        {"id": ln["id"], "status": "unmatched", "ajuan_catat.status": {"$ne": MENUNGGU},
         _saga.LOCK: {"$exists": False}, **bebas_kunci_cocok()},   # tinjauan akhir G3 (M-1)
        {"$set": {"ajuan_catat": aj, "updated_at": now_iso()}})
    if not res.modified_count:
        raise CatatConflict("Mutasi ini baru saja diubah proses lain. Muat ulang lalu ulangi.")
    out = safe_doc(await db.bank_statement_lines.find_one({"id": ln["id"]}, {"_id": 0}))
    return {**out, "hasil": "diajukan", "jenis": niat["jenis"], "label": niat["label"], "pesan": _pesan_diajukan(aj)}


async def _ajuan(line_id: str, entity_ids: Optional[List[str]]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    from services import bank_recon_service as brs
    ln = await brs._line(line_id, entity_ids)
    aj = ln.get("ajuan_catat") or {}
    if aj.get("status") != MENUNGGU:
        raise CatatConflict("Tidak ada pengajuan pencatatan yang menunggu di mutasi ini. Muat ulang.")
    return ln, aj


def _dok_kontrol(ln: Dict[str, Any], aj: Dict[str, Any], ent: str) -> Dict[str, Any]:
    from core_utils import rupiah
    return {"id": ln["id"], "number": f"Mutasi {ln.get('stmt_date') or ''} {rupiah(aj.get('nominal'))}",
            "entity_id": ent, "created_by": aj.get("diajukan_oleh"), "created_by_id": aj.get("diajukan_oleh_id")}


def _riwayat(aj: Dict[str, Any], status: str, actor: Dict[str, Any], alasan: str = "") -> Dict[str, Any]:
    from core_utils import now_iso
    return {**aj, "status": status, "diputus_oleh": _nama(actor), "diputus_oleh_id": (actor or {}).get("id", ""),
            "diputus_pada": now_iso(), "alasan": alasan}


async def setujui(line_id: str, actor: Dict[str, Any], entity_ids: Optional[List[str]] = None,
                  active_entity: str = "") -> Dict[str, Any]:
    """Orang kedua menyetujui: pengaju tidak boleh (`dual_control.tolak_bila_pelaku_sama`, penilaian dibekukan) kecuali
    lewat izin putus sendiri / satu-satunya pemegang izin (tercatat). PERIKSA ulang (periode, akun, F8) → kas + jurnal
    atas nama PENGAJU → tautan; pengajuan dicabut dalam tulisan akhir yang sama."""
    from core_utils import now_iso
    from services import dual_control
    ln, aj = await _ajuan(line_id, entity_ids)
    ent = await _ent_baris(ln, entity_ids, active_entity)
    if (ln.get("status") or "unmatched") != "unmatched":   # mis. dicocokkan sebelum pagar putaran 1 ada
        raise CatatConflict(f"{PESAN_STATUS.get(ln.get('status'), 'Baris sudah berubah.')} Tolak atau batalkan "
                            "pengajuan ini.")
    await tolak_bila_kas_tertinggal(ln, aj["jenis"], {"account_code": aj.get("akun_dipilih") or ""}, ent)
    await dual_control.tolak_bila_pelaku_sama("catat_mutasi", _dok_kontrol(ln, aj, ent), actor, ent,
                                              nominal=_r(aj.get("nominal")),
                                              pengaju=[aj.get("diajukan_oleh_id"), aj.get("diajukan_oleh")],
                                              dua_orang=True)
    # PP-14 (PG-1359) — Aturan Persetujuan kas keluar menurut nominal, sama dengan kas keluar manual (izinnya diperiksa rutenya)
    from services import approval_policy_service as _aps
    await _aps.assert_can_decide("cash_out_request", ent, _r(aj.get("nominal")), actor, check_permission=False)
    niat = await periksa_langsung(ln, aj["jenis"], {"account_code": aj.get("akun_dipilih") or "",
                                                    "note": aj.get("note") or ""}, ent)
    if abs(niat["amount"] - _r(aj.get("nominal"))) > EPS:
        raise CatatConflict("Nominal mutasi berbeda dengan pengajuannya. Tolak pengajuan ini lalu ajukan lagi.")
    ekstra = {"diajukan_oleh": aj.get("diajukan_oleh"), "diajukan_oleh_id": aj.get("diajukan_oleh_id"),
              "disetujui_oleh": _nama(actor), "disetujui_oleh_id": (actor or {}).get("id", ""),
              "disetujui_pada": now_iso(), "lampiran": list(aj.get("lampiran") or [])}
    # Tinjauan akhir G3 (U-I3) — jejak persetujuan menempel di kas: bila jurnalnya gagal, ulang dari Posting Gagal
    # (`lanjut_dari_kas`) menyelesaikan pengajuan INI (riwayat "disetujui" atas nama penyetuju) + menautkan baris.
    jejak = {"catat_ajuan_id": aj["id"], "disetujui_oleh": ekstra["disetujui_oleh"],
             "disetujui_oleh_id": ekstra["disetujui_oleh_id"], "disetujui_pada": ekstra["disetujui_pada"]}
    out = await bukukan_langsung(ln, niat, _nama(actor), pembuat=aj.get("diajukan_oleh") or "", ekstra=ekstra,
                                 syarat={"ajuan_catat.id": aj["id"], "ajuan_catat.status": MENUNGGU},
                                 akhir={"$unset": {"ajuan_catat": ""},
                                        "$push": {"ajuan_catat_riwayat": _riwayat(aj, "disetujui", actor)}},
                                 kas_ekstra=jejak)
    out.pop("ajuan_catat", None)
    return out


async def tolak(line_id: str, alasan: str, actor: Dict[str, Any],
                entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Tolak pengajuan (alasan ≥ `payment.alasan_min_huruf` huruf PT baris; pengaju memakai Batal). Baris kembali bisa
    dicatat."""
    from input_rules import count_letters
    from services import dual_control
    from services.nilai_pengaturan import nilai
    ln, aj = await _ajuan(line_id, entity_ids)
    ent = await _ent_baris(ln, entity_ids)
    if dual_control.pelaku_sama({}, actor, [aj.get("diajukan_oleh_id"), aj.get("diajukan_oleh")]):
        raise HTTPException(status_code=403, detail="Pengajuan ini Anda ajukan sendiri, jadi tidak bisa Anda tolak. "
                                                    "Pakai Batalkan pengajuan bila tidak jadi.")
    teks = (alasan or "").strip()
    n = int(await nilai("payment.alasan_min_huruf", ent))
    if count_letters(teks) < n:
        raise ValueError(f"Alasan penolakan wajib diisi (minimal {n} huruf).")
    return await _cabut_ajuan(ln, aj, _riwayat(aj, "ditolak", actor, teks[:500]))


async def batal_ajuan(line_id: str, actor: Dict[str, Any], entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Pengaju membatalkan pengajuannya sendiri (orang lain memakai Tolak)."""
    from services import dual_control
    ln, aj = await _ajuan(line_id, entity_ids)
    if not dual_control.pelaku_sama({}, actor, [aj.get("diajukan_oleh_id"), aj.get("diajukan_oleh")]):
        raise HTTPException(status_code=403, detail="Hanya pengajunya yang bisa membatalkan pengajuan ini. Orang lain "
                                                    "yang berizin memakai Tolak.")
    return await _cabut_ajuan(ln, aj, _riwayat(aj, "dibatalkan", actor))


PESAN_AJUAN_BERKAS = ("Kas {nomor} dari mutasi ini sudah tercatat ({ket}), jadi pengajuan ini tidak bisa {aksi} lagi. "
                      "Ulang jurnalnya dari Posting Gagal atau tekan Setujui lagi (mutasi ikut tercocokkan); bila memang "
                      "tidak jadi, pakai Batalkan pencatatan (jurnal balik) lebih dulu.")


async def _cabut_ajuan(ln: Dict[str, Any], aj: Dict[str, Any], riwayat: Dict[str, Any]) -> Dict[str, Any]:
    """Tolak / Batalkan pengajuan. Tinjauan akhir G3 (U-I3) — KLAIM baris (sama dengan Setujui, jadi keduanya tidak
    berjalan bersamaan) lalu periksa kas di bawah klaim: Setujui yang jurnalnya gagal sudah melahirkan kas (+ jurnal bila
    diulang dari Posting Gagal). Pengajuan seperti itu tidak dicabut — riwayat "ditolak/dibatalkan" akan bertentangan
    dengan beban yang tercatat di buku besar — 409 berarah: selesaikan (ulang jurnal / Setujui lagi) atau Batalkan
    pencatatan (jurnal balik) dulu."""
    from core_utils import now_iso, safe_doc
    from services import atomic_claim as _saga
    try:
        lk = await _saga.claim("bank_statement_lines", ln["id"], "cabut_ajuan", actor=riwayat.get("diputus_oleh") or "",
                               precondition={"ajuan_catat.id": aj["id"], "ajuan_catat.status": MENUNGGU})
    except HTTPException as exc:
        raise CatatConflict("Pengajuan ini baru saja diputus proses lain. Muat ulang.") from exc
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    kas = await kas_tertinggal(ln["id"])
    if kas:
        await _saga.release("bank_statement_lines", ln["id"], token)
        ket = "jurnalnya gagal" if kas.get("gl_status") == "failed" else "belum tertaut ke mutasi ini"
        aksi = "ditolak" if riwayat.get("status") == "ditolak" else "dibatalkan"
        raise CatatConflict(PESAN_AJUAN_BERKAS.format(nomor=kas.get("number", ""), ket=ket, aksi=aksi))
    selesai = _saga.finish_set({"updated_at": now_iso()})
    selesai["$unset"]["ajuan_catat"] = ""
    selesai["$push"] = {"ajuan_catat_riwayat": riwayat}
    res = await db.bank_statement_lines.update_one({"id": ln["id"], f"{_saga.LOCK}.token": token}, selesai)
    if not res.modified_count:
        raise CatatConflict("Pengajuan ini baru saja diputus proses lain. Muat ulang.")
    return safe_doc(await db.bank_statement_lines.find_one({"id": ln["id"]}, {"_id": 0}))


# ═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════
#  BUKTI (lampiran) di baris mutasi — keputusan pemilik O5-5
# ═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════
def _lampiran_publik(a: Dict[str, Any]) -> Dict[str, Any]:
    return {k: a.get(k) for k in ("id", "filename", "content_type", "size", "uploaded_by", "uploaded_at")}


async def tambah_lampiran(line_id: str, filename: str, content_type: str, data: bytes, actor: Dict[str, Any],
                          entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Unggah bukti transfer/nota ke baris yang belum cocok (JPG, PNG, WEBP, GIF, PDF; batas `storage_service`)."""
    from core_utils import new_id, now_iso
    from services import bank_recon_service as brs
    from services import storage_service as storage
    ln = await brs._line(line_id, entity_ids)
    if ln.get("status") != "unmatched":
        raise ValueError(PESAN_STATUS.get(ln.get("status") or "", "Mutasi ini tidak bisa diberi lampiran."))
    ct = storage.validate_upload(filename, content_type, len(data), data[:16])   # ValueError berpesan → 400
    att_id = new_id("att")
    path = f"bank_statement_lines/{line_id}/{att_id}.{storage.ext_of(filename)}"
    await storage.put_object(path, data, ct)
    att = {"id": att_id, "filename": filename or "lampiran", "content_type": ct, "size": len(data), "path": path,
           "uploaded_by": _nama(actor), "uploaded_by_id": (actor or {}).get("id", ""), "uploaded_at": now_iso()}
    res = await db.bank_statement_lines.update_one({"id": line_id, "status": "unmatched"},
                                                   {"$push": {"lampiran_catat": att},
                                                    "$set": {"updated_at": now_iso()}})
    if not res.modified_count:
        try:
            await storage.delete_object(path)
        except Exception:  # noqa: BLE001
            pass
        raise CatatConflict("Mutasi ini baru saja dicocokkan proses lain. Muat ulang.")
    return _lampiran_publik(att)


async def ambil_lampiran(line_id: str, att_id: str, entity_ids: Optional[List[str]] = None):
    """→ (lampiran, isi berkas). Tidak ada → `CatatNotFound` (404)."""
    from services import bank_recon_service as brs
    from services import storage_service as storage
    ln = await brs._line(line_id, entity_ids)
    att = next((a for a in ln.get("lampiran_catat") or [] if a.get("id") == att_id), None)
    if not att:
        raise CatatNotFound("Lampiran tidak ditemukan.")
    try:
        data, _ = await storage.get_object(att["path"])
    except (FileNotFoundError, ValueError) as exc:
        raise CatatNotFound("Berkas lampiran tidak ditemukan di penyimpanan.") from exc
    return att, data


async def hapus_lampiran(line_id: str, att_id: str, actor: Dict[str, Any],
                         entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Hapus bukti selama baris belum dicatat dan tidak ada pengajuan yang menunggu (bukti pengajuan tetap utuh)."""
    from core_utils import now_iso, safe_doc
    from services import bank_recon_service as brs
    ln = await brs._line(line_id, entity_ids)
    if not any(a.get("id") == att_id for a in ln.get("lampiran_catat") or []):
        raise CatatNotFound("Lampiran tidak ditemukan.")
    if ln.get("status") != "unmatched" or (ln.get("ajuan_catat") or {}).get("status") == MENUNGGU:
        raise CatatConflict("Lampiran hanya bisa dihapus sebelum mutasi dicatat atau diajukan.")
    res = await db.bank_statement_lines.update_one(
        {"id": line_id, "status": "unmatched", "ajuan_catat.status": {"$ne": MENUNGGU}},
        {"$pull": {"lampiran_catat": {"id": att_id}}, "$set": {"updated_at": now_iso()}})
    if not res.modified_count:
        raise CatatConflict("Mutasi ini baru saja diubah proses lain. Muat ulang.")
    return safe_doc(await db.bank_statement_lines.find_one({"id": line_id}, {"_id": 0}))


# ── Ulang dari Posting Gagal ─────────────────────────────────────────────────────────────────────────────────────────
#: `ref_type` kas dokumen → jenis dokumen di penanda baris (`dari_mutasi.doc_type`).
KAS_DOKUMEN = {"fund_transfer": "fund_transfer", "tax_remittance": "tax_remittance",
               "statutory_remittance": "statutory_remittance",
               "vendor_bill": "vendor_bill"}   # G6-C (RB-2) — kas bayar tagihan biaya dari mutasi


def _jenis_dari_kas(kas: Dict[str, Any]) -> str:
    if kas.get("catat_mutasi_jenis") in JENIS:
        return kas["catat_mutasi_jenis"]
    lama = {("out", "biaya administrasi bank"): "biaya_bank", ("in", "pendapatan bunga bank"): "bunga"}
    return lama.get((kas.get("direction"), kas.get("category")), "")


async def kas_tertinggal(line_id: str) -> Optional[Dict[str, Any]]:
    """Perbaikan putaran 1 (I-1) — kas catat-langsung baris ini yang masih hidup (`ref_type="bank_statement_line"`,
    tidak void), mis. jurnalnya gagal sehingga baris belum tertaut. Id kas tetap per (baris, arah, jenis), jadi tanpa
    pemeriksaan ini mengulang dengan jenis lain melahirkan kas KEDUA untuk satu mutasi."""
    return await db.cash_transactions.find_one(
        {"ref_type": "bank_statement_line", "ref_id": line_id or "__none__", "status": {"$ne": "void"}},
        {"_id": 0}, sort=[("created_at", 1)])


def _pesan_kas_tertinggal(kas: Dict[str, Any]) -> str:
    jt = _jenis_dari_kas(kas)
    label = _label_kas(jt) if jt else (kas.get("category") or "kas lain")
    ket = "jurnalnya gagal" if kas.get("gl_status") == "failed" else "belum tertaut ke mutasi ini"
    return (f"Kas {kas.get('number', '')} dari mutasi ini sudah tercatat sebagai {label} akun "
            f"{kas.get('contra_account_code') or '—'} ({ket}). Ulang dengan jenis dan akun yang sama, ulang dari "
            "Posting Gagal, atau Batalkan pencatatan sebelumnya dulu.")


async def tolak_bila_kas_tertinggal(ln: Dict[str, Any], jenis: str, isi: Dict[str, Any], ent: str = "") -> None:
    """Kas hidup untuk baris ini mengikat jenis & akunnya: jenis lain, akun pilihan lain, atau (jenis "peta") akun
    pemetaan PT yang sudah berubah sejak kas dicatat → 409 (satu mutasi, satu gerak kas). Jenis & akun yang sama →
    diteruskan (`create_cash` memakai kas yang sama)."""
    kas = await kas_tertinggal(ln["id"])
    if not kas:
        return
    jt = _jenis_dari_kas(kas)
    sama = bool(jt) and jt == jenis
    sumber = JENIS[jenis].get("akun") or ("",)
    if sama and sumber[0] == "daftar":
        sama = str(isi.get("account_code") or "").strip() == (kas.get("contra_account_code") or "")
    elif sama and sumber[0] == "peta":   # perbaikan putaran 2 — pemetaan berubah di antara jurnal gagal dan ulang
        sama = (await _akun_peta(sumber[1], ent or kas.get("entity_id") or ""))["code"] == \
            (kas.get("contra_account_code") or "")
    if not sama:
        raise CatatConflict(_pesan_kas_tertinggal(kas))


async def _tolak_bila_kas_tercocok_lain(ln: Dict[str, Any], kas: Dict[str, Any]) -> None:
    """Tinjauan akhir G3 (U-I1) — kas tertinggal baris ini yang sudah DICOCOKKAN ke mutasi lain (data dari sebelum
    `bank_recon_service.milik_baris_lain` menyaring calon pasangan) tidak di-void: mutasi lain itu akan tampil "cocok"
    padahal buku kas tidak punya geraknya. Lepas dulu tautan mutasi itu (409, tanpa tulisan)."""
    from core_utils import rupiah
    lain = [i for i in (kas.get("matched_line_ids") or []) if i and i != ln.get("id")]
    if _r(kas.get("reconciled_amount")) <= EPS and not lain:
        return
    rows = await db.bank_statement_lines.find({"id": {"$in": lain}}, {"_id": 0, "stmt_date": 1, "amount": 1,
                                                                     "description": 1}).to_list(10)
    ket = "; ".join(f"{r.get('stmt_date') or ''} {rupiah(r.get('amount'))} {(r.get('description') or '')[:40]}".strip()
                    for r in rows) or "mutasi lain"
    raise CatatConflict(f"Kas {kas.get('number', '')} dari mutasi ini sudah dicocokkan ke mutasi lain ({ket}). Lepas "
                        "dulu tautan mutasi itu di Rekonsiliasi, lalu batalkan pencatatan ini.")


async def _batal_kas_tertinggal(ln: Dict[str, Any], kas: Dict[str, Any], alasan: str, actor: Dict[str, Any],
                                ent: str) -> Dict[str, Any]:
    """Batalkan kas catat-langsung yang tertinggal (baris belum tertaut): PERIKSA periode pembalik → KLAIM baris →
    jurnal asal dipastikan ada (pola batal kas manual: kas berjurnal gagal diterbitkan dulu) → jurnal balik lewat pintu
    tahan-gagal → kas void → selesai. Jurnal asal belum bisa terbit → 409, tidak ada yang berubah."""
    from core_utils import now_iso, safe_doc
    from services import atomic_claim as _saga
    from services import cash_ledger
    from services import gl_service as gl
    from services import kas_void_klaim as kvk
    from services.posting_registry import tanggal_pembalik
    await _tolak_bila_kas_tercocok_lain(ln, kas)   # tinjauan akhir G3 (U-I1)
    tgl = tanggal_pembalik(kas.get("txn_date"))
    await gl.preflight_posting(ent, tgl or now_iso())
    nama = _nama(actor)
    # Tinjauan akhir G3 (U-I3) — juga selagi pengajuan menunggu: kas dari Setujui yang jurnalnya gagal dibatalkan di
    # sini (jurnal balik); pengajuannya tetap menunggu dan sesudah itu bisa ditolak/dibatalkan atau disetujui lagi.
    token = await _klaim(ln, nama, izinkan_ajuan=True)
    try:
        cid = kas["id"]
        try:
            await cash_ledger.ensure_posted(cid)
        except cash_ledger.CashPostingError as exc:
            raise CatatConflict(f"Kas {kas.get('number', '')} belum bisa dibatalkan: jurnal asalnya belum bisa "
                                f"diterbitkan ({exc.error}). Perbaiki sebabnya dulu.") from exc
        try:   # P1-F — satu pintu batal kas, bersyarat belum tercocok
            batal = await kvk.batal_kas(cid, alasan=alasan[:500], pelaku={"name": nama}, tgl=tgl, dokumen="bank_statement_lines",
                                        pemilik=ln["id"], cermin=True)
        except kvk.KasTidakDibatalkan as exc:
            raise CatatConflict(str(exc)) from exc
        if not batal and await db.cash_transactions.find_one({"id": cid, "status": {"$ne": "void"}}, {"_id": 1}):
            raise CatatConflict(f"Kas {kas.get('number', '')} sedang dibatalkan proses lain. Muat ulang lalu coba lagi.")
    except Exception:
        await _saga.release("bank_statement_lines", ln["id"], token)
        raise
    await db.bank_statement_lines.update_one({"id": ln["id"]}, _saga.finish_set({
        "charge": {}, "updated_at": now_iso()}))
    return safe_doc(await db.bank_statement_lines.find_one({"id": ln["id"]}, {"_id": 0}))


async def lanjut_dari_kas(kas: Dict[str, Any]) -> None:
    """Kait panel Posting Gagal (`posting_registry._retry_cash`) SESUDAH jurnal kas diulang: kas catat-dari-mutasi
    (`ref_type="bank_statement_line"`) yang jurnalnya kini terbit menautkan barisnya bila baris masih belum cocok dan
    tidak sedang diproses. Efek samping: galat dicatat di log, tidak menggagalkan ulang jurnal."""
    from services import atomic_claim as _saga
    if (kas or {}).get("ref_type") in KAS_DOKUMEN and kas.get("ref_id"):
        await tautkan_dokumen(KAS_DOKUMEN[kas["ref_type"]], kas["ref_id"])
        return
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
        lanjut: Dict[str, Any] = {}
        aj = ln.get("ajuan_catat") or {}
        if aj.get("status") == MENUNGGU:
            # Tinjauan akhir G3 (U-I3) — kas lahir dari Setujui pengajuan INI (jejak di kas; jenis & nominal sama):
            # pengajuan diselesaikan sebagai "disetujui" atas nama penyetujunya dalam tulisan akhir yang sama. Dulu
            # klaim selalu kalah oleh pengajuan menunggu → kas & jurnal hidup, baris tak tertaut, pengajuan bisa
            # dibatalkan. Pengajuan lain (tanpa jejak) tetap menunggu keputusan orang kedua.
            if fresh.get("catat_ajuan_id") != aj.get("id") or aj.get("jenis") != jenis \
                    or abs(_r(aj.get("nominal")) - _r(fresh.get("amount"))) > EPS:
                return
            penyetuju = {"name": fresh.get("disetujui_oleh") or "", "id": fresh.get("disetujui_oleh_id") or ""}
            riwayat = {**_riwayat(aj, "disetujui", penyetuju), "diputus_pada": fresh.get("disetujui_pada") or "",
                       "diselesaikan": "ulang Posting Gagal"}
            lanjut = {"syarat": {"ajuan_catat.id": aj["id"], "ajuan_catat.status": MENUNGGU},
                      "akhir": {"$unset": {"ajuan_catat": ""}, "$push": {"ajuan_catat_riwayat": riwayat}},
                      "ekstra": {"diajukan_oleh": aj.get("diajukan_oleh"), "diajukan_oleh_id": aj.get("diajukan_oleh_id"),
                                 "disetujui_oleh": penyetuju["name"], "disetujui_oleh_id": penyetuju["id"],
                                 "disetujui_pada": fresh.get("disetujui_pada") or "",
                                 "lampiran": list(aj.get("lampiran") or [])}}
        await bukukan_langsung(ln, niat, "Sistem (ulang Posting Gagal)", pembuat=fresh.get("created_by") or "",
                               **lanjut)
    except Exception as exc:  # noqa: BLE001 — jurnal sudah terbit; tautan bisa diulang dari baris
        logger.warning("[G3-E1] tautan baris mutasi sesudah ulang kas %s gagal: %s", kas.get("id"), exc)


async def _akun_nama(kode: str, ent: str) -> str:
    from services import gl_service as gl
    if not kode:
        return ""
    return ((await gl.effective_accounts([kode], ent or None)).get(kode) or {}).get("name") or ""


# ═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════
#  JENIS DOKUMEN — Pindah Dana (KB1), Setor pajak (G1-B), setoran PPh 21 / BPJS (PK-22)
# ═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════
#: Status `dari_mutasi` di baris: dokumen sedang dibuat/diposting (jurnal gagal → ulang), menunggu orang kedua di
#: dokumennya, atau tertaut ke kas dokumen.
DM_PROSES, DM_MENUNGGU, DM_TERTAUT = "proses", "menunggu_persetujuan", "tertaut"
DOC_LABEL = {"fund_transfer": "Pindah Dana", "tax_remittance": "Setor pajak", "statutory_remittance": "Setoran gaji"}
#: Izin membatalkan pencatatan per jenis (semua wajib) = izin batal dokumennya + `cash.create` (melepas tautan).
IZIN_BATAL: Dict[str, Tuple[Tuple[str, str], ...]] = {
    "pindah_dana": (("cash", "create"), ("cash", "delete")),
    "setor_pajak": (("cash", "create"), ("tax_remittance", "void")),
    "setor_gaji": (("cash", "create"), ("payroll", "void")),
    "tagihan_biaya_baru": (("expense_bill", "update"), ("expense_bill", "pay")),   # G6-C (RB-2)
}


def _generasi(ln: Dict[str, Any]) -> int:
    return int(ln.get("catat_generasi") or 0)


def kunci_dokumen(ln: Dict[str, Any], jenis: str) -> str:
    """Kunci idempotensi dokumen dari baris: id baris + jenis + generasi (naik tiap pencatatan dokumen dibatalkan,
    supaya catat lagi sesudah batal membuat dokumen baru, bukan memakai dokumen yang sudah batal)."""
    return f"bank_line:{ln['id']}:{jenis}:{_generasi(ln)}"


async def _generasi_bebas(ln: Dict[str, Any], coll: str, id_of, mati: Tuple[str, ...]) -> Tuple[
        Dict[str, Any], str, Optional[Dict[str, Any]]]:
    """Dokumen ber-id tetap dari baris (generasi sekarang) yang sudah dibatalkan di menunya sendiri (tanpa "Batalkan
    pencatatan") → generasi berikutnya dipakai sampai id-nya bebas atau menunjuk dokumen hidup. → (baris dengan
    `catat_generasi` terpakai, id, dokumen). TANPA tulisan (tinjauan putaran 1, Minor 12): generasi baru disimpan di
    bawah klaim baris (`_simpan_generasi`)."""
    for _ in range(20):
        did = id_of(ln)
        doc = await db[coll].find_one({"id": did}, {"_id": 0})
        if not doc or doc.get("status") not in mati:
            return ln, did, doc
        ln = {**ln, "catat_generasi": _generasi(ln) + 1}
    raise CatatConflict("Dokumen dari mutasi ini sudah terlalu sering dibatalkan. Minta Admin memeriksanya.")


async def _simpan_generasi(ln: Dict[str, Any]) -> None:
    """Generasi yang dipilih `_generasi_bebas` disimpan di baris (di bawah klaim; hanya naik, `$max`)."""
    from core_utils import now_iso
    if _generasi(ln):
        await db.bank_statement_lines.update_one({"id": ln["id"]}, {"$max": {"catat_generasi": _generasi(ln)},
                                                                     "$set": {"updated_at": now_iso()}})


async def _tolak_bila_dokumen_lain(ln: Dict[str, Any], jenis: str) -> Dict[str, Any]:
    """Baris yang sedang dicatat sebagai dokumen lain (diproses / menunggu persetujuan) menahan jenis lain (409).
    Dokumen yang ternyata sudah dibatalkan di menunya → penanda baris dikosongkan dulu (tidak menahan). → baris."""
    dm = ln.get("dari_mutasi") or {}
    if dm.get("status") in (DM_PROSES, DM_MENUNGGU) and dm.get("doc_id") and \
            not await _dokumen_hidup(dm.get("jenis") or "", dm["doc_id"]):
        await lepas_tanda_dokumen(dm.get("doc_type") or "", dm["doc_id"])
        return await db.bank_statement_lines.find_one({"id": ln["id"]}, {"_id": 0}) or ln
    if dm.get("status") in (DM_PROSES, DM_MENUNGGU) and dm.get("jenis") != jenis:
        ket = "menunggu persetujuan" if dm["status"] == DM_MENUNGGU else "sedang diproses"
        raise CatatConflict(f"Mutasi ini sedang dicatat sebagai {dm.get('label') or ''} {dm.get('doc_number') or ''} "
                            f"({ket}). Selesaikan atau batalkan dokumen itu dulu.")
    return ln


async def lepas_tanda_dokumen(doc_type: str, doc_id: str) -> None:
    """Dokumen dari mutasi dibatalkan sebelum menaut barisnya (mis. Pindah Dana yang menunggu persetujuan dibatalkan
    di Kas & Bank › Pindah Dana): penanda `dari_mutasi` baris yang belum cocok dikosongkan dan generasinya naik, supaya
    baris bisa dicatat lagi. Efek samping: galat hanya dicatat."""
    from core_utils import now_iso
    try:
        await db.bank_statement_lines.update_many(
            {"dari_mutasi.doc_type": doc_type, "dari_mutasi.doc_id": doc_id, "status": {"$ne": "matched"}},
            {"$set": {"dari_mutasi": {}, "updated_at": now_iso()}, "$inc": {"catat_generasi": 1}})
    except Exception as exc:  # noqa: BLE001
        logger.warning("[G3-E1] penanda %s %s di baris mutasi gagal dikosongkan: %s", doc_type, doc_id, exc)


async def _klaim(ln: Dict[str, Any], actor_name: str, syarat: Optional[Dict[str, Any]] = None, *,
                 izinkan_ajuan: bool = False) -> str:
    from services import atomic_claim as _saga
    pra: Dict[str, Any] = {"status": "unmatched"}
    if not izinkan_ajuan:
        pra["ajuan_catat.status"] = {"$ne": MENUNGGU}
    lk = await _saga.claim("bank_statement_lines", ln["id"], "catat_mutasi", actor=actor_name,
                           precondition={**pra, **(syarat or {}), **bebas_kunci_cocok()})
    return (lk.get(_saga.LOCK) or {}).get("token", "")


async def _tandai_dokumen(lid: str, info: Dict[str, Any], status: str, actor_name: str) -> None:
    from core_utils import now_iso
    await db.bank_statement_lines.update_one({"id": lid}, {"$set": {
        "dari_mutasi": {**info, "status": status, "at": now_iso(), "by": actor_name}, "updated_at": now_iso()}})


async def _tautkan_dokumen(lid: str, kas: Dict[str, Any], info: Dict[str, Any], actor_name: str) -> Dict[str, Any]:
    """Baris → kas dokumen (1:1, `match_type="dokumen"`). Kas wajib terposting, searah, dan sebesar nominal baris."""
    from core_utils import now_iso
    from services import bank_recon_service as brs
    ln = await brs._line(lid, None)
    if not kas or kas.get("status") == "void":
        raise CatatConflict(f"Kas {info.get('label')} {info.get('doc_number')} tidak ditemukan atau sudah dibatalkan.")
    if kas.get("gl_status") != "posted":
        await _tandai_dokumen(lid, {**info, "cash_txn_id": kas["id"], "cash_number": kas.get("number", "")},
                              DM_PROSES, actor_name)
        raise CatatConflict(f"Kas {kas.get('number', '')} untuk {info.get('label')} {info.get('doc_number')} sudah "
                            f"tercatat, tetapi jurnalnya gagal: {kas.get('gl_error') or 'belum terbit'}. Perbaiki "
                            "sebabnya lalu catat lagi dari baris ini (atau ulang dari Posting Gagal).")
    if abs(_r(kas.get("amount")) - _r(ln.get("amount"))) > EPS or brs._norm_dir(kas.get("direction")) != \
            brs._norm_dir(ln.get("direction")):
        raise CatatConflict(f"Kas {kas.get('number', '')} tidak sama nominal/arahnya dengan mutasi ini.")
    dm = {**info, "cash_txn_id": kas["id"], "cash_number": kas.get("number", ""), "status": DM_TERTAUT,
          "at": now_iso(), "by": actor_name}
    await db.bank_statement_lines.update_one({"id": lid}, {"$set": {"dari_mutasi": dm, "suggestions": [],
                                                                     "updated_at": now_iso()}})
    try:
        await brs._link(ln, [{"txn_id": kas["id"], "amount": _r(ln.get("amount"))}], actor_name, "dokumen", "1:1")
    except Exception:
        await db.bank_statement_lines.update_one({"id": lid, "status": {"$ne": "matched"}},
                                                 {"$set": {"dari_mutasi": {**dm, "status": DM_PROSES}}})
        raise
    return dm


async def _hasil_dokumen(lid: str, info: Dict[str, Any], hasil: str, pesan: str) -> Dict[str, Any]:
    from core_utils import safe_doc
    out = safe_doc(await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0}))
    return {**out, "hasil": hasil, "jenis": info["jenis"], "label": info["label"], "doc_type": info["doc_type"],
            "doc_id": info["doc_id"], "doc_number": info.get("doc_number", ""),
            "cash_number": (out.get("dari_mutasi") or {}).get("cash_number", ""), "pesan": pesan}


async def _periksa_periode(ent: str, ln: Dict[str, Any]) -> None:
    from services import gl_service as gl
    from services.book_date import periksa_periode_dokumen
    await gl.seed_default_coa()
    await periksa_periode_dokumen(ent, ln.get("stmt_date") or None, jenis="transaksi bank")
    await gl.preflight_posting(ent, ln.get("stmt_date") or "")


# ── Pindah Dana ──────────────────────────────────────────────────────────────────────────────────────────────────────
def id_pindah_dana(ent: str, ln: Dict[str, Any]) -> str:
    import hashlib
    return "pdn_" + hashlib.sha1(f"{ent}|{kunci_dokumen(ln, 'pindah_dana')}".encode("utf-8")).hexdigest()[:20]


def _info_pdn(ln: Dict[str, Any], doc: Dict[str, Any]) -> Dict[str, Any]:
    return {"jenis": "pindah_dana", "label": "Pindah Dana", "doc_type": "fund_transfer", "doc_id": doc["id"],
            "doc_number": doc.get("number", ""), "generasi": _generasi(ln),
            "rekening_lawan_id": (doc["rekening_tujuan_id"] if doc.get("rekening_asal_id") == ln.get("bank_account_id")
                                  else doc.get("rekening_asal_id"))}


async def _pasangan_pdn(ln: Dict[str, Any], doc: Dict[str, Any], kas_lain: Dict[str, Any],
                        lawan_id: str) -> List[Dict[str, Any]]:
    """Mutasi pasangan di rekening lawan: belum cocok, arah berlawanan, nominal sama, tanggal dalam jendela
    `bank.date_window_days`, tanpa pengajuan/pencatatan lain dan tidak sedang diproses."""
    from datetime import date, timedelta
    from services import atomic_claim as _saga
    from services import bank_recon_service as brs
    cfg = await brs.load_cfg(doc.get("entity_id") or "")
    w = int(cfg.get("window_days") or 0)
    try:
        d0 = date.fromisoformat(str(ln.get("stmt_date") or "")[:10])
        rentang = {"$gte": (d0 - timedelta(days=w)).isoformat(), "$lte": (d0 + timedelta(days=w)).isoformat() + "~"}
    except ValueError:
        rentang = {"$exists": True}
    arah = "in" if brs._norm_dir(ln.get("direction")) == "out" else "out"
    rows = await db.bank_statement_lines.find(
        {"bank_account_id": lawan_id, "entity_id": doc.get("entity_id"), "status": "unmatched", "direction": arah,
         "amount": _r(kas_lain.get("amount")), "stmt_date": rentang, "id": {"$ne": ln["id"]},
         "ajuan_catat.status": {"$ne": MENUNGGU}, "dari_mutasi.status": {"$exists": False},
         _saga.LOCK: {"$exists": False}}, {"_id": 0}).to_list(5)
    return rows


async def _tautkan_pindah_dana(ln: Dict[str, Any], doc: Dict[str, Any], actor_name: str) -> Tuple[str, str]:
    """Baris → kas kirim (baris keluar) / terima (baris masuk); lalu mutasi pasangan satu-satunya di rekening lawan →
    kas sisi lainnya. → (status tautan, kalimat pasangan)."""
    from services import bank_recon_service as brs
    keluar = brs._norm_dir(ln.get("direction")) == "out"
    kas_ids = doc.get("kas_ids") or {}
    kas = await db.cash_transactions.find_one({"id": kas_ids.get("kirim" if keluar else "terima") or "__none__"},
                                              {"_id": 0})
    info = _info_pdn(ln, doc)
    await _tautkan_dokumen(ln["id"], kas, info, actor_name)
    lain = await db.cash_transactions.find_one({"id": kas_ids.get("terima" if keluar else "kirim") or "__none__"},
                                               {"_id": 0})
    lawan = info["rekening_lawan_id"]
    nama_lawan = (await db.bank_accounts.find_one({"id": lawan}, {"_id": 0, "name": 1}) or {}).get("name") or lawan
    if not lain or lain.get("status") == "void" or lain.get("gl_status") != "posted":
        return DM_TERTAUT, f"Sisi rekening {nama_lawan} belum punya kas terposting; cocokkan mutasinya nanti."
    if float(lain.get("reconciled_amount") or 0) > EPS:
        return DM_TERTAUT, f"Sisi rekening {nama_lawan} sudah dicocokkan."
    calon = await _pasangan_pdn(ln, doc, lain, lawan)
    if len(calon) != 1:
        ket = "belum ditemukan" if not calon else f"ada {len(calon)} yang mirip"
        return DM_TERTAUT, (f"Mutasi pasangan di rekening {nama_lawan} {ket}; cocokkan sisi itu dari rekeningnya "
                            "nanti.")
    try:
        await _tautkan_dokumen(calon[0]["id"], lain, {**info, "pasangan_dari": ln["id"],
                                                       "rekening_lawan_id": ln.get("bank_account_id")}, actor_name)
    except Exception as exc:  # noqa: BLE001 — sisi utama sudah tertaut; pasangan bisa dicocokkan manual
        logger.warning("[G3-E1] pasangan Pindah Dana %s gagal ditautkan: %s", doc.get("number"), exc)
        return DM_TERTAUT, f"Mutasi pasangan di rekening {nama_lawan} belum bisa ditautkan; cocokkan manual."
    return DM_TERTAUT, f"Mutasi pasangan di rekening {nama_lawan} ikut tertaut."


async def pdn_terbuka(ln: Dict[str, Any], ent: str, lawan: str = "") -> List[Dict[str, Any]]:
    """Perbaikan putaran 1 (I-3) — Pindah Dana HIDUP PT ini yang sisinya di rekening baris ini belum tercocokkan: baris
    keluar → dokumen ber-rekening asal = rekening baris (kas kirim); baris masuk → rekening tujuan (kas terima). Nominal
    sama, tanggal sisi itu dalam jendela `bank.date_window_days`, bukan dokumen dari baris ini sendiri, dan (bila
    `lawan` disebut) rekening sisi lainnya = `lawan`. Dokumen menunggu persetujuan ikut (tanpa kas: menahan dokumen
    kedua)."""
    from datetime import date, timedelta
    from services import bank_recon_service as brs
    from services import fund_transfer_service as fts
    keluar = brs._norm_dir(ln.get("direction")) == "out"
    sisi, lain, seq = (("rekening_asal_id", "rekening_tujuan_id", "kirim") if keluar
                       else ("rekening_tujuan_id", "rekening_asal_id", "terima"))
    q: Dict[str, Any] = {"entity_id": ent, sisi: ln.get("bank_account_id"), "nominal": _r(ln.get("amount")),
                         "status": {"$in": [fts.MENUNGGU, fts.PERJALANAN, fts.SELESAI]},
                         "dari_mutasi.line_id": {"$ne": ln["id"]}}
    if lawan:
        q[lain] = lawan
    w = int((await brs.load_cfg(ent)).get("window_days") or 0)
    try:
        d0 = date.fromisoformat(str(ln.get("stmt_date") or "")[:10])
    except ValueError:
        d0 = None
    out = []
    async for d in db[fts.COLL].find(q, {"_id": 0}):
        tgl = (d.get("tanggal_kirim") if keluar else (d.get("tanggal_diterima") or d.get("tanggal_terima"))) or ""
        try:
            if d0 and abs((date.fromisoformat(str(tgl)[:10]) - d0).days) > w:
                continue
        except ValueError:
            continue
        kid = (d.get("kas_ids") or {}).get(seq) or ""
        if d.get("status") == fts.PERJALANAN and not keluar and not kid:
            # Perbaikan putaran 2 (R-1) — dua langkah, belum diterima: mutasi masuk ini = penerimaannya (Terima).
            d = {**d, "_terima": True}
        elif d.get("status") != fts.MENUNGGU:
            kas = await db.cash_transactions.find_one({"id": kid or "__none__"}, {"_id": 0})
            if not kas or kas.get("status") == "void" or float(kas.get("reconciled_amount") or 0) > EPS:
                continue
            d = {**d, "_kas": kas}
        out.append(d)
    return out


def _ringkas_pdn(ln: Dict[str, Any], d: Dict[str, Any]) -> Dict[str, Any]:
    keluar = d.get("rekening_asal_id") == ln.get("bank_account_id")
    return {"id": d["id"], "number": d.get("number", ""), "status": d.get("status"),
            "rekening_lawan_id": d.get("rekening_tujuan_id") if keluar else d.get("rekening_asal_id"),
            "rekening_lawan": d.get("rekening_tujuan_nama") if keluar else d.get("rekening_asal_nama"),
            "tanggal": d.get("tanggal_kirim"), "nominal": _r(d.get("nominal"))}


def _alasan_pdn_terbuka(terbuka: List[Dict[str, Any]]) -> str:
    """"" bila tepat satu Pindah Dana berkas siap ditaut; selain itu kalimat penahan."""
    from services import fund_transfer_service as fts
    nomor = ", ".join(d.get("number") or d["id"] for d in terbuka)
    if len(terbuka) == 1 and terbuka[0].get("status") != fts.MENUNGGU:
        return ""
    if len(terbuka) == 1:
        return (f"Pindah Dana {nomor} untuk perpindahan ini menunggu persetujuan. Sesudah disetujui, mutasi ini "
                "tertaut otomatis bila cocok, atau catat lagi untuk menautkannya.")
    return (f"Ada {len(terbuka)} Pindah Dana yang cocok dengan mutasi ini ({nomor}). Cocokkan mutasi ini ke kas salah "
            "satunya lewat Cocokkan.")


async def _tautkan_pdn_terbuka(ln: Dict[str, Any], doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Baris → kas sisi rekening ini pada Pindah Dana yang sudah ada (pasangan), di bawah klaim baris."""
    from core_utils import now_iso
    from services import atomic_claim as _saga
    from services import fund_transfer_service as fts
    nama = _nama(actor)
    token = await _klaim(ln, nama)
    try:
        if doc.get("_terima"):   # putaran 2 (R-1) — penerimaan Pindah Dana dua langkah bertanggal mutasi ini
            await fts.terima(doc["id"], ln.get("stmt_date") or "", actor)
            segar = await fts._ambil(doc["id"])
            kas = await db.cash_transactions.find_one({"id": (segar.get("kas_ids") or {}).get("terima") or "__none__"},
                                                      {"_id": 0})
            doc = {**segar, "_kas": kas or {}}
        info = {**_info_pdn(ln, doc), "pasangan_dari": (doc.get("dari_mutasi") or {}).get("line_id") or "-"}
        await _tautkan_dokumen(ln["id"], doc["_kas"], info, nama)
    except Exception:
        await _saga.release("bank_statement_lines", ln["id"], token)
        raise
    await db.bank_statement_lines.update_one({"id": ln["id"]}, _saga.finish_set({"updated_at": now_iso()}))
    terima = " (penerimaannya dicatat bertanggal mutasi ini)" if doc.get("status") == "selesai" and \
        doc.get("tanggal_diterima") == ln.get("stmt_date") and not (doc.get("dari_mutasi") or {}).get("line_id") else ""
    return await _hasil_dokumen(ln["id"], info, "dicatat",
                                f"Mutasi ini ditautkan ke Pindah Dana {doc.get('number')} yang sudah ada{terima} (kas "
                                f"{doc['_kas'].get('number', '')}); tidak ada Pindah Dana kedua.")


async def _catat_pindah_dana(ln: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any],
                             ent: str) -> Dict[str, Any]:
    """PERIKSA (rekening lawan aktif milik PT, periode) → KLAIM baris → Pindah Dana sekali jalan ber-id tetap dari baris
    (`fund_transfer_service.buat(doc_id=…)`; kontrol `pindah_dana` → menunggu persetujuan) → tautan dua sisi."""
    from core_utils import now_iso
    from services import atomic_claim as _saga
    from services import bank_recon_service as brs
    from services import fund_transfer_service as fts
    _periksa_status(ln)
    keluar = brs._norm_dir(ln.get("direction")) == "out"
    lawan = str(isi.get("rekening_lawan_id") or "").strip()
    # Perbaikan putaran 1 (I-3) — Pindah Dana yang sudah ada untuk sisi ini (dokumen dari baris ini sendiri ditangani
    # di bawah lewat id tetapnya): tepat satu berkas → baris menaut ke kasnya; menunggu / lebih dari satu → 409.
    lama_sendiri = await db[fts.COLL].find_one({"dari_mutasi.line_id": ln["id"], "status": {"$ne": fts.BATAL}},
                                               {"_id": 0, "id": 1})
    if not lama_sendiri:
        terbuka = await pdn_terbuka(ln, ent, lawan)
        if terbuka:
            alasan = _alasan_pdn_terbuka(terbuka)
            if alasan:
                raise CatatConflict(alasan)
            return await _tautkan_pdn_terbuka(ln, terbuka[0], actor)
    if not lawan:
        raise ValueError("Pilih rekening lawan pindah dana (rekening lain PT ini).")
    if lawan not in {r["id"] for r in await _rekening_lawan(ln, ent)}:
        raise ValueError("Rekening lawan harus rekening aktif lain milik PT ini.")
    amount = _r(ln.get("amount"))
    if amount <= EPS:
        raise ValueError("Nominal mutasi nol — tidak ada yang bisa dicatat.")
    asal, tujuan = (ln["bank_account_id"], lawan) if keluar else (lawan, ln["bank_account_id"])
    ln, doc_id, lama = await _generasi_bebas(ln, fts.COLL, lambda b: id_pindah_dana(ent, b), (fts.BATAL,))
    if lama and (lama.get("rekening_asal_id"), lama.get("rekening_tujuan_id")) != (asal, tujuan):
        raise CatatConflict(f"Pindah Dana {lama.get('number')} dari mutasi ini sudah dibuat dengan rekening lain. "
                            "Batalkan pencatatannya dulu untuk memilih rekening lain.")
    if not lama:
        await _periksa_periode(ent, ln)
    nama = _nama(actor)
    token = await _klaim(ln, nama)
    try:
        await _simpan_generasi(ln)
        if not lama:
            await fts.buat({"entity_id": ent, "rekening_asal_id": asal, "rekening_tujuan_id": tujuan,
                            "nominal": amount, "biaya": 0, "tanggal_kirim": ln.get("stmt_date") or "",
                            "tanggal_terima": ln.get("stmt_date") or "",
                            "catatan": (str(isi.get("note") or "").strip()
                                        or f"Dari mutasi bank {(ln.get('description') or '')[:80]}")[:500]},
                           actor, doc_id=doc_id, dari_mutasi={"line_id": ln["id"], "jenis": "pindah_dana"})
        doc = await fts._ambil(doc_id)
        info = _info_pdn(ln, doc)
        if doc.get("status") == fts.MENUNGGU:
            await _tandai_dokumen(ln["id"], info, DM_MENUNGGU, nama)
            await _saga.release("bank_statement_lines", ln["id"], token)
            return await _hasil_dokumen(ln["id"], info, "menunggu_persetujuan",
                                        f"Pindah Dana {doc.get('number')} menunggu persetujuan orang kedua di Kas & "
                                        "Bank › Pindah Dana. Mutasi ini tertaut otomatis sesudah disetujui.")
        if doc.get("status") not in (fts.SELESAI, fts.PERJALANAN):
            raise CatatConflict(f"Pindah Dana {doc.get('number')} berstatus {fts.STATUS_LABEL.get(doc.get('status'))}.")
        _, pasangan = await _tautkan_pindah_dana(ln, doc, nama)
    except Exception:
        await _saga.release("bank_statement_lines", ln["id"], token)
        raise
    await db.bank_statement_lines.update_one({"id": ln["id"]}, _saga.finish_set({"updated_at": now_iso()}))
    return await _hasil_dokumen(ln["id"], info, "dicatat",
                                f"Pindah Dana {doc.get('number')} dicatat dan mutasi ini tertaut. {pasangan}")


# ── Setor pajak (G1-B, keputusan O5-3) ───────────────────────────────────────────────────────────────────────────────
def _info_stp(ln: Dict[str, Any], doc: Dict[str, Any]) -> Dict[str, Any]:
    return {"jenis": "setor_pajak", "label": "Setor pajak", "doc_type": "tax_remittance", "doc_id": doc["id"],
            "doc_number": doc.get("number", ""), "generasi": _generasi(ln), "pajak_jenis": doc.get("jenis", ""),
            "masa": doc.get("masa", "")}


async def _catat_setor_pajak(ln: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any],
                             ent: str) -> Dict[str, Any]:
    """PERIKSA tanpa tulisan (jenis aktif, masa, rekening baris, akun hutang terpetakan & boleh — H4/P10, periode, baris
    jurnal) → KLAIM baris → draf ber-id tetap dari baris (`buat_draf(idem_key)`) → posting (kas + jurnal tahan-gagal) →
    tautan. Jurnal gagal → setoran `memposting` (Posting Gagal) dan baris menandai prosesnya; ulang meneruskan."""
    from core_utils import now_iso
    from services import atomic_claim as _saga
    from services import bank_service as bs
    from services import cash_ledger
    from services import tax_remittance_service as trm
    _periksa_status(ln)
    ln, sid, lama = await _generasi_bebas(ln, trm.COLL, lambda b: trm.setoran_id(ent, kunci_dokumen(b, "setor_pajak")),
                                          ("batal",))
    kunci = kunci_dokumen(ln, "setor_pajak")
    pj = str(isi.get("pajak_jenis") or "").strip().lower()
    masa = str(isi.get("masa") or "").strip()
    if lama and (lama.get("jenis"), lama.get("masa")) != (pj, masa):
        raise CatatConflict(f"Setor pajak {lama.get('number')} dari mutasi ini sudah dibuat untuk "
                            f"{lama.get('jenis_nama') or lama.get('jenis')} masa {lama.get('masa')}. Batalkan "
                            "pencatatannya dulu untuk mengganti jenis atau masa.")
    acc = await db.bank_accounts.find_one({"id": ln.get("bank_account_id")}, {"_id": 0}) or {}
    payload = {"jenis": pj, "masa": masa, "nominal": _r(ln.get("amount")), "tanggal_setor": ln.get("stmt_date") or "",
               "account_id": ln.get("bank_account_id") or "", "cash_type": bs.account_cash_type(acc) if acc else "",
               "ntpn": str(isi.get("referensi") or "").strip(),
               "catatan": (str(isi.get("note") or "").strip()
                           or f"Dari mutasi bank {(ln.get('description') or '')[:80]}")}
    if not lama:
        isian = await trm._isian_draf(ent, payload)   # SetorPajakError (ValueError) → 400
        try:
            await trm._periksa_posting({**isian, "entity_id": ent, "id": sid, "number": ""})
            await trm.periksa_orang_kedua({**isian, "entity_id": ent, "created_by_id": actor.get("id"), "created_by": actor.get("name")}, actor)   # PP-14
        except trm.SetorPajakConflict as exc:
            raise CatatConflict(str(exc)) from exc
        await _periksa_periode(ent, ln)
    nama = _nama(actor)
    token = await _klaim(ln, nama)
    try:
        await _simpan_generasi(ln)
        doc = lama or await trm.buat_draf(ent, payload, actor, idem_key=kunci)
        info = _info_stp(ln, doc)
        await _tandai_dokumen(ln["id"], info, DM_PROSES, nama)
        try:
            doc = await trm.posting(sid, actor)
        except cash_ledger.CashPostingError as exc:
            raise CatatConflict(f"Kas {exc.txn.get('number', '')} untuk Setor pajak {info['doc_number']} sudah "
                                f"tercatat, tetapi jurnalnya gagal: {exc.error}. Perbaiki sebabnya lalu catat lagi dari "
                                "baris ini (atau ulang dari Posting Gagal).") from exc
        except trm.SetorPajakConflict as exc:
            raise CatatConflict(str(exc)) from exc
        kas = await db.cash_transactions.find_one({"id": doc.get("cash_txn_id") or "__none__"}, {"_id": 0})
        await _tautkan_dokumen(ln["id"], kas, info, nama)
    except Exception:
        await _saga.release("bank_statement_lines", ln["id"], token)
        raise
    await db.bank_statement_lines.update_one({"id": ln["id"]}, _saga.finish_set({"updated_at": now_iso()}))
    return await _hasil_dokumen(ln["id"], info, "dicatat",
                                f"Setor pajak {info['doc_number']} diposting dan mutasi ini tertaut.")


# ── Setoran PPh 21 / BPJS (PK-22) ────────────────────────────────────────────────────────────────────────────────────
def _info_str(ln: Dict[str, Any], doc: Dict[str, Any]) -> Dict[str, Any]:
    return {"jenis": "setor_gaji", "label": "Setoran gaji", "doc_type": "statutory_remittance", "doc_id": doc["id"],
            "doc_number": doc.get("number", ""), "generasi": _generasi(ln), "gaji_jenis": doc.get("kind", ""),
            "masa": doc.get("period", "")}


async def _catat_setor_gaji(ln: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any],
                            ent: str) -> Dict[str, Any]:
    """PERIKSA tanpa tulisan (jenis, masa, nominal ≤ sisa kewajiban masa, periode, rekening, baris jurnal Dr hutang
    pemetaan `sdm.hutang_*` / Cr bank) → KLAIM baris → setoran ber-id tetap dari baris
    (`hr_remittance_service.create_remittance(idem_key)`, yang sendiri meneruskan kiriman ulang) → tautan."""
    from core_utils import now_iso, rupiah
    from services import atomic_claim as _saga
    from services import bank_service as bs
    from services import cash_ledger
    from services import gl_service as gl
    from services import hr_remittance_service as hrr
    from services import periodic_posting as pp
    _periksa_status(ln)
    ln, rid, lama = await _generasi_bebas(ln, hrr.COLL, lambda b: hrr.remittance_id(ent, kunci_dokumen(b, "setor_gaji")),
                                          ("void",))
    kunci = kunci_dokumen(ln, "setor_gaji")
    kind = hrr._check_kind(str(isi.get("gaji_jenis") or "").strip().lower())   # RemittanceError (ValueError) → 400
    masa = str(isi.get("masa") or "").strip()
    try:
        pp.akhir_periode(masa)
    except ValueError as exc:
        raise ValueError("Masa setoran harus berbentuk TTTT-BB, mis. 2026-10.") from exc
    if lama and (lama.get("kind"), lama.get("period")) != (kind, masa):
        raise CatatConflict(f"Setoran {lama.get('number')} dari mutasi ini sudah dibuat untuk "
                            f"{hrr.KIND_LABEL.get(lama.get('kind'), '')} masa {lama.get('period')}. Batalkan "
                            "pencatatannya dulu untuk mengganti jenis atau masa.")
    amount = _r(ln.get("amount"))
    acc = await db.bank_accounts.find_one({"id": ln.get("bank_account_id")}, {"_id": 0}) or {}
    ct = bs.account_cash_type(acc) if acc else "kas_besar"
    if not lama:
        sisa = (await hrr.outstanding(ent, masa))[kind]["sisa"]
        if amount > sisa + EPS:
            raise ValueError(f"Setoran {rupiah(amount)} melebihi sisa kewajiban {hrr.KIND_LABEL[kind]} "
                             f"{pp.label_periode(masa)} ({rupiah(max(sisa, 0))}).")
        await _periksa_periode(ent, ln)
        kontra = await gl.account_for(hrr.MAP_KEY[kind], ent)
        await hrr.periksa_orang_kedua(ent, masa, amount, actor)   # PP-14 — sebelum barisnya ditahan
        try:
            await gl.preflight_cash({"direction": "out", "amount": amount, "entity_id": ent,
                                     "account_id": ln.get("bank_account_id") or "", "cash_type": ct,
                                     "ref_type": hrr.REF_TYPE, "contra_account_code": kontra,
                                     "txn_date": ln.get("stmt_date") or ""})
        except gl.JournalValidationError as exc:
            raise ValueError(f"Mutasi ini belum bisa dicatat: {exc}") from exc
    nama = _nama(actor)
    token = await _klaim(ln, nama)
    try:
        await _simpan_generasi(ln)
        payload = {"kind": kind, "period": masa, "amount": amount, "paid_date": ln.get("stmt_date") or "",
                   "account_id": ln.get("bank_account_id") or "", "cash_type": ct,
                   "reference": str(isi.get("referensi") or "").strip(),
                   "notes": (str(isi.get("note") or "").strip()
                             or f"Dari mutasi bank {(ln.get('description') or '')[:80]}")}
        info = _info_str(ln, {"id": rid, "number": (lama or {}).get("number", ""), "kind": kind, "period": masa})
        await _tandai_dokumen(ln["id"], info, DM_PROSES, nama)
        try:
            doc = await hrr.create_remittance(ent, payload, actor, idem_key=kunci)
        except cash_ledger.CashPostingError as exc:
            raise CatatConflict(f"Kas {exc.txn.get('number', '')} untuk setoran gaji sudah tercatat, tetapi "
                                f"jurnalnya gagal: {exc.error}. Perbaiki sebabnya lalu catat lagi dari baris ini (atau "
                                "ulang dari Posting Gagal).") from exc
        info = _info_str(ln, doc)
        kas = await db.cash_transactions.find_one({"id": doc.get("cash_txn_id") or "__none__"}, {"_id": 0})
        await _tautkan_dokumen(ln["id"], kas, info, nama)
    except Exception:
        await _saga.release("bank_statement_lines", ln["id"], token)
        raise
    await db.bank_statement_lines.update_one({"id": ln["id"]}, _saga.finish_set({"updated_at": now_iso()}))
    return await _hasil_dokumen(ln["id"], info, "dicatat",
                                f"Setoran {hrr.KIND_LABEL[kind]} {info['doc_number']} dicatat dan mutasi ini tertaut.")


# ── Tagihan biaya dari mutasi (G6-C, RB-2; keputusan O5-2/N6-Q2, F6, M22) ──────────────────────────────────────────────
J_TB = "tagihan_biaya_baru"
#: Status tagihan biaya yang masih "hidup" (menahan baris mutasi); `cancelled` membebaskan baris.
TB_HIDUP = ("draft", "pending_approval", "posted", "partial", "paid")


def _info_tb(ln: Dict[str, Any], bill: Dict[str, Any]) -> Dict[str, Any]:
    return {"jenis": J_TB, "label": "Tagihan biaya", "doc_type": "vendor_bill", "doc_id": bill["id"],
            "doc_number": bill.get("bill_number", ""), "generasi": _generasi(ln)}


async def _periksa_tagihan(ln: Dict[str, Any], isi: Dict[str, Any], ent: str) -> Dict[str, Any]:
    """PERIKSA tanpa tulisan: tagihan biaya aktif di PT, isi tagihan (pemasok non-produk, baris, PPN — aturan yang SAMA
    dengan form Hutang, `expense_bill_service._isi`), tanggal tagihan ≤ tanggal mutasi, total = nominal mutasi (dibayar
    penuh dari mutasi ini), lampiran baris (wajib bila `tagihan_biaya.wajib_lampiran`), periode tanggal tagihan & mutasi,
    baris jurnal tagihan dan baris jurnal kas bayarnya. → {data, isian, lampiran}."""
    from core_utils import rupiah
    from services import bank_service as bs
    from services import expense_bill_service as ebs
    from services import gl_service as gl
    from services.book_date import periksa_periode_dokumen
    data = dict(isi.get("tagihan") or {})
    tgl_mutasi = ln.get("stmt_date") or ""
    data["bill_date"] = str(data.get("bill_date") or "").strip() or tgl_mutasi
    try:
        await ebs.periksa_aktif(ent)
        isian = await ebs._isi(data, ent)
    except HTTPException as exc:
        if exc.status_code == 409:
            raise CatatConflict(str(exc.detail)) from exc
        raise ValueError(str(exc.detail)) from exc
    if tgl_mutasi and isian["bill_date"] > tgl_mutasi:
        raise ValueError(f"Tanggal tagihan {isian['bill_date']} tidak boleh sesudah tanggal mutasi {tgl_mutasi}.")
    amount = _r(ln.get("amount"))
    if ebs._sen(isian["grand_total"]) != ebs._sen(amount):
        raise ValueError(f"Total tagihan {rupiah(isian['grand_total'])} harus sama dengan nominal mutasi "
                         f"{rupiah(amount)} — tagihan ini dibayar penuh dari mutasi ini.")
    ada = {a["id"]: a for a in ln.get("lampiran_catat") or [] if a.get("id")}
    pilih: List[str] = []
    for x in data.get("lampiran_ids") or []:
        if str(x) not in ada:
            raise ValueError("Lampiran yang dipilih tidak ada di mutasi ini. Muat ulang lalu pilih lagi.")
        if str(x) not in pilih:
            pilih.append(str(x))
    if await value_of(ebs.K_LAMPIRAN, {"entity_id": ent}) and not pilih:
        raise CatatConflict("Lampirkan bukti tagihan (faktur, nota, atau foto) dulu — di PT ini tagihan biaya wajib "
                            "berlampiran. Unggah di pop-up ini lalu pilih lampirannya.")
    await _periksa_periode(ent, ln)
    await periksa_periode_dokumen(ent, isian["bill_date"], jenis="tagihan biaya")
    await gl.preflight_posting(ent, isian["bill_date"])
    draf = {**isian, "entity_id": ent, "ap_ledger": "biaya", "bill_type": ebs.BILL_TYPE, "bill_number": "", "id": ""}
    try:
        await gl.preflight_tagihan_biaya(draf)
    except gl.JournalValidationError as exc:
        raise CatatConflict(f"Tagihan belum bisa dibukukan: {exc}. Tidak ada yang berubah.") from exc
    acc = await db.bank_accounts.find_one({"id": ln.get("bank_account_id")}, {"_id": 0}) or {}
    try:
        await gl.preflight_cash({"direction": "out", "amount": amount, "entity_id": ent,
                                 "account_id": ln.get("bank_account_id") or "",
                                 "cash_type": bs.account_cash_type(acc) if acc else "kas_besar", "ref_type": "vendor_bill",
                                 "contra_account_code": gl.akun_hutang_dokumen(draf), "txn_date": tgl_mutasi})
    except gl.JournalValidationError as exc:
        raise ValueError(f"Mutasi ini belum bisa dicatat: {exc}") from exc
    return {"data": data, "isian": isian, "lampiran": [ada[x] for x in pilih]}


async def _salin_lampiran(bill_id: str, atts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Lampiran baris mutasi DISALIN ke penyimpanan tagihan (id sama): menghapus lampiran draf tagihan tidak menghapus
    bukti di baris mutasi, dan sebaliknya."""
    from core_utils import now_iso
    from services import storage_service as storage
    out = []
    for a in atts:
        data, _ = await storage.get_object(a["path"])
        ext = a["path"].rsplit(".", 1)[-1] if "." in a["path"] else storage.ext_of(a.get("filename") or "")
        path = f"vendor_bills/{bill_id}/{a['id']}.{ext}"
        await storage.put_object(path, data, a.get("content_type") or "application/octet-stream")
        out.append({"id": a["id"], "filename": a.get("filename") or "lampiran", "content_type": a.get("content_type"),
                    "size": a.get("size"), "path": path, "uploaded_by": a.get("uploaded_by") or "",
                    "uploaded_by_id": a.get("uploaded_by_id") or "", "uploaded_at": a.get("uploaded_at") or now_iso(),
                    "dari_mutasi": True})
    return out


def _pesan_belum_bisa_bayar(bill: Dict[str, Any]) -> str:
    """G6-C putaran perbaikan 1 — kalimat "belum bisa dibayar dari mutasi ini" menurut keadaan tagihannya."""
    nomor = bill.get("bill_number") or ""
    st = bill.get("status")
    if st in ("paid", "partial") or _r(bill.get("amount_paid")) > EPS:
        return (f"Tagihan biaya {nomor} sudah dibayar dari sumber lain (bukan dari mutasi ini). Batalkan pembayaran itu di "
                "Keuangan › Hutang › Tagihan, lalu catat lagi dari baris ini — atau Batalkan pencatatan.")
    if st == "pending_approval":
        return (f"Tagihan biaya {nomor} masih menunggu persetujuan orang kedua; dibayar dari mutasi ini sesudah "
                "disetujui.")
    if st == "draft":
        return (f"Tagihan biaya {nomor} kembali ke draf (ditolak). Perbaiki lalu ajukan lagi di Keuangan › Hutang › "
                "Tagihan, atau Batalkan pencatatan.")
    if st == "cancelled":
        return f"Tagihan biaya {nomor} sudah dibatalkan. Muat ulang baris ini lalu catat lagi."
    return f"Tagihan biaya {nomor} berstatus {st} — belum bisa dibayar dari mutasi ini."


def pembayaran_dari_baris(bill: Dict[str, Any], ln: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Entri pembayaran tagihan (belum dibatalkan) yang lahir dari niat bayar baris ini (`payment_intent_id` = niat
    berkunci `kunci_dokumen(baris, tagihan_biaya_baru)`)."""
    from services import ap_payment_service as aps
    iid = aps.intent_id_for("vendor_bill", bill["id"], kunci_dokumen(ln, J_TB))
    return next((p for p in bill.get("payments") or [] if p.get("payment_intent_id") == iid and not p.get("voided")),
                None)


async def _bayar_tagihan(ln: Dict[str, Any], bill: Dict[str, Any], pembayar: Dict[str, Any], info: Dict[str, Any],
                         actor_name: str, catatan: str = "") -> Dict[str, Any]:
    """Tagihan terposting → dibayar dari baris (`ap_payment_service.pay_payable`, kunci niat tetap dari baris: satu
    mutasi = satu gerak kas, kirim ulang = niat yang sama) → kas jurnalnya dipastikan → baris tertaut 1:1. Pembayaran
    yang sudah ada (ber-`bank_line_id` baris ini) dipakai ulang."""
    try:
        hasil = await _bayar_tagihan_inti(ln, bill, pembayar, info, actor_name, catatan)
    except Exception as exc:
        await _catat_bayar_gagal(bill["id"], _pesan_http(exc), actor_name)
        raise
    await _catat_bayar_selesai(bill["id"])
    return hasil


async def _catat_bayar_gagal(bill_id: str, pesan: str, actor_name: str) -> None:
    """G6-C putaran perbaikan 1 (T2) — kait bayar dari mutasi gagal SESUDAH tagihan terposting: dicatat di tagihannya
    (linimasa + `dari_mutasi.bayar_status: failed`) → tampil di Posting Gagal (`vendor_bill_bayar_mutasi`), diulang dari
    sana atau dengan Catat dari mutasi di barisnya. Tagihan yang tidak lagi terbuka (lunas/batal) tidak ditandai."""
    from core_utils import now_iso, timeline_entry
    pesan = (pesan or "galat tidak dikenal")[:300]
    await db.vendor_bills.update_one({"id": bill_id, "status": {"$in": ["posted", "partial"]}}, {
        "$set": {"dari_mutasi.bayar_status": "failed", "dari_mutasi.bayar_error": pesan,
                 "dari_mutasi.bayar_failed_at": now_iso()},
        "$push": {"timeline": timeline_entry(
            "payment_from_line_failed", "Bayar dari mutasi gagal", actor_name,
            f"{pesan[:200]} — ulangi dari Keuangan › Posting Gagal, atau Catat dari mutasi di baris mutasinya.")}})


async def _catat_bayar_selesai(bill_id: str) -> None:
    await db.vendor_bills.update_one({"id": bill_id, "dari_mutasi": {"$exists": True}}, {
        "$set": {"dari_mutasi.bayar_status": "done"},
        "$unset": {"dari_mutasi.bayar_error": "", "dari_mutasi.bayar_failed_at": ""}})


PESAN_TUNGGU_PEMBAYAR = ("Tagihan biaya {nomor} sudah disetujui dan menunggu dibayar dari mutasi ini oleh pemegang izin "
                         "bayar tagihan biaya — buka Keuangan › Rekonsiliasi Bank, baris mutasinya, lalu Catat dari "
                         "mutasi.")


async def _pembayar_berizin(bill: Dict[str, Any], pelaku: Optional[Dict[str, Any]] = None
                            ) -> Optional[Dict[str, Any]]:
    """Pembayar kait bayar dari mutasi: pengaju tagihan (aktif), lalu `pelaku` (mis. pengulang Posting Gagal) — yang
    pertama memegang SEMUA izin jenis `tagihan_biaya_baru` (bayar tagihan biaya + catat mutasi). None bila tidak ada."""
    calon: List[Dict[str, Any]] = []
    if bill.get("submitted_by_id"):
        u = await db.users.find_one({"id": bill["submitted_by_id"], "status": "active"},
                                    {"_id": 0, "id": 1, "name": 1, "role": 1})
        if u:
            calon.append(u)
    if pelaku and pelaku.get("id"):
        calon.append(pelaku)
    for c in calon:
        if not await izin_kurang(J_TB, c):
            return {"id": c.get("id") or "", "name": c.get("name") or "", "role": c.get("role") or ""}
    return None


async def _tunggu_pembayar(ln: Dict[str, Any], bill: Dict[str, Any], info: Dict[str, Any], actor_name: str) -> None:
    """Tagihan terposting, pengajunya tidak memegang izin bayar + catat mutasi: TANPA kas. Baris tetap tertahan
    (`proses`, `menunggu_bayar`) dan tagihan ditandai `dari_mutasi.bayar_status: menunggu_pembayar` + linimasa (sekali)."""
    from core_utils import timeline_entry
    pesan = PESAN_TUNGGU_PEMBAYAR.format(nomor=bill.get("bill_number") or "")
    await _tandai_dokumen(ln["id"], {**info, "menunggu_bayar": True, "pesan": pesan}, DM_PROSES, actor_name)
    await db.vendor_bills.update_one(
        {"id": bill["id"], "status": {"$in": ["posted", "partial"]},
         "dari_mutasi.bayar_status": {"$ne": "menunggu_pembayar"}},
        {"$set": {"dari_mutasi.bayar_status": "menunggu_pembayar"},
         "$unset": {"dari_mutasi.bayar_error": "", "dari_mutasi.bayar_failed_at": ""},
         "$push": {"timeline": timeline_entry(
             "payment_from_line_waiting", "Disetujui — menunggu bayar dari mutasi", actor_name,
             f"Pengaju {bill.get('submitted_by') or ''} tidak memegang izin bayar tagihan biaya dan catat mutasi; "
             "pemegang izin menyelesaikannya dari Keuangan › Rekonsiliasi Bank (Catat dari mutasi di baris mutasinya).")}})


async def ulang_bayar_dari_mutasi(bill_id: str, actor: Dict[str, Any]) -> None:
    """Jalur ulang Posting Gagal `vendor_bill_bayar_mutasi`: baris asal diklaim lagi lalu kait bayar yang sama
    dijalankan (kunci niat tetap dari baris → kas tidak berganda). Masih gagal → melempar (panel: 409)."""
    from services import atomic_claim as _saga
    bill = await db.vendor_bills.find_one({"id": bill_id}, {"_id": 0}) or {}
    line_id = (bill.get("dari_mutasi") or {}).get("line_id") or ""
    ln = await db.bank_statement_lines.find_one({"id": line_id or "__none__", "dari_mutasi.doc_id": bill_id},
                                                {"_id": 0})
    if not ln:
        raise ValueError("Baris mutasi asal tagihan ini tidak ditemukan atau tidak lagi menunjuk tagihan ini — "
                         "selesaikan dari Keuangan › Rekonsiliasi Bank.")
    if ln.get("status") != "unmatched":
        if pembayaran_dari_baris(bill, ln):
            await _catat_bayar_selesai(bill_id)
            return
        raise ValueError("Baris mutasi asal sudah dicocokkan dengan transaksi lain — batalkan pencocokan itu di "
                         "Rekonsiliasi Bank dulu.")
    nama = f"{_nama(actor)} (ulang Posting Gagal)"
    token = await _klaim(ln, nama, {"dari_mutasi.doc_id": bill_id})
    try:
        await _selesaikan_dokumen(ln, "vendor_bill", bill_id, nama, pelaku=actor)
    finally:
        if token:
            await _saga.release("bank_statement_lines", ln["id"], token)


async def _bayar_tagihan_inti(ln: Dict[str, Any], bill: Dict[str, Any], pembayar: Dict[str, Any],
                              info: Dict[str, Any], actor_name: str, catatan: str = "") -> Dict[str, Any]:
    from services import ap_payment_service as aps
    from services import cash_ledger
    bill = await db.vendor_bills.find_one({"id": bill["id"]}, {"_id": 0}) or bill
    pay = pembayaran_dari_baris(bill, ln)
    kas_id = (pay or {}).get("cash_txn_id") or ""
    if not pay:
        if bill.get("status") not in ("posted", "partial"):
            raise CatatConflict(_pesan_belum_bisa_bayar(bill))
        try:
            res = await aps.pay_payable(
                kind="vendor_bill", target_id=bill["id"], actor=pembayar, amount=_r(ln.get("amount")),
                paid_at=ln.get("stmt_date") or "", bank_account_id=ln.get("bank_account_id") or "", method="transfer",
                notes=catatan or f"Dibayar dari mutasi bank {(ln.get('description') or '')[:80]}".strip(),
                idempotency_key=kunci_dokumen(ln, J_TB), bank_line_id=ln["id"],
                alasan_potongan="Sudah dibayar penuh lewat bank, dicatat dari mutasinya")   # PP-13 — uang muka yang tidak dipotong tetap disebut
        except aps.ApPaymentError as exc:
            if exc.status_code == 409:
                raise CatatConflict(str(exc)) from exc
            raise ValueError(str(exc)) from exc
        kas_id = (res.get("cash_transaction") or {}).get("id") or (res.get("intent") or {}).get("cash_txn_id") or ""
    kas = await db.cash_transactions.find_one({"id": kas_id or "__none__"}, {"_id": 0})
    if kas and kas.get("status") != "void" and kas.get("gl_status") != "posted":
        try:   # ulang: jurnal kas yang dulu gagal dicoba lagi lewat pembuat kas (tahan-gagal)
            await cash_ledger.ensure_posted(kas["id"])
        except cash_ledger.CashPostingError:
            pass
        kas = await db.cash_transactions.find_one({"id": kas["id"]}, {"_id": 0})
    return await _tautkan_dokumen(ln["id"], kas, {**info, "doc_number": bill.get("bill_number", "")}, actor_name)


async def _catat_tagihan_biaya(ln: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any],
                               ent: str) -> Dict[str, Any]:
    """RB-2 — PERIKSA tanpa tulisan → KLAIM baris → tagihan biaya ber-id tetap dari baris (draf berisi isian yang sudah
    diperiksa, lampiran baris disalin) → Ajukan (`expense_bill_service.ajukan`: kontrol dua orang + potret, anggaran,
    posting) → (terposting) bayar dari baris + tautkan, atau (menunggu orang kedua) baris DITAHAN tanpa kas dan dibayar
    dari baris ini sesudah disetujui (`tautkan_dokumen("vendor_bill", …)`). Ulang dengan baris yang sama meneruskan
    tagihan yang sudah ada (isian kiriman ulang diabaikan)."""
    from core_utils import now_iso
    from services import atomic_claim as _saga
    from services import expense_bill_service as ebs
    _periksa_status(ln)
    ln, bid, lama = await _generasi_bebas(
        ln, "vendor_bills", lambda b: ebs.bill_id_dari_mutasi(ent, kunci_dokumen(b, J_TB)), ("cancelled",))
    cek = await _periksa_tagihan(ln, isi, ent) if not lama else None
    if lama:
        await _periksa_periode(ent, ln)
    else:   # PP-15 — uangnya mungkin pembayaran tagihan yang sudah ada
        from services import mungkin_kembar
        await mungkin_kembar.tanya_pembayaran(entity_id=ent, pihak_id=cek["isian"]["supplier_id"], nama=cek["isian"].get("supplier_name") or "",
                                              nominal=_r(ln.get("amount")), tanggal=str(ln.get("stmt_date") or cek["isian"]["bill_date"]),
                                              account_id=ln.get("bank_account_id") or "")
    nama = _nama(actor)
    token = await _klaim(ln, nama)
    try:
        await _simpan_generasi(ln)
        bill = lama
        if not bill:
            bill = await ebs.buat(cek["data"], actor, ent, bill_id=bid, isi=cek["isian"],
                                  lampiran=await _salin_lampiran(bid, cek["lampiran"]),
                                  dari_mutasi={"line_id": ln["id"], "bank_account_id": ln.get("bank_account_id") or "",
                                               "stmt_date": ln.get("stmt_date") or "", "generasi": _generasi(ln)})
        info = _info_tb(ln, bill)
        await _tandai_dokumen(ln["id"], info, DM_PROSES, nama)
        if bill.get("status") == "draft":
            bill = await ebs.ajukan(bill, actor)
        if bill.get("status") == "pending_approval":
            await _tandai_dokumen(ln["id"], info, DM_MENUNGGU, nama)
            await _saga.release("bank_statement_lines", ln["id"], token)
            return await _hasil_dokumen(ln["id"], info, "diajukan", (
                f"Tagihan biaya {info['doc_number']} diajukan dan menunggu persetujuan orang kedua. Sesudah disetujui, "
                "tagihan dibayar dari mutasi ini dan mutasi tertaut."))
        await _bayar_tagihan(ln, bill, actor, info, nama)
    except Exception:
        await _saga.release("bank_statement_lines", ln["id"], token)
        raise
    await db.bank_statement_lines.update_one({"id": ln["id"]}, _saga.finish_set({"updated_at": now_iso()}))
    return await _hasil_dokumen(ln["id"], info, "dicatat",
                                f"Tagihan biaya {info['doc_number']} dicatat, dibayar dari mutasi ini, dan mutasi tertaut.")


# ── Lanjut dari dokumen (disetujui di layarnya / ulang Posting Gagal) ───────────────────────────────────────────────
async def tautkan_dokumen(doc_type: str, doc_id: str) -> None:
    """Dokumen dari mutasi yang kini punya kas terposting (Pindah Dana disetujui orang kedua, setoran yang jurnalnya
    diulang dari Posting Gagal): baris asalnya yang masih belum cocok dan tidak sedang diproses ditautkan. Efek samping:
    galat dicatat di log, tidak menggagalkan dokumen."""
    from services import atomic_claim as _saga
    rows = await db.bank_statement_lines.find(
        {"dari_mutasi.doc_type": doc_type, "dari_mutasi.doc_id": doc_id,
         "dari_mutasi.pasangan_dari": {"$exists": False}, "status": "unmatched", _saga.LOCK: {"$exists": False}}, {"_id": 0}).to_list(5)
    for ln in rows:
        token = ""
        try:
            token = await _klaim(ln, "Sistem (dokumen dari mutasi)", {"dari_mutasi.doc_id": doc_id})
            await _selesaikan_dokumen(ln, doc_type, doc_id, "Sistem (dokumen dari mutasi)")
        except Exception as exc:  # noqa: BLE001
            logger.warning("[G3-E1] tautan baris %s ke %s %s gagal: %s", ln.get("id"), doc_type, doc_id, exc)
        finally:
            if token:
                await _saga.release("bank_statement_lines", ln["id"], token)


async def _selesaikan_dokumen(ln: Dict[str, Any], doc_type: str, doc_id: str, actor_name: str,
                              pelaku: Optional[Dict[str, Any]] = None) -> None:
    if doc_type == "fund_transfer":
        from services import fund_transfer_service as fts
        doc = await fts._ambil(doc_id)
        if doc.get("status") in (fts.SELESAI, fts.PERJALANAN):
            await _tautkan_pindah_dana(ln, doc, actor_name)
    elif doc_type == "tax_remittance":
        from services import tax_remittance_service as trm
        doc = await trm.ambil(doc_id)
        if doc.get("status") == "diposting":
            kas = await db.cash_transactions.find_one({"id": doc.get("cash_txn_id") or "__none__"}, {"_id": 0})
            await _tautkan_dokumen(ln["id"], kas, _info_stp(ln, doc), actor_name)
    elif doc_type == "statutory_remittance":
        doc = await db.hr_statutory_remittances.find_one({"id": doc_id}, {"_id": 0}) or {}
        if doc.get("status") == "done":
            kas = await db.cash_transactions.find_one({"id": doc.get("cash_txn_id") or "__none__"}, {"_id": 0})
            await _tautkan_dokumen(ln["id"], kas, _info_str(ln, doc), actor_name)
    elif doc_type == "vendor_bill":   # G6-C (RB-2) — tagihan dari mutasi kini terposting (disetujui / ulang jurnal)
        bill = await db.vendor_bills.find_one({"id": doc_id}, {"_id": 0}) or {}
        if bill.get("status") in ("posted", "partial", "paid"):
            info = _info_tb(ln, bill)
            # Pembayar tercatat = pengaju yang meminta "bayar dari mutasi ini" (uangnya sudah keluar dari bank); yang
            # disetujui orang kedua adalah pembebanannya (14 §1.6). G6-C putaran perbaikan 1 (wewenang) — kas & jurnal
            # hanya terbit atas nama pemegang izin bayar + catat mutasi (`IZIN[J_TB]`): pengaju (ulang) tanpa izin itu →
            # tagihan berhenti "disetujui, menunggu bayar dari mutasi"; pemegang izin menyelesaikan dari Rekonsiliasi.
            pembayar = await _pembayar_berizin(bill, pelaku)
            if not pembayar and not pembayaran_dari_baris(bill, ln):
                await _tunggu_pembayar(ln, bill, info, actor_name)
                return
            pembayar = pembayar or {"id": bill.get("submitted_by_id") or "", "name": bill.get("submitted_by") or ""}
            setuju = f" (lanjutan sesudah disetujui {bill['approved_by']})" if bill.get("approved_by") else ""
            try:
                await _bayar_tagihan(ln, bill, pembayar, info, actor_name, catatan=(
                    f"Dibayar dari mutasi bank {(ln.get('description') or '')[:60]}{setuju}").strip())
            except Exception as exc:
                await _tandai_dokumen(ln["id"], {**info, "pesan": _pesan_http(exc)[:300]}, DM_PROSES, actor_name)
                raise


# ═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════
#  BATAL PENCATATAN — jurnal balik + baris kembali belum cocok
# ═════════════════════════════════════════════════════════════════════════════════════════════════════════════════════
async def _batal_dokumen_asal(jenis: str, doc_id: str, alasan: str, actor: Dict[str, Any]) -> None:
    if jenis == "pindah_dana":
        from services import fund_transfer_service as fts
        await fts.batal(doc_id, alasan, actor)
        return
    if jenis == "setor_pajak":
        from services import tax_remittance_service as trm
        await trm.batal(doc_id, actor, alasan)
        return
    if jenis == "setor_gaji":
        from services import hr_remittance_service as hrr
        await hrr.void_remittance(doc_id, actor, alasan)
        return
    if jenis == J_TB:   # G6-C (RB-2) — pembayaran dari mutasi dibatalkan, lalu tagihannya
        from services import expense_bill_service as ebs
        bill = await db.vendor_bills.find_one({"id": doc_id}, {"_id": 0})
        if not bill:
            raise ValueError("Tagihan biaya dari mutasi ini tidak ditemukan.")
        await ebs.batal_dari_mutasi(bill, alasan, actor)
        return
    raise ValueError(PESAN_JENIS)


async def _periksa_batal_dokumen(jenis: str, doc_id: str, alasan: str) -> None:
    """PERIKSA tanpa tulisan pembatalan dokumen dari mutasi (sebelum `_unlink`). Tagihan biaya: semua penolakan batal
    tagihan + batal pembayaran (`expense_bill_service.periksa_batal_dari_mutasi`)."""
    if jenis == J_TB:
        from services import expense_bill_service as ebs
        bill = await db.vendor_bills.find_one({"id": doc_id}, {"_id": 0})
        if bill:
            await ebs.periksa_batal_dari_mutasi(bill, alasan)


async def _dokumen_hidup(jenis: str, doc_id: str) -> bool:
    if jenis == "pindah_dana":
        from services import fund_transfer_service as fts
        d = await db[fts.COLL].find_one({"id": doc_id}, {"_id": 0, "status": 1}) or {}
        return d.get("status") in fts.HIDUP
    if jenis == "setor_pajak":
        d = await db.tax_remittances.find_one({"id": doc_id}, {"_id": 0, "status": 1}) or {}
        return d.get("status") in ("draf", "memposting", "diposting", "membatalkan")
    if jenis == "setor_gaji":
        d = await db.hr_statutory_remittances.find_one({"id": doc_id}, {"_id": 0, "status": 1}) or {}
        return d.get("status") in ("pending", "done", "voiding")
    if jenis == J_TB:
        d = await db.vendor_bills.find_one({"id": doc_id}, {"_id": 0, "status": 1}) or {}
        return d.get("status") in TB_HIDUP
    return False


async def wajib_alasan(alasan: str, entity_id: str) -> str:
    """Alasan pembatalan yang sudah dirapikan; terlalu pendek → galat berkalimat (`payment.alasan_min_huruf`)."""
    from input_rules import count_letters
    from services.nilai_pengaturan import nilai
    teks, n = (alasan or "").strip(), int(await nilai("payment.alasan_min_huruf", entity_id or ""))
    if count_letters(teks) < n:
        raise ValueError(f"Alasan pembatalan wajib diisi (minimal {n} huruf).")
    return teks


async def batal_catat(line_id: str, alasan: str, actor: Dict[str, Any], entity_ids: Optional[List[str]] = None,
                      active_entity: str = "") -> Dict[str, Any]:
    """Batalkan pencatatan dari mutasi. Jenis langsung = Lepas (kas void + jurnal balik). Jenis dokumen: PERIKSA (izin
    batal dokumen, alasan, periode) → lepas tautan semua baris dokumen itu (layanan dokumen menolak kas tercocok) →
    batalkan dokumen (jurnal balik) → baris kembali belum cocok, generasi naik. Dokumen gagal dibatalkan → tautan
    dipulihkan dan 409."""
    from core_utils import new_id, now_iso, safe_doc
    from dependencies import denied, has_permission
    from input_rules import count_letters
    from services import bank_recon_service as brs
    from services import gl_service as gl
    from services.nilai_pengaturan import nilai
    ln = await brs._line(line_id, entity_ids)
    ent = await _ent_baris(ln, entity_ids, active_entity)
    nama = _nama(actor)
    if ln.get("status") == "matched" and ln.get("match_type") == "charge":
        await tolak_tanpa_izin("biaya_bank", actor)   # izin jenis langsung = `bank_line.post`
        await wajib_alasan(alasan, ent)
        return await brs.unmatch(line_id, nama, entity_ids, alasan)
    tertinggal = await kas_tertinggal(line_id) if ln.get("status") == "unmatched" else None
    if tertinggal:   # perbaikan putaran 1 (I-1) — kas catat-langsung yang jurnalnya gagal / belum tertaut
        await tolak_tanpa_izin("biaya_bank", actor)
        return await _batal_kas_tertinggal(ln, tertinggal, await wajib_alasan(alasan, ent), actor, ent)
    dm = ln.get("dari_mutasi") or {}
    if not dm.get("doc_id") or dm.get("jenis") not in IZIN_BATAL or (
            ln.get("status") == "matched" and ln.get("match_type") != "dokumen"):
        # Perbaikan putaran 1 (I-2) — baris yang dicocokkan ke kas lain tidak pernah dilepas dari sini.
        raise ValueError("Mutasi ini tidak dicatat dari mutasi, jadi tidak ada pencatatan yang bisa dibatalkan. Pakai "
                         "Lepas untuk tautan biasa.")
    jenis = dm["jenis"]
    kurang = [(r, a) for r, a in IZIN_BATAL[jenis] if not await has_permission(actor or {}, r, a)]
    if kurang:
        raise denied(kurang)
    teks = (alasan or "").strip()
    n = int(await nilai("payment.alasan_min_huruf", ent))
    if count_letters(teks) < n:
        raise ValueError(f"Alasan pembatalan wajib diisi (minimal {n} huruf).")
    if ln.get("status") != "matched" and not await _dokumen_hidup(jenis, dm["doc_id"]):
        # Perbaikan putaran 2 (N-1) — dokumennya sudah dibatalkan di menunya sendiri: penanda baris dibersihkan saja.
        await lepas_tanda_dokumen(dm.get("doc_type") or "", dm["doc_id"])
        return safe_doc(await db.bank_statement_lines.find_one({"id": line_id}, {"_id": 0}))
    await gl.preflight_posting(ent, ln.get("stmt_date") or "")
    # G6-C putaran perbaikan 1 — semua penolakan pembatalan dokumen diperiksa SEBELUM tautan dilepas / uang dibalik.
    await _periksa_batal_dokumen(jenis, dm["doc_id"], teks)
    terkait = await db.bank_statement_lines.find(
        {"dari_mutasi.doc_type": dm.get("doc_type"), "dari_mutasi.doc_id": dm["doc_id"]}, {"_id": 0}).to_list(10)
    dilepas = []
    for row in terkait:
        rd = row.get("dari_mutasi") or {}
        if row.get("status") == "matched" and row.get("match_type") == "dokumen" and \
                any(a.get("txn_id") == rd.get("cash_txn_id") for a in row.get("allocations") or []):
            await brs._unlink(row, new_id("bunmatch"), nama)
            dilepas.append(row)
    try:
        await _batal_dokumen_asal(jenis, dm["doc_id"], teks, actor)
    except Exception as exc:
        if await _dokumen_hidup(jenis, dm["doc_id"]):
            for row in dilepas:   # dokumen masih hidup → tautan dipulihkan (keadaan sebelum aksi)
                try:
                    kas = await db.cash_transactions.find_one({"id": (row.get("dari_mutasi") or {}).get("cash_txn_id")},
                                                              {"_id": 0})
                    info = {k: v for k, v in (row.get("dari_mutasi") or {}).items()
                            if k not in ("status", "at", "by", "cash_txn_id", "cash_number")}
                    await _tautkan_dokumen(row["id"], kas, info, nama)
                except Exception as e2:  # noqa: BLE001
                    logger.warning("[G3-E1] tautan %s gagal dipulihkan: %s", row.get("id"), e2)
        raise CatatConflict(f"{dm.get('label')} {dm.get('doc_number')} belum bisa dibatalkan: {_pesan_http(exc)}") \
            from exc
    dilepas_ids = {r["id"] for r in dilepas}
    for row in terkait:
        if row["id"] not in dilepas_ids and row.get("status") == "matched":
            continue   # perbaikan putaran 1 (I-2) — cocokan baris ke kas lain tidak disentuh
        # `$max` (bukan `$inc`): kait batal dokumen (`lepas_tanda_dokumen`) mungkin sudah menaikkan generasi baris ini.
        # Baris yang di sela ini dicocokkan orang lain ke kas lain juga tidak disentuh.
        await db.bank_statement_lines.update_one({"id": row["id"], "status": {"$ne": "matched"}}, {
            "$set": {"dari_mutasi": {}, "updated_at": now_iso()}, "$max": {"catat_generasi": _generasi(row) + 1},
            "$push": {"catat_riwayat": {**(row.get("dari_mutasi") or {}), "status": "dibatalkan", "alasan": teks[:500],
                                        "dibatalkan_oleh": nama, "dibatalkan_pada": now_iso()}}})
    return safe_doc(await db.bank_statement_lines.find_one({"id": line_id}, {"_id": 0}))
