# Arsitektur & Bedah Teknis `mali-bench`

Dokumen ini menjelaskan cara kerja internal `mali-bench` dari sudut pandang *systems / graphics engineering*: bagaimana orkestrator Python (`bench.py`), harness Vulkan C (`vk_bench.c`), dan compute shader (`bench.comp`) bekerja bersama untuk menguji driver Vulkan/PanVK Android secara terisolasi, adil terhadap *thermal throttling*, dan menghasilkan telemetri serta visualisasi SVG.

---

## 1. Gambaran Arsitektur & Alur Sistem

Sistem terbagi menjadi tiga komponen utama:
1. **Orkestrator (`bench.py`)**: mendeteksi lingkungan (PC Windows/Linux via ADB vs Termux lokal di HP), menyiapkan binary engine, mengekstrak `.so`, mengatur jadwal *round-robin*, menangkap error transport vs driver, lalu menghasilkan grafik terminal, `benchmark_driver.svg`, dan `benchmark_driver.log`.
2. **Engine Harness (`vk_bench.c`)**: binary C minimalis (`#define VK_NO_PROTOTYPES`) yang memuat `.so` driver target secara dinamis via `dlopen()` agar terisolasi dari Vulkan loader bawaan Android.
3. **Compute Workload (`bench.comp` -> `bench.spv`)**: shader compute GLSL 450 yang dikompilasi ke SPIR-V untuk menekan unit ALU/SFU GPU secara konsisten.

```mermaid
flowchart TD
    A["Start bench.py"] --> B{"IS_TERMUX?"}
    B -- "Ya (HP Lokal)" --> C["setup_termux_local()"]
    B -- "Tidak (PC Win/Linux)" --> D["setup_pc_adb() -> refresh_pc_adb()"]
    D --> E{"Pilih Folder Driver"}
    C --> E
    E --> F["Konfirmasi + Wait Device Ready"]
    F --> G["Fase 1: Ekstrak .so + Push ADB + Uji Awal (Round 1)"]
    G --> H["Fase 2: Round-Robin Round 2..10 (Driver OK saja)"]
    H --> I["Agregasi avg/min/max/stdev/jitter + Sort"]
    I --> J["render_terminal_chart()"]
    I --> K["export_svg_chart() -> benchmark_driver.svg"]
    I --> L["export_run_log() -> benchmark_driver.log"]
```

---

## 2. Deteksi Lingkungan, Perangkat USB, dan Provisioning Engine

### 2.1 Deteksi Mode & Transport (`bench.py`)
Di awal eksekusi, `bench.py` menentukan apakah skrip berjalan langsung di dalam **Termux Android** atau di **PC** melalui `IS_TERMUX` (`bench.py:4-8`), lalu menginisialisasi `ADB_BIN` via `find_adb()` (`bench.py:50-66`) yang mencari `adb` di `PATH` serta lokasi SDK standar (`ANDROID_HOME`, `ANDROID_SDK_ROOT`, `C:\AndroidSDK`, `C:\platform-tools`, `%LOCALAPPDATA%\Android\Sdk`).

### 2.2 Membedakan `waiting for device` vs `turn on usb debugging`
`adb devices` mengembalikan daftar kosong baik saat tidak ada HP maupun saat HP sudah terhubung USB dalam mode MTP/Charging dengan USB Debugging mati. Untuk membedakannya tanpa meluncurkan proses eksternal yang lambat, `_has_connected_android_usb()` (`bench.py:190-248`) membaca langsung enumerasi perangkat OS:
- **Windows**: membaca `winreg` pada `HKLM\SYSTEM\CurrentControlSet\Services\{WUDFRd,WinUSB,usbccgp,WpdUsb}\Enum`, mengabaikan perangkat `ROOT\`, `USBSTOR` (flashdisk), dan `SYNTHETIC`, lalu mencocokkan Vendor ID (`ANDROID_USB_VIDS` seperti `2717` Xiaomi, `04E8` Samsung, `18D1` Google, dll.) atau `Class == "wpd"` pada instance `usb#`.
- **Linux**: membaca `/sys/bus/usb/devices/*/idVendor`, `product`, dan `manufacturer` langsung dari sysfs.

