import os, sys, time, zipfile, shutil, subprocess, html, signal, webbrowser, platform, math

IS_WIN = (os.name == "nt")
IS_TERMUX = (
    os.path.exists("/data/data/com.termux")
    or os.environ.get("PREFIX", "").startswith("/data/data/com.termux")
    or bool(os.environ.get("TERMUX_VERSION"))
)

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

def _sdk_roots():
    roots = [
        os.environ.get("ANDROID_HOME"),
        os.environ.get("ANDROID_SDK_ROOT"),
    ]
    if IS_WIN:
        roots.extend([
            r"C:\AndroidSDK",
            os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk"),
        ])
    else:
        roots.extend([
            os.path.expanduser("~/Android/Sdk"),
            "/opt/android-sdk",
        ])
    return [r for r in roots if r and os.path.isdir(r)]

def find_adb():
    adb = shutil.which("adb")
    if adb:
        return adb
    exe = "adb.exe" if IS_WIN else "adb"
    candidates = [os.path.join(r, "platform-tools", exe) for r in _sdk_roots()]
    if IS_WIN:
        candidates.extend([
            r"C:\IQBAL\platform_tools\adb.exe",
            r"C:\platform-tools\adb.exe",
        ])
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
        src_c = next((os.path.join(d, "vk_bench.c") for d in [BASE_DIR, TERMUX_WORK] if os.path.isfile(os.path.join(d, "vk_bench.c"))), None)
        src_comp = next((os.path.join(d, "bench.comp") for d in [BASE_DIR, TERMUX_WORK] if os.path.isfile(os.path.join(d, "bench.comp"))), None)
        clang_bin = shutil.which("clang")
        glslc_bin = shutil.which("glslc")
        if src_c and src_comp and clang_bin and glslc_bin:
            print("Mengompilasi engine vk_bench & bench.spv di Termux...")
            c_res = subprocess.run([clang_bin, "-O2", src_c, "-o", bin_dst, "-ldl"], capture_output=True, text=True)
            s_res = subprocess.run([glslc_bin, src_comp, "-o", spv_dst], capture_output=True, text=True)
            if c_res.returncode != 0 or s_res.returncode != 0:
                print(f"{C_RED}Gagal mengompilasi engine di Termux.{C_RESET}")
                sys.exit(1)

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

def _find_ndk_dir():
    for env_key in ("ANDROID_NDK_HOME", "ANDROID_NDK_ROOT", "NDK_HOME"):
        val = os.environ.get(env_key)
        if val and os.path.isdir(val):
            return val
    for root in _sdk_roots():
        ndk_parent = os.path.join(root, "ndk")
        if os.path.isdir(ndk_parent):
            vers = sorted(
                [d for d in os.listdir(ndk_parent) if os.path.isdir(os.path.join(ndk_parent, d))],
                reverse=True,
            )
            for v in vers:
                return os.path.join(ndk_parent, v)
        bundle = os.path.join(root, "ndk-bundle")
        if os.path.isdir(bundle):
            return bundle
    return None

def _compile_engine_ndk(abi, out_bin, out_spv):
    src_c = os.path.join(BASE_DIR, "vk_bench.c")
    src_comp = os.path.join(BASE_DIR, "bench.comp")
    ndk_dir = _find_ndk_dir()
    if not (ndk_dir and os.path.isfile(src_c) and os.path.isfile(src_comp)):
        return False

    prebuilt_dir = os.path.join(ndk_dir, "toolchains", "llvm", "prebuilt")
    if not os.path.isdir(prebuilt_dir):
        return False
    hosts = [d for d in os.listdir(prebuilt_dir) if os.path.isdir(os.path.join(prebuilt_dir, d))]
    if not hosts:
        return False
    host = hosts[0]

    triple_map = {
        "arm64-v8a": "aarch64-linux-android",
        "armeabi-v7a": "armv7a-linux-androideabi",
        "x86_64": "x86_64-linux-android",
        "x86": "i686-linux-android",
    }
    triple = triple_map.get(abi, "aarch64-linux-android")
    llvm_bin = os.path.join(prebuilt_dir, host, "bin")
    suffix = ".cmd" if IS_WIN else ""
    compilers = []
    if os.path.isdir(llvm_bin):
        for fname in os.listdir(llvm_bin):
            if fname.startswith(triple) and fname.endswith(f"-clang{suffix}"):
                api_part = fname[len(triple):-len(f"-clang{suffix}")]
                if api_part.isdigit():
                    compilers.append((int(api_part), os.path.join(llvm_bin, fname)))
    if not compilers:
        return False
    compilers.sort()
    clang_bin = next((p for api, p in compilers if api >= 24), compilers[0][1])

    glslc_name = "glslc.exe" if IS_WIN else "glslc"
    glslc_bin = os.path.join(ndk_dir, "shader-tools", host, glslc_name)
    if not os.path.isfile(glslc_bin):
        glslc_bin = shutil.which("glslc")
    if not glslc_bin:
        return False

    c_res = subprocess.run([clang_bin, "-O2", src_c, "-o", out_bin, "-ldl"], capture_output=True, text=True)
    s_res = subprocess.run([glslc_bin, src_comp, "-o", out_spv], capture_output=True, text=True)
    return c_res.returncode == 0 and s_res.returncode == 0

ANDROID_USB_VIDS = {
    "18D1", "04E8", "2717", "22D9", "2A70", "2D95", "12D1",
    "22B8", "0B05", "0FCE", "0E8D", "05C6", "1004", "3619", "19D2",
}
ANDROID_USB_HINTS = (
    "android", "mtp", "adb", "xiaomi", "redmi", "poco",
    "samsung", "galaxy", "pixel", "oppo", "vivo", "oneplus", "realme",
)

