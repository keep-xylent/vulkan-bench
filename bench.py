import os, sys, time, zipfile, shutil, subprocess, html, signal, webbrowser

IS_WIN = (os.name == "nt")
IS_TERMUX = os.path.exists("/data/data/com.termux") or os.environ.get("PREFIX", "").startswith("/data/data/com.termux")

if IS_WIN:
    os.system("")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TERMUX_WORK = os.path.expanduser("~/drv_bench")
LOCAL_TMP = os.path.join(TERMUX_WORK if IS_TERMUX else BASE_DIR, ".bench_tmp")

REMOTE_DIR = "/data/local/tmp/drv_bench"
REMOTE_BIN = f"{REMOTE_DIR}/vk_bench"
REMOTE_SPV = f"{REMOTE_DIR}/bench.spv"
NUM_RUNS = 10

C_RESET  = "\033[0m"
C_BOLD   = "\033[1m"
C_DIM    = "\033[2m"
C_GREEN  = "\033[92m"
C_CYAN   = "\033[96m"
C_YELLOW = "\033[93m"
C_RED    = "\033[91m"

def clear():
    os.system("cls" if IS_WIN else "clear")

def find_adb():
    adb = shutil.which("adb")
    if adb:
        return adb
    if IS_WIN:
        candidates = [
            r"C:\IQBAL\platform_tools\adb.exe",
            r"C:\platform-tools\adb.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe"),
        ]
        for c in candidates:
            if os.path.isfile(c):
                return c
    return None

ADB_BIN = None if IS_TERMUX else find_adb()

def adb_cmd(args, timeout=25):
    return subprocess.run(
        [ADB_BIN] + args,
        capture_output=True, text=True, timeout=timeout
    )

def setup_termux_local():
    os.makedirs(TERMUX_WORK, exist_ok=True)
    bin_dst = os.path.join(TERMUX_WORK, "vk_bench")
    spv_dst = os.path.join(TERMUX_WORK, "bench.spv")

    for d in [TERMUX_WORK, BASE_DIR, "/sdcard/Download"]:
        b_src = os.path.join(d, "vk_bench")
        s_src = os.path.join(d, "bench.spv")
        if not os.path.isfile(bin_dst) and os.path.isfile(b_src):
            shutil.copy2(b_src, bin_dst)
        if not os.path.isfile(spv_dst) and os.path.isfile(s_src):
            shutil.copy2(s_src, spv_dst)

    if not os.path.isfile(bin_dst) or not os.path.isfile(spv_dst):
        print(f"{C_RED}Engine vk_bench atau bench.spv belum ditemukan di Termux!{C_RESET}")
        print(f"Pastikan sudah di-compile di {C_CYAN}~/drv_bench/{C_RESET}")
        sys.exit(1)

    os.chmod(bin_dst, 0o755)
    model = subprocess.run(["getprop", "ro.product.model"], capture_output=True, text=True).stdout.strip() or "Android Device"
    ver = subprocess.run(["getprop", "ro.build.version.release"], capture_output=True, text=True).stdout.strip()
    return {
        "mode": "LOCAL",
        "label": f"{model} (Android {ver} • Termux Lokal)",
        "bin": bin_dst,
        "spv": spv_dst,
    }