```python
# bench.py:289-315 (refresh_pc_adb)
if not devices:
    usb_connected = _has_connected_android_usb()
    state = "no_debug" if usb_connected else "waiting"
    label = "turn on usb debugging" if usb_connected else "waiting for device"
else:
    serial, adb_state = devices[0][0], devices[0][1]
    if adb_state != "device":
        # unauthorized / offline
        state = "no_debug"
        label = "turn on usb debugging"
```

Jika pengguna menekan `Enter` sebelum HP siap, `run_benchmark()` (`bench.py:962-976`) masuk ke loop polling 1 detik dengan status 1 baris sampai `adb_state == "device"`.

### 2.3 Provisioning Otomatis `vk_bench` & `bench.spv`
Di mode PC, `_provision_pc_engine(abi)` (`bench.py:250-282`) memastikan `/data/local/tmp/drv_bench/vk_bench` (executable) dan `bench.spv` siap di HP dengan urutan fallback berikut:
1. Sudah ada dan executable di `/data/local/tmp/drv_bench/`.
2. Ada hasil compile lokal di folder skrip (`BASE_DIR`) -> `adb push`.
3. Ada di `/sdcard/Download/` di HP -> `cp` ke `/data/local/tmp/drv_bench/`.
4. Ada di sandbox Termux (`adb shell run-as com.termux test -f files/home/drv_bench/...`) -> disalin via pipe internal shell Android (`run-as com.termux cat ... > ...`).
5. **Auto-compile via Android NDK** (`_compile_engine_ndk()`, `bench.py:134-179`): mendeteksi NDK terbaru pada PC, memilih compiler `<triple><api>-clang` (memprioritaskan API >= 24 agar cocok dengan `ro.product.cpu.abi` HP) dan `glslc`, lalu mengompilasi `vk_bench.c` (`-O2 -ldl`) serta `bench.comp` sebelum di-push ke HP.

---

## 3. Apa yang Dites di Level Vulkan & GPU

### 3.1 Mengapa `vk_bench.c` Memakai `VK_NO_PROTOTYPES` + `dlopen`
`vk_bench.c` **tidak** me-link `libvulkan.so` milik sistem Android. Sebaliknya, setiap driver `.so` dimuat langsung sebagai *Installable Client Driver* (ICD) mandiri dengan `dlopen(..., RTLD_NOW | RTLD_LOCAL)`:

```c
// vk_bench.c:30-38
void* lib = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
if (!lib) { fprintf(stderr, "DLOPEN_FAIL: %s\n", dlerror()); return 2; }

PFN_vkGetInstanceProcAddr getInstProc = (PFN_vkGetInstanceProcAddr)dlsym(lib, "vk_icdGetInstanceProcAddr");
if (!getInstProc) getInstProc = (PFN_vkGetInstanceProcAddr)dlsym(lib, "vkGetInstanceProcAddr");
if (!getInstProc) { fprintf(stderr, "NO_PROC_ADDR\n"); return 3; }

PFN_vkCreateInstance vkCreateInstance = (PFN_vkCreateInstance)getInstProc(NULL, "vkCreateInstance");
if (!vkCreateInstance) return 4;
```

**Implikasi teknis**:
- `RTLD_NOW` memaksa seluruh simbol eksternal di dalam `.so` di-resolve seketika saat load. Jika driver memakai simbol Android API yang tidak ada di ROM HP, `dlopen` langsung gagal dengan pesan `DLOPEN_FAIL` (`LoadError`, exit code `2`) alih-alih crash belakangan.
- Pencarian simbol `vk_icdGetInstanceProcAddr` lebih dulu (dengan fallback `vkGetInstanceProcAddr`) memastikan baik ICD Vulkan murni maupun wrapper library tetap bisa diuji, sementara seluruh pointer fungsi instance (`vkCreateDevice`, dll.) dan device (`vkQueueSubmit`, `vkCreateComputePipelines`, dll.) di-resolve langsung dari driver target.

