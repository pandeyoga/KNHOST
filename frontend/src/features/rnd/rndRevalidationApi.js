/**
 * rndRevalidationApi — panggilan uji ulang SKU existing (L03 LN-034) yang HANYA dipakai pemegang izinnya:
 * antrean keputusan PIC (`GET /rnd/revalidation/pic-queue` = `rnd.assess`, `PicQueuePanel`) dan pilihan mitra form uji
 * ulang (`GET /rnd/revalidation/partners` = `rnd.create`, `ExistingSkuSection`).
 *
 * G3-A — dipisah dari `rndApi.js`: modul itu diimpor puluhan layar/panel (rincian sample di Meja Saya, Meja MD, Master
 * Produk, …) yang tidak pernah memanggil kedua endpoint ini, tetapi sapuan peran membaca semua GET di penutupan impor
 * layar — pemegang `rnd.view` saja tercatat "panel mati" (temuan G2-C2 butir 2). Pemanggil sebenarnya mengimpor dari sini.
 */
import axios, { API } from "../../services/apiClient";

export const picQueue = () => axios.get(`${API}/rnd/revalidation/pic-queue`).then((r) => r.data);
export const revalPartners = (params) => axios.get(`${API}/rnd/revalidation/partners`, { params }).then((r) => r.data);
