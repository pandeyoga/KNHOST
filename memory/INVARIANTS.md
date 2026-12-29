# 🛡️ INVARIANTS REGISTRY — Kain Nusantara ERP/WMS (Guardrail v2)

> **BACA INI DULU jika Anda sesi AI / kontributor baru.** File ini adalah **SSOT**
> dari invariant lintas-kelas-bug yang WAJIB dijaga. Tujuannya menutup masalah utama:
> *konteks hilang antar-sesi* + *kode tumbuh* → kelas bug lama muncul lagi di endpoint baru.
>
> **Aturan emas:** sebelum klaim "selesai", jalankan `bash scripts/gate.sh` dan pastikan **HIJAU**.
> Guardrail v2 memaksa invariant ini secara **statik + runtime** — melanggar = gate MERAH
> dengan pesan **APA + DI MANA + INVARIANT-ID**.

## Kenapa Guardrail v2 ada (pelajaran Sesi #074–#076)
Audit #074–#076 berulang menemukan pola **"green-but-broken" / META-GATE blindness**: gate lama KN
(`verify_data_integrity.py`, 122 invarian) sangat kuat pada **integritas DATA/GL**, tetapi **tidak pernah**
memeriksa **AuthN/AuthZ & isolasi entitas** di permukaan endpoint yang terus bertambah. Akibatnya #076
menemukan 6 endpoint tanpa login + IDOR baca/tulis lintas-entitas — **semuanya lolos** dari gate data.
Metodologi Guardrail v2 (diadaptasi dari proyek Rahaza Travel) mengubah aturan dari *"diingat developer"*
menjadi *"dipaksa analisis kode / uji perilaku"* — sehingga tak bergantung memori sesi.

## Daftar Invariant

