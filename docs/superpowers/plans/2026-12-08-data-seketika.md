# Data seketika tanpa muat ulang (tahap 1) — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> Satu tugas = satu commit `[DS-Tn] …` (bahasa Indonesia, diakhiri baris atribusi).

**Goal:** Perubahan yang dibuat satu orang tampil di layar tahap 1 orang lain (ERP web desktop/HP dan handheld C5) dalam
≤ 2 detik, tanpa muat ulang. Data tetap diambil lewat API biasa.

**Architecture:** Middleware ASGI memancarkan sinyal "data berubah" (tanpa data bisnis) setelah setiap tulisan 2xx di
`/api/`. Sinyal itu membawa topik dari path ditambah tabel dampak, dan PT pemilik yang ditentukan berlapis (tanda eksplisit
→ badan jawaban → entitas aktif → sinyal umum). Hub dalam proses (satu uvicorn) menggabungkan sinyal 250 ms, menyaringnya
per PT, lalu mengalirkannya lewat SSE: `/api/live` untuk web (satu koneksi per peramban, tab pemimpin) dan
`/api/handheld/live` untuk C5. Layar menerima sinyal lewat `useLive`/`usePagedList({live})` lalu memuat ulang diam-diam.
Polling lama tetap ada sebagai cadangan.

**Tech Stack:** FastAPI + Motor, `StreamingResponse`, pytest `backend/tests_mem` (mongomock) + `backend/tests` (HTTP ke
dev), React 19 + Jest (craco), Android Java tanpa AndroidX (uji host JDK `test-host.ps1`), Playwright (`kn-uji-pw:1`).

**Spec:** `docs/superpowers/specs/2026-12-08-data-seketika-design.md` (disetujui pemilik 8 Des 2026). Baca bersama.

## Cakupan 1a dan 1b (pemilik, 8 Des 2026: "ya satu a kerjakan")

- **1a — dikerjakan sekarang:**
  - Task 0–4;
  - Task 5, kecuali Step 1 alur a–e dan Step 4 (pindah ke 1b);
  - Task 6–9;
  - Task 12–13;
  - Task 14, kecuali Step 1 langkah 1–2 (SO dan persetujuan);
  - Task 15.

  Step 4b Task 5 hanya menelusuri job atau task latar yang mengubah data **gudang** (transfer, putaway, outbound,
  opname, inventori).
- **1b — setelah 1a terbukti (termasuk di produksi):**
  - Task 10 dan 11;
  - Task 5 Step 1 alur a–e + Step 4, dan Step 4b untuk SO, pengiriman, persetujuan, dan antar-PT;
  - Task 14 Step 1 langkah 1–2;
  - Task 15 ulang.
- Selama 1b belum dikerjakan, sinyal untuk layar SO, pengiriman, dan persetujuan tetap terkirim (middleware mencakup
  semua endpoint), tetapi layarnya belum mendengarkan. Layar itu tetap bekerja seperti sekarang.

## Global Constraints

- Target: perubahan tampil di layar lain **≤ 2 dtk (p95)** tanpa tindakan pengguna.
- Angka (konstanta bernama, satu tempat per sisi, bukan pengaturan):
  - gabung sinyal server 250 ms; jeda gabung klien 600 ms;
  - detak 20 dtk; klien putus bila 45 dtk tanpa byte; hitung ulang cakupan 60 dtk;
  - jeda sambung ulang 1, 2, 5, 10, 30 dtk ±20 %;
  - antrean per koneksi 100; penyangga cincin 500; `ids` maks. 50 (lebih → `[]`); badan jawaban dibaca ≤ 256 KB;
  - sorot baris baru 3 dtk; polling cadangan saat tersambung 5 menit.
- Header jawaban SSE: `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`.
- Bentuk event persis spec §5.1:
  - `event: change` + `id: <seq>` + `data: {"seq","topics","entity_ids","exact","ids","actor","origin","kind","at"}`;
  - `event: hello` dengan `data: {"seq", "resync", "heartbeat_s"}`;
  - detak = baris komentar `: ping`;
  - `event: bye` dengan `data: {"reason": "auth"|"disabled"|"restart"}`.
- Saklar mati: env `KN_LIVE=0`. Bawaannya menyala.
- Teks layar persis:
  - penanda: `Langsung` / `Menyambung ulang…`;
  - banner: `Dokumen ini baru diubah oleh {nama}. Muat ulang untuk melihat versi terbaru.`;
  - tombol: `Muat ulang`.
- Jangan ubah `deploy/docker-compose.yml`, `deploy/Dockerfile.*`, `deploy/nginx-web.conf`, `/api/ws/track` (Live Map),
  layar RFID, atau logika gate. **Perluasan 9 Des (spec §13, Task 16–19):** layar RFID boleh diubah; logika keputusan
  gate tetap dilarang — di kode gate hanya boleh menambah `bus.publish(...)` sinkron pada kejadian.
- Berkas React ≤ 500 baris, Python ≤ 800 baris. Berkas yang sudah di atas batas hanya boleh mendapat baris pemasangan
  (impor + satu panggilan); logikanya di berkas baru. `frontend/src/App.js` sekarang 498 baris, jadi maksimal +2 baris.
- Line ending LF. Berkas sumber diedit dengan Edit/Write atau skrip `.py`, bukan `Set-Content` PowerShell atau heredoc
  ber-escape.
- Commit hanya berkas sendiri. Cek `git status` sebelum mulai dan sebelum commit.
- Produksi (deploy, cek `.env` VPS, ubah proxy) = **titik henti**: izin pemilik per tindakan.
- Uji hemat (`docs/blueprint/03_LINGKUNGAN_UJI.md` §6): uji terarah per tugas, suite penuh sekali di Task 14.

### Cara menjalankan uji

```bash
# tests_mem — kontainer uji sementara (jangan bind-mount kode Windows; lihat docs/LOCAL_DEV.md)
docker create --name kn-ds-uji --memory 3g --entrypoint sleep kn-dev-backend infinity && docker start kn-ds-uji
docker exec kn-ds-uji pip install -q -r /app/backend/tests_mem/requirements.txt   # sekali, setelah salin pertama
tar -cf - --exclude=node_modules --exclude=.git backend | docker cp - kn-ds-uji:/app     # tiap kali sebelum menguji
docker exec -w /app kn-ds-uji python -m pytest backend/tests_mem/<berkas> -n 0 -q
# backend/tests — HTTP ke backend dev (restart dulu: --reload tidak menangkap perubahan dari Windows)
docker compose -f docker-compose.dev.yml restart backend
docker compose -f docker-compose.dev.yml exec backend python -m pytest tests/<berkas> -n 0 -q
# jest
docker compose -f docker-compose.dev.yml exec frontend yarn test --watchAll=false <pola>
# handheld (PowerShell)
powershell -File middleware\c72-app\test-host.ps1 -ToolRoot C:\Users\abc\android-build
powershell -File middleware\c72-app\build-debug.ps1 -ToolRoot C:\Users\abc\android-build -Lint
```

## Review Focus

1. **Sapuan rute yang membuka setiap GET** (`tests_mem/sapuan_izin.py`, uji PRT8). Kalau stream SSE tidak dikecualikan,
   sapuan menggantung selamanya. Harapan: kedua rute live dilewati dan sapuan tetap selesai. Diuji di Task 4.
2. **Ganti akun atau keluar di peramban yang sama** saat tab pemimpin tersambung. Harapan: stream lama ditutup, stream
   baru memakai token baru, dan tab lain tidak menerima sinyal akun lama. Diuji di Task 6.
3. **Backend restart** (deploy atau `--reload`) membuat semua klien putus bersamaan. Harapan: sambung ulang tersebar
   (jitter), `hello resync` memicu satu muat ulang per layar, dan tidak ada badai. Diuji di Task 6 (rentang jitter) dan
   Task 14 (dua sesi).
4. **Laptop tidur atau layar HP mati**: stream mati diam-diam tanpa FIN. Harapan: putus terdeteksi ≤ 45 dtk, lalu
   sambung ulang dan muat ulang. Diuji di Task 6 dan Task 12.
5. **Pengguna di halaman 3 dengan pencarian aktif** saat baris baru masuk. Harapan: halaman, saringan, dan gulir tetap,
   tanpa spinner, dan kalau muat ulang diam gagal, isi lama tetap tampil. Diuji di Task 7.

---

### Task 0: Prasyarat — commit pekerjaan handheld 7 Des, spec, dan rencana

**Files:** perubahan belum di-commit milik sesi ini (`git status`):
- `backend/routers/handheld.py`, `backend/services/handheld_{sync,tags,tasks}.py`, `backend/services/handheld_presence.py`,
  `backend/tests/test_prep_g_handheld.py`;
- `middleware/c72-app/...` (13 berkas Java/uji/dok) dan `middleware/c72-app/docs/04_ANALISIS_USABILITAS_2026-12-07.md`;
- spec + rencana ini.
- **Bukan milik sesi ini, jangan di-commit:** `backend/scripts/latih_keuangan/f_sdm.py`,
  `backend/scripts/seed_demo_transaksi_kn.py`, `docs/reviews/2026-11-13/hasil/bukti/**`, `docs/pelatihan/**`
  (`KARTU_PESERTA_VPS.txt` berisi sandi).

- [ ] **Step 1:** Bila C5 tersambung (`C:\platform-tools\adb.exe devices` memuat `HC500DA261000114`), uji alur
  `middleware/c72-app/docs/04_ANALISIS_USABILITAS_2026-12-07.md` §G:
  - cek muat SO-UJI-HH-01: roll asing merah + bunyi, Ulangi pindai, selesai TIDAK BERSIH, Ulang cek muat;
  - terima transfer dengan kartu rak;
  - label "sedang dikerjakan".

  Bila tidak tersambung: **tanya pemilik** boleh commit tanpa uji alat.
- [ ] **Step 2:** `git add` hanya berkas di atas, lalu commit:
  `[DS-T0] Handheld keputusan 7 Des: cek muat ketat, rak terima transfer wajib, label sedang dikerjakan + spec/rencana data seketika`.