def setup_pc_adb():
    if not ADB_BIN:
        print(f"{C_RED}ADB tidak ditemukan! Pastikan platform-tools terpasang atau ada di PATH.{C_RESET}")
        sys.exit(1)

    res = adb_cmd(["devices"])
    lines = [l.strip() for l in res.stdout.splitlines()[1:] if l.strip()]
    devices = [l.split("\t") for l in lines if "\t" in l]

    if not devices:
        print(f"{C_RED}Tidak ada HP terdeteksi via ADB. Aktifkan USB Debugging lalu sambungkan kabel.{C_RESET}")
        sys.exit(1)

    serial, state = devices[0][0], devices[0][1]
    if state != "device":
        print(f"{C_RED}Status perangkat ({serial}): {state}. Izinkan RSA fingerprint di layar HP.{C_RESET}")
        sys.exit(1)

    model = adb_cmd(["shell", "getprop ro.product.model"]).stdout.strip() or serial
    ver = adb_cmd(["shell", "getprop ro.build.version.release"]).stdout.strip()

    adb_cmd(["shell", f"mkdir -p {REMOTE_DIR}"])
    chk = adb_cmd(["shell", f"[ -x {REMOTE_BIN} ] && [ -f {REMOTE_SPV} ] && echo READY"]).stdout.strip()

    if chk != "READY":
        sd_chk = adb_cmd(["shell", "[ -f /sdcard/Download/vk_bench ] && [ -f /sdcard/Download/bench.spv ] && echo FOUND"]).stdout.strip()
        if sd_chk == "FOUND":
            adb_cmd(["shell", f"cp /sdcard/Download/vk_bench {REMOTE_BIN} && cp /sdcard/Download/bench.spv {REMOTE_SPV} && chmod 755 {REMOTE_BIN}"])
        elif os.path.isfile(os.path.join(BASE_DIR, "vk_bench")) and os.path.isfile(os.path.join(BASE_DIR, "bench.spv")):
            adb_cmd(["push", os.path.join(BASE_DIR, "vk_bench"), REMOTE_BIN])
            adb_cmd(["push", os.path.join(BASE_DIR, "bench.spv"), REMOTE_SPV])
            adb_cmd(["shell", f"chmod 755 {REMOTE_BIN}"])
        else:
            print(f"{C_RED}Engine vk_bench & bench.spv belum ditemukan di HP!{C_RESET}")
            print("Jalankan perintah ini di Termux HP terlebih dahulu:")
            print(f"{C_CYAN}  cp ~/drv_bench/vk_bench ~/drv_bench/bench.spv /sdcard/Download/{C_RESET}")
            sys.exit(1)

    return {
        "mode": "ADB",
        "label": f"{model} (Android {ver} • via ADB)",
        "bin": REMOTE_BIN,
        "spv": REMOTE_SPV,
    }

def get_driver_files(folder):
    try:
        return sorted([
            f for f in os.listdir(folder)
            if f.lower().endswith((".zip", ".so")) and os.path.isfile(os.path.join(folder, f))
        ])
    except Exception:
        return []

def get_scan_roots():
    if IS_TERMUX:
        roots = ["/sdcard", TERMUX_WORK]
    else:
        roots = [
            os.getcwd(),
            os.path.join(os.path.expanduser("~"), "Downloads"),
            os.path.join(os.path.expanduser("~"), "Desktop"),
        ]
    return [os.path.abspath(r) for r in roots if os.path.isdir(r)]

def scan_driver_folders(max_depth=3):
    found = []
    seen = set()
    skip_dirs = {".bench_tmp", "tmp", "node_modules", "__pycache__", "$RECYCLE.BIN", "System Volume Information"}

    for base_dir in get_scan_roots():
        base_depth = base_dir.rstrip(os.sep).count(os.sep)
        for root, dirs, files in os.walk(base_dir):
            curr_depth = root.rstrip(os.sep).count(os.sep) - base_depth
            dirs[:] = sorted([
                d for d in dirs
                if not d.startswith(".")
                and d not in skip_dirs
                and not (root == "/sdcard" and d == "Android")
            ])
            if curr_depth >= max_depth:
                dirs[:] = []
            count = sum(1 for f in files if f.lower().endswith((".zip", ".so")))
            if count > 0 and root not in seen:
                seen.add(root)
                found.append((root, count))
    return found

def gui_folder_picker():
    if IS_TERMUX:
        return None
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        chosen = filedialog.askdirectory(title="Pilih Folder Driver Vulkan (.zip / .so)")
        root.destroy()
        return chosen if chosen else None
    except Exception:
        return None

