package id.kubusteknologi.kn.u300;
import android.app.*;
import android.content.*;
import android.os.*;
import android.text.InputFilter;
import android.text.InputType;
import android.graphics.Color;
import android.graphics.Typeface;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.widget.*;
import java.io.*;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import id.kubusteknologi.kn.u300.core.BenchPlan;
import id.kubusteknologi.kn.u300.core.BenchPorts;
import id.kubusteknologi.kn.u300.core.BenchPower;
import id.kubusteknologi.kn.u300.core.BenchRegion;
import id.kubusteknologi.kn.u300.core.BenchStats;
import id.kubusteknologi.kn.u300.core.Digits;
import id.kubusteknologi.kn.u300.core.MaintenanceSession;

public final class MainActivity extends Activity {
    private static volatile boolean exporting,benchRunning,pinChecking;
    /** Sesi pemeliharaan setelah PIN benar (RB-04): di memori proses saja. */
    private static final MaintenanceSession SESSION=new MaintenanceSession();
    private static volatile int minutesCache=-1;
    private LinearLayout page;private TextView status;private Provision provision;
    private final Handler handler=new Handler(Looper.getMainLooper());
    private final Runnable refresh=new Runnable(){public void run(){if(status!=null)status.setText(AgentService.screen);handler.postDelayed(this,1000);}};
    private void title(String value){TextView t=new TextView(this);t.setText(value);t.setTextSize(21);t.setTextColor(Color.rgb(22,48,73));t.setPadding(0,18,0,12);page.addView(t);}
    private void text(String value){addText(page,value);}
    private TextView addText(LinearLayout parent,String value){TextView t=new TextView(this);t.setText(value);t.setTextSize(14);t.setPadding(0,8,0,8);parent.addView(t);return t;}
    private void button(String label,Runnable action){Button b=new Button(this);b.setText(label);page.addView(b);b.setOnClickListener(v->action.run());}
    private EditText field(LinearLayout parent,String hint,String value,boolean password){EditText e=new EditText(this);e.setHint(hint);e.setText(value);e.setSingleLine(true);if(password)e.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);e.setImeOptions(EditorInfo.IME_FLAG_NO_EXTRACT_UI);parent.addView(e);return e;}
    private Spinner spinner(String[] values){Spinner s=new Spinner(this);s.setAdapter(new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,values));page.addView(s);return s;}
    private LinearLayout vertical(){LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);l.setPadding(24,8,24,8);return l;}
    private ScrollView scroll(View v){ScrollView s=new ScrollView(this);s.addView(v);return s;}
    private TextView errorText(LinearLayout parent){TextView t=addText(parent,"");t.setTextColor(Color.rgb(176,0,32));return t;}
    /** Pesan galat di dialog panjang: tampilkan lalu gulir ke pesan (isian bisa di bawah papan angka). */
    private static void showError(TextView error,CharSequence text){
        error.setText(text);
        error.post(()->{View form=(View)error.getParent();if(form!=null&&form.getParent() instanceof ScrollView)((ScrollView)form.getParent()).smoothScrollTo(0,error.getTop());});
    }
    private CheckBox checkbox(LinearLayout parent,int text){CheckBox c=new CheckBox(this);c.setText(text);parent.addView(c);return c;}
    private CheckBox checkbox(LinearLayout parent,CharSequence text){CheckBox c=new CheckBox(this);c.setText(text);parent.addView(c);return c;}
    /** Isian angka: bisa diketik (keyboard fisik/layar) atau diisi papan angka; maks panjang disimpan di tag untuk papan angka. */
    private EditText numberField(LinearLayout parent,String hint,String value,int maxLen){
        addText(parent,hint);EditText e=new EditText(this);e.setHint(hint);e.setText(value);e.setSingleLine(true);
        e.setInputType(InputType.TYPE_CLASS_NUMBER);e.setImeOptions(EditorInfo.IME_FLAG_NO_EXTRACT_UI);e.setFilters(new InputFilter[]{new InputFilter.LengthFilter(maxLen)});e.setTag(maxLen);parent.addView(e);return e;
    }
    private EditText pinField(LinearLayout parent,String hint){
        EditText e=new EditText(this);e.setHint(hint);e.setSingleLine(true);
        e.setInputType(InputType.TYPE_CLASS_NUMBER|InputType.TYPE_NUMBER_VARIATION_PASSWORD);e.setImeOptions(EditorInfo.IME_FLAG_NO_EXTRACT_UI);e.setFilters(new InputFilter[]{new InputFilter.LengthFilter(12)});e.setTag(12);parent.addView(e);return e;
    }
    /**
     * RB-04: papan angka 3×4 di layar (U300 = monitor HDMI + mouse, mungkin tanpa keyboard). Mengisi isian yang
     * terakhir diklik (isian pertama bila belum ada yang diklik). Tombol tidak mengambil fokus.
     */
    private void pad(LinearLayout parent,EditText... fields){
        if(fields.length==0)return;
        final EditText[] target={fields[0]};
        TextView label=addText(parent,"");
        Runnable show=()->label.setText(getString(R.string.pad_target,String.valueOf(target[0].getHint())));
        for(EditText f:fields)f.setOnFocusChangeListener((v,has)->{if(has){target[0]=(EditText)v;show.run();}});
        show.run();
        for(int row=0;row<4;row++){
            LinearLayout line=new LinearLayout(this);line.setOrientation(LinearLayout.HORIZONTAL);
            for(int col=0;col<3;col++){
                String key=Digits.KEYS[row*3+col];
                Button b=new Button(this);b.setText(key);b.setTextSize(20);b.setFocusable(false);
                b.setOnClickListener(v->{EditText t=target[0];int max=t.getTag() instanceof Integer?(Integer)t.getTag():12;String next=Digits.press(t.getText().toString(),key,max);t.setText(next);t.setSelection(next.length());});
                line.addView(b,new LinearLayout.LayoutParams(0,ViewGroup.LayoutParams.WRAP_CONTENT,1f));
            }
            parent.addView(line);
        }
    }
    /** RB-03: judul dialog uji meja dengan mode besar — PERANGKAT (merah, bisa memancar) atau SIMULASI. */
    private View banner(boolean device,String heading){
        LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);
        TextView mode=new TextView(this);mode.setText(device?R.string.banner_device:R.string.banner_sim);mode.setTextSize(28);mode.setTypeface(Typeface.DEFAULT_BOLD);mode.setTextColor(Color.WHITE);
        mode.setBackgroundColor(device?Color.rgb(176,0,32):Color.rgb(84,110,122));mode.setPadding(24,12,24,12);l.addView(mode);
        TextView sub=new TextView(this);sub.setText(device?R.string.banner_device_sub:R.string.banner_sim_sub);sub.setTextSize(13);sub.setTextColor(Color.WHITE);sub.setBackgroundColor(device?Color.rgb(176,0,32):Color.rgb(84,110,122));sub.setPadding(24,0,24,10);l.addView(sub);
        TextView h=new TextView(this);h.setText(heading);h.setTextSize(17);h.setTypeface(Typeface.DEFAULT_BOLD);h.setTextColor(Color.rgb(22,48,73));h.setPadding(24,12,24,4);l.addView(h);
        return l;
    }
    @Override public void onCreate(Bundle b){super.onCreate(b);provision=new Provision(this);dashboard();
        if(Build.VERSION.SDK_INT>=33&&checkSelfPermission("android.permission.POST_NOTIFICATIONS")!=android.content.pm.PackageManager.PERMISSION_GRANTED)requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"},1);
    }
    private void dashboard(){
        ScrollView scroll=new ScrollView(this);page=new LinearLayout(this);page.setOrientation(LinearLayout.VERTICAL);page.setPadding(24,16,24,24);scroll.addView(page);setContentView(scroll);
        title("ERP Kain Nussantara • U300");text("PT Kubus Teknologi Indonesia\nMiddleware reader "+BuildConfig.VERSION_NAME+" • LAB: validasi perangkat & lokasi belum dilakukan.");
        status=new TextView(this);status.setTextSize(16);status.setPadding(16,16,16,16);status.setBackgroundColor(Color.rgb(235,242,249));page.addView(status);
        button("Mulai layanan",()->authorize(()->{if(exporting||benchRunning){message("Tunggu ekspor/uji meja selesai sebelum memulai layanan.");return;}if(AgentService.stopping()){message("Layanan masih berhenti — tunggu modul UHF dilepas (lebih dari 30 dtk: force-stop aplikasi atau reboot U300).");return;}if(AgentService.active==null)startForegroundService(new Intent(this,AgentService.class));}));
        button("Jeda capture • sinkronisasi tetap berjalan",()->authorize(()->{if(AgentService.active!=null)AgentService.active.pauseCapture();}));
        button("Lanjutkan capture",()->authorize(()->{if(AgentService.active!=null)AgentService.active.resumeCapture();}));
        button("Tutup lintasan secara manual",()->authorize(()->{if(AgentService.active!=null)AgentService.active.finish();}));
        button("Hentikan layanan",()->authorize(()->stopService(new Intent(this,AgentService.class))));
        button("Konfigurasi & provisioning",()->authorize(this::settings));
        button("Pemulihan koneksi / kontrak",()->authorize(()->new AlertDialog.Builder(this).setTitle("Coba ulang setelah perbaikan")
            .setMessage("Periksa dan perbaiki penyebab di ERP terlebih dahulu. Tindakan ini mengambil ulang konfigurasi dan mengirim ulang request dengan ID asli. Tidak menghapus bukti, tidak mengubah keputusan ERP, dan tidak memberi izin keluar. Jika masalah belum diperbaiki, blok akan muncul kembali.")
            .setPositiveButton("Periksa & coba ulang",(d,w)->{if(AgentService.active!=null)AgentService.active.retryAfterRepair();else message("Mulai layanan terlebih dahulu.");}).setNegativeButton("Batal",null).show()));
        button("Ubah PIN pemeliharaan",()->authorize(this::changePin,true));
        button("Sesi pemeliharaan (durasi / kunci sekarang)",()->authorize(this::sessionSettings,true));
        button("Histori lintasan & diagnosis",()->authorize(this::history));
        button("Ekspor diagnosis JSON",()->authorize(()->createDocument("application/json","KN-U300-diagnostic.json",10,"Gunakan adb (dokumen 01 §D) untuk mengambil data.")));
        button("Ekspor seluruh antrean & histori",()->authorize(()->{if(AgentService.radioBusy()){message("Hentikan layanan (dan tunggu sampai selesai berhenti) sebelum membuat snapshot lengkap. Tidak ada data yang dihapus.");return;}createDocument("application/octet-stream","KN-U300-snapshot.jsonl",11,"Gunakan adb (dokumen 01 §D) untuk mengambil data.");}));
        button("Uji meja K-RFID-03 (mode diagnostik)",()->authorize(this::bench));
        if(provision.simulation()){
            title("Laboratorium simulasi");text("Tidak memakai radio/GPIO atau mengirim data ke ERP. Mulai layanan sebelum skenario. Photo-eye A = mulut masuk, B = mulut keluar.");
            EditText epc=field(page,"EPC dasar 24 karakter hex","E20034120123456789AB0000",false);
            Spinner gate=spinner(new String[]{"lewat","lewat_kecil","mundur","batal_masuk","kosong","beriringan","b_sebelum_a","sinar_macet","sinar_pulih","latar"});
            button("Jalankan skenario gate (photo-eye + tag)",()->{if(AgentService.active!=null)AgentService.active.simulationGate(gate.getSelectedItem().toString(),epc.getText().toString());});
            button("Simulasikan satu pembacaan tag",()->{if(AgentService.active!=null)AgentService.active.simulationTag(epc.getText().toString());});
            button("Simulasikan EPC tidak valid",()->{if(AgentService.active!=null)AgentService.active.simulationTag("INVALID-TAG");});
            CheckBox offline=new CheckBox(this);offline.setText(R.string.simulate_offline);page.addView(offline);offline.setOnCheckedChangeListener((v,on)->{if(AgentService.active!=null)AgentService.active.simulationOffline(on);});
            Spinner verdict=spinner(new String[]{"GREEN","REVIEW","RED","UNKNOWN"});
            button("Pakai keputusan simulasi",()->{if(AgentService.active!=null)AgentService.active.simulationVerdict(verdict.getSelectedItem().toString());});
            Spinner pending=spinner(new String[]{"0","2","5"});
            button("Sisa roll dokumen (trip parsial, document_session)",()->{if(AgentService.active!=null)AgentService.active.simulationPending(Integer.parseInt(pending.getSelectedItem().toString()));});
            button("Simulasikan supervisor melepas kunci gate",()->{if(AgentService.active!=null)AgentService.active.simulationAck();});
            Spinner scenario=spinner(new String[]{"normal","partial","retry","not-durable","overflow","http-413","http-429","http-500","admin-disabled","config-required","auth-invalid","evidence-pending","passage-frozen","event-id-conflict","http-400","http-403","http-409"});
            button("Skenario jaringan untuk request berikutnya",()->{if(AgentService.active!=null){AgentService.active.simulationScenario(scenario.getSelectedItem().toString());message("Skenario dipasang untuk satu request berikutnya.");}});
            button("Simulasikan versi konfigurasi baru",()->{if(AgentService.active!=null)AgentService.active.simulationConfig();});
        }
        text("Produksi: persetujuan supervisor dilakukan di ERP. Device key tidak dapat menyetujui atau mengubah stok.");
    }
    // ------------------------------------------------------------ PIN & sesi pemeliharaan (RB-04, RL-04)
    /**
     * Pengaturan lokal perangkat (mode, sesi & konfirmasi status port uji meja; durasi sesi pemeliharaan): tabel state
     * production-v1.db. Hanya dipanggil dari thread pekerja (review M-8).
     */
    private String localGet(String key,String def){try(Journal j=new Journal(getApplicationContext(),false)){return j.state(key,def);}}
    private void localSet(String key,String value){try(Journal j=new Journal(getApplicationContext(),false)){j.setState(key,value);}}
    private interface Work<T>{T run() throws Exception;}
    private interface Done<T>{void accept(T value);}
    /** SQLite di thread pekerja; hasil diteruskan ke thread UI bila aktivitas masih hidup. */
    private <T> void background(String name,Work<T> work,Done<T> done){
        new Thread(()->{T value=null;String fail=null;
            try{value=work.run();}catch(Throwable e){fail=e.getClass().getSimpleName()+": "+e.getMessage();}
            final T v=value;final String f=fail;
            runOnUiThread(()->{if(isDestroyed())return;if(f!=null)message("Pengaturan lokal gagal dibaca/disimpan: "+f);else done.accept(v);});
        },name).start();
    }
    /** Durasi sesi (menit) dibaca di thread pekerja PIN; sebelum terbaca (minutesCache &lt; 0) sesi pasti belum pernah dimulai. */
    private int loadSessionMinutes(){int m=MaintenanceSession.minutes(localGet("maintenance_session_min",String.valueOf(MaintenanceSession.DEFAULT_MINUTES)));minutesCache=m;return m;}
    private void authorize(Runnable action){authorize(action,false);}
    /** @param requirePin PIN wajib walau sesi pemeliharaan aktif (ubah PIN, ubah durasi sesi) — review M-1. */
    private void authorize(Runnable action,boolean requirePin){
        int cached=minutesCache;
        if(!requirePin&&cached>0&&SESSION.touch(SystemClock.elapsedRealtime(),cached)){action.run();return;}
        boolean first=!provision.hasPin();
        LinearLayout form=vertical();
        EditText pin=pinField(form,first?"PIN baru 6–12 angka":requirePin?"PIN pemeliharaan saat ini":"PIN pemeliharaan");
        pad(form,pin);
        TextView error=errorText(form);
        AlertDialog d=new AlertDialog.Builder(this).setTitle(first?"Buat PIN pemeliharaan pertama":"Otorisasi lokal").setView(scroll(form)).setPositiveButton(first?"Simpan":"Lanjut",null).setNegativeButton("Batal",null).show();
        d.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            if(pinChecking)return;
            pinChecking=true;v.setEnabled(false);error.setText(R.string.pin_checking);
            String value=pin.getText().toString();
            // PBKDF2 120k iterasi + baca durasi sesi di thread pekerja, bukan di thread UI.
            new Thread(()->{String fail=null;int minutes=MaintenanceSession.DEFAULT_MINUTES;
                try{if(first)provision.setPin(value);else{if(!provision.checkPin(value))fail="PIN salah atau terkunci sementara (1 menit) setelah 5 percobaan.";}
                    if(fail==null)minutes=loadSessionMinutes();}
                catch(Exception e){fail=first&&e.getMessage()!=null?e.getMessage():"Tidak dapat memeriksa PIN.";}
                finally{pinChecking=false;}
                final String f=fail;final int m=minutes;
                // Dialog dibatalkan selama pemeriksaan → tindakan TIDAK dijalankan dan sesi tidak dimulai.
                runOnUiThread(()->{if(isDestroyed()||!d.isShowing())return;if(f==null){SESSION.grant(SystemClock.elapsedRealtime(),m);d.dismiss();action.run();}else{v.setEnabled(true);showError(error,f);}});
            },"kn-pin").start();
        });
    }
    private void changePin(){
        LinearLayout form=vertical();EditText pin=pinField(form,"PIN baru 6–12 angka");pad(form,pin);TextView error=errorText(form);
        AlertDialog d=new AlertDialog.Builder(this).setTitle("Ubah PIN").setView(scroll(form)).setPositiveButton("Simpan",null).setNegativeButton("Batal",null).show();
        d.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            v.setEnabled(false);error.setText(R.string.pin_checking);String value=pin.getText().toString();
            new Thread(()->{String fail=null;try{provision.setPin(value);}catch(Exception e){fail=e.getMessage()==null?"PIN gagal disimpan.":e.getMessage();}
                final String f=fail;runOnUiThread(()->{if(isDestroyed())return;if(f==null){if(d.isShowing())d.dismiss();message("PIN diperbarui.");}else{v.setEnabled(true);showError(error,f);}});
            },"kn-pin").start();
        });
    }
    private void sessionSettings(){
        LinearLayout form=vertical();
        int current=minutesCache<0?MaintenanceSession.DEFAULT_MINUTES:minutesCache;
        long left=SESSION.remainingMs(SystemClock.elapsedRealtime());
        addText(form,getString(R.string.session_info,current,(int)((left+59_999)/60_000)));
        EditText minutes=numberField(form,getString(R.string.session_hint),String.valueOf(current),2);
        pad(form,minutes);TextView error=errorText(form);
        AlertDialog d=new AlertDialog.Builder(this).setTitle("Sesi pemeliharaan").setView(scroll(form)).setPositiveButton("Simpan",null)
            .setNeutralButton("Kunci sekarang",(x,w)->{SESSION.end();message("Sesi pemeliharaan diakhiri; tindakan berikutnya meminta PIN.");}).setNegativeButton("Batal",null).show();
        d.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            int m;try{m=MaintenanceSession.parseMinutes(minutes.getText().toString());}catch(IllegalArgumentException e){showError(error,e.getMessage());return;}
            d.dismiss();
            background("kn-session",()->{localSet("maintenance_session_min",String.valueOf(m));return m;},saved->{minutesCache=saved;if(saved==0)SESSION.end();
                message(saved==0?"PIN diminta setiap tindakan.":"Sesi pemeliharaan "+saved+" menit sejak tindakan terakhir.");});
        });
    }
    private void settings(){
        if(AgentService.radioBusy()){message("Hentikan layanan (dan tunggu sampai selesai berhenti) sebelum mengubah provisioning.");return;}
        LinearLayout form=new LinearLayout(this);form.setOrientation(LinearLayout.VERTICAL);form.setPadding(24,8,24,8);
        CheckBox sim=new CheckBox(this);sim.setText(R.string.simulation_mode);sim.setChecked(provision.simulation());form.addView(sim);
        CheckBox boot=new CheckBox(this);boot.setText(R.string.start_on_boot);boot.setChecked(provision.boot());form.addView(boot);
        EditText url=field(form,BuildConfig.DEBUG?"Origin ERP • HTTPS (build uji: http hanya ke 127.0.0.1/jaringan lokal)":"Origin ERP HTTPS",provision.url(),false),gate=field(form,"Logical gate ID",provision.gate(),false),key=field(form,"Device key baru • kosong = pertahankan","",true);
        new AlertDialog.Builder(this).setTitle("Provisioning").setView(form).setPositiveButton("Simpan",(d,w)->{
            try{String token=key.getText().toString();if(token.isEmpty())token=provision.token();provision.save(sim.isChecked(),boot.isChecked(),url.getText().toString(),gate.getText().toString(),token);
                try(Journal j=new Journal(this,sim.isChecked())){j.setState("auth_block","false");j.audit("Provisioning disimpan; device key tidak dicatat.");}dashboard();message("Tersimpan. Mulai layanan untuk mengambil konfigurasi ERP.");
            }catch(Exception e){message(e.getMessage());}
        }).setNegativeButton("Batal",null).show();
    }
    /** RL-03: pemilih berkas Android (SAF) bisa tidak ada di image U300 → jangan crash, beri jalan adb. */
    private void createDocument(String type,String name,int req,String fallback){
        Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType(type).addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_TITLE,name);
        try{startActivityForResult(i,req);}catch(ActivityNotFoundException|SecurityException e){message("Pemilih berkas Android tidak tersedia di perangkat ini. "+fallback);}
    }
    // ------------------------------------------------------------ uji meja K-RFID-03
    private static String newRunId(){return java.time.Instant.now().truncatedTo(java.time.temporal.ChronoUnit.SECONDS).toString();}
    /** Status menu uji meja, dibaca di thread pekerja (review M-8). */
    private static final class BenchState{boolean device;String run;final Set<Integer> done=new TreeSet<>();}
    /** RB-03: mode dipilih di menu uji meja (bawaan SIMULASI); RB-10: run id bertahan sampai sesi baru. */
    private BenchState loadBenchState(){
        BenchState st=new BenchState();
        st.device="perangkat".equals(localGet("bench_mode","simulasi"));
        String run=localGet("bench_run","");if(run.isEmpty()){run=newRunId();localSet("bench_run",run);}st.run=run;
        try(Journal j=new Journal(getApplicationContext(),!st.device)){for(org.json.JSONObject r:j.rows("SELECT DISTINCT item FROM bench WHERE run=? AND body LIKE ?",run,"%\"kind\":\"hasil_otomatis\"%"))st.done.add(r.optInt("item"));}
        return st;
    }
    private void bench(){
        if(AgentService.radioBusy()){message("Hentikan layanan agent dulu (atau tunggu sampai selesai berhenti): uji meja memakai modul UHF secara eksklusif.");return;}
        if(benchRunning){message("Uji meja sedang berjalan.");return;}
        background("kn-bench-menu",this::loadBenchState,this::benchMenu);
    }
    private void benchMenu(BenchState st){
        boolean device=st.device;String run=st.run;
        List<String> labels=new ArrayList<>();List<Runnable> actions=new ArrayList<>();
        labels.add(getString(device?R.string.bench_mode_device:R.string.bench_mode_sim));actions.add(()->benchMode(device));
        for(int i=0;i<BenchPlan.ORDER.length;i++){int item=BenchPlan.ORDER[i];labels.add(getString(R.string.bench_step,i+1,Bench.TITLES[item-1])+(st.done.contains(item)?getString(R.string.bench_done):""));actions.add(()->benchItem(item,run,device));}
        labels.add("Catat pengamatan operator untuk satu butir");actions.add(()->benchNote(run,device));
        labels.add("Lihat hasil terakhir");actions.add(()->benchLatest(device));
        labels.add("Ekspor seluruh hasil uji meja (JSON)");actions.add(()->benchExport(run,device));
        labels.add("Mulai sesi uji meja baru (run id baru)");actions.add(this::benchNewRun);
        labels.add(getString(R.string.bench_unconfirm));actions.add(this::benchUnconfirm);
        new AlertDialog.Builder(this).setCustomTitle(banner(device,getString(R.string.bench_menu_title,run))).setItems(labels.toArray(new String[0]),(d,w)->actions.get(w).run()).setNegativeButton("Tutup",null).show();
    }
    /** Ganti mode uji meja; konfirmasi pencocokan kabel dan bukti region (B1) selalu dibatalkan (review N-1). */
    private void benchMode(boolean device){
        if(device){background("kn-bench-mode",()->{localSet("bench_mode","simulasi");localSet("bench_connect_confirmed","");localSet(BenchRegion.STATE_KEY,"");return Boolean.TRUE;},x->bench());return;}
        new AlertDialog.Builder(this).setCustomTitle(banner(true,"Ganti uji meja ke mode PERANGKAT?")).setMessage(R.string.bench_mode_confirm)
            .setPositiveButton("Ya, PERANGKAT",(d,w)->background("kn-bench-mode",()->{localSet("bench_mode","perangkat");localSet("bench_connect_confirmed","");localSet(BenchRegion.STATE_KEY,"");return Boolean.TRUE;},x->bench())).setNegativeButton("Batal",null).show();
    }
    /** Setelah memindahkan antena antar-port (pemetaan butir 1): batalkan konfirmasi tanpa memulai sesi baru. */
    private void benchUnconfirm(){
        background("kn-bench-unconfirm",()->{localSet("bench_connect_confirmed","");return Boolean.TRUE;},x->message(getString(R.string.bench_unconfirmed)));
    }
    private void benchNewRun(){
        new AlertDialog.Builder(this).setMessage("Mulai sesi uji meja baru? Hasil lama tetap tersimpan; butir berikutnya memakai run id baru. Status port 'terdeteksi' harus dicocokkan ulang dengan kabel, dan region dibuktikan ulang (butir 5 dengan izin + tag), di sesi baru.")
            .setPositiveButton("Mulai sesi baru",(d,w)->{String run=newRunId();background("kn-bench-run",()->{localSet("bench_run",run);localSet("bench_connect_confirmed","");localSet(BenchRegion.STATE_KEY,"");return run;},r->message("Sesi uji meja baru: "+r));}).setNegativeButton("Batal",null).show();
    }
    /**
     * Butir dengan pilihan port: status port dibaca dulu (init SDK, tidak memancar) + apakah status "terdeteksi" sudah
     * dicocokkan dengan kabel nyata di sesi ini (review I-1: sebelum itu tidak ada port yang dicentang otomatis), dan
     * region yang terbukti 920–923 MHz di butir 5 untuk mode + sesi + boot ini (B1).
     */
    private void benchItem(int item,String run,boolean device){
        if(!BenchPlan.usesPorts(item)){benchItemDialog(item,run,device,null,false,-1);return;}
        if(AgentService.radioBusy()||benchRunning){message(getString(R.string.bench_busy));return;}
        benchRunning=true;
        ProgressDialogLite progress=new ProgressDialogLite(this,banner(device,Bench.TITLES[item-1]),getString(R.string.bench_probe));
        new Thread(()->{org.json.JSONObject probe;boolean confirmed=false;int proven=-1;
            // Konfirmasi kabel & bukti region berlaku hanya untuk mode + sesi + boot ini (review N-1/N-2; B1).
            try{String boot=Bench.bootId(getApplicationContext());confirmed=BenchPorts.confirmed(localGet("bench_connect_confirmed",""),device,run,boot);proven=BenchRegion.proven(localGet(BenchRegion.STATE_KEY,""),device,run,boot);}catch(Throwable ignored){/* belum dikonfirmasi / belum terbukti */}
            try(Journal j=new Journal(getApplicationContext(),!device)){probe=new Bench(getApplicationContext(),j,!device,run).probe();}
            catch(Throwable e){probe=Json.obj("error",e.getClass().getSimpleName()+": "+e.getMessage());}
            finally{benchRunning=false;}
            final org.json.JSONObject result=probe;final boolean ok=confirmed;final int region=proven;
            runOnUiThread(()->{progress.dismiss();if(!isDestroyed())benchItemDialog(item,run,device,result,ok,region);});
        },"kn-bench").start();
    }
    private void benchItemDialog(int item,String run,boolean device,org.json.JSONObject probe,boolean confirmed,int proven){
        LinearLayout form=vertical();
        addText(form,Bench.INSTRUCTIONS[item-1]);
        boolean usesPorts=BenchPlan.usesPorts(item);
        if(usesPorts&&item!=6){
            // B1: status bukti region untuk mode + sesi + boot ini (butir pemancar selain bukti pita butir 5 menolak tanpa bukti).
            TextView rs=addText(form,proven>=0?getString(R.string.bench_region_proven,proven):(item==5?getString(R.string.bench_region_unproven_item5,BenchRegion.PROOF_MS/1000):getString(R.string.bench_region_unproven)));
            rs.setTypeface(Typeface.DEFAULT_BOLD);if(proven<0&&item!=5)rs.setTextColor(Color.rgb(176,0,32));
        }
        Map<Integer,Boolean> connected=new TreeMap<>();Map<Integer,CheckBox> boxes=new TreeMap<>();
        CheckBox ignore=null,option=null,confirm=null;EditText power=null,region=null,tags=null;
        if(usesPorts){
            org.json.JSONObject pr=probe==null?new org.json.JSONObject():probe;
            connected.putAll(BenchPorts.flags(pr.optJSONObject("connected")));
            Map<Integer,Integer> now=BenchPorts.values(pr.optJSONObject("power"));
            List<Integer> candidates=BenchPorts.candidates(connected,now,8);
            Set<Integer> pre=BenchPorts.preselected(connected,candidates,confirmed);
            addText(form,getString(item==6?R.string.bench_ports_sweep:item==5?R.string.bench_ports_band:item==8?R.string.bench_ports_gpio:R.string.bench_ports_tx));
            addText(form,getString(R.string.bench_ports_sdk_note)).setTypeface(Typeface.DEFAULT_BOLD);
            String unread=pr.optString("error",pr.optString("connect_state_error",""));
            if(!unread.isEmpty())errorText(form).setText(getString(R.string.bench_ports_unread,unread));
            for(int p:candidates){
                Boolean con=connected.get(p);Integer dbm=now.get(p);
                CheckBox c=new CheckBox(this);
                c.setText(getString(R.string.bench_port_label,p,getString(con==null?R.string.bench_port_unknown:con?R.string.bench_port_connected:R.string.bench_port_missing),dbm==null||dbm<0?"?":String.valueOf(dbm)));
                c.setChecked(pre.contains(p));form.addView(c);boxes.put(p,c);
            }
            if(confirmed)addText(form,getString(R.string.bench_confirmed_session));else confirm=checkbox(form,R.string.bench_confirm_connect);
            if(item!=6){ignore=checkbox(form,R.string.bench_ignore_connect);power=numberField(form,getString(R.string.bench_power_hint),String.valueOf(BenchPower.DEFAULT_DBM),2);}
        }
        if(item==4)option=checkbox(form,R.string.bench_apply_profile);
        CheckBox override=null;EditText overrideReason=null;
        if(item==5){
            // C1: ambang bukti dari BenchRegion (satu tempat); M15: kode di luar kandidat hanya dengan sakelar sadar + alasan.
            option=checkbox(form,getString(R.string.bench_allow_region,BenchRegion.PROOF_MS/1000,BenchRegion.MIN_READS,BenchRegion.MIN_DISTINCT,String.valueOf(BenchRegion.MIN_SPAN_KHZ/1000.0).replace('.',',')));
            region=numberField(form,getString(R.string.bench_region_hint,BenchRegion.candidatesText()),String.valueOf(BenchPlan.DEFAULT_REGION),3);
            override=checkbox(form,R.string.bench_region_override);
            overrideReason=field(form,getString(R.string.bench_region_override_reason,BenchRegion.MIN_OVERRIDE_REASON),"",false);
        }
        if(item==7)tags=numberField(form,getString(R.string.bench_tags_hint),"",5);
        if(item==8)option=checkbox(form,R.string.bench_cycle_gpo);
        List<EditText> numbers=new ArrayList<>();for(EditText e:new EditText[]{power,region,tags})if(e!=null)numbers.add(e);
        if(!numbers.isEmpty())pad(form,numbers.toArray(new EditText[0]));
        TextView error=errorText(form);
        final CheckBox fIgnore=ignore,fOption=option,fConfirm=confirm,fOverride=override;final EditText fPower=power,fRegion=region,fTags=tags,fReason=overrideReason;
        AlertDialog d=new AlertDialog.Builder(this).setCustomTitle(banner(device,Bench.TITLES[item-1])).setView(scroll(form)).setPositiveButton("Jalankan",null).setNegativeButton("Batal",null).show();
        d.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            try{
                org.json.JSONObject options=new org.json.JSONObject();
                Set<Integer> selected=new TreeSet<>();for(Map.Entry<Integer,CheckBox> e:boxes.entrySet())if(e.getValue().isChecked())selected.add(e.getKey());
                boolean allowRegion=item==5&&fOption!=null&&fOption.isChecked();
                boolean transmits=BenchPlan.transmits(item,allowRegion,!selected.isEmpty());
                boolean ignoreConnect=fIgnore!=null&&fIgnore.isChecked();
                boolean confirmedNow=confirmed||(fConfirm!=null&&fConfirm.isChecked());
                if(usesPorts){
                    options.put("ports",BenchPorts.array(selected)).put("ignore_connect_state",ignoreConnect).put("connect_state_confirmed",confirmedNow).put("probe",probe==null?org.json.JSONObject.NULL:probe);
                    if(transmits||item==6){
                        Set<Integer> use=selected;if(item==5){use=new TreeSet<>();int first=BenchPorts.first(selected);if(first>0)use.add(first);}
                        String refusal=BenchPorts.refusal(use,connected,ignoreConnect,transmits,confirmedNow);
                        // B1: tanpa bukti region di mode + sesi + boot ini → butir pemancar (kecuali bukti pita butir 5) ditolak.
                        if(refusal==null&&BenchRegion.requiresProof(item,allowRegion,!selected.isEmpty()))refusal=BenchRegion.missingProof(proven);
                        if(refusal!=null)throw new IllegalArgumentException(item==8?refusal+" "+getString(R.string.bench_gpio_skip):refusal);
                    }
                    options.put(BenchRegion.OPTION,proven);
                }
                if(fPower!=null)options.put("bench_power_dbm",BenchPower.parse(fPower.getText().toString()));
                if(item==5){
                    int code=BenchPlan.parseRegion(fRegion.getText().toString());boolean ov=fOverride!=null&&fOverride.isChecked();String why=fReason==null?"":fReason.getText().toString().trim();
                    // M15: dicek di dialog DAN lagi di Bench sebelum apa pun disetel (baca saja tidak menyetel kode).
                    if(allowRegion){String bad=BenchRegion.codeRefusal(code,ov,why);if(bad!=null)throw new IllegalArgumentException(bad);}
                    options.put("allow_region",allowRegion).put("region_code",code).put(BenchRegion.OPTION_OVERRIDE,ov).put(BenchRegion.OPTION_OVERRIDE_REASON,why);
                }
                if(item==7)options.put("tags_present",BenchStats.parseTags(fTags.getText().toString()));
                if(item==4&&fOption.isChecked())options.put("apply_profile",true);
                if(item==8&&fOption.isChecked())options.put("cycle_gpo",true);
                if(AgentService.radioBusy()||benchRunning){showError(error,getString(R.string.bench_busy));return;}
                d.dismiss();runBench(item,run,device,options,usesPorts&&!confirmed&&confirmedNow);
            }catch(IllegalArgumentException|org.json.JSONException e){showError(error,e.getMessage());}
        });
    }
    private void runBench(int item,String run,boolean device,org.json.JSONObject options,boolean storeConfirmation){
        benchRunning=true;
        ProgressDialogLite progress=new ProgressDialogLite(this,banner(device,Bench.TITLES[item-1]),getString(R.string.bench_running));
        new Thread(()->{org.json.JSONObject row;String file=null;
            if(storeConfirmation)try{String token=BenchPorts.confirmationToken(device,run,Bench.bootId(getApplicationContext()));localSet("bench_connect_confirmed",token==null?"":token);}catch(Throwable ignored){/* ditanya lagi di dialog berikutnya */}
            try(Journal j=new Journal(getApplicationContext(),!device)){Bench b=new Bench(getApplicationContext(),j,!device,run);row=b.runItem(item,options,t->runOnUiThread(()->progress.set(t)));file=b.writeRunFile();}
            catch(Throwable e){row=Json.obj("item",item,"run",run,"mode",Bench.mode(!device),"status","gagal","error",e.getClass().getSimpleName()+": "+e.getMessage());}
            finally{benchRunning=false;}
            // B1: butir 5 dengan izin → simpan bukti region (terbukti & dibiarkan) atau hapus bukti lama (tidak terbukti/ditolak/gagal).
            if(item==5)try{String token=BenchRegion.afterItem5(options,row.optJSONObject("data"),device,run,Bench.bootId(getApplicationContext()));if(token!=null)localSet(BenchRegion.STATE_KEY,token);}catch(Throwable ignored){/* tanpa bukti tersimpan → butir pemancar ditolak (fail-closed) */}
            final org.json.JSONObject result=row;final String path=file;
            runOnUiThread(()->{progress.dismiss();if(!isDestroyed())showBenchRow(result,device,path);});
        },"kn-bench").start();
    }
    private void showBenchRow(org.json.JSONObject row,boolean device,String file){
        String status=row.optString("status","-");
        StringBuilder head=new StringBuilder();
        if("catatan_operator".equals(row.optString("kind")))head.append("Catatan operator: ").append(row.optString("verdict")).append('\n').append(row.optString("note"));
        else head.append("Status: ").append(status);
        org.json.JSONObject data=row.optJSONObject("data");
        if(data!=null&&data.has("region_message"))head.append('\n').append(data.optString("region_message"));   // B1: terbukti & dibiarkan / STOP
        if(row.has("error"))head.append('\n').append("ditolak".equals(status)?"DITOLAK — tidak memancar: ":"Galat: ").append(row.optString("error"));
        if(row.has("restore_ok"))head.append('\n').append(getString(row.optBoolean("restore_ok")?R.string.bench_restore_ok:R.string.bench_restore_bad));
        if(file!=null)head.append('\n').append(getString(R.string.bench_file,file));
        String body=head+"\n\n"+pretty(row.toString());
        TextView v=new TextView(this);v.setPadding(24,24,24,24);v.setTextIsSelectable(true);v.setText(body);
        boolean shownDevice=row.has("mode")?"PERANGKAT".equals(row.optString("mode")):device;
        new AlertDialog.Builder(this).setCustomTitle(banner(shownDevice,getString(R.string.bench_result_title,row.optInt("item")))).setView(scroll(v)).setPositiveButton("Tutup",null).show();
    }
    private static String pretty(String json){try{return new org.json.JSONObject(json).toString(2);}catch(org.json.JSONException e){return json;}}
    /** RB-10: hasil tetap bisa dilihat walau dialog hasil terlewat. */
    private void benchLatest(boolean device){
        background("kn-bench-latest",()->{try(Journal j=new Journal(getApplicationContext(),!device)){return j.rows("SELECT body FROM bench ORDER BY id DESC LIMIT 30");}},rows->benchLatestShow(device,rows));
    }
    private void benchLatestShow(boolean device,List<org.json.JSONObject> rows){
        if(rows.isEmpty()){message("Belum ada hasil uji meja di mode "+Bench.mode(!device)+".");return;}
        org.json.JSONObject[] bodies=new org.json.JSONObject[rows.size()];String[] labels=new String[rows.size()];
        for(int i=0;i<rows.size();i++){
            org.json.JSONObject b=Json.parse(rows.get(i).optString("body"));bodies[i]=b;
            boolean note="catatan_operator".equals(b.optString("kind"));
            labels[i]="Butir "+b.optInt("item")+" • "+(note?"catatan: "+b.optString("verdict"):b.optString("status"))+(b.has("restore_ok")&&!b.optBoolean("restore_ok")?" • PERIKSA PEMULIHAN":"")+"\n"+b.optString("finished_at",b.optString("at"))+" • sesi "+b.optString("run");
        }
        new AlertDialog.Builder(this).setCustomTitle(banner(device,"Hasil uji meja terakhir (30)")).setItems(labels,(d,w)->showBenchRow(bodies[w],device,null)).setNegativeButton("Tutup",null).show();
    }
    private void benchExport(String run,boolean device){
        if(exporting){message("Ekspor lain sedang berjalan.");return;}
        new Thread(()->{String path;
            try(Journal j=new Journal(getApplicationContext(),!device)){path=new Bench(getApplicationContext(),j,!device,run).writeAllFile();}catch(Throwable e){path=null;}
            final String where=path;
            runOnUiThread(()->{if(isDestroyed())return;
                String copy=where==null?getString(R.string.bench_file_failed):getString(R.string.bench_file,where);
                String folder=Bench.folder(this);
                createDocument("application/json",device?"KN-U300-uji-meja.json":"KN-U300-uji-meja-SIMULASI.json",12,copy+(folder==null?"":" — ambil dengan: adb pull "+folder));});
        },"kn-export").start();
    }
    private void benchNote(String run,boolean device){
        LinearLayout form=vertical();
        Spinner item=new Spinner(this);item.setAdapter(new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,Bench.TITLES));form.addView(item);
        Spinner verdict=new Spinner(this);verdict.setAdapter(new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"sesuai harapan","tidak sesuai","perlu diulang","catatan saja"}));form.addView(verdict);
        EditText note=field(form,"Pengamatan (lampu, terminal, angka, nama penguji)","",false);note.setSingleLine(false);note.setMinLines(3);
        new AlertDialog.Builder(this).setCustomTitle(banner(device,"Pengamatan operator • sesi "+run)).setView(form).setPositiveButton("Simpan",(d,w)->{
            int n=item.getSelectedItemPosition()+1;String v=verdict.getSelectedItem().toString(),text=note.getText().toString();
            new Thread(()->{String notice="Pengamatan tersimpan.";
                try(Journal j=new Journal(getApplicationContext(),!device)){Bench b=new Bench(getApplicationContext(),j,!device,run);b.note(n,v,text);b.writeRunFile();}
                catch(Throwable e){notice="Pengamatan GAGAL disimpan: "+e.getClass().getSimpleName()+": "+e.getMessage();}
                final String report=notice;runOnUiThread(()->{if(!isDestroyed())message(report);});},"kn-bench-note").start();
        }).setNegativeButton("Batal",null).show();
    }
    /** Dialog progres ringan (ProgressDialog sudah deprecated) dengan detik berjalan (RB-10/RL-05). */
    private static final class ProgressDialogLite{
        private final AlertDialog dialog;private final TextView text;private final Activity activity;
        private final Handler ticker=new Handler(Looper.getMainLooper());private final long started=SystemClock.elapsedRealtime();
        private long lastUpdate=started;private String step;
        private final Runnable tick=new Runnable(){public void run(){render();ticker.postDelayed(this,1000);}};
        ProgressDialogLite(Activity a,View title,String initial){activity=a;step=initial;text=new TextView(a);text.setPadding(32,32,32,32);text.setTextSize(16);
            dialog=new AlertDialog.Builder(a).setCustomTitle(title).setView(text).setCancelable(false).show();ticker.post(tick);}
        void set(String t){step=t;lastUpdate=SystemClock.elapsedRealtime();render();}
        private void render(){long now=SystemClock.elapsedRealtime();String body=activity.getString(R.string.progress_elapsed,step,(int)((now-started)/1000));
            if(now-lastUpdate>45_000)body=body+"\n\n"+activity.getString(R.string.progress_stuck);text.setText(body);}
        void dismiss(){ticker.removeCallbacks(tick);try{dialog.dismiss();}catch(Throwable ignored){/* jendela sudah hilang */}}
    }
    private String diagnostics(){AgentService s=AgentService.active;if(s!=null)return s.diagnostic();try(Journal j=new Journal(this,provision.simulation())){return j.diagnostic();}}
    private void history(){
        org.json.JSONArray rows=Json.parse(diagnostics()).optJSONArray("passages");
        if(rows==null||rows.length()==0){message("Belum ada lintasan. Mulai layanan dan lakukan pembacaan.");return;}
        String[] labels=new String[rows.length()];
        for(int i=0;i<rows.length();i++){org.json.JSONObject p=rows.optJSONObject(i),m=Json.parse(p.optString("body"));labels[i]=p.optString("status")+" • "+p.optString("mode")+" • "+m.optString("open_reason","-")+"\n"+m.optString("opened_at")+"\n"+p.optString("id");}
        new AlertDialog.Builder(this).setTitle("100 lintasan terakhir • pilih detail").setItems(labels,(d,w)->{
            org.json.JSONObject p=rows.optJSONObject(w),m=Json.parse(p.optString("body"));org.json.JSONObject close=p.isNull("close_body")?Json.obj():Json.parse(p.optString("close_body"));org.json.JSONObject decision=p.isNull("decision")?Json.obj():Json.parse(p.optString("decision"));
            String details="ID: "+p.optString("id")+"\nStatus: "+p.optString("status")+"\nGate: "+m.optString("logical_gate_id")+"\nKonfigurasi: "+m.optString("config_version")+"\nMode: "+p.optString("mode")+"\nSensor: "+m.optString("sensor_mode","-")+"\nCapture lengkap: "+("1".equals(p.optString("complete"))?"Ya":"Tidak")
                +"\nDibuka oleh: "+close.optString("open_reason",m.optString("open_reason","-"))+"\nDitutup karena: "+close.optString("close_reason",close.optString("boundary_reason","Belum ditutup"))
                +"\nRingkasan EPC×antena: "+close.optInt("observed_summary_count",0)+" | Tepi sinar: "+close.optInt("observed_edge_count",0)+" | Event 0.4: "+close.optInt("observed_event_count",0)
                +"\nKesehatan photo-eye: "+close.optString("sensor_health","-")
                +"\nKeputusan ERP: "+decision.optString("verdict","Belum ada")+" ("+decision.optString("indicator","-")+")\nAlasan: "+(decision.has("reason_codes")?decision.optJSONArray("reason_codes").toString():decision.optString("reason_code","—"))+"\nBasis keputusan: "+decision.optString("completion_basis","—")
                +(decision.optJSONObject("counts")==null?"":"\nSisa roll dokumen: "+decision.optJSONObject("counts").optInt("pending",0));
            TextView v=new TextView(this);v.setPadding(24,24,24,24);v.setText(details);v.setTextIsSelectable(true);ScrollView scroll=new ScrollView(this);scroll.addView(v);new AlertDialog.Builder(this).setTitle("Detail lintasan").setView(scroll).setPositiveButton("Tutup",null).show();
        }).setNegativeButton("Tutup",null).show();
    }
    private void message(String text){new AlertDialog.Builder(this).setMessage(text).setPositiveButton("OK",null).show();}
    @Override protected void onActivityResult(int req,int result,Intent data){super.onActivityResult(req,result,data);
        if((req==10||req==11||req==12)&&result==RESULT_OK&&data!=null&&data.getData()!=null){
            if(exporting){message("Ekspor lain sedang berjalan.");return;}exporting=true;
            android.net.Uri uri=data.getData();boolean provisionSim=provision.simulation();
            new Thread(()->{String notice;
                try(OutputStream out=getContentResolver().openOutputStream(uri)){
                    if(out==null)throw new IOException();
                    boolean sim=req==12?!"perangkat".equals(localGet("bench_mode","simulasi")):provisionSim;
                    if(req==11){if(AgentService.radioBusy())throw new IOException("Layanan masih aktif atau masih berhenti");try(Journal j=new Journal(getApplicationContext(),sim)){j.exportSnapshot(out);}}
                    else if(req==12){try(Journal j=new Journal(getApplicationContext(),sim)){out.write(Bench.export(j,null,sim).toString(2).getBytes(java.nio.charset.StandardCharsets.UTF_8));}}
                    else out.write(diagnostics().getBytes(java.nio.charset.StandardCharsets.UTF_8));
                    notice="Ekspor selesai tanpa menghapus data. File mengandung data operasional; bagikan hanya kepada tim terkait.";
                }catch(Exception e){notice="Ekspor gagal. File mungkin belum lengkap; jangan gunakan untuk rekonsiliasi.";}
                exporting=false;final String report=notice;runOnUiThread(()->{if(!isDestroyed())message(report);});
            },"kn-export").start();
        }
    }
    @Override protected void onResume(){super.onResume();handler.post(refresh);}
    @Override protected void onPause(){handler.removeCallbacks(refresh);super.onPause();}
}