- [ ] **Step 3:** Bersihkan data uji UJI_HH:
  `docker exec -w /app/backend kn-dev-backend-1 python /app/scripts/uji_seketika/seed_cekmuat_uji.py clean`
  (skrip dipindah dari scratchpad ke repo 9 Des; ditunda ke sesudah uji C5 Task 13 — putusan 1).

---

## Bagian 1 — Backend

### Task 1: Hub sinyal `live_bus`

**Files:**
- Create: `backend/services/live_bus.py`
- Test: `backend/tests_mem/test_DS1_live_bus.py`

**Interfaces:**
- Produces:
  - `HEARTBEAT_S=20`, `COALESCE_S=0.25`, `QUEUE_MAX=100`, `RING_MAX=500`, `IDS_MAX=50`, `REAUTH_S=60`;
  - `@dataclass Subscriber(sid: str, user_id: str, entities: Set[str], kind: str, topics: Optional[Set[str]],
    queue: asyncio.Queue, closed_reason: Optional[str] = None)`;
  - `class LiveBus` dengan metode:
    - `subscribe(user_id: str, entities: Iterable[str], kind: str = "web", topics: Optional[Iterable[str]] = None) -> Subscriber`;
    - `unsubscribe(sub) -> None`;
    - `set_scope(sub, entities) -> None`;
    - `publish(topics, *, entity_ids=(), exact=True, generic_scope=None, ids=(), actor=None, origin="", kind="",
      user_ids=(), rule=0) -> None` (sinkron; menjadwalkan flush 250 ms);
    - `async flush() -> None`;
    - `since(seq: int) -> Optional[List[dict]]` (`None` = di luar penyangga);
    - properti `last_seq: int`;
    - `async close_all(reason: str) -> None`;
    - `stats() -> dict` (kunci `connections`, `by_kind`, `signals_per_min`, `overflow`, `rules`);
  - singleton `bus = LiveBus()`.

- [ ] **Step 1: Tulis uji yang gagal.** Satu `LiveBus()` baru per uji. Pembantu `_ambil(sub)` mengosongkan
  `sub.queue` menjadi list.

```python
async def test_tepat_hanya_ke_pt_pemilik():
    b = LiveBus(); a = b.subscribe("u1", ["ent_ksc"]); k = b.subscribe("u2", ["ent_kanda"])
    b.publish(["sales-orders"], entity_ids=["ent_kanda"], ids=["so_1"], actor={"id": "u9", "name": "Hendra"}, rule=3)
    await b.flush()
    assert _ambil(a) == []
    [ev] = _ambil(k)
    assert ev["exact"] is True and ev["ids"] == ["so_1"] and ev["actor"]["name"] == "Hendra" and ev["entity_ids"] == ["ent_kanda"]

async def test_umum_dibersihkan_dan_dibatasi_cakupan_pelaku():
    b = LiveBus(); a = b.subscribe("u1", ["ent_ksc"]); c = b.subscribe("u3", ["ent_lain"])
    b.publish(["rfid"], exact=False, generic_scope=["ent_ksc", "ent_kanda"], ids=["x"], actor={"id": "u9", "name": "H"}, origin="tab_1")
    await b.flush()
    [ev] = _ambil(a)
    assert ev["exact"] is False and ev["ids"] == [] and ev["actor"] is None and ev["origin"] == "" and ev["entity_ids"] == []
    assert _ambil(c) == []
    b.publish(["rfid"], exact=False, generic_scope=None); await b.flush()
    assert len(_ambil(a)) == 1 and len(_ambil(c)) == 1          # mesin tanpa pelaku → semua

async def test_user_ids_dan_topik_pelanggan(): ...
    # publish(["notifications"], entity_ids=["ent_ksc"], user_ids=["u1"]) → hanya u1;
    # subscribe(..., topics=["outbound"]) tidak menerima ["sales-orders"] tetapi menerima ["outbound","wms"]

async def test_gabung_250ms():
    # 3× publish kunci sama (topik, entity_ids, exact, user_ids, kind) ids so_1/so_2/so_1 → flush → 1 event ids ["so_1","so_2"];
    # entitas berbeda → 2 event; versi waktu nyata: publish lalu asyncio.sleep(0.3) tanpa flush → 1 event
    # origin berbeda dalam satu gabungan → origin ""

async def test_ids_lebih_dari_50_menjadi_kosong(): ...   # 60 ids → ids == []
async def test_antrean_penuh_menandai_restart():  ...    # QUEUE_MAX+1 event → sub.closed_reason == "restart", stats()["overflow"] == 1
async def test_since_dalam_dan_luar_penyangga(): ...     # since(last_seq-2) → 2 event; setelah RING_MAX+5 event, since(1) is None
async def test_stats_menghitung_aturan(): ...            # publish rule=1,2,4 → stats()["rules"] == {"1":1,"2":1,"3":0,"4":1}
```

- [ ] **Step 2:** Jalankan `test_DS1_live_bus.py` → semua GAGAL (`ModuleNotFoundError: services.live_bus`).
- [ ] **Step 3:** Implementasikan `services/live_bus.py`.
  - Kunci gabung: `(tuple(sorted(topics)), tuple(sorted(entity_ids)), exact, tuple(sorted(user_ids)), kind)`.
  - Flush dijadwalkan dengan `loop.call_later(COALESCE_S, …)`, sekali per kunci.
  - `seq` dinaikkan saat flush.
  - Event disimpan ke `collections.deque(maxlen=RING_MAX)` **sebelum** dibersihkan per pelanggan.
  - `put_nowait`; `QueueFull` → `closed_reason="restart"`.
  - `signals_per_min` dari deque cap waktu 60 dtk.
- [ ] **Step 4:** Jalankan lagi → semua LULUS.
- [ ] **Step 5:** Commit `[DS-T1] Hub sinyal data seketika: saring per PT, gabung 250 ms, penyangga 500`.

### Task 2: Peta topik dan wadah konteks permintaan

**Files:**
- Create: `backend/services/live_topics.py`, `backend/live_context.py`
- Modify: `backend/request_context.py` (`set_active_entity`, `set_actor`: juga isi wadah)
- Test: `backend/tests_mem/test_DS2_live_topics.py`

**Interfaces:**
- Produces:
  - `live_topics.excluded(path: str) -> bool`;
  - `topics_for(path: str) -> List[str]`;
  - `ids_from_path(path: str) -> List[str]`;
  - `own_only(path: str) -> bool` (benar untuk `/api/notifications`);
  - `live_context.begin() -> Tuple[Token, dict]`, `end(token) -> None`, `current() -> Optional[dict]`;
  - `note_actor(user: dict) -> None`, `note_entity(entity_id: str) -> None`;
  - `mark(*, entity_ids=(), ids=(), kind="", topics=()) -> None` (menambah; tanpa wadah = no-op);
  - kunci wadah: `actor`, `active_entity`, `entity_ids`, `ids`, `kind`, `topics`.

- [ ] **Step 1: Tulis uji yang gagal.**

```python
def test_topik_dasar_dan_dampak():
    assert topics_for("/api/sales-orders/so_0123456789ab/confirm")[:1] == ["sales-orders"]
    assert {"approvals", "wms", "deliveries"} <= set(topics_for("/api/sales-orders"))
    assert {"wms", "outbound", "transfers", "sales-orders", "deliveries"} <= set(topics_for("/api/handheld/batches"))
    assert topics_for("/api/handheld/presence") == ["presence"]           # ganti, bukan tambah
    assert "approvals" in topics_for("/api/expense-bills/eb_0123456789ab/approve")   # akhiran approve|reject|decide|submit
    assert topics_for("/api/brand-baru/x") == ["brand-baru"]              # endpoint baru otomatis

def test_ids_dari_path():
    assert ids_from_path("/api/sales-orders/so_0123456789ab/approvals/apr_aaaaaaaaaaaa/decide") == ["so_0123456789ab", "apr_aaaaaaaaaaaa"]
    assert ids_from_path("/api/handheld/tasks/outbound_so/so_0123456789ab/complete") == ["so_0123456789ab"]
    assert ids_from_path("/api/customers") == []

def test_dikecualikan():
    for p in ("/api/auth/login", "/api/live", "/api/ai/chat", "/api/handheld/identify", "/api/handheld/session/start"):
        assert excluded(p)
    assert not excluded("/api/handheld/batches")

async def test_wadah_terisi_dari_request_context_dan_mark():
    tok, h = live_context.begin()
    request_context.set_actor({"id": "u1", "name": "A"}); request_context.set_active_entity("ent_ksc")
    live_context.mark(entity_ids=["ent_kanda"], ids=["so_1"]); live_context.mark(entity_ids=["ent_ksc"])
    assert h["actor"]["id"] == "u1" and h["active_entity"] == "ent_ksc" and h["entity_ids"] == ["ent_kanda", "ent_ksc"]
    live_context.end(tok); live_context.mark(entity_ids=["x"])          # tanpa wadah: tidak galat

async def test_setiap_awalan_dampak_punya_rute_nyata(aplikasi):
    # setiap awalan di live_topics.IMPACT cocok dengan ≥1 rute tulis di aplikasi.routes (mencegah awalan salah ketik)
```

- [ ] **Step 2:** Jalankan → GAGAL.
- [ ] **Step 3:** Implementasikan.
  - `IMPACT`: daftar berurutan `(awalan, topik_tambahan, ganti: bool)`, isi persis tabel spec §5.3. Awalan
    `/api/handheld/presence` → `["presence"]` dengan `ganti=True`.
  - Akhiran persetujuan: regex segmen terakhir `^(approve|reject|decide|submit)$` → tambah `approvals`.
  - Pola id: `^[a-z][a-z0-9]{1,11}_[0-9a-f]{8,32}$` atau UUID.
  - `EXCLUDE`: `/api/auth/`, `/api/live`, `/api/ai/`, `/api/telemetry`, `/api/handheld/identify`,
    `/api/handheld/session/`, `/api/handheld/live`, dan segmen terakhir `preview|search|export|identify|lookup`.
  - Wadah: `ContextVar[Optional[dict]]`; `request_context.set_*` memanggil `live_context.note_*` setelah set aslinya.