### 3.2 Tahapan Inisialisasi & Matriks Exit Code
Setiap pemanggilan `vk_bench <driver.so> <bench.spv>` memvalidasi kemampuan penuh jalur compute Vulkan (`vk_bench.c:40-180`):

| Tahap Vulkan | Exit Code | Error Class di `bench.py` | Apa yang Tervalidasi |
| :--- | :---: | :--- | :--- |
| Argumen CLI `< 3` | `1` | `ArgError` | Path `.so` dan `.spv` diteruskan lengkap |
| `dlopen(..., RTLD_NOW)` | `2` | `LoadError` | Kompatibilitas ABI (`arm64-v8a`), linker, dependensi `.so` |
| `dlsym(vk_icdGetInstanceProcAddr)` / `vkCreateInstance` | `3` / `4` | `SymbolError` | Validitas entry-point Vulkan ICD |
| `vkCreateInstance` (API 1.1) | `5` | `InstanceError` | Kemampuan driver menginisialisasi Vulkan 1.1 instance |
| `vkEnumeratePhysicalDevices` (`devCount == 0`) | `6` | `NoDeviceError` | Pengenalan hardware GPU HP (mis. Mali-G68) oleh driver |
| `vkCreateDevice` (compute queue) | `7` | `DeviceError` | Queue dengan flag `VK_QUEUE_COMPUTE_BIT` tersedia & bisa dibuka |
| `read_spv` | `8` | `ShaderError` | Pembacaan file SPIR-V `bench.spv` |
| `vkCreateComputePipelines` | `9` | `PipelineError` | Kompilasi shader SPIR-V menjadi machine code GPU oleh compiler driver |
| `vkQueueSubmit` | `10` | `QueueError` | Pengiriman & eksekusi command buffer compute di GPU |
| Signal crash (`SIGSEGV`, `SIGBUS`, `SIGABRT`, dll.) | `<0` / `129..192` | `CrashError(SIG...)` | Driver mengalami segfault/abort di driver userspace atau kernel ioctl |

### 3.3 Beban Kerja Compute Shader (`bench.comp`)
Resource yang dialokasikan (`vk_bench.c:133-179`):
- **Storage Buffer**: `65536` elemen `float` (`256 KiB`) di `VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT`.
- **Dispatch Geometry**: `local_size_x = 64` dengan `vkCmdDispatch(cmd, 65536 / 64, 1, 1)` = **1.024 workgroup** (`65.536` total GPU thread invocations).
- **Kernel ALU**: setiap thread menjalankan 2.000 iterasi operasi transendental FP32 (`sin`, `cos`, `sqrt`, `abs`):

```glsl
// bench.comp:1-15
#version 450
layout(local_size_x = 64) in;

layout(set = 0, binding = 0) buffer Data {
    float values[];
};

void main() {
    uint idx = gl_GlobalInvocationID.x;
    float x = float(idx) * 0.001 + 1.0;
    for (int i = 0; i < 2000; i++) {
        x = sin(x) * cos(x) + sqrt(abs(x) + 1.0);
    }
    values[idx] = x;
}
```

**Karakteristik benchmark**:
- Karena `x` bergantung pada iterasi sebelumnya (*loop-carried dependency*), compiler shader tidak dapat melompati atau melakukan *dead-code elimination* sebelum menulis hasil akhir ke `values[idx]`.
- Rasio komputasi terhadap akses memori sangat tinggi (~`2000` iterasi ALU untuk 1 kali write `4 byte` ke buffer `256 KiB` yang mudah muat di L2 cache GPU). Artinya, pengujian ini terutama mengukur **kualitas compiler shader driver (PanVK/Mali) + efisiensi throughput ALU/SFU + overhead submit queue**, bukan bandwidth RAM.

