import os, sys, time, zipfile, shutil, subprocess, html, signal

TMP_DIR = os.path.expanduser("~/drv_bench/tmp")
BENCH_BIN = os.path.expanduser("~/drv_bench/vk_bench")
SPV_FILE = os.path.expanduser("~/drv_bench/bench.spv")
ROOT_DIR = "/sdcard" if os.path.exists("/sdcard") else os.path.expanduser("~")
SVG_OUT = "/sdcard/Download/benchmark_driver.svg" if os.path.exists("/sdcard/Download") else os.path.expanduser("~/drv_bench/benchmark_driver.svg")
NUM_RUNS = 10

C_RESET  = "\033[0m"
C_BOLD   = "\033[1m"
C_DIM    = "\033[2m"
C_GREEN  = "\033[92m"
C_CYAN   = "\033[96m"
C_YELLOW = "\033[93m"
C_RED    = "\033[91m"

def clear():
    os.system("clear")

def get_zips(folder):
    try:
        return sorted([
            f for f in os.listdir(folder)
            if f.lower().endswith(".zip") and os.path.isfile(os.path.join(folder, f))
        ])
    except Exception:
        return []

def scan_zip_folders(base_dir, max_depth=3):
    found = []
    base_depth = base_dir.rstrip(os.sep).count(os.sep)
    for root, dirs, files in os.walk(base_dir):
        curr_depth = root.rstrip(os.sep).count(os.sep) - base_depth
        dirs[:] = sorted([
            d for d in dirs
            if not d.startswith(".") and not (root == "/sdcard" and d == "Android")
        ])
        if curr_depth >= max_depth:
            dirs[:] = []
        zcount = sum(1 for f in files if f.lower().endswith(".zip"))
        if zcount > 0:
            found.append((root, zcount))
    return found

def folder_browser(start_dir):
    curr = start_dir
    while True:
        clear()
        zips = get_zips(curr)
        try:
            subdirs = sorted([
                d for d in os.listdir(curr)
                if os.path.isdir(os.path.join(curr, d)) and not d.startswith(".")
            ])
        except PermissionError:
            subdirs = []

        print("+" + "-"*46 + "+")
        print(f"| {'BROWSER FOLDER':^44} |")
        print("+" + "-"*46 + "+")
        disp_path = curr if len(curr) <= 42 else "..." + curr[-39:]
        print(f" Lokasi : {disp_path}")
        print(f" File   : {len(zips)} file .zip di folder ini")
        print("-"*48)
        print(" [0]  >> PILIH FOLDER INI <<")
        if curr != "/":
            print(" [..] Kembali ke folder sebelumnya")
        for idx, d in enumerate(subdirs, 1):
            print(f" [{idx}]  {d}/")
        print("-"*48)
        print(" [Q]  Keluar")
        print("+" + "-"*46 + "+")

        choice = input("\nPilih nomor folder / aksi: ").strip().lower()
        if choice == "q":
            sys.exit(0)
        elif choice == "0":
            if len(zips) == 0:
                input("Folder ini kosong (0 zip)! Tekan Enter...")
            else:
                return curr
        elif choice == "..":
            parent = os.path.dirname(curr.rstrip("/"))
            curr = parent if parent else "/"
        elif choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(subdirs):
                curr = os.path.join(curr, subdirs[idx - 1])

def show_folder_dialog():
    while True:
        clear()
        print("Memindai folder berisi driver (.zip)...")
        folders = scan_zip_folders(ROOT_DIR)
        clear()

        print("+" + "-"*46 + "+")
        print(f"| {'PILIH FOLDER DRIVER':^44} |")
        print("+" + "-"*46 + "+")
        if folders:
            print(" Folder terdeteksi memiliki file .zip:\n")
            for idx, (path, count) in enumerate(folders, 1):
                short_p = path if len(path) <= 32 else "..." + path[-29:]
                print(f" [{idx}] {short_p:<32} ({count} zip)")
        else:
            print(" Tidak ada folder berisi .zip terdeteksi.")
        print("\n" + "-"*48)
        print(" [B] Jelajahi folder manual (File Browser)")
        print(" [Q] Keluar")
        print("+" + "-"*46 + "+")

        choice = input("\nMasukkan pilihan: ").strip().lower()
        if choice == "q":
            sys.exit(0)
        elif choice == "b":
            start = "/sdcard/Download" if os.path.exists("/sdcard/Download") else ROOT_DIR
            return folder_browser(start)
        elif choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(folders):
                return folders[idx - 1][0]