- [ ] **Step 4:** Jalankan → LULUS. Jalankan juga satu uji yang memakai `request_context`, mis.
  `tests_mem/test_PK09_*.py` → tetap LULUS.
- [ ] **Step 5:** Commit `[DS-T2] Peta topik dampak + wadah pelaku/PT per permintaan`.

### Task 3: Middleware sinyal + penentuan PT pemilik (§5.4a)

**Files:**
- Create: `backend/services/live_signal.py`, `backend/live_middleware.py`
- Modify: `backend/server.py` (pasang `app.add_middleware(LiveSignalMiddleware)` tepat setelah
  `RedaksiResponsMiddleware`, sebelum CORS)
- Test: `backend/tests_mem/test_DS3_live_signal.py`

**Interfaces:**
- Consumes: Task 1 `bus.publish`; Task 2 `live_topics.*`, `live_context.*`.
- Produces:
  - `@dataclass Resolution(rule: int, entity_ids: List[str], exact: bool, generic_scope: Optional[List[str]])`;
  - `async resolve(path: str, entity_header: str, holder: dict, body: Optional[bytes]) -> Resolution`;
  - `async emit(path: str, headers: Mapping[str, str], holder: dict, body: Optional[bytes]) -> None`;
  - `class LiveSignalMiddleware` (ASGI murni).

- [ ] **Step 1: Tulis uji yang gagal.**
  - Rute sementara `/api/uji-live/...` didaftarkan di uji, dengan pola rute sementara `test_PRT8_sapuan_izin.py`. Tiap
    rute memanggil `current_user`, lalu menjawab/menandai sesuai kasus.
  - Pelanggan uji: `bus.subscribe("uji", ["ent_ksc", "ent_kanda"])`, lalu `await bus.flush()` setelah tiap permintaan.

```python
async def test_aturan_1_tanda_eksplisit(klien, kepala_admin):   # rute mark(entity_ids=["ent_kanda"]) dgn header ent_ksc
    ev = await _kirim(klien, "/api/uji-live/tanda", kepala_admin)
    assert ev["exact"] and ev["entity_ids"] == ["ent_kanda"]   # + bus.stats()["rules"]["1"] naik 1 (bandingkan sebelum/sesudah; bus singleton)
async def test_aturan_2_badan_jawaban(...):      # jawaban {"item": {"id": "x", "owner_entity_id": "ent_kanda"}} → ent_kanda
async def test_aturan_2_dilewati_di_atas_256kb(...):  # jawaban besar ber-entity_id ent_kanda → jatuh ke aturan 3 (ent_ksc)
async def test_aturan_3_entitas_aktif(...):      # {"ok": true} header ent_ksc → exact ent_ksc
async def test_mode_semua_jatuh_ke_umum(...):    # header "all" + {"ok": true} → exact False, ids [], generic_scope = PT admin
async def test_handheld_tanpa_tanda_tidak_pakai_aturan_3(...):  # path /api/uji-live-handheld disamakan awalan /api/handheld/ lewat monkeypatch → aturan 4
async def test_tanpa_pelaku_umum_ke_semua(...):  # rute tanpa current_user → generic_scope None
async def test_get_4xx_dan_dikecualikan_diam(...):   # GET, jawaban 422, POST /api/auth/login → tidak ada event
async def test_notifikasi_hanya_ke_pelaku(...):  # POST /api/notifications/<…>/read → user_ids == [id admin]
async def test_dua_permintaan_bersamaan_tidak_tertukar(...):  # asyncio.gather dua rute mark ent_ksc & ent_kanda → masing-masing benar
async def test_topik_dan_ids_dari_path(...):     # POST /api/uji-live/so_0123456789ab/approve → topics ⊇ {"uji-live","approvals"}, ids ["so_0123456789ab"]
```

- [ ] **Step 2:** Jalankan → GAGAL.
- [ ] **Step 3:** Implementasikan.
  - Middleware hanya menangani `POST|PUT|PATCH|DELETE`, `/api/` yang tidak `excluded`. Bila `KN_LIVE == "0"`, langsung
    diteruskan tanpa menangkap apa pun.
  - Bungkus `send` untuk menangkap status dan potongan badan bila `content-type` JSON (berhenti menyimpan di atas
    256 KB).
  - `live_context.begin()` dipanggil sebelum aplikasi, `end` di `finally`.
  - `emit` dipanggil **setelah** `more_body=False` terkirim, hanya untuk 2xx, dan dibungkus `try/except` + `logger.warning`
    (sinyal tidak pernah menggagalkan permintaan).
  - Urutan `resolve`:
    1. `holder["entity_ids"]`;
    2. `entity_id`/`owner_entity_id` di tingkat atas, `item`, atau `data` (bukan `"all"`);
    3. `holder["active_entity"]` bila header `X-Entity-Id` ≠ `all` dan path bukan `/api/handheld/`;
    4. umum, dengan `generic_scope = await entity_scope.allowed_entities_for(actor)` bila ada pelaku, selain itu `None`.
  - `ids = holder["ids"] or ids_from_path(path)`; `topics = holder["topics"] or topics_for(path)`.
  - `origin` dari header `X-Live-Client`.
- [ ] **Step 4:** Jalankan → LULUS. Jalankan `tests_mem/test_PK09_*.py` dan `test_G3C_T6_penjaga.py` (middleware
  tetangga) → tetap LULUS.
- [ ] **Step 5:** Commit `[DS-T3] Middleware sinyal tulis 2xx + penentuan PT pemilik berlapis`.

### Task 4: Saluran SSE `/api/live`, `/api/live/status`, `/api/handheld/live`

**Files:**
- Create: `backend/services/live_stream.py`, `backend/routers/live.py`
- Modify:
  - `backend/server.py` (impor + daftar router `live`);
  - `backend/routers/handheld.py` (`GET /live`);
  - `backend/tests_mem/sapuan_izin.py:62` (`LEWATI_AWALAN` menjadi tuple: tambah `"/api/live"`, `"/api/handheld/live"`)
- Test: `backend/tests_mem/test_DS4_live_stream.py`

**Interfaces:**
- Consumes: Task 1 `bus`, `Subscriber`; `dependencies.current_user`, `require_permission(request, "settings", "view")`,
  `entity_scope.allowed_entities_for`, `tracking_service.auth_ws_token` (pola cek ulang sesi), `handheld_core.context`.
- Produces:
  - `format_event(event: Optional[str], data: dict, id: Optional[int] = None) -> str`;
  - `async sse_events(sub, *, last_event_id: Optional[int], reauth: Callable[[], Awaitable[Optional[Iterable[str]]]],
    heartbeat_s=HEARTBEAT_S, reauth_s=REAUTH_S) -> AsyncIterator[str]`;
  - `sse_response(gen) -> StreamingResponse`;
  - query `topics=` (dipisah koma) opsional di kedua endpoint → `Subscriber.topics`;
  - `/api/live/status` → `bus.stats()`.

- [ ] **Step 1: Tulis uji yang gagal.**
  - Pembantu uji `_stream_sambil(klien, path, headers, aksi, extra_headers=None) -> httpx.Response`:
    `asyncio.create_task(klien.get(...))`, menunggu `bus.stats()["connections"]` naik, menjalankan `aksi()` +
    `await bus.flush()`, lalu `await bus.close_all("restart")` dan mengembalikan jawabannya. `ASGITransport` baru
    mengembalikan jawaban setelah stream selesai.

```python
async def test_tanpa_sesi_401(klien): assert (await klien.get("/api/live")).status_code == 401
async def test_saklar_mati(klien, kepala_admin, monkeypatch):
    monkeypatch.setenv("KN_LIVE", "0"); r = await klien.get("/api/live", headers=kepala_admin)
    assert r.status_code == 200 and "event: bye" in r.text and '"disabled"' in r.text
async def test_alur_hello_change_bye_dan_header(klien, kepala_admin):
    r = await _stream_sambil(klien, "/api/live", kepala_admin, lambda: bus.publish(["sales-orders"], entity_ids=["ent_ksc"], ids=["so_1"]))
    assert r.headers["content-type"].startswith("text/event-stream") and r.headers["x-accel-buffering"] == "no"
    t = r.text; assert t.index("event: hello") < t.index("event: change") < t.index("event: bye") and "so_1" in t
async def test_pt_lain_tidak_menerima(...):      # akun ber-PT ent_kanda saja → tidak ada "event: change"
async def test_replay_last_event_id(...):        # 2 publish sebelum sambung, header Last-Event-ID = last_seq-2 → 2 change, hello resync false
async def test_resync_bila_di_luar_penyangga(...):  # Last-Event-ID 1 setelah RING_MAX+5 event → hello resync true, tanpa replay
async def test_cek_ulang_sesi_menutup(...):      # sse_events langsung, reauth → None, heartbeat_s=0.05, reauth_s=0.1 → yield terakhir bye "auth"
async def test_detak(...):                       # sse_events heartbeat_s=0.05 tanpa event → ": ping" muncul
async def test_status_butuh_izin(...):           # akun sales → 403; admin → kunci connections/rules
async def test_handheld_live(...):               # perangkat handheld + operator (pola tests_mem: POST /api/handheld/devices) → subscriber kind "handheld",
                                                 #   entities == ctx.entity_ids, topics dari query; tanpa X-Device-Key → 401 DEVICE_KEY_REQUIRED
```

- [ ] **Step 2:** Jalankan → GAGAL.
- [ ] **Step 3:** Implementasikan.
  - `/api/live`:
    - `current_user` → `allowed_entities_for`;
    - `reauth` = `auth_ws_token(token)` + `allowed_entities_for` (token dari Bearer atau cookie sesi, sama seperti
      `current_user`);
    - `Last-Event-ID` dari header.
  - `/api/handheld/live`: `core.context(request)`, dan `reauth` memanggil ulang `core.context` (perangkat dicabut atau
    operator keluar → `None`).
  - `KN_LIVE == "0"` → generator hanya mengeluarkan `bye disabled`.
  - `finally: bus.unsubscribe(sub)`.
