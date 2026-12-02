# mali-bench

Benchmark compute Vulkan untuk membandingkan performa driver Vulkan/PanVK Android (`.zip` / `.so`) langsung di HP melalui **Termux** maupun dari **PC (Windows / Linux)** via **ADB** lewat satu skrip: `bench.py`.

## Kebutuhan

1. **Python 3** (hanya memakai library standar, tanpa `pip install`).
2. **ADB (Android SDK Platform Tools)** — **wajib jika menjalankan dari PC (Windows / Linux)**:
   - Download halaman resmi: [Android SDK Platform Tools](https://developer.android.com/studio/releases/platform-tools)
   - Link unduh langsung:
     - Windows: https://dl.google.com/android/repository/platform-tools-latest-windows.zip
     - Linux: https://dl.google.com/android/repository/platform-tools-latest-linux.zip
   - Ekstrak lalu tambahkan folder `platform-tools` ke `PATH` (atau simpan di `C:\platform-tools\`, `C:\AndroidSDK\platform-tools\`, atau `%LOCALAPPDATA%\Android\Sdk\platform-tools\` di Windows).
3. **Engine benchmark (`vk_bench` & `bench.spv`)**:
   - **Dari PC via ADB**: skrip otomatis menyalin `vk_bench` & `bench.spv` dari Termux (`~/drv_bench/`), `/sdcard/Download/`, folder skrip, atau otomatis mengompilasi `vk_bench.c` & `bench.comp` jika **Android NDK** terpasang di PC.
   - **Dari Termux HP**: butuh `clang`, `shaderc` (`glslc`), dan `vulkan-headers` agar `vk_bench` & `bench.spv` dapat ter-compile otomatis.

## Cara Install & Run

### 1. Dari PC (Windows / Linux via ADB)

1. Install **ADB** dari tautan di atas dan aktifkan **USB Debugging** di HP Android.
2. Siapkan repo dan file driver (`.zip` / `.so`):
   ```bash
   git clone <url-repo>
   cd mali-bench
   ```
   Taruh file driver di folder saat ini atau di subfolder (misalnya `Driver/`).
3. Sambungkan HP via kabel USB dan izinkan prompt **RSA Fingerprint** di layar HP.
4. Jalankan benchmark:
   ```bash
   python bench.py
   ```
   Atau langsung arahkan ke folder driver tertentu:
   ```bash
   python bench.py path/ke/folder_driver
   ```

> Jika di folder saat ini atau anak foldernya belum ada `.zip`, skrip akan meminta Anda menempel path folder driver. Jika HP belum terhubung atau USB Debugging belum aktif, status perangkat menampilkan `waiting for device` / `turn on usb debugging` lalu menunggu otomatis saat benchmark dimulai.

### 2. Langsung di HP (Termux)

1. Install dependensi di Termux:
   ```bash
   pkg update && pkg install python clang shaderc vulkan-headers
   ```
2. Jalankan skrip dari folder repo (engine otomatis di-compile saat dijalankan jika `clang` & `glslc` terpasang, atau compile manual ke `~/drv_bench/`):
   ```bash
   mkdir -p ~/drv_bench
   clang -O2 vk_bench.c -o ~/drv_bench/vk_bench -ldl
   glslc bench.comp -o ~/drv_bench/bench.spv
   python bench.py
   ```

## Output

Setelah benchmark selesai, hasil disimpan di folder yang sama dengan `bench.py`:

- `benchmark_driver.svg` — grafik peringkat rata-rata dan grafik latensi tiap round per driver.
- `benchmark_driver.log` — log teknis lengkap setiap run (device, ABI, GPU, arsip/entry `.so`, metrik round, serta detail `stderr`/`exit_code` jika gagal).
