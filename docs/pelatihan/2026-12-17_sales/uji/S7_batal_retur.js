// S7 · KALAU BERUBAH PIKIRAN: BATAL (perlu persetujuan) · TUTUP SISA · RETUR PENJUALAN sampai selesai.
//
//   node docs/pelatihan/2026-12-17_sales/uji/S7_batal_retur.js
//
// Pengaturan dipakai apa adanya (bawaan): `sales.cancel_approval_when` = dibayar_atau_disiapkan,
// `returns.customer_window_days` = 21. Toko "Latihan B · Toko Tekstil Mawar" (NET 30) milik sales2@.
// Persiapan (pelatih): dua SO dibuat sales2@ di POS; Admin Sales/Gudang/Manajer menyiapkannya lewat API resmi:
//   · SO-B (1 roll): diperiksa & dilepas, roll SUDAH DIAMBIL gudang (disiapkan) → batal wajib persetujuan.
//   · SO-A (2 roll): diperiksa & dilepas, dua roll diambil, muatan 1 (1 roll) dikirim → Dikirim sebagian; sisa roll
//     sudah disiapkan → tutup sisa wajib persetujuan. Roll yang terkirim dipakai untuk retur.
// Langkah layar: sales2@ ajukan batal · manager@ setujui · sales2@ ajukan tutup sisa · manager@ setujui · sales2@ buat
// retur · salesadmin@ terima per roll · manager@ setujui retur · (gudang & QC lewat API) · finance@ selesaikan retur.
const fs = require("fs");
const path = require("path");
const { Run, assert, rp, num, mongo } = require(path.join(__dirname, "lib.js"));
const L = require(path.join(__dirname, "lib_b.js"));
const { siapkan } = require(path.join(__dirname, "siapkan_b.js"));

const teksJe = (je) => `${je.number} ${je.lines.map((l) => `${l.account_code} ${Number(l.debit) ? "D" : "K"} ${rp(Number(l.debit) || Number(l.credit))}`).join(" · ")}`;

/** Buka rincian penuh SO (popup) sebagai pengguna yang sedang masuk. */
async function rincianSo(r, so) {
  await L.bukaSo(r, so);
  await r.tid("so-detail-popup").waitFor({ timeout: 20000 });
  await r.idle(800);
}