- [ ] **Step 4:** Jalankan → LULUS. Lalu `python -m pytest backend/tests_mem/test_PRT8_sapuan_izin.py -n 0` → LULUS
  (±25 dtk; Review Focus 1).
- [ ] **Step 5:** Commit `[DS-T4] Saluran SSE web + handheld, cek ulang sesi 60 dtk, saklar KN_LIVE`.

### Task 5: Tanda eksplisit — notifikasi, handheld, antar-PT; audit alur tahap 1

**Files:**
- Modify:
  - `backend/services/notification_service.py` (`create_notification`: publish setelah insert);
  - `backend/services/handheld_tasks.py` (fungsi baru `doc_entities`);
  - `backend/routers/handheld.py` (`/batches`, `/tasks/{kind}/{doc_id}/complete`, `/presence`, `/tasks/cutting/{task_id}/cut`:
    `live_context.mark`);
  - handler tulis `/api/interco/` (konfirmasi/pelunasan: mark kedua PT);
  - handler persetujuan tahap 1 yang gagal aturan 2 di Step 4.
- Test: `backend/tests_mem/test_DS5_tanda_eksplisit.py`, `backend/tests/test_prep_g_handheld.py` (tambahan)

**Interfaces:**
- Consumes: Task 2 `live_context.mark`, Task 1 `bus.publish`.
- Produces: `async handheld_tasks.doc_entities(ctx: HandheldCtx, kind: str, doc_id: str) -> List[str]`. PT pemilik per
  jenis, dibaca dengan cara yang sama seperti pemeriksaan cakupan yang ada:
  - `putaway_in`: `owner_entity_id` (`:299`);
  - `transfer_in`: `entity_id`/`source_entity_id`/`dest_entity_id` (`:312`);
  - `outbound_so`/`outbound_sample`: `entity_id` SO/sampel (`:428`);
  - `print_verify`: `:439`;
  - `cutting`: `:480`;
  - `registration`: `:508`;
  - `cycle_count`: `cycle_entities` (`:380`).

  Tidak ditemukan → `[]`.

- [ ] **Step 1: Tulis uji yang gagal** (`test_DS5_tanda_eksplisit.py`).
  - **Notifikasi:**
    - `create_notification(..., entity_id="ent_kanda", recipient_user=uid)` → event `notifications` exact `ent_kanda`,
      `user_ids` hanya `uid` (pelanggan lain tidak menerima);
    - tanpa `recipient_user` → semua pelanggan `ent_kanda`.
  - **`doc_entities`:** dokumen disisipkan langsung ke `db`:
    - SO `ent_kanda` → `["ent_kanda"]`;
    - transfer `ent_ksc`→`ent_kanda` → keduanya;
    - id tak ada → `[]`.
  - **Alur web tahap 1** (setup memakai pembantu uji yang ada; aturan harus ∈ {1, 2, 3} dan `entity_ids` = PT
    dokumen):

    | # | Alur | Setup dari |
    |---|---|---|
    | a | `POST /api/sales-orders` dengan header `ent_kanda` | — |
    | b | keputusan persetujuan SO `…/approvals/{id}/decide` di mode `all` | `test_CRT3_pemasangan.py` / `test_G2C1_T3_longgar.py` |
    | c | keputusan persetujuan harga di mode `all` | `test_G3C_FX4_terakhir.py` |
    | d | satu perubahan status pengiriman `/api/deliveries/...` | `test_G1C_T4_cetak_wa.py` |
    | e | satu konfirmasi antar-PT → `entity_ids` memuat kedua PT | — |
- [ ] **Step 2:** Jalankan → GAGAL.
- [ ] **Step 3:** Implementasikan.
  - Publish di `create_notification`: `exact=bool(entity_id)`, `user_ids=[recipient_user]` bila ada.
  - `doc_entities` per jenis.
  - `mark(entity_ids=await doc_entities(...), ids=[doc_id], kind=kind)` di empat rute handheld.
  - Mark antar-PT dengan nama field yang benar-benar ada di dokumen antar-PT (cek di handler).
- [ ] **Step 4:** Jalankan → LULUS. Alur b/c/d yang jatuh ke aturan 4 diperbaiki dengan `live_context.mark(entity_ids=[doc
  entitas])` di handler-nya, bukan dengan melonggarkan uji.
- [ ] **Step 4b: Penulisan di luar jawaban HTTP** (spec §5.2-2). Telusuri:
  - `services/scheduler_service.py` dan job-nya;
  - `asyncio.create_task` di router dan service tahap 1 (SO, pengiriman, outbound, transfer, putaway, opname,
    persetujuan).

  Untuk setiap yang mengubah data tahap 1, tambahkan `bus.publish(topik, entity_ids=[PT dokumen], ids=[id])` di ujung
  pekerjaannya, plus satu uji per tambahan di `test_DS5_tanda_eksplisit.py` (panggil fungsi job-nya langsung → event
  terkirim). Catat daftar yang ditelusuri, termasuk yang tidak perlu diubah, di berkas bukti Task 14.
- [ ] **Step 5: Uji ujung ke ujung handheld** di `backend/tests/test_prep_g_handheld.py`. Uji ini memakai fixture yang
  sudah membuat SO, sesi muat, dan transfer.
  - Buka `GET /api/live` (requests `stream=True`, `timeout=5`) sebagai akun yang hanya berizin PT SO.
  - Selesaikan cek muat via `/api/handheld/tasks/outbound_so/{id}/complete` → dalam 3 dtk ada `event: change` dengan
    `"outbound"` di `topics` dan id dokumen di `ids`.
  - Untuk transfer: terima via `/batches` → `change` ber-`transfers`.
  - Lalu restart backend dan jalankan berkasnya → LULUS (termasuk 11 uji lamanya).
- [ ] **Step 6:** Commit `[DS-T5] Tanda PT eksplisit: notifikasi, handheld, antar-PT, persetujuan tahap 1`.

---

## Bagian 2 — Web (setelah Bagian 1; bisa sejajar dengan Bagian 3)

### Task 6: Klien seketika — pengurai SSE, tab pemimpin, sambung ulang

**Files:**
- Create:
  - `frontend/src/services/live/liveTab.js` (`LIVE_TAB_ID`);
  - `frontend/src/services/live/liveParse.js`;
  - `frontend/src/services/live/liveClient.js`.
- Modify: `frontend/src/services/apiClient.js` (setel `axios.defaults.headers.common["X-Live-Client"] = LIVE_TAB_ID`).
- Test: `frontend/src/services/live/__tests__/liveParse.test.js`, `frontend/src/services/live/__tests__/liveClient.test.js`

**Interfaces:**
- Produces:
  - `LIVE_TAB_ID: string` (`"tab_" + 8 huruf acak`);
  - `createSseParser(onEvent: ({event, id, data}) => void) -> (chunk: string) => void`
    (komentar → `{event: "ping"}`; `data` di-`JSON.parse`, gagal → `null`);
  - `createLiveClient({ openStream, getHeaders, url, timers, random, locks, channelFactory })` → objek dengan:
    - `start()`, `stop()`;
    - `subscribe(fn) -> unsubscribe`, dengan `fn` menerima `{type: "change", signal}` atau `{type: "resync"}`;
    - `onStatus(fn) -> unsubscribe`;
    - `status: "live" | "connecting" | "off"`;
  - singleton `liveClient` (bawaan: `fetch` + `getReader` + `TextDecoder`, `navigator.locks`, `BroadcastChannel("kn-live")`,
    `getHeaders` dari `axios.defaults.headers.common.Authorization`).

- [ ] **Step 1: Tulis uji yang gagal.**
  - `openStream` palsu berupa generator async yang dikendalikan uji.
  - `jest.useFakeTimers()`.
  - `random = () => 0.5` (jitter nol), kecuali uji rentang jitter.

```js
test("pengurai: potongan terbelah, data multi-baris, komentar = ping", ...);
test("hello → live; change diteruskan ke pelanggan", ...);
test("stream berakhir → connecting; sambung ulang 1 dtk; hello kedua → {type:'resync'}", ...);
test("jitter sambung ulang dalam 800–1200 ms untuk random 0..1", ...);          // Review Focus 3
test("sambung ulang mengirim Last-Event-ID = seq terakhir", ...);
test("bye auth → off dan tidak menyambung lagi dalam 60 dtk", ...);
test("45 dtk tanpa byte → abort lalu sambung ulang", ...);                       // Review Focus 4
test("dua klien berbagi locks+channel: satu openStream; pengikut menerima sinyal; pemimpin stop → pengikut mengambil alih", ...);
test("stop lalu start dengan token baru: stream lama ditutup, header Authorization baru", ...);   // Review Focus 2
test("tanpa navigator.locks/BroadcastChannel: tiap klien menyambung sendiri", ...);
```

- [ ] **Step 2:** Jalankan `yarn test --watchAll=false services/live` → GAGAL.
- [ ] **Step 3:** Implementasikan.
  - Pemimpin memegang `locks.request("kn-live", …)` selama tersambung, lalu meneruskan `{type, payload}` ke channel.
  - Pengikut hanya mendengar.
  - Status dibagikan lewat channel.
  - Sesudah hello pertama, setiap hello berikutnya → `resync` ke pelanggan.
  - Backoff direset setelah `hello`.
- [ ] **Step 4:** Jalankan → LULUS.
- [ ] **Step 5:** Commit `[DS-T6] Klien seketika: satu koneksi per peramban, sambung ulang + resync`.

### Task 7: `useLive`, `usePagedList({live})`, penanda koneksi

**Files:**
- Create:
  - `frontend/src/hooks/useLive.js`;
  - `frontend/src/components/LiveStatusDot.jsx`;
  - `frontend/src/styles/live.css` (kelas `kn-live-fresh`: latar lembut memudar 3 dtk).
- Modify: `frontend/src/hooks/usePagedList.js` (opsi `live`, muat ulang diam, `freshIds`).
- Test: `frontend/src/hooks/__tests__/useLive.test.js`, `frontend/src/hooks/__tests__/usePagedListLive.test.js`