def _has_connected_android_usb():
    if IS_WIN:
        try:
            import winreg
            for svc in ("WUDFRd", "WinUSB", "usbccgp", "WpdUsb"):
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Services\{svc}\Enum") as k:
                        cnt = winreg.QueryValueEx(k, "Count")[0]
                        insts = [winreg.QueryValueEx(k, str(i))[0] for i in range(cnt)]
                except OSError:
                    continue
                for inst in insts:
                    if not isinstance(inst, str):
                        continue
                    upper_inst = inst.upper()
                    if upper_inst.startswith("ROOT\\") or "USBSTOR" in upper_inst or "SYNTHETIC" in upper_inst:
                        continue
                    if any(f"VID_{vid}" in upper_inst for vid in ANDROID_USB_VIDS):
                        return True
                    try:
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Enum\{inst}") as dk:
                            for val_name in ("Class", "FriendlyName", "DeviceDesc"):
                                try:
                                    val = str(winreg.QueryValueEx(dk, val_name)[0]).lower()
                                    if (val == "wpd" and "usb#" in upper_inst.lower()) or any(h in val for h in ANDROID_USB_HINTS):
                                        return True
                                except OSError:
                                    pass
                    except OSError:
                        pass
        except Exception:
            pass
        return False

    usb_root = "/sys/bus/usb/devices"
    if os.path.isdir(usb_root):
        try:
            for dev in os.listdir(usb_root):
                dev_dir = os.path.join(usb_root, dev)
                vid_file = os.path.join(dev_dir, "idVendor")
                if not os.path.isfile(vid_file):
                    continue
                try:
                    with open(vid_file, "r", encoding="utf-8", errors="ignore") as f:
                        vid = f.read().strip().upper()
                    if vid in ANDROID_USB_VIDS:
                        return True
                    for attr in ("product", "manufacturer"):
                        p = os.path.join(dev_dir, attr)
                        if os.path.isfile(p):
                            with open(p, "r", encoding="utf-8", errors="ignore") as f:
                                txt = f.read().strip().lower()
                            if any(h in txt for h in ANDROID_USB_HINTS):
                                return True
                except OSError:
                    continue
        except OSError:
            pass
    return False

def _provision_pc_engine(abi):
    adb_cmd(["shell", f"mkdir -p {REMOTE_DIR}"])
    ready_cmd = f"[ -x {REMOTE_BIN} ] && [ -f {REMOTE_SPV} ] && echo READY"
    chk = adb_cmd(["shell", ready_cmd]).stdout.strip()

    if chk != "READY":
        local_bin = os.path.join(BASE_DIR, "vk_bench")
        local_spv = os.path.join(BASE_DIR, "bench.spv")
        if os.path.isfile(local_bin) and os.path.isfile(local_spv):
            adb_cmd(["push", local_bin, REMOTE_BIN])
            adb_cmd(["push", local_spv, REMOTE_SPV])
            adb_cmd(["shell", f"chmod 755 {REMOTE_BIN}"])
        else:
            sd_chk = adb_cmd(["shell", "[ -f /sdcard/Download/vk_bench ] && [ -f /sdcard/Download/bench.spv ] && echo FOUND"]).stdout.strip()
            if sd_chk == "FOUND":
                adb_cmd(["shell", f"cp /sdcard/Download/vk_bench {REMOTE_BIN} && cp /sdcard/Download/bench.spv {REMOTE_SPV} && chmod 755 {REMOTE_BIN}"])
            else:
                tmx_chk = adb_cmd(["shell", "run-as com.termux test -f files/home/drv_bench/vk_bench && run-as com.termux test -f files/home/drv_bench/bench.spv && echo FOUND"]).stdout.strip()
                if tmx_chk == "FOUND":
                    adb_cmd(["shell", f"run-as com.termux cat files/home/drv_bench/vk_bench > {REMOTE_BIN} && run-as com.termux cat files/home/drv_bench/bench.spv > {REMOTE_SPV} && chmod 755 {REMOTE_BIN}"])
                elif _compile_engine_ndk(abi, local_bin, local_spv):
                    adb_cmd(["push", local_bin, REMOTE_BIN])
                    adb_cmd(["push", local_spv, REMOTE_SPV])
                    adb_cmd(["shell", f"chmod 755 {REMOTE_BIN}"])

        chk = adb_cmd(["shell", ready_cmd]).stdout.strip()
        if chk != "READY":
            clear_status()
            print(f"{C_RED}Engine vk_bench & bench.spv belum ditemukan di HP!{C_RESET}")
            print("Pastikan salah satu tersedia:")
            print(f" 1. Pasang Android NDK di PC agar {C_CYAN}vk_bench.c{C_RESET} ter-compile otomatis, atau")
            print(f" 2. Jalankan di Termux HP: {C_CYAN}cp ~/drv_bench/vk_bench ~/drv_bench/bench.spv /sdcard/Download/{C_RESET}")
            sys.exit(1)

