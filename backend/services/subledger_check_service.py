"""G6-D T7 (kartu pihak Bagian 4, E8; rancangan §6 "Cek harian", 08-DP-K10, 08-NL-11) — CEK HARIAN BUKU PEMBANTU.

SATU rumus untuk job harian, layar (panel di Posting Gagal), butir tutup buku, dan penjaga data (INV-SUB-01…03): per PT
per buku pembantu, saldo akun buku besar vs Σ buku pembantu per pihak.

| Buku | Akun (pemetaan) | Buku pembantu (pemilik angka, `02` D1) |
|---|---|---|
| piutang | `penjualan.piutang` | Σ `ar_delivered` per pelanggan (`customer_balance_service.compute`, INV-BAL-02) |
| piutang_denda | `penjualan.piutang_denda` | nota denda terbit/disesuaikan − terbayar (INV-PEN-03) |
| titipan | `penjualan.uang_muka_pelanggan` | Laporan Uang Muka Pelanggan per PT: uang muka pesanan + titipan per PT (G5-A) |
| saldo_kredit | `retur.store_credit` | Σ buku saldo kredit per pelanggan per PT |
| hutang_usaha | `pembelian.hutang` | sisa tagihan berhutang usaha − nota debit terbuka (`nota_debit_terbuka`, rumus G6-A) |
| hutang_biaya | `hutang.biaya` | sisa tagihan biaya (G4-C; dipisah per jenis hutang — DP-K10) |
| uang_muka_pemasok | `hutang.uang_muka_pemasok` | buku pembantu uang muka pemasok kolam usaha (`supplier_advance_service`) |
| uang_muka_vendor_biaya | `hutang.uang_muka_vendor_biaya` | kolam biaya (uang muka & jaminan vendor non-produk) |

Buku besar per pihak: ID pihak di baris (G6-D T3) atau pemeta yang sama (`party_resolver`) untuk jurnal lama. Uang muka
pemasok mengikuti rekening koran pemasok (G5-A): baris 1-1400 jurnal dokumen uang muka pemasok ikut, jurnal reklas pindah
saldo dilewati; PT yang belum memindah saldonya hanya dibandingkan per pemasok (1-1400 juga memuat PD karyawan & biaya
dibayar dimuka → status `lewat`). Sebab terjelaskan: piutang = daftar INV-BAL-02 yang sama dengan `reconcile_gl`
(`customer_balance_service.sebab_selisih_sen`); titipan + "titipan belum per PT" (pelanggan bertitipan lama); buku lain:
jurnal manual / reklas akun penampung, biaya masuk tanpa pemasok terdaftar. Antar-PT di luar cakupan (DP-K11; sudah dicek
butir tutup buku `antar_pt_cocok`).

Status buku: `merah` |tak terjelaskan| > toleransi · `kuning` selisih terjelaskan, ada baris akun pihak tanpa ID pihak,
atau ada selisih per pihak · `hijau` · `lewat` (tidak dibandingkan). Status PT = terburuk. Toleransi =
`gl.cek_buku_pembantu_toleransi` (per PT). Hasil disimpan `subledger_checks` (satu dokumen per PT per hari).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core_utils import from_cents, now_iso, to_cents
from db import db

COLL = "subledger_checks"
K_TOLERANSI = "gl.cek_buku_pembantu_toleransi"
NOTIF_TYPE = "subledger_mismatch"
#: buku → (label, kebutuhan akun, jenis pihak, tanda saldo: +1 debit − kredit, −1 kredit − debit)
BUKU: Dict[str, Tuple[str, str, str, int]] = {
    "piutang": ("Piutang usaha", "penjualan.piutang", "pelanggan", 1),
    "piutang_denda": ("Piutang denda", "penjualan.piutang_denda", "pelanggan", 1),
    "titipan": ("Titipan & uang muka pelanggan", "penjualan.uang_muka_pelanggan", "pelanggan", -1),
    "saldo_kredit": ("Saldo pelanggan", "retur.store_credit", "pelanggan", -1),
    "hutang_usaha": ("Hutang usaha", "pembelian.hutang", "pemasok", -1),
    "hutang_biaya": ("Hutang biaya", "hutang.biaya", "pemasok", -1),
    "uang_muka_pemasok": ("Uang muka pemasok", "hutang.uang_muka_pemasok", "pemasok", 1),
    "uang_muka_vendor_biaya": ("Uang muka & jaminan vendor biaya", "hutang.uang_muka_vendor_biaya", "pemasok", 1),
}
URUTAN_BUKU = tuple(BUKU)
PERINGKAT = {"hijau": 0, "lewat": 0, "kuning": 1, "merah": 2}
SEBAB_MANUAL = "jurnal manual"
SEBAB_TAK_TERDAFTAR = "biaya masuk tanpa pemasok terdaftar"
SEBAB_TITIPAN_LAMA = "titipan belum per PT"
PER_PIHAK_MAKS = 20
CONTOH_MAKS = 5
KELOMPOK_JURNAL = 2000   # jurnal per kelompok baca (batas memori teknis, bukan aturan bisnis)
CATATAN_BELUM_PINDAH = ("PT ini belum memindah saldo uang muka pemasok: akun 1-1400 juga memuat uang muka karyawan dan "
                        "biaya dibayar dimuka, jadi hanya dibandingkan per pemasok.")


async def toleransi_sen(entity_id: str) -> int:
    from services.config_resolver import value_of
    import config_registry as registry
    try:
        v = await value_of(K_TOLERANSI, {"entity_id": entity_id})
    except Exception:  # noqa: BLE001 — cadangan = bawaan registry (`02` §2.2, KF-06)
        v = registry.require(K_TOLERANSI)["default"]
    return max(0, to_cents(float(v or 0)))


# ─── Buku besar per pihak ─────────────────────────────────────────────────────────────────────────────────────────────
def _baru() -> Dict[str, Any]:
    return {"per_pihak": {}, "manual_pihak": {}, "terjelaskan": {}, "tanpa": {"jumlah": 0, "sen": 0, "contoh": []},
            "tanpa_je": {}, "rekon": 0}


#: Buku yang buku pembantunya punya potret per tanggal (buku besar dibaca ≤ tanggal cek). Buku lain dibaca TANPA batas
#: tanggal, sama dengan buku pembantunya (keadaan sekarang, termasuk dokumen bertanggal maju) dan dengan rekonsiliasi
#: hutang G6-A (tinjauan akhir G6, kursi pihak I-2).
BUKU_PER_TANGGAL = frozenset({"piutang"})


def _batas_tanggal(buku: str, tanggal: str) -> Optional[str]:
    """Batas tanggal buku besar untuk `buku`: `tanggal` bagi buku berpotret per tanggal, selain itu None (tanpa batas)."""
    return tanggal if buku in BUKU_PER_TANGGAL else None


async def _buku_besar(entity_id: str, tanggal: str, kode: Dict[str, List[str]],
                      kode_1400: List[str]) -> Dict[str, Dict[str, Any]]:
    """Satu lintasan jurnal PT (tidak-void) di semua akun buku → per buku: `per_pihak` {id: sen}, `terjelaskan`
    {sebab: sen}, `tanpa` (baris akun pihak tanpa ID pihak), `rekon` (Σ yang dihitung per pihak/sebab). Batas tanggal per
    buku (`_batas_tanggal`): piutang ≤ `tanggal`, buku lain tanpa batas."""
    per_kode: Dict[str, List[str]] = {}
    for buku, codes in kode.items():
        for c in codes:
            per_kode.setdefault(c, []).append(buku)
    semua = sorted(set(per_kode) | set(kode_1400))
    out = {b: _baru() for b in BUKU}
    if not semua:
        return out
    q = {"entity_id": entity_id, "status": {"$ne": "void"}, "lines.account_code": {"$in": semua}}
    akhir = f"{tanggal}T23:59:59.999999"
    # Per kelompok (`KELOMPOK_JURNAL`) supaya PT berjurnal banyak tidak dimuat sekaligus; dokumen sumber dimuat per kelompok.
    # Tanpa urutan (penjumlahan; `sort` tanpa indeks = urut blok seluruh jurnal PT di server — tinjauan T7 minor).
    batch: List[Dict[str, Any]] = []
    pasangan: List[Tuple[str, str]] = []
    async for je in db.journal_entries.find(q, {"_id": 0}):
        batch.append(je)
        if len(batch) >= KELOMPOK_JURNAL:
            await _proses(batch, out, per_kode, kode_1400, pasangan, akhir)
            batch = []
    if batch:
        await _proses(batch, out, per_kode, kode_1400, pasangan, akhir)
    for o in out.values():
        # Putaran 1 (tinjauan T7 I3) — jurnal tanpa pihak dan pembaliknya (keduanya ≤ tanggal) saling meniadakan.
        for rev, asal in pasangan:
            if rev in o["tanpa_je"] and asal in o["tanpa_je"]:
                o["tanpa_je"].pop(rev)
                o["tanpa_je"].pop(asal)
        t = o["tanpa"]
        for jumlah, sen, nomor in o.pop("tanpa_je").values():
            t["jumlah"] += jumlah
            t["sen"] += sen
            if nomor and nomor not in t["contoh"] and len(t["contoh"]) < CONTOH_MAKS:
                t["contoh"].append(nomor)
    return out


async def _proses(jurnal: List[Dict[str, Any]], out: Dict[str, Dict[str, Any]], per_kode: Dict[str, List[str]],
                  kode_1400: List[str], pasangan: List[Tuple[str, str]], akhir: str) -> None:
    from services import gl_service as gl
    from services import party_resolver as pr
    from services.customer_merge_refs import alias_pelanggan
    cache: Dict[Tuple[str, str], Any] = {}
    await pr.siapkan_pelanggan(jurnal, cache)
    await pr.siapkan_pemasok(jurnal, cache)
    # PLG-T12 — pelanggan yang sudah digabung: id pihak di baris jurnal dibaca sebagai tujuan akhir gabungnya (buku
    # pembantu sudah di target), supaya selisih per pihak tidak terbelah sumber/target.
    alias = await alias_pelanggan({str(ln.get("party_id")) for je in jurnal for ln in je.get("lines") or []
                                   if ln.get("party_type") == "pelanggan" and ln.get("party_id")})
    for je in jurnal:
        st = str(je.get("source_type") or "")
        # Putaran 1 (tinjauan T7 I3) — pembalik ikut kelas jurnal asalnya (pembalik jurnal manual = sebab jurnal manual);
        # kas bayar biaya masuk = tak_terdaftar.
        kls = await pr.kelas_jurnal(je, cache)
        if (je.get("ref") or {}).get("reverses_entry_id") and je.get("id"):
            pasangan.append((je["id"], je["ref"]["reverses_entry_id"]))
        campuran = st in pr.CAMPURAN_PEMASOK
        sesudah = str(je.get("date") or "") > akhir   # bertanggal sesudah tanggal cek: hanya buku tanpa batas tanggal
        dok: Optional[Dict[str, str]] = None
        um_1400: Optional[bool] = None
        for ln in je.get("lines") or []:
            code = ln.get("account_code") or ""
            bukus = list(per_kode.get(code, []))
            if code in kode_1400 and "uang_muka_pemasok" not in bukus:
                if um_1400 is None:
                    asal = je
                    if (je.get("ref") or {}).get("reverses_entry_id"):
                        asal = await pr._doc("journal_entries", je["ref"]["reverses_entry_id"], cache) or je  # noqa: SLF001
                    um_1400 = (not campuran) and await gl.jurnal_uang_muka_pemasok(asal)
                if um_1400:
                    bukus.append("uang_muka_pemasok")
            for buku in bukus:
                _label, _key, jenis, tanda = BUKU[buku]
                if sesudah and buku in BUKU_PER_TANGGAL:
                    continue
                if campuran and buku == "uang_muka_pemasok":
                    continue   # reklas pindah saldo: per pemasok bersih nol (rekening koran pemasok G5-A)
                sen = (to_cents(float(ln.get("debit") or 0)) - to_cents(float(ln.get("credit") or 0))) * tanda
                if not sen:
                    continue
                o = out[buku]
                o["rekon"] += sen
                pid = str(ln.get("party_id") or "") if ln.get("party_type") == jenis else ""
                if not pid and ln.get("party_status") not in ("campuran", "tak_terdaftar") and kls != "manual":
                    if dok is None:
                        dok = await pr.pihak_jurnal(je, cache, ("pelanggan", "pemasok"))
                    pid = dok.get(jenis, "")
                if jenis == "pelanggan":
                    pid = alias.get(pid, pid)
                if kls == "manual":
                    o["terjelaskan"][SEBAB_MANUAL] = o["terjelaskan"].get(SEBAB_MANUAL, 0) + sen
                    if pid:   # jurnal manual berpihak: tidak ikut sebab "titipan belum per PT" (sudah terjelaskan)
                        o["manual_pihak"][pid] = o["manual_pihak"].get(pid, 0) + sen
                elif ln.get("party_status") == "tak_terdaftar" or kls == "tak_terdaftar":
                    o["terjelaskan"][SEBAB_TAK_TERDAFTAR] = o["terjelaskan"].get(SEBAB_TAK_TERDAFTAR, 0) + sen
                    continue
                if pid:
                    o["per_pihak"][pid] = o["per_pihak"].get(pid, 0) + sen
                else:
                    t = o["tanpa_je"].setdefault(je.get("id") or id(je), [0, 0, je.get("number") or je.get("id") or ""])
                    t[0] += 1
                    t[1] += sen


# ─── Buku pembantu per pihak (pembaca pemilik angka) ──────────────────────────────────────────────────────────────────
def _tambah(d: Dict[str, int], pid: str, sen: int) -> None:
    if pid and sen:
        d[pid] = d.get(pid, 0) + sen


async def nota_debit_terbuka(entity_ids: Any = None) -> Dict[str, Dict[str, Any]]:
    """Nota debit (retur beli) yang sudah menurunkan akun hutang tetapi belum menurunkan sisa tagihan mana pun. SATU rumus untuk pencocokan
    di Hutang › Tagihan, butir tutup buku `hutang_cocok`, dan cek harian. Per retur = Σ (debit − kredit) akun hutang usaha (`pembelian.hutang`,
    semua kode yang pernah dipakai PT) jurnal `purchase_return` / pembaliknya − yang sudah memotong tagihan (`nota_debit_service.pakaian`),
    paling kecil 0. Semua tanggal. `entity_ids` = satu PT, daftar PT, atau None (semua). → {id retur: {"sen", "supplier_id"}} (hanya yang > 0).

    PP-22 (PG-523) — terpakai sejak MEMOTONG tagihan, yaitu saat kontrabonnya pertama kali dibayar. Dulu baru saat kontrabonnya lunas, dan
    aturannya ditulis dua kali: selama kontrabon masih bersisa, nota debitnya dihitung dua kali dan cek harian melaporkan selisih palsu."""
    from services.gl_mapping_service import known_codes
    from services.nota_debit_service import pakaian
    pts = [entity_ids] if isinstance(entity_ids, str) else entity_ids
    kode: Dict[str, set] = {}
    per: Dict[str, int] = {}
    async for je in db.journal_entries.find(
            {**({"entity_id": {"$in": list(pts)}} if pts else {}), "status": {"$ne": "void"},
             "source_type": {"$in": ["purchase_return", "purchase_return_reversal"]}},
            {"_id": 0, "source_id": 1, "entity_id": 1, "lines": 1}):
        eid = je.get("entity_id") or ""
        if eid not in kode:
            kode[eid] = set(await known_codes("pembelian.hutang", eid or None))
        sen = sum(to_cents(float(ln.get("debit") or 0)) - to_cents(float(ln.get("credit") or 0))
                  for ln in je.get("lines") or [] if ln.get("account_code") in kode[eid])
        if sen:
            rid = je.get("source_id") or ""
            per[rid] = per.get(rid, 0) + sen
    if not per:
        return {}
    terpakai = await pakaian(list(per))
    pemasok = {r["id"]: r.get("supplier_id") or "" async for r in db.purchase_returns.find(
        {"id": {"$in": list(per)}}, {"_id": 0, "id": 1, "supplier_id": 1})}
    out: Dict[str, Dict[str, Any]] = {}
    for rid, sen in per.items():
        sisa = max(0, sen - to_cents((terpakai.get(rid) or {}).get("diterapkan")))
        if sisa:
            out[rid] = {"sen": sisa, "supplier_id": pemasok.get(rid, "")}
    return out


async def _pembantu(entity_id: str, tanggal: str) -> Dict[str, Dict[str, int]]:
    from services import advance_report_service as ars
    from services import customer_balance_service as cbs
    from services import penalty_service as pen
    from services import supplier_advance_service as sas
    from services.vendor_bill_service import open_payables
    out: Dict[str, Dict[str, int]] = {b: {} for b in BUKU}
    for cid, eid in await cbs._semua_pasangan(entity_id):   # noqa: SLF001 — pasangan yang sama dengan INV-BAL-02
        if eid == entity_id:
            _tambah(out["piutang"], cid, to_cents((await cbs.compute(cid, eid, tanggal))["ar_delivered"]))
    async for p in db[pen.COLL].find({"entity_id": entity_id, "status": {"$in": ["issued", "adjusted"]}},
                                     {"_id": 0, "customer_id": 1, "amount": 1, "paid_amount": 1}):
        _tambah(out["piutang_denda"], p.get("customer_id") or "",
                to_cents(float(p.get("amount") or 0)) - to_cents(float(p.get("paid_amount") or 0)))
    for row in (await ars.advance_report(entity_id)).get("rows") or []:
        _tambah(out["titipan"], row.get("customer_id") or "", to_cents(row.get("total")))
    async for e in db.store_credit_ledger.find({"entity_id": entity_id, "status": {"$ne": "void"}},
                                               {"_id": 0, "customer_id": 1, "amount": 1}):
        _tambah(out["saldo_kredit"], e.get("customer_id") or "", to_cents(float(e.get("amount") or 0)))
    for item in await open_payables({"entity_id": entity_id}):
        b = item["bill"]
        buku = "hutang_biaya" if str(b.get("ap_ledger") or "") == "biaya" else "hutang_usaha"
        _tambah(out[buku], b.get("supplier_id") or "", to_cents(item["fin"]["outstanding"]))
    for nota in (await nota_debit_terbuka(entity_id)).values():   # satu rumus dengan rekonsiliasi hutang G6-A
        _tambah(out["hutang_usaha"], nota["supplier_id"], -nota["sen"])
    for buku, kolam in (("uang_muka_pemasok", sas.USAHA), ("uang_muka_vendor_biaya", sas.BIAYA)):
        for row in (await sas.subledger(entity_id, kolam)).get("baris") or []:
            _tambah(out[buku], row.get("supplier_id") or "", to_cents(row.get("sisa")))
    return out


async def hutang_semua_layar(entity_id: str) -> Dict[str, int]:
    """PP-22 — total hutang terbuka satu PT (sen) menurut tiap layar yang menyebutnya. Semuanya dari `open_payables`, jadi harus sama; cek harian
    membandingkannya supaya pembaca yang menyimpang ketahuan besoknya."""
    from services import ap_party_service, cashflow_forecast_service, finance_tower_service
    from services.vendor_bill_service import open_payables
    q = {"entity_id": entity_id}
    per_pemasok = (await ap_party_service.supplier_rows(q))["rows"]
    return {"Hutang › Tagihan": sum(to_cents(x["fin"]["outstanding"]) for x in await open_payables(q)),
            "Hutang per Pemasok": sum(to_cents(r["outstanding"]) for r in per_pemasok),
            "Posisi Keuangan": to_cents((await finance_tower_service._ap_summary(q))["outstanding"]),   # noqa: SLF001
            "Perkiraan arus kas": to_cents((await cashflow_forecast_service.cashflow_forecast(q))["total_outflow"])}


def _baris_layar(per_layar: Dict[str, int], tol: int) -> Optional[Dict[str, Any]]:
    """Baris hasil untuk layar yang totalnya menyimpang; None bila semuanya sama."""
    patokan = next(iter(per_layar.values()))
    beda = [(nama, sen) for nama, sen in per_layar.items() if abs(sen - patokan) > tol]
    if not beda:
        return None
    selisih = max((sen - patokan for _n, sen in beda), key=abs)
    return {"buku": "hutang_layar", "label": "Total hutang di semua layar", "akun": [], "saldo_akun": from_cents(patokan + selisih),
            "saldo_pembantu": from_cents(patokan), "selisih": from_cents(selisih), "terjelaskan": [], "tak_terjelaskan": from_cents(selisih),
            "tanpa_pihak": {"jumlah": 0, "nilai": 0.0, "contoh": []}, "per_pihak": [], "status": "merah",
            "catatan": "Berbeda dari Hutang › Tagihan: " + ", ".join(nama for nama, _s in beda) + "."}


async def _pelanggan_titipan_lama() -> List[str]:
    """Pelanggan yang titipan LAMA-nya (`deposit_balance` − Σ buku titipan per PT, G5-A) belum dipetakan per PT."""
    from services import customer_deposit_service as cds
    return [c["id"] async for c in db.customers.find(cds.saringan_bertitipan(None), cds.PROYEKSI)
            if c.get("id") and abs(cds.sisa_lama(c)) > cds.EPS]


async def _sebab_bersama(entity_id: str, tanggal: str, gl_buku: Dict[str, Dict[str, Any]],
                         pembantu: Dict[str, Dict[str, int]]) -> None:
    """Putaran 1 (tinjauan T7 I1) — sebab terjelaskan bersama (rancangan §6 "daftar INV-BAL-02 + titipan belum per PT"):

    * piutang: daftar sebab INV-BAL-02 yang SAMA dengan `customer_balance_service.reconcile_gl`
      (`sebab_selisih_sen`: jurnal tanpa pesanan, kasus keuangan dikurangi bagian yang menempel ke pesanan) — bukan
      sebab per baris, supaya cek harian dan INV-BAL-02 tidak pernah berbeda warna untuk selisih yang sama;
    * titipan: selisih per pelanggan bertitipan lama (belum dipetakan ke buku titipan per PT; buku pembantu mencatatnya
      di PT pemilik data, jurnalnya di PT tempat uang diterima) = "titipan belum per PT" (jurnal manual berpihak tidak
      ikut — sudah "jurnal manual")."""
    from services import customer_balance_service as cbs
    gl_buku["piutang"]["terjelaskan"] = dict(await cbs.sebab_selisih_sen(entity_id, tanggal))
    lama = await _pelanggan_titipan_lama()
    g, s = gl_buku["titipan"], pembantu["titipan"]
    beda = sum(g["per_pihak"].get(c, 0) - g["manual_pihak"].get(c, 0) - s.get(c, 0) for c in lama)
    if beda:
        g["terjelaskan"][SEBAB_TITIPAN_LAMA] = g["terjelaskan"].get(SEBAB_TITIPAN_LAMA, 0) + beda


async def _nama_pihak(ids: List[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for coll in ("customers", "suppliers", "makloons"):
        perlu = [i for i in ids if i not in out]
        if not perlu:
            break
        async for d in db[coll].find({"id": {"$in": perlu}}, {"_id": 0, "id": 1, "name": 1}):
            out[d["id"]] = d.get("name") or ""
    return out


# ─── Satu PT ──────────────────────────────────────────────────────────────────────────────────────────────────────────
PESAN_HANYA_HARI_INI = ("Cek buku pembantu hanya per hari ini: rincian per pihak (denda, titipan, saldo pelanggan, hutang, "
                       "uang muka) hanya tersedia per keadaan sekarang.")


async def periksa(entity_id: str, tanggal: str = "", *, simpan: bool = True) -> Dict[str, Any]:
    """Cek semua buku pembantu satu PT per HARI INI (WIB). → dokumen hasil (lihat kepala modul); disimpan (upsert satu per
    PT per hari) bila `simpan`.

    Putaran 1 (tinjauan T7 I2, pilihan dicatat): pembaca buku pembantu denda, titipan, saldo kredit, hutang, dan uang
    muka pemasok hanya membaca keadaan SEKARANG (hanya piutang yang punya pembaca per tanggal), jadi menilai tanggal
    lampau akan membandingkan buku besar per tanggal itu dengan buku pembantu per sekarang (merah palsu). `tanggal` selain
    hari ini → `ValueError` (`PESAN_HANYA_HARI_INI`); butir tutup buku memakai cek hari ini (`butir_tutup_buku`).

    Tinjauan akhir G6 (kursi pihak I-2) — buku selain piutang membaca buku besar TANPA batas tanggal (`_batas_tanggal`),
    sama dengan buku pembantunya yang memuat dokumen bertanggal maju (tagihan biaya, kas, potongan kontrabon) dan dengan
    rekonsiliasi hutang G6-A; piutang tetap ≤ hari ini (pembantunya per tanggal)."""
    from services import report_basis as rb
    from services import supplier_advance_mode as mode
    from services.book_date import tanggal_buku
    from services.gl_mapping_service import known_codes
    tgl = tanggal_buku()
    if tanggal and tanggal_buku(tanggal) != tgl:
        raise ValueError(PESAN_HANYA_HARI_INI)
    tol = await toleransi_sen(entity_id)
    kode = {b: [c for c in await known_codes(BUKU[b][1], entity_id) if c] for b in BUKU}
    um = set(kode["uang_muka_pemasok"])
    kode_1400 = [c for c in await known_codes("kas_bank.uang_muka_karyawan", entity_id) if c and c not in um]
    gl_buku = await _buku_besar(entity_id, tgl, kode, kode_1400)
    pembantu = await _pembantu(entity_id, tgl)
    await _sebab_bersama(entity_id, tgl, gl_buku, pembantu)
    pindah = await mode.aktif(entity_id)
    hasil: List[Dict[str, Any]] = []
    for buku, (label, key, _jenis, tanda) in BUKU.items():
        g, s = gl_buku[buku], pembantu[buku]
        lewat = buku == "uang_muka_pemasok" and not pindah
        akun_sen = g["rekon"] if lewat else await rb.saldo_akun_sen(key, [entity_id], _batas_tanggal(buku, tgl),
                                                                   kredit=tanda < 0)
        pembantu_sen = sum(s.values())
        selisih = akun_sen - pembantu_sen
        terjelaskan = {k: v for k, v in g["terjelaskan"].items() if v}
        tak = selisih - sum(terjelaskan.values())
        beda = []
        for pid in set(g["per_pihak"]) | set(s):
            d = g["per_pihak"].get(pid, 0) - s.get(pid, 0)
            if abs(d) > tol:
                beda.append((pid, d))
        beda.sort(key=lambda x: (-abs(x[1]), x[0]))
        beda = beda[:PER_PIHAK_MAKS]
        nama = await _nama_pihak([p for p, _ in beda]) if beda else {}
        if lewat:
            status = "kuning" if (beda or g["tanpa"]["jumlah"]) else "lewat"
        elif abs(tak) > tol:
            status = "merah"
        elif abs(selisih) > tol or g["tanpa"]["jumlah"] or beda:
            status = "kuning"
        else:
            status = "hijau"
        hasil.append({
            "buku": buku, "label": label, "akun": kode[buku] + (kode_1400 if buku == "uang_muka_pemasok" else []),
            "saldo_akun": from_cents(akun_sen), "saldo_pembantu": from_cents(pembantu_sen),
            "selisih": from_cents(selisih),
            "terjelaskan": [{"sebab": k, "nilai": from_cents(v)} for k, v in sorted(terjelaskan.items())],
            "tak_terjelaskan": from_cents(tak),
            "tanpa_pihak": {"jumlah": g["tanpa"]["jumlah"], "nilai": from_cents(g["tanpa"]["sen"]),
                            "contoh": g["tanpa"]["contoh"]},
            "per_pihak": [{"party_id": p, "nama": nama.get(p, ""), "buku_besar": from_cents(g["per_pihak"].get(p, 0)),
                           "pembantu": from_cents(s.get(p, 0)), "selisih": from_cents(d)} for p, d in beda],
            "status": status, "catatan": CATATAN_BELUM_PINDAH if lewat else ""})
    if (layar := _baris_layar(await hutang_semua_layar(entity_id), tol)):
        hasil.append(layar)
    status_pt = max((b["status"] for b in hasil), key=lambda x: PERINGKAT[x]) if hasil else "hijau"
    if status_pt == "lewat":
        status_pt = "hijau"
    doc = {"id": f"slc:{entity_id}:{tgl}", "entity_id": entity_id, "tanggal": tgl, "status": status_pt,
           "toleransi": from_cents(tol), "buku": hasil, "dibuat_pada": now_iso()}
    if simpan:
        await db[COLL].replace_one({"id": doc["id"]}, dict(doc), upsert=True)
    return doc


async def terakhir(entity_ids: List[str]) -> List[Dict[str, Any]]:
    """Hasil tersimpan terakhir per PT (urut PT), berlabel PT."""
    from services.party_card import _nama_pt
    nama = await _nama_pt(entity_ids)
    out = []
    for eid in entity_ids:
        d = await db[COLL].find_one({"entity_id": eid}, {"_id": 0}, sort=[("tanggal", -1), ("dibuat_pada", -1)])
        if d:
            out.append({**d, "entity_label": nama.get(eid, eid)})
    return out


# ─── Job harian & pemberitahuan ───────────────────────────────────────────────────────────────────────────────────────
def _kalimat(hasil: Dict[str, Any]) -> str:
    """Isi pemberitahuan TANPA angka rupiah (angka hanya di layar berpenyamaran)."""
    baris = []
    for b in hasil["buku"]:
        if b["status"] not in ("kuning", "merah"):
            continue
        sebab = []
        if b["status"] == "merah":
            sebab.append("ada selisih yang belum terjelaskan")
        elif b["terjelaskan"]:
            sebab.append("selisih terjelaskan: " + ", ".join(x["sebab"] for x in b["terjelaskan"]))
        if b["tanpa_pihak"]["jumlah"]:
            sebab.append(f"{b['tanpa_pihak']['jumlah']} baris jurnal tanpa nama pihak")
        if b["per_pihak"]:
            sebab.append(f"{len(b['per_pihak'])} pihak berbeda")
        baris.append(f"{b['label']} ({'merah' if b['status'] == 'merah' else 'kuning'}): {'; '.join(sebab)}.")
    baris.append("Rinciannya di Keuangan › Tutup Buku › Posting Gagal, bagian Cek buku pembantu.")
    return "\n".join(baris)


async def _pt_aktif() -> List[Dict[str, Any]]:
    return [e async for e in db.business_entities.find({"status": {"$nin": ["inactive", "closed", "archived"]}},
                                                        {"_id": 0, "id": 1, "name": 1, "legal_name": 1,
                                                         "short_name": 1})]


async def job_cek_buku_pembantu() -> Dict[str, Any]:
    """JOB harian 00.40 WIB: cek semua PT aktif dan simpan (kuning & merah tampil di panel Posting Gagal); pemegang
    `accounting.view` PT itu diberi tahu hanya bila MERAH (selisih tak terjelaskan) — kuning (terjelaskan / baris tanpa
    pihak, mis. jurnal lama sebelum skrip isi jurnal lama) tidak memicu pemberitahuan harian (putaran 1, tinjauan T7).
    Satu PT gagal diperiksa tidak menghentikan PT lain (dicatat di `gagal`)."""
    import logging
    from services.notification_service import create_addressed
    tidak_cocok: List[str] = []
    gagal: List[str] = []
    created = 0
    pts = await _pt_aktif()
    for e in pts:
        try:
            hasil = await periksa(e["id"])
        except Exception as exc:  # noqa: BLE001 — isolasi per PT (sama dengan INV-SUB-02)
            logging.getLogger("subledger_check").warning("cek buku pembantu %s gagal: %s", e["id"], exc)
            gagal.append(e["id"])
            continue
        if hasil["status"] not in ("kuning", "merah"):
            continue
        tidak_cocok.append(e["id"])
        if hasil["status"] != "merah":
            continue
        nama = e.get("short_name") or e.get("legal_name") or e.get("name") or e["id"]
        notes = await create_addressed(
            permission=("accounting", "view"), notif_type=NOTIF_TYPE, ref=f"subledger_check:{e['id']}",
            title=f"Buku pembantu tidak cocok — {nama}", body=_kalimat(hasil), severity="critical",
            link="posting-failures", entity_id=e["id"], dedupe_scope="day")
        created += len(notes)
    detail = (f"{len(tidak_cocok)} PT buku pembantunya tidak cocok" if tidak_cocok
              else "semua buku pembantu cocok dengan buku besar")
    if gagal:
        detail += f"; {len(gagal)} PT gagal diperiksa"
    return {"scanned": len(pts), "created": created, "tidak_cocok": tidak_cocok, "gagal": gagal, "detail": detail}


async def butir_tutup_buku(entity_id: str, tanggal: str = "") -> Dict[str, Any]:
    """Titik sambung butir tutup buku `buku_pembantu_cocok` (rancangan §6; wilayah G6-A): peringatan, tidak menahan.
    → `{"status": "ok" | "warn", "value": status PT, "detail": kalimat, "rincian": {dinilai_per, buku[]}}`.

    Putaran 1 — `tanggal` (akhir periode yang ditutup) TIDAK dipakai menilai: buku besar dan buku pembantu sama-sama
    dibaca per HARI INI (sumber yang konsisten; lihat `periksa`), dan kalimatnya menyebut itu."""
    hasil = await periksa(entity_id, simpan=False)
    buruk = [b for b in hasil["buku"] if b["status"] in ("kuning", "merah")]
    per = f"per hari ini ({hasil['tanggal']})"
    # Tinjauan akhir G6 (kursi pihak I-3) — angka per buku untuk butir daftar periksa (`closing_checklist`
    # `buku_pembantu_cocok`); disamarkan registri nominal (jenis `tutup_buku` → butir → `cek_buku_pembantu`).
    rincian = {"dinilai_per": hasil["tanggal"],
               "buku": [{k: b[k] for k in ("buku", "label", "status", "saldo_akun", "saldo_pembantu", "selisih",
                                           "tak_terjelaskan")} for b in buruk]}
    if not buruk:
        return {"status": "ok", "value": hasil["status"], "rincian": rincian,
                "detail": f"Semua buku pembantu cocok dengan buku besar {per}."}
    return {"status": "warn", "value": hasil["status"], "rincian": rincian,
            "detail": f"Belum cocok {per}: " + ", ".join(f"{b['label']} ({b['status']})" for b in buruk) + "."}