**Interfaces:**
- Consumes: Task 6 `liveClient`.
- Produces:
  - `useLive(topics: string[], onChange: ({quiet: true, signal?}) => any, { ids?: string[], debounceMs = 600, enabled = true })`:
    - cocok bila irisan topik ≠ ∅, `ids` (bila diberi) beririsan atau `signal.ids` kosong, dan PT cocok
      (`exact` + entitas aktif ≠ `all` + entitas aktif ∉ `entity_ids` → abaikan; entitas aktif dari
      `axios.defaults.headers.common["X-Entity-Id"]`);
    - `resync` → panggil;
  - `useLiveStatus() -> "live" | "connecting" | "off"`;
  - `usePagedList(endpoint, { ..., live?: string[] })` → tambahan `freshIds: Set<string>`. `refresh` menerima
    `{quiet}`;
  - `<LiveStatusDot />` (`data-testid="live-status"`):
    - `live` → titik hijau + `Langsung`;
    - `connecting` → abu-abu + `Menyambung ulang…`;
    - `off` → tidak merender apa pun.

- [ ] **Step 1: Tulis uji yang gagal.** `liveClient` di-mock dengan pemancar uji.

```js
test("3 sinyal dalam 600 ms → onChange 1×", ...);
test("topik tak beririsan → 0×; ids tak beririsan → 0×; sinyal umum (ids []) dengan filter ids → 1×", ...);
test("entitas aktif ent_ksc + sinyal exact ent_kanda → 0×; entitas aktif 'all' → 1×", ...);
test("tab tersembunyi → 0×; visibilitychange ke visible → 1×", ...);
test("sinyal saat onChange (promise) belum selesai → tepat 1 susulan", ...);
test("resync → 1×", ...);
test("usePagedList live: halaman 3 + q 'kain' tetap; loading tidak pernah true selama muat ulang diam", ...);   // Review Focus 5
test("usePagedList live: id baru masuk freshIds lalu hilang setelah 3000 ms", ...);
test("usePagedList live: muat ulang diam gagal → items lama tetap, error tidak dikosongkan ke daftar kosong", ...);
test("LiveStatusDot: teks per status", ...);
```

- [ ] **Step 2:** Jalankan `yarn test --watchAll=false hooks/__tests__/useLive hooks/__tests__/usePagedListLive` → GAGAL.
- [ ] **Step 3:** Implementasikan. Muat ulang diam di `fetchPage({quiet})`:
  - tanpa `setLoading(true)`;
  - saat gagal, jangan kosongkan `items`/`total`;
  - `freshIds` = id di jawaban baru yang tidak ada di `items` sebelumnya; hanya diisi saat muat ulang diam.

  Impor `styles/live.css` di `index.js`.
- [ ] **Step 4:** Jalankan → LULUS. Jalankan juga `yarn test --watchAll=false phase3P3b decisionsD4` (pemakai
  `usePagedList` yang di-mock) → tetap LULUS.
- [ ] **Step 5:** Commit `[DS-T7] useLive + usePagedList live (muat ulang diam, sorot baris baru) + penanda Langsung`.

### Task 8: Irisan data App, lonceng, penanda di bilah atas

**Files:**
- Create:
  - `frontend/src/hooks/appSliceLoaders.js`;
  - `frontend/src/hooks/useLiveAppSlices.js`.
- Modify:
  - `frontend/src/hooks/useAppActions.js` (`loadAll` memanggil `loadWmsSlice`; blok `wms.view` dipindah);
  - `frontend/src/App.js` (+2 baris: impor + panggilan);
  - `frontend/src/features/mobile/MobileShell.jsx` (`useNotifPolling`: 60 dtk bila tidak `live`, 300 dtk bila `live`;
    `<LiveStatusDot />` di app bar);
  - `frontend/src/components/CoreWidgets.jsx:377` (`<LiveStatusDot />` di samping `{notificationCenter}`).
- Test: `frontend/src/hooks/__tests__/useLiveAppSlices.test.js`

**Interfaces:**
- Consumes: Task 7 `useLive`, `useLiveStatus`, `LiveStatusDot`; Task 6 `liveClient.start/stop`;
  `actions.loadNotifications`.
- Produces:
  - `async loadWmsSlice({ permissions, setMovements, setTasks }) -> void`;
  - `useLiveAppSlices({ token, user, actions, setMovements, setTasks })`:
    - `token` ada → `liveClient.start()`; kosong → `stop()`;
    - `useLive(["notifications"], actions.loadNotifications)`;
    - `useLive(["wms", "inventory"], () => loadWmsSlice(...))` bila `can(perms, "wms", "view")`.

- [ ] **Step 1: Tulis uji yang gagal.**
  - token → `start` 1×; token kosong → `stop`;
  - sinyal `notifications` → `loadNotifications` 1× **dan `loadAll` 0×**;
  - sinyal `wms` tanpa izin `wms.view` → tidak memanggil `/wms/tasks`;
  - `MobileShell` status `live` → interval 300000.
- [ ] **Step 2:** Jalankan → GAGAL.
- [ ] **Step 3:** Implementasikan. Pindahkan blok `wms.view` dari `loadAll` ke `loadWmsSlice` tanpa mengubah
  perilakunya.
- [ ] **Step 4:** Jalankan → LULUS, lalu `wc -l frontend/src/App.js` ≤ 500.
- [ ] **Step 5:** Commit `[DS-T8] Lonceng & tugas gudang App ikut sinyal; penanda Langsung di bilah atas`.

### Task 9: Layar gudang (desktop + HP)

**Files:** Modify (di setiap layar: pemuat datanya menerima `{quiet}` dan memasang `useLive`, atau `live` bila memakai
`usePagedList`; baris baru diberi `kn-live-fresh` bila ada daftar):

| Layar | Topik |
|---|---|
| `features/wms/TransferManagement.jsx` | `transfers`, `wms` |
| `features/wms/PutawayOrdersPanel.jsx` | `putaway-orders`, `wms` |
| `features/wms/OutboundView.jsx`, `LoadingCheckPanel.jsx`, `PickListPanel.jsx` | `outbound`, `wms` |
| `features/wms/StockOpnameTab.jsx` | `cycle-count`, `wms` |
| `features/wms/InventoryStockView.jsx` (dua `usePagedList`) | `inventory`, `wms` |
| `features/mobile/MobileWarehouseApp.jsx`, `MobileOpsApp.jsx` | `wms`, `outbound`, `transfers`, `putaway-orders`, `cycle-count` |

(`OperationsView` tugas/mutasi sudah tercakup Task 8.) Logika baru yang lebih dari ±10 baris dipindah ke berkas pembantu
bila berkas layar mendekati 500 baris.

- Test: `frontend/src/features/wms/__tests__/liveWms.test.js`

- [ ] **Step 1: Tulis uji yang gagal.**
  - `TransferManagement` dipasang (axios di-mock), sinyal `transfers` → `axios.get` transfer terpanggil lagi 1× dan
    spinner (`data-testid` pemuat layar itu) tidak muncul;
  - `MobileWarehouseApp`: sinyal `outbound` → pemuat tugasnya terpanggil 1×.
- [ ] **Step 2:** Jalankan → GAGAL.
- [ ] **Step 3:** Pasang di semua layar di tabel.
- [ ] **Step 4:** Jalankan uji ini + suite jest yang ada untuk berkas yang diubah
  (`yarn test --watchAll=false wms mobile`) → LULUS.
- [ ] **Step 5:** Commit `[DS-T9] Layar gudang desktop & HP ikut sinyal`.

### Task 10: Status SO dan pengiriman + banner detail

**Files:**
- Create:
  - `frontend/src/hooks/useLiveDoc.js`;
  - `frontend/src/components/LiveChangedBanner.jsx`.
- Modify:

  | Layar | Topik |
  |---|---|
  | `features/orders/OrdersView.jsx` (`usePagedList("/sales-orders", {live})`) | `sales-orders`, `deliveries`, `outbound` |
  | `features/orders/OrderDashboard.jsx`, `SoApprovalsPanel.jsx` | `sales-orders`, `approvals` |
  | `features/logistics/LogisticsView.jsx`, `DeliveryTable.jsx`, `DispatchDashboard.jsx`, `DriverTodayPanel.jsx` | `deliveries`, `sales-orders` |
  | `features/sales/mobile/MobileOrders.jsx`, `MobileOrderDashboard.jsx`, `MobileOrderJourney.jsx`, `features/mobile/MobileDriverApp.jsx` | `sales-orders`, `deliveries`, `outbound` |
  | Detail: `features/orders/OrderDetailPanel.jsx` (767 baris — hanya baris pemasangan), `features/logistics/DeliveryDetailModal.jsx` | `useLiveDoc` |

  Daftar memakai pola Task 9: pemuat `{quiet}`, dan baris baru diberi `kn-live-fresh` (dari `freshIds` bila memakai
  `usePagedList`).
- Test: `frontend/src/hooks/__tests__/useLiveDoc.test.js`, `frontend/src/features/orders/__tests__/liveOrders.test.js`

**Interfaces:**
- Produces:
  - `useLiveDoc(topics: string[], docId: string, { editing: boolean, onReload: () => any }) -> { changedBy: string | null, reload: () => void, dismiss: () => void }`:
    - tidak `editing` → `onReload({quiet: true})` langsung;
    - `editing` → `changedBy = signal.actor?.name || "orang lain"`;
    - `signal.origin === LIVE_TAB_ID` → abaikan;
  - `<LiveChangedBanner name={changedBy} onReload={reload} />`: teks dan tombol persis Global Constraints,
    `data-testid="live-changed-banner"`.

- [ ] **Step 1: Tulis uji yang gagal.**
  - `useLiveDoc`: tidak `editing` + sinyal ber-`ids` [docId] → `onReload` 1×; `editing` → `onReload` 0× dan
    `changedBy == "Hendra"`; `origin` = tab sendiri → 0× dan tanpa banner; `ids` dokumen lain → 0×;
  - `OrdersView`: sinyal `outbound` → daftar SO dimuat ulang diam (halaman tetap).
- [ ] **Step 2:** Jalankan → GAGAL.
- [ ] **Step 3:** Implementasikan dan pasang di layar. Untuk `OrderDetailPanel`, `editing` = dialog sunting atau
  override atau batal sedang terbuka (state yang sudah ada di panel).