def refresh_pc_adb(ctx=None, provision=False):
    res = adb_cmd(["devices"])
    lines = [l.strip() for l in res.stdout.splitlines()[1:] if l.strip()]
    devices = [l.split("\t") for l in lines if "\t" in l]

    if not devices:
        usb_connected = _has_connected_android_usb()
        state = "no_debug" if usb_connected else "waiting"
        label = "turn on usb debugging" if usb_connected else "waiting for device"
        info = {
            "mode": "ADB",
            "ready": False,
            "state": state,
            "adb_state": "usb_only" if usb_connected else None,
            "serial": None,
            "label": label,
            "bin": REMOTE_BIN,
            "spv": REMOTE_SPV,
        }
    else:
        serial, adb_state = devices[0][0], devices[0][1]
        if adb_state != "device":
            info = {
                "mode": "ADB",
                "ready": False,
                "state": "no_debug",
                "adb_state": adb_state,
                "serial": serial,
                "label": "turn on usb debugging",
                "bin": REMOTE_BIN,
                "spv": REMOTE_SPV,
            }
        else:
            if ctx and ctx.get("ready") and ctx.get("serial") == serial:
                info = dict(ctx)
            else:
                model = adb_cmd(["shell", "getprop ro.product.model"]).stdout.strip() or serial
                ver = adb_cmd(["shell", "getprop ro.build.version.release"]).stdout.strip()
                abi = adb_cmd(["shell", "getprop ro.product.cpu.abi"]).stdout.strip() or "arm64-v8a"
                info = {
                    "mode": "ADB",
                    "ready": True,
                    "state": "device",
                    "adb_state": "device",
                    "serial": serial,
                    "abi": abi,
                    "label": f"{model} (Android {ver} • via ADB)",
                    "bin": REMOTE_BIN,
                    "spv": REMOTE_SPV,
                }
            if provision:
                _provision_pc_engine(info.get("abi", "arm64-v8a"))

    if ctx is not None:
        ctx.clear()
        ctx.update(info)
        return ctx
    return info

def format_device_label(ctx):
    if ctx.get("ready", True):
        return f"{C_GREEN}{ctx['label']}{C_RESET}"
    color = C_RED if ctx.get("state") == "no_debug" else C_YELLOW
    return f"{color}{ctx['label']}{C_RESET}"

def setup_pc_adb():
    if not ADB_BIN:
        print(f"{C_RED}ADB tidak ditemukan! Pastikan platform-tools terpasang atau ada di PATH.{C_RESET}")
        sys.exit(1)
    return refresh_pc_adb(provision=True)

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

def scan_driver_folders(max_depth=3, roots=None, only_zip=False):
    found = []
    seen = set()
    skip_dirs = {
        ".bench_tmp", "tmp", "node_modules", "__pycache__",
        "$RECYCLE.BIN", "System Volume Information", "AppData", "venv", ".venv",
    }
    exts = (".zip",) if only_zip else (".zip", ".so")

    for base_dir in (roots if roots is not None else get_scan_roots()):
        base_dir = os.path.abspath(base_dir)
        if not os.path.isdir(base_dir):
            continue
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
            count = sum(1 for f in files if f.lower().endswith(exts))
            if count > 0 and root not in seen:
                seen.add(root)
                found.append((root, count))
    return found

def has_zip_files(folder):
    return any(f.lower().endswith(".zip") for f in get_driver_files(folder))

def prompt_pc_driver_folder(ctx, auto_check_cwd=True):
    cwd = os.getcwd()
    if auto_check_cwd and has_zip_files(cwd):
        return cwd

    detected = scan_driver_folders(max_depth=2, roots=[cwd], only_zip=True)
    if auto_check_cwd and len(detected) == 1:
        return detected[0][0]

    err_msg = ""
    while True:
        if ctx["mode"] == "ADB":
            refresh_pc_adb(ctx, provision=False)
        clear()
        w = 56
        print("+" + "-"*w + "+")
        print(f"| {'BENCHMARK DRIVER VULKAN':^{w-2}} |")
        print("+" + "-"*w + "+")
        print(f" Device : {format_device_label(ctx)}")
        print(f" Folder : {cwd}\n")
        if ctx["mode"] == "ADB" and ctx.get("state") == "no_debug":
            print(f" {C_YELLOW}Perangkat terhubung, turn on USB debugging (atau izinkan RSA).{C_RESET}\n")
        if detected:
            print(" Folder terdeteksi memiliki file .zip:\n")
            for idx, (path, count) in enumerate(detected, 1):
                rel = os.path.relpath(path, cwd)
                disp = "(folder saat ini)" if rel == "." else rel
                if len(disp) > 36:
                    disp = "..." + disp[-33:]
                print(f" [{idx}] {disp:<36} ({count} file)")
            print("\n Pilih nomor di atas, salin/tempel path folder lain,")
        else:
            if auto_check_cwd:
                print(" Tidak ada file .zip di folder saat ini maupun anak foldernya.")
            print(" Salin/tempel path folder berisi driver (.zip / .so),")
        print(" atau ketik [Q] untuk keluar.")
        print("+" + "-"*w + "+")
        if err_msg:
            print(f"\n {C_RED}{err_msg}{C_RESET}")

        prompt_txt = "\nPilih nomor / path folder driver: " if detected else "\nPath folder driver: "
        raw = input(prompt_txt).strip()
        if raw.lower() == "q":
            sys.exit(0)
        if detected and raw.isdigit():
            idx = int(raw)
            if 1 <= idx <= len(detected):
                return detected[idx - 1][0]
            err_msg = f"Nomor tidak valid: {raw}"
            continue
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ('"', "'"):
            raw = raw[1:-1].strip()
        if not raw:
            err_msg = "Path tidak boleh kosong."
            continue

        target = os.path.abspath(os.path.expanduser(raw))
        if not IS_WIN and not os.path.isdir(target) and "\\ " in raw:
            target = os.path.abspath(os.path.expanduser(raw.replace("\\ ", " ")))
        if not os.path.isdir(target):
            err_msg = f"Folder tidak ditemukan: {target}"
            continue
        if not get_driver_files(target):
            err_msg = f"Folder tidak memiliki file .zip/.so: {target}"
            continue
        return target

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
        print(f" Device : {C_GREEN}{ctx['label']}{C_RESET}\n")

        if folders:
            print(" Folder terdeteksi memiliki driver:\n")
            for idx, (path, count) in enumerate(folders, 1):
                short_p = path if len(path) <= path_w else "..." + path[-(path_w - 3):]
                print(f" [{idx}] {short_p:<{path_w}} ({count} file)")
        else:
            print(" Tidak ada folder driver terdeteksi otomatis.")

        print("\n" + "-"*(w + 2))
        print(" [B] Jelajahi folder lewat terminal")
        print(" [Q] Keluar")
        print("+" + "-"*w + "+")

        choice = input("\nMasukkan pilihan: ").strip().lower()
        if choice == "q":
            sys.exit(0)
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