### 3.4 Warmup, Pengukuran `CLOCK_MONOTONIC`, dan Skema *Round-Robin*
Di dalam setiap satu kali eksekusi `vk_bench` (`vk_bench.c:183-195`):
1. **3 pass warmup**: `vkQueueSubmit` + `vkQueueWaitIdle` dijalankan 3 kali tanpa dihitung waktu untuk menstabilkan *GPU DVFS frequency ramp-up* dan cache internal driver.
2. **20 pass terukur**: waktu total diukur memakai `clock_gettime(CLOCK_MONOTONIC)` melingkupi loop `20` kali `vkQueueSubmit` + `vkQueueWaitIdle`, lalu dirata-ratakan (`avg_ms = (now_ms() - t0) / 20`).

```c
// vk_bench.c:183-194
for (int i = 0; i < 3; i++) {
    vkQueueSubmit(queue, 1, &submit, VK_NULL_HANDLE);
    vkQueueWaitIdle(queue);
}

int runs = 20;
double t0 = now_ms();
for (int i = 0; i < runs; i++) {
    if (vkQueueSubmit(queue, 1, &submit, VK_NULL_HANDLE) != VK_SUCCESS) return 10;
    vkQueueWaitIdle(queue);
}
double avg_ms = (now_ms() - t0) / runs;
```

Di level orkestrator `bench.py` (`NUM_RUNS = 10`, `bench.py:20`):
- **Fase 1 (Round 1)**: setiap arsip `.zip` diekstrak oleh `extract_so()` (`bench.py:672-682`, memprioritaskan `.so` dengan kata kunci `arm64`/`aarch64`/`64`, lalu non-32bit), didorong ke HP (`/data/local/tmp/drv_idx.so`), di-`chmod 755`, dan dijalankan 1 kali untuk memfilter driver yang valid (`status == "OK"`).
- **Fase 2 (Round 2..10, *Round-Robin*)**: alih-alih menghabiskan 10 round berturut-turut pada satu driver (yang akan merugikan driver urutan belakang karena HP mulai panas / *thermal throttling*), `bench.py` menjalankan Round 2 untuk semua driver valid, jeda `0.2` detik per pass, lalu Round 3 untuk semua driver valid, dst. Total sampel terukur per driver yang lolos adalah `10 x 20 = 200` eksekusi compute pass (+ `30` warmup pass).

---

## 4. Isolasi Error Transport ADB vs Error Driver & Logging

Pada benchmark via ADB, kegagalan komunikasi kabel sering menghasilkan exit code `1` atau `255` dari `adb.exe`. Tanpa pemisahan, error tersebut akan salah tercatat sebagai `ArgError` (kode `1` milik `vk_bench`) atau `CrashError(SIG127)` (`255 - 128`).

```python
# bench.py:603-617 (_classify_adb_error)
if "dlopen_fail" in low or "dlopen failed" in low:
    return None, combined
if "unauthorized" in low:
    return "AdbUnauthorizedError", combined
if "offline" in low:
    return "AdbOfflineError", combined
if ("not found" in low and ("adb" in low or "device" in low)) or any(k in low for k in (
    "no devices", "protocol fault", "broken pipe",
    "cannot connect", "device reset", "error: closed",
)):
    return "DisconnectError", combined
```

Perhatikan guard `if "dlopen_fail" in low`: pesan error linker Android `dlopen failed: library "..." not found` juga mengandung substring `"not found"`, sehingga harus dikecualikan agar tetap diklasifikasikan sebagai `LoadError`, bukan `DisconnectError`.