- [ ] **Step 4:** Jalankan + suite terkait (`yarn test --watchAll=false orders logistics sales/mobile`) → LULUS.
- [ ] **Step 5:** Commit `[DS-T10] Status SO & pengiriman seketika; detail sedang disunting diberi banner`.

### Task 11: Antrean persetujuan

**Files:** Modify (topik `approvals` + topik dokumennya):
- `features/approvals/ApprovalInbox.jsx`, `MyApprovalsView.jsx`, `MyApprovalsPanel.jsx`;
- `features/home/HomeWaitingBoards.jsx`;
- `features/purchasing/PurchaseApprovalView.jsx`;
- `features/sales/PriceApprovals.jsx`;
- `features/mobile/MobileApprovalInbox.jsx`.

Pola sama dengan Task 9 (pemuat `{quiet}`, sorot baris baru).

Test: `frontend/src/features/approvals/__tests__/liveApprovals.test.js`

- [ ] **Step 1: Tulis uji yang gagal.** Sinyal `approvals` → `ApprovalInbox` dan `MobileApprovalInbox` memuat ulang 1×
  tanpa spinner. Dialog keputusan yang sedang terbuka tidak tertutup.
- [ ] **Step 2:** Jalankan → GAGAL.
- [ ] **Step 3:** Pasang di semua layar.
- [ ] **Step 4:** Jalankan + `yarn test --watchAll=false approvals home` → LULUS.
- [ ] **Step 5:** Commit `[DS-T11] Antrean persetujuan seketika`.

---

## Bagian 3 — Handheld C5 (setelah Bagian 1; bisa sejajar dengan Bagian 2)

### Task 12: Inti `LiveStream` + `LiveClient`

**Files:**
- Create:
  - `middleware/c72-app/app/src/main/java/id/kainnusantara/handheld/core/LiveStream.java`;
  - `middleware/c72-app/app/src/main/java/id/kainnusantara/handheld/core/LiveClient.java`.
- Modify:
  - `core/ApiClient.java` (`liveUrl(String topics)`, `liveHeaders()`; `HttpTransport.openStream`);
  - `core/TaskKind.java` (`liveTopic(String kind)`);
  - `middleware/c72-app/test-host.ps1` (tambah `LiveTest` di kedua daftar).
- Test: `middleware/c72-app/tests/LiveTest.java`

**Interfaces:**
- Produces:
  - `LiveStream(Listener l)` + `void line(String line)`, dengan `interface Listener { void onEvent(String event, String id, String data); }`.
    Komentar → `onEvent("ping", null, null)`;
  - `LiveClient(Opener opener, ApiClient api, Sink sink, Sleeper sleeper, java.util.Random random, String topics)`:
    - `interface Opener { java.io.InputStream open(String url, Map<String,String> headers) throws IOException; }`;
    - `interface Sink { void onSignal(JSONObject change); void onResync(); void onStatus(String status); }`
      (`"live"|"connecting"|"off"`);
    - `interface Sleeper { void sleep(long ms) throws InterruptedException; }`;
    - `synchronized void start()`, `synchronized void stop()`;
    - `static long backoffMs(int attempt, java.util.Random r)`;
  - `ApiClient`:
    - `liveUrl(String topics)` → `base + "/api/handheld/live?topics=" + q(topics)`;
    - `liveHeaders()` → `X-Device-Key`, `Authorization`, `Accept: text/event-stream`, dan melempar `LOGIN_REQUIRED`
      seperti `call`;
    - `HttpTransport.openStream(url, headers)`: `readTimeout` 45000 dan aturan HTTPS-wajib yang sama dengan `send`;
  - `TaskKind.liveTopic`:
    - `putaway_in`→`putaway-orders`;
    - `transfer_in`→`transfers`;
    - `outbound_so`/`outbound_sample`→`outbound`;
    - `cycle_count`→`cycle-count`;
    - `print_verify`→`rfid`;
    - `registration`→`handheld`;
    - `cutting`→`wms`.
  - Topik langganan handheld: `wms,outbound,inbound,transfers,putaway-orders,cycle-count,rfid,handheld,presence`.

- [ ] **Step 1: Tulis uji yang gagal** (`LiveTest.java`, server JDK `HttpServer` yang menulis bertahap):
  - pengurai: baris terpotong antar-baca, `data` multi-baris, komentar;
  - `hello` → status `live`; `change` → `onSignal` dengan `topics` berisi `outbound`;
  - server menutup → `connecting` → sambung ulang dengan header `Last-Event-ID` = id terakhir → hello kedua → `onResync`;
  - `bye auth` → `off`, tanpa sambung ulang;
  - server diam 45 dtk → putus dan sambung ulang. Diuji dengan `Opener` yang `readTimeout`-nya diperkecil lewat
    konstruktor `HttpTransport`;
  - `backoffMs` untuk percobaan 0..5 ∈ [800, 1200], [1600, 2400], [4000, 6000], [8000, 12000], [24000, 36000],
    [24000, 36000];
  - `liveTopic` untuk tujuh jenis;
  - header membawa `X-Device-Key` dan `Bearer`.
- [ ] **Step 2:** Jalankan `test-host.ps1` → GAGAL di kompilasi `LiveTest`.
- [ ] **Step 3:** Implementasikan. Utas latar `"kn-live"` dengan daemon `true`. `stop()` menutup `InputStream` dan
  meng-interrupt. Setelah `hello`, percobaan direset ke 0.
- [ ] **Step 4:** Jalankan `test-host.ps1` → semua LULUS (107 lama + LiveTest).
- [ ] **Step 5:** Commit `[DS-T12] Handheld: klien SSE seketika (urai, sambung ulang, Last-Event-ID)`.

### Task 13: Pasang di Activity + APK

**Files:**
- Modify:
  - `App.java` (`public LiveClient live`; `Sink` memposting ke `main` lalu ke Activity aktif;
    `liveAcquire(BaseActivity)`, `liveRelease(BaseActivity)` dengan hitung acuan; stop ditunda 2000 ms saat hitungan 0);
  - `BaseActivity.java` (`onResume` → `liveAcquire`, `onPause` → `liveRelease`; kait `protected void onLive(JSONObject c)`,
    `protected void onLiveResync()`, `protected boolean liveConnected()`);
  - `HomeActivity.java`, `TaskListActivity.java`, `ScanActivity.java`;
  - `app/build.gradle` (`versionCode 2`, `versionName '0.2.0-lab'`);
  - `docs/01_PANDUAN_OPERASIONAL.md` (bagian "Pembaruan seketika").
- Test: uji host Task 12 + uji di C5.

- [ ] **Step 1: Pasang reaksi.**
  - `HomeActivity`: setiap `onLive`/`onLiveResync` → ringkasan dimuat diam. Jeda `autoRefresh` 60000 → 300000 bila
    `liveConnected()`.
  - `TaskListActivity`:
    - reaksi bila `topics` memuat `TaskKind.liveTopic(kind)`, atau `presence` dengan `kind` sama → `load(quiet)`;
    - `onLiveResync` → `load(quiet)`;
    - jeda 30000 → 300000 bila tersambung.
  - `ScanActivity`:
    - reaksi bila `ids` memuat `docId`, atau `presence` + `ids` memuat `docId` → muat ulang `expected` + label
      "sedang dikerjakan" lewat jalur muat diam yang ada;
    - bacaan belum terkirim dan draf tidak disentuh (`rollSession`);
    - jeda 60000 → 300000.
- [ ] **Step 2:** `build-debug.ps1 -Lint` → BUILD SUCCESSFUL, lint 0 galat. `test-host.ps1` → LULUS.
  `git diff --stat middleware/c72-app/app/src/main/AndroidManifest.xml` → kosong (tanpa izin Android baru).
- [ ] **Step 3: Uji di C5** (`adb reverse tcp:8001 tcp:8001`, ERP lokal; skenario + tangkapan layar ke
  `middleware/c72-app/docs/bukti-2026-12-xx/`):
  - **Presence:** web atau handheld kedua membuka tugas yang sama → label "sedang dikerjakan" di C5 muncul ≤ 2 dtk.
    Tanpa handheld kedua: `POST /api/handheld/presence` dengan sesi operator lain lewat skrip
    `scratchpad/tools/uji_api_handheld.py`.
  - **Transfer:** transfer diterima dari web → hilang dari daftar C5 ≤ 2 dtk.
  - **Latar:** layar dimatikan 2 menit → `/api/live/status` `by_kind.handheld == 0`. Dinyalakan lagi → tersambung dan
    daftar terkini.
- [ ] **Step 4:** Commit `[DS-T13] Handheld: daftar, beranda, layar pindai ikut sinyal; APK 0.2.0-lab`.

---

## Bagian 4 — Bukti menyeluruh dan produksi

### Task 14: Uji dua sesi, beban kecil, suite penuh, dokumentasi

**Files:**
- Create:
  - `scripts/uji_seketika/dua_sesi.js` (Playwright, dijalankan di `kn-uji-pw:1` dengan `teruskan_port.js` seperti
    runner pelatihan);
  - `scripts/uji_seketika/beban.py`;
  - `docs/superpowers/plans/2026-12-08-data-seketika-bukti.md`.
- Modify:
  - `docs/LOCAL_DEV.md` (catatan satu proses + `KN_LIVE`);
  - `CODEBASE_MAP.md` (modul baru);
  - catatan teratas `SESSION_HANDOFF.md` dan `memory/SESSION_HANDOFF.md`.

- [ ] **Step 1:** `dua_sesi.js`. Dua konteks peramban: A `admin@`, B `manager@`; layar B dibuka lewat `/?view=<id>`.
  Tiap langkah mencetak `OK <ms>` atau `GAGAL`, dan setiap waktu harus ≤ 2000 ms tanpa `page.reload`.
  1. B daftar SO, A membuat SO lewat API → nomor SO muncul di B.
  2. B Pusat Persetujuan, A mengajukan persetujuan harga → muncul di B.
  3. A memicu notifikasi untuk B → angka lonceng B bertambah.
  4. B Transfer, A menerima transfer lewat `/api/handheld/batches` (perangkat uji) → status berubah.
  5. `docker compose -f docker-compose.dev.yml restart backend` → penanda B `Menyambung ulang…` lalu `Langsung` ≤ 40 dtk,
     lalu langkah 1 diulang → OK.
  6. Akun C hanya `ent_kanda`, A membuat SO di `ent_ksc` → C tidak meminta ulang `/api/sales-orders` (hitung permintaan
     jaringan).