ANDROID_SIGNALS = {
    4: "SIGILL", 5: "SIGTRAP", 6: "SIGABRT", 7: "SIGBUS", 8: "SIGFPE",
    9: "SIGKILL", 11: "SIGSEGV", 13: "SIGPIPE", 15: "SIGTERM", 31: "SIGSYS",
}

def map_exception(returncode):
    if returncode == 127:
        return "EngineMissingError"
    if returncode == 255:
        return "AdbTransportError"

    sig_num = None
    if returncode < 0:
        sig_num = -returncode
    elif 128 < returncode <= 192:
        sig_num = returncode - 128

    if sig_num is not None:
        sig_name = ANDROID_SIGNALS.get(sig_num)
        if not sig_name:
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

def _classify_adb_error(proc):
    combined = " | ".join(p.strip() for p in (proc.stderr, proc.stdout) if p and p.strip())
    low = combined.lower()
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
    return None, combined

ERROR_CAUSE_TAGS = {
    "DisconnectError": "adb_transport_lost",
    "AdbOfflineError": "adb_device_offline",
    "AdbUnauthorizedError": "adb_unauthorized",
    "AdbTransportError": "adb_protocol_error",
    "AdbPushError": "adb_push_failed",
    "EngineMissingError": "engine_not_found_or_not_exec",
    "LoadError": "dlopen_failed",
    "SymbolError": "missing_vk_icd_proc_addr",
    "InstanceError": "vk_create_instance_failed",
    "NoDeviceError": "no_vulkan_physical_device",
    "DeviceError": "vk_create_device_failed",
    "ShaderError": "spv_shader_load_failed",
    "PipelineError": "vk_create_compute_pipelines_failed",
    "QueueError": "vk_queue_submit_failed",
    "TimeoutError": "exec_timeout",
    "ZipError": "bad_zip_archive",
    "NoLibraryError": "no_so_in_zip",
    "ArgError": "invalid_args_or_truncated_adb_exit",
}

def error_cause_tag(status):
    if status.startswith("CrashError("):
        return "process_signal_crash"
    return ERROR_CAUSE_TAGS.get(status, "unclassified_error")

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
        err = proc.stderr.strip()
        if proc.returncode == 0 and out.startswith("OK|"):
            _, vk_ver, exts, avg_ms, dev_name = out.split("|", 4)
            return True, (vk_ver, exts, float(avg_ms), dev_name.strip())

        if ctx["mode"] == "ADB":
            adb_err, _ = _classify_adb_error(proc)
            if adb_err:
                return False, (adb_err, proc.returncode, err, out)

        return False, (map_exception(proc.returncode), proc.returncode, err, out)
    except subprocess.TimeoutExpired:
        return False, ("TimeoutError", None, "subprocess.TimeoutExpired", "")
    except Exception as e:
        return False, (type(e).__name__, None, str(e), "")

def extract_so(zip_path, dest_dir, with_meta=False):
    with zipfile.ZipFile(zip_path, 'r') as zf:
        so_members = [m for m in zf.namelist() if m.lower().endswith(".so") and not m.endswith("/")]
        if not so_members:
            return (None, None, []) if with_meta else None
        arm64 = [m for m in so_members if any(k in m.lower() for k in ("arm64", "aarch64", "64"))]
        non_32 = [m for m in so_members if not any(k in m.lower() for k in ("armeabi", "v7a", "x86"))]
        target = arm64[0] if arm64 else (non_32[0] if non_32 else so_members[0])
        zf.extract(target, dest_dir)
        out_path = os.path.join(dest_dir, target)
        return (out_path, target, so_members) if with_meta else out_path