def folder_browser(start_dir):
    curr = os.path.abspath(start_dir)
    while True:
        clear()
        items = get_driver_files(curr)
        try:
            subdirs = sorted([
                d for d in os.listdir(curr)
                if os.path.isdir(os.path.join(curr, d)) and not d.startswith(".")
            ])
        except PermissionError:
            subdirs = []

        w = 48 if IS_TERMUX else 56
        print("+" + "-"*w + "+")
        print(f"| {'BROWSER FOLDER':^{w-2}} |")
        print("+" + "-"*w + "+")
        disp_path = curr if len(curr) <= (w - 11) else "..." + curr[-(w - 14):]
        print(f" Lokasi : {disp_path}")
        print(f" File   : {len(items)} file driver (.zip/.so)")
        print("-"*(w + 2))
        print(" [0]  >> PILIH FOLDER INI <<")
        parent = os.path.dirname(curr)
        if parent and parent != curr:
            print(" [..] Kembali ke folder sebelumnya")
        for idx, d in enumerate(subdirs, 1):
            print(f" [{idx}]  {d}/")
        print("-"*(w + 2))
        print(" [Q]  Keluar")
        print("+" + "-"*w + "+")

        choice = input("\nPilih nomor folder / aksi: ").strip().lower()
        if choice == "q":
            sys.exit(0)
        elif choice == "0":
            if len(items) == 0:
                input("Folder ini kosong (0 file driver)! Tekan Enter...")
            else:
                return curr
        elif choice == ".." and parent and parent != curr:
            curr = parent
        elif choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(subdirs):
                curr = os.path.join(curr, subdirs[idx - 1])

def show_folder_dialog(ctx):
    while True:
        clear()
        print("Memindai folder berisi driver...")
        folders = scan_driver_folders()
        clear()

        w = 48 if IS_TERMUX else 56
        path_w = w - 16
        print("+" + "-"*w + "+")
        print(f"| {'BENCHMARK DRIVER VULKAN':^{w-2}} |")
        print("+" + "-"*w + "+")
        print(f" Mode : {C_GREEN}{ctx['label']}{C_RESET}\n")

        if folders:
            print(" Folder terdeteksi memiliki driver:\n")
            for idx, (path, count) in enumerate(folders, 1):
                short_p = path if len(path) <= path_w else "..." + path[-(path_w - 3):]
                print(f" [{idx}] {short_p:<{path_w}} ({count} file)")
        else:
            print(" Tidak ada folder driver terdeteksi otomatis.")

        print("\n" + "-"*(w + 2))
        if not IS_TERMUX:
            print(" [G] Buka Dialog Folder GUI (File Explorer)")
        print(" [B] Jelajahi folder lewat terminal")
        print(" [Q] Keluar")
        print("+" + "-"*w + "+")

        choice = input("\nMasukkan pilihan: ").strip().lower()
        if choice == "q":
            sys.exit(0)
        elif choice == "g" and not IS_TERMUX:
            picked = gui_folder_picker()
            if picked:
                if get_driver_files(picked):
                    return picked
                input("Folder yang dipilih tidak memiliki file .zip/.so! Tekan Enter...")
        elif choice == "b":
            if IS_TERMUX:
                start = "/sdcard/Download" if os.path.exists("/sdcard/Download") else "/sdcard"
            else:
                dl = os.path.join(os.path.expanduser("~"), "Downloads")
                start = dl if os.path.isdir(dl) else os.getcwd()
            return folder_browser(start)
        elif choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(folders):
                return folders[idx - 1][0]

def map_exception(returncode):
    sig_num = None
    if returncode < 0:
        sig_num = -returncode
    elif returncode > 128:
        sig_num = returncode - 128

    if sig_num is not None:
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

def run_bench_pass(ctx, target_so):
    try:
        if ctx["mode"] == "LOCAL":
            proc = subprocess.run(
                [ctx["bin"], target_so, ctx["spv"]],
                capture_output=True, text=True, timeout=15
            )
        else:
            proc = adb_cmd(["shell", f"{ctx['bin']} {target_so} {ctx['spv']}"], timeout=20)

        out = proc.stdout.strip()
        if proc.returncode == 0 and out.startswith("OK|"):
            _, vk_ver, exts, avg_ms, dev_name = out.split("|", 4)
            return True, (vk_ver, exts, float(avg_ms), dev_name.strip())
        return False, map_exception(proc.returncode)
    except subprocess.TimeoutExpired:
        return False, "TimeoutError"
    except Exception as e:
        return False, type(e).__name__

def extract_so(zip_path, dest_dir):
    with zipfile.ZipFile(zip_path, 'r') as zf:
        so_members = [m for m in zf.namelist() if m.lower().endswith(".so") and not m.endswith("/")]
        if not so_members:
            return None
        arm64 = [m for m in so_members if any(k in m.lower() for k in ("arm64", "aarch64", "64"))]
        non_32 = [m for m in so_members if not any(k in m.lower() for k in ("armeabi", "v7a", "x86"))]
        target = arm64[0] if arm64 else (non_32[0] if non_32 else so_members[0])
        zf.extract(target, dest_dir)
        return os.path.join(dest_dir, target)

