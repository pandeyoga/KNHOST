import json,re,os,collections
K=os.environ['KERJA']+'/L3/'
kot=json.load(open(K+'kotak4.json'))
# (arti, pola isian server/kunci, pola label, pola berkas) — cocok bila (isian ATAU label) dan berkas; urut dari yang khusus
R=[
('nomor_sj_pemasok',r'^(supplier_dn_no|surat_jalan_no|sj_no|supplier_sj\w*|delivery_note\w*|no_sj\w*|sj_number)$',r'surat jalan pemasok|no\.? ?sj|nomor surat jalan',r'wms|mobile|purchas|grn|inventory'),
('tanggal_sj_pemasok',r'^(sj_date|dn_date|supplier_dn_date|tanggal_sj)$',r'tanggal surat jalan',''),
('nomor_faktur_pemasok',r'^(supplier_invoice_no|invoice_no|nomor_tagihan|supplier_invoice|faktur_no|bill_no)$',r'(no\.?|nomor) (faktur|invoice|tagihan)',''),
('nomor_seri_faktur_pajak',r'^(nsfp|faktur_pajak_no|seller_nsfp|tax_invoice_no|nomor_seri)$',r'nsfp|seri faktur pajak',''),
('tanggal_faktur_pajak',r'^(faktur_date|tax_invoice_date)$',r'tanggal faktur',''),
('ppn',r'^(ppn\w*|vat_\w+|tax_mode|ppn|needs_tax_invoice|non_ppn|always_tax_invoice)$',r'\bppn\b|minta faktur pajak|^pajak$',''),
('pph',r'^(pph\w*|dpp|bukti_potong\w*)$',r'\bpph\b|bukti potong',''),
('data_pajak_pelanggan',r'^(npwp|nik|tax_name|tax_address|tax_pkp|id_type|nitku|kode_transaksi)$',r'\bnpwp\b|\bnik\b|faktur pajak|identitas pajak|pkp|kode transaksi',''),
('resi',r'^(tracking_no|resi|awb)$',r'\bresi\b',''),
('ekspedisi',r'^(courier_name|carrier|kurir|expedition_id|ekspedisi_id|courier\w*|service_level|layanan)$',r'ekspedisi(?! atau)|kurir|^layanan',''),
('ongkir',r'^(shipping_cost|ongkir|freight\w*|biaya_kirim|shipping_fee)$',r'ongkir|ongkos kirim|biaya kirim',''),
('kendaraan',r'^(vehicle\w*|plat\w*|no_polisi|kendaraan\w*|plate\w*|truck\w*)$',r'nomor polisi|^plat|kendaraan',''),
('sopir',r'^(driver\w*|sopir\w*)$',r'sopir',''),
('kilometer_kendaraan',r'^(km_\w+|odo\w*|liter\w*|bensin|tol|parkir)$',r'\bkm\b|bensin|\btol\b|parkir|kilometer',''),
('nama_penerima',r'^(receiver\w*|recipient_name|penerima|received_by)$',r'penerima$|nama penerima|telepon penerima|diterima oleh',''),
('alamat_kirim',r'^(destination|address_id|shipping_address\w*|alamat\w*)$',r'alamat (tujuan|kirim)|lokasi kirim',r'logist|orders|pos|sales|samples|mobile|retur'),
('cara_kirim',r'^(fulfillment_method|cara|cara_kirim|return_method|delivery_method|mode|shipment_policy|metode_kembali)$',r'cara (kirim|kembali|ambil|barang)|jenis pengiriman|dikirim atau',r'logist|orders|pos|sales|retur'),
('tanggal_kirim',r'^(delivery_date|pickup_date|eta|ship_date|tanggal_kirim|pickup_at|departure\w*|jadwal\w*|trip_date)$',r'tanggal (kirim|ambil|berangkat|jemput|jalan)|perkiraan (tiba|sampai)|dikirim tanggal',''),
('tanggal_dibutuhkan',r'^(needed_by_date|needed_by|required_date|expected_delivery_date|need_date|expected_date|due_from_vendor|agreed_delivery\w*)$',r'dibutuhkan|perkiraan (datang|tanggal)|harus (sampai|tiba)|perkiraan selesai|perkiraan terima',''),
('tanggal_datang_terima',r'^(received_date|arrival\w*|received_at|receipt_date|tanggal_terima)$',r'tanggal (datang|terima|tiba)|jam datang',''),
('gudang_penerima',r'^(ship_to_\w+|to_warehouse_id|receiving_warehouse_id|dest\w*_warehouse_id|output_warehouse_id)$',r'gudang (penerima|tujuan)|lokasi (kirim|tujuan)|diterima di',''),
('gudang',r'^(\w*warehouse_id|gudang\w*|from_warehouse_id|whId|wh|site_id|location_site_ids|location_warehouse_ids|cut_warehouse_id|lokasi_ambil)$',r'\bgudang\b|tempat ambil|lokasi kerja',''),
('rak',r'^(\w*bin_id|\w*bin_code|rak|bin|suggested_bin\w*)$',r'\brak\b|\bbin\b',''),
('pt',r'^(\w*entity_id|entity_ids|\w*entities|allowed_entity_ids|pt)$',r'^pt\b|\bpt\b.*(\*|pembeli|penjual|tujuan|pembayar|penerima)|^pilih pt|badan usaha',''),
('termin_bayar',r'^(payment_term\w*|term_days|payment_terms\w*|terms?|termin\w*|tempo|allowed_term\w*|default_term\w*|due_days|jatuh_tempo_hari|credit_days)$',r'termin|\btempo\b(?!.*tanggal)|lama tempo',''),
('uang_muka',r'^(dp_\w+|dp|down_payment\w*|deposit\w*|use_deposit|prepay\w*|uang_muka)$',r'\bdp\b|uang muka|titipan',''),
('jatuh_tempo',r'^(due_date|new_due_date|agreed_return_date)$',r'jatuh tempo',r'finance|purchas|orders|crm|petty|sales|interco|documents'),
('cara_bayar',r'^(method|payment_method\w*|allowed_methods|default_method|metode_bayar|receive_method)$',r'cara (bayar|terima|setor)|metode bayar',''),
('rekening_pemasok',r'^(account_no|account_holder|swift_code|branch|bank_name|currency)$',r'nomor rekening|pemilik rekening|swift|nama bank|^cabang$',''),
('rekening_kas',r'^(\w*bank_account_id|\w*account_id|receiving_account_id|refund_account\w*|pay_account_code|payment_account\w*|accountId|refundAccount\w*|akun\w*\.id|akun|rekening\w*|from_account\w*|to_account\w*)$',r'rekening|akun (kas|pembayaran)|dibayar dari|disetor ke',''),
('jenis_kas',r'^(cash_type|cashType)$',r'jenis kas|sumber (kas|uang)',''),
('nomor_referensi_bayar',r'^(reference\w*|ref_no|ntpn|giro_no\w*|cheque_no|transfer_ref\w*)$',r'referensi|nomor (bukti|transaksi|giro|cek)|rujukan',''),
('bukti',r'^(proof\w*|bukti\w*|attachment\w*|evidence\w*|receipt_url|photo\w*|foto\w*|file\w*|files|image\w*|media\w*|lampiran\w*)$',r'bukti|foto|lampir|unggah|gambar|berkas|nota\b',''),
('tanggal_uang',r'^(paid_date|payment_date|received_date|txn_date|paid_at|paidAt|settle_date|tanggal_bayar|trx_date|transfer_date|disburse\w*_date|remit_date)$',r'tanggal (bayar|setor|dana|transfer|pelunasan|uang|terima uang|pembayaran|pencairan|cair)',''),
('tanggal_buku',r'^(date|journal_date|bill_date|invoice_date|posting_date|revDate|tanggal|effective_date|note_date|loan_date|masa|acquisition_date|purchase_date)$',r'^tanggal( tagihan| jurnal| transaksi| faktur)?( \*)?$|tanggal perolehan|masa pajak',r'finance|purchas|petty|logist|orders|hr|interco|costing|documents'),
('akun_buku',r'^(\w*account_code|account_code|akun_\w+|coa\w*)$',r'^akun',''),
('kategori_biaya',r'^(category|expense_category|kategori|kategori_biaya|cost_category)$',r'kategori (biaya|kas|beban|\*)|^kategori',r'finance|petty|purchas|logist|marketing'),
('nominal_uang',r'^(amount\w*|nominal\w*|total_amount|principal|alloc\w*|jumlah_uang|jumlah_fisik|limit\w*|repay\w*|potongan|cost|actual_amount|actual_cost|est\w*_cost|net|value|settled_amount|debit|credit|opening_balance|base_salary)$',r'nominal|jumlah (uang|angsuran|bayar)|nilai (nota|jasa|faktur|tagihan)|biaya|\(rp\)|debit|kredit|gaji',''),
('harga_beli',r'^(unit_price|purchase_price|last_price|agreed_price|price|unit_cost|est_price|tariff\w*|default_tariff|rate|harga\w*|aux_fees|aux_cost|cost_per\w*|unit_tariff)$',r'harga|tarif|ongkos|hpp',r'purchas|wms|makloon|admin/po|inventory|mobile/gudang|costing|catalog/Harga|production'),
('harga_jual',r'^(price|unit_price|requested_price|harga\w*|sample_price|final_price|price_\w+|sell_price|special_price\w*|item_id|margin\w*)$',r'harga|margin',''),
('diskon',r'^(discount\w*|order_discount\w*|diskon\w*)$',r'diskon',''),
('satuan',r'^(unit|uom|base_unit|\w*_unit|\w*_uom|factor|satuan\w*|length_unit)$',r'satuan|faktor',''),
('kode_barang_pemasok',r'^(supplier_sku|supplier_item_name|supplier_color_code|supplier_color\w*|supplier_uom|label_pattern\w*)$',r'(kode|nama|warna).*pemasok',''),
('lama_kirim',r'^(lead_time\w*|perkiraan_hari)$',r'lama (kirim|kerja)',''),
('minimum_pesan',r'^(moq|min_order\w*)$',r'minim(al|um) pesan|pesan paling sedikit',''),
('grade',r'^(\w*grade\w*)$',r'grade',''),
('lot',r'^(lot\w*|dye_lot\w*|supplier_lot|batch\w*|\w*_lot|expected_lot)$',r'\blot\b|batch|celup baru',''),
('ukuran_roll',r'^(length\w*|actual_length|panjang\w*|width\w*|lebar\w*|gramasi\w*|gsm|weight\w*|actual_weight\w*|berat\w*|ukur\w*|yards|widthInch)$',r'panjang|lebar|berat|gramasi|\bgsm\b|\(kg\)',''),
('jumlah_barang',r'^(qty\w*|quantity|\w*_qty|rolls|jumlah\w*|take_qty|declared\w*|outQty|byQty|actualQty|components|rolls_count|qty_rolls)$',r'jumlah|\bqty\b|banyaknya|roll baris',''),
('pelanggan',r'^(customer\w*|toko|cust|pelanggan)$',r'^pelanggan|toko',''),
('pemasok',r'^(supplier_id|supplier_ids|vendor_id|supplier_name|vendor_name|makloon_id|partner_id|provider_name|vendor\w*|supplierId)$',r'pemasok|vendor|supplier|mitra|penyedia jasa',''),
('sales_pic',r'^(sales\w*|assigned_sales_id|sales_team|split_pct)$',r'\bsales\b',''),
('penanggung_jawab',r'^(assigned_\w+|assignee\w*|pic_user_id|petugas\w*|inspector\w*|designer_id|pic_id|cutter\w*)$',r'petugas|penanggung|desainer|serahkan ke|dikerjakan oleh',''),
('karyawan',r'^(employee_id|holder\w*|pemegang\w*)$',r'karyawan|pemegang',''),
('kontak_orang',r'^(phone\w*|email\w*|pic_name|pic_phone|contact\w*|kontak\w*|no_hp|wa_\w*|telepon)$',r'telepon|nomor hp|whatsapp|email|nama (kontak|pic)|orang yang',''),
('alamat_master',r'^(address|city\w*|province\w*|district\w*|postal_code|country\w*|kota|lat|lon|lng|pickLoc|loc|radius_m)$',r'alamat|\bkota\b|provinsi|kode pos|negara|lintang|bujur',''),
('barang',r'^(product_id|product_ids|products?|template_id|output_product_id|input_product_id|sku|barang\w*|artikel\w*|base_fabric_template_id|recommended_product_ids|material_id|pickProduct|pickArticle|pick)$',r'^(barang|produk|artikel|sku|induk|pilih (barang|produk|sku))|kain dasar',''),
('warna',r'^(color\w*|colour\w*|warna\w*|hex|pantone\w*|shade\w*|system)$',r'warna|pantone|shade',''),
('desain_motif',r'^(design_id|design\w*|category_code|design_category_code|colors|repeats|motif\w*|repeat\w*)$',r'desain|motif|pattern|repeat|jumlah warna',''),
('dokumen_acuan',r'^(order_id|so_id|linked_so_id|po_id|po_ids|bill_id|ref_id|po_ref|untuk_pesanan|soId|contract_id|campaign_id|order_number|cash_advance_id|bills|allocations|source_doc\w*|related\w*|dok|docs|ref_doc\w*|spk\w*|shipment_ids)$',r'pesanan|dokumen (terkait|sumber)|\bpo\b|tagihan yang|kontrak|kampanye',''),
('kapan_menghubungi_lagi',r'^(next_action_date|next_\w+|promise_date|follow_up\w*|janji\w*|tindak_lanjut\w*)$',r'janji|tindak lanjut|hubungi lagi',''),
('tenggat_tugas',r'^(due_date|deadline|tenggat)$',r'tenggat',''),
('masa_berlaku',r'^(valid_\w+|effective_\w+|start_date|end_date|expires\w*|mulai|berakhir|selesai|date_from|date_to|berlaku\w*|effFrom|until|separation_date|join_date)$',r'berlaku|mulai|berakhir|sampai',''),
('periode',r'^(period\w*|bulan|month|year|tahun|selPeriod|pay_period|basis_period)$',r'periode|^bulan|tahun',''),
('kabar_wa_jadwal',r'^(time|jam\w*|weekday|day_of_month|hari_\w+|frequency|frekuensi|interval|recipients?|to|sender_label|template_name|phone_number_id|access_token|provider)$',r'\bjam\b|setiap|dikirim ke|kirim pada',r'admin|settings|export|tanya|todo|documents|hr'),
('hasil_periksa',r'^(result|verdict|outcome|decision|condition|score|disposition|action|defect\w*|remark|reject_disposition|qc_\w+|points?|severity|remedy|keputusan)$',r'^hasil|keputusan|kondisi|keadaan|cacat|skor|nilai akhir',''),
('alasan_lewat_aturan',r'^(override_reason|rule_exception_reason|chain_override_reason|zero_cost_reason|route_reason|alasan_kembar|escalationReason|mismatch_note|over_reason|exception_reason|alasan_lebih|devReason|excess_reason)$',r'alasan (melebihi|melewati|pengecualian|membeli|memilih|menyimpan|melanjutkan|lebih|biaya nol|rekening)|kenapa',''),
('alasan_batal_tolak',r'^(cancel_reason|reject_reason|void_reason|alasan_batal|rejectReason|revReason|cancellation\w*)$',r'alasan.*(batal|tolak|menolak|penolakan|pembalikan|tutup|menghapus|kembali|void)',''),
('alasan_batal_tolak',r'^(reason|reason_code|alasan\w*|note|reason_note)$',r'^alasan( \(wajib\)| \*|, wajib)?$|alasan',r'cancel|batal|reject|tolak|void|reverse'),
('alasan_perubahan',r'^(reason\w*|alasan\w*|change_reason|adjust\w*_reason)$',r'alasan|mengapa',''),
('catatan',r'^(\w*note\w*|catatan\w*|remarks?|keterangan|description|memo|deskripsi|brief|comment|uraian|label|cta|caption|text)$',r'catatan|keterangan|deskripsi|uraian|cerita|penjelasan|pesan',''),
('kode_nama_master',r'^(name|code|nama\w*|kode\w*|title|judul|key|asset_name|item_code|sku_hint|legal_name|short_name)$',r'^(nama|kode|judul)',''),
('pindai',r'^(scan\w*|epc\w*|tag\w*|teks|code_text|barcode)$',r'pindai|tag',''),
('jenis_status',r'^(status|kind|type|jenis\w*|mode|stage\w*|scope\w*|source|tujuan\w*|purpose|direction|basis\w*|segment|class\w*|function|group|priority|role|classification|process_type|goods_type|party_type|doc_type|subtype)$',r'^(jenis|status|tahap|tujuan|asal|sumber|segmen)',''),
('pilih_roll',r'^(roll_id\w*|roll_ids|picked|selected|dipilih|lines|items|on|selPos|chosen)$',r'roll',''),
]
PSN=re.compile(r'^features/(settings|admin/(scheduler|WhatsApp|DocTemplate|Penyimpanan|products/)|pdf|rfid/(U300|Printer|Handheld)|export|tanya)|components/(SavedViews|LabelPrinter)')
RR=[(a,re.compile(f) if f else None,re.compile(l,re.I) if l else None,re.compile(b) if b else None) for a,f,l,b in R]
def tentukan(k):
    lab=k['label'] or k['aria'] or k['ph'] or ''
    if re.match(r'\s*(alasan|kenapa|mengapa|catatan alasan|sebab|label alasan)',lab,re.I) and not re.search('dokumen sumber',lab):
        if re.search(r'batal|tolak|menolak|pembalikan|tutup sisa|membuang|penolakan',lab,re.I): return 'alasan_batal_tolak','label'
        if re.search(r'melebihi|pengecualian|membeli|memilih|menyimpan|melanjutkan|rekening|nol|manual|tanpa|tidak memakai|menyimpang|roll lain|tetap|melewati|berbeda dari kontrak|override',lab,re.I): return 'alasan_lewat_aturan','label'
        return 'alasan_perubahan','label'
    if re.match(r'\s*(catatan|keterangan|deskripsi|uraian)\b',lab,re.I): return 'catatan','label'
    fs=[x['isian'].split('.')[-1] for x in k['kirim'][:2]]+k['kunci'][:3]
    for a,f,l,b in RR:
        if b and not b.search(k['berkas']): continue
        if l and lab and l.search(lab): return a,'label'
        if f and any(f.match(x) for x in fs[:1]): return a,'isian'
    for a,f,l,b in RR:
        if b and not b.search(k['berkas']): continue
        if f and any(f.match(x) for x in fs): return a,'isian2'
    if k.get('jenisisi')=='berkas' or re.search('Foto|Upload|Photo',k['jenis']): return 'bukti','jenis'
    if k.get('jenisisi')=='pilih_baris': return 'pilih_roll','jenis'
    if k.get('jenisisi')=='pindai': return 'pindai','jenis'
    J={'ProductSelect':'barang','ProductPicker':'barang','PelangganSelect':'pelanggan','TokoPicker':'pelanggan','CashAccountField':'rekening_kas','MoneyInput':'nominal_uang','LocationFields':'alamat_master','AlasanLebih':'alasan_lewat_aturan','RollPicker':'pilih_roll','ArmadaIsian':'kendaraan','BinSelect':'rak','SiteSelect':'gudang','MakloonSelect':'pemasok','SupplierBankFields':'rekening_pemasok','ColorField':'warna','InspectionRequestToggle':'minta_periksa','QcRequestPicker':'minta_periksa'}
    if k['jenis'] in J: return J[k['jenis']],'jenis'
    m=k['berkas'].split('/'); return 'khusus_'+(m[1] if m[0]=='features' else m[0]),''
if __name__=='__main__':
    c=collections.Counter();lain=[]
    for k in kot:
        if k['gol']=='tampilan': k['arti']='-';continue
        k['arti'],k['cara']=tentukan(k)
        if k['arti'].startswith('khusus_'): lain.append(k)
        c[k['arti']]+=1
    json.dump(kot,open(K+'kotak5.json','w'),ensure_ascii=False)
    print(sum(c.values()),c.most_common())
    psn=[x for x in lain if PSN.search(x['berkas'])];print(len(lain),len(psn))
    print(' ; '.join(f"{x['berkas'].split('/')[-1][:-4]}:{x['baris']}:{(x['label'] or x['aria'] or x['ph'])[:20]}|{(x['kunci'] or ['?'])[0]}" for x in lain if not PSN.search(x['berkas'])))
