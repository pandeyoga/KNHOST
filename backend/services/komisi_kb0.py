"""G2-B (paket komisi KB-0) — aturan bersama mesin komisi, KPI sales, dan Capaian yang memperbaiki cacat berjalan.

Rencana: `docs/superpowers/plans/2026-11-29-g2-b-komisi-kb0.md`. Sumber: `docs/audit/permintaan-pemilik-2026-11-29/
11_peta_dampak_komisi.md` (D-05, D-09, D-15, D-16, D-26, D-27), keputusan pemilik M2, M26 (b), M28/O0-3, M29, M33.

**Versi aturan per (PT, sales, bulan).** Aturan KB-0 hanya berlaku untuk bulan komisi yang BELUM final. Bulan yang
sudah final dihitung dengan aturan lama (`VERSI_LAMA`, persis mesin sebelum paket ini) kecuali catatan finalisasinya
(`commission_carry_balances.versi_aturan`) menyebut versi lain — angka yang difinalkan sesudah rilis dihitung dengan
aturan KB-0, dan catatannya menyimpan versi itu. Pembaca: `commission_rules.penilai_versi`. Jadi bulan yang sudah
dibayar/diakru tidak pernah berubah karena paket ini (`02_STANDAR.md` §5 D3).

**Uang dibayar klien (D-26, M28/O0-3).** Satu daftar jenis sumber dana (`ar_allocation_service.PAYMENT_KINDS`) di
pengaturan `insentif.jenis_uang_dibayar` (bawaan: tunai/transfer `kas`, titipan yang dipakai `deposit`, titipan bank
`titipan_bank`). Nota kredit, hapus sisa, saldo kredit, dan kasus tidak dihitung. Dibaca mesin komisi, KPI sales, dan
Capaian lewat SATU pembaca per (sales, bulan) — `jenis_bulan`: potret di catatan finalisasi yang berlaku, selain itu nilai
pengaturan pada akhir bulan itu (kunci `bertanggal`). Perubahan pengaturan sesudah akhir bulan tidak mengubah bulan itu
di ketiganya (putaran 2).

**Bulan bayar (D-27, M26 b).** Satu pembaca `bulan_bayar`: bulan tanggal kwitansi (`date`, cadangan `created_at`).
Baris bayar yang dicatat (`recorded_at`) SESUDAH bulan tanggalnya final dihitung di bulan pencatatannya. Bulan yang
beraturan lama tetap memakai pembaca lama (`created_at` lalu `date`).
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, FrozenSet, Iterable, List, Optional, Tuple

VERSI_LAMA = 0
VERSI_KB0 = 1
#: Versi aturan yang dipakai kode ini untuk bulan yang belum final (ditulis ke catatan finalisasi).
VERSI_KINI = VERSI_KB0

KUNCI_JENIS_UANG = "insentif.jenis_uang_dibayar"
#: Perbaikan putaran 1 (b1-C1, b2-C1) — penanda SAAT kode KB-0 pertama menyala di basis data ini (`db.migrations`).
#: Final cadangan R25 (jurnal akrual/gaji tanpa catatan finalisasi) hanya berarti "aturan lama" bila jurnalnya lahir
#: SEBELUM penanda ini; jurnal yang diposting kode KB-0 tidak lagi menurunkan bulan itu ke aturan lama.
RILIS_ID = "kb0:rilis-aturan-komisi"
_RILIS: Dict[str, str] = {}


async def tandai_rilis() -> str:
    """Catat sekali waktu kode KB-0 pertama menyala (dipanggil `bootstrap.run_bootstrap`); → waktu tercatat."""
    from core_utils import now_iso
    from db import db
    await db.migrations.update_one({"id": RILIS_ID}, {"$setOnInsert": {"id": RILIS_ID, "applied_at": now_iso()}},
                                   upsert=True)
    _RILIS.clear()
    return await waktu_rilis()


async def waktu_rilis() -> str:
    """Waktu penanda rilis KB-0 ("" bila kode KB-0 belum pernah menyala di basis data ini — semua final cadangan
    dianggap aturan lama, perilaku yang paling aman untuk skrip baca seperti banding data nyata)."""
    if "at" not in _RILIS:
        from db import db
        doc = await db.migrations.find_one({"id": RILIS_ID}, {"_id": 0, "applied_at": 1}) or {}
        _RILIS["at"] = str(doc.get("applied_at") or "")
    return _RILIS["at"]


def sebelum_rilis(waktu: str, rilis: str) -> bool:
    """Waktu final cadangan `waktu` termasuk sebelum rilis KB-0 (`rilis` kosong = belum pernah rilis → ya)."""
    if not waktu:
        return False
    if not rilis:
        return True
    from services.commission_rules import _sebelum
    return _sebelum(waktu, rilis)


def _bulan(v: Any) -> str:
    from services.analytics_time import to_wib_date
    return (to_wib_date(v) or "")[:7] if v else ""


def _bulan_berikut(b: str) -> str:
    y, m = int(b[:4]), int(b[5:7])
    return f"{y + (m // 12):04d}-{m % 12 + 1:02d}"


def bulan_lama(p: Dict[str, Any]) -> str:
    """Bulan bayar pembaca LAMA mesin & KPI (`created_at` lalu `date`, jam WIB)."""
    return _bulan(p.get("created_at") or p.get("date"))


def bulan_tanggal(p: Dict[str, Any]) -> str:
    """Bulan tanggal kwitansi (`date` lalu `created_at`, jam WIB) — sama dengan fakta pencairan Capaian."""
    return _bulan(p.get("date") or p.get("created_at"))


async def jenis_uang_dibayar(entity_id: Optional[str], bulan: str = "") -> FrozenSet[str]:
    """Jenis sumber dana yang dihitung "dibayar klien" untuk PT itu (pengaturan global → PT). `bulan` (`YYYY-MM`) =
    nilai yang berlaku pada akhir bulan itu 23.59.59 WIB (perbaikan putaran 1, b1-I3: perubahan pengaturan sesudahnya
    tidak mengubah bulan itu); kosong = nilai sekarang."""
    import logging
    from config_registry import require
    from services.config_resolver import nilai_pada
    eid = entity_id if entity_id and entity_id != "all" else ""
    try:
        at = None
        if bulan:
            from services.commission_rules import akhir_bulan_wib
            at = akhir_bulan_wib(bulan)
        v = await nilai_pada(KUNCI_JENIS_UANG, {"entity_id": eid}, at)   # G3-B — pembaca umum kunci bertanggal
    except Exception as exc:  # noqa: BLE001 — cadangan = bawaan registri (02 §2.2), bukan konstanta lain; dicatat
        logging.getLogger("komisi").warning("[komisi] %s PT %s bulan %s tidak terbaca (%s) — memakai bawaan registri",
                                            KUNCI_JENIS_UANG, eid or "-", bulan or "-", exc)
        v = require(KUNCI_JENIS_UANG)["default"]
    return frozenset(str(x) for x in (v or ()))


def dihitung_bayar(p: Dict[str, Any], versi: int, jenis: Iterable[str]) -> bool:
    """Baris `payments[]` ikut "dibayar" untuk komisi/KPI: versi lama = semua baris; KB-0 = jenis di daftar."""
    if versi == VERSI_LAMA:
        return True
    from services.ar_allocation_service import payment_kind
    return payment_kind(p) in jenis


async def jenis_bulan(catatan: Any, ent: Optional[str], bulan: str,
                      cache: Optional[Dict[Tuple[str, str], FrozenSet[str]]] = None) -> FrozenSet[str]:
    """Daftar jenis uang "dibayar klien" satu sales (`catatan` = `commission_rules.CatatanFinal` sales itu, `None` =
    tanpa sales) untuk bulan `bulan` di PT `ent`: potret `jenis_uang` catatan finalisasi yang berlaku (b1-I3), selain itu
    nilai pengaturan pada akhir bulan itu. `cache` = nilai pengaturan per (PT, bulan) yang dibagi satu proses hitung."""
    snap = await catatan.jenis_uang(ent, bulan) if (catatan is not None and bulan) else None
    if snap is not None:
        return frozenset(snap)
    kunci = (ent or "", bulan)
    if cache is None:
        return await jenis_uang_dibayar(ent, bulan)
    if kunci not in cache:
        cache[kunci] = await jenis_uang_dibayar(ent, bulan)
    return cache[kunci]


class JenisUangPerSales:
    """Putaran 2 (D-26 satu daftar) — pembaca `jenis_bulan` untuk banyak sales satu PT (Capaian): catatan finalisasi
    dimuat sekali per sales, nilai pengaturan sekali per bulan. Sama persis dengan yang dipakai mesin & KPI
    (`PembacaBayar.jenis`)."""

    def __init__(self, entity_id: Optional[str]):
        self.entity_id = entity_id
        self._catatan: Dict[str, Any] = {}
        self._atur: Dict[Tuple[str, str], FrozenSet[str]] = {}

    async def __call__(self, sales_id: str, bulan: str) -> FrozenSet[str]:
        cat = None
        if sales_id:
            if sales_id not in self._catatan:
                from services.commission_rules import CatatanFinal
                self._catatan[sales_id] = CatatanFinal(sales_id, self.entity_id)
            cat = self._catatan[sales_id]
        return await jenis_bulan(cat, self.entity_id, bulan, self._atur)


class PembacaBayar:
    """Satu pembaca baris bayar untuk satu proses hitung (sales, PT): bulan bayar, versi aturan bulan itu, dan apakah
    baris itu dihitung. Penilai versi & final dimuat sekali (cache per proses)."""

    def __init__(self, sales_id: str, entity_id: Optional[str]):
        from services.commission_rules import CatatanFinal, penilai_final
        self.catatan = CatatanFinal(sales_id, entity_id)
        self.versi_of: Callable[[str, str], Awaitable[int]] = self.catatan.versi
        self.final_sebelum: Callable[[str, str, str], Awaitable[bool]] = penilai_final(sales_id, entity_id)
        self._jenis: Dict[Tuple[str, str], FrozenSet[str]] = {}

    async def jenis(self, ent: str, bulan: str = "") -> FrozenSet[str]:
        """Daftar jenis uang untuk bulan itu (b1-I3): potret di catatan finalisasi yang berlaku, selain itu nilai
        pengaturan pada akhir bulan itu."""
        kunci = (ent, bulan)
        if kunci not in self._jenis:
            self._jenis[kunci] = await jenis_bulan(self.catatan, ent, bulan)
        return self._jenis[kunci]

    async def bulan(self, p: Dict[str, Any], ent: str) -> str:
        """Bulan komisi baris bayar (lihat docstring modul)."""
        tgl = bulan_tanggal(p)
        rec = p.get("recorded_at")
        if rec and tgl and await self.final_sebelum(ent, tgl, str(rec)):
            # M26 (b) — bertanggal bulan yang sudah final saat dicatat → bulan pertama yang BELUM final saat dicatat
            # (mulai bulan pencatatan; putaran 1 M4: bulan pencatatan bisa sudah final, mis. gaji diposting sebelum akhir
            # bulan)
            m = max(_bulan(rec), tgl)
            for _ in range(12):
                if not await self.final_sebelum(ent, m, str(rec)):
                    break
                m = _bulan_berikut(m)
            return m
        lama = bulan_lama(p)
        if lama and await self.versi_of(ent, lama) == VERSI_LAMA:
            return lama
        if tgl and tgl != lama and await self.versi_of(ent, tgl) == VERSI_LAMA:
            return lama
        return tgl or lama

    async def baca(self, p: Dict[str, Any], ent: str) -> Tuple[str, int, bool]:
        """`(bulan, versi, dihitung)` satu baris bayar."""
        b = await self.bulan(p, ent)
        v = await self.versi_of(ent, b) if b else VERSI_KINI
        return b, v, dihitung_bayar(p, v, await self.jenis(ent, b))


def bulan_dalam(bulan: str, period: Optional[str]) -> bool:
    """`YYYY-MM` termasuk periode mesin (bulan / triwulan / tahun; kosong = semua)."""
    if not period:
        return True
    if not bulan:
        return False
    from services.sales_force_service import _in_period
    return _in_period(f"{bulan}-01", period)


async def bayar_dalam_periode(pembaca: PembacaBayar, payments: List[Dict[str, Any]], ent: str,
                              period: Optional[str]) -> float:
    """Σ baris bayar yang dihitung dan berbulan di `period` (bulan bayar & versi per baris)."""
    total = 0.0
    for p in payments or []:
        b, _v, ikut = await pembaca.baca(p, ent)
        if ikut and bulan_dalam(b, period):
            total += float(p.get("amount", 0) or 0)
    return total


async def bayar_per_versi(pembaca: PembacaBayar, payments: List[Dict[str, Any]], ent: str,
                          period: Optional[str]) -> Dict[int, float]:
    """`{versi: Σ baris bayar dihitung berbulan di period}` — bobot atribusi pesanan mengikuti versi bulan bayarnya."""
    out: Dict[int, float] = {}
    for p in payments or []:
        b, v, ikut = await pembaca.baca(p, ent)
        if ikut and bulan_dalam(b, period):
            out[v] = out.get(v, 0.0) + float(p.get("amount", 0) or 0)
    return out


# ── Penerima komisi (11-D-31, D-08, D-09; izin penanda `commission_earner.receive`) ─────────────────────────────────
#: Pemeriksa izin penanda (sama dengan `permissions_config.G2B_COMMISSION_EARNER`; literal untuk INV-PERM-01).
IZIN_PENERIMA = ("commission_earner", "receive")


def _izin_penerima() -> Tuple[str, str]:
    return IZIN_PENERIMA


def penerima_dari_matriks(matrix: Dict[str, Any], role: Optional[str]) -> bool:
    """Peran memegang izin penerima komisi menurut matriks izin yang sudah dimuat (tanpa kueri)."""
    res, act = _izin_penerima()
    acts = ((matrix or {}).get(role or "") or {}).get(res) or []
    return act in acts or "*" in acts


async def penerima_dibayar(entity_id: str, period: str) -> FrozenSet[str]:
    """Akun yang komisinya BISA dibayar lewat gaji PT itu untuk bulan `period` (11-D-08/D-31): punya karyawan yang
    digaji proses gaji PT·bulan itu (`hr_payroll_service._active_employees` — penugasan berlaku; karyawan keluar di
    bulan keluarnya ikut) DAN perannya penerima komisi. Satu aturan dengan slip (`_commission_for`)."""
    from dependencies import permission_matrix
    from db import db
    from services import hr_payroll_service as hps
    emps = await hps._active_employees(entity_id, period)
    uids = {e.get("user_id") for e in emps if e.get("user_id")}
    if not uids:
        return frozenset()
    matrix = await permission_matrix()
    return frozenset([u["id"] async for u in db.users.find({"id": {"$in": sorted(uids)}}, {"_id": 0, "id": 1, "role": 1})
                      if penerima_dari_matriks(matrix, u.get("role"))])


#: Perbaikan putaran 1 (b2-I1) — alasan komisi mesin TIDAK diakru / tidak dibayar lewat gaji PT·bulan itu.
ALASAN_TIDAK_DIBAYAR = {
    "bukan_penerima": "Peran akun ini bukan penerima komisi penjualan.",
    "tanpa_karyawan": "Akun ini belum ditautkan ke data karyawan, jadi komisinya tidak bisa dibayar lewat gaji.",
    "tidak_digaji_pt": "Akun ini tidak digaji PT ini pada bulan itu, jadi komisinya di PT ini tidak dibayar lewat gaji.",
}


async def alasan_tidak_dibayar(entity_id: str, period: str, user_ids: Iterable[str]) -> Dict[str, str]:
    """`{user_id: kode alasan}` untuk akun yang komisinya di PT·bulan itu TIDAK bisa dibayar lewat gaji (kosong =
    bisa dibayar); satu aturan dengan `penerima_dibayar`."""
    from dependencies import permission_matrix
    from db import db
    ids = sorted({u for u in user_ids if u})
    if not ids:
        return {}
    dibayar = await penerima_dibayar(entity_id, period)
    sisa = [u for u in ids if u not in dibayar]
    if not sisa:
        return {}
    matrix = await permission_matrix()
    role = {u["id"]: u.get("role") async for u in db.users.find({"id": {"$in": sisa}}, {"_id": 0, "id": 1, "role": 1})}
    karyawan = set(await db.hr_employees.distinct("user_id", {"user_id": {"$in": sisa}}))
    out: Dict[str, str] = {}
    for u in sisa:
        if not penerima_dari_matriks(matrix, role.get(u)):
            out[u] = "bukan_penerima"
        elif u not in karyawan:
            out[u] = "tanpa_karyawan"
        else:
            out[u] = "tidak_digaji_pt"
    return out


async def status_penerima(user_id: str, entity_id: Optional[str], period: str) -> Optional[Dict[str, Any]]:
    """Untuk kartu/HP sales (b2-I1): `{dibayar, alasan, pesan}` komisi sales itu di PT·bulan itu; `None` bila PT/periode
    bukan satu PT·satu bulan, atau bulan itu beraturan lama (daftar akrual lama)."""
    if not entity_id or entity_id == "all" or len(str(period or "")) != 7:
        return None
    from services.commission_rules import penilai_versi
    if await penilai_versi(user_id, entity_id)(entity_id, period) == VERSI_LAMA:
        return None
    kode = (await alasan_tidak_dibayar(entity_id, period, [user_id])).get(user_id, "")
    return {"dibayar": not kode, "alasan": kode, "pesan": ALASAN_TIDAK_DIBAYAR.get(kode, "")}


async def penerima_komisi(user: Optional[Dict[str, Any]]) -> bool:
    """Akun ini penerima komisi penjualan (`commission_earner.receive`) — satu penentu "berkomisi"."""
    if not user:
        return False
    from dependencies import has_permission
    res, act = _izin_penerima()
    return await has_permission(user, res, act)


# ── Satu pemilik angka (11-D-05, D-09, M2, M33) ─────────────────────────────────────────────────────────────────────
class Atribusi:
    """Porsi sales `sales_id` atas pesanan menurut dua versi aturan:

    * `lama(o)` — mesin sebelum KB-0: anggota `sales_team` → `split_pct`; tanpa tim → 1 bila toko pesanan milik sales
      ini PADA TANGGAL pesanan (`milik_saat_pesanan`), selain itu 0;
    * `kb0(o)` — SATU pemilik angka = `incentive_facts.attribution` (potret `sales_attribution` saat pesanan dibuat;
      pesanan lama tanpa potret: tim → sales pesanan → pembuat berkategori sales → pemilik toko pada tanggal pesanan),
      sama dengan Capaian. Walk-in tanpa sales penerima komisi = "Tanpa sales" (tidak berkomisi, tidak masuk omzet siapa
      pun).
    PLG-T8 (KP-2) — `await muat(orders)` WAJIB dipanggil sebelum menilai: memuat pemilik toko pada tanggal tiap pesanan
    (`atribusi_sales.pemilik_tanggal_pesanan`), sehingga pindah toko tidak memindahkan angka lama. Pesanan yang tidak
    termuat (pelanggan tidak ada) memakai pemilik sekarang (`cust_ids` = toko yang KINI dipegang sales ini). Pelanggan &
    pembuat dimuat sekali per proses hitung."""

    def __init__(self, sales_id: str, cust_ids: Iterable[str]):
        self.sales_id = sales_id
        self.cust_ids = set(cust_ids)
        self._cust: Dict[str, Dict[str, Any]] = {}
        self._users: Dict[str, Dict[str, Any]] = {}
        self._pemilik: Dict[str, str] = {}

    async def muat(self, orders: Iterable[Dict[str, Any]]) -> None:
        """Isi peta `order_id` → pemilik toko pada tanggal pesanan (pesanan yang sudah termuat tidak dimuat ulang)."""
        from services.atribusi_sales import pemilik_tanggal_pesanan
        baru = [o for o in orders if (o.get("id") or "") not in self._pemilik]
        if baru:
            self._pemilik.update(await pemilik_tanggal_pesanan(baru))

    def milik_saat_pesanan(self, o: Dict[str, Any]) -> bool:
        """Toko pesanan dipegang sales ini pada tanggal pesanan (tidak termuat → pemilik sekarang, `cust_ids`). PLG-T12 —
        pesanan hasil gabung: toko asal (`atribusi_sales.pelanggan_asal`)."""
        from services.atribusi_sales import pelanggan_asal
        oid = o.get("id") or ""
        if oid in self._pemilik:
            return self._pemilik[oid] == self.sales_id
        return pelanggan_asal(o) in self.cust_ids

    def lama(self, o: Dict[str, Any]) -> float:
        team = o.get("sales_team") or []
        if team:
            m = next((m for m in team if m.get("sales_id") == self.sales_id), None)
            return float(m.get("split_pct", 0) or 0) / 100.0 if m else 0.0
        return 1.0 if self.milik_saat_pesanan(o) else 0.0

    async def kb0(self, o: Dict[str, Any]) -> float:
        if o.get("replacement_for_return"):
            return 0.0   # 11-D-16 / M29 a — pesanan pengganti retur tukar tidak berkomisi (barang tukar dibayar sekali)
        from services.analytics_facts import snapshot_attribution
        snap = snapshot_attribution(o)
        if not snap:
            from services.atribusi_sales import pelanggan_asal
            from services.incentive_facts import attribution
            cid = pelanggan_asal(o)   # PLG-T12 — pesanan hasil gabung: pemilik toko asal
            owner_at = self._pemilik.get(o.get("id") or "")   # PLG-T8 — None = belum/tidak termuat → pemilik kini
            if not o.get("sales_team") and not o.get("sales_id"):   # aturan sampai pembuat / pemilik pelanggan
                from db import db
                uid = o.get("created_by") or ""
                if owner_at is None and cid not in self._cust:
                    self._cust[cid] = await db.customers.find_one({"id": cid}, {"_id": 0, "assigned_sales_id": 1}) or {}
                if uid and uid not in self._users:
                    self._users[uid] = await db.users.find_one({"id": uid}, {"_id": 0, "id": 1, "role": 1}) or {}
            snap = attribution(o, self._cust.get(cid) or {}, self._users, owner_at)
        return sum(sp for sid, sp in snap if sid == self.sales_id)

    async def bobot(self, o: Dict[str, Any]) -> Dict[int, float]:
        return {VERSI_LAMA: self.lama(o), VERSI_KB0: await self.kb0(o)}


def filter_pesanan_sales(sales_id: str, cust_ids: Iterable[str]) -> Dict[str, Any]:
    """Klausa pesanan yang MUNGKIN milik sales ini menurut salah satu versi aturan (pelanggannya, tim, potret, sales
    pesanan); porsinya ditentukan `Atribusi`. PLG-T12 — termasuk pesanan yang pindah karena gabung dari toko itu
    (`merged_from_customer_id`)."""
    return {"$or": [{"customer_id": {"$in": list(cust_ids)}}, {"merged_from_customer_id": {"$in": list(cust_ids)}},
                    {"sales_team.sales_id": sales_id},
                    {"sales_attribution.sales_id": sales_id}, {"sales_id": sales_id}]}


def saring_periode(period: Optional[str], *peristiwa: Dict[str, Any]) -> Dict[str, Any]:
    """G5-D — penyempit kueri pesanan untuk hitungan SATU periode (bulan/triwulan/tahun): pesanan yang dibuat atau punya
    baris bayar di sekitar periode itu, atau yang cocok salah satu klausa `peristiwa`. Pesanan lain tidak mungkin
    menyumbang angka periode itu; dulu seluruh riwayat dimuat (puluhan ribu pesanan utuh) untuk satu bulan.
    Longgar dengan sengaja — bulan tetap diputuskan pembaca bulan (`_in_period`, `PembacaBayar`): dua hari untuk beda
    zona waktu; dua bulan ke belakang untuk `recorded_at` (uang yang dicatat saat bulannya sudah final digeser ke bulan
    berikutnya). Periode kosong/tak dikenal = tanpa penyempit."""
    from datetime import date, timedelta
    from services.commission_rules import bulan_awal_periode, bulan_periode
    awal = bulan_awal_periode(period)
    if not awal:
        return {}
    akhir = _bulan_berikut((bulan_periode(period) or [awal])[-1])
    mulai = date.fromisoformat(f"{awal}-01")
    sampai = (date.fromisoformat(f"{akhir}-01") + timedelta(days=2)).isoformat()
    dekat = {"$gte": (mulai - timedelta(days=2)).isoformat(), "$lt": sampai}
    dicatat = {"$gte": (mulai - timedelta(days=62)).isoformat(), "$lt": sampai}
    return {"$or": [{"created_at": dekat},
                    *({"payments": {"$elemMatch": {k: v}}} for k, v in (("date", dekat), ("created_at", dekat), ("recorded_at", dicatat))),
                    *peristiwa]}


async def kueri_pesanan_sales(sales_id: str, cust_ids: Iterable[str]) -> Dict[str, Any]:
    """PLG-T8 (KP-2) — `filter_pesanan_sales` dengan toko yang kini dipegang (`cust_ids`) DITAMBAH toko yang PERNAH
    dipegang sales ini (riwayat pemilik): pesanan lama tanpa potret pada toko yang sudah pindah tetap terbaca untuk
    sales lamanya. Porsinya tetap ditentukan `Atribusi` (sales baru mendapat 0 atas pesanan lama itu)."""
    from services.atribusi_sales import pelanggan_pernah_dipegang
    return filter_pesanan_sales(sales_id, sorted(set(cust_ids) | await pelanggan_pernah_dipegang(sales_id)))