- [ ] **Step 2:** `beban.py`: 50 koneksi `/api/live` (httpx stream) + 20 tulisan/dtk
  (`POST /api/notifications/mark-all-read`) selama 60 dtk, `KN_LIVE=1` lalu `KN_LIVE=0`. Laporkan p95 waktu jawab tulisan
  per mode, `signals_per_min`, `overflow` (harus 0), dan selisih p95 (catat apa adanya).
- [ ] **Step 3:** Suite penuh sekali pada pohon akhir:
  - `tests_mem` penuh;
  - jest penuh;
  - `bash scripts/gate.sh --quick` dan `--ci` di kontainer backend;
  - dua pembanding gate (`bandingkan_gate.py` dan `scripts/blueprint/bandingkan_pelanggaran_gate.py`) → tanpa pelanggaran
    baru.

  Hasil ditulis apa adanya (yang merah tetap ditulis merah) di berkas bukti.
- [ ] **Step 4:** Perbarui dokumentasi, lalu commit
  `[DS-T14] Bukti data seketika: dua sesi, beban kecil, suite penuh, dokumentasi`.

### Task 15: Produksi — **titik henti, izin pemilik per tindakan**

- [ ] **Step 1:** Minta izin, lalu baca `EDGE_MODE` (`ssh kn-vps "grep ^EDGE_MODE /opt/kainnusantara/.env"`). Hanya
  baca.
- [ ] **Step 2:** Minta izin deploy (`backup.sh` → `update.sh`, sesuai memori deploy). Sebelumnya cek diff
  `backend/bootstrap.py` dan risiko indeks unik (fitur ini tidak menambah indeks).
- [ ] **Step 3:** Uji di produksi lewat jalur penuh.
  - Dua peramban dengan akun latihan: SO di satu → muncul di yang lain ≤ 2 dtk.
  - `curl -N` ke `/api/live` dengan token sesi uji → `hello` langsung dan `: ping` tiap 20 dtk selama 6 menit (melewati
    batas 300 dtk).
  - Bila stream tertahan atau putus, siapkan satu blok konfigurasi (kecualikan `text/event-stream` dari `encode` Caddy,
    atau `proxy_buffering off` untuk `/api/live` di proxy tepi), lalu **ajukan ke pemilik**. Jangan dipasang sendiri.
- [ ] **Step 4:** Amati `/api/live/status` selama satu hari kerja (koneksi, `overflow`, hitungan aturan 4) dan laporkan
  ke pemilik.

## Bagian 5 — Perluasan 9 Des: semua alur RFID seketika (spec §13)

Dikerjakan sebelum Task 13 langkah 3 (uji C5) dan Task 15 (produksi), supaya uji alat dan deploy sekali jalan.
Inventaris dasar (layar S1–S33/H1–H7, penulis W/D/HH/B, celah G1–G16):
`.superpowers/sdd/2026-12-08-data-seketika/rfid-inventaris.md` — salin bagian yang relevan ke brief tiap tugas.

### Task 16: Server — sinyal kejadian RFID dan perbaikan klasifikasi

**Files:**
- Modify: `backend/services/live_topics.py` — `label-preview` dikecualikan; `/api/rfid/roll-scans` → hanya topik
  `roll-scans` (baris IMPACT ganti); `/api/handheld/tag-writes` dan `/api/handheld/devices` + `rfid`.
- Modify (hanya menambah `bus.publish(...)` sinkron, tanpa `await` baru, tanpa mengubah keputusan/latch/aturan):
  - `backend/services/rfid_v2_core.py` `passage()` — saat dokumen lintasan **baru** dibuat (bukan saat diisi): topik
    `rfid`, umum (tanpa PT, tanpa `ids`), `kind="rfid_passage_open"`.
  - `backend/services/gate_txn_service.py` `_process()` — sesudah `update_one` status akhir: topik `rfid`, `wms`,
    `inventory` + topik dokumen yang tersentuh (`putaway-orders`, `transfers`, `outbound`/`deliveries` sesuai jenis);
    `ids` = id dokumen sumber; `entity_ids` = PT pemilik dokumen bila diketahui (`exact=True`), selain itu umum.
    Berlaku juga untuk jalur ulang (sapuan 2 mnt, sapuan start).
  - `backend/services/gate_review_service.py` `open_rolls_missing()` — kasus baru: topik `rfid`, umum.
  - `backend/services/rfid_incident_service.py` — insiden baru (`_insert_incident`): topik `rfid`, umum.
  - `backend/services/rfid_ingest_service.py` — hanya saat putusan lintasan lama **berubah** dan di `_mark_online` saat
    transisi basi→online (baca `last_heartbeat`/`status` sebelumnya; ambang basi = konstanta yang sudah dipakai layar
    kesehatan perangkat, jangan buat angka baru): topik `rfid`, umum.
  - Penulis detak V2 (`/rfid/v2/device/telemetry`) dan printer (`rfid_printer_protocol.telemetry`) — transisi
    basi→online saja, seperti di atas.
  - `backend/services/rfid_v2_health.py` `check_device` — cabang aturan baru aktif dan cabang sembuh: topik `rfid`, umum.
  - `backend/services/rfid_printer_protocol.py` `claim_jobs` — hanya bila ada job yang **baru** diklaim (bukan hasil
    kosong, bukan pengiriman ulang lease yang sama): topik `rfid`, PT pemilik job bila ada, `ids` = id job.
- Test: `backend/tests_mem/test_DS6_sinyal_rfid.py`; perbarui `tests_mem/test_DS2_live_topics.py` bila klasifikasi
  berubah.

**Interfaces:** `services.live_bus.bus.publish(topics, *, entity_ids=(), exact=True, generic_scope=None, ids=(), actor=None,
origin="", kind="", user_ids=(), rule=0)`. Sinyal umum = `exact=False` tanpa `entity_ids`, `rule=4`. Contoh pemakaian:
`services/notification_service.py` (±baris 117).

- [ ] **Step 1: Uji gagal** di `test_DS6_sinyal_rfid.py` (pakai pelanggan bus seperti `test_DS1`):
  - lintasan V2 baru → tepat 1 sinyal `rfid` dalam satu jendela, walau batch event berikutnya untuk lintasan yang sama
    datang 5× (tidak ada sinyal per batch);
  - `_process` lintasan putaway → sinyal memuat `putaway-orders` dan `ids` berisi id putaway;
  - kasus "roll kurang" baru → sinyal `rfid`; insiden baru → sinyal `rfid`; insiden duplikat (dedupe) → tidak ada sinyal;
  - detak kedua berturut-turut (masih online) → tidak ada sinyal; detak setelah basi → 1 sinyal;
  - klaim job baru → 1 sinyal; klaim kosong / perpanjangan → 0 sinyal;
  - `topics_for("/api/rfid/roll-scans") == ["roll-scans"]`; `excluded("/api/rfid/printers/label-preview")`;
    `"rfid" in topics_for("/api/handheld/tag-writes")`.
- [ ] **Step 2:** Jalankan → GAGAL.
- [ ] **Step 3:** Pasang publish dan perbaikan klasifikasi.
- [ ] **Step 4:** Jalankan DS6 + DS1–DS5 + berkas `tests_mem` yang mengimpor modul yang diubah (cari dengan grep) → LULUS.
- [ ] **Step 5:** Commit `[DS-T16] Sinyal kejadian RFID: lintasan, transaksi gerbang, kasus, insiden, transisi perangkat,
  klaim cetak`.

### Task 17: Web — semua layar RFID mendengar sinyal

**Files:** Modify layar berikut (pemuat menerima `{quiet}`; pasang `useLive(topik, muatDiam, {anyEntity: true})`;
polling yang ada **dibiarkan apa adanya**; untuk layar berat, sinyal memanggil pemuat ringan, bukan muat penuh):

| Layar | Topik |
|---|---|
| `features/rfid/RfidTagsView.jsx`, `RfidPrintVerifyPanel.jsx` | `rfid`, `handheld`, `inventory` |
| `features/rfid/PrinterQueuePanel.jsx` (antrean + rincian job), `components/PrinterStatusWidget.jsx`, `features/wms/WmsHealthDashboard.jsx` | `rfid` |
| `features/rfid/RfidGateMonitorView.jsx` (pemuat ringan bacaan+ringkasan), `GateLiveVerdict.jsx` (`useGateStatus`), `GatePassageHistory.jsx` | `rfid` |
| `features/rfid/GateReviewQueue.jsx`, `GateReviewDetail.jsx` | `rfid` |
| `features/rfid/RfidSecurityPanel.jsx`, `U300Operations.jsx`, `RfidDevicesView.jsx`, `RfidLocationsView.jsx` | `rfid` (+`handheld` untuk perangkat) |
| `features/rfid/CycleCountPanel.jsx` | `rfid`, `cycle-count` |
| `features/wms/PendingCutsPanel.jsx` | `rfid`, `inventory` |
| `features/wms/liveWmsTopics.js` — `outbound` | tambah `rfid` |

Rincian job cetak dan rincian kasus periksa memakai `ids` (muat ulang hanya bila id-nya ada di sinyal atau sinyal tanpa
`ids`). Berkas yang mendekati 500 baris: logika ke pembantu (mis. `features/rfid/useRfidLive.js`).

- Test: `frontend/src/features/rfid/__tests__/liveRfid.test.js`

- [ ] **Step 1: Uji gagal:** `PrinterQueuePanel` (axios di-mock) — sinyal `rfid` → `GET /rfid/printers/queue` terpanggil
  lagi 1× tanpa spinner; `GateReviewQueue` — sinyal `rfid` → `GET /rfid/v2/ops/reviews` 1×; `RfidGateMonitorView` —
  sinyal `rfid` → pemuat ringan, **bukan** `GET /rfid/tags`; sinyal dari PT lain tetap memicu (anyEntity).
