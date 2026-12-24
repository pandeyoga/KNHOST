"""G9-A — pengaturan "Penyimpanan foto" (Cloudflare R2) di Integrasi & Audit.

Pengaman yang dijaga di sini: tidak bisa dihidupkan sebelum uji sambungan lulus dengan kunci yang sedang tersimpan; kunci
baru diuji dulu sebelum menggantikan kunci yang dipakai; ganti bucket atau akun hanya bila bucket baru terbukti berisi semua
berkas; kunci tidak bisa dihapus selama ada berkas di Cloudflare. Kunci rahasia tidak pernah ikut di jawaban.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from core_utils import new_id, now_iso
from db import db
from services import berkas_awan, penyimpanan_awan as awan, secret_box
from services.penyimpanan_jenis import JENIS, PETA, SEMUA

KUNCI_MASA_SIMPAN = "ops.deleted_photo_retention_days"
#: Pengaturan dibaca proses lain paling lama `UMUR_CACHE` detik sekali; sesudah ini tidak ada lagi unggahan ke bucket lama.
JEDA_GANTI = 60
_RE_AKUN = re.compile(r"[0-9a-f]{32}")
_RE_BUCKET = re.compile(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]")

SEBAB_UJI = {
    "belum_lengkap": "Isi dulu Account ID, Bucket, Access Key ID, dan Secret Access Key.",
    "rahasia_tidak_terbaca": "Secret Access Key yang tersimpan tidak bisa dibaca lagi. Isi ulang.",
    "NoSuchBucket": "Bucket itu tidak ditemukan di akun Cloudflare ini. Periksa nama bucketnya.",
}
_KODE_KUNCI = {"InvalidAccessKeyId", "SignatureDoesNotMatch", "AccessDenied", "Unauthorized", "401", "403", "Forbidden",
               "InvalidArgument", "ExpiredToken"}


class KesalahanPenyimpanan(ValueError):
    """Permintaan ditolak (kalimat untuk pengguna); `status` = kode HTTP."""

    def __init__(self, pesan: str, status: int = 400):
        super().__init__(pesan)
        self.status = status


def _sebab(exc: awan.PenyimpananTakTerhubung) -> str:
    if exc.kode in SEBAB_UJI:
        return SEBAB_UJI[exc.kode]
    if exc.kode in _KODE_KUNCI:
        return ("Cloudflare menolak kuncinya. Periksa Access Key ID dan Secret Access Key, dan pastikan token boleh membaca "
                "dan menulis bucket ini.")
    return "Cloudflare tidak bisa dihubungi. Periksa Account ID dan sambungan internet server, lalu coba lagi."


async def _simpan(rev: str, isi: Dict[str, Any], oleh: str) -> Dict[str, Any]:
    """Tulis pengaturan bila belum diubah orang lain sejak dibaca (`rev`)."""
    kini = now_iso()
    await db.system_settings.update_one({"scope": awan.SCOPE}, {"$setOnInsert": {
        "id": new_id("set"), "scope": awan.SCOPE, "created_at": kini}}, upsert=True)
    baru = {**isi, "rev": new_id("rev"), "diubah_pada": kini, "diubah_oleh": oleh}
    r = await db.system_settings.update_one(
        {"scope": awan.SCOPE, f"{awan.FIELD}.rev": rev or None},
        {"$set": {**{f"{awan.FIELD}.{k}": v for k, v in baru.items()}, "updated_at": kini}})
    awan.lupakan()
    if not r.matched_count:
        raise KesalahanPenyimpanan("Pengaturan ini baru saja diubah orang lain. Muat ulang halaman lalu coba lagi.", 409)
    return await awan.pengaturan(segar=True)


# ═══ layar ══════════════════════════════════════════════════════════════════════
async def lihat() -> Dict[str, Any]:
    from services.config_resolver import value_of
    cfg = await awan.pengaturan(segar=True)
    r = await berkas_awan.ringkasan()
    pilihan = cfg.get("jenis") if cfg.get("jenis") is not None else list(SEMUA)
    rahasia = cfg.get("secret_access_key") or ""
    terbaca = True
    try:
        secret_box.open(rahasia)
    except secret_box.SecretBoxError:
        terbaca = False
    return {
        "account_id": cfg.get("account_id", ""), "bucket": cfg.get("bucket", ""),
        "access_key_id": cfg.get("access_key_id", ""), "punya_rahasia": bool(rahasia), "rahasia_terbaca": terbaca,
        "pengaman_kunci": secret_box.available(), "lengkap": awan.lengkap(cfg), "aktif": bool(cfg.get("aktif")),
        "pernah_hidup": bool(cfg.get("pernah_hidup")), "teruji_pada": cfg.get("teruji_pada", ""),
        "lama_simpan_hari": int(await value_of(KUNCI_MASA_SIMPAN)),
        "jenis": [{"id": j.id, "nama": j.nama, "dipilih": j.id in pilihan,
                   **(r["per_jenis"].get(j.id) or {})} for j in JENIS],
        "pemindahan": {**r["jumlah"], "berjalan": r["berjalan"], "gagal_jumlah": r["gagal_jumlah"]},
        "gagal": [{**g, "jenis": PETA[g["jenis"]].nama if g["jenis"] in PETA else "Lainnya"} for g in r["gagal"]],
    }


def _periksa_isian(patch: Dict[str, Any]) -> Dict[str, Any]:
    isi = {k: str(patch[k]).strip() for k in ("account_id", "bucket", "access_key_id", "secret_access_key")
           if patch.get(k) is not None}
    if not isi.get("secret_access_key"):
        isi.pop("secret_access_key", None)   # dikosongkan = tidak diubah
    if "account_id" in isi:
        isi["account_id"] = isi["account_id"].lower()
        if not _RE_AKUN.fullmatch(isi["account_id"]):
            raise KesalahanPenyimpanan("Account ID terdiri dari tepat 32 huruf dan angka. Salin dari halaman R2 di Cloudflare.")
    if "bucket" in isi and not _RE_BUCKET.fullmatch(isi["bucket"]):
        raise KesalahanPenyimpanan("Nama bucket 3 sampai 63 karakter: huruf kecil, angka, dan tanda hubung.")
    for k, nama in (("access_key_id", "Access Key ID"), ("secret_access_key", "Secret Access Key")):
        if k in isi and not (isinstance(patch[k], str) and re.fullmatch(r"[\x21-\x7e]{8,256}", isi[k])):
            raise KesalahanPenyimpanan(f"{nama} tidak sah. Salin utuh dari Cloudflare, tanpa spasi.")
    if patch.get("jenis") is not None:
        minta = list(dict.fromkeys(patch["jenis"]))
        if any(j not in PETA for j in minta):
            raise KesalahanPenyimpanan("Jenis foto tidak dikenal. Muat ulang halaman lalu coba lagi.")
        isi["jenis"] = minta
    return isi


async def simpan(patch: Dict[str, Any], oleh: str) -> Dict[str, Any]:
    cfg = await awan.pengaturan(segar=True)
    if patch.get("hapus_kunci"):
        return await _hapus_kunci(cfg, oleh)
    isi = _periksa_isian(patch)
    isi = {k: v for k, v in isi.items() if k == "secret_access_key" or cfg.get(k) != v}
    if not isi:
        raise KesalahanPenyimpanan("Tidak ada yang diubah.")
    pindah_tempat = any(k in isi and cfg.get(k) for k in ("account_id", "bucket"))
    sambungan = any(k in isi for k in ("account_id", "bucket", "access_key_id", "secret_access_key"))
    if "secret_access_key" in isi:
        isi["secret_access_key"] = secret_box.seal(isi["secret_access_key"])
    baru = {**cfg, **isi}
    if sambungan:
        isi["teruji_pada"] = ""
        if pindah_tempat and cfg.get("aktif"):
            raise KesalahanPenyimpanan("Matikan dulu penyimpanan di Cloudflare sebelum mengganti Account ID atau Bucket.", 409)
        if pindah_tempat and cfg.get("pernah_hidup"):
            await _pastikan_isi_ikut(cfg, baru)
        if cfg.get("pernah_hidup"):   # ada berkas yang dibaca dengan kunci ini: kunci baru harus terbukti dulu
            await _uji_atau_tolak(baru)
            isi["teruji_pada"] = now_iso()
    await _simpan(cfg.get("rev", ""), isi, oleh)
    return {"kunci_diganti": "access_key_id" in isi or "secret_access_key" in isi, "bucket": baru.get("bucket", ""),
            "bucket_diganti": pindah_tempat, "jenis": baru.get("jenis")}


async def _hapus_kunci(cfg: Dict[str, Any], oleh: str) -> Dict[str, Any]:
    if cfg.get("aktif"):
        raise KesalahanPenyimpanan("Matikan dulu penyimpanan di Cloudflare sebelum menghapus kuncinya.", 409)
    if cfg.get("pernah_hidup"):
        await _pastikan_tenang(cfg)
        if n := len(await _isi_bucket(cfg, "bucket")):
            raise KesalahanPenyimpanan(f"Kunci belum bisa dihapus: masih ada {n} berkas di Cloudflare yang dibaca dengannya.", 409)
    await _simpan(cfg.get("rev", ""), {"access_key_id": "", "secret_access_key": "", "teruji_pada": "", "pernah_hidup": False},
                  oleh)
    return {"kunci_diganti": True, "bucket": cfg.get("bucket", ""), "bucket_diganti": False, "jenis": cfg.get("jenis")}


async def _pastikan_tenang(cfg: Dict[str, Any]) -> None:
    """Proses lain masih memakai pengaturan lama paling lama setengah menit sesudah dimatikan."""
    batas = (datetime.now(timezone.utc) - timedelta(seconds=JEDA_GANTI)).isoformat()
    if (cfg.get("dimatikan_pada") or "") > batas:
        raise KesalahanPenyimpanan("Penyimpanan di Cloudflare baru saja dimatikan. Tunggu satu menit lalu coba lagi.", 409)
    if await db[berkas_awan.KOLEKSI].find_one({"sewa_sampai": {"$gt": now_iso()}}, {"_id": 1}):
        raise KesalahanPenyimpanan("Masih ada berkas yang sedang diproses. Tunggu sampai selesai lalu coba lagi.", 409)


async def _isi_bucket(cfg: Dict[str, Any], sebutan: str) -> Dict[str, awan.Info]:
    awan.lupakan()
    try:
        return {k: v for k, v in (await awan.daftar(cfg)).items() if not k.startswith("_uji/")}
    except awan.PenyimpananTakTerhubung as exc:
        raise KesalahanPenyimpanan(f"Isi {sebutan} belum bisa diperiksa, jadi belum ada yang diubah. {_sebab(exc)}", 409)


async def _pastikan_isi_ikut(lama: Dict[str, Any], baru: Dict[str, Any]) -> None:
    """Ganti akun/bucket: semua berkas di tempat lama harus sudah ada di tempat baru dengan isi yang sama. Tempat lama
    tidak terbaca (mis. kuncinya sudah dicabut) = catatan aplikasi yang menjadi acuan."""
    await _pastikan_tenang(lama)
    harap: Dict[str, Any] = {}   # path → (ukuran, md5)
    try:
        for k, info in (await _isi_bucket(lama, "bucket lama")).items():
            harap[k] = (info.ukuran, info.etag if _RE_AKUN.fullmatch(info.etag) else "")
    except KesalahanPenyimpanan:
        async for r in db[berkas_awan.KOLEKSI].find({"$or": [
                {"status": {"$in": ["terkirim", "hapus", "menunggu"]}, "di_server": False}, {"status": "dihapus", "ukuran": {"$gt": 0}}]}):
            # G2-D — yang sudah dihapus tinggal di `terhapus/`: salinannya juga harus ikut pindah selama masa simpannya
            kunci = awan.TERHAPUS + r["_id"] if r["status"] == "dihapus" else r["_id"]
            harap[kunci] = (int(r.get("ukuran") or 0), r.get("md5") or "")
        if not harap:
            raise
    if not harap:
        return
    ada, kurang = await _isi_bucket(baru, "bucket baru"), 0
    for k, (ukuran, md5) in harap.items():
        info = ada.get(k)
        try:
            kurang += not info or info.ukuran != ukuran or (bool(md5) and not await awan.sama(baru, k, info, ukuran, md5))
        except awan.PenyimpananTakTerhubung as exc:
            raise KesalahanPenyimpanan("Isi bucket baru belum bisa diperiksa, jadi belum ada yang diubah. " + _sebab(exc), 409)
    if kurang:
        raise KesalahanPenyimpanan(f"Bucket baru belum berisi {kurang} dari {len(harap)} berkas yang ada di bucket sekarang. "
                                   "Salin dulu seluruh isinya di Cloudflare, lalu simpan lagi.", 409)


# ═══ uji sambungan & sakelar ════════════════════════════════════════════════════
async def _uji(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Tulis, baca, salin, lihat daftar, dan hapus satu berkas kecil. Berhenti di langkah pertama yang gagal."""
    awan.lupakan()
    kunci, isi = f"_uji/{new_id('uji')}.txt", b"uji sambungan penyimpanan foto"
    langkah: List[Dict[str, Any]] = []

    async def _baca() -> None:
        if await awan.ambil(cfg, kunci) != isi:
            raise awan.PenyimpananTakTerhubung("isi_berbeda")

    async def _hapus() -> None:
        for k in (kunci, kunci + ".salinan"):
            await awan.buang(cfg, k)
        if await awan.kepala(cfg, kunci, pasti=True):
            raise awan.PenyimpananTakTerhubung("masih_ada")
    for nama, kerja in (("Menyimpan berkas", lambda: awan.taruh(cfg, kunci, isi, "text/plain")), ("Membaca berkas", _baca),
                        ("Menyalin berkas", lambda: awan.salin(cfg, kunci, kunci + ".salinan")), ("Menghapus berkas", _hapus)):
        try:
            await kerja()
        except (awan.PenyimpananTakTerhubung, awan.TidakAda) as exc:
            langkah.append({"nama": nama, "ok": False})
            sebab = _sebab(exc) if isinstance(exc, awan.PenyimpananTakTerhubung) else "Berkas uji tidak ditemukan lagi."
            return {"ok": False, "langkah": langkah, "sebab": sebab}
        langkah.append({"nama": nama, "ok": True})
    return {"ok": True, "langkah": langkah, "sebab": ""}