Di `map_exception(returncode)` (`bench.py:568-601`):
- Exit code `127` dipetakan menjadi `EngineMissingError` dan `255` menjadi `AdbTransportError`.
- Hanya rentang POSIX signal valid (`128 < returncode <= 192` atau `< 0`) yang dipetakan ke `CrashError(...)` menggunakan tabel sinyal Linux/Android (`ANDROID_SIGNALS`), karena `signal.Signals` di Python Windows tidak mengenali nomor sinyal seperti `SIGBUS (7)` atau `SIGKILL (9)`.

Semua hasil (termasuk `zip_entry`, `zip_so_candidates`, `so_size_bytes`, `exit_code`, `stage`, `cause_tag`, `stderr`, `stdout`, `jitter_ms`, `stdev_ms`, dan `partial_ms` jika gagal di tengah round) ditulis secara *append* ke `benchmark_driver.log` oleh `export_run_log()` (`bench.py:789-872`).

---

## 5. Kalkulasi Skor & Visualisasi (`export_svg_chart`)

### 5.1 Peringkat & Skor Relatif
Semua hasil diurutkan ascending berdasarkan `avg_ms` (driver gagal diberi sentinel `999999.0` agar selalu berada di bawah). Skor persentase dihitung relatif terhadap driver tercepat (`fastest_ms = valid[0]["avg_ms"]`):

$$\text{score\_pct} = \frac{\text{fastest\_ms}}{\text{avg\_ms}} \times 100.0$$

Karena waktu lebih kecil berarti lebih cepat, rasio terbalik ini menghasilkan `100.0%` untuk peringkat #1 dan nilai lebih kecil (batang lebih pendek) untuk driver yang lebih lambat. Pewarnaan batang: `#22c55e` (hijau) untuk peringkat #1, `#3b82f6` (biru) untuk `>= 85%`, dan `#eab308` (kuning) untuk `< 85%`.

### 5.2 Grafik Per Round pada Tiap Baris Driver
Di sisi kanan setiap baris pada `benchmark_driver.svg`, `export_svg_chart()` (`bench.py:732-768`) menggambar mini *time-series chart* untuk `times` (`R1..Rn`) milik driver tersebut:

```python
# bench.py:737-758
times = r.get("times") or [ms]
t_min = min(times)
t_max = max(times)
span = t_max - t_min
...
avg_y = (py0 + ph * 0.5) if span <= 1e-6 else (py1 - ((ms - t_min) / span) * ph)
...
for k, t_val in enumerate(times):
    x_pos = px0 if n_pts == 1 else px0 + (k / (n_pts - 1)) * pw
    y_pos = (py0 + ph * 0.5) if span <= 1e-6 else (py1 - ((t_val - t_min) / span) * ph)
    pts.append((x_pos, y_pos, t_val))
```

**Keputusan desain visualisasi**:
- **Skala sumbu-Y lokal per driver (`t_min..t_max`)**: perbandingan kecepatan absolut antardriver (misalnya `21.6 ms` vs `85.0 ms`) sudah direpresentasikan oleh batang horizontal di kiri. Jika grafik kanan memakai skala global (`21..86 ms`), variasi kecil (`21.5..22.2 ms`) akan tampak rata (`< 1 px`). Dengan skala lokal per driver + label batas `t_max` / `t_min` serta garis putus-putus `avg_y`, pola *jitter*, lonjakan (*spike*), atau *thermal throttling* antar-round terlihat jelas di setiap driver.
- **Perlindungan degenerasi (`span <= 1e-6` dan `n_pts == 1`)**: menghindari pembagian nol ketika semua round identik atau hanya ada 1 sampel, menempatkan titik di tengah vertikal (`py0 + ph * 0.5`).
- **Interaktivitas tanpa JS**: setiap `<circle>` menyematkan elemen `<title>Round {k}: {t_val:.2f} ms</title>` sehingga saat SVG dibuka di browser, angka presisi tiap round langsung muncul ketika kursor diarahkan ke titiknya.
