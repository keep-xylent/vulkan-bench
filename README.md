# vulkan-bench

Benchmark compute Vulkan untuk driver Android (`.zip` / `.so`) via **ADB (Windows/Linux)** atau langsung di **Termux**.

## Syarat

- **Python 3**
- **PC (Windows/Linux)**: butuh **ADB** — [Download Platform Tools](https://developer.android.com/studio/releases/platform-tools) ([Windows](https://dl.google.com/android/repository/platform-tools-latest-windows.zip) | [Linux](https://dl.google.com/android/repository/platform-tools-latest-linux.zip)) dan aktifkan **USB Debugging** di HP.
- **Termux (HP)**: `git`, `python`, `clang`, `shaderc`, `vulkan-headers` + izin akses storage (`/sdcard`).

## Cara Pakai

### PC (via ADB)
```bash
git clone https://github.com/keep-xylent/mali-bench.git
cd mali-bench
python bench.py
```
Atau tentukan folder driver langsung:
```bash
python bench.py path/ke/folder_driver
```

### Termux (langsung di HP)

1. Izinkan akses storage HP dan install dependensi:
   ```bash
   termux-setup-storage
   pkg update && pkg install -y git python clang shaderc vulkan-headers
   ```
2. Clone repo, compile engine, lalu jalankan:
   ```bash
   git clone https://github.com/keep-xylent/mali-bench.git
   cd mali-bench
   mkdir -p ~/drv_bench
   clang -O2 vk_bench.c -o ~/drv_bench/vk_bench -ldl
   glslc bench.comp -o ~/drv_bench/bench.spv
   python bench.py
   ```
3. Pilih folder driver `.zip`/`.so` yang terdeteksi di `/sdcard`, atau tekan `[B]` untuk jelajah folder manual.

## Output

Tersimpan di folder yang sama dengan `bench.py`:
- `benchmark_driver.svg` — grafik hasil & performa tiap round.
- `benchmark_driver.log` — log teknis run & detail error.

Detail arsitektur dan cara kerja internal ada di [ARCHITECTURE.md](ARCHITECTURE.md).