def map_exception(returncode):
    if returncode < 0:
        sig_num = -returncode
        try:
            sig_name = signal.Signals(sig_num).name
        except ValueError:
            sig_name = f"SIG{sig_num}"
        return f"CrashError({sig_name})"

    mapping = {
        1: "ArgError",
        2: "LoadError",
        3: "SymbolError",
        4: "SymbolError",
        5: "InstanceError",
        6: "NoDeviceError",
        7: "DeviceError",
        8: "ShaderError",
        9: "PipelineError",
        10: "QueueError",
    }
    return mapping.get(returncode, f"RuntimeError({returncode})")

def run_single_pass(so_path):
    try:
        proc = subprocess.run(
            [BENCH_BIN, so_path, SPV_FILE],
            capture_output=True, text=True, timeout=15
        )
        out = proc.stdout.strip()
        if proc.returncode == 0 and out.startswith("OK|"):
            _, vk_ver, exts, avg_ms, dev_name = out.split("|", 4)
            return True, (vk_ver, exts, float(avg_ms), dev_name.strip())
        return False, map_exception(proc.returncode)
    except subprocess.TimeoutExpired:
        return False, "TimeoutError"
    except Exception as e:
        return False, type(e).__name__

def export_svg_chart(results, gpu_name, out_path):
    valid = [r for r in results if r["status"] == "OK"]
    fastest_ms = valid[0]["avg_ms"] if valid else 1.0

    width = 780
    row_h = 66
    header_h = 95
    footer_h = 45
    height = header_h + max(len(results), 1) * row_h + footer_h

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect width="100%" height="100%" fill="#121417"/>',
        f'<rect x="16" y="16" width="{width-32}" height="{height-32}" rx="4" fill="#1a1d22" stroke="#2a2f38" stroke-width="1"/>',
        f'<text x="34" y="48" fill="#f3f4f6" font-family="monospace" font-size="18" font-weight="bold">BENCHMARK DRIVER PANVK (RATA-RATA {NUM_RUNS}X TEST)</text>',
        f'<text x="34" y="70" fill="#9ca3af" font-family="monospace" font-size="12">GPU: {html.escape(gpu_name)} | Batang lebih panjang = lebih cepat (100% = tercepat)</text>',
        f'<line x1="34" y1="84" x2="{width-34}" y2="84" stroke="#2a2f38" stroke-width="1"/>'
    ]

    bar_max_w = 400
    for i, r in enumerate(results):
        y = header_h + i * row_h + 12
        clean_name = html.escape(r["name"].replace(".zip", ""))
        if len(clean_name) > 60:
            clean_name = clean_name[:57] + "..."

        lines.append(f'<text x="34" y="{y+14}" fill="#e5e7eb" font-family="monospace" font-size="13" font-weight="bold">#{i+1} {clean_name}</text>')

        if r["status"] == "OK":
            ms = r["avg_ms"]
            score_pct = (fastest_ms / ms) * 100.0
            bw = max(6, int((score_pct / 100.0) * bar_max_w))
            bar_color = "#22c55e" if i == 0 else ("#3b82f6" if score_pct >= 85 else "#eab308")
            lines.append(f'<rect x="34" y="{y+22}" width="{bar_max_w}" height="18" rx="3" fill="#121417"/>')
            lines.append(f'<rect x="34" y="{y+22}" width="{bw}" height="18" rx="3" fill="{bar_color}"/>')
            info_txt = f"{score_pct:5.1f}% | Avg {ms:.2f} ms ({r['min_ms']:.1f}-{r['max_ms']:.1f}) | VK {r['vk']} ({r['ext']} ext)"
            lines.append(f'<text x="{34 + bar_max_w + 14}" y="{y+35}" fill="#d1d5db" font-family="monospace" font-size="11.5">{info_txt}</text>')
        else:
            lines.append(f'<rect x="34" y="{y+22}" width="{bar_max_w}" height="18" rx="3" fill="#2a1619"/>')
            lines.append(f'<text x="42" y="{y+35}" fill="#f87171" font-family="monospace" font-size="12">Exception: {html.escape(r["status"])}</text>')

    fy = height - 26
    lines.append(f'<text x="34" y="{fy}" fill="#6b7280" font-family="monospace" font-size="11">* Diambil dari rata-rata {NUM_RUNS} kali pengujian per driver. Nilai ms lebih kecil = lebih cepat.</text>')
    lines.append('</svg>')

    try:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        return out_path
    except Exception:
        fallback = os.path.expanduser("~/drv_bench/benchmark_driver.svg")
        with open(fallback, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        return fallback

def render_terminal_chart(results, gpu_name):
    term_w = shutil.get_terminal_size((48, 24)).columns
    bar_w = max(14, min(28, term_w - 22))

    valid = [r for r in results if r["status"] == "OK"]
    fastest_ms = valid[0]["avg_ms"] if valid else 1.0

    print("\n" + "="*min(term_w, 60))
    print(f"{C_BOLD}GRAFIK RATA-RATA {NUM_RUNS}X TEST (PANVK){C_RESET}")
    print(f"{C_DIM}GPU: {gpu_name}{C_RESET}")
    print("="*min(term_w, 60))

    for i, r in enumerate(results):
        short_name = r["name"].replace(".zip", "")
        max_name_len = max(25, min(term_w - 4, 54))
        if len(short_name) > max_name_len:
            short_name = short_name[:max_name_len-3] + "..."

        if r["status"] == "OK":
            ms = r["avg_ms"]
            pct = (fastest_ms / ms) * 100.0
            filled = max(1, int(round((pct / 100.0) * bar_w)))
            empty = bar_w - filled

            if i == 0:
                color = C_GREEN
                badge = f" {C_GREEN}[TERCEPAT]{C_RESET}"
            elif pct >= 85.0:
                color = C_CYAN
                badge = ""
            else:
                color = C_YELLOW
                badge = ""

            bar_str = f"{color}{'█' * filled}{C_DIM}{'░' * empty}{C_RESET}"
            print(f"\n{C_BOLD}#{i+1} {short_name}{C_RESET}{badge}")
            print(f" {bar_str} {C_BOLD}{pct:5.1f}%{C_RESET} ({ms:.2f} ms)")
            print(f" {C_DIM}Min-Max: {r['min_ms']:.2f}-{r['max_ms']:.2f} ms • VK {r['vk']} ({r['ext']} ext){C_RESET}")
        else:
            print(f"\n{C_BOLD}#{i+1} {short_name}{C_RESET}")
            print(f" {C_RED}{'▒' * bar_w} {r['status']}{C_RESET}")

    print("\n" + "="*min(term_w, 60))

def run_benchmark(drv_dir):
    zips = get_zips(drv_dir)
    if not zips:
        print(f"Tidak ada file .zip di {drv_dir}")
        sys.exit(1)

    clear()
    print(f"Folder terpilih : {drv_dir}")
    print(f"Total driver    : {len(zips)} file .zip ({NUM_RUNS}x test/driver)\n")
    for i, z in enumerate(zips, 1):
        print(f" {i}. {z}")

    confirm = input("\nTekan [Enter] untuk mulai, atau [B] ganti folder: ").strip().lower()
    if confirm == "b":
        return False

    if os.path.exists(TMP_DIR):
        shutil.rmtree(TMP_DIR)
    os.makedirs(TMP_DIR, exist_ok=True)

    drivers = []
    gpu_name = "Mali-G68 (PanVK)"

    print("\n[1/2] Mengekstrak & validasi awal...")
    for idx, zname in enumerate(zips):
        zpath = os.path.join(drv_dir, zname)
        sub_tmp = os.path.join(TMP_DIR, f"d_{idx}")
        os.makedirs(sub_tmp, exist_ok=True)

        so_path = None
        try:
            with zipfile.ZipFile(zpath, 'r') as zf:
                for member in zf.namelist():
                    if member.endswith(".so"):
                        zf.extract(member, sub_tmp)
                        so_path = os.path.join(sub_tmp, member)
                        break
        except zipfile.BadZipFile:
            print(f" - {zname}: {C_RED}ZipError{C_RESET}")
            drivers.append({"name": zname, "status": "ZipError", "so": None, "times": []})
            continue
        except Exception as e:
            err_name = type(e).__name__
            print(f" - {zname}: {C_RED}{err_name}{C_RESET}")
            drivers.append({"name": zname, "status": err_name, "so": None, "times": []})
            continue

        if not so_path:
            print(f" - {zname}: {C_RED}NoLibraryError{C_RESET}")
            drivers.append({"name": zname, "status": "NoLibraryError", "so": None, "times": []})
            continue

        os.chmod(so_path, 0o755)
        ok, res = run_single_pass(so_path)
        if ok:
            vk_ver, exts, ms_val, dev_name = res
            if dev_name:
                gpu_name = dev_name
            print(f" - {zname}: {C_GREEN}OK{C_RESET} ({ms_val:.2f} ms)")
            drivers.append({
                "name": zname, "status": "OK", "so": so_path,
                "vk": vk_ver, "ext": exts, "times": [ms_val]
            })
        else:
            print(f" - {zname}: {C_RED}{res}{C_RESET}")
            drivers.append({"name": zname, "status": res, "so": None, "times": []})

    valid_drivers = [d for d in drivers if d["status"] == "OK"]
    if valid_drivers:
        print(f"\n[2/2] Menjalankan putaran 2 sampai {NUM_RUNS} (rata-rata)...")
        for r_idx in range(2, NUM_RUNS + 1):
            print(f" Putaran {r_idx:2d}/{NUM_RUNS} ...", end=" ", flush=True)
            for d in valid_drivers:
                if d["status"] != "OK":
                    continue
                time.sleep(0.15)
                ok, res = run_single_pass(d["so"])
                if ok:
                    d["times"].append(res[2])
                else:
                    d["status"] = res
            print(f"{C_GREEN}Selesai{C_RESET}")

    results = []
    for d in drivers:
        if d["status"] == "OK" and d["times"]:
            t_list = d["times"]
            avg_ms = sum(t_list) / len(t_list)
            results.append({
                "name": d["name"],
                "status": "OK",
                "vk": d["vk"],
                "ext": d["ext"],
                "avg_ms": avg_ms,
                "min_ms": min(t_list),
                "max_ms": max(t_list),
            })
        else:
            results.append({
                "name": d["name"],
                "status": d["status"],
                "vk": "-",
                "ext": "-",
                "avg_ms": 999999.0,
                "min_ms": 0.0,
                "max_ms": 0.0,
            })

    results.sort(key=lambda x: x["avg_ms"])
    render_terminal_chart(results, gpu_name)
    saved_svg = export_svg_chart(results, gpu_name, SVG_OUT)
    print(f"Grafik gambar tersimpan di:\n{C_CYAN}{saved_svg}{C_RESET}\n")
    return True

if __name__ == "__main__":
    if len(sys.argv) >= 2:
        run_benchmark(sys.argv[1])
    else:
        while True:
            selected = show_folder_dialog()
            if run_benchmark(selected):
                break