def export_svg_chart(results, gpu_name, device_label, out_path):
    valid = [r for r in results if r["status"] == "OK"]
    fastest_ms = valid[0]["avg_ms"] if valid else 1.0

    width = 820
    row_h = 66
    header_h = 98
    footer_h = 45
    height = header_h + max(len(results), 1) * row_h + footer_h

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect width="100%" height="100%" fill="#121417"/>',
        f'<rect x="16" y="16" width="{width-32}" height="{height-32}" rx="4" fill="#1a1d22" stroke="#2a2f38" stroke-width="1"/>',
        f'<text x="34" y="48" fill="#f3f4f6" font-family="monospace" font-size="18" font-weight="bold">BENCHMARK DRIVER VULKAN ({NUM_RUNS}X TEST)</text>',
        f'<text x="34" y="70" fill="#9ca3af" font-family="monospace" font-size="12">Target: {html.escape(device_label)} | GPU: {html.escape(gpu_name)}</text>',
        f'<line x1="34" y1="86" x2="{width-34}" y2="86" stroke="#2a2f38" stroke-width="1"/>'
    ]

    bar_max_w = 410
    for i, r in enumerate(results):
        y = header_h + i * row_h + 12
        clean_name = html.escape(r["name"])
        if len(clean_name) > 64:
            clean_name = clean_name[:61] + "..."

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
    lines.append(f'<text x="34" y="{fy}" fill="#6b7280" font-family="monospace" font-size="11">* Rata-rata {NUM_RUNS} putaran round-robin di GPU HP. Batang lebih panjang = lebih cepat.</text>')
    lines.append('</svg>')

    try:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        return out_path
    except Exception:
        fallback = os.path.join("/sdcard/Download" if IS_TERMUX else BASE_DIR, "benchmark_driver.svg")
        with open(fallback, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        return fallback

def render_terminal_chart(results, gpu_name, device_label):
    term_w = shutil.get_terminal_size((50, 24)).columns
    bar_w = max(14, min(30, term_w - 22))

    valid = [r for r in results if r["status"] == "OK"]
    fastest_ms = valid[0]["avg_ms"] if valid else 1.0

    print("\n" + "="*min(term_w, 64))
    print(f"{C_BOLD}GRAFIK BENCHMARK ({NUM_RUNS}X RATA-RATA){C_RESET}")
    print(f"{C_DIM}{device_label} • GPU: {gpu_name}{C_RESET}")
    print("="*min(term_w, 64))

    for i, r in enumerate(results):
        short_name = r["name"]
        max_name_len = max(25, min(term_w - 4, 58))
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

    print("\n" + "="*min(term_w, 64))

def run_benchmark(drv_dir, ctx):
    files = get_driver_files(drv_dir)
    if not files:
        print(f"Tidak ada file driver (.zip/.so) di {drv_dir}")
        sys.exit(1)

    clear()
    print(f"Mode          : {ctx['label']}")
    print(f"Folder Driver : {drv_dir}")
    print(f"Total Driver  : {len(files)} file ({NUM_RUNS}x putaran/driver)\n")
    for i, f in enumerate(files, 1):
        print(f" {i}. {f}")

    confirm = input("\nTekan [Enter] untuk mulai benchmark, atau [B] ganti folder: ").strip().lower()
    if confirm == "b":
        return False

    if os.path.exists(LOCAL_TMP):
        shutil.rmtree(LOCAL_TMP, ignore_errors=True)
    os.makedirs(LOCAL_TMP, exist_ok=True)
    if ctx["mode"] == "ADB":
        adb_cmd(["shell", f"rm -f {REMOTE_DIR}/drv_*.so"])

    drivers = []
    gpu_name = "Detected GPU"

    step1_msg = "[1/2] Mengekstrak & validasi awal..." if ctx["mode"] == "LOCAL" else "[1/2] Mengunggah driver ke HP & validasi awal..."
    print(f"\n{step1_msg}")

    for idx, fname in enumerate(files):
        label = os.path.splitext(fname)[0]
        fpath = os.path.join(drv_dir, fname)
        local_so = fpath

        if fname.lower().endswith(".zip"):
            sub_dir = os.path.join(LOCAL_TMP, f"d_{idx}")
            os.makedirs(sub_dir, exist_ok=True)
            try:
                local_so = extract_so(fpath, sub_dir)
            except zipfile.BadZipFile:
                print(f" - {label}: {C_RED}ZipError{C_RESET}")
                drivers.append({"name": label, "status": "ZipError", "target_so": None, "times": []})
                continue
            except Exception as e:
                err_name = type(e).__name__
                print(f" - {label}: {C_RED}{err_name}{C_RESET}")
                drivers.append({"name": label, "status": err_name, "target_so": None, "times": []})
                continue

            if not local_so:
                print(f" - {label}: {C_RED}NoLibraryError{C_RESET}")
                drivers.append({"name": label, "status": "NoLibraryError", "target_so": None, "times": []})
                continue
        elif ctx["mode"] == "LOCAL" and fpath.startswith("/sdcard"):
            sub_dir = os.path.join(LOCAL_TMP, f"d_{idx}")
            os.makedirs(sub_dir, exist_ok=True)
            local_so = os.path.join(sub_dir, fname)
            shutil.copy2(fpath, local_so)

        if ctx["mode"] == "LOCAL":
            os.chmod(local_so, 0o755)
            target_so = local_so
        else:
            target_so = f"{REMOTE_DIR}/drv_{idx}.so"
            push_res = adb_cmd(["push", local_so, target_so], timeout=30)
            if push_res.returncode != 0:
                print(f" - {label}: {C_RED}AdbPushError{C_RESET}")
                drivers.append({"name": label, "status": "AdbPushError", "target_so": None, "times": []})
                continue
            adb_cmd(["shell", f"chmod 755 {target_so}"])

        ok, res = run_bench_pass(ctx, target_so)
        if ok:
            vk_ver, exts, ms_val, dev_name = res
            if dev_name:
                gpu_name = dev_name
            print(f" - {label}: {C_GREEN}OK{C_RESET} ({ms_val:.2f} ms)")
            drivers.append({
                "name": label, "status": "OK", "target_so": target_so,
                "vk": vk_ver, "ext": exts, "times": [ms_val]
            })
        else:
            print(f" - {label}: {C_RED}{res}{C_RESET}")
            drivers.append({"name": label, "status": res, "target_so": None, "times": []})

    valid_drivers = [d for d in drivers if d["status"] == "OK"]
    if valid_drivers:
        print(f"\n[2/2] Menjalankan putaran 2 sampai {NUM_RUNS} (round-robin)...")
        for r_idx in range(2, NUM_RUNS + 1):
            print(f" Putaran {r_idx:2d}/{NUM_RUNS} ...", end=" ", flush=True)
            for d in valid_drivers:
                if d["status"] != "OK":
                    continue
                time.sleep(0.2)
                ok, res = run_bench_pass(ctx, d["target_so"])
                if ok:
                    d["times"].append(res[2])
                else:
                    d["status"] = res
            print(f"{C_GREEN}Selesai{C_RESET}")

    shutil.rmtree(LOCAL_TMP, ignore_errors=True)
    if ctx["mode"] == "ADB":
        adb_cmd(["shell", f"rm -f {REMOTE_DIR}/drv_*.so"])

    results = []
    for d in drivers:
        if d["status"] == "OK" and d["times"]:
            t_list = d["times"]
            results.append({
                "name": d["name"],
                "status": "OK",
                "vk": d["vk"],
                "ext": d["ext"],
                "avg_ms": sum(t_list) / len(t_list),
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
    render_terminal_chart(results, gpu_name, ctx["label"])

    svg_path = export_svg_chart(results, gpu_name, ctx["label"], os.path.join(drv_dir, "benchmark_driver.svg"))
    print(f"Grafik SVG tersimpan di:\n{C_CYAN}{svg_path}{C_RESET}\n")
    if not IS_TERMUX:
        try:
            webbrowser.open(f"file://{os.path.abspath(svg_path)}")
        except Exception:
            pass
    return True

if __name__ == "__main__":
    ctx = setup_termux_local() if IS_TERMUX else setup_pc_adb()
    if len(sys.argv) >= 2:
        run_benchmark(sys.argv[1], ctx)
    else:
        while True:
            selected = show_folder_dialog(ctx)
            if run_benchmark(selected, ctx):
                break
