"""Menyalakan aplikasi KNHOST utuh (server.app + bootstrap) di atas MongoDB tiruan dalam memori.

Salinan `docs/audit/konfigurasi-peran-2026-11-13/bukti/boot_app.py` untuk `backend/tests_mem/` (unit PK-02).
Arsip audit tidak diubah. Tidak menyentuh database nyata dan tidak mengubah kode aplikasi.

Batas: mongomock tidak mendukung indeks unik parsial, balapan, maupun transaksi, sehingga keunikan
dan perilaku bersamaan TIDAK teruji di sini.
"""
import os
import sys
from pathlib import Path

os.environ["MONGO_URL"] = "mongodb://127.0.0.1:1/tidak-dipakai"
os.environ["DB_NAME"] = "uji_mem"
os.environ.setdefault("CORS_ORIGINS", "http://localhost:3000")
os.environ["KN_DISABLE_SCHEDULER"] = "1"
# `backend/.env` milik pengembang dibaca aplikasi (load_dotenv tidak menimpa yang sudah ada). Kunci nilai yang mengubah
# seed supaya hasil uji sama di semua mesin: tanpa data demo = 4 akun seed bersandi acak.
os.environ["KN_DEMO_DATA"] = "false"
# KODE perbaikan (pembersihan produksi 22 Des) — data contoh bisnis (gudang, produk, stok, pelanggan, pemasok, kas, PR,
# karyawan & kehadiran contoh) kini hanya disemai mode demo. Uji di folder ini memakai data itu sebagai fixture: setelan
# KHUSUS kerangka uji ini (`bootstrap._fixture_uji_on`, hanya berlaku di database tiruan) menjaga seed lama tetap ada.
os.environ["KN_SEED_FIXTURE_UJI"] = "true"
os.environ.pop("KN_INITIAL_PASSWORD", None)
# Perbaikan G4 (M-3) — berkas unggahan uji (lampiran tagihan, bukti, arsip) ke folder sementara, bukan `backend/uploads`
# repo (dulu uji tanpa pengalih modul — mis. lampiran tagihan biaya G4-C — meninggalkan berkas yang ikut ter-commit).
# Modul yang mengalihkan `storage_service.STORAGE_DIR` sendiri (pola PK-24) tetap berlaku.
import tempfile  # noqa: E402

os.environ["LOCAL_STORAGE_DIR"] = tempfile.mkdtemp(prefix="kn_tests_mem_unggahan_")
BACKEND = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)

import motor.motor_asyncio as _m  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

_m.AsyncIOMotorClient = AsyncMongoMockClient

# mongomock menolak sebagian indeks unik parsial. Bila pembuatan indeks gagal, indeks dibuat ulang
# tanpa sifat unik supaya proses awal aplikasi selesai; daftar yang dilewati ada di SKIPPED_INDEXES.
import mongomock.collection as _mc  # noqa: E402

_orig_ci = _mc.Collection.create_index
SKIPPED_INDEXES = []


def _safe_ci(self, key_or_list, *a, **kw):
    try:
        return _orig_ci(self, key_or_list, *a, **kw)
    except Exception as exc:  # noqa: BLE001
        SKIPPED_INDEXES.append((self.name, str(key_or_list)[:80], type(exc).__name__))
        kw2 = {k: v for k, v in kw.items() if k not in ("unique", "partialFilterExpression", "sparse")}
        try:
            return _orig_ci(self, key_or_list, *a, **kw2)
        except Exception:  # noqa: BLE001
            return None


_mc.Collection.create_index = _safe_ci

# mongomock: `find_one_and_update(..., return_document=AFTER)` menerapkan pembaruan lalu mencari ulang dengan
# saringan semula; bila pembaruan membuat saringan tidak cocok lagi (pola klaim: `saga_lock` belum ada → diisi),
# hasilnya None padahal dokumen sudah berubah. MongoDB asli mengembalikan dokumen sesudah pembaruan. Tambalan ini
# menyamakan perilakunya supaya alur ber-klaim (`services/atomic_claim.py`) bisa diuji di sini.
from pymongo import ReturnDocument as _RD  # noqa: E402

_orig_fou = _mc.Collection.find_one_and_update