async def _uji_atau_tolak(cfg: Dict[str, Any]) -> None:
    hasil = await _uji(cfg)
    if not hasil["ok"]:
        raise KesalahanPenyimpanan("Isian baru belum disimpan karena uji sambungannya gagal. " + hasil["sebab"], 409)


async def uji(oleh: str) -> Dict[str, Any]:
    cfg = await awan.pengaturan(segar=True)
    if not awan.lengkap(cfg):
        raise KesalahanPenyimpanan(SEBAB_UJI["belum_lengkap"])
    hasil = await _uji(cfg)
    # Sedang dipakai dan ujinya gagal: tanda lulus lama dibiarkan, unggahan tetap punya cadangan di server.
    if hasil["ok"] or not cfg.get("aktif"):
        await _simpan(cfg.get("rev", ""), {"teruji_pada": now_iso() if hasil["ok"] else ""}, oleh)
    return hasil


async def nyalakan(aktif: bool, oleh: str) -> bool:
    """Hidupkan atau matikan. Mengembalikan True bila keadaannya memang berubah."""
    cfg = await awan.pengaturan(segar=True)
    if bool(cfg.get("aktif")) == aktif:
        return False
    if not aktif:
        await _simpan(cfg.get("rev", ""), {"aktif": False, "dimatikan_pada": now_iso()}, oleh)
        return True
    if not awan.lengkap(cfg):
        raise KesalahanPenyimpanan(SEBAB_UJI["belum_lengkap"])
    if not cfg.get("teruji_pada"):
        raise KesalahanPenyimpanan("Tekan Uji sambungan dulu. Penyimpanan bisa dihidupkan sesudah ujinya lulus.", 409)
    await _simpan(cfg.get("rev", ""), {"aktif": True, "pernah_hidup": True,
                                       "jenis": cfg.get("jenis") if cfg.get("jenis") is not None else list(SEMUA)}, oleh)
    return True