| ID | Invariant | Kelas bug dicegah | Penjaga | Lapis | Allowlist / SSOT |
|----|-----------|-------------------|---------|-------|------------------|
| **INV-AUTH-01** | Tiap endpoint `routers/*.py` menegakkan auth (`require_permission`/**`require_any_permission`**/`require_role`/`current_user`/`entity_ctx`, tak ditelan try/except), kecuali publik terdaftar. Pencocokan enforcer memakai **batas kata** (2026-08-15: `require_permission` ≠ `require_any_permission`) + `--self-test` 8 kasus | endpoint tanpa login (AUTH-DOC-PREVIEW, AUTH-MASTER-LEAK #076) **dan** tuduhan-palsu pada enforcer sah (gate yang salah-tuduh akan dimatikan orang → penjaganya hilang) | `scripts/guardrails/verify_auth_coverage.py` (+`--self-test`) | STATIK | `PUBLIC_ALLOWLIST` di skrip |
| **INV-ENTITY-01** | Isolasi multi-PT: peran ter-scope entitas A tak boleh BACA/TULIS dokumen entitas B | IDOR lintas-entitas (IDOR-READ-SUBRES, IDOR-WRITE-INBOUND #076) | `scripts/guardrails/verify_cross_entity.py` | RUNTIME | data seed dua entitas |
| **INV-CONC-01** | Jalur uang/stok atomic: `amount_paid` TAK PERNAH > `grand_total` walau K request paralel (no TOCTOU) | race overpayment (KN-077-RACE-VBILL-PAY \u2014 pembayaran paralel over-bayar) | `scripts/guardrails/verify_concurrency.py` | RUNTIME | \u2014 |
| **INV-STATE-01** | Integritas state-machine SO: cancel melepas roll & task; state terminal tak bisa di-cancel; cancel-ulang idempoten | cancel tak lepas sumber daya / zombie-task / double-cancel | `scripts/guardrails/verify_state_machine.py` | RUNTIME | \u2014 |
| **INV-NUM-01** | Batas-nilai numerik: field money/percent/quantity/count di skema INPUT WAJIB `Field(ge=/gt=[/le=])` — tolak nominal negatif, persen>100, qty≤0 | MONEY-NEG / PCT-OVER / QTY-NONPOS (harga/limit negatif, diskon 999%, qty −5 masuk DB) | `scripts/guardrails/verify_numeric_bounds.py` | STATIK+RUNTIME | `ALLOW_NAMES` di skrip (lat/lng/sort/min_amount/max_amount); nominal yang memang boleh minus: `# minus-sah: <alasan>` di atas isiannya, NaN tetap ditolak |
| **INV-NUM-03** | NaN dan tak hingga ditolak semua isian angka di semua alamat, dari satu tempat (`backend/angka_sah.py`), dijawab 422 yang terbaca; kas menolaknya lagi di pintunya | `nan <= 0` dan `nan > sisa` sama-sama salah: kas, setoran, dan jumlah barang tersimpan tanpa nilai | `backend/tests_mem/test_GB_ANGKA_SAH.py` (menelusuri tiap isian angka tiap alamat) | RUNTIME | Isian yang juga menerima teks (`lebar: "1,5 m"`): teksnya diperiksa layanannya; alamat berisi kamus bebas: NaN sebagai angka ditolak, sebagai teks diperiksa layanannya |
| **INV-ENTITY-01 (ext)** | Perluasan isolasi multi-PT ke modul NON-FINANSIAL (CRM tulis, WMS ops, HR, RFID, cycle-count, konsolidasi, omnichannel) | IDOR baca/tulis lintas-PT di luar jalur finansial inti (mis. `GET /customers/{id}/credit-status` tanpa cek kepemilikan) | `scripts/guardrails/verify_nonfinancial_sweep.py` | RUNTIME | data seed dua entitas |
| **INV-GL-01** | Tiap `journal_entries` seimbang (Σdebit=Σkredit) + trial-balance global/per-entitas seimbang | JE tak seimbang / GL split | `scripts/verify_data_integrity.py` | DATA | — |
| **INV-DATA-01..NN** | 122 invarian domain (SSOT roll, reservasi, payment_status, dsb) | drift data & state | `scripts/verify_data_integrity.py` | DATA | — |
| **INV-5XX-01** | Endpoint mutasi `{id}` tak boleh 5xx pada input adversarial/salah-state (harus 4xx) | crash 500 (RET-500 #074) | `forensic/fa_s074_errorpath.py`, `forensic/fa_dark_sweep.py` | RUNTIME | payload di skrip |
| **INV-NAV-01** | Navigasi FE selaras SSOT nav | drift nav/role menu | `scripts/check_nav_map.py` | STATIK | `05_NAVIGATION_MAP`/config |
| **INV-NAV-02** | Registri alias layar (`frontend/src/config/viewAliases.js`, fase 3 · P1): `to` layar nyata (dirender router + ada di menu), tanpa rantai, alias non-`legacy` tetap punya rute cadangan `activeView === "<lama>"`, `nav` memuat `to`, peran yang dulu membuka id lama ⊆ peran tujuan, `since` terisi. Pelengkap runtime: `frontend/src/config/__tests__/roleReach.test.js` (baseline jangkauan peran dari konfigurasi SEBELUM fase 3) | layar duplikat dijadikan TAUTAN (keputusan pemilik 26 Okt) memutus deep link/notifikasi/papan antrean yang masih menunjuk id lama, atau diam-diam mencabut/menambah hak peran | `scripts/guardrails/verify_view_aliases.py` (+`--self-test` 8 kasus) | STATIK | `config/viewAliases.js` · `role_reach_baseline.json` |
| **INV-COMPLY-01** | file-size, `/api` prefix, env (bukan hardcode), testid, naming | tech-debt & drift lingkungan | `scripts/validate_compliance.py` | STATIK | skrip |
| **INV-UI-01** | Backdrop modal hanya menutup lewat gestur utuh di backdrop (`overlayDismiss()` atau cek `e.target === e.currentTarget`); isi dropdown Radix ber-portal WAJIB `stopPropagation()` | modal tertutup sendiri saat memilih opsi dropdown → isian pengguna hilang (FASE-E-UI-MODAL-CLOSE) | `scripts/guardrails/verify_modal_dismiss.py` | STATIK | `frontend/src/utils/overlayDismiss.js` |
| **INV-UI-06** | Dialog BAWAAN PERAMBAN (`alert`/`confirm`/`prompt`) dilarang di `frontend/src`; pengganti: `ErrorNotice` (galat) · `notifySuccess()` (berhasil) · `askConfirm/askReason/askText` (pertanyaan). `<ConfirmHost/>` WAJIB ter-mount di `src/index.js` | kotak bawaan memblokir seluruh halaman (operator kira aplikasi hang → klik dua kali), tak bisa diberi konteks/nominal, tak bisa MENUNTUT alasan untuk aksi uang/stok, bisa dibungkam permanen oleh peramban (lalu `confirm()` mengembalikan false TANPA bertanya → tombol tampak mati), dan tak terlihat agen uji | `scripts/guardrails/verify_blocking_dialogs.py` | STATIK | `frontend/src/services/confirmService.js`, `components/ConfirmHost.jsx`, `utils/feedback.js` |
| **INV-UI-07** | (A) setiap `<PaginationBar>` di `frontend/src` WAJIB menyetor `exportConfig` (pengecualian harus beralasan tertulis ≥20 karakter); (B) `utils/csvExport.js` wajib LULUS 20 uji PERILAKU yang dijalankan dengan Node: pemisah `;`, BOM UTF-8, escaping RFC 4180, desimal koma, anti CSV-injection, angka negatif tidak dirusak | (A) 12 daftar berhalaman ada dan **nol** bisa diunduh → pemilik menyalin layar 20 baris sekali angkat; daftar berhalaman BARU pasti lupa diberi tombol Unduh karena tak ada yang menahannya. (B) CSV rusak SENYAP: pemisah `,` membuat Excel wilayah Indonesia menumpuk semua kolom di kolom A; sel bermuatan `;`/kutip yang tak dibungkus MENGGESER seluruh kolom di kanannya (angka pindah kolom — tetap bisa di-SUM, hasilnya salah) sementara barisnya tampak wajar; desimal titik dibaca sebagai TEKS sehingga kolom tak bisa dijumlah; sel diawali `=`/`+`/`@` DIEKSEKUSI Excel sebagai formula padahal isinya dari isian pengguna | `scripts/guardrails/verify_list_export.py` (+`--self-test` 15 kasus, termasuk bukti-merah lapis perilaku) | STATIK + PERILAKU (Node) | `frontend/src/utils/csvExport.js`, `components/PaginationBar.jsx`, `hooks/usePagedList.js` (`fetchAll`) |
| **INV-UI-08** | Panel RINCIAN yang dipicu klik baris (state `selected`/`detailId`/`openId`/…) WAJIB **pop-up** (`<DetailModal>`/`<FormModal>`, atau komponennya sendiri merender `.modal-overlay` — termasuk bila overlay-nya ada di berkas ANAK) **atau berdampingan** dalam grid ≥2 kolom (rincian di SAMPING daftar). Diselipkan sebagai saudara di bawah daftar = MERAH; pengecualian harus beralasan tertulis ≥20 karakter | FASE P4 mewajibkan pop-up hanya untuk tombol **Buat**, jadi kelas bug yang SAMA tetap hidup untuk panel rincian dan lolos berkali-kali (dilaporkan pemilik berulang): terukur **9 layar** merender panel detail di bawah tabelnya. Pada `ar-aging` urutannya [tabel Piutang per Pelanggan] → [baris TOTAL] → [catatan kaki 3 baris] → [panel], sehingga setelah mengklik baris **tidak ada satu pun perubahan yang terlihat**; rinciannya ada tetapi di luar pandangan, dan semakin panjang tabelnya semakin jauh. Pengguna menyimpulkan kliknya tak berfungsi lalu mengklik baris LAIN — panel di bawah diam-diam berganti isi. Yang rusak bukan fungsinya melainkan **umpan baliknya**, dan tak ada galat yang menjelaskan | `scripts/guardrails/verify_detail_modal.py` (+`--self-test` 19 kasus, termasuk 2 kasus yang penjaganya PERNAH lewatkan sendiri) | STATIK (sadar-rujukan + sadar-indentasi) | `frontend/src/components/DetailModal.jsx` |
| **INV-UI-09** | Komponen PEMILIH (pemicu + pop-up dalam SATU komponen: `ProductSelect` · `MakloonSelect` · `PantoneFinder`) WAJIB merender pop-upnya lewat `createPortal(…, document.body)`; dan lapisan pop-up (`fixed inset-0` + `bg-black/`) tidak boleh berada di dalam blok `<label>` | Ketiga pemilih dipakai di dalam `<Field>` yang merender **`<label>`**. Aktivasi `<label>` **diteruskan peramban** ke kontrol yang dilabeli — yaitu tombol pemicunya sendiri. Akibatnya setiap kali pengguna memilih produk/mitra/warna: pilihan MASUK (benar) tetapi pop-upnya **terbuka kembali** dengan kotak cari kosong, dan lapisan pop-up itu menutupi tombol berikutnya (mis. **Lanjut** di Wizard Order Makloon) → alur berhenti tanpa satu pun galat. Terukur 2026-08-19 lewat peramban: **3 komponen × 9 tempat pakai**. `e.stopPropagation()` di kartu pop-up TIDAK menolong: React memasang pendengarnya di AKAR dokumen sedangkan `<label>` berada di antara target & akar, dan aktivasi label adalah perilaku PERAMBAN (bukan perambatan React) | `scripts/guardrails/verify_picker_portal.py` (+`--self-test` 16 kasus dua arah, termasuk 2 anti-tuduh-palsu untuk berkas yang SUDAH benar) | STATIK (komentar diupas, string DIPERTAHANKAN — penanda lapisan hidup di dalam `className`) | `frontend/src/components/{ProductSelect,MakloonSelect,PantoneFinder}.jsx` |
| **INV-UI-11** | RATCHET pop-up buatan sendiri (fase 3 · P1, L-03): jumlah `modal-card` + `fixed inset-0` per berkas `frontend/src` (komentar diabaikan; cangkang baku FormModal/DetailModal/ConfirmModal & `components/ui/**` dikecualikan) TIDAK BOLEH NAIK dari baseline; berkas BARU dengan pola itu = MERAH; turun = hijau (`--update` mengencangkan) | ±155 berkas merakit pop-up sendiri dengan perilaku Esc/klik-latar/kunci-gulir/rupa HP berbeda → di HP tombol Simpan di luar layar & form layar penuh baku tidak berlaku | `scripts/guardrails/verify_custom_modals.py` (+`--self-test` 9 kasus) | STATIK | `scripts/guardrails/baselines/custom_modals.json` · `components/FormModal.jsx` · `DetailModal.jsx` |
| **INV-UI-12** | RATCHET tab maksimal 2 tingkat (fase 3 · P1, L-01): tingkat 1 = HubTabs, tingkat 2 = `PageTabs`, saringan = `FilterChips`/KNSelect. Pola usang per berkas (pil hitam `rounded-full`+ternary `bg-[#1C1C1E]`, tombol-toggle `? "primary-button…" : "secondary-button…"`, `TabBtn`, `cfg-group-btn`) TIDAK BOLEH NAIK; berkas baru = MERAH | satu layar memuat 3–4 tingkat tab dengan 4 gaya berbeda (pil hub → tab → pil → tombol-toggle); Pengaturan ±20 pil membungkus 4–5 baris | `scripts/guardrails/verify_page_tabs.py` (+`--self-test`; 19 kasus bersama INV-UI-13/14) | STATIK | `scripts/guardrails/baselines/page_tabs.json` · `components/PageTabs.jsx` · `FilterChips.jsx` · `HubTabs.jsx` |
| **INV-UI-13** | Tiap hub di `config/hubTabs.js` paling banyak **tujuh** tab tampak (tanpa `hidden: true`; komentar diabaikan). Hub pada baseline tidak boleh melebihi angka baseline-nya (hanya boleh turun). Tab `lebur` menggantikan tab tujuannya, jadi tidak menambah. Batasnya dulu enam (MN-T1); tujuh sejak keputusan pemilik U09, 28 Des 2026 | hub tumbuh menjadi deretan tab yang membungkus, tanda dua pekerjaan dalam satu hub | `scripts/guardrails/verify_page_tabs.py` (+`--self-test`) | STATIK | `scripts/guardrails/baselines/hub_tab_limit.json` (kosong sejak PRODUK-1) |
| **INV-UI-14** | **Satu aturan tab** (U09, T-42): pindah isi halaman = bilah putih paling atas, sama entah layarnya satu (`PageTabs`) atau banyak (`HubTabs`); tab kedua = kepala kartu isinya; kartu angka di bawah tab atas; pil bulat hanya saringan atau isian; paling banyak dua tingkat. Letaknya dibaca `hooks/useTempatTab.js`, bukan dipilih layarnya | lima bentuk tab hidup bersama, letaknya ditentukan cara layarnya dibuat; pil dipakai sebagai tab karena aturan lama melarang tab kedua | `scripts/guardrails/verify_page_tabs.py` (+`--self-test`) · `components/__tests__/tempatTab.test.js` · letak nyata: `scripts/ui/ukur_keadaan.js`, butir "aturan tab" | STATIK + PERAMBAN | `components/PageTabs.jsx` · `HubTabs.jsx` |


| **INV-UX-01** | Baseline UX: tabel yang MENARIK datanya sendiri wajib punya keadaan memuat; daftar wajib punya penanganan KOSONG (kalimat penjelas, atau panel yang sengaja menyembunyikan diri); grafik wajib ber-penjaga kosong; nominal DI KOLOM wajib `tabular-nums` | "tidak ada data" dirender sebagai HALAMAN KOSONG tanpa satu kalimat → pengguna tak bisa membedakan belum-ada-data, sedang-memuat, dan gagal-memuat | `scripts/ux_audit.py --strict` (+ `--self-test` dua arah) | STATIK | `features/finance/financeShared.jsx` (`EmptyState`) |
| **INV-UI-02** | Nama entitas SELALU lewat helper bersama; id teknis (`ent_ksc`) tidak boleh tampil ke pengguna | 5 layar menampilkan `ent_ksc` / pilihan entitas Payroll KOSONG | `scripts/guardrails/verify_entity_label.py` | STATIK | `frontend/src/utils/entityLabel.js` |
| **INV-UI-03** | (A) setiap `<ErrorNotice>` WAJIB diberi prop `message`; (B) `ErrorNotice` menormalkan nilai bukan-string lewat `apiErrorText`; (C) modal yang menulis ke API WAJIB punya bilah error SENDIRI (bilah layar induk tertutup lapisan modal) | **KN-G9-ERR-SILENT (P1)**: layar G-8 & G-9 mengirim objek error axios lewat prop `error=` → komponen `return null` → SEMUA penolakan backend (alasan wajib · bukti wajib · kasus kembar · 403 entitas lain) tak terlihat; tombol terasa mati tanpa penjelasan sementara uji backend tetap 100% hijau | `scripts/guardrails/verify_error_notice.py` (+`--self-test` bukti-merah) | STATIK | `frontend/src/utils/apiError.js`, baseline migrasi `MODAL_BASELINE` (hanya boleh MENGECIL) |
| **INV-UI-04** | Field TURUNAN (dihitung endpoint DETAIL, sengaja tidak ada di respons DAFTAR) hanya boleh dibaca oleh berkas frontend yang MEMANGGIL endpoint detail itu sendiri; menumpang objek hasil daftar dilarang. Registry field ada di `DERIVED_FIELDS` | **KN-E9-SUPPLY-INVISIBLE (P1 senyap)**: pita "Dipenuhi dari Badan Usaha Lain" (E9.2 · US23/US24 — "diambil dari CV Kanda Suka lewat KSC/IC-00006") TIDAK PERNAH tampil karena `OrderDetailPanel` membaca `sel.interco_supply` sedangkan `sel` berasal dari `GET /dashboard` → `orders[]` yang tak memuat field turunan → `.length > 0` selalu 0, blok JSX di-skip tanpa error/layar merah/jejak konsol. Backend benar & POC E-9 hijau 44/44 (keduanya menguji endpoint detail, bukan sumber data layar). Risiko: permintaan beli KEDUA untuk barang yang sudah di jalan | `scripts/guardrails/verify_derived_fields.py` | STATIK | `frontend/src/features/orders/OrderIntercoSupplyPanel.jsx` (pola rujukan: panel mengambil datanya sendiri) |
| **INV-HOME-01** | Angka KPI beranda WAJIB sama dengan kenyataan: (A) `approvals_pending` == `approvals.total` di payload yang sama; (B) tiap baris == hitung-ulang MANDIRI dari MongoDB oleh gate (opini kedua); (C) bila ADA dokumen menunggu keputusan, KPI tidak boleh 0; (D) tiap baris menunjuk `view` yang ADA di `AppViewRouter.jsx`; (E) tiap koleksi antrean HARUS ada di DB; (F) tiap antrean punya pasangan hitung-ulang di gate | **KN-F3-KPI-LIES (P1 senyap)**: KPI "Persetujuan Menunggu" di Control Tower & Beranda Manajer memakai `approval_service.get_pending_approvals_count()` yang menghitung koleksi `approval_requests` — koleksi yang **tak pernah diisi siapa pun** (`create_approval_request()` nol pemanggil). Angkanya **selalu 0** sementara daftar rincian di layar yang sama berbunyi 6 dan kenyataan 17 dokumen menunggu (1 SO · 3 PO · 2 harga khusus · 1 PR · 1 retur jual · 2 retur beli · 1 amandemen · 1 opname · 1 spesifikasi · 3 sample · 1 pesanan khusus). Tidak ada error, tidak ada uji gagal: orang yang pekerjaannya MENYETUJUI membaca "0" lalu pulang. Termasuk kelas "salah nama koleksi" (`amendments` vs `doc_amendments` → satu antrean hilang tanpa pesan) | `scripts/guardrails/verify_home_kpi.py` (+`--self-test` bukti-merah) · `backend/test_core_role_access_poc.py` G3/G6 | RUNTIME | `backend/services/approval_backlog_service.py` (`QUEUES` = SSOT definisi antrean) | · **(G)** daftar "paling lama menunggu" hanya dari antrean ber-hitungan >0 & layar nyata · **(H)** PAPAN PO CUSTOM: `special_orders_waiting` **WAJIB ADA untuk beranda `admin`** (D1 2026-08-25 — dulu invarian H seluruhnya DILEWATI bila kuncinya dihapus: pagar yang bisa dimatikan dengan menghapus datanya bukan pagar), jumlahnya == baris antrean `special_order`, dan bila `count > len(rows)` payload WAJIB mengirim `shown`/`hidden`/`truncated` (B2 — judul "(12)" di atas 10 baris tanpa penanda = angka yang tak cocok dengan daftar di layar yang sama)
| **INV-AGING-01** | FIELD UMUR TUNGGU TIDAK BOLEH DITEBAK: setiap kandidat field di `approval_backlog_service.AGING_META[*]` (`since`/`number`/`title`, selain `created_at`) WAJIB terbukti nyata — muncul di ≥1 dokumen koleksi antreannya ATAU disebut sebagai kunci tulis di kode backend | **B1 (2026-08-24, P1 senyap)**: baris `special_order` membaca umur dari `submitted_at`/`approval_requested_at` yang NOL jalur tulis → seluruh dokumen `null`, umur diam-diam jatuh ke `created_at` (dokumen lama-draf dilaporkan jauh lebih tua) DAN pengurutan papan memakai field null sehingga `limit(10)` memotong dokumen yang PALING TUA. Mongo tidak protes untuk field yang tak ada — tak ada galat, tak ada uji gagal. Saat penjaga ini pertama dijalankan ia menemukan 3 field tebakan LAIN: `sales_orders.submitted_for_approval_at`, `warehouse_transfers.dest_warehouse_name`/`source_warehouse_name` (dua terakhir field TURUNAN saat dibaca, bukan tersimpan) | `scripts/guardrails/verify_aging_fields.py` (+`--self-test` bukti-merah) · `backend/test_core_papan_po_custom_poc.py` P1/P2 | STATIK+DATA | `backend/services/approval_backlog_service.py` (`AGING_META`) |
| **INV-RCV-01** | Jejak konversi penerimaan LENGKAP: setiap `wms_tasks.scan_log[].uom_trail` yang ada wajib punya `doc_uom`, `doc_qty>0`, `task_uom`, `task_qty>0`, `factor>0` | jejak D-07 setengah jadi → asal angka stok tak bisa diaudit | `scripts/verify_data_integrity.py` (`layer_receiving_uom_invariants`) | DATA | — || **INV-RCV-02** | Matematika konversi konsisten: `doc_qty × factor == task_qty` **dan** `task_qty == scan_log[].actual_qty` | angka di layar ≠ angka yang masuk stok (salah kali/bagi satuan supplier) | `scripts/verify_data_integrity.py` | DATA | toleransi pembulatan 0,05 |
| **INV-RCV-03** | Sumber faktor SAH (`same_unit\|supplier_item\|fixed_uom\|product_override\|global_rule\|formula_gsm_width\|hop_base`); `source==supplier_item` ⇒ `supplier_item_id` menunjuk `supplier_items` yang ADA; `receive_uom_trails[]` sinkron dengan `scan_log` | faktor "karangan" / referensi katalog supplier mati / akumulasi jejak melenceng | `scripts/verify_data_integrity.py` | DATA | — |
| **INV-ROLL-01** | IDENTITAS ROLL. **KODE:** (K1) nama kanonik nomor roll hanya `roll_no` — `roll_number` dilarang di `backend/routers`, `backend/services`, `frontend/src`; (K2) tiap `inventory_rolls.insert_one/many` wajib menyebut `roll_no` di fungsi yang sama ATAU lewat pintu `insert_child_roll()`; (K3) nomor hanya dari pengalokasi bersama (`next_roll_no`/`child_roll_no`) atau dari isian pengguna — dilarang dari `count_documents`, `new_id()` acak, atau penghitung LOKAL. **DATA:** (D1) tiap roll ber-`roll_no` tak kosong; (D2) tiap roll ber-`unit` tak kosong; (D3) nol dokumen bersisa field `roll_number`; (D4) nol nomor kembar | Nomor roll = identitas kain di dunia nyata (dicetak di label, dipindai di rak, dicari di layar). Ia dibuat di **9 tempat dengan 4 cara** dan tak pernah dijaga: (a) `return_service` menulis ke `roll_number` sehingga **setiap roll hasil retur pelanggan tampil TANPA nomor** di Daftar Roll/CSV/pencarian dan tanpa `unit` (terukur 1 dari 59 roll). Drift-nya bertahan lama karena field yang salah **punya pembacanya sendiri** (`ReturnQuarantinePanel.jsx` membaca `.roll_number`; dua service memakai `roll_no or roll_number` sebagai kompensasi) → satu layar tampak benar, layar lain kosong, nol error, nol uji gagal. (b) **nomor kembar**: penghitung lokal `seq={"n":0}` selalu mulai `RL-00001` tiap pemanggilan · `count_documents({})+1` menabrak begitu ada roll di-consume/dihapus atau ber-prefix lain · potongan roll menyalin dokumen induk (`dict(roll)`) sehingga mewarisi nomornya. Terukur **3 nomor dipakai 10 roll**, termasuk `RL-00002` yang dipegang **DUA badan usaha** (KSC 140 yard & Kanda 7 yard) dan `RL-00042` oleh 4 roll — operator yang memindai nomor itu tak bisa tahu kain mana yang ia pegang | `scripts/guardrails/verify_roll_identity.py` (+`--self-test` 14 kasus: 6 bukti-merah & 8 anti-tuduh-palsu). Bukti-merah pada kode sebelum perbaikan: **19 pelanggaran** (7 K1 · 8 K2 · 4 K3); lapisan DATA dibuktikan memerah untuk D1–D4 dengan nol residu | STATIK (komentar diupas, **string DIPERTAHANKAN** — kunci dict hidup di dalam literal string) + DATA | `backend/services/roll_service.py` (`next_roll_no`/`child_roll_no`/`insert_child_roll` = SSOT penomoran) · migrasi data lama `scripts/migrate_roll_no_canonical.py` |

| **INV-REF-04** | **MENGHAPUS DOKUMEN WAJIB MENYAPU TAUTAN BALIKNYA.** `doc_refs_service.link()` menulis relasi DUA ARAH, jadi tiap `db.<koleksi>.delete_one/delete_many` pada koleksi ber-`refs` (34 koleksi, dibaca dari registry `DOC_TYPES`) WAJIB berada di fungsi yang juga memanggil `unlink_all()`/`safe_unlink_all()`. Nama koleksi wajib bisa dipastikan STATIK (literal/konstanta modul, termasuk lintas-modul `db[cs.COLL]`); yang dinamis harus terdaftar di `DYNAMIC_OK` beserta alasannya. POC/skrip uji dibebaskan dari aturan per-fungsi tetapi WAJIB memanggil `poc_stock_guard.sweep_ghost_refs()` di cleanup-nya — dan itu ditagih oleh lapisan RUNTIME di `gate_residue.py --check` | Kewajiban "sapu tautan balik" tak pernah ditulis di mana pun, jadi dokumen yang MASIH HIDUP memegang ref ke dokumen yang sudah tidak ada dan panel **"Referensi Dokumen"** dengan tenang menawarkan tautan yang menuju **404**. Terukur 2026-08-21: **5 titik PRODUKSI** (amandemen PO menghapus inbound `wms_tasks` = doc_type `grn` yang sudah bertaut ke PO-nya · hapus retur beli draf · hapus kontrak supplier · 2× rollback transfer saat SO gagal) dan **4 POC** (E-7 · FASE T · G-9 · G-6b). Gejala yang menghentikan sesi sebelumnya: `audit_doc_refs --strict` → *"Tautan menggantung: 2 temuan"* (`internal_requests KSC/PIN-00003 --fulfilled_by--> interco_transaction` ×2) yang juga MENJATUHKAN **POC P-0** — POC memerah karena kesalahan POC LAIN. Tak satu pun dari 237 invarian menangkapnya, dan `gate_residue` buta karena koleksinya tak dipantau. Lebih buruk: di `gate.sh` `audit_doc_refs` berjalan SEBELUM semua POC, jadi hantu yang ditinggalkan POC baru terlihat pada gate BERIKUTNYA — satu putaran terlambat, saat tak ada lagi yang menghubungkannya dengan penyebabnya | `scripts/guardrails/verify_ref_unlink.py` (+`--self-test` **8 kasus dua arah**, termasuk 2 anti-tuduh-palsu & 1 kasus "kata `unlink_all` cuma di komentar"). Bukti-merah pada kode SEBELUM perbaikan: **5 pelanggaran** di 4 berkas produksi. Lapis RUNTIME: `scripts/gate_residue.py --check` (tautan menggantung TIDAK pernah diabaikan, bahkan dengan `--ignore-trails`) · `scripts/audit_doc_refs.py --strict` §C | STATIK (`ast`, bukan regex — komentar & string tidak bisa mengelabui) + RUNTIME | `backend/services/doc_refs_service.py` (`unlink_all`/`safe_unlink_all`/`dangling_refs` = SSOT) · `backend/poc_stock_guard.py` (`sweep_ghost_refs` untuk POC) · alat diagnosis `scripts/ukur_residu_poc.py` |
| **INV-PERF-01** | `to_list(n)` dengan **n > 20000** DILARANG di kode produksi backend (memuat seluruh koleksi ke memori lalu menyaring di Python). Ratchet: angka hanya boleh TURUN; kejadian baru wajib alasan ≥20 huruf di `ALLOWLIST`; entri allowlist yang kodenya sudah bersih → MERAH juga | T-03 audit 2026-09: 63 lokasi `to_list(≥20000)`, `product_sales_velocity` memuat semua `inventory_movements` untuk memilih 2 jenis mutasi | `scripts/guardrails/verify_to_list_bound.py` | STATIK | `ALLOWLIST` di skrip (18 lokasi warisan ber-alasan "hutang T-03") |
| **INV-DOC-01** | `CODEBASE_MAP.md` (bacaan TIER 0) WAJIB dihasilkan `scripts/gen_codebase_map.py`; angka router/endpoint/service/koleksi di peta menyimpang >10% dari hitung ulang → MERAH; tanpa penanda generator (disunting tangan) → MERAH | T-07 audit 2026-09: peta v1.0 (28 Mei) 25 router/106 endpoint vs nyata 122/1.120; `hash_password` disebut SHA256 padahal bcrypt | `scripts/guardrails/verify_codebase_map.py` | STATIK | — (jalankan ulang generator) |
| **INV-PAY-VOCAB-01** | Kosakata **cara bayar** (`transfer · cash · tunai · giro · qris · kontan`) hanya dari satu daftar induk: layar lewat `frontend/src/config/paymentMethods.js` (`usePaymentMethods(arah)`), server lewat `backend/services/payment_method_service.py` (`normalize`, `is_cash`). MERAH bila berkas layar menulis pilihan `{ value: "<kata>" }` / larik ≥ 2 kata, atau berkas server menulis himpunan/tuple/list ≥ 2 kata berbeda. Pengecualian beralasan (termin, kategori kas, jenis pengembalian retur, jenis rekening); pengecualian basi = MERAH | PM-T1: delapan layar menulis daftar sendiri (kwitansi `cash`, tagihan pemasok `tunai`, …) dan server membedakan tunai dengan empat himpunan berbeda — cara bayar yang dimatikan untuk satu PT tetap muncul di layar lain, kata yang sama tersimpan dua bentuk | `scripts/guardrails/verify_payment_vocab.py` (+`--self-test` 18 kasus dua arah) | STATIK (`ast` untuk server) | `FE_PENGECUALIAN`, `BE_PENGECUALIAN` di skrip |
| **INV-ATOMIC-01** | Endpoint tulis ≥2 koleksi substantif WAJIB (a) `services/atomic_claim.claim()` SESUDAH validasi 400 & SEBELUM tulisan turunan, tulisan akhir mencabut `saga_lock` (`finish_set`/`$unset`/`so_transition`), ATAU (b) CAS: `find_one_and_update` induk berprasyarat `status` + turunan idempoten, ATAU (c) alasan ≥20 huruf di `REVIEWED` (`none`: alasan menyebut MENGAPA ulangan & balapan aman, bukan sekadar "aman"), ATAU (d) `unit`: alasan `"<ID unit>: <alasan ≥20 huruf>"`, sah hanya bila ID ada di `docs/blueprint/INDEKS_UNIT.md` dan statusnya di `STATUS.md` belum `selesai`/`tervalidasi` (unit selesai → MERAH sampai diganti mekanisme nyata). Kunci `REVIEWED` = (berkas router, `"METODE /path persis"`) dan dicocokkan SAMA PERSIS (PK-33); pola `claim`/`cas` juga sah di fungsi pembantu modul router yang sama yang dipanggil endpoint (satu tingkat). Pencacah (`scripts/inventaris_multi_koleksi.py`) menghubungkan pemanggilan ke fungsi layanan HANYA lewat impor nyata di berkas router (bukan nama polos), berkas dibaca berurutan; penelusuran satu tingkat → angka batas bawah. "BELUM DITINJAU" RATCHET (`BASELINE_UNREVIEWED` hanya turun). Kunci menggantung TERLIHAT di `GET /api/saga-locks` & bisa dilepas admin — bukan menulis dua kali diam-diam. **G7-T3:** setiap aksi yang mengunci dokumen (`claim*`, `kunci_baru`) punya nasib tertulis bila prosesnya mati: `niat.PELANJUT_KUNCI` (diteruskan), `niat.LEPAS_OTOMATIS` (dilepas), atau `TANPA_PELANJUT` di pemeriksanya (beralasan, hanya boleh berkurang). **G7-T:** proses yang kuncinya sudah diteruskan pihak lain berhenti menulis (`services/pegangan.py`, dipasang `db.py`); `kunci_baru` di luar `claim` wajib diikuti `pegangan.pegang_kunci` atau `niat.akibat` (`tests_mem/test_GB_G7T_impor_lokal.py`) | T-01 audit 2026-09 (keputusan Opsi B — saga, tanpa replica set): resolve-escalation melepas roll 2× saat ulang-jalan; 87 endpoint multi-koleksi tanpa penjaga. PK-33 (DB-01): pencacah lama mencocokkan nama polos (`@router.delete` dihitung menulis `ocr_samples` di 52 endpoint) dan entri `REVIEWED` berupa potongan path menutupi endpoint lain → angka berubah-ubah, 5 ketidakcocokan palsu | `scripts/guardrails/verify_atomic_claim.py` (+`--self-test` 64 kasus dua arah) | STATIK | `REVIEWED` di skrip (mekanisme + alasan per endpoint) |
| **INV-POST-01** | Jurnal dokumen hanya lewat pintu tahan-gagal `gl_service.post_durable` (status jurnal dokumen ditulis dari HASIL posting: `posted` · `failed` · `not_required`) dan jenis dokumennya terdaftar di `services/posting_registry.py::KINDS` (panel Posting Gagal + jalur ulang). MERAH bila: fungsi `post_*`/`reverse_*`/`pay_payroll_run` di `gl_service` tanpa jenis registri (kecuali `TANPA_DOKUMEN` beralasan); pemanggilan fungsi itu di `routers/`/`services/` di luar argumen `post_durable(...)`/`post_cash_durable(...)`; `_insert_entry` dari luar `gl_service` bertambah; jenis registri berkoleksi tak dikenal `verify_contract.py` atau `retry` bukan fungsi. Ratchet ber-pemilik: garis dasar hanya turun, baris basi = MERAH | PK-18 (GL-02, GL-12, IV-04): jurnal gagal hilang diam-diam — faktur pemasok, landed cost, langkah makloon, susut potong, batal kwitansi, aset hanya mencatat galat di log; surat jalan menulis `posted` tanpa melihat hasil | `scripts/guardrails/verify_posting_coverage.py` (+`--self-test` 13 kasus dua arah, `--lapor`) | STATIK (`ast`) | `baselines/posting_coverage.json` (kolom `pemilik` wajib), `TANPA_DOKUMEN` di skrip |
| **INV-LC-01** | Voucher biaya masuk `applied`/`paid` ber-`capitalization` (potret PK-26, tidak dihitung ulang): `inventory_amount + wip_amount + expensed_amount` = `allocated_total` dalam sen, tiap porsi ≥ 0, dan jurnal `landed_cost` voucher ber-`gl_status: posted` berkredit sama dengan jumlah itu. MERAH bila pecahan ≠ nominal teralokasi atau jurnal ≠ potret | PK-26 (IV-01, K-05): landed cost roll yang sudah terjual dulu ikut menaikkan 1-1300 sehingga rekonsiliasi persediaan bergeser | `scripts/verify_data_integrity.py` `layer_gl_invariants` GL-6 (uji `backend/tests_mem/test_PK26_landed_cost.py::test_PK26_invarian_INV_LC_01`) | DATA | — |
| **INV-CASH-01** | Transaksi kas (`cash_transactions`) hanya lahir dari SATU pembuat `services/cash_ledger.create_cash`: periode diperiksa sebelum tulisan, rekening wajib (rekening aktif milik PT dokumen, atau rekening tunggal PT untuk jenis kasnya), id tetap dari rujukan (`cash_` + SHA-1 `ref_type|ref_id|direction|seq`), jurnal selalu lewat `gl_service.post_cash_durable`. MERAH bila di `backend/` (kecuali `tests/`, `tests_mem/`, `scripts/`, `bootstrap.py`, `seed_*.py`, `test_*.py` akar): `cash_transactions.insert_one/insert_many/replace_one` atau `update_one(…, upsert=True)` di luar `cash_ledger.py`; pemanggilan `post_cash_transaction`/`_post_cash_transaction` di luar `gl_service.py`; `post_cash_durable` di luar `cash_ledger.py`/`posting_registry.py`; definisi `_next_cash_number` | PK-20 (SL-11): dua pintu jurnal kas hidup bersama (satu tanpa penanda gagal), kas tanpa rekening tidak masuk saldo rekening mana pun, refund retur menyimpan kode akun di field rekening, empat salinan pemberi nomor kas | `scripts/guardrails/verify_cash_single_door.py` (+`--self-test` 15 kasus dua arah, `--lapor`) | STATIK (`ast`) | garis dasar `baselines/cash_single_door.json` hanya selama serah-terima (a) |
| **INV-CASH-02** | Akun kas di baris jurnal hanya dari SATU pembantu `gl_service.akun_kas(entity_id, account_id, cash_type, akun_lama=…)` (sub-akun rekening bila PT memakai akun per rekening, selain itu akun lama) atau pembungkusnya (`akun_kas_tanpa_dokumen` — jalur tanpa dokumen kas: akun lama + `ref.kas_belum_tertaut` di PT aktif, `cash_ledger.akun_refund`, `interco_money_service.akun_kas_bank`). MERAH bila di `backend/` (pengecualian folder sama dengan INV-CASH-01): string harfiah tepat `"1-1100"`/`"1-1110"`, nama `ACC_KAS_BESAR`/`ACC_KAS_KECIL` dibaca, atau kunci pemetaan tepat `kas_bank.kas_besar`/`kas_bank.kas_kecil` — di luar `PENGECUALIAN` skrip (bagan akun bawaan & konstanta, pembantu itu sendiri, katalog Pemetaan Akun, pembaca saldo/piutang, pemilih refund, teks uji asisten; tiap baris beralasan); pengecualian basi = MERAH | Kas & Bank bagian 1 (§5.1, builder check butir 8.1): jalur antar-PT, gaji lama, refund retur, penjualan tunai menulis 1-1100/1-1110 sendiri → kas rekening masuk akun lama, saldo sub-akun ≠ buku kas rekening | `scripts/guardrails/verify_akun_kas_satu_pintu.py` (+`--self-test` 13 kasus dua arah, `--lapor`) | STATIK (`ast`) | — |
| **INV-CFG-KONV** | KONVENSI KUNCI PENGATURAN (G2-D, 4c). Setiap kunci registry BARU menulis `permission=` (izin pengubah), `scopes=` (lingkup grup/PT), dan `bertanggal=` (dibaca pada tanggal dokumen atau tidak) di `E(...)` — bukan bawaan diam-diam (`config_registry.eksplisit(key)`). Garis dasar hanya boleh menyusut: butir yang kuncinya hilang atau kini menulis bidangnya = MERAH | Kunci baru yang diam-diam mewarisi izin pengubah, lingkup, atau arti tanggal (audit 29 Nov 08-IZ-08) | `scripts/guardrails/verify_config_convention.py` (+ `--self-test`) | STATIK | `scripts/guardrails/data/konvensi_kunci_lama.json` (kunci lama di `99bf0e7`; 525 sesudah G2-fix) |
| **INV-ROLE-03** | WEWENANG DI BACKEND DARI IZIN, BUKAN NAMA/KATEGORI PERAN (G2-C1 Fase 0). Panggilan `role_in(…)`, `category_of(…)`, dan perbandingan `== / != "admin"` per berkas `backend/**/*.py` (pohon AST; komentar & teks dokumen tidak terhitung) hanya boleh TURUN; berkas baru dengan jumlah > 0 = MERAH. Tata letak murni ditandai `# tata-letak: <alasan>` | Peran kustom tanpa acuan yang diberi izin tetap ditolak karena kode memutus dari nama/kategori peran (audit 06 `docs/audit/permintaan-pemilik-2026-11-29/06_asumsi_nama_peran.md`; prinsip pemilik 29 Nov) | `scripts/guardrails/verify_role_gate_api.py` (+ `--self-test`, `--list`, `--update` untuk mengencangkan) · gate `scripts/gate.sh` | STATIK (`ast`) | `scripts/guardrails/baselines/role_gate_api.json` (64 gerbang sesudah G2-fix; jangkar Admin X1–X3 audit 06 sengaja tetap) |
| **INV-SCOPE-02** | PINTU YANG MEMUAT DOKUMEN BER-PAGAR MEMANGGIL PAGARNYA (G1-E). Rute yang mengambil dokumen terdaftar memanggil pagar badan usaha dan pagar pemilik lewat `owner_scope.ambil_dokumen` / `saring_daftar`; tanpa dokumen ber-pagar tulis `# tanpa-pagar: <alasan>` di fungsinya | Sales membuka, mendaftar, atau mengubah dokumen sales lain dan PT yang tidak ditugaskan lewat pintu yang lupa menulis saringannya | `scripts/guardrails/verify_doc_fence.py` (+ `--self-test`, `--list`, `--update`) · gate · matriks `backend/tests_mem/test_GB_G1-E_cakupan_pemilik.py` | STATIK (`ast`) | `entity_scope.OWNER_SCOPE` + `services/owner_scope.py`; garis dasar `baselines/doc_fence.json`, hanya menyusut |
| **INV-ALAMAT-01** | ALAMAT PELANGGAN DIPILIH LEWAT SATU PEMILIH (G2-A), bukan `addresses[0]` atau pencari alamat utama buatan sendiri | Surat jalan dan faktur memakai alamat yang sudah diarsipkan atau bukan alamat utama; layar rusak saat pelanggan belum punya alamat | `scripts/guardrails/verify_pemilih_alamat.py` (+ `--self-test`) · gate | STATIK | `services/customer_identity.py` dan `frontend/src/utils/alamatPelanggan.js`; tanpa pengecualian |
| **INV-JUAL-01** | ANGKA PENJUALAN DIJUMLAHKAN DI SATU TEMPAT (G5-A): Pesanan dan Terkirim lewat `services/definisi_penjualan.py`; penjumlahan lain didaftarkan beserta alasannya | Beranda, laporan, dan daftar pesanan menampilkan "penjualan" yang berbeda untuk toko dan bulan yang sama | `scripts/guardrails/verify_definisi_penjualan.py` (+ `--self-test`) · gate | STATIK | daftar `SAH` beralasan di penjaganya, jumlahnya hanya boleh turun |
| **INV-LOT-01** | ROLL UNTUK PESANAN PENJUALAN DICADANGKAN LEWAT SATU PINTU (G1-D), `services/alokasi_pesanan.py`, dengan toko, kota, aturan lot, dan mutu terendah tokonya (LN-012, `stok_pilih_roll.alasan_batas`); baris kekurangan disimpan lewat `simpan_pesanan` | Sisa pesanan toko wajib satu lot terisi lot lain tanpa bertanya; toko yang meminta A mendapat roll B; roll tetap tertahan untuk pesanan yang sudah tidak membutuhkannya | `scripts/guardrails/verify_alokasi_pesanan.py` (+ `--self-test`) · gate | STATIK | `roll_service.py` (mesinnya) dan `manual_issue_service.py` (barang keluar tanpa pesanan) |
| **INV-STATUS-01** | STATUS DOKUMEN BERNOMOR DITULIS LEWAT SATU PINTU (G2-B), `services/pintu_status.py`, supaya tiap perpindahannya tercatat di `doc_events`; nama status layar = kamus server `doc_status_registry.py` | Dokumen pindah tahap tanpa jejak; giliran kerja tidak muncul atau tidak hilang; satu status bernama dua di dua layar | `scripts/guardrails/verify_pintu_status.py` (+ `--self-test`) · gate | STATIK | tulisan lama di `baselines/pintu_status.json`, hanya boleh turun |
| **INV-UI-15** | LAYAR MEMAKAI KOMPONEN BAKU (U1): tombol, kartu, tabel, jendela, warna hex, dan pola buatan sendiri per berkas `frontend/src` hanya boleh berkurang | Satu jenis komponen punya puluhan gaya, jadi tiap layar tampil berbeda (temuan pemilik UI-P01 s.d. UI-P13) | `scripts/guardrails/verify_ui_baku.py` (+ `--self-test`, `--update`) · gate | STATIK | katalog `docs/gelombang-besar/KOMPONEN.md`; garis dasar di `baselines/`, hanya menyusut |
| **INV-UI-LUAR-01** | HALAMAN HANYA MEMUAT BERKAS DARI SERVER SENDIRI (G1-G): tidak ada skrip, gaya, huruf, atau bingkai dari pihak luar | Skrip luar berjalan dengan hak aplikasi dan bisa membaca gaji, harga pokok, serta data pelanggan | `scripts/guardrails/verify_tanpa_skrip_luar.py` (+ `--self-test`, `--build`) · gate | STATIK | tanpa pengecualian; skrip luar = keputusan pemilik |
| **GL-SCRAP** | Roll `damaged` ber-`writeoff_je_id` yang belum dibalik (`writeoff_reversed` bukan benar) bernilai 0 (`length_remaining × (unit_cost \| base_unit_cost)` = 0 dalam sen). KUNING (WARN) bila ada yang masih bernilai | PK-27 (IV-02): scrap retur menerbitkan jurnal hapus-buku tetapi roll `damaged` tetap bernilai penuh dan ikut dinilai rekonsiliasi, sehingga nilai roll > saldo 1-1300 | `scripts/verify_data_integrity.py` `layer_gl_invariants` GL-7 (uji `backend/tests_mem/test_PK27_biaya_roll.py::test_PK27_invarian_GL_SCRAP`); pembangun ulang `scripts/migrasi_pk27_biaya_roll_scrap.py` (H3) | DATA | — |



> **Belum tergerbang (kandidat perluasan, lihat BUG_REGISTRY):** rekonsiliasi **AR** (GL 1-1200 vs subledger —
> temuan AR-GL-DRIFT #076 tak terpantau gate) dan **COGS-ZERO** (baru WARN, belum FAIL).

## Cara menambah invariant baru
1. Tambah penjaga di `scripts/guardrails/verify_*.py` (statik lebih disukai; runtime bila perlu perilaku).
2. Daftarkan di tabel ini + tambahkan ke `scripts/gate.sh` (blok STATIK atau RUNTIME).
3. Sertakan **self-test**: buktikan penjaga MERAH saat invariant dilanggar, HIJAU saat benar.
4. Pengecualian sah harus **eksplisit + beralasan** di allowlist (jangan pernah lolos diam-diam).

## Prinsip anti "hijau-palsu"
Penjaga harus benar-benar menangkap pelanggaran. `verify_auth_coverage.py` & `verify_cross_entity.py`
telah di-self-test terhadap temuan NYATA #076: keduanya **MERAH** pada bug yang belum diperbaiki
(6+ endpoint tanpa auth; 4 kebocoran lintas-entitas) — bukti penjaga bekerja, bukan hijau-palsu.

Gate baru **#079** juga di-self-test terhadap kondisi NYATA:
- `verify_numeric_bounds.py` — **positive control** (`POST /uoms factor_to_base=-1 → 422`, karena `Field(gt=0)`) MEMBUKTIKAN harness sah; lalu MERAH pada 82 field INPUT tanpa bound + 3 leak runtime (credit_limit −5jt, price −1000, dp_percent=999 semua diterima 200 & tersimpan).
- `verify_nonfinancial_sweep.py` — MERAH murni pada `GET /customers/{id}/credit-status` (aktor sales entitas-lain, customer BUKAN miliknya → tetap 200), sementara 360/followup/credit-override benar 403 → membuktikan gate membedakan leak asli vs guard yang bekerja (bukan hijau-palsu / bukan merah-palsu).

Gate baru **Fase E** juga di-self-test terhadap kondisi NYATA:
- `verify_modal_dismiss.py` — MERAH pada backdrop bergaya `onClick={onClose}` mentah (dibuktikan
  dengan berkas uji sintetis: 1 pelanggaran dari 27 cek), HIJAU setelah seluruh 21 backdrop memakai
  `{...overlayDismiss(...)}`. Kelas bug ini NYATA terjadi: memilih supplier di modal
  "Impor Massal Barang Supplier" menutup modal (opsi dropdown yang menjorok berada di atas backdrop,
  plus event React portal merembet ke ancestor React) — lolos dari SEMUA gate lama karena gate lama
  tidak pernah memeriksa perilaku UI.

Gate baru **Fase F-1** (`INV-RCV-01..03`) juga di-self-test terhadap kondisi NYATA:
- Dijalankan pada data POC **sebelum** dibersihkan (17 task inbound, jejak `cone→kg` &
  `roll→yard` nyata) → HIJAU; dan pada data seed demo (1 jejak `5 roll = 200 yard`) → HIJAU.
- Kelas bug yang dicegah: penerimaan menyimpan `received_qty` yang **tidak sama** dengan hasil
  konversi yang ditampilkan ke operator (mis. faktor berubah/berbeda antara pratinjau & submit),
  atau jejak konversi disimpan setengah sehingga asal angka stok tak bisa dipertanggungjawabkan.
- Catatan: `INV-RCV-02` juga membandingkan `scan_log[].actual_qty` dengan `uom_trail.task_qty`
  — bukan hanya matematika internal jejak — sehingga tidak bisa "hijau-palsu" bila router
  menyimpan angka lain ke stok.

---

## FASE G-3 — Selisih Pembayaran (`INV-VAR-01..02`)

Ditambahkan 2026-07-29 di `scripts/verify_data_integrity.py`
(`layer_payment_variance_invariants`). Bahan invariannya disediakan
`services/payment_variance_service.py` agar tidak ada aturan yang dijiplak ke skrip.

- **INV-VAR-01 — setiap selisih punya keputusan BERLABEL.** Keputusan tanpa `reason_code`
  atau tanpa pemutus = **FAIL**. Kwitansi ber-selisih yang belum diputus = **WARN** selama
  masih segar, dan **FAIL** bila dibiarkan menggantung **>7 hari** (inilah yang mencegah
  "ya sudah anggap lunas" pindah dari WhatsApp ke tempat gelap di dalam sistem).
- **INV-VAR-02 — uang tidak hilang.**
  (a) tiap kwitansi non-void: `total_funds == applied_total + unapplied_amount`;
  (b) tiap keputusan yang MEMINDAHKAN uang (`writeoff`/`rounding_writeoff`/`allocate`/
  `refund`/`ap_writeoff`) **wajib punya `je_id`**; (c) alokasi/refund tidak boleh melebihi
  kelebihan bayar kwitansinya.

**Kejujuran cakupan:** kwitansi yang lahir SEBELUM FASE G-3 (mis. dari seed atau
rekonsiliasi bank lama) tidak punya blok `variance` — invarian ini **tidak menuduhnya**
melanggar, karena selisihnya memang belum pernah ditakar. Yang dijaga adalah semua kwitansi
baru yang lewat mesin G-3.

**Bukti-merah (POC `backend/test_g3_variance_poc.py`, 4 penyuntikan):** hapus `reason_code`
sebuah keputusan → INV-VAR-01 MERAH · geser `applied_total` kwitansi → INV-VAR-02a MERAH ·
kosongkan `je_id` keputusan hapus-sisa → INV-VAR-02b MERAH · tuakan kwitansi ber-selisih
jadi 30 hari → INV-VAR-01 MERAH. Semuanya HIJAU lagi setelah dipulihkan, dan setelah
pembersihan POC invarian global kembali **204 PASS / 0 FAIL / 0 WARN**.

---

## INV-BNK-01..03 — REKONSILIASI BANK (FASE G-8)

Lapisan `bank` di `scripts/verify_data_integrity.py` (`--only bank` untuk memeriksa cepat).
Sumber ambang: `config_catalog_bank.py` (grup `bank` di Pusat Pengaturan) — TIDAK ada angka
sihir di dalam skrip invarian.

- **INV-BNK-01 — setiap baris mutasi berstatus jelas & tautannya utuh.** Status wajib
  `unmatched | matched | ignored | holding`. Baris `matched` WAJIB punya tautan dengan
  **Σ alokasi == nominal mutasinya** (tidak ada "tercocok" yang isinya kosong); baris
  `unmatched`/`ignored` TIDAK boleh menyimpan tautan sisa; baris `holding` WAJIB punya
  bukti kas (transaksi kas titipan) dan `teralokasi + sisa == nominal`.
- **INV-BNK-02 — satu transaksi buku tidak bisa dilunasi dua kali.** Untuk setiap
  transaksi kas yang ditaut: `reconciled_amount == Σ alokasi yang menunjuknya` dan
  **tidak pernah melebihi nominalnya**. Inilah yang menjaga split 1:N & gabung N:1 tetap jujur.
- **INV-BNK-03 — dana tak dikenal tidak boleh lenyap dari laporan.** Saldo akun titipan di
  BUKU BESAR (`bank.holding_account_code`, bawaan `2-1950`) harus **sama dengan Σ titipan
  yang belum dialokasikan**. Titipan yang menganggur melebihi `bank.holding_max_age_days`
  dilaporkan **WARN** (antrean tindak lanjut FASE G-9) — dana itu sah, hanya perlu diurus.

**Bukti-merah (POC `backend/test_g8_bank_poc.py`, 3 penyuntikan):** kosongkan `allocations`
baris tercocok → INV-BNK-01 MERAH · geser `reconciled_amount` transaksi buku → INV-BNK-02
MERAH · void-kan jurnal titipan → INV-BNK-03 MERAH. Semuanya HIJAU lagi setelah dipulihkan,
dan setelah pembersihan POC invarian global kembali **214 PASS / 0 FAIL / 0 WARN**.

**Catatan jujur soal cakupan:** `cash_transactions` hasil kwitansi AR lahir TANPA
`account_id` (hanya `cash_type`). Agar penerimaan pelanggan — transaksi yang paling sering
direkonsiliasi — tetap bisa dicocokkan, kandidat mencakup transaksi ber-`account_id` akun itu
**atau** transaksi tanpa akun yang jenis kasnya sama (kolam kas besar/kecil). Lihat
`bank_recon_service._book_query`.

## INV-SAMPLE-01 — JENIS SAMPLING: MASTER vs DOKUMEN (FASE S · 2026-08-23)

Penjaga: `scripts/guardrails/verify_sample_types.py` (`--self-test` **37 kasus dua arah**).
Terdaftar di `scripts/gate.sh` (self-test + gate + POC FASE S).

FASE S memindahkan dua kelakuan dari KODE ke DATA, dan mengubah satu fakta tunggal
menjadi DAFTAR:

    requires_design      dulu `if stype == "proofing"` di rnd_sample_service
    measurement_fields   dulu 5 field TETAP di schemas_rnd.RoundMeasurements
    sample_type (1 kata) → sample_types[] (daftar) + rounds[].type_code

Tujuh invarian yang menjaga kebebasan itu tidak berubah menjadi kebohongan senyap:

- **A — jenis yang MASIH dipakai dokumen tidak boleh hilang/nonaktif.** Penjaga
  MENGHITUNG dokumen pemakainya sebelum menuduh; `bulk_sample` yang memang
  dinonaktifkan & tak terpakai TIDAK dituduh (anti tuduhan palsu).
- **B — SATU SUMBER jenis.** Nol sisa `sample_type`, dan nol dokumen tanpa jenis
  (dokumen tanpa jenis tak muncul di penyaring mana pun → pekerjaannya tak terlihat,
  kelas cacat yang sama dengan FASE L).
- **C — tiap round punya `type_code`, dan jenisnya bagian `sample_types[]` dokumen.**
  Tanpa ini skor labdip (warna tepat) dibandingkan dengan skor handfeel (rasa tepat)
  seolah setara.
- **D — `measurement_fields` ⊆ kamus `domain_registry.SAMPLE_MEASUREMENTS`.** Field
  tanpa kamus = kolom tanpa label/satuan/batas: petugas mengisi angka yang tak pernah
  bisa dinilai siapa pun.
- **E — kunci `rounds[].measurements` == `measurement_fields` jenis round itu.** Dua
  pembebasan DISENGAJA: round yang masih TERBUKA, dan round historis/impor yang JUJUR
  menyatakan tanpa bukti (`proof_required: False` **dan** kosong seluruhnya — pola
  kejujuran yang sama dengan INV-RND-02). Yang mengisi SEBAGIAN tetap diperiksa:
  separuh angka lebih menyesatkan daripada tidak ada angka.
- **F — jenis ber-`requires_design` wajib merujuk desain NYATA.**
- **G — urutan & wewenang pelaksanaan.** Data: `delivered_at` tanpa `finished_at`
  (dikirim sebelum jadi), `delivered_at` tanpa `delivered_to`, tujuan di luar
  `sample_deliver_target`, tujuan tanpa tanggal kirim. Statik: `finish`/`deliver`
  WAJIB tetap memakai izin **pelaksana** (`rnd.submit`) dan alasan "SENGAJA BUKAN
  ANTREAN" wajib tertulis di `services/approval_backlog_service.py`.
  **Inilah yang menjaga keputusan pemilik "kirim sample tidak butuh persetujuan":**
  begitu izinnya naik ke `rnd.decide`, gate menuntut antreannya didaftarkan di
  `QUEUES` — kalau tidak, dokumen yang menunggu tak akan pernah muncul di KPI beranda.
- **D7 (anti-regresi) — nomor `md_samples` berpola `<ENT>/SMP-#####` dan UNIK.**
  Bukti-merah nyata: `scripts/seed_rnd_kpi_demo.py` dulu menomori sendiri dengan
  f-string `f"KSC/SMP-H{back}{designer[:2].upper()}"` → 20 dari 28 nomor menyimpang dan
  **5 pasang NOMOR DOKUMEN KEMBAR** (dua desainer ber-awalan huruf sama). Kini seeder
  memakai `core_utils.next_doc_number()` — satu-satunya penomor dokumen di repo ini.

**Kenapa alasan pembebasan `finish`/`deliver` TIDAK ditulis di
`verify_approval_queues.DOOR_EXEMPT`:** `DOOR_RE` hanya mengenali path ber-kata
`approve|reject|verify|decide`, sehingga entri untuk `/finish` & `/deliver` akan langsung
dianggap "klasifikasi basi" dan memerahkan INV-APPR-01 atas alasan yang salah. Alasannya
ditulis di tempat orang berikutnya mencari (daftar `QUEUES`) dan DIJAGA oleh aturan G di
atas — pembebasan yang diperiksa, bukan prosa yang tidak diperiksa.

## 24 Des 2026 — keputusan sekali, turunan pesanan mati, dan batas pemeriksa (G2-C)
- **INV-PUTUS-01 — keputusan dokumen hanya berhasil sekali.** Menyetujui, menolak, membatalkan, atau menutup dokumen
  selalu menulis status bersyarat lewat `services/pintu_status.py`; permintaan kedua ditolak dengan kalimat yang jelas.
  Berlaku juga untuk daftar persetujuan dan baris berstatus di dalam dokumen: daftarnya hanya ditulis oleh pemegang kunci dokumennya.
  Ditegakkan juga saat berjalan (G2-C putaran 3): `pintu_status` menolak tulisan status tanpa status asal di uji
  (`KN_PINTU_KETAT=1`) dan mencatat peringatan di log produksi; yang tidak bisa bersyarat menulis `tanpa_syarat="alasan"`.
  Penjaga: `scripts/guardrails/verify_keputusan_sekali.py` (garis dasar 0; pengecualian ditulis `# putus-ok:` beserta alasannya).
- **INV-TURUN-01 — pesanan batal atau kedaluwarsa tidak meninggalkan SPK QC atau sesi cek muat terbuka.**
  Pemeriksa: `scripts/verify_data_integrity.py` (`scripts/integrity_gudang.py`).
- **INV-BATAS-01 — pemeriksa data yang mencapai batas bacanya gagal**, tidak lolos diam-diam.
- **INV-HARI-WIB-01 — "hari ini" di kode aplikasi selalu hari WIB** (`services/book_date.py`), bukan hari UTC atau jam mesin (G2-D).
  Penjaga: `scripts/guardrails/verify_hari_wib.py` (server) dan `date_no_wib` di `scripts/guardrails/verify_ui_standard.py` (layar: hari ini
  `todayWib()`, stempel `formatDate`/`formatDateTime`, kejadian yang kadang tanpa jam `formatKapan`; stempel tidak dipotong `.slice`).
- **INV-GAGAL-BUKAN-KOSONG-01 — daftar yang gagal dimuat tidak ditulis "Belum ada"**. Daftar acuan sebuah form atau layar lewat
  `frontend/src/hooks/useAcuan.js`: galatnya menyebut daftarnya dan bisa dicoba lagi. Penjaga: `empty_false` di
  `scripts/guardrails/verify_ui_standard.py` (berkas lama dibekukan di garis dasar, hanya boleh turun).
- **INV-NAMA-MODUL-01 — `modul.nama` yang dipakai benar-benar ada di modul itu** (G2-D). Nama yang dihapus di satu cabang dan masih
  dipakai cabang lain baru galat saat layarnya dibuka. Penjaga: `scripts/guardrails/verify_nama_modul.py`.
- **INV-JANJI-01 — roll yang sudah dijanjikan ke pesanan hanya dipakai pesanan itu** (G5-B). Setiap pintu yang mengambil roll bebas bertanya
  ke `services/hak_roll.py`; menahan, mengoreksi, atau mengembalikan kain cacat tetap boleh, dan janjinya langsung pindah ke barang lain.
  Penjaga: `scripts/guardrails/verify_hak_roll.py`.
- **INV-TULIS-BALIK-01 — menyimpan formulir tidak menghapus isian yang disembunyikan dari penyimpannya** (G2-D). Rute yang menimpa harga,
  tarif, pemasok, atau atribut tersembunyi didaftarkan di `services/isian_tersembunyi.py`. Penjaga: `tests_mem/test_GB_G2-D_simpan.py`.
- **INV-PDF-01 — PDF hanya dibuat lewat `services/cetak_pdf.py`** (G3-A), di proses terpisah dan satu per satu, supaya server tetap melayani
  orang lain. Penjaga: `tests_mem/test_GB_G3-A_p6_cetak_pdf.py`.
- **INV-TAHAN-01 — tahanan roll punya pemilik, dan hanya ditulis lewat `services/roll_hold_service.py`** (G3-C). MD Quality, QC, periksa
  acak, gudang, dan transfer masing-masing melepas tahanannya sendiri. Status roll dihitung dari semua tahanan yang masih berlaku, jadi
  `roll_state.transition(..., "available")` bisa mendarat di Ditahan. Penjaga: `tests_mem/test_GB_G3-C_tahanan.py`.
- **INV-NILAI-MAKLOON-01 — order makloon dari PR dinilai lengkap (jasa dan bahan) sebelum lahir** (G1-H), dan PO yang menunggu persetujuan
  dibandingkan dengan isi terakhir yang disetujui. Penjaga: `tests_mem/test_GB_G1H_nilai_order_makloon.py`, `test_GB_G1H_ubah_po_menunggu.py`.
- **INV-POSISI-RETUR-01 — posisi barang retur dibaca dari kejadian yang sudah tercatat** (`services/posisi_retur.py`, G4-B); tidak ada isian
  posisi terpisah. Penjaga: `tests_mem/test_GB_G4B_posisi.py`.
- **INV-CARI-01 — kotak cari mencocokkan kode/nama barang seperti terlihat pembacanya, lewat satu pintu** (G5-D): `katalog_service.lewat_cari`
  dan `services/cari_dokumen.py`. Penjaga: `scripts/guardrails/verify_pintu_cari.py`.
- **INV-SAMAR-BERKAS-01 — unduhan dan cetakan memuat kode/nama barang seperti terlihat pembacanya** (G5-D), lewat `services/samar_berkas.py`.
  Penjaga: `scripts/guardrails/verify_samar_berkas.py`.
- **INV-KOREKSI-RETUR-01 — koreksi harga hanya mengenai barang yang masih ditagih** (`services/koreksi_sesudah_retur.py`, G6-B): barang yang uang
  returnya sudah dihitung tidak ikut; retur yang belum diproses memakai harga baru. Penjaga: `tests_mem/test_GB_G6-B_retur_koreksi.py`.
- **INV-TOLAK-PESANAN-01 — roll yang ditahan tidak bisa masuk pesanan, dan roll pesanan yang ditahan tidak berangkat tanpa keputusan** (G3-C
  putaran 5): syaratnya satu, `roll_state.TIDAK_DITAHAN`/`ditahan`; akibatnya diurus `services/roll_ditolak_pesanan.py`. Penjaga:
  `scripts/guardrails/verify_hak_roll.py` dan `tests_mem/test_GB_G3-C_*`.
- **INV-HRG-01 — harga jual hanya disimpan dengan tanggal yang terbaca, dan harga yang diubah lewat impor benar-benar berlaku** (G2-D putaran 4).
  Satu pembaca tanggal `services/baca_tanggal.py`, satu pembaca rupiah `csv_money.py`. Penjaga: `scripts/integrity_harga.py` (dipanggil
  `verify_data_integrity`).
- **INV-PO-TOLAK-01 — PO yang ditolak tidak meninggalkan barang diterima yang buntu** (G1-H putaran 7). Satu pintu
  `services/po_penolakan.py` (`tolak`, `lanjutkan`): kembali ke `isi_berlaku`, atau ditutup sebatas yang diterima. Uji:
  `tests_mem/test_GB_G1H_po_ditolak.py`.
- **INV-MKO-BATAS-01 — order makloon di atas batas permintaan pembelian menunggu persetujuan dari pintu mana pun** (G1-H putaran 7).
  Pintu `services/makloon_persetujuan.py`; harga perkiraan barang satu sumber `services/hpp_perkiraan.py` dan tidak dijurnal. Uji:
  `tests_mem/test_GB_G1H_order_menunggu.py`, `test_GB_G1H_hpp_perkiraan.py`.
- **INV-KUNCI-LANJUT-01 — setiap kunci aksi punya pelanjut atau dilepas sendiri** (G7-T3). Aksi baru yang berkunci didaftarkan di
  `PELANJUT_KUNCI` (dilanjutkan) atau `LEPAS_OTOMATIS` (belum mengubah apa pun) di `services/niat.py`. Uji: `scripts/uji_mati/uang_keluar.py`,
  `tests_mem/test_GB_G7-T3_*`.
- **INV-HARGA-RETUR-01 — retur, perkiraannya, dan pesanan penggantinya membaca satu harga yang berlaku** (G6-C putaran 4): pintu
  `services/harga_berlaku.py`; uang muka dan piutang pesanan diseimbangkan satu pintu `gl_service.seimbangkan_uang_muka`. Barang yang sama
  tidak pernah ditagih dua kali. Uji: `tests_mem/test_GB_G6-C_*`.
- **INV-TAX-OUT-02 — PPN faktur terbit tiap pesanan, dikurangi dokumen returnya, sama dengan PPN nilai sesudah koreksi** (G6-B putaran 5),
  atau selisihnya persis tertulis di tanda `perlu_diganti`. Pemeriksa: `scripts/verify_data_integrity.py`; pintu
  `services/faktur_koreksi.py`. Uji: `tests_mem/test_GB_G6-B_ppn_faktur.py`.
  Nota yang dibatalkan tidak punya dokumen pajak hidup: drafnya ikut batal, yang sudah terbit ditandai "Perlu dibatalkan" (P2-C).
- **INV-PESANAN-TUNTAS-01 — pintu yang membaca harga atau jumlah pesanan menuntaskan dulu koreksi yang menggantung** (G6-B putaran 5) lewat
  `services/pesanan_tuntas.py` (`kunci_pesanan`). Uji `tests_mem/test_GB_G6-B_menggantung.py` memindai kode dan merah bila ada pintu yang
  melewatinya.
- **INV-OPNAME-ULANG-01 — hitungan yang dibuat sebelum barangnya diminta dihitung lagi tidak mengisi hitungan itu** (G7-T2), dan
  persetujuan hanya menerapkan hitungan yang sudah dikirim. Umur kiriman dari HP dibaca lewat `idempotency.dibuat_pada`. Uji:
  `tests_mem/test_GB_G7-T2_opname_kiriman.py`.
- **INV-ICR-TAHAN-01 — retur antar-PT yang disetujui selalu menahan rollnya** (`tahanan_transfer_id`) sejumlah barangnya sampai selesai atau
  dibatalkan. Pintu `services/interco_return_roll_service.py`. Uji: `tests_mem/test_GB_P1-A_retur_antar_pt.py`, `scripts/uji_mati/balapan_retur.py`.
- **INV-TUTUP-URUT-01 — bulan ditutup berurutan.** Penutupan ditolak bila bulan sebelumnya yang berjurnal masih terbuka; jurnal bertanggal d
  menandai basi semua penutupan yang berakhir sejak d. Pintu `closing_service.periksa_urutan`, `gl_service._mark_stale_closings`. Uji:
  `tests_mem/test_GB_P1-A_tutup_buku.py`.
- **INV-RPR-TAGIH-01 — hutang ongkos perbaikan di mitra selalu punya tagihan** (`vendor_bills.repair_order_id`). Pintu
  `services/repair_tagihan_service.py`. Uji: `tests_mem/test_GB_P1-A_tagihan_perbaikan.py`.
- **INV-UI-16 — satu arti teks angka di layar, server, dan berkas.** Titik berkelompok tiga = ribuan, koma = desimal. Pintu:
  `frontend/src/utils/decimalInput.js`, `core_utils.baca_angka`, `services/csv_money.py`; tabel contoh bersama
  `frontend/src/utils/__tests__/contohAngka.json`. Isian memakai `DecimalInput`/`MoneyInput`, bukan `type="number"`. Pemeriksa:
  `scripts/guardrails/verify_isian_angka.py`; uji `tests_mem/test_GB_P1D_arti_angka.py`, `test_GB_P1D_impor_barang_masuk.py`.
- **INV-UI-17 — jendela isian tidak menutup atau mengosongkan diri sebelum server menerima.** Pintu `utils/tutupBilaBerhasil.js`,
  `hooks/useKirim.js`, `hooks/useSaatBuka.js`. Pemeriksa: `scripts/guardrails/verify_jendela_aman.py`.
- **INV-UI-18 — satu bentuk untuk semua layar, jendela, dan HP.** Kepala tabel biru tua, kartu, kotak cari, kepala jendela, kepala layar HP, dan
  grafik masing-masing digambar di satu tempat: `styles/tokens.css`, `styles/components.css`, `components/ResponsiveTable.jsx`,
  `SearchInput.jsx`, cangkang jendela (`FormModal`, `DetailModal`, `ConfirmModal`, `DetailPopup`, `DetailDrawer`, `ui/dialog`), dan
  `components/Grafik.jsx`. Layar tidak menggambarnya sendiri, dan fitur tidak punya berkas gaya sendiri (sisa: Tanya KN). Pemeriksa tanpa garis dasar: `scripts/guardrails/verify_ui_satu_bentuk.py`;
  ukuran nyata di peramban untuk semua layar, rincian, dan jendela: `scripts/ui/ukur_bentuk.js`.
- **INV-UI-19 — tampilan tetap rapi saat kosong dan saat banyak.** Pesan kosong satu bentuk (`components/EmptyState.jsx`, rupanya hanya di
  `styles/standard.css`), kepala tabel dan bilahnya tetap ada, dan tombolnya meminjam tombol buat di bilah layar yang sama (`hooks/useAksiKosong.js`). Daftar
  yang dimuat semua dan lebih dari 25 baris dibagi halaman oleh `ResponsiveTable` (`hooks/useHalamanOtomatis.jsx`), papan sepuluh kartu per kolom (`Papan.jsx`);
  unduhan, jumlah, cetakan, dan pilihan tetap semua baris. Di latar halaman hanya ada tab, pita keterangan, dan kartu: judul daftar, saringan, dan tombolnya di
  bilah kartunya (`ListToolbar judul`, `Kotak`). Pita "Angka untuk <PT>" hanya tampil bila isinya bukan tepat satu PT di bilah atas (`EntityScopeBanner`). Kepala tabel biru tua hanya mengenai `.data-table`, dan warna `components/ui/` hanya merujuk token.
  Pemeriksa: `scripts/guardrails/verify_ui_keadaan.py` (kode) dan `scripts/ui/ukur_keadaan.js` (peramban: data kosong, contoh, banyak × 1905x905, 1534x726,
  1366x768, termasuk kalender, pemilih, menu, dan jendela yang dibuka; data uji dari `scripts/ui/data_keadaan.js`). Uji: `components/__tests__/bentukKosong`,
  `halamanOtomatis`, `kalenderBentuk`, `tandaKecil`.
- **INV-UI-21 — penolakan atas tombol di dalam jendela tampil di jendela itu.** (PP-12, GALAT-JENDELA) Bilah galat halaman tertutup jendela rinciannya, jadi
  orang menekan lagi tanpa membaca sebabnya. Pintu: `error` + `onDismissError` di `components/DetailPopup.jsx` dan `DetailModal.jsx` (menempel di atas kaki
  jendela; aturannya `hooks/useGalatJendela.js`). Aksi yang diulang mengosongkan galatnya dulu. Pemeriksa: `components/__tests__/galatDiJendela.test.js` membaca
  semua layar, termasuk tabel yang jendelanya ikut di dalamnya; daftar `BELUM` kosong dan tetap kosong. Uji: `features/__tests__/galatJendelaLayar.test.js`.
- **INV-AR-LEWAT-01 — "lewat jatuh tempo" = cicilan yang sudah telat, bukan seluruh sisa pesanan.** Pintu: angka `overdue` per pesanan dari
  `customer_service`, diteruskan sebagai `overdue_amount`. Uji: `tests_mem/test_UT17_lewat_tempo_sebagian.py`.
- **INV-MUAT-01 — roll yang naik truk hanya yang lolos cek muat kiriman itu.** Izin berangkat tanpa cek berlaku untuk satu kiriman, bukan seluruh
  pesanan. Pintu `loading_check_service.roll_siap`. Gudang yang mewajibkan cek muat mewajibkannya juga untuk bahan makloon dan pindah
  gudang (`wajib_cek`). Satu kendaraan atau sopir hanya di satu kiriman yang berjalan
  (`kendaraan_service.sambil_pegang_armada`). Pemeriksa: `scripts/guardrails/verify_cek_muat.py`; uji `tests_mem/test_GB_P1-B_muat.py`, `…_armada.py`.
- **INV-MUAT-02 — satu truk, satu daftar roll, satu surat jalan (PP-03, keputusan A08 dan A23).** Roll di surat jalan sama persis dengan
  daftar roll truk itu: yang dipilih atau dipindai gudang, atau semua yang sudah diambil bila truknya hanya satu dan jatahnya pas. Mulai memilih =
  mulai dari kosong. Pemanggil dari layar menyebut roll yang tampil; berbeda dari yang tersimpan = 409. Truk lain tidak ikut terbit, dan satu roll belum boleh jalan = tidak ada
  roll yang keluar. Kirim per barang dan kirim sebagian sudah ditutup; sejak ALUR-KIRIM semua kiriman punya pengiriman (INV-KIRIM-01). Penerbitan yang servernya mati dituntaskan setiap kali pesanannya dikunci (`terbit_sj.bereskan`
  lewat `pesanan_tuntas`, semua pesanan di truk itu ikut dikunci), jadi tidak ada pembatal yang berjalan di atas roll tanpa surat jalan. Panjang dan harga roll yang dibaca ikut menjadi
  syarat keluarnya (`harga_roll.masih_seperti`); isi roll yang berubah selagi penerbitannya terhenti → yang sudah keluar dikembalikan
  (`terbit_sj._urungkan`, `roll_service.turunkan_roll`), jadi Lanjutkan dan batal tidak pernah buntu.
  Izin tanpa cek muat bisa diminta dari gudang dan diberikan dari lonceng (`services/izin_muat.py`); yang mengizinkan tetap
  `loading_check_service.override`. Bahan makloon yang punya daftar kirim hanya keluar menurut daftar itu, dan pindah gudang hanya
  memberangkatkan roll yang tercatat dimuat. Pintu: `services/daftar_muat.py` (isi truk), `services/terbit_sj.py` (surat jalan),
  `services/muat_pindah.py`, `services/makloon_daftar_kirim.py`. Pemeriksa: `scripts/guardrails/verify_cek_muat.py`. Uji:
  `tests_mem/test_PP03_*.py`; di MongoDB asli `scripts/uji_mati/kirim_transit.py berangkat`.
- **INV-KIRIM-01 — surat jalan hanya berlaku dari Berangkat, Diserahkan ke kurir, atau Serahkan (ALUR-KIRIM, pemilik 29 Des 2026).** Buat pengiriman
  hanya memberi nomor; stok, jurnal, dan tagihan baru lahir saat tombol itu ditekan, untuk semua pesanan di truk (boleh beberapa PT) atau tidak satu pun.
  Gudang bergerbang yang mengirim langsung memberlakukannya setahap lebih awal, di dalam gudang. Pintu: `perjalanan_service.berangkat`/`serahkan` →
  `terbit_sj.berlakukan`. Pemeriksa: `scripts/guardrails/verify_alur_kirim.py`. Uji: `tests_mem/test_ALUR_berangkat.py`,
  `scripts/uji_mati/kirim_transit.py berangkat|serahkan`, dan dua orang bersamaan `tests/test_bp_ALUR_kirim_mongo.py` (MongoDB asli).
- **INV-KIRIM-02 — barang pesanan hanya sampai di Transit lewat picking list gudangnya (ALUR-KIRIM).** Satu picking list per gudang per kiriman; satu
  dokumen bawaan per gudang asal (`warehouse_transfers.jenis = bawa_transit`), berlaku sebelum gerbang. Tugasnya pindah ke Transit saat tiba, jumlah per
  PT tidak berubah, dan rollnya tetap milik pesanannya. Yang lewat Transit atau langsung ditentukan `jalur_kirim`. Pintu: `services/bawa_transit.py`.
  Pindah Gudang menolak barang pesanan yang tujuannya Transit gudang itu (`pindah_gudang.buat`).
  Pemeriksa yang sama; uji `tests_mem/test_ALUR_bawa_transit.py`, `scripts/uji_mati/kirim_transit.py bawa|tiba`.
- **INV-KIRIM-03 — dipesan, terkirim, dan sisa satu pesanan dihitung di satu tempat (C6).** `services/posisi_kirim.py`, dibaca rincian dan daftar pesanan,
  perjalanan pesanan, kartu pelanggan, dan rincian pengiriman; layarnya `features/orders/kiriman/PosisiPesanan.jsx`. Terkirim = truknya sudah berangkat;
  yang gagal diantar terhitung sisa. `sales_orders.fulfillment` tetap milik mesin status (surat jalan terbit) dan tidak ditampilkan di layar pesanan.
  Penjaga: `scripts/guardrails/verify_alur_kirim.py`; uji: `tests_mem/test_C6_posisi_kirim.py`.
- **INV-KIRIM-04 — kiriman ekspedisi: resi dan sampainya lewat satu pintu, dan ongkir yang dibayar pelanggan langsung tidak pernah tercatat (C4, pemilik 29 Des 2026).**
  Resi milik tiap surat jalan (`logistics_deliveries.tracking_no`), menyusul sesudah diserahkan ke kurir; yang sudah diisi orang lain tidak tertimpa. Ditandai sampai tanpa
  foto oleh pemegang `logistics.manage`, satu atau beberapa sekaligus. Pintu: `services/kirim_ekspedisi.py` (`isi_resi`, `sampai`). Penanggung ongkir tiga
  (`rencana_kirim.PENANGGUNG`); `pelanggan_langsung` hanya untuk ekspedisi, disaring di `ongkir_service.catat`. Lamanya menunggu sebelum diingatkan: `logistik.ingatkan_*`, per PT.
  Pemeriksa yang sama; uji `tests_mem/test_C4_ekspedisi.py`, `tests/test_bp_C4_ekspedisi_mongo.py` (dua orang, MongoDB asli), `scripts/uji_mati/ongkir_catat.py`.
- **INV-QC-PESANAN-01 — barang yang QC-nya diminta sales baru dimuat dan berangkat setelah rollnya lulus, dan hasilnya tidak bisa diundi ulang.**
  SPK lahir sendiri saat pesanannya dikerjakan gudang, satu per gudang, dan mengikuti roll yang dipegang pesanan. Petugas QC memutus per roll dan
  mengirim hasilnya sendiri; roll yang tidak lolos ditahan, diganti, dan gantinya diperiksa. Contoh yang tidak lolos membuat semua roll diperiksa.
  Satu pintu `services/qc_pesanan.py` (baca `keadaan`; tulis `selaraskan`, `putuskan`, `ubah`; gerbang `pastikan`). Pemeriksa:
  `scripts/guardrails/verify_qc_pesanan.py`. Uji: `tests_mem/test_GQ1_qc_pesanan.py`. Roll yang sudah dinyatakan tidak lolos tetap ditahan
  walaupun sales membatalkan QC atau mengubahnya ke contoh sebelum hasilnya dikirim; permintaan dari versi lama disiapkan `siapkan_data_lama` saat server menyala.
- **INV-NAMA-01 — setiap nama yang dipakai layar diimpor atau dibuat di berkasnya.** Nama yang lupa diimpor lolos build lalu merusak seluruh
  layar saat barisnya dijalankan. Pemeriksa: `scripts/guardrails/verify_nama_layar.py` (ESLint `no-undef`), dengan `--self-test`.
- **INV-PERM-03 — hak yang ditanyakan layar ada di katalog izin.** Pemeriksa: `scripts/guardrails/verify_izin_layar.py`.
- **INV-USANG-01 — simpanan yang dibuat dari angka lama tidak menimpa yang baru.** Harga, rekening, dan termin membawa nilai yang dilihat
  (`dilihat`); berbeda dari yang tersimpan = 409 dengan angka terbaru. Pintu `services/simpan_usang.py`, layar `useSimpanUsang`. Pemeriksa:
  `scripts/guardrails/verify_simpan_usang.py` (daftar BELUM hanya boleh mengecil). Uji: `tests_mem/test_GB_P1-C_*.py`.
- **INV-TAX-OUT-01 — setor PPN bukan PPN keluaran.** Pencocokan PPN keluaran (`tax_invoice_service.output_reconciliation`) tidak menghitung jurnal setor
  pajak dan pembaliknya, dengan aturan yang sama dengan rekap PPN (`tax_remittance_service.jurnal_setor`). Dulu setiap setoran tampil sebagai selisih yang
  belum terjelaskan. Pemeriksa: `scripts/verify_data_integrity.py`. Uji: `tests_mem/test_GB_PAGAR_DB.py`.
- **INV-REF-04, tambahan 29 Des.** Kwitansi yang gagal lahir menyapu tautannya sebelum dihapus (`ar_receipt_service._rollback_unfinished_receipt`); dulu
  pesanannya tetap menunjuk kwitansi yang tidak ada. Nama koleksi dari perulangan atas daftar tetap dianggap pasti, dan semua anggotanya diperiksa.
- **Penjaga statik tidak bergantung pada MongoDB.** Penjaga yang hanya memuat registry atau jenis dokumen memanggil `_common.tanpa_basis_data()` lebih dulu,
  supaya di mesin tanpa `MONGO_URL` ia memeriksa, bukan runtuh. Penjaga yang membaca atau menulis data tidak boleh memakainya.
- **INV-AR-03 — Umur Piutang sama dengan akun piutang.** Yang sudah terjurnal dan belum dibayar tampil semua, termasuk pesanan tunai yang sudah dikirim: sebesar jurnalnya,
  jatuh tempo pada hari surat jalannya, bertanda `tunai` (`report_basis.baris_tagihan`). Baris tunai tidak ikut batas kredit, tahan kirim, dan denda; pengingat dan tugas tagihnya menunggu
  `ar.jeda_ingat_tunai_hari` (per PT, bawaan 3). Selisih yang tersisa hanya jurnal
  di luar pesanan (jurnal manual, nota denda). Pemeriksa: `scripts/verify_data_integrity.py` (GL-8, tiap PT). Uji: `tests_mem/test_PIUTANG_TUNAI.py`.
- **INV-CASH-03 — uang yang batal mundur di semua tempat, tepat sekali.** Batal kas hanya lewat `services/kas_void_klaim.py`; kas yang sudah
  cocok dengan mutasi bank tidak bisa dibatalkan. Saldo (titipan, uang muka) berkurang dulu, baru kas atau pelunasannya ditulis. Kelebihan bayar pemasok yang
  sudah jadi uang muka ikut ditarik lewat `services/uang_muka_mundur.py`; sudah dipakai = 409. Batal retur menahan kas
  pengembaliannya sebelum jurnalnya dibalik; kas yang sudah cocok dengan mutasi bank menolak batalnya. Kas batal menyimpan
  tanggal batalnya (`void_date`): di buku kas barisnya tetap di tanggalnya dan pembatalannya baris baru, jadi saldo per tanggal lama sama dengan buku besar. Pemeriksa:
  `scripts/guardrails/verify_uang_mundur.py`. Uji: `tests_mem/test_GB_P1-F_*.py`, `tests_mem/test_GB_PP41_saldo_lama.py`.
- **INV-CASH-04 — uang yang tercatat selalu bisa dibatalkan dari dokumennya.** Tiap jenis kas (`cash_transactions.ref_type`) terdaftar di
  `services/pembatalan.py::KAS` beserta pintu batal dan tempat tombolnya. Pembatalnya satu mesin (periksa, klaim, kas ditahan, jurnal dibalik, kas
  batal, dokumen terbuka lagi; mati di tengah diteruskan) dengan aturan orang kedua yang sama seperti saat uangnya keluar. Penolakannya menyebut sebab
  dan jalan keluarnya. Pemeriksa: `scripts/guardrails/verify_pembatal_kas.py` (daftar BELUM hanya boleh mengecil). Uji:
  `tests_mem/test_GB_PP41_*.py`, `scripts/uji_mati/batal_uang.py`.
- **INV-KE-GUDANG-01 — pesanan yang dilepas ke gudang, penerimaan pindah gudang, dan angka stoknya lewat satu pintu.** Lepas lewat
  `so_lifecycle_service.lepas_ke_gudang` (jumlah tugas dihitung dari alokasi), terima lewat `transfer_receipt_service._jalankan_terima` (niat
  `terima_pindah`), dan satu baris saldo per barang, gudang, dan PT lewat `services/baris_saldo.py`. Pemeriksa:
  `scripts/guardrails/verify_pesanan_ke_gudang.py`. Uji: `tests_mem/test_GB_P2-B_*.py`.
- **INV-SYARAT-KIRIM-01 — tugas gudang dan surat jalan lahir sesudah syarat bayarnya dinilai, di semua jalur (C5, catatan pemilik 28 Des 2026).**
  CBD lunas, DP masuk, dan pelanggan tidak menunggak dinilai `services/syarat_kirim.py`: sebelum tugas gudang lahir (pesanan biasa, pesanan
  khusus, sisa yang stoknya baru tiba, koreksi, pecah kiriman, pindah gudang) dan sebelum surat jalan terbit, sekali lagi di dalam kunci
  pesanannya. Hitungannya tetap `dispatch_payment_gate.evaluate` dan `credit_gate.evaluate`; batas menunggaknya `ar.overdue_block_days`, sama
  dengan saat pesanan dibuat. Plafon tidak menahan di gudang kecuali `ar.periksa_plafon_di_gudang` menyala. Yang tertahan: barangnya tetap dipesan, tugasnya turun sendiri tepat sekali begitu dibayar atau diizinkan (tanda
  `lepas_lanjut` ditulis bersama pembukaan tahannya, penyapu meneruskan bila servernya mati). Orang gudang melihat sebab dan jalannya tanpa
  angka uang. Pesanan yang berakhir (batal, kedaluwarsa, sisanya ditutup) kehilangan semua tanda tahannya di tulisan yang sama
  (`alokasi_pesanan.simpan_pesanan`) dan tidak pernah melahirkan tugas lagi. Jumlah yang bertambah lewat tugas yang sudah ada dinilai seperti
  tugas baru. Izin hanya untuk alasan dan sampai nilai yang dilihat pemberinya (`credit_gate.menutup`, `shortfall_at_release`). Pesanan contoh
  memakai gerbang bayar Meja Sample; surat jalan pengembalian barang retur tidak dinilai. PP-28 — di gerbang yang sama, untuk semua pemicu:
  persetujuan yang belum diputus atau ditolak, permintaan batal yang menunggu, dan pesanan yang belum menahan barang sama sekali; giro yang
  belum cair belum dihitung sebagai uang pesanan bayar di muka (C19, sakelar `ar.eksposur_giro_belum_cair`), kecuali barangnya sudah berangkat
  semua. Izin kirim tanpa lunas yang diberikan dengan melihat giro itu gugur bersama gironya (`dispatch_payment_gate._izin_berlaku`). Tunggakan yang ditutup giro belum cair punya sakelar sendiri (`ar.giro_belum_cair_tetap_telat`, bawaan mati). Pemeriksa:
  `scripts/guardrails/verify_syarat_kirim.py`. Uji: `tests_mem/test_C5_*.py`, `tests/test_bp_C5_syarat_kirim_mongo.py` (MongoDB asli).
- **INV-JALAN-PESANAN-01 — tiap keadaan pesanan punya jalan maju dan jalan batal; melepas roll tidak mematikan pesanan (PP-28, A15, C32).**
  Daftarnya `services/so_status.py: JALAN`; status baru di `doc_status_registry` tanpa jalan = merah. Melepas roll, satu atau semua, lewat
  `services/lepas_reservasi.py`: pesanannya Pending (yang sudah disetujui tetap disetujui), tidak pernah `draft`. Barangnya ditahan lagi lewat
  `pesan_ulang` tanpa pesanan baru, juga untuk draf lama. Selama menunggu manajer barangnya ditahan paling lama
  `sales.tahan_tunggu_putusan_hari` (`services/masa_tahan.py`); lewat itu rollnya lepas dan pesanannya tetap ada. Batasnya satu kolom,
  `reservation_expires_at`, ditulis bersama perubahan yang menyebabkannya (`syarat_kirim._batas_ikut`, `so_approvals._persist_pending`). Batas bayar
  dan lepas otomatis ditentukan hasil akhirnya (pesanannya memegang roll atau tidak), bukan pintu atau bentuk tulisannya. Batasnya boleh
  disambung terus, tetapi dihitung (`tahan_ke`, `tahan_sejak`) dan ditampilkan. Pemeriksa:
  `scripts/guardrails/verify_jalan_pesanan.py`. Uji: `tests_mem/test_PP28_*.py`, `tests/test_bp_PP28_lepas_roll_mongo.py` (MongoDB asli),
  `scripts/uji_mati/lepas_roll.py`.
- **INV-UBAH-PESANAN-01 — pesanan bisa diubah sampai batas yang benar-benar sudah diambil gudang, per barang, per kiriman, dan per roll (PP-27,
  keputusan 6 dan A13, C04).** Penilainya satu, `services/ubah_sebagian.py`: yang sudah diambil atau dikirim tetap, selebihnya boleh dikurangi,
  ditambah, dihapus, dan diganti, juga selagi tugasnya berjalan. Roll dilepas lewat `so_override_service._release`, yang selalu mengecualikan roll
  yang sudah diambil. Barang yang dibeli per roll diubah lewat rollnya (`services/ubah_roll.py`); penggantinya sebanyak roll semula dan utuh.
  Roll yang di jalan antar gudang tetap dihitung dipegang dan tidak dilepas sampai diterima; itu dan kendala ambil yang menunggu keputusan menunda
  permintaan, tidak menutupnya (`ubah_sebagian.batas`). Alamat dan tanggal sesudah gudang mulai milik logistik; harga barang yang sudah disiapkan lewat koreksi harga. Selama permintaan yang
  mengurangi barang menunggu, barang itu tidak diambil (`tolak_bila_ditahan`), dan pengambilan barang lain tidak menutup permintaannya.
  Pesanan yang sedang diajukan batal atau tutup sisa tidak diubah dari pintu mana pun. Barang yang sama di dua baris: Tutup sisa dan batal satu
  barang dihitung per baris (`baris_pesanan`). Pemeriksa: `scripts/guardrails/verify_ubah_pesanan.py`. Uji: `tests_mem/test_PP27_*.py`,
  `tests/test_bp_PP27_ubah_mongo.py` (MongoDB asli), `scripts/uji_mati/koreksi_pesanan.py sebagian|roll|kirim_sebagian`.
- **INV-ROLL-02 — status roll hanya berpindah lewat `services/roll_state.py`, dan roll yang dipegang retur ke pemasok hanya dipindah retur itu.**
  Retur lewat pemasok yang disetujui menahan rollnya (`services/retur_beli_roll.py`, tanda `supplier_return_ref`); pintu lain ditolak di
  `roll_state.transition`. Lepasnya lewat retur itu sendiri: dibatalkan, ditolak pemasok lalu barang kembali, atau sisa roll yang diretur
  sebagian. Penjaga: `verify_roll_status_writer.py`, `test_GB_P2-A_roll_dipegang.py`.
- **INV-BARIS-01 — barang yang sama di dua baris pesanan dihitung per baris.** Kirim, tagih, jurnal, dan pajak memakai tanda baris (`line_id`), bukan
  hanya `product_id`. Porsi satu kiriman lewat `porsi_kiriman`. Berlaku juga untuk nota kredit retur, pengganti retur, dan harga khusus.
  Pemeriksa: `scripts/guardrails/verify_baris_pesanan.py`. Uji: `test_GB_P1-G_baris_kembar.py`, `test_GB_P2-C_baris_retur.py`.

- **INV-PO-BELI-01 — PO disusun satu penyusun, harga belinya dicari satu pencari (PP-07).** Form Buat PO, permintaan beli, gabungan permintaan, pemenang
  penawaran, tarikan kontrak, revisi, bahan makloon, pesanan khusus, dan Tanya KN memakai `services/po_susun.py` (`periksa_barang` → `susun` → `rakit`);
  aturan baru tentang barang dan pemasoknya ditambahkan di `periksa_barang`. Harganya dari `services/harga_beli.py:cari`, selalu dihitung ke satuan
  barisnya: kontrak harga → kontrak berjumlah yang masih bersisa → yang terbaru di antara PO sah terakhir dan daftar harga → harga lama di Barang
  Pemasok → perkiraan yang diketik di permintaan. Belum diketahui = kosong, dan PO-nya ditolak dengan sebabnya. Harga jual tidak pernah menjadi harga
  beli; harga pokok hanya menaksir nilai permintaan. **Harga, satuan, diskon, dan dasar PPN satu paket dari satu sumber**: `cari` selalu
  mengembalikan ketiganya, yang memakainya mengambil lewat `paket`, `bersih`, atau `taksiran` (di layar: `pasangHarga`/`hargaBersih`), sumber yang
  dasar PPN-nya lain dihitung ke dasar PO-nya, dan setiap catatan harga menyimpan `price_includes_ppn`. Jumlah kosong atau 0 ditolak, tidak pernah
  menjadi jumlah penuh (`None` = tidak dikirim). Harga Kontrak Pembelian lama yang sama dengan harga jual tidak dipakai sampai dipastikan
  (`pastikan_harga`). Dasar PPN dokumen pembelian dibaca lewat `harga_beli.dasar_ppn`: PO tanpa PPN tidak pernah "sudah termasuk PPN". PPN yang
  tidak dipilih orang mengikuti pemasoknya (`supplier_service.pajak_pemasok`), dan seluruh pilihan PPN terkunci sesudah ada barang
  diterima; pemasoknya sejak penerimaannya dibuka (`po_amendment_service.alasan_pemasok_terkunci`; `create_grn` menandai PO-nya, jadi mencatat kedatangan dan mengganti pemasok serentak tidak pernah
  dua-duanya berhasil: `scripts/uji_mati/retur_ppn.py buka`; server mati saat mencatatnya: `terima.py catat`), dan selama ada tagihan, retur, atau pembayaran atasnya (INV-ISI-TAGIHAN-01). Harga, diskon baris, dan diskon pesanannya
  terkunci sesudah ada barang diterima. Revisi menjadi tanpa PPN melepas PPN dari harga PO-nya lewat `po_susun.samakan_ppn`, sama dengan PO baru. Nota retur beli memakai harga
  beli tanpa PPN, bukan harga jual, dari satu hitungan: `nilai_retur_beli.hargai` (tagihannya, lalu PO; `purchase_return_service.harga_retur`
  hanya sumber untuk yang tidak berharga di sana, lewat `nilai_retur_beli.sumber_harga`). Harga retur yang belum diketahui = kosong (`None`) dan bertanda
  `harga_belum_diisi`, tidak pernah 0; barang yang ada di PO-nya dengan harga 0 atau didiskon habis memang gratis, jadi bernilai 0. Diisi hanya lewat `isi_harga`, dan persetujuan, nota debit, serta
  jurnalnya ditolak `wajib_berharga` sampai terisi. Angka uang di jejak harga dan riwayat
  perubahan adalah isian sendiri, tidak pernah di dalam kalimatnya (`harga_beli.langkah`). Membeli di atas permintaan boleh dengan alasan dan tercatat (`over_request`); barang yang sudah diminta hanya diperingatkan.
  Sisa kontrak berjumlah dibaca dan PO-nya ditulis di bawah satu kunci (`kontrak_tarik`). Pemeriksa:
  `scripts/guardrails/verify_susun_po.py` (+`--self-test`). Uji: `test_GB_PP07_pintu_po.py`, `test_GB_PP07_kontrak_revisi.py`,
  `test_GB_PP07_paket_harga.py`, `test_GB_PP07_pemenang_sample.py`, `test_GB_PP07_pajak_retur.py`, `test_GB_PP07_gudang_tanpa_harga.py`,
  `test_GB_PP07_retur_tanpa_harga.py`,
  `scripts/uji_mati/kontrak_tarik.py`, `scripts/uji_mati/retur_ppn.py`.
- **INV-UANG-GUDANG-01 — angka baru di dokumen pembelian dinyatakan uang atau bukan uang (PP-07).** Petugas gudang membaca jumlah, panjang, roll, hari, persen, dan
  urutan, tidak pernah uang. Yang diperiksa bukan daftar uangnya, melainkan kebalikannya: setiap angka di pesanan pembelian, retur ke pemasok, penerimaan, tagihan, dan
  kontrabon harus terdaftar di `nominal_registry.ANGKA_BUKAN_UANG`, atau disamarkan. Isian baru yang belum dinyatakan = MERAH. Dua pemeriksa memakai daftar yang sama:
  `scripts/guardrails/verify_angka_gudang.py` (+`--self-test`) membaca kode yang menulis angkanya, jadi juga merah sebelum ada data uji yang mengisinya;
  `tests_mem/test_GB_PP07_gudang_angka_dikenal.py` membaca semua jawaban keluarga dokumen itu sebagai petugas gudang, dengan dokumen yang isiannya terisi semua.

## 28 Des 2026: satu pekerjaan, satu pintu (PP-01, keputusan pemilik P1 sampai P4)
Kedelapannya dijalankan sekaligus oleh `scripts/guardrails/verify_satu_pintu.py` (di gate statik, ±27 detik). Yang menahan hanya masalah baru. Masalah lama tercatat satu baris
per masalah di `scripts/guardrails/baselines/satu_pintu/` dan hanya boleh turun; `--rapikan` mencabut yang sudah beres. Pengecualian ditulis di buku daftar
`scripts/guardrails/data/satu_pintu/` dengan jawaban pemilik dan tanggalnya, bukan dengan menambah garis dasar. Angka "utang" = keadaan saat dipasang. Aturan baru di berkas ini
wajib punya pemeriksa yang bisa memerah (`--self-test`) dan didaftarkan di `scripts/gate.sh`. Uji terhadap kode utuh: `tests_mem/test_PP01_satu_pintu.py`.
- **INV-PINTU-01: setiap alamat simpan terdaftar pada satu pekerjaan, dan pekerjaan yang sudah punya pintu tidak mendapat pintu lagi.** Buku daftar `pekerjaan.json` (811
  pekerjaan, 89 pintunya sudah disetujui pemilik) dan `rute.json`; cari dengan `verify_pintu_pekerjaan.py --cari <kata>`. Cukup didaftarkan, tanpa izin: pintu
  pertama pekerjaan yang belum punya pintu, pintu baru yang menggantikan pintu lama di perubahan yang sama (P2), alamat baru di pintu resmi yang sudah disetujui, dan langkah tambahan
  pada dokumen yang sama. Pintu tambahan butuh `izin`; pekerjaan baru butuh `disetujui_pemilik` dan kartu (`docs/kartu/TEMPLAT.md`). Layar kedua yang mengirim alamat yang sama juga ditahan. Pemeriksa: `verify_pintu_pekerjaan.py`. Utang: 247 pekerjaan berpintu ganda dengan aturan berbeda.
- **INV-PINTU-02: tidak ada alamat simpan tanpa pemakai.** Pintu lama ditutup di perubahan yang melahirkan penggantinya (P2). Yang ditutup
  tidak punya rute lagi: ia tertulis di `backend/alamat_ditutup.py` beserta jalan penggantinya, dijawab 410 dengan kalimat itu tanpa membaca atau menulis apa pun, dan tiap panggilan
  masuk log ("alamat ditutup dipanggil"). Pemeriksa: `verify_pintu_alamat_yatim.py` (juga menahan alamat yang tertulis ditutup tetapi punya rute lagi);
  `tests_mem/test_PP02_alamat_ditutup.py` membuktikan semuanya menjawab 410 dan tidak ada rute hidup yang ikut tertutup. Utang: 40 (117 sebelum PP-02); alasan tiap alamat di `docs/kartu/bukti/PP-02_ALAMAT.md`.
  Aturan yang dulu hanya dijaga jalan lama dan kini dijaga pintunya (uji yang sama): akun kategori beban, batas angka syarat bayar, satuan yang masih dipakai, batas peringatan satuan
  tidak melebihi batas blokirnya (`routers/config.py:PASANGAN_BATAS`), status desain, pemeriksa kelengkapan pesanan, dan penyimpan hak akses yang bergiliran
  (`custom_role_service._bergiliran`; di MongoDB asli: `tests/test_iter124_auth05_gn15.py`).
- **INV-PINTU-03: uang dan stok yang bisa dicatat bisa dibatalkan.** Jenis kas baru wajib punya pembatal lewat `kas_void_klaim`; pekerjaan baru mengisi `batal`; alamat baru yang
  menyentuh kas, jurnal, atau roll wajib menjawab cara batalnya. Pemeriksa: `verify_pintu_tanpa_batal.py`. Utang: 17 jenis kas, 41 pekerjaan, dan 86 alamat yang cara batalnya
  belum dinilai. Isi pembatalnya (semua yang ditulis kembali) dibuktikan uji maju lalu mundur di `tests_mem`.
- **INV-PINTU-04: kolom penting hanya ditulis pintunya** (`kolom_penting.json`: panjang, grade, gudang, pemilik, harga pokok, kelahiran roll; status dan sisa tagihan pemasok; harga
  barang; tahap; dan lainnya, 26 kelompok). Titipan `roll_state.transition(extra_set=…)` dihitung sebagai tulisan pemanggilnya. Pemeriksa: `verify_pintu_penulis_kolom.py`. Utang: 101 fungsi.
- **INV-PINTU-05: pengaturan yang tampil dibaca fungsi yang benar-benar dipanggil.** Lebih ketat dari `audit_config_wiring.py`, yang hanya memastikan namanya tertulis. Pemeriksa:
  `verify_pintu_pengaturan.py`. Utang: 5.
- **INV-PINTU-06: satu nama angka, satu hasil di semua tempat.** Tabel banding `angka.json`. Pemeriksa: `verify_pintu_angka_sama.py` (kelengkapan, statik; `--jalankan` di server uji).
  Utang: 73 angka tanpa pembanding.
- **INV-PINTU-07: pesan penolakan menyebut nama yang ada di layar.** Pemeriksa: `verify_pintu_pesan_penolakan.py`. Termasuk kalimat jalan pengganti di
  `alamat_ditutup.py`. Utang: 10. Bahwa pembacanya boleh membukanya dibuktikan uji peran.
- **INV-PINTU-08: garis dasar dan buku daftar tidak dilonggarkan diam-diam.** Garis dasar yang bertambah dibanding versi mana pun di riwayat git = ditahan; izin, persetujuan, dan alasan
  tanpa tanggal jawaban pemilik = ditahan; sisanya ditulis paling atas untuk dibaca pemilik. Pemeriksa yang diperluas memakai nama garis dasar baru. Pemeriksa: `verify_pintu_penjaga.py`.
- **INV-STATUS-01, tanggal di luar pintu:** yang mengganti tanggal atau pemegang dokumen lalu mencatatnya sendiri melakukannya di dalam `with doc_events.sedang_ditulis(...)`,
  supaya jaring audit menunggu pencatatnya, berapa pun lambatnya mesinnya (dulu di mesin lambat muncul baris "tidak tercatat siapa"). Pemeriksa: butir 4 `verify_pintu_status.py`.
- **INV-STATUS-01, catatan:** hijau 0 hanya untuk 25 koleksi di `doc_status_registry`. Tagihan pemasok, kontrabon, opname kas, dan antar-PT belum terdaftar di sana; sementara itu
  tagihan pemasok, kontrabon, dan antar-PT dijaga INV-PINTU-04.

- **INV-STOK-PT-01 — "Ada di PT lain" menyala setiap kali di luar PT yang dibuka ada stok yang bisa dipesan.** Juga bila hanya satu PT lain yang
  punya. Barang BS, draf perbaikan, gudang retur, yang disisihkan, dan yang sudah dipesan tidak dihitung. Satu rumus untuk papan, saringan,
  kartu, unduhan, Permintaan Internal, dan pilihan "Ambil dari PT lain" di layar pemenuhan: `stock_figures.available_by_owner`, sama dengan angka sales
  (`stok_sales`) untuk setiap barang. Nama PT pemiliknya hanya untuk PT yang ditugaskan pada pembacanya. Uji di MongoDB asli:
  `tests/test_bp_T43_ada_di_pt_lain_mongo.py`; pemenuhan: `tests_mem/test_T43_pemenuhan_pt_lain.py`.
- **INV-MASUK-01 — akun contoh tidak tampil di versi yang dipasang, dan sandinya tidak ikut ke berkasnya.** Isian email dan sandi selalu mulai
  kosong. Tombol masuk cepat hanya tampil bila layar dibangun dengan `REACT_APP_KN_DEMO_DATA=true` (bawaan mati; dinyalakan
  `docker-compose.dev.yml`). Sandinya hanya di `config/akunContoh.js`, dimuat layar masuk lewat penanda itu. Pemeriksa:
  `scripts/guardrails/verify_akun_contoh.py` (kode dan hasil build). Uji: `components/__tests__/layarMasuk.test.js`.
- **INV-MASUK-02 — besar kecil huruf email tidak menentukan, dan email yang kembar tidak ditebak.** Satu arti "email yang sama" untuk membuat
  akun dan masuk: `user_admin_service.email_sama`, dan satu pembaku (`baku_email`) untuk pencarian dan hitungan salah sandi. Dua akun aktif yang hanya beda huruf besar ditolak dengan jalan keluarnya, hanya kepada
  orang yang sandinya cocok; salah sandi lima kali mengunci apa pun hurufnya. Uji: `tests_mem/test_masuk_huruf_email.py`.
- **INV-UI-20 — jendela yang dibuka terakhir selalu tampil paling atas, dan Esc menutup yang teratas saja.** Satu pintu lapisan
  `utils/lapisan.useZLapis` dan satu pintu Esc `utils/escapeLayers.useEscapeClose`, juga untuk jendela bawaan pustaka
  (`components/ui/dialog.jsx`). Tidak ada jendela yang menulis angkanya sendiri, dan semuanya digambar di luar isi halaman (`components/JendelaPortal.jsx`), jadi
  tidak tertutup kepala tabel atau kolom Aksi yang menempel. Urutan layar: jendela, pemberitahuan, panduan, lalu daftar
  pilihan. Pemeriksa: `scripts/guardrails/verify_satu_lapisan.py`; bukti titik tengahnya terlihat di komputer dan HP: `scripts/ui/uji_lapisan.js`.
  Uji: `components/__tests__/lapisanSatuPengatur.test.js`.
- **INV-PRODUK-01 — catatan kerja pendaftaran bukan keterangan produk.** Nama berkas, batch, pemasok, dan "PERKIRAAN" ada di `catatan_kerja` (hanya
  untuk yang boleh mengubah produk, di layar artikelnya); ukuran yang belum diukur ditandai `perkiraan` dan terlihat semua orang sampai nilainya diganti
  atau dinyatakan "sudah diukur". Kalimat lama yang masih di `description` dikenali saat dibaca, tulisan orang di depan atau di belakangnya tetap
  keterangan. Satu fungsi untuk setiap jawaban yang memuat barang atau artikel: `services/catatan_artikel.untuk_layar`; `jaring` di `redaksi_respons`
  menahan pintu yang lupa. Pemeriksa: `scripts/guardrails/verify_catatan_artikel.py` (kode) dan `tests_mem/test_PRODUK1_sapuan_catatan.py` (mengetuk
  semua alamat GET aplikasi, jadi alamat baru ikut diperiksa).
- **INV-PRODUK-02 — "milik PT" bukan "ada di kota saya".** Kalimat dan saringan yang menyebut PT memakai `stock_figures.own` (semua gudang PT itu,
  `stock_figures.angka_artikel`); angka kota kerja (`local`) disebut terpisah beserta nama kotanya. Uji: `test_PRODUK1_katalog.py`,
  `catalog/__tests__/rincianArtikel.test.jsx`.
- **INV-RND-WARNA-01 — barang yang lahir dari labdip berwarna sama dengan labdipnya.** Dibandingkan lewat id Pustaka, lalu nomor Pantone, lalu
  nama yang sudah dirapikan (`rnd_flow_service.banding_warna`). Beda = ditolak dengan menyebut kedua warnanya, sebelum apa pun lahir. Mungkin
  sama ("NAVY" dan "NAVY 5A", nama yang hanya kode, nama sama tetapi Pantone beda, hanya nomor Pantone) = ditegaskan orangnya sekali dan
  tersimpan di spesifikasinya. Acuannya satu untuk layar, pemeriksaan di muka, dan ACC (`acuan_warna`): labdip yang sedang diputus, lalu yang
  menang, yang ACC, yang terbaru; labdip yang warnanya bukan lagi warna target sekarang tidak menentukan apa pun. Uji:
  `tests_mem/test_T31_warna_labdip_varian.py`, `tests_mem/test_T31_warna_tegas_dan_kontrak.py`.
- **INV-RND-KONTRAK-01 — kontrak harga pemenang lahir bersama barangnya, dan tidak pernah hilang diam-diam.** Pemenang yang barangnya belum ada
  menyimpan syaratnya dulu (`decision.contract_pending`, tanpa pemasok dan harga); kontraknya dibuat saat SKU-nya lahir
  (`rnd_sample_service._lahirkan_kontrak`, aman diulang), dan sah tidaknya diperiksa sebelumnya. Masa berlaku yang sudah lewat = tanggal barunya
  diminta saat ACC (`KONTRAK_LEWAT`). ACC dan putusan memegang kunci berisi isiannya sampai sample-nya terikat; mati di tengah → diteruskan
  penyapu atau ACC ulang, sekali saja. Pemenang yang barangnya tidak lahir bersamanya (handfeel, spesifikasi ditolak) tidak dijanjikan apa-apa di
  layar dan kontraknya dibuat orangnya di rincian sample (`buat_kontrak_pemenang`); bila barangnya lahir belakangan, kontrak itu yang diikat.
  Dijalankan `scripts/gate.sh`: `tests_mem/test_T31_kontrak_pemenang.py`, `tests_mem/test_T31_warna_tegas_dan_kontrak.py`.
- **INV-MKO-PO-01 — order makloon "Beli + Proses" tidak pernah diam-diam tanpa PO bahan** (T-26, 28 Des 2026). Isian PO-nya diperiksa dengan
  pemeriksa PO itu sendiri sebelum order disimpan; harga 0 dicarikan `harga_beli.cari` dan ditolak dengan sebabnya bila tidak ada (tidak
  pernah harga jual). Ordernya tersimpan lebih dulu sambil memegang kunci `mko_po_bahan`; mati di tengah → diteruskan penyapu niat. Yang
  bahannya tidak (lagi) dipesan (PO gagal dibuat, ditolak, atau dibatalkan) bertanda "PO bahan belum dibuat" di daftar, rincian, dan meja
  (`tandai`, dihitung, jadi order lama ikut). Tombolnya membuat PO baru (yang lama tercatat di `po_bahan_lama`) atau menautkan PO yang
  sudah ada (`calon_po`): PT dan barang sama, sisa yang masih akan datang cukup, bukan milik pesanan khusus atau order lain. PO dari order yang
  dibatalkan berpindah satu kali ke satu pengganti dan tercatat asalnya (`makloon_order_asal`); Wizard menawarkannya sebelum membeli lagi. Klik bersamaan tetap satu PO, dan satu PO tetap satu order. Satu
  pintu: `services/makloon_po_bahan.py`. Uji: `tests_mem/test_T26_po_bahan_makloon.py`, `tests_mem/test_T26_po_bahan_lanjut.py`,
  `tests/test_bp_T26_po_bahan_dua_klik_mongo.py` (MongoDB asli), `makloon/__tests__/mkoPoBahan.test.js`.
- **INV-BELI-TUTUP-01 — isi pembelian di dokumen yang bukan PO hanya untuk yang boleh melihat PO.** Satu saringan untuk semua jawaban JSON:
  `services/beli_tertutup.py`, dipasang di `redaksi_respons`. Isian PO bahan hanya dibaca `makloon_po_bahan`; riwayat, peringatan, ekspor,
  cetakan, dan Tanya KN tidak memuatnya. Uji: `tests_mem/test_T26_po_bahan_lanjut.py`.
- **INV-ISI-TAGIHAN-01 — isi tagihan pemasok diperiksa satu aturan, dari cara mencatat yang mana pun.** (PP-12) Tagihan dari PO, faktur jasa
  makloon dan perbaikan, tagihan biaya (juga dari templat, mutasi bank, dan ongkir), tagihan kampanye, dan biaya masuk memakai
  `services/isi_tagihan.py`: nomor (huruf, spasi, dan tanda baca tidak membedakan, kecuali pemisah di antara dua angka; satu PT satu pemasok satu nomor), tanggal faktur yang wajar,
  jatuh tempo, PPN (kedua pihak PKP, paling banyak tarifnya dibulatkan ke rupiah), nomor seri pajak, ambang selisih, dan bulan yang ditutup di
  tempat jurnalnya jatuh. Barang yang belum diterima tidak menjadi hutang. Selisih harga barang: receh diabaikan; di dalam persen DAN di
  bawah batas rupiah (per tagihan, dan per PO bersama faktur sebelumnya) dicatat; selain itu dilihat orang lain. Selisih jasa punya angkanya
  sendiri, bawaan 0, dan tidak ikut angka barang. Yang menunggu dicocokkan lagi saat dibuka dan saat disetujui (`tagihan_po_service.terkini`). Hutang selalu sebesar fakturnya. Yang baru lahir hanya lewat `lahirkan` / `lahirkan_biaya_masuk`.
  Uang satu faktur untuk beberapa PO dibagi `bagi_per_po`, dan "PO ini sudah ditagih" dibaca `po_yang_ditagih`; `po_id` tagihan hanya PO
  pertamanya. Nota debit dinilai `services/nilai_retur_beli.py`: tidak pernah melebihi yang ditagih untuk barang itu, dan tidak memuat ongkos masuk
  (selisih biaya rollnya = selisih nilai buku retur). PO lama yang nilainya termasuk PPN punya satu tanda, `po_pricing.barang_termasuk_ppn`. Yang dihitung
  hanya yang SUDAH DIBUKUKAN (`isi_tagihan.tagihan_dibukukan`, `purchase_return_doc_state.DIBUKUKAN`), di bawah kunci PO yang sama dengan
  tagihan: retur, tagihan, dan pembatalannya atas satu PO bergantian. Yang dibukukan = yang dilihat penyetujunya (`nilai_retur_beli.pastikan_dilihat`):
  lain = 409 `angka_berubah` dan nilai barunya tersimpan. Hasil pemeriksaan yang tersimpan tidak pernah menjadi izin: tagihan
  yang melebihi barangnya ditolak setiap kali disetujui. Hutang dan nota debit selalu ke pemasok PO-nya (`isi_tagihan.beda_pemasok`): tagihan yang
  pemasoknya beda ditolak saat dikirim dan disetujui, retur saat dibuat, disetujui, dan diterima pemasoknya; pemasok PO tidak bisa diganti selama ada
  tagihan (draf pun), retur, atau pembayaran atas PO itu. "Yang dilihat" berlaku juga di "pemasok menerima". Nilai dokumen dibaca
  `core_utils.total_dokumen`: nol = gratis, bukan tidak terisi.
  Pintu baru (foto, Tanya KN, impor) wajib lewat situ. Tagihan lama hanya dibaca. Pemeriksa: `scripts/guardrails/verify_isi_tagihan.py`. Uji:
  `tests_mem/test_GB_PP12_satu_pemeriksa.py`, `tests_mem/test_GB_PP12_tagihan_po.py`, `tests_mem/test_GB_PP12_tinjauan.py`, `tests_mem/test_GB_PP12_retur_dibukukan.py`, `tests_mem/test_GB_PP12_satu_nilai_retur.py`, `tests_mem/test_GB_PP12_temuan_gabungan.py`, `scripts/uji_mati/isi_tagihan.py`, `retur_tagihan.py`, dan `pemasok_tagihan.py` (MongoDB asli: dua orang
  bersamaan, mati di tiap tulisan), `purchasing/__tests__/pp12TagihanPo.test.js`.
- **INV-HUTANG-01 — satu daftar hutang terbuka, satu tempat potongannya, dan harga PO yang sah** (PP-22, PP-13, PP-11, 28 Des 2026).
  *Hutang terbuka* = `vendor_bill_service.open_payables`: tagihan yang sudah dibukukan ditambah biaya masuk, sisa `bill_financials` (nol, ditutup, dan yang
  belum disetujui bukan hutang), jatuh tempo = jadwal kontrabon yang sudah disetujui, isian di tagihan, lalu tanggal tagihan + termin. Dibaca layar Hutang, umur
  hutang, kartu pemasok, calon kontrabon, Posisi Keuangan, arus kas, meja, lonceng, Tanya KN, dan cek harian; totalnya dibandingkan setiap hari
  (`subledger_check_service.hutang_semua_layar`). Barang yang belum ditagih = `grir_service.semua_baris`.
  *Nota debit retur* = `nota_debit_service` (`pakaian`, `tersedia`): potongan di kontrabon dan `nota_debit_pemakaian` selalu dibaca bersama, dipesan di bawah kunci notanya.
  Setiap cara membayar memotong nota debit lalu uang muka (`ap_payment_service.usulan_potongan` / `usulan_kontrabon`), dihitung dari sisa hutang sebelum kas; diturunkan
  atau dilewati karena kasnya penuh = wajib alasan, tertulis di riwayat bayar dan linimasa (`potongan_dilewati`). Potongan yang sudah dipakai bisa ditarik satu per satu
  tanpa membatalkan pembayarannya. *Kas kontrabon tidak pernah melebihi nilai bersih yang disetujui* (`contra_bon_service.nilai_disetujui`): nilainya naik →
  `kembali_menunggu` persetujuan orang lain, diperiksa lagi setiap kali dibayar.
  *Harga dan isi satuan PO* = `po_persetujuan.po_berlaku` (isi yang terakhir disetujui) lewat `po_pricing` dan `receiving_uom_service.barang_tugas`; harga yang masih menunggu
  persetujuan tidak menilai barang datang, dan tidak bisa disetujui sesudah barangnya datang.
  Pemeriksa: `scripts/guardrails/verify_hutang_terbuka.py`. Uji: `tests_mem/test_GB_PP22_satu_hutang.py`, `tests_mem/test_GB_PP13_potongan_ditawarkan.py`,
  `tests_mem/test_GB_PP13_tinjauan.py`, `tests_mem/test_GB_PP11_nilai_terima.py`, `scripts/uji_mati/potongan_bayar.py` (MongoDB asli: mati di tiap tulisan, dua orang bersamaan).
- **INV-UANG-KELUAR-01 — setiap kas keluar bertanya dulu ke aturan orang kedua** (PP-14, 28 Des 2026). Semua fungsi yang melahirkan kas keluar
  terdaftar di `services/uang_keluar.py:PINTU` beserta aksi kontrolnya dan fungsi yang bertanya; penilainya tetap `dual_control`. Satu arti: yang mengeluarkan
  uang bukan yang membuat atau mengesahkan dokumennya. Uang tanpa dokumen (biaya kampanye, beli aset) di atas batas diarahkan ke tagihan; jurnal manual yang
  mengurangi kas menjadi usulan. Cicilan satu dokumen dijumlah; dengan `kontrol.batas_dihitung = pemasok_hari` semua dokumen ke pemasok itu hari itu dijumlah
  (`uang_keluar_hari`, tulisan tunggal; yang dibatalkan langsung tidak dihitung). Uang retur pelanggan ditanya lagi saat keluar (`periksa_uang_retur`). Kelebihan bayar tagihan menjadi uang muka hanya lewat aturan uang muka pemasok. Rekening pemasok atau gaji yang diganti
  menulis tandanya di tulisan yang sama (`services/rekening_diganti.py`; pembandingnya rekening yang terakhir pernah berlaku), dikabarkan, dan ditandai di form bayar dan daftar transfer gaji.
  Pemeriksa: `scripts/guardrails/verify_uang_keluar.py`. Uji: `tests_mem/test_GB_PP14_uang_keluar.py`, `finance/payments/__tests__/pp14Rekening.test.js`,
  `scripts/uji_mati/orang_kedua.py` (MongoDB asli: dua orang bersamaan, mati di tiap tulisan, nominal dan orang acak).
- **INV-SATU-FAKTUR-01 — satu faktur, satu surat jalan, satu perjalanan dicatat dan dibayar sekali** (PP-15, 29 Des 2026). Nomor faktur yang sama dari satu
  pihak DITOLAK di tagihan maupun biaya masuk (`isi_tagihan.tolak_nomor_ganda`; dua orang bersamaan di dua tempat dinilai bergantian, `_simpan_sekali`).
  Yang hanya MUNGKIN sama DITANYA (`services/mungkin_kembar.py`, 409 `MUNGKIN_KEMBAR`): tagihan tanpa nomor dengan nilai sama, draf bulanan yang bulannya sudah
  bertagihan, aset bernama dan bernilai sama, ongkir yang sudah dicatat, dan surat jalan pemasok atau mitra dari pintu mana pun. Layarnya bertanya di satu tempat
  (`frontend/src/services/tanyaKembar.js`), lalu permintaan yang sama dikirim lagi dengan kepala `X-Tetap-Catat`. Dua orang bersamaan dinilai bergantian per nilai,
  jadi yang kedua juga ditanya. Mutasi bank yang dicatat sebagai tagihan baru menyebut dulu tagihan terbuka pemasok itu yang sisanya sama (409 `MUNGKIN_PEMBAYARAN`). Satu faktur ekspedisi boleh menagih beberapa
  catatan ongkir (`ongkir_ids`), nilainya selalu sama dengan jumlahnya. Ongkir retur yang dibayar dari kas punya satu kas per jurnal (`kas_ongkir_retur`).
  Pemeriksa: `scripts/guardrails/verify_satu_faktur.py`. Uji: `tests_mem/test_GB_PP15_satu_faktur.py`, `test_GB_PP14_tinjau.py`, `purchasing/__tests__/pp15SatuFaktur.test.js`.
- **INV-HARGA-BELI-01 — harga beli dicari di satu tempat.** `harga_beli.cari` (PP-07): kontrak, Kontrak Pembelian, lalu yang terbaru di antara PO
  sah terakhir ke pemasok itu di PT yang sama dan daftar harganya; harga jual dan HPP tidak pernah. Selalu per satuan yang diminta, termasuk
  dari bal dan roll menurut isi PO itu sendiri; yang tidak bisa dihitung kosong beserta sebabnya.
- **INV-VP-01 — satu kain satu artikel, pemasok berbeda = varian berbeda** (U01, VP-1, 28 Des 2026). Artikel yang pemasoknya di varian (`product_templates.pemasok[]`)
  berkode pendek `KF-WV26000001` dan tidak punya pemasok atau asal; kode variannya tetap lengkap (`KF-WV26000001-L-ABC-002-A`), jadi label, tag, dan dokumen lama
  tidak berubah. Pemasok varian = `variant_options.supplier` (identitas), ikut `variant_key`, tidak pernah ikut nama, label varian, atau nama warna. Satu nomor warna =
  satu warna untuk semua pemasok, dicocokkan orang. Saudara mutu wajib milik pemasok yang sama. Pemasok kedua hanya bila `katalog.pemasok_kedua` PT-nya menyala
  (bawaan mati; selama mati artikel dan kodenya lahir seperti sebelumnya). Satu pintu: `services/varian_pemasok_service.py`; pola kode hanya di
  `services/kode_produk_service.py` dan `frontend/src/utils/polaKode.js`. Pemeriksa: `scripts/guardrails/verify_varian_pemasok.py` (kode) dan
  `varian_pemasok_service.periksa_data` lewat `scripts/verify_data_integrity.py --only varian_pemasok` (data). Uji: `tests_mem/test_VP1_varian_pemasok.py`,
  `tests/test_bp_VP1_varian_pemasok_serentak.py` (MongoDB asli), `catalog/__tests__/VarianPemasok.test.jsx`.
- **INV-VP-02 — memindahkan artikel ke kode pendek tidak mengubah stok, nilai, atau nomor apa pun** (VP-2, 28 Des 2026). Alatnya menghitung sendiri sebelum dan
  sesudah, per artikel dan untuk seluruh data (`varian_pemasok_migrasi.hitungan`: roll dan panjangnya per barang, PT, gudang, status; nilai roll per PT; saldo
  semua akun; mutasi, lot, tag, label, antrean cetak; kode, nama, harga barang; semua nomor dokumen). Hitungan artikelnya sendiri beda: artikel itu dikembalikan, yang lain tetap
  jalan; yang berubah di luar artikelnya selagi alat berjalan disebut di akhir bersama daftar yang tertinggal. Satu artikel dikerjakan di dalam kuncinya, aman diulang, dan yang mati di tengah diteruskan atau langsung dibatalkan. Artikel yang tidak rapi, atau yang kode pendeknya sama dengan artikel lain,
  dilewati sendiri tanpa menghentikan yang lain. Dibalik kembali persis, dalam urutan apa pun, selama belum ada varian dari pemasok kedua; yang sudah diganti orang
  sesudahnya dibiarkan dan disebut. Sebelum memasang versi aplikasi yang lama: `--batalkan-semua`. Sakelar `katalog.pemasok_kedua` ditolak selama PT itu masih punya
  artikel berkode panjang (`varian_pemasok_service.periksa_nyala`), dan berstatus `not_used` sampai VP-3 sampai VP-5 terpasang. Kain yang mirip hanya didaftar (V3). Alat: `backend/scripts/varian_pemasok.py`; di data nyata hanya atas perintah pemilik, sesudah cadangan. Uji: `tests/test_bp_VP2_migrasi_mongo.py` (MongoDB
  asli, dimatikan sebelum setiap tulisan), `tests/test_bp_VP2_jalur_sulit_mongo.py`, `tests_mem/test_VP2_pemasok_antar_pt.py`, `tests_mem/test_VP2_sakelar_dan_kunci.py`.
- **INV-VP-03 — satu pesanan tidak mencampur versi warna tanpa persetujuan toko** (VP-3, keputusan pemilik 28 Des 2026). Versi = pemasok warna itu
  (`products.versi_pemasok`); bagi gudang barang yang berbeda, bagi sales satu warna yang menyebut "2 versi warna", tanpa nama pemasok. Satu versi tidak cukup, atau
  keranjang memuat dua versi → 409 berpilihan sebelum ada yang dicadangkan, dan sekali lagi bila didahului orang di antaranya. Toko setuju = dua baris dan catatan
  `sales_orders.versi_approvals` (orang toko, pencatat, waktu), tampil di detail pesanan, cetakan, dan tugas gudang. Dicabut sebelum dikirim → satu versi lagi, atau versi
  itu ditahan saat dipindai gudang dan di surat jalan. Perubahan pesanan dinilai dari isi akhirnya dibanding awalnya, bukan dari nama tombolnya. Harga PT dan harga khusus
  toko dibaca per warna: versi tanpa isian sendiri memakai harga versi lain warnanya. Satu pintu: `services/versi_warna.py`; di layar `components/VersiWarna.jsx`, `pos/pilihanVersi.js`, `orders/OrderVersiWarna.jsx`. Pemeriksa:
  `scripts/guardrails/verify_versi_warna.py` (kode), `versi_warna.periksa_data` lewat `verify_data_integrity.py --only varian_pemasok` (data). Uji: `tests_mem/test_VP3_*.py`,
  `tests/test_bp_VP3_versi_serentak.py` (MongoDB asli), `features/__tests__/vp3VersiWarna.test.jsx`.
- **INV-PENUHI-01 — satu rencana pemenuhan, satu transaksi antar-PT dan satu PR** (28 Des 2026). `fulfillment_plan_service.decide_plan` menulis niat `rencana_pemenuhan` sebelum dokumen
  pertamanya lahir. Permintaan antar-PT dan PR membawa `rencana_ref` sejak lahir, keputusannya `rencana_id`: sesudah server mati, dokumen itu yang dipakai, dikenali dari penandanya dan bukan
  dari kemiripan jumlah atau waktu. Transaksi antar-PT langsung dikenali dari `kunci_kirim`; jurnal, saldo antar-PT, dan eliminasinya ditulis di bawah satu kunci. Rencana yang
  ditolak atau terhenti tidak pernah dijalankan atas nama pilihan lain, dan yang belum menjadi transaksi atau PR hanya dibuat bila lolos pemeriksaan rencana baru pada keadaan sekarang. Rute keputusan lama ditutup
  (`alamat_ditutup.py`, dijaga `verify_pintu_alamat_yatim.py`). Pemeriksa: `tests_mem/test_rencana_pemenuhan_terhenti.py`; di MongoDB asli `scripts/uji_mati/rencana_pemenuhan.py` dan `dokumen_dulu.py`.
- **INV-PINDAH-01 — roll hanya boleh ditahan pindah gudang yang ada dan masih berjalan** (PINDAH-1, 29 Des 2026). `services/pindah_gudang.buat` menulis niat `buat_pindah` beserta id
  pindahannya sebelum roll pertama ditahan: sesudah server mati pindahan yang sama diteruskan, atau semua rollnya dilepas. Mengurungkannya membatalkan
  dokumennya DULU (hanya yang masih menunggu persetujuan), baru melepas rollnya; bagian yang sudah dipakai orang dibiarkan hidup. Niat ditulis sebelum apa pun berubah, di pintu mana pun
  (`verify_atomic_claim.periksa_niat_dulu`). Roll yang lepas dari pesanannya selagi menunggu keluar dari dokumen
  saat dikirim (`isi_berangkat`), dan pindahan yang semua rollnya lepas ditolak (`pastikan_berisi`), jadi "Selesai" berarti barangnya memang pindah. Pengembalian roll di bawah kunci
  `transfer_return`. Jumlah dan nilai stok per PT tidak berubah di langkah mana pun. Pemeriksa: `tests_mem/test_PINDAH1_pindah_gudang.py`, di MongoDB asli `scripts/uji_mati/pindah_gudang.py`,
  data `scripts/cek_data_2026_12_29_roll_pindah_tertahan.py` (hanya membaca).
- **INV-NIAT-01 — "sedang dipakai" bukan kegagalan** (29 Des 2026). Niat yang terbentur kunci orang lain tetap menunggu dan dicoba lagi penyapu; hanya penolakan aturan yang tercatat gagal
  (`niat.belum_jadi`, dipakai `lanjutkan`, `batalkan`, dan pintu yang menangani galatnya sendiri). Yang menunggu tetap tampil di Posting Gagal beserta sebabnya dan
  batas 7 hari penyapu tidak mundur sendiri; yang terbentur dokumen yang terkunci proses GAGAL tercatat gagal (`atomic_claim.sedang_dipakai`). Yang diminta batal tetap diteruskan sebagai pembatalan (`minta_batal`).
- **INV-MEJA-01 — Meja Peran: satu susunan, satu tabel kelompok, satu angka** (T-08, U12, U13, 28 Des 2026). Keempat meja (Admin Sales, MD, Gudang,
  Sample; juga di HP) memakai `frontend/src/features/desks/meja/MejaKerja.jsx`: daftar antrean, isinya, rincian beserta tombolnya. Kelompok
  (menahan barang, menahan uang, lainnya) dan nama pendek tiap antrean hanya di `services/kelompok_antrean.py`; isi kelompoknya bisa diubah di
  Pengaturan (`desk.antrean_menahan_barang`, `desk.antrean_menahan_uang`). Urutannya kelompok, lalu yang paling lama menunggu. Form kerjanya
  dialog yang sama dengan layar lain, digambar di panel lewat `context/FormDiPanelContext`; tidak ada pintu simpan baru. Orang yang tidak berhak
  tetap melihat pekerjaannya dan membaca peran yang berhak (`pemegang`). "Perlu diperiksa" = `so_release_service.PERLU_DIPERIKSA` di meja,
  Pusat Persetujuan, Beranda, dan pengingat. Sesudah sebuah simpanan berhasil formnya dilepas sampai data barunya tiba, dan meja pindah satu
  kali saja (`useMeja.proses`); sesudah pindah sendiri tombolnya diam sebentar. Gudang yang dipilih di pemilih lokasi menyaring Meja Gudang untuk
  semua PT (`lingkup_gudang.cakupan_meja_gudang`, T-41). Keputusan pemenuhan yang sama tidak menjadi dua transaksi (`kunci_pesanan`, `simpan_usang`). Semua jalan keluar
  dari isian yang belum disimpan bertanya lewat satu pintu, `utils/penjagaIsian.js`. Pemeriksa: `scripts/guardrails/verify_kelompok_antrean.py`.
  Uji: `tests_mem/test_MEJA_PERAN_susunan.py`, `tests_mem/test_MEJA_PERAN_pemenuhan.py`, `tests/test_bp_MEJA_dua_orang_mongo.py` (MongoDB asli),
  `features/desks/meja/__tests__/mejaKerja|mejaAman|mejaRincian|mejaSisa.test.js`, `utils/__tests__/penjagaIsian.test.js`,
  `features/mobile/__tests__/kembaliIsian.test.js`, `tests_mem/test_GB_G3-A_p3_meja.py`.
- **INV-GUDANG-MENU-01 — menu Gudang & Logistik menurut gudang, bukan PT (T-41).** Gudang yang sama berisi sama untuk petugas, Admin, dan Manajer, PT
  mana pun yang dipilih di layar lain. Pintunya kepala `X-Lingkup-Kerja` (`hooks/useMenuGudang.js` → `services/lingkup_gudang.siapkan`): yang
  terbaca hanya PT penugasan akunnya (petugas gudang: semua PT di gudangnya), dan PT pemilik adalah saringan (`components/SaringanPt.jsx`).
  Layar gudang tidak mengirim PT sendiri; unduhan memakai saringan yang sama; di luar menu itu semuanya tetap per PT. Bila bilah atas menunjuk
  satu gudang, saringan dan kolom Gudang hilang di semua layar itu (`components/SaringanGudang.jsx`, `hooks/useKolomMenuGudang.js`). Keadaan stok
  ("Tersedia", "Stok rendah", "Pilih rollnya", "Untuk pesanan", "Tertahan", "Habis") dihitung sekali di `stock_figures.keadaan_stok`; "Habis" hanya bila fisiknya
  nol. Unduhan memuat semua PT hanya untuk daftar yang disebut di `lingkup_gudang.UNDUHAN_GUDANG`; daftar lain dan daftar baru tetap menurut
  PT orangnya, dan hak berkas latarnya dinilai dengan aturan yang sama saat diunduh. Pemeriksa:
  `scripts/guardrails/verify_menu_gudang.py`. Uji: `tests_mem/test_GUDANG1_menu_gudang.py`, `features/__tests__/gudang1MenuGudang.test.js`.
- **INV-RAK-01 — susunan gudang dan letak roll tidak saling menimpa (GUDANG-2, T-40).** Susunan (`warehouses.zones`) hanya ditulis lewat
  `location_service.save_warehouse_structure` dengan nomor yang dilihat pengirimnya (`zones_rev`); berbeda = 409 dan layar memasang perubahannya di
  susunan terbaru, kecuali bagian yang sama sudah diubah orang lain sejak jendelanya dibuka (`awal`, dibandingkan di setiap simpan). Denah: yang
  dikirim hanya rak dan tanda yang digeser sendiri. Mengganti kode rak ikut mengganti kode di rollnya lewat `selaraskan_kode_rak` (diteruskan saat
  server menyala, di latar, dan oleh tugas `kode_rak_selaras` bila terhenti): jejaknya ditulis dulu (`location_migrations`, `jenis` "kode_rak"; dikembalikan
  dengan `kembalikan_kode_rak`), bedanya dihitung ulang sesudah menulis, dan rak yang susunannya tanpa kode tidak menghapus kode di rollnya. Rak yang dihapus atau diganti kodenya dikunci dengan kunci yang sama dengan menaruh roll, jadi tidak
  ada roll di alamat yang sudah tidak ada. Menaruh roll lewat `putaway_roll`: roll yang sedang dipindah gudang ditolak. Lokasi Rak paling banyak empat
  tab dan gudangnya dipilih di bilah atas saja. Alamat rak = baris dan nomor rak (A-01); tingkat dan kotak hanya tampil di rak yang memang dibagi.
  Letak rak di denah (`racks[].pos`) disimpan lewat pintu yang sama; yang belum digeser diatur otomatis. Pemeriksa: `scripts/guardrails/verify_susunan_gudang.py`.
  Uji: `tests_mem/test_GUDANG2_rak.py`, `tests/test_bp_GUDANG2_mongo.py` (MongoDB asli), `features/__tests__/gudang2SusunanGudang.test.js`.
- **INV-HPP-ROLL-01 — harga pokok roll yang masih kosong diisi Keuangan lewat satu pintu (U08).** `services/harga_pokok_roll.isi`, izin
  `costing.set`: per PT, per artikel, warna, dan mutu roll (BS terpisah), ditulis hanya ke roll yang harga barangnya masih kosong
  (`tanpa_harga`, satu saringan untuk layar, pengingat, dan Tutup Buku). Yang diisi harga barangnya; ongkos perbaikan yang sudah tercatat
  ditambahkan di atasnya. Yang dijurnal selalu nilai roll sesudah dikurangi nilai bukunya sebelum itu, tepat sekali (atau ikut saldo awal).
  Pembatalannya membalik sisa roll dan potongannya saat itu, jadi stok = buku sebelum dan sesudahnya. Stok awal masuk tanpa harga. Layar gudang
  tidak menampilkan dan tidak menerima harga pokok. `costing.set` tidak ikut peran dasarnya dengan sendirinya. Pemeriksa:
  `scripts/guardrails/verify_menu_gudang.py` butir 3 dan 4. Uji: `tests_mem/test_GUDANG1_harga_pokok.py`, `test_GUDANG1_tinjauan.py`,
  `tests/test_bp_GUDANG1_mongo.py` (dua orang, server dihentikan paksa), `scripts/uji_mati/harga_pokok.py` (MongoDB asli, tiap langkah).
- **INV-HPP-ROLL-02 — panjang roll berubah hanya bila harga yang dibaca masih sama.** Yang memotong, mengoreksi, mengirim, atau menjurnal nilai
  roll mensyaratkan harga itu di tulisannya (`services/harga_roll.syarat`) dan mengulang bila Keuangan baru mengisinya
  (`dengan_harga_terbaru`); dokumen yang memegang kunci saga ditunggu pengisi harga, dan yang terhenti menahannya
  (`persediaan_berjalan.tunggu_pengubah_stok`). Pemeriksa: `scripts/guardrails/verify_harga_roll.py`. Uji:
  `tests_mem/test_GUDANG1_harga_bersamaan.py`, `scripts/uji_mati/harga_pokok.py potong koreksi`.
- **INV-BACA-01 — hitungan dan putusan stok, uang, dan persetujuan membaca SEMUA baris, atau berhenti dengan pesan** (PP-05, 28 Des 2026). Arti
  `to_list(n)` ada di satu tempat, `backend/batas_baca.py`: tanpa urutan dan tanpa `.limit()` = semuanya (`n` hanya perkiraan; berhenti dengan pesan di
  100.000 baris); berurutan = daftar untuk dilihat, dan jawabannya menyebut "n dari M" (`X-Data-Terpotong`, spanduk `PeringatanTerpotong`);
  `.limit(n)` = memang sekian baris. Bacaan yang sengaja memotong koleksi stok, uang, atau putusan ditandai di kodenya: `# daftar:`, `# contoh:`,
  atau `# bergilir:` beserta alasannya; yang lama tercatat di `scripts/guardrails/baselines/bacaan_lengkap.json` dan hanya boleh menyusut. Isi opname lebih dari 1.000 roll disimpan satu dokumen
  per roll di `cycle_count_lines` lewat satu pintu, `services/isi_opname.py`; pembaca lain memakai `isi_opname.muat`, bukan `roll_count.expected` atau `roll_count.scans` langsung.
  Daftar berhalaman selalu berpemecah seri: `pagination.fetch_page` menambahkannya sendiri, bacaan `.skip()` lain mengakhiri urutannya di `id` (`urut_pasti`); tanpa itu
  baris bertanggal sama tertukar tempat antar halaman dan sebagian tidak pernah tampil. Pekerjaan yang diteruskan di belakang layar (`_finalisasi_sabar`) mengabarkan hasilnya
  apa pun itu lewat lonceng, juga bila servernya mati dan diteruskan penyapu. Pindaian opname hanya dijawab `duplicate` bila memang tersimpan.
  Pemeriksa: `scripts/guardrails/verify_bacaan_lengkap.py` (+ `--self-test`, `--lapor`). Uji: `tests_mem/test_GB_G5-D_batas.py`,
  `tests/test_bp_PP05_bacaan_lengkap_mongo.py`, `tests/test_bp_PP05_opname_besar_mongo.py` (MongoDB asli).
- **INV-PEMEGANG-01 — satu roll satu pemegang, dan satu pintu yang menjawab siapa** (PP-06, 28 Des 2026). Pemegangnya: pesanan, pindah gudang, perbaikan, mitra makloon, retur
  pelanggan yang belum diputus, retur beli, usulan hapus BS, Barang Keluar Manual, penyisihan, tahanan. `services/pemegang_roll.py` membaca semuanya dari dokumen rollnya
  (`catatan`) dan memberi satu kalimat (`kalimat`, `alasan`, `tolak`) yang dipakai semua layar; layanan tidak menulis kalimatnya sendiri. Mencari roll di luar alokasi pesanan
  memakai `roll_state.BEBAS` (atau `boleh_diambil(<id pemilik sisihannya>)`), bukan `TIDAK_DITAHAN`; yang boleh berbeda tercatat beserta alasannya di
  `scripts/guardrails/baselines/pemegang_roll.json`. Ditegakkan lagi di tulisannya: `roll_state.transition` menolak roll sisihan berpindah ke pihak lain tanpa `sisihan=`.
  Pindah gudang boleh membawa roll sisihan; sisihannya ikut. Tahanan QC dicatat per SPK (`roll_hold_service.per_spk`): satu SPK hanya mencabut miliknya, dan roll gagal yang sudah
  dilepas orang tidak ditahan lagi oleh SPK itu. Pekerjaan yang mengubah nilai roll lebih dulu (turun ke karung) memegang rollnya dulu.
  Menyisihkan hanya lewat `pemegang_roll.sisihkan`; menahan dan melepas hanya per roll lewat `roll_hold_service`; membuang lewat `roll_service.buang_roll`. Melepas satu pemegang tidak
  membebaskan roll yang masih dipegang yang lain. Opname tidak menghapus roll yang dipegang dokumen: selisihnya tinggal beserta sebabnya. Truk tidak berangkat selagi membawa roll
  tertahan yang belum diizinkan (`roll_ditolak_pesanan.periksa_berangkat`). Menahan, melepas, dan menghapus BS satu tulisan per roll tanpa kunci: saldonya dihitung ulang penyapu
  (`saldo_tertinggal.sapu`) bila servernya mati sebelum sempat.
  Penjaga: `scripts/guardrails/verify_pemegang_roll.py` (+ `--self-test`). Uji: `tests_mem/test_PP06_pemegang_roll.py`, `scripts/uji_mati/pemegang_roll.py` (MongoDB asli).
- **INV-OPNAME-ROLL-01 — opname membetulkan roll yang dihitung, satu kali** (PP-18, 29 Des 2026). Stok hanya berubah lewat opname per roll (A03): yang keluar adalah roll yang dinyatakan tidak ada,
  bukan yang dipilih sistem. Dua opname atas roll yang sama: yang kedua dihitung lagi (syarat panjang dan rak saat dipindai). Roll yang jumlahnya dipegang dokumen lain tidak diubah, salesnya
  dikabari (`opname_aturan.sebab_ukuran_tertahan`, `kabari_sales`); roll yang pergi sesudah dihitung dilewati, tidak menahan opnamenya. Jurnal dan mutasi selisih bertanggal hari dihitung
  selama bulannya belum ditutup (`opname_aturan.tanggal_hitung`, C17), tidak lebih tua dari saat stok opname itu dicatat dan tidak di masa depan (`saat_dihitung`). Hitungan yang diganti tinggal di `riwayat`, tidak hilang.
  Uji: `tests_mem/test_PP18_opname_roll.py`; dua proses dan server mati di MongoDB asli: `scripts/uji_mati/opname.py roll|balap roll|dua|pindai`. Alamat per barang: `alamat_ditutup.py`.
- **INV-MUTU-ROLL-01 — mutu roll hanya ditulis lewat pintu mutu** (PP-17, 29 Des 2026). `services/grade_service.py`: `set_roll_grade` untuk perubahan mutu saja; `tulisan` (kolom dan
  riwayatnya) lalu `tuntaskan` (pindah kode grade, nilai BS turun, kabar ke sales pemakainya) untuk pekerjaan yang sekaligus mengganti status rollnya: hasil perbaikan, keputusan QC, lepas
  karantina retur, potongan retur. Orang yang mengoreksi mutu (`KOREKSI`) ditolak bila rollnya dipegang dokumen lain; hasil pemeriksaan tetap diterima dan salesnya dikabari. Mutu yang dihitung
  petugas saat barang datang atau hasil makloon tersimpan apa adanya. Roll yang mutunya di bawah grade kode barangnya tidak dibagikan sendiri ke pesanan (`bs_penjualan.di_bawah_kode`).
  "Tersedia" di semua layar = yang bisa dipesan tanpa memilih roll: roll itu dipisah satu kali di `stock_figures.segments` (`keadaan_roll.di_luar_tersedia`) dan disebut dengan satu kalimat
  (`PilihRoll.jsx`); stok fisiknya tetap. Pembaca angka stok tidak menguranginya lagi. Turun ke grade yang belum punya persen harga ditolak.
  Penjaga: `scripts/guardrails/verify_mutu_roll.py` (+ `--self-test`). Uji: `tests_mem/test_PP17_mutu_roll.py` (`test_tersedia_satu_arti_di_semua_layar`), `scripts/uji_mati/pemegang_roll.py mati perbaikan_mutu`.
- **INV-ATURAN-GUDANG-01 — gudang yang diatur menolak barang lain di semua jalan masuk, lewat satu pemeriksa** (pemilik, 29 Des 2026). `services/placement_rules.py`:
  `tolak_bila_melanggar` sebelum apa pun ditulis, `sebab_ditolak` untuk peringatan dini. Tidak ada daftar aturan atau pemeriksa kedua. Bawaan semua gudang: semua barang; aturan yang
  dipilih tanpa isi tidak bisa disimpan. Transit, penerimaan, dan inspeksi hanya disinggahi; barang yang sudah ada, pulang ke gudang asalnya, atau dokumennya sudah berjalan tidak ditahan.
  Penjaga: `scripts/guardrails/verify_aturan_gudang.py` (+ `--self-test`, alasannya di `baselines/aturan_gudang.json`). Uji: `tests_mem/test_ATURAN_GUDANG.py`. Cek data (hanya membaca):
  `scripts/cek_data_2026_12_29_aturan_gudang.py`.
- **INV-DATANG-LOT-01 — kartu lot menyebut nomor lot pemasok milik rollnya, dan satu roll surat jalan dicatat sekali** (BM-1, 29 Des 2026). Nomor lot dibaca dari rollnya
  (`lot_service.lot_pemasok_per_celup`, dipakai penutup penerimaan dan pemeriksaan sebelum menutup). Yang rollnya tidak bernomor memakai nomor yang diketik orang; tebakan dari surat jalan tidak
  pernah memakai nomor lot lain di penerimaan yang sama. Mencatat roll bernomor urut, diukur atau dari label, memegang kunci pendek nomor itu dan membaca rollnya. Roll baru terhitung sesudah masuk ke
  tugasnya (`receiving_roll_service.roll_di_tugasnya`); yang tertinggal karena server mati dibuang sebelum hitungan ditutup. Label pemasok dianggap sama bila nomor dan lotnya sama. Label yang cocok
  dengan roll yang sudah diukur tanpa label, dan ukuran yang cocok dengan roll yang sudah dicatat dari labelnya, tidak dicatat sebelum orangnya menjawab (409 `ROLL_TADI`; kapan ditanya:
  `goods_receipt_service._perlu_ditanya`). Kedatangan atau tugas terima yang rollnya dicatat dengan dua cara, atau oleh lebih dari satu orang, tidak bisa selesai dihitung sebelum jumlah roll di lantai sama dengan yang tercatat
  (`services/hitung_lantai.periksa`). Yang dibandingkan hanya lot yang tertulis (`hitung_lantai.lot_tertulis`), bukan cadangan dari surat jalan. Hasil ukur mengganti ukuran label hanya lewat `receiving_roll_service.konfirmasi_ukuran`. Kode pemasok dikenali
  bersama warnanya (`dn_rules.desc_key`), dibandingkan utuh; yang ragu tidak pernah "exact" dan membawa `match.alasan` ke layar. Uji: `tests_mem/test_BM1_barang_masuk.py`,
  `scripts/uji_mati/terima.py sama`. Cek data (hanya membaca): `scripts/cek_data_2026_12_29_lot_pemasok.py`.
- **INV-DATANG-TUGAS-01 — jumlah diterima di tugas terima sama dengan roll yang masuk ke tugasnya** (BATAL-ROLL, 29 Des 2026), ditambah yang diterima tanpa roll (pindai lama). Yang membatalkan,
  mengukur ulang, atau menyelesaikan penerimaan memanggil `receiving_roll_service.hitung_ulang_tugas`; tidak ada yang mengurangi sendiri. Uji: `tests_mem/test_BM1_barang_masuk.py`,
  `scripts/uji_mati/terima.py batal`.
- **INV-HARGA-JUAL-01 — harga jual yang disimpan adalah harga yang dipakai, dan mengganti harga tidak menyentuh pesanan** (PP-08, PP-09, 28 Des 2026). Urutannya satu:
  harga khusus yang disetujui, harga pelanggan, harga PT, harga umum. "Yang mana berlaku" di antara dua harga selapis hanya diputus `services/harga_masa.py` (hari mulai berlaku WIB,
  lalu yang ditetapkan terakhir). Harga PT dan harga umum hanya diganti `pricelist_service` (satu PT, atau semua PT sekaligus), harga satu toko hanya `customer_price_service`; harga di kartu
  barang dan di impor barang hanya dipakai saat barangnya lahir. Semua penulis pesanan memakai `customer_price_service.untuk_pesanan`, dan layar yang
  menampilkan harga sebelum memesan memakai `harga_baris` (jumlah, satuan, dan pembulatan yang sama); harga, termin, atau PPN yang berubah selagi keranjang terbuka ditanyakan
  dulu (`HARGA_BERUBAH`, `SYARAT_BERUBAH`). "Semua PT" dan impor memakai satu giliran per barang beserta penandanya: yang kalah cepat diberi tahu. Harga di bawah modal minta alasan. Pesanan yang sudah ada hanya berubah lewat Ubah pesanan: `config_impact_service` (Koreksi Harga lama) dihapus.
  Pemeriksa: `scripts/guardrails/verify_harga_jual.py`. Uji: `tests_mem/test_PP08_harga_jual.py`, `tests_mem/test_PP08_tinjauan.py`, `tests_mem/test_PP09_koreksi_harga.py`, `tests/test_bp_PP08_harga_bersamaan_mongo.py` (MongoDB asli).
- **INV-SYARAT-TOKO-01 — termin dan PPN pesanan diambil dari tokonya di semua pintu, lalu tersimpan di pesanannya** (PP-10, 28 Des 2026). Diputus satu fungsi,
  `services/cara_bayar_toko.py`: termin kredit toko, cara bayar di kartu toko, termin bawaan PT, lalu yang diizinkan; sumbernya disimpan (`payment_term_source`, `tax_source`) dan yang bukan dari
  tokonya disebut kalimatnya (`payment_term_note`). Tanda "tanpa PPN" di kartu toko diubah pemegang `order.tax_override` beserta alasannya. Pesanan Khusus menyimpan termin dan PPN sejak dibuat
  (`services/special_order_bayar.py`), diperiksa lagi sebelum harganya dikunci. Pemeriksa: `scripts/guardrails/verify_syarat_toko.py`. Uji: `tests_mem/test_PP10_syarat_toko.py`.
- **INV-JENIS-CONTOH-01 — tugas potong contoh selalu menyebut jenis, banyak potong, dan ukurannya** (catatan lapangan pemilik no. 11, 29 Des 2026). Satu daftar jenis (`sample_sale_service.SAMPLE_KINDS`)
  dan satu perakit kalimatnya (`rincian_potong`, untuk daftar lewat `tandai_potong`), dipakai Cutting, Meja Cutting, HP, C5, picking list, Surat Pengambilan, dan label. Selama belum dipotong dibaca dari
  pesanannya; begitu dipotong dibekukan di `wms_tasks.sample_potong`. Baris pesanannya dikenali `wms_tasks.sample_line`, jadi satu barang dengan dua jenis tidak tertukar. Uji:
  `tests_mem/test_SAMPLE_jenis_potong.py`, `frontend/src/features/__tests__/jenisSamplePotong.test.js`.
- **INV-CEK-ROLL-01 — roll yang naik truk dihitung dari nomor yang diketik, QR labelnya, atau tagnya, dengan aturan yang sama di HP, komputer, dan alat RFID** (COBA-1, 29 Des 2026; menggantikan
  K-B3b-02 untuk cek per roll, kode tag yang ditempel sekaligus tetap bukan bukti). Satu pintu: `loading_check_service.cek_roll` (alat: `rfid_print_service.scan_session`); caranya tersimpan per roll dan di
  hasilnya (`cara`). Roll yang bukan isinya ditolak dengan sebab dan tidak dicatat. Ceknya bisa sampai Berangkat, juga sesudah surat jalan terbit di gudang bergerbang (`pastikan_naik`); hasil sesudah
  terbit hanya menahan truknya, tidak mengubah yang dibaca gerbang. Yang menahan Berangkat (cek berjalan, roll tanpa tag) tertulis lebih dulu (`untuk_pengiriman`, `siap_dimuat`), kalimatnya sama dengan
  penolakannya. Uji: `tests_mem/test_COBA1_cek_muat.py`, `frontend/src/features/__tests__/coba1CekMuat.test.js`.
- **INV-RETUR-BATAS-01 — batas hari retur pelanggan dihitung sejak toko menerima barang, menurut kirimannya sendiri** (C43, LN-083, 29 Des 2026). Satu perhitungan,
  `services/return_policy_service.py` (`tanggal_kiriman`, `customer_reference`): tanggal terima di surat jalan yang ditandatangani toko (`pod.received_at`; ditanyakan di semua layar bukti terima, dari hari berangkat sampai hari ini, `logistics_service.waktu_terima`), lalu saat ditandai diterima di pengirimannya
  atau di pesanannya; belum ditandai = tanggal berangkat, lalu tanggal surat jalannya. Harinya dibekukan di surat jalannya saat terbit (`shipments.retur_hari`): yang tercetak itulah yang
  ditagih walau kebijakannya diganti; surat lama tanpa catatan memakai kebijakan sekarang. Dibaca form ajukan retur, rincian retur, persetujuan lewat batas, dan ketentuan yang tercetak di surat jalan (`ketentuan_surat_jalan`:
  harinya dari kebijakan yang berlaku, dulu tertulis 7). Retur yang sudah diajukan memakai penilaian saat diajukan. Uji: `tests_mem/test_OKT1_batas_retur.py`.
- **INV-EKSPOR-UANG-01 — kolom uang di Pusat Export = angka di layarnya** (PG-463, PG-1244, PG-1245, 29 Des 2026). "Ditagih" = piutang tercatat layar piutang
  (`ar_aging_service.SUMBER_TERCATAT`, satu daftar jurnal untuk layar dan `tahap_tercatat`); retur = nota kredit retur yang terbit, tanpa PPN; pesanan yang dihitung dan nilainya =
  `definisi_penjualan`. Jumlah barang di Rapor Sales per satuan, tidak pernah dijumlahkan antar satuan. Kolom uangnya mengikuti izin yang sama dengan
  layarnya: Kontrabon per jenis hutang (`nominal.daftar_tertutup`), angka piutang menurut `IZIN_PIUTANG`; uji `tests_mem/test_OKT1_unduhan_izin.py`. Uji (MongoDB asli, hanya membaca): `tests/test_okt1_ekspor_uang_mongo.py`.
- **INV-STOK-KEADAAN-01 — satu roll satu keadaan: jumlah di setiap kartu Stok = roll di daftarnya** (STOK-1, W10, W12, 29 Des 2026). `services/keadaan_roll.py` membagi panjang tiap roll ke satu dari tujuh
  kartu (Tersedia, Dipesan, Keep, Disisihkan, Di jalan, Dibawa ke Transit, Akan datang) atau ke "belum bisa dipakai" beserta sebabnya; empat kartu pertama ditambah sisanya = yang ada di rak. Disisihkan = untuk
  satu toko dan belum ada pesanannya; Keep = sudah ada pesanan yang belum jalan. Kartu, saringan daftar roll, kolom Untuk, dan Lokasi Rak membaca pembagian yang sama. Roll yang seluruh panjangnya
  dipesan untuk dipotong tetap satu roll di gudang. Roll yang belum bisa dipakai (draf perbaikan, BS, barang retur, ditahan) tidak ikut Tersedia di layar mana pun. Satu layar Stok untuk komputer dan
  HP; layar dan alamat lamanya ditutup (`alamat_ditutup.py`). Yang disembunyikan di barisnya juga tidak dijawab saringannya (`keadaan_roll.pilihan_saringan`), dan jawaban yang seluruhnya tentang gudang,
  rak, atau dokumen gudang hanya bagi pemegang `field_visibility.rak` (`field_visibility.wajib_lihat`). Bagian lama sebuah layar yang sudah menjadi layar sendiri diteruskan satu pintu navigasi
  (`viewAliases.TAB_PINDAH`) dan tidak pernah diingat sebagai tab terakhir. Uji: `tests_mem/test_STOK1_satu_dunia.py`, `tests_mem/test_STOK2_tinjauan.py`, `tests/test_stok1_mongo.py` (server menyala),
  `frontend/src/features/stok/__tests__/stokSatuLayar.test.js`, `frontend/src/hooks/__tests__/menuOperasiGudang.test.js`.
- **INV-STOK-JANJI-01 — Siap dijanjikan dihitung satu rumus dan sama di layar, HP, dan unduhan** (STOK-1, W11, 29 Des 2026). Tersedia + di jalan yang belum dipesan + yang akan datang dalam
  `stock.atp_horizon_days` hari − pesanan yang menunggu, dihitung per barang per PT hanya di `stock_figures.BahanStok.siap` (`atp_policy.compute_atp`); pesanan yang menunggu dikurangkan sekali. Disaring satu gudang:
  yang belum bergudang ditulis terpisah, tidak dibagi. Tidak ada angka siap dijanjikan yang disimpan di saldo (`roll_service.JANJI_TERSIMPAN`). Barang antar-PT yang kedua PT-nya sama-sama tampil dihitung sekali.
  Unduhan per gudang memuat juga barang yang di gudang itu baru di jalan atau akan datang (`papan_stok.segmen_tanpa_saldo`), jadi jumlahnya sama dengan layar. Barang BS tidak pernah "menipis" atau disarankan
  dibeli (`titik_pesan.dibeli_ulang`).
  Uji: `tests_mem/test_STOK1_satu_dunia.py`; pembanding server menyala: `verify_pintu_angka_sama.py --jalankan "Stok tersedia"`.