- [ ] **Step 2:** Jalankan → GAGAL.
- [ ] **Step 3:** Pasang di semua layar di tabel.
- [ ] **Step 4:** Uji ini + suite jest berkas yang diubah (`yarn test --watchAll=false rfid wms`) → LULUS; penjaga UI
  (`scripts/guardrails`) tidak bertambah pelanggaran.
- [ ] **Step 5:** Commit `[DS-T17] Layar RFID ikut sinyal`.

### Task 18: Handheld — Tulis Tag dan Pendaftaran ikut sinyal

**Files:** Modify `middleware/c72-app/app/src/main/java/id/kainnusantara/handheld/TagWriteActivity.java`,
`RegistrationActivity.java` (pola `onLive` + `livePending` seperti `ScanActivity`); Test `middleware/c72-app/tests/LiveTest.java`
(atau berkas uji host baru).

- Tulis Tag: daftar roll belum bertag dimuat ulang diam pada topik `inventory`/`handheld`/`rfid`; **ditunda** selama
  radio sedang menulis, dijalankan sekali sesudahnya.
- Pendaftaran: daftar yang diharapkan dimuat ulang diam pada `handheld`/`registration`, dengan aturan tunda yang sama.
- Pindai dokumen (`ScanActivity`) tidak diubah: sinyal Task 16 membawa `ids` dokumen sehingga pencocokan yang ada bekerja
  — buktikan dengan uji host.

- [ ] **Step 1:** Uji host gagal (sinyal saat menulis → tidak memuat; sesudah selesai → 1 muat).
- [ ] **Step 2:** Jalankan → GAGAL.
- [ ] **Step 3:** Pasang.
- [ ] **Step 4:** `test-host.ps1` dan `build-debug.ps1 -Lint` → LULUS.
- [ ] **Step 5:** Commit `[DS-T18] C5: Tulis Tag & Pendaftaran ikut sinyal`.

### Task 19: Bukti perluasan RFID

- [ ] **Step 1:** Perluas `scripts/uji_seketika/dua_sesi.js` (atau skrip baru di folder itu) dengan langkah RFID, data
  uji ber-tanda dan dibersihkan:
  - B membuka Operasi U300/monitor gerbang + antrean periksa; A menjalankan simulasi lintasan V2 → layar B berubah
    ≤ 2 dtk;
  - B membuka antrean printer; A membuat job cetak → baris muncul di B ≤ 2 dtk;
  - pengguna PT lain di layar RFID gudang yang sama **ikut** berubah (gudang bersama), pengguna di layar lonceng PT lain
    tidak menerima notifikasi PT ini.
- [ ] **Step 2:** Uji beban kecil: 20 lintasan simulasi berturut-turut → jumlah sinyal ≤ 3 per lintasan (dibuka,
  ditutup, transaksi) + 1 per dokumen sumber tambahan (lihat `/api/live/status` per jenis), tanpa overflow. (Diubah
  ulasan akhir perluasan I4: sinyal "lintasan dibuka" dari spec §13 menambah satu per lintasan.)
  Sertakan satu lintasan gerbang OUT dengan SJ (pemetaan shipment).
  Jalankan juga `backend/tests/test_prep_h_gate_worker.py` dan pastikan tidak ada "Task was destroyed but it is pending".
- [ ] **Step 3:** `tests_mem` berkas DS1–DS6 + berkas RFID/gate yang mengimpor modul yang diubah; jest `rfid wms live`;
  gate `--quick` di tumpukan terisolasi (putusan 21); catat di `2026-12-08-data-seketika-bukti.md` §8.
- [ ] **Step 4:** Commit `[DS-T19] Bukti perluasan RFID seketika`.

## Bagian 6 — Revisi radio C5 9 Des (spec §14, K-RFID-12/13/14)

Task 20, 21, 22 sejajar (berkas tak beririsan; antarmuka di spec §14). Task 23 sesudahnya, bersama pemilik.

### Task 20: Server — profil radio per mode, batch berpreset, roll asing lemah

**Files:** Modify `backend/services/handheld_core.py` (DEFAULT_PROFILE + validasi batas spec §14),
`backend/services/handheld_devices.py` (validasi `set_profile`), `backend/routers/handheld.py` (`BatchIn`: `range_preset`,
`power_dbm`, `excluded_reads`, `nearby_reads`), `backend/services/handheld_sync.py` (`_batch_session` untuk
`outbound_so`/`outbound_sample`: bacaan asing ber-RSSI < `strong_rssi_dbm` profil alat dipindah ke `nearby_reads`;
simpan `scan_ranges`, `excluded_reads` (+`roll_no` bila EPC dikenal), `nearby_reads` di sesi), endpoint loading-check
mengembalikan field baru. Berkas > 800 baris hanya baris kait; logika di modul baru bila perlu
(mis. `backend/services/handheld_range.py`). Test: `backend/tests_mem/test_HH_radio_mode.py`.

- [ ] **Step 1: Uji gagal:** profil bawaan memuat `range.outbound_so` & `locate_power_dbm` 30; `set_profile` menolak dBm
  di luar batas, preset tak dikenal, `strong_rssi_dbm` di luar −90..−30; batch cek muat dengan 1 EPC asing ber-RSSI −72
  (ambang −60) → tidak dihitung asing, tercatat di `nearby_reads`; RSSI −50 → asing (merah) seperti sekarang; bacaan tanpa
  RSSI → diperlakukan kuat (aman); `excluded_reads` tersimpan dengan alasan & tidak dihitung asing; `range_preset`/`power_dbm`
  tercatat di `scan_ranges`; batch tanpa field baru → perilaku lama persis; kirim ulang batch yang sama (idempoten) tidak
  menggandakan catatan.
- [ ] **Step 2:** Jalankan → GAGAL. **Step 3:** Implementasi. **Step 4:** Uji ini + berkas `tests_mem` handheld/loading-check
  yang ada → LULUS.
- [ ] **Step 5:** Commit `[DS-T20] Profil radio C5 per mode, batch berpreset, roll asing lemah = di sekitar`.

### Task 21: Web — layar "Radio C5" dan hasil cek muat

**Files:** Create `frontend/src/features/rfid/HandheldRadioModal.jsx` (tabel jenis tugas × Dekat/Normal/Jauh dBm, preset
bawaan, ambang sinyal kuat cek muat, daya & jeda tahan cari roll, daya tulis; simpan lewat
`PUT /api/handheld/devices/{id}/profile`; tombol hanya untuk izin `rfid_device.configure`); pasang tombol "Radio" pada baris
perangkat handheld di `RfidDevicesView.jsx`. Modify `frontend/src/features/wms/LoadingCheckPanel.jsx` (atau pembantu baru):
tampilkan jangkauan terakhir ("Normal · 10 dBm"), daftar **dikeluarkan operator** (roll, alasan, siapa, kapan) dan jumlah
**roll di sekitar**. Test: `frontend/src/features/rfid/__tests__/handheldRadio.test.js`.

- [ ] **Step 1: Uji gagal:** modal memuat profil, mengubah `outbound_so.normal` ke 12 → PUT berisi nilai itu; nilai di luar
  5–30 ditolak di layar dengan pesan; pengguna tanpa izin tidak melihat tombol; panel cek muat menampilkan alasan
  "Roll di sekitar, tidak dimuat" dari `excluded_reads`.
- [ ] **Step 2–4:** GAGAL → implementasi → LULUS (+ suite `rfid wms`, penjaga UI tidak naik).
- [ ] **Step 5:** Commit `[DS-T21] Layar Radio C5 per mode + hasil cek muat menampilkan bacaan dikeluarkan`.

### Task 22: C5 — preset jangkauan, asing kuat/lemah, keluarkan beralasan, cari roll peka, penghitung

**Files:** Modify `core/Profile.java` (baca `range`, `locate_power_dbm`, `locate_hold_ms`), `ScanActivity.java` (chip
Dekat/Normal/Jauh; daya preset dipasang saat buka & ganti, dikembalikan saat keluar; klasifikasi asing kuat/lemah →
abu-abu "Roll di sekitar"; aksi "Keluarkan" pada baris asing merah dengan pilihan alasan; field batch baru; penghitung
sesudah selesai = hasil terakhir), `core/Outbox.java` (field batch), `LocateActivity.java` + `core/LocateMeter.java`
(daya cari dari profil, jeda tahan dari profil). Logika baru yang bisa diuji di host → kelas `core/` baru
(mis. `core/RangeMode.java`, `core/ForeignClassifier.java`). Test: `tests/FlowTest.java` / `tests/CoreTest.java`.

- [ ] **Step 1: Uji host gagal:** preset bawaan per jenis dari profil (cek muat → normal 10 dBm); ganti preset → daya baru;
  tag asing RSSI −72 (ambang −60) → "di sekitar", tidak masuk bacaan kirim; −50 → asing merah; tanpa RSSI → merah;
  keluarkan dengan alasan → masuk `excluded_reads`, keluar dari bacaan; LocateMeter menahan nilai selama `locate_hold_ms`.
- [ ] **Step 2–4:** GAGAL → implementasi → `test-host.ps1` + `build-debug.ps1 -Lint` LULUS.
- [ ] **Step 5:** Commit `[DS-T22] C5: preset jangkauan per mode, asing kuat/lemah, keluarkan beralasan, cari roll peka`.

### Task 23: Uji alat bersama pemilik

- [ ] Pasang APK; di layar ERP "Radio C5" isi nilai hasil kalibrasi (daya cek muat untuk ±2 m, ambang sinyal kuat).
- [ ] Cek muat: roll asing 4–6 m tidak memblokir (abu-abu atau tak terbaca), roll asing dekat merah; keluarkan beralasan
  tercatat di ERP; preset Dekat/Normal/Jauh mengubah jangkauan dan tercatat; cari roll mendeteksi ≥ 6 m; penghitung sesudah
  TIDAK BERSIH benar. Catat di bukti §10; lalu bersihkan data uji UJI_HH.