(async () => {
  L.bersihkanHasil("S7");
  const r = await new Run("S7", "Batal & tutup sisa yang perlu persetujuan · retur penjualan sampai selesai").start();
  const ctx = {};
  // Saat menyusun uji: KN_LANJUT_DARI=n (dengan KN_S7_SOA/SOB) → lewati langkah 1…n-1.
  const DARI = Number(process.env.KN_LANJUT_DARI || 0);
  const step = async (...a) => {
    if (DARI && a[0] >= 1 && a[0] < DARI) {
      if (!ctx.ret) ctx.ret = mongo(`return db.sales_returns.find({order_id:"${ctx.soA.id}"},{_id:0}).sort({created_at:-1}).limit(1).toArray()[0]`);
      return;
    }
    if (!(await r.step(...a))) throw new Error(`langkah ${a[0]} gagal — alur dihentikan`);
  };
  try {
    await step(0, "Pelatih", "Persiapan: sales2@ membuat SO-A (2 roll) & SO-B (1 roll) di POS; Admin Sales melepas; Gudang mengambil roll; Manajer memberi pengecualian muat; muatan 1 SO-A dikirim (API resmi)",
      "SO-B Terkonfirmasi & roll sudah diambil; SO-A Dikirim sebagian (1 Surat Jalan), roll sisa sudah diambil", async () => {
        Object.assign(ctx, await siapkan());
        // Saat menyusun uji: KN_S7_SOA / KN_S7_SOB = id SO yang sudah dibuat (persiapan dilanjutkan, tidak diulang).
        if (process.env.KN_S7_SOA) ctx.soA = L.soDoc(process.env.KN_S7_SOA);
        if (process.env.KN_S7_SOB) ctx.soB = L.soDoc(process.env.KN_S7_SOB);
        if (!ctx.soA || !ctx.soB) {
          await L.masuk(r, "sales2");
          if (!ctx.soA) ctx.soA = await L.buatSoPos(r, ctx.mawar, ctx.produk, 2);
          if (!ctx.soB) ctx.soB = await L.buatSoPos(r, ctx.mawar, ctx.produk, 1);
        }
        for (const so of [ctx.soA, ctx.soB]) {
          if (L.soDoc(so.id).status === "reserved") await L.apiLepas(so.id);
          const t0 = L.tugasGudang(so.id);
          const t = t0 && Number(t0.picked_qty || 0) >= Number(t0.quantity) - 0.01 ? t0 : await L.apiAmbil(so.id);
          assert(t.status === "packing" || Number(t.shipped_qty) > 0, `${so.number} tugas ${t.status}`);
        }
        ctx.rollsA = ctx.soA.allocations.flatMap((a) => a.rolls || []);
        if (L.soDoc(ctx.soA.id).status !== "partially_shipped") {
          await L.apiOverrideMuat(ctx.soA.id);
          await L.apiKirim(ctx.soA.id, ctx.rollsA[0].length);
        }
        ctx.sj1 = mongo(`return db.shipments.findOne({order_id:"${ctx.soA.id}"},{_id:0,id:1,shipment_no:1})`);
        ctx.soA = L.soDoc(ctx.soA.id); ctx.soB = L.soDoc(ctx.soB.id);
        assert(ctx.soA.status === "partially_shipped", `SO-A ${ctx.soA.status}`);
        assert(["confirmed", "picked"].includes(ctx.soB.status), `SO-B ${ctx.soB.status}`);
        return `SO-A ${ctx.soA.number} ${ctx.soA.status} (SJ ${ctx.sj1.shipment_no}, roll ${ctx.rollsA.map((x) => x.roll_no).join(", ")}) · SO-B ${ctx.soB.number} ${ctx.soB.status} (roll diambil)`;
      });

    // ── BATAL yang perlu persetujuan ──────────────────────────────────────────────────────────────────────────────
    await step(1, "Sales", "Penjualan › Pesanan → SO-B → [Lihat detail & aksi] → [Batal] → isi alasan → [Ajukan pembatalan]",
      "Jendela 'Batalkan KSC/SO-…?': kotak kuning 'Perlu persetujuan karena barang sudah disiapkan gudang. Permintaan dikirim ke penyetuju; stok tetap dipesan sampai diputus.'; tombol berlabel 'Ajukan pembatalan'", async () => {
        if (r.who !== "sales2@kainnusantara.id") await L.masuk(r, "sales2");
        await rincianSo(r, ctx.soB);
        await r.tid(`cancel-order-button-${ctx.soB.id}`).click();
        await r.tid("cancel-order-dialog").waitFor();
        const note = await L.tungguTeksId(r, "cancel-order-approval-note", /Perlu persetujuan/, 15000);
        await r.tid("cancel-order-reason").fill("Pelanggan membatalkan: modelnya diganti, kain belum dibutuhkan");
        const label = await L.isiLayar(r.tid("cancel-order-confirm"));
        assert(/Ajukan pembatalan/.test(label), `tombol: ${label}`);
        await L.potret(r, "sales-ajukan-batal", [r.tid("cancel-order-approval-note"), r.tid("cancel-order-confirm")]);
        await r.tid("cancel-order-confirm").click();
        await r.page.waitForFunction(() => !document.querySelector('[data-testid="cancel-order-dialog"]'), null, { timeout: 15000 });
        await r.idle(800);
        const so = L.soDoc(ctx.soB.id);
        assert((so.cancel_request || {}).status === "pending" && ["confirmed", "picked"].includes(so.status), `SO-B ${so.status} cancel_request=${JSON.stringify(so.cancel_request || {}).slice(0, 120)}`);
        return `${note} · tombol '${label}' · SO-B tetap ${so.status}, permintaan batal menunggu`;
      });

    await step(2, "Manajer", "Manajer: Penjualan › Pesanan → SO-B → [Lihat detail & aksi] → bilah 'menunggu persetujuan' → isi catatan → [Setujui]",
      "SO-B Dibatalkan; reservasi & tugas gudang dilepas (roll kembali ke stok)", async () => {
        await L.masuk(r, "manager");
        await rincianSo(r, ctx.soB);
        const bar = r.tid("cancel-request-bar");
        await bar.waitFor({ timeout: 20000 });
        const barTxt = await L.isiLayar(bar);
        if (await r.tid("cancel-request-note").isVisible().catch(() => false)) await r.tid("cancel-request-note").fill("Disetujui: pelanggan batal, roll dikembalikan ke rak");
        await L.potret(r, "mgr-setujui-batal", [bar, r.tid("cancel-request-approve")]);
        await r.tid("cancel-request-approve").click();
        let so = null;
        for (let i = 0; i < 30; i += 1) { so = L.soDoc(ctx.soB.id); if (so.status === "cancelled") break; await L.sleep(500); }
        assert(so.status === "cancelled", `SO-B ${so.status}`);
        await r.idle(800);
        const roll = mongo(`return db.inventory_rolls.findOne({id:"${ctx.soB.allocations[0].rolls[0].roll_id}"},{_id:0,status:1,reserved_ref:1})`);
        await L.potret(r, "mgr-batal-disetujui", [r.tid("order-flash"), r.page.locator("text=Dibatalkan").first()]);
        return `${barTxt.slice(0, 200)} → SO-B ${so.status} · roll ${roll.status}${roll.reserved_ref ? " (masih dicadangkan)" : ""}`;
      });

    // ── TUTUP SISA yang perlu persetujuan ─────────────────────────────────────────────────────────────────────────
    await step(3, "Sales", "Sales: Penjualan › Pesanan → SO-A (Dikirim sebagian) → [Lihat detail & aksi] → [Tutup sisa] → baca tabel & nilai → isi alasan → [Ajukan tutup sisa]",
      "Jendela 'Tutup sisa KSC/SO-…?': tabel baris (dipesan · terkirim · ditutup), 'Nilai pesanan Rp … → Rp …', kotak 'Perlu persetujuan …'", async () => {
        await L.masuk(r, "sales2");
        await rincianSo(r, ctx.soA);
        await r.tid(`close-remaining-button-${ctx.soA.id}`).click();
        await r.tid("close-remaining-dialog").waitFor();
        await r.tid("close-remaining-lines").waitFor({ timeout: 15000 });
        const total = await L.isiLayar(r.tid("close-remaining-total"));
        const note = await L.tungguTeksId(r, "close-remaining-approval-note", /persetujuan/i, 10000);
        await r.tid("close-remaining-reason").fill("Pelanggan cukup satu roll, sisa tidak jadi diambil");
        const label = await L.isiLayar(r.tid("close-remaining-confirm"));
        assert(/Ajukan tutup sisa/.test(label), `tombol: ${label}`);
        await L.potret(r, "sales-ajukan-tutup-sisa", [r.tid("close-remaining-total"), r.tid("close-remaining-approval-note"), r.tid("close-remaining-confirm")]);
        await r.tid("close-remaining-confirm").click();
        await r.page.waitForFunction(() => !document.querySelector('[data-testid="close-remaining-dialog"]'), null, { timeout: 15000 });
        const so = L.soDoc(ctx.soA.id);
        assert((so.cancel_request || {}).status === "pending", `SO-A permintaan ${JSON.stringify(so.cancel_request || {}).slice(0, 120)}`);
        return `${total} · ${note} · tombol '${label}'`;
      });

    await step(4, "Manajer", "Manajer: SO-A → [Lihat detail & aksi] → bilah menunggu → [Setujui]",
      "SO-A berstatus Dikirim; ringkasan 'Sisa pesanan ditutup oleh …' dengan nilai lama → baru; roll sisa dilepas. Buku: tidak ada jurnal baru", async () => {
        const jeSebelum = mongo(`return db.journal_entries.countDocuments({source_id:"${ctx.soA.id}"})`);
        await L.masuk(r, "manager");
        await rincianSo(r, ctx.soA);
        await r.tid("cancel-request-bar").waitFor({ timeout: 20000 });
        if (await r.tid("cancel-request-note").isVisible().catch(() => false)) await r.tid("cancel-request-note").fill("Disetujui: sisa roll dikembalikan ke stok");
        await r.tid("cancel-request-approve").click();
        let so = null;
        for (let i = 0; i < 30; i += 1) { so = L.soDoc(ctx.soA.id); if (so.status === "shipped") break; await L.sleep(500); }
        assert(so.status === "shipped", `SO-A ${so.status}`);
        await r.idle(800);
        await r.tid("closed-short-summary").waitFor({ timeout: 15000 });
        const ring = await L.isiLayar(r.tid("closed-short-summary"));
        assert(mongo(`return db.journal_entries.countDocuments({source_id:"${ctx.soA.id}"})`) === jeSebelum, "tutup sisa membuat jurnal");
        await L.potret(r, "mgr-tutup-sisa-disetujui", [r.tid("closed-short-summary")]);
        ctx.soA = so;
        return `${ring} · status ${so.status} · grand ${rp(so.grand_total)}`;
      });

    // ── RETUR PENJUALAN ───────────────────────────────────────────────────────────────────────────────────────────
    await step(5, "Sales", "Sales: menu Retur › tab Retur Pelanggan → [Buat Retur] → cari & pilih SO-A → centang roll yang terkirim → isi kondisi & alasan → biarkan 'Langsung kirim untuk persetujuan' tercentang → [Buat Retur]",
      "Banner kelayakan (batas retur 21 hari sejak Surat Jalan); retur KSC/RT-… dibuat berstatus 'Menunggu Persetujuan'", async () => {
        await L.masuk(r, "sales2");
        await L.bukaMenu(r, "returns-hub", "", "penjualan");
        await r.tid("sales-returns-view").waitFor({ timeout: 20000 });
        await r.tid("create-return-btn").click();
        await r.tid("create-return-form").waitFor();
        await r.tid("return-order-search").fill(ctx.soA.number);
        await r.idle(1200);
        await L.pilihTeks(r, "return-order-select", new RegExp(ctx.soA.number.replace(/[/]/g, "\\/")));
        const roll = ctx.rollsA[0];
        const rt = `return-item-${ctx.produk.id}-roll-${roll.roll_id}`;
        await r.tid(`${rt}-check`).waitFor({ timeout: 20000 });
        await r.tid(`${rt}-check`).check();
        await r.idle(400);
        if (await r.tid(`${rt}-reason`).isVisible().catch(() => false)) await r.tid(`${rt}-reason`).fill("Warna beda dengan sampel yang dijanjikan");
        await r.tid("return-eligibility-banner").waitFor({ timeout: 15000 });
        const elig = await L.isiLayar(r.tid("return-eligibility-banner"));
        assert(await r.tid("submit-now-check").isChecked(), "Langsung kirim tidak tercentang");
        await L.potret(r, "sales-buat-retur", [r.tid("return-eligibility-banner"), r.tid(rt), r.tid("save-return-btn")]);
        await r.tid("save-return-btn").click();
        let ret = null;
        for (let i = 0; i < 30; i += 1) {
          ret = mongo(`return db.sales_returns.find({order_id:"${ctx.soA.id}"},{_id:0}).sort({created_at:-1}).limit(1).toArray()[0]`);
          if (ret) break; await L.sleep(500);
        }
        assert(ret && ret.status === "pending_approval", `retur ${ret && ret.status}`);
        ctx.ret = ret;
        await r.idle(1000);
        return `${elig.slice(0, 200)} · ${ret.number} ${ret.status}`;
      });

    await step(6, "Admin Sales", "Admin Sales: Retur › Retur Pelanggan → buka retur → bagian roll: [Terima] pada roll → [Simpan keputusan]",
      "Roll berlabel diterima; retur tetap Menunggu Persetujuan (ACC tetap di Manajer)", async () => {
        await L.masuk(r, "salesadmin");
        await L.bukaMenu(r, "returns-hub", "", "penjualan");
        await r.tid("sales-returns-view").waitFor({ timeout: 20000 });
        await r.tid("return-search").locator("input").first().fill(ctx.ret.number).catch(async () => r.tid("return-search").fill(ctx.ret.number));
        await r.idle(1000);
        await r.tid(`view-return-${ctx.ret.id}`).click();
        await r.tid("return-detail-view").waitFor({ timeout: 20000 });
        const rid = ctx.rollsA[0].roll_id;
        await r.tid(`roll-accept-${rid}`).waitFor({ timeout: 20000 });
        await r.tid(`roll-accept-${rid}`).click();
        await L.potret(r, "admin-terima-roll", [r.tid(`roll-accept-${rid}`), r.tid("roll-decisions-save")]);
        await r.tid("roll-decisions-save").click();
        await r.idle(1200);
        const ret = mongo(`return db.sales_returns.findOne({id:"${ctx.ret.id}"},{_id:0,status:1,roll_decision_log:1})`);
        const approve = await r.tid("approve-return-btn").count();
        assert(approve === 0, "Admin Sales melihat tombol Setujui (Manager)");
        return `retur ${ret.status} · keputusan roll ${JSON.stringify(ret.roll_decision_log || []).slice(0, 200)} · tombol Setujui untuk Admin Sales: tidak ada`;
      });

    await step(7, "Manajer", "Manajer: Retur › Retur Pelanggan → buka retur → [Setujui (Manager)]",
      "Retur Disetujui; SPK QC retur lahir otomatis", async () => {
        await L.masuk(r, "manager");
        await L.bukaMenu(r, "returns-hub", "", "penjualan");
        await r.tid("sales-returns-view").waitFor({ timeout: 20000 });
        await r.tid("return-search").locator("input").first().fill(ctx.ret.number).catch(async () => r.tid("return-search").fill(ctx.ret.number));
        await r.idle(1000);
        await r.tid(`view-return-${ctx.ret.id}`).click();
        await r.tid("return-detail-view").waitFor({ timeout: 20000 });
        await r.tid("approve-return-btn").click();
        if (await r.tid("confirm-modal").isVisible({ timeout: 2000 }).catch(() => false)) await r.tid("confirm-modal-confirm").click();
        let ret = null;
        for (let i = 0; i < 30; i += 1) { ret = mongo(`return db.sales_returns.findOne({id:"${ctx.ret.id}"},{_id:0,status:1,inspection_number:1})`); if (ret.status === "approved") break; await L.sleep(500); }
        assert(ret.status === "approved", `retur ${ret.status}`);
        await r.idle(1000);
        await L.potret(r, "mgr-retur-disetujui", [r.tid("return-number")]);
        return `retur ${ret.status} · SPK ${ret.inspection_number || "-"}`;
      });

    await step(8, "Gudang · QC", "(API resmi) Gudang memindai terima roll retur di gudang Jakarta; Manajer menugaskan SPK QC retur ke QC; QC memeriksa roll (grade A, kondisi baik) lalu menutup SPK",
      "Retur 'Diinspeksi' — hasil QC per roll tercatat, siap diselesaikan", async () => {
        const rid = ctx.rollsA[0].roll_id;
        const wh = await L.api("warehouse");
        const loc = mongo(`return ((db.sales_returns.findOne({id:"${ctx.ret.id}"},{_id:0,roll_locations:1})||{}).roll_locations||{})["${rid}"]||null`);
        if (!loc || !loc.stage) await wh.post(`/sales-returns/${ctx.ret.id}/journey/scan`, { stage: "received", codes: [ctx.rollsA[0].roll_no], warehouse_id: "wh_jakarta", note: "Latihan B: roll retur diterima" }, L.KSC);
        const spk = mongo(`return db.inspections.find({kind:"return_customer",ref_doc_id:"${ctx.ret.id}"},{_id:0,id:1,number:1,status:1,assigned_to:1,lines:1}).sort({created_at:-1}).limit(1).toArray()[0]`);
        assert(spk, "SPK QC retur tidak ada");
        const qcUser = mongo(`return db.users.findOne({email:"qc@kainnusantara.id"},{_id:0,id:1,name:1})`);
        const mgr = await L.api("manager");
        const qc = await L.api("qc");
        if (!spk.assigned_to) await mgr.post(`/inspections/${spk.id}/assign`, { assigned_to: qcUser.id, bagian: "QC" }, L.KSC);
        if (["draft", "assigned"].includes(spk.status) || !spk.status) await qc.post(`/inspections/${spk.id}/start`, {}, L.KSC).catch((e) => r.note(`SPK start: ${e.message}`));
        for (const ln of spk.lines || []) {
          if (ln.grade_after) continue;
          await qc.post(`/inspections/${spk.id}/lines/${ln.id}/inspect`, { part: "qc", grade: "A", condition: "ok",
            actual_qty: ln.quantity, decision: "terima", remark: "Latihan B: kain utuh, layak dijual lagi" }, L.KSC);
        }
        await qc.post(`/inspections/${spk.id}/finish`, { decision: "terima", remark: "Latihan B: roll retur diterima QC" }, L.KSC);
        const ret = mongo(`return db.sales_returns.findOne({id:"${ctx.ret.id}"},{_id:0,status:1})`);
        assert(ret.status === "inspected", `retur ${ret.status}`);
        return `terima gudang · SPK ${spk.number} oleh ${qcUser.name} (QC) → retur ${ret.status}`;
      });

    await step(9, "Finance", "Finance: Retur › Retur Pelanggan → buka retur → [Selesaikan (Pilih Outcome)] → pilih hasil (potong tagihan / store credit) → konfirmasi",
      "Retur Selesai; Nota Kredit terbit. Buku: pendapatan & PPN dibalik (piutang/saldo pelanggan turun), persediaan kembali", async () => {
        await L.masuk(r, "finance");
        await L.bukaMenu(r, "returns-hub", "", "penjualan");
        await r.tid("sales-returns-view").waitFor({ timeout: 20000 });
        await r.tid("return-search").locator("input").first().fill(ctx.ret.number).catch(async () => r.tid("return-search").fill(ctx.ret.number));
        await r.idle(1000);
        await r.tid(`view-return-${ctx.ret.id}`).click();
        await r.tid("return-detail-view").waitFor({ timeout: 20000 });
        await r.tid("open-settle-btn").click();
        const rollNo = ctx.rollsA[0].roll_no;
        const sel = r.tid(`roll-settle-outcome-${rollNo}`);
        await sel.waitFor({ timeout: 20000 });
        await sel.click();
        await L.sleep(400);
        const opsi = (await r.page.getByRole("option").allInnerTexts()).map((t) => t.trim());
        const pilih = opsi.find((t) => /saldo|store|potong|kredit/i.test(t)) || opsi.find((t) => !/Belum diputus|Tolak/i.test(t));
        assert(pilih, `opsi hasil retur: ${opsi.join(" | ")}`);
        await r.page.getByRole("option", { name: pilih, exact: true }).first().click();
        await L.sleep(400);
        await r.tid("roll-settle-decision-note").fill("Keputusan Manajer: roll diterima utuh, nilai mengurangi tagihan pesanan asal");
        await r.page.waitForFunction(() => { const b = document.querySelector('[data-testid="roll-settle-confirm"]'); return b && !b.disabled; }, null, { timeout: 20000 });
        await r.idle(600);
        await L.potret(r, "fin-selesaikan-retur", [r.tid(`roll-settle-row-${rollNo}`), r.tid("roll-settle-confirm")]);
        await r.tid("roll-settle-confirm").click();
        if (await r.tid("confirm-modal").isVisible({ timeout: 2500 }).catch(() => false)) await r.tid("confirm-modal-confirm").click();
        let ret = null;
        for (let i = 0; i < 40; i += 1) {
          ret = mongo(`return db.sales_returns.findOne({id:"${ctx.ret.id}"},{_id:0,status:1,credit_note_number:1,credit_note_id:1,credit_note_amount:1})`);
          if (/settled/.test(ret.status)) break; await L.sleep(500);
        }
        assert(/settled/.test(ret.status), `retur ${ret.status}`);
        await r.idle(1200);
        const je = mongo(`const cn=db.credit_notes.findOne({id:"${ret.credit_note_id || "-"}"},{_id:0,journal_entry_id:1})||{};
          return db.journal_entries.find({status:{$ne:"void"},$or:[{id:cn.journal_entry_id||"-"},{source_id:{$in:["${ctx.ret.id}","${ret.credit_note_id || "-"}"]}}]},{_id:0,number:1,lines:1}).toArray()`);
        ctx.jeRetur = je.map(teksJe);
        await L.potret(r, "fin-retur-selesai", [r.tid("return-outcome-chip"), r.tid("return-credit-note-chip")]);
        return `opsi [${opsi.join(" | ")}] → '${pilih}' · retur ${ret.status} · nota kredit ${ret.credit_note_number || "-"} ${rp(ret.credit_note_amount || 0)} · jurnal ${ctx.jeRetur.join(" | ") || "-"}`;
      });
  } catch (e) {
    r.note("berhenti: " + (e && e.message ? e.message : e));
  }
  r.note(`SO-A ${ctx.soA ? ctx.soA.number : "-"} · SO-B ${ctx.soB ? ctx.soB.number : "-"} · retur ${ctx.ret ? ctx.ret.number : "-"}`);
  fs.writeFileSync(path.join(r.dir, "konteks.json"), JSON.stringify({ soA: ctx.soA && { id: ctx.soA.id, number: ctx.soA.number },
    soB: ctx.soB && { id: ctx.soB.id, number: ctx.soB.number }, retur: ctx.ret && { id: ctx.ret.id, number: ctx.ret.number } }, null, 2));
  await r.finish();
})();