async def _harus_hidup() -> Dict[str, Any]:
    cfg = await awan.pengaturan(segar=True)
    if not cfg.get("aktif"):
        raise KesalahanPenyimpanan("Hidupkan dulu penyimpanan di Cloudflare.", 409)
    return cfg


async def pindahkan() -> int:
    n = await berkas_awan.isi_antrean((await _harus_hidup()).get("jenis") or [])
    berkas_awan.jalankan_di_latar()
    return n


async def kosongkan() -> int:
    n = await berkas_awan.minta_kosongkan((await _harus_hidup()).get("jenis") or [])
    if n:
        berkas_awan.jalankan_di_latar()
    return n


# ═══ tugas penjadwal ════════════════════════════════════════════════════════════
async def tugas_kirim(actor: str = "system") -> Dict[str, Any]:
    r = await berkas_awan.jalankan()
    detail = "Cloudflare belum bisa dihubungi, dicoba lagi pada jadwal berikutnya." if r["putus"] else \
        f"{r['beres']} berkas selesai, {r['gagal']} gagal." if r["beres"] or r["gagal"] else "Tidak ada berkas yang menunggu."
    return {"created": r["beres"], "scanned": r["beres"] + r["gagal"], "detail": detail, "gagal": r["gagal"],
            "semua_gagal": detail if r["putus"] else ""}


async def tugas_buang_terhapus(actor: str = "system") -> Dict[str, Any]:
    from services.config_resolver import value_of
    r = await berkas_awan.bersihkan_terhapus(int(await value_of(KUNCI_MASA_SIMPAN)))
    detail = f"{r['dibuang']} berkas terhapus dibuang, {r['dikembalikan']} dikembalikan."
    if r["tanpa_catatan"]:
        detail += f" {r['tanpa_catatan']} berkas tanpa catatan dibiarkan."
    return {"created": r["dibuang"], "scanned": sum(r.values()), "detail": detail}