def export_svg_chart(results, gpu_name, device_label, out_path):
    valid = [r for r in results if r["status"] == "OK"]
    fastest_ms = valid[0]["avg_ms"] if valid else 1.0

    width = 960
    row_h = 84
    header_h = 94
    footer_h = 42
    height = header_h + max(len(results), 1) * row_h + footer_h

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect width="100%" height="100%" fill="#121417"/>',
        f'<rect x="16" y="16" width="{width-32}" height="{height-32}" rx="6" fill="#1a1d22" stroke="#2a2f38" stroke-width="1"/>',
        f'<text x="34" y="46" fill="#f3f4f6" font-family="monospace" font-size="18" font-weight="bold">BENCHMARK DRIVER VULKAN</text>',
        f'<text x="34" y="68" fill="#9ca3af" font-family="monospace" font-size="12">Target: {html.escape(device_label)} | GPU: {html.escape(gpu_name)}</text>',
        f'<text x="590" y="68" fill="#9ca3af" font-family="monospace" font-size="11">GRAFIK TIAP ROUND (ms)</text>',
        f'<line x1="34" y1="84" x2="{width-34}" y2="84" stroke="#2a2f38" stroke-width="1"/>',
    ]

    bar_max_w = 320
    chart_x, chart_w, chart_h = 590, 336, 56
    px0, px1 = chart_x + 52, chart_x + chart_w - 12
    pw = px1 - px0

    for i, r in enumerate(results):
        y = header_h + i * row_h + 10
        clean_name = html.escape(r["name"])
        if len(clean_name) > 52:
            clean_name = clean_name[:49] + "..."

        if i > 0:
            lines.append(f'<line x1="34" y1="{y-10}" x2="{width-34}" y2="{y-10}" stroke="#232830" stroke-width="1"/>')

        lines.append(f'<text x="34" y="{y+15}" fill="#e5e7eb" font-family="monospace" font-size="13" font-weight="bold">#{i+1} {clean_name}</text>')

        if r["status"] == "OK":
            ms = r["avg_ms"]
            score_pct = (fastest_ms / ms) * 100.0
            bw = max(6, int((score_pct / 100.0) * bar_max_w))
            bar_color = "#22c55e" if i == 0 else ("#3b82f6" if score_pct >= 85 else "#eab308")
            lines.append(f'<rect x="34" y="{y+25}" width="{bar_max_w}" height="16" rx="3" fill="#121417"/>')
            lines.append(f'<rect x="34" y="{y+25}" width="{bw}" height="16" rx="3" fill="{bar_color}"/>')
            lines.append(f'<text x="{34 + bar_max_w + 12}" y="{y+37}" fill="#e5e7eb" font-family="monospace" font-size="12" font-weight="bold">{score_pct:5.1f}% | {ms:.2f} ms</text>')
            meta_txt = f"Min {r['min_ms']:.2f} ms  •  Max {r['max_ms']:.2f} ms  •  VK {r['vk']} ({r['ext']} ext)"
            lines.append(f'<text x="34" y="{y+58}" fill="#9ca3af" font-family="monospace" font-size="11">{meta_txt}</text>')

            cy = y + 8
            py0, py1 = cy + 9, cy + 41
            ph = py1 - py0
            lines.append(f'<rect x="{chart_x}" y="{cy}" width="{chart_w}" height="{chart_h}" rx="4" fill="#121417" stroke="#262b34" stroke-width="1"/>')

            times = r.get("times") or [ms]
            t_min = min(times)
            t_max = max(times)
            span = t_max - t_min
            lines.append(f'<text x="{chart_x + 6}" y="{py0 + 4}" fill="#6b7280" font-family="monospace" font-size="9">{t_max:.1f}</text>')
            lines.append(f'<text x="{chart_x + 6}" y="{py1 + 2}" fill="#6b7280" font-family="monospace" font-size="9">{t_min:.1f}</text>')

            avg_y = (py0 + ph * 0.5) if span <= 1e-6 else (py1 - ((ms - t_min) / span) * ph)
            lines.append(f'<line x1="{px0}" y1="{avg_y:.1f}" x2="{px1}" y2="{avg_y:.1f}" stroke="#374151" stroke-width="1" stroke-dasharray="3,3"/>')

            pts = []
            n_pts = len(times)
            for k, t_val in enumerate(times):
                x_pos = px0 if n_pts == 1 else px0 + (k / (n_pts - 1)) * pw
                y_pos = (py0 + ph * 0.5) if span <= 1e-6 else (py1 - ((t_val - t_min) / span) * ph)
                pts.append((x_pos, y_pos, t_val))

            if n_pts > 1:
                poly_pts = " ".join(f"{x:.1f},{yy:.1f}" for x, yy, _ in pts)
                area_pts = f"{pts[0][0]:.1f},{py1:.1f} {poly_pts} {pts[-1][0]:.1f},{py1:.1f}"
                lines.append(f'<polygon points="{area_pts}" fill="{bar_color}" fill-opacity="0.14"/>')
                lines.append(f'<polyline points="{poly_pts}" fill="none" stroke="{bar_color}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>')

            for k, (x_pos, y_pos, t_val) in enumerate(pts, 1):
                lines.append(
                    f'<circle cx="{x_pos:.1f}" cy="{y_pos:.1f}" r="2.6" fill="{bar_color}">'
                    f'<title>Round {k}: {t_val:.2f} ms</title></circle>'
                )

            lines.append(f'<text x="{px0}" y="{cy + 52}" fill="#6b7280" font-family="monospace" font-size="9">R1</text>')
            if n_pts > 1:
                lines.append(f'<text x="{px1}" y="{cy + 52}" text-anchor="end" fill="#6b7280" font-family="monospace" font-size="9">R{n_pts}</text>')
        else:
            lines.append(f'<rect x="34" y="{y+25}" width="{bar_max_w}" height="16" rx="3" fill="#2a1619"/>')
            lines.append(f'<text x="42" y="{y+37}" fill="#f87171" font-family="monospace" font-size="11.5">Exception: {html.escape(r["status"])}</text>')
            lines.append(f'<rect x="{chart_x}" y="{y+8}" width="{chart_w}" height="{chart_h}" rx="4" fill="#171417" stroke="#3b2024" stroke-width="1"/>')
            lines.append(f'<text x="{chart_x + chart_w // 2}" y="{y+40}" text-anchor="middle" fill="#6b7280" font-family="monospace" font-size="10">Tidak ada data round</text>')

    fy = height - 22
    lines.append(f'<text x="34" y="{fy}" fill="#6b7280" font-family="monospace" font-size="11">* Batang kiri: skor relatif rata-rata (lebih panjang = lebih cepat). Grafik kanan: latensi tiap round (ms).</text>')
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