def _fou(self, filter, update, projection=None, sort=None, upsert=False,
         return_document=_RD.BEFORE, **kw):
    if return_document == _RD.AFTER and not upsert:
        before = _orig_fou(self, filter, update, projection={"_id": 1}, sort=sort, upsert=False,
                           return_document=_RD.BEFORE, **kw)
        if before is None:
            return None
        return self.find_one({"_id": before["_id"]}, projection)
    return _orig_fou(self, filter, update, projection=projection, sort=sort, upsert=upsert,
                     return_document=return_document, **kw)


_mc.Collection.find_one_and_update = _fou


# `server.lifespan` menutup klien di akhir; fixture `aplikasi` memasukinya ulang tiap modul uji, jadi penutupan
# klien tiruan dibuat tanpa efek (datanya dihapus fixture, bukan oleh close()).
AsyncMongoMockClient.close = lambda self, *a, **k: None


# PK-15 — operator `$round` (dipakai pencocokan mutasi bank, `bank_recon_service._link`, dalam pembaruan ber-pipeline)
# belum dikenal database tiruan ("Unrecognized expression '$round'"). Ditambal dengan arti yang sama seperti MongoDB:
# `{"$round": [angka, tempat_desimal]}`, null tetap null.
import mongomock.aggregate as _agg  # noqa: E402

_agg.arithmetic_operators.add("$round")
_orig_arith = _agg._Parser._handle_arithmetic_operator


def _arith(self, operator, values):
    if operator == "$round":
        vals = values if isinstance(values, (list, tuple)) else [values]
        number = self.parse(vals[0])
        place = int(self.parse(vals[1])) if len(vals) > 1 else 0
        return None if number is None else round(number, place)
    return _orig_arith(self, operator, values)


_agg._Parser._handle_arithmetic_operator = _arith

# G5-B — `{"$literal": x}` di dalam larik (`$concatArrays: [..., [{"$literal": x}]]`) disimpan mentah oleh database tiruan, jadi
# roll yang dilepas sebagian kehilangan reservasi potongnya dan pesanannya tampak kekurangan. MongoDB asli menyimpan x.
_orig_parse = _agg._Parser._parse_basic_expression


def _parse_larik(self, expression):
    if isinstance(expression, list):
        return [x["$literal"] if isinstance(x, dict) and list(x) == ["$literal"] else x for x in expression]
    return _orig_parse(self, expression)


_agg._Parser._parse_basic_expression = _parse_larik

# G5-B — `array_filters` (`length_reservations.$[r].status`) belum ada di database tiruan: penandanya diganti nomor unsur yang
# cocok sebelum ditulis, semua unsur yang cocok seperti di MongoDB.
from mongomock.filtering import filter_applies as _cocok  # noqa: E402

_orig_satu = _mc.Collection.update_one


def _jalur_unsur(doc, bagian, saring, awal=()):
    if not bagian:
        return [".".join(awal)]
    isi, b = doc, bagian[0]
    if not b.startswith("$["):
        isi = isi[int(b)] if isinstance(isi, list) else (isi or {}).get(b)
        return _jalur_unsur(isi, bagian[1:], saring, (*awal, b))
    syarat = {k.split(".", 1)[1]: v for f in saring for k, v in f.items() if k.split(".", 1)[0] == b[2:-1]}
    return [j for i, x in enumerate(isi or []) if _cocok(syarat, x) for j in _jalur_unsur(x, bagian[1:], saring, (*awal, str(i)))]


def _satu(self, filter, update, upsert=False, bypass_document_validation=False, collation=None, array_filters=None, **kw):
    if array_filters and isinstance(update, dict):
        doc = self.find_one(filter)
        if doc is not None:
            update = {op: {j: v for k, v in isi.items() for j in _jalur_unsur(doc, k.split("."), array_filters)} for op, isi in update.items()}
            update = {op: isi for op, isi in update.items() if isi} or {"$unset": {"_tanpa_unsur": ""}}
            filter = {"$and": [{"_id": doc["_id"]}, filter]}
        array_filters = None
    return _orig_satu(self, filter, update, upsert=upsert, bypass_document_validation=bypass_document_validation, collation=collation,
                      array_filters=array_filters, **kw)


_mc.Collection.update_one = _satu