def export_run_log(results, gpu_name, ctx, drv_dir, out_path, elapsed_sec=0.0):
    valid = [r for r in results if r["status"] == "OK"]
    failed = [r for r in results if r["status"] != "OK"]
    fastest_ms = valid[0]["avg_ms"] if valid else 1.0
    ts = time.strftime("%Y-%m-%dT%H:%M:%S")

    conn_errors = {"DisconnectError", "AdbOfflineError", "AdbUnauthorizedError", "AdbTransportError", "AdbPushError"}
    disc_list = [r for r in failed if r["status"] in conn_errors]
    link_status = (
        f"DEGRADED (affected={len(disc_list)}, first={disc_list[0]['name']})"
        if disc_list else "OK"
    )

    entry = [
        f"=== BENCHMARK_RUN {ts} ===",
        "[ENV]",
        f"host_os={platform.platform()} | python={sys.version.split()[0]} | transport={ctx['mode']} | adb_bin={ADB_BIN or '-'}",
        f"device_serial={ctx.get('serial') or '-'} | device_label={ctx['label']} | device_abi={ctx.get('abi') or '-'}",
        f"gpu_renderer={gpu_name} | engine_bin={ctx['bin']} | shader_spv={ctx['spv']}",
        f"driver_dir={drv_dir} | target_rounds={NUM_RUNS} | elapsed_sec={elapsed_sec:.2f}",
        f"adb_link_status={link_status} | summary: total={len(results)} ok={len(valid)} fail={len(failed)}",
        "",
        "[DRIVER_RESULTS]",
    ]

    for i, r in enumerate(results, 1):
        arch = r.get("file") or r["name"]
        arch_sz = r.get("file_size", "-")
        zip_entry = r.get("zip_entry") or "-"
        so_sz = r.get("so_size", "-")
        cands = ", ".join(r.get("zip_so_candidates") or []) or "-"

        if r["status"] == "OK":
            t_list = r.get("times") or []
            pct = (fastest_ms / r["avg_ms"]) * 100.0
            jitter = r["max_ms"] - r["min_ms"]
            mean = r["avg_ms"]
            stdev = math.sqrt(sum((x - mean) ** 2 for x in t_list) / len(t_list)) if t_list else 0.0
            rounds = ", ".join(f"{t:.2f}" for t in t_list)
            entry.append(
                f"#{i:02d} name={r['name']} | status=OK | score_pct={pct:.1f} | "
                f"avg_ms={mean:.2f} | min_ms={r['min_ms']:.2f} | max_ms={r['max_ms']:.2f} | "
                f"jitter_ms={jitter:.2f} | stdev_ms={stdev:.2f} | vk_api={r['vk']} | device_extensions={r['ext']}"
            )
            entry.append(
                f"    archive={arch} (size_bytes={arch_sz}) | zip_entry={zip_entry} | "
                f"so_size_bytes={so_sz} | zip_so_candidates=[{cands}]"
            )
            entry.append(f"    rounds_ms=[{rounds}]")
        else:
            rc = r.get("exit_code")
            rc_str = "-" if rc is None else str(rc)
            entry.append(
                f"#{i:02d} name={r['name']} | status=ERR | error_class={r['status']} | "
                f"stage={r.get('stage', '-')} | exit_code={rc_str} | cause_tag={error_cause_tag(r['status'])}"
            )
            entry.append(
                f"    archive={arch} (size_bytes={arch_sz}) | zip_entry={zip_entry} | "
                f"so_size_bytes={so_sz} | zip_so_candidates=[{cands}]"
            )
            if r.get("times"):
                prev = ", ".join(f"{t:.2f}" for t in r["times"])
                entry.append(f"    completed_rounds={len(r['times'])}/{NUM_RUNS} | partial_ms=[{prev}]")
            if r.get("stderr"):
                entry.append(f"    stderr={r['stderr']}")
            if r.get("stdout"):
                entry.append(f"    stdout={r['stdout']}")

    if failed:
        entry.append("")
        entry.append("[ERROR_BREAKDOWN]")
        by_err = {}
        for d in failed:
            by_err.setdefault(d["status"], []).append(d["name"])
        for err_k, err_names in by_err.items():
            entry.append(
                f"  {err_k} count={len(err_names)} cause_tag={error_cause_tag(err_k)} "
                f"drivers=[{', '.join(err_names)}]"
            )

    entry.append("")
    payload = "\n".join(entry) + "\n"

    try:
        with open(out_path, "a", encoding="utf-8") as f:
            f.write(payload)
        return out_path
    except Exception:
        fallback = os.path.join("/sdcard/Download" if IS_TERMUX else BASE_DIR, "benchmark_driver.log")
        with open(fallback, "a", encoding="utf-8") as f:
            f.write(payload)
        return fallback

def render_terminal_chart(results, gpu_name, device_label):
    term_w = shutil.get_terminal_size((50, 24)).columns
    bar_w = max(14, min(30, term_w - 22))

    valid = [r for r in results if r["status"] == "OK"]
    fastest_ms = valid[0]["avg_ms"] if valid else 1.0

    print("\n" + "="*min(term_w, 64))
    print(f"{C_BOLD}GRAFIK BENCHMARK (RATA-RATA){C_RESET}")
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

def update_status(prefix, detail=""):
    term_w = shutil.get_terminal_size((80, 24)).columns
    max_len = max(20, term_w - 2)
    text = f"{prefix} {detail}".strip() if detail else prefix
    if len(text) > max_len:
        text = text[:max_len - 3] + "..."
    sys.stdout.write(f"\r\033[2K{C_CYAN}{text}{C_RESET}")
    sys.stdout.flush()

def clear_status():
    sys.stdout.write("\r\033[2K")
    sys.stdout.flush()

def run_benchmark(drv_dir, ctx):
    files = get_driver_files(drv_dir)
    if not files:
        print(f"Tidak ada file driver (.zip/.so) di {drv_dir}")
        sys.exit(1)

    if ctx["mode"] == "ADB":
        refresh_pc_adb(ctx, provision=False)

    clear()
    print(f"Device        : {format_device_label(ctx)}")
    print(f"Folder Driver : {drv_dir}")
    print(f"Total Driver  : {len(files)} file")
    if ctx["mode"] == "ADB" and ctx.get("state") == "no_debug":
        print(f"{C_YELLOW}Pesan         : Perangkat terhubung, turn on USB debugging (atau izinkan RSA di layar HP).{C_RESET}")
    print()
    for i, f in enumerate(files, 1):
        print(f" {i}. {f}")

    confirm = input("\nTekan [Enter] untuk mulai benchmark, atau [B] ganti folder: ").strip().lower()
    if confirm == "b":
        return False

    print()
    if ctx["mode"] == "ADB":
        try:
            while True:
                refresh_pc_adb(ctx, provision=True)
                if ctx.get("ready"):
                    break
                if ctx.get("state") == "no_debug":
                    update_status("[Menunggu]", "turn on usb debugging di HP (atau izinkan RSA)... [Ctrl+C batal]")
                else:
                    update_status("[Menunggu]", "waiting for device... (hubungkan HP via USB) [Ctrl+C batal]")
                time.sleep(1.0)
        except KeyboardInterrupt:
            clear_status()
            print("\nDibatalkan.")
            sys.exit(0)

    update_status("[1/2]", "Menyiapkan ruang kerja...")
    if os.path.exists(LOCAL_TMP):
        shutil.rmtree(LOCAL_TMP, ignore_errors=True)
    os.makedirs(LOCAL_TMP, exist_ok=True)
    if ctx["mode"] == "ADB":
        adb_cmd(["shell", f"rm -f {REMOTE_DIR}/drv_*.so"])

    run_t0 = time.monotonic()
    drivers = []
    gpu_name = "Detected GPU"
    total_files = len(files)

    for idx, fname in enumerate(files, 1):
        label = os.path.splitext(fname)[0]
        fpath = os.path.join(drv_dir, fname)
        try:
            file_size = os.path.getsize(fpath)
        except OSError:
            file_size = "-"
        local_so = fpath
        so_name = fname if fname.lower().endswith(".so") else ""
        zip_entry = None
        zip_cands = []

        if fname.lower().endswith(".zip"):
            update_status(f"[1/2] Validasi {idx}/{total_files}", f"| Ekstrak: {label}")
            sub_dir = os.path.join(LOCAL_TMP, f"d_{idx}")
            os.makedirs(sub_dir, exist_ok=True)
            try:
                local_so, zip_entry, zip_cands = extract_so(fpath, sub_dir, with_meta=True)
            except zipfile.BadZipFile as e:
                drivers.append({
                    "name": label, "file": fname, "file_size": file_size,
                    "so_name": "", "so_size": "-", "zip_entry": None, "zip_so_candidates": [],
                    "status": "ZipError", "stage": "EXTRACT_ZIP", "exit_code": None,
                    "stderr": str(e), "stdout": "", "target_so": None, "times": [],
                })
                continue
            except Exception as e:
                drivers.append({
                    "name": label, "file": fname, "file_size": file_size,
                    "so_name": "", "so_size": "-", "zip_entry": None, "zip_so_candidates": [],
                    "status": type(e).__name__, "stage": "EXTRACT_ZIP", "exit_code": None,
                    "stderr": str(e), "stdout": "", "target_so": None, "times": [],
                })
                continue

            if not local_so:
                drivers.append({
                    "name": label, "file": fname, "file_size": file_size,
                    "so_name": "", "so_size": "-", "zip_entry": None, "zip_so_candidates": [],
                    "status": "NoLibraryError", "stage": "EXTRACT_ZIP", "exit_code": None,
                    "stderr": "no .so entry found in zip archive", "stdout": "", "target_so": None, "times": [],
                })
                continue
            so_name = os.path.basename(local_so)
        elif ctx["mode"] == "LOCAL" and fpath.startswith("/sdcard"):
            update_status(f"[1/2] Validasi {idx}/{total_files}", f"| Salin: {label}")
            sub_dir = os.path.join(LOCAL_TMP, f"d_{idx}")
            os.makedirs(sub_dir, exist_ok=True)
            local_so = os.path.join(sub_dir, fname)
            shutil.copy2(fpath, local_so)

        try:
            so_size = os.path.getsize(local_so)
        except OSError:
            so_size = "-"

        if ctx["mode"] == "LOCAL":
            os.chmod(local_so, 0o755)
            target_so = local_so
        else:
            update_status(f"[1/2] Validasi {idx}/{total_files}", f"| Unggah ke HP: {label}")
            target_so = f"{REMOTE_DIR}/drv_{idx}.so"
            push_res = adb_cmd(["push", local_so, target_so], timeout=30)
            if push_res.returncode != 0:
                adb_err, _ = _classify_adb_error(push_res)
                drivers.append({
                    "name": label, "file": fname, "file_size": file_size,
                    "so_name": so_name, "so_size": so_size,
                    "zip_entry": zip_entry, "zip_so_candidates": zip_cands,
                    "status": adb_err or "AdbPushError", "stage": "ADB_PUSH",
                    "exit_code": push_res.returncode,
                    "stderr": push_res.stderr.strip(), "stdout": push_res.stdout.strip(),
                    "target_so": None, "times": [],
                })
                continue
            chmod_res = adb_cmd(["shell", f"chmod 755 {target_so}"])
            if chmod_res.returncode != 0:
                adb_err, _ = _classify_adb_error(chmod_res)
                drivers.append({
                    "name": label, "file": fname, "file_size": file_size,
                    "so_name": so_name, "so_size": so_size,
                    "zip_entry": zip_entry, "zip_so_candidates": zip_cands,
                    "status": adb_err or "AdbPushError", "stage": "CHMOD_EXEC",
                    "exit_code": chmod_res.returncode,
                    "stderr": chmod_res.stderr.strip(), "stdout": chmod_res.stdout.strip(),
                    "target_so": None, "times": [],
                })
                continue

        update_status(f"[1/2] Validasi {idx}/{total_files}", f"| Uji awal: {label}")
        ok, res = run_bench_pass(ctx, target_so)
        if ok:
            vk_ver, exts, ms_val, dev_name = res
            if dev_name:
                gpu_name = dev_name
            drivers.append({
                "name": label, "file": fname, "file_size": file_size,
                "so_name": so_name, "so_size": so_size,
                "zip_entry": zip_entry, "zip_so_candidates": zip_cands,
                "status": "OK", "stage": "COMPLETED", "exit_code": 0,
                "stderr": "", "stdout": "",
                "target_so": target_so, "vk": vk_ver, "ext": exts, "times": [ms_val],
            })
        else:
            err_code, err_rc, err_stderr, err_stdout = res
            drivers.append({
                "name": label, "file": fname, "file_size": file_size,
                "so_name": so_name, "so_size": so_size,
                "zip_entry": zip_entry, "zip_so_candidates": zip_cands,
                "status": err_code, "stage": "BENCH_PASS_1", "exit_code": err_rc,
                "stderr": err_stderr, "stdout": err_stdout,
                "target_so": None, "times": [],
            })

    valid_drivers = [d for d in drivers if d["status"] == "OK"]
    if valid_drivers:
        total_valid = len(valid_drivers)
        for r_idx in range(2, NUM_RUNS + 1):
            for d_idx, d in enumerate(valid_drivers, 1):
                if d["status"] != "OK":
                    continue
                update_status(
                    f"[2/2] Round {r_idx}/{NUM_RUNS}",
                    f"| Driver {d_idx}/{total_valid} | Uji: {d['name']}",
                )
                time.sleep(0.2)
                ok, res = run_bench_pass(ctx, d["target_so"])
                if ok:
                    d["times"].append(res[2])
                else:
                    err_code, err_rc, err_stderr, err_stdout = res
                    d["status"] = err_code
                    d["stage"] = f"BENCH_PASS_{r_idx}/{NUM_RUNS}"
                    d["exit_code"] = err_rc
                    d["stderr"] = err_stderr
                    d["stdout"] = err_stdout

    update_status("[Selesai]", "Membersihkan file sementara...")
    shutil.rmtree(LOCAL_TMP, ignore_errors=True)
    if ctx["mode"] == "ADB":
        adb_cmd(["shell", f"rm -f {REMOTE_DIR}/drv_*.so"])
    clear_status()
    elapsed_sec = time.monotonic() - run_t0

    results = []
    for d in drivers:
        if d["status"] == "OK" and d["times"]:
            t_list = d["times"]
            results.append({
                "name": d["name"],
                "file": d["file"],
                "file_size": d["file_size"],
                "so_name": d["so_name"],
                "so_size": d["so_size"],
                "zip_entry": d["zip_entry"],
                "zip_so_candidates": d["zip_so_candidates"],
                "status": "OK",
                "stage": d["stage"],
                "exit_code": 0,
                "stderr": "",
                "stdout": "",
                "vk": d["vk"],
                "ext": d["ext"],
                "avg_ms": sum(t_list) / len(t_list),
                "min_ms": min(t_list),
                "max_ms": max(t_list),
                "times": list(t_list),
            })
        else:
            results.append({
                "name": d["name"],
                "file": d["file"],
                "file_size": d["file_size"],
                "so_name": d["so_name"],
                "so_size": d["so_size"],
                "zip_entry": d["zip_entry"],
                "zip_so_candidates": d["zip_so_candidates"],
                "status": d["status"],
                "stage": d["stage"],
                "exit_code": d["exit_code"],
                "stderr": d["stderr"],
                "stdout": d["stdout"],
                "vk": "-",
                "ext": "-",
                "avg_ms": 999999.0,
                "min_ms": 0.0,
                "max_ms": 0.0,
                "times": list(d["times"]),
            })

    results.sort(key=lambda x: x["avg_ms"])
    render_terminal_chart(results, gpu_name, ctx["label"])

    svg_path = export_svg_chart(results, gpu_name, ctx["label"], os.path.join(BASE_DIR, "benchmark_driver.svg"))
    log_path = export_run_log(results, gpu_name, ctx, drv_dir, os.path.join(BASE_DIR, "benchmark_driver.log"), elapsed_sec=elapsed_sec)
    print(f"Grafik SVG tersimpan di:\n{C_CYAN}{svg_path}{C_RESET}")
    print(f"Log tersimpan di:\n{C_CYAN}{log_path}{C_RESET}\n")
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
        first_run = True
        while True:
            selected = show_folder_dialog(ctx) if IS_TERMUX else prompt_pc_driver_folder(ctx, auto_check_cwd=first_run)
            first_run = False
            if run_benchmark(selected, ctx):
                break
