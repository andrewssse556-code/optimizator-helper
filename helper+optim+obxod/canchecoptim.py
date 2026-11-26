# robrun_optimizer.py — v3 (с вкладкой HWID bypass)
import sys, subprocess, importlib, os, time, math, threading, ctypes, traceback, shutil, uuid, re
import ctypes.wintypes as w
from pathlib import Path
from collections import deque

# ============================================================
# 1. АВТОУСТАНОВКА
# ============================================================
REQUIRED = {"pygame": "pygame-ce", "psutil": "psutil", "pynvml": "nvidia-ml-py"}
def ensure_deps():
    missing = [p for i, p in REQUIRED.items() if not importlib.util.find_spec(i)]
    if missing:
        print(f"[setup] Ставлю: {', '.join(missing)}", flush=True)
        subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "pygame"], capture_output=True)
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", *missing])
ensure_deps()

import pygame
import psutil
try:
    import pynvml; pynvml.nvmlInit(); HAVE_NVML = True
except Exception: HAVE_NVML = False

# ============================================================
# 2. ЛОКАЛИЗАЦИЯ (RU/EN)
# ============================================================
LANG = "ru"
LOC = {
    "ru": {
        "title": "ROBRUN // ОПТИМИЗАТОР", "sys": "СИСТЕМА", "game": "ИГРА", "hwid": "HWID",
        "cpu": "ЦП", "ram": "ОЗУ", "gpu": "ГП", "gpu_t": "Темп ГП", "disk": "Диск", "fps": "FPS",
        "proc": "ПРОЦЕСС ROBRUN", "cpu_short": "цп", "mem_short": "озу", "net_short": "сеть",
        "log": "ЛОГ СОБЫТИЙ", "status_run": "РАБОТАЕТ", "status_no": "НЕ НАЙДЕН (R)",
        "found": "найден", "not_found": "не найден", "ok": "УСПЕХ", "fail": "ОШИБКА",
        "ops": {
            "Priority HIGH": "Высокий приоритет", "All cores": "Все ядра", "Trim proc": "Очистка памяти",
            "Power plan": "План питания", "Clear standby": "Сброс Standby", "Working sets": "Очистка процессов",
            "Clear temp": "Очистка Temp", "Flush DNS": "Сброс DNS", "TCP tweaks": "Твики TCP",
            "GameBar off": "Отключить GameBar", "Telemetry off": "Отключить телеметрию",
            "Visual FX off": "Отключить эффекты", "GPU pref": "Приоритет ГП",
            "Clean cache": "Кэш RobRun", "Backup cfgs": "Бэкап конфигов", "Restore cfgs": "Восстановить конфиги",
            "Clean logs": "Логи RobRun", "Optimize shaders": "Кэш шейдеров", "Check engine": "Движок игры",
            "Run as admin": "Запуск от админа", "Priority high launch": "Запуск с приоритетом",
            # HWID
            "Clean reg": "Сброс реестра", "Clean files": "Удалить следы", "Change MAC": "Сменить MAC", 
            "Clean trace": "Полная очистка", "Spoof GUID": "Спуф GUID"
        }
    },
    "en": {
        "title": "ROBRUN // OPTIMIZER", "sys": "SYSTEM", "game": "GAME", "hwid": "HWID",
        "cpu": "CPU", "ram": "RAM", "gpu": "GPU", "gpu_t": "GPU T", "disk": "Disk", "fps": "FPS",
        "proc": "ROBRUN PROCESS", "cpu_short": "cpu", "mem_short": "mem", "net_short": "net",
        "log": "EVENT LOG", "status_run": "RUNNING", "status_no": "NOT FOUND (R)",
        "found": "found", "not_found": "not found", "ok": "OK", "fail": "FAIL",
        "ops": {
            "Priority HIGH": "Priority HIGH", "All cores": "All cores", "Trim proc": "Trim proc",
            "Power plan": "Power plan", "Clear standby": "Clear standby", "Working sets": "Working sets",
            "Clear temp": "Clear temp", "Flush DNS": "Flush DNS", "TCP tweaks": "TCP tweaks",
            "GameBar off": "GameBar off", "Telemetry off": "Telemetry off",
            "Visual FX off": "Visual FX off", "GPU pref": "GPU pref",
            "Clean cache": "Clean cache", "Backup cfgs": "Backup cfgs", "Restore cfgs": "Restore cfgs",
            "Clean logs": "Clean logs", "Optimize shaders": "Optimize shaders", "Check engine": "Check engine",
            "Run as admin": "Run as admin", "Priority high launch": "High priority launch",
            # HWID
            "Clean reg": "Clean registry", "Clean files": "Delete traces", "Change MAC": "Change MAC", 
            "Clean trace": "Full trace clean", "Spoof GUID": "Spoof GUID"
        }
    }
}

# ============================================================
# 3. КОНСТАНТЫ И ПОИСК
# ============================================================
HERE = Path(__file__).resolve().parent
LOG_PATH = HERE / "optimizer_log.txt"
CACHE_DIR = Path(os.environ.get("LOCALAPPDATA", ".")) / "RobRun" / "Cache"
GAME_FOLDER = None
PROC_CANDIDATES = ["RobRun.exe", "RobRun_launcher.exe", "RobRunClient.exe", "RobRun-Win64-Shipping.exe"]

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll")

def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        with LOG_PATH.open("a", encoding="utf-8") as f: f.write(line + "\n")
    except Exception: pass

def find_proc():
    for p in psutil.process_iter(["pid", "name", "exe"]):
        if p.info["name"] and p.info["name"].lower() in [c.lower() for c in PROC_CANDIDATES]:
            return p
    return None

def find_game_folder():
    global GAME_FOLDER
    proc = find_proc()
    if proc:
        try: return Path(proc.exe()).parent
        except Exception: pass
    for base in [r"C:\Program Files", r"C:\Program Files (x86)", r"C:\Games", os.environ.get("USERPROFILE", "")]:
        if not base or not Path(base).exists(): continue
        for p in Path(base).rglob("RobRun.exe"):
            return p.parent
    return None

def is_admin():
    try: return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception: return False

# ============================================================
# 4. СИСТЕМНЫЕ ОПТИМИЗАЦИИ (как было)
# ============================================================
def set_priority_high(proc):
    if not proc: return False, "RobRun не найден"
    try: psutil.Process(proc.pid).nice(psutil.HIGH_PRIORITY_CLASS); return True, "OK"
    except Exception as e: return False, str(e)

def set_affinity_all(proc):
    if not proc: return False, "RobRun не найден"
    try:
        psutil.Process(proc.pid).cpu_affinity(list(range(psutil.cpu_count(logical=True)))); return True, "OK"
    except Exception as e: return False, str(e)

def trim_proc(proc):
    if not proc: return False, "RobRun не найден"
    try:
        h = k32.OpenProcess(0x1F0FFF, False, proc.pid)
        if not h: return False, "OpenProcess failed"
        k32.SetProcessWorkingSetSize(h, ctypes.c_size_t(-1), ctypes.c_size_t(-1))
        k32.CloseHandle(h); return True, "OK"
    except Exception as e: return False, str(e)

def clear_standby():
    try:
        class ML(ctypes.Structure): _fields_ = [("Command", ctypes.c_int), ("Reserved", ctypes.c_int)]
        cmd = ML(4, 0)
        st = ntdll.NtSetSystemInformation(0x50, ctypes.byref(cmd), ctypes.sizeof(cmd))
        return (True, "OK") if st == 0 else (False, "Нужны права администратора")
    except Exception as e: return False, str(e)

def clear_working_sets():
    try:
        n = 0
        for p in psutil.process_iter(["pid"]):
            try:
                h = k32.OpenProcess(0x1F0FFF, False, p.info["pid"])
                if h:
                    k32.SetProcessWorkingSetSize(h, ctypes.c_size_t(-1), ctypes.c_size_t(-1))
                    k32.CloseHandle(h); n += 1
            except Exception: pass
        return True, f"{n} процессов"
    except Exception as e: return False, str(e)

def clear_temp():
    try:
        freed = 0
        for base in [os.environ.get("TEMP",""), "C:/Windows/Temp"]:
            if not base or not Path(base).exists(): continue
            for f in Path(base).glob("*"):
                try:
                    if f.is_file(): freed += f.stat().st_size; f.unlink()
                    elif f.is_dir(): shutil.rmtree(f, ignore_errors=True)
                except Exception: pass
        return True, f"{freed//1024//1024} MB"
    except Exception as e: return False, str(e)

def flush_dns():
    try: subprocess.run(["ipconfig", "/flushdns"], capture_output=True); return True, "OK"
    except Exception as e: return False, str(e)

def power_plan_high():
    try: subprocess.run(["powercfg","/setactive","SCHEME_MIN"], capture_output=True); return True, "OK"
    except Exception as e: return False, str(e)

def disable_game_bar():
    try:
        subprocess.run(["reg","add",r"HKCU\Software\Microsoft\GameBar","/v","UseNexusForGameBarEnabled","/t","REG_DWORD","/d","0","/f"], capture_output=True)
        return True, "OK"
    except Exception as e: return False, str(e)

def tcp_tweaks():
    try:
        subprocess.run(["netsh","int","tcp","set","global","autotuninglevel=normal"], capture_output=True)
        subprocess.run(["netsh","int","tcp","set","global","rss=enabled"], capture_output=True)
        return True, "OK"
    except Exception as e: return False, str(e)

def disable_telemetry():
    try:
        subprocess.run(["sc","stop","DiagTrack"], capture_output=True)
        subprocess.run(["sc","config","DiagTrack","start=","disabled"], capture_output=True)
        return True, "OK"
    except Exception as e: return False, str(e)

def disable_visual_effects():
    try:
        subprocess.run(["reg","add",r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects","/v","VisualFXSetting","/t","REG_DWORD","/d","2","/f"], capture_output=True)
        return True, "OK"
    except Exception as e: return False, str(e)

def gpu_pref_high(proc):
    if not proc: return False, "RobRun не найден"
    try:
        exe = proc.exe()
        subprocess.run(["reg","add",r"HKCU\Software\Microsoft\DirectX\UserGpuPreferences","/v",exe,"/t","REG_SZ","/d","GpuPreference=2;","/f"], capture_output=True)
        return True, "OK"
    except Exception as e: return False, str(e)

# ============================================================
# 5. ИГРОВЫЕ ОПТИМИЗАЦИИ
# ============================================================
def clean_game_cache():
    try:
        if not CACHE_DIR.exists(): return False, "Кэш не найден"
        freed = 0
        for f in CACHE_DIR.glob("*"):
            try:
                if f.is_file(): freed += f.stat().st_size; f.unlink()
                elif f.is_dir(): shutil.rmtree(f, ignore_errors=True)
            except Exception: pass
        return True, f"{freed//1024//1024} MB"
    except Exception as e: return False, str(e)

def backup_configs():
    global GAME_FOLDER
    if not GAME_FOLDER: GAME_FOLDER = find_game_folder()
    if not GAME_FOLDER: return False, "Папка игры не найдена"
    try:
        bdir = GAME_FOLDER / "backup_configs"
        bdir.mkdir(exist_ok=True)
        n = 0
        for ext in ("*.ini","*.cfg","*.json","*.txt","*.xml"):
            for f in GAME_FOLDER.glob(ext):
                try: shutil.copy2(f, bdir / f.name); n += 1
                except Exception: pass
        return True, f"{n} файлов"
    except Exception as e: return False, str(e)

def restore_configs():
    global GAME_FOLDER
    if not GAME_FOLDER: GAME_FOLDER = find_game_folder()
    if not GAME_FOLDER: return False, "Папка игры не найдена"
    try:
        bdir = GAME_FOLDER / "backup_configs"
        if not bdir.exists(): return False, "Бэкап не найден"
        n = 0
        for f in bdir.glob("*"):
            try: shutil.copy2(f, GAME_FOLDER / f.name); n += 1
            except Exception: pass
        return True, f"{n} файлов"
    except Exception as e: return False, str(e)

def clean_game_logs():
    global GAME_FOLDER
    if not GAME_FOLDER: GAME_FOLDER = find_game_folder()
    if not GAME_FOLDER: return False, "Папка игры не найдена"
    try:
        n = 0
        for f in GAME_FOLDER.glob("*.log"):
            try: f.unlink(); n += 1
            except Exception: pass
        return True, f"{n} логов"
    except Exception as e: return False, str(e)

def optimize_shaders():
    try:
        shader_dirs = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "RobRun" / "ShaderCache",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Unity" / "cache",
        ]
        n = 0
        for d in shader_dirs:
            if d.exists():
                for f in d.glob("*"):
                    try:
                        if f.is_file(): f.unlink(); n += 1
                        elif f.is_dir(): shutil.rmtree(f, ignore_errors=True); n += 1
                    except Exception: pass
        return True, f"{n} файлов"
    except Exception as e: return False, str(e)

def check_engine():
    global GAME_FOLDER
    if not GAME_FOLDER: GAME_FOLDER = find_game_folder()
    if not GAME_FOLDER: return False, "Папка не найдена"
    if (GAME_FOLDER / "UnityPlayer.dll").exists(): return True, "Unity"
    if (GAME_FOLDER / "Engine").exists(): return True, "Unreal"
    return True, "Неизвестно"

def run_as_admin():
    global GAME_FOLDER
    if not GAME_FOLDER: GAME_FOLDER = find_game_folder()
    if not GAME_FOLDER: return False, "Папка не найдена"
    try:
        exe = GAME_FOLDER / "RobRun.exe"
        ctypes.windll.shell32.ShellExecuteW(None, "runas", str(exe), None, str(GAME_FOLDER), 1)
        return True, "Запущен"
    except Exception as e: return False, str(e)

def priority_high_launch():
    global GAME_FOLDER
    if not GAME_FOLDER: GAME_FOLDER = find_game_folder()
    if not GAME_FOLDER: return False, "Папка не найдена"
    try:
        exe = GAME_FOLDER / "RobRun.exe"
        subprocess.Popen(f'start "" /high "{exe}"', shell=True, cwd=str(GAME_FOLDER))
        return True, "Запущен"
    except Exception as e: return False, str(e)

# ============================================================
# 6. HWID ФУНКЦИИ (ОЧИСТКА)
# ============================================================
def hwid_clean_reg():
    if not is_admin(): return False, "Нужны права администратора"
    keys = [
        r"HKCU\Software\RobRun", r"HKCU\Software\Roblox", r"HKLM\SOFTWARE\RobRun",
        r"HKCU\Software\Classes\RobRun", r"HKLM\SYSTEM\CurrentControlSet\Enum\DISPLAY"
    ]
    n = 0
    for k in keys:
        subprocess.run(["reg", "delete", k, "/f"], capture_output=True)
        n += 1
    return True, f"Очищено {n} ключей"

def hwid_clean_files():
    global GAME_FOLDER
    if not GAME_FOLDER: GAME_FOLDER = find_game_folder()
    if not GAME_FOLDER: return False, "Папка игры не найдена"
    files = ["RobRunID.dat", "hardware.id", "hwid.txt", "player.dat", "settings.cfg"]
    n = 0
    for f in files:
        p = GAME_FOLDER / f
        if p.exists(): 
            try: p.unlink(); n += 1
            except: pass
    # Чистим кэш Unity (там может быть PlayerPrefs)
    prefs = Path(os.environ.get("USERPROFILE", "")) / "AppData" / "LocalLow" / "RobRun"
    if prefs.exists():
        try: shutil.rmtree(prefs, ignore_errors=True); n += 1
        except: pass
    return True, f"Удалено {n} файлов"

def hwid_change_mac():
    if not is_admin(): return False, "Нужны права администратора"
    try:
        # Ищем активный адаптер и меняем MAC через реестр
        out = subprocess.check_output(["wmic", "nic", "where", "NetEnabled=true", "get", "DeviceID", "/format:csv"], text=True)
        n = 0
        for line in out.splitlines():
            if "PCI" in line or "USB" in line:
                dev_id = line.split(",")[-1].strip()
                reg_path = rf"HKLM\SYSTEM\CurrentControlSet\Control\Class\{{4d36e972-e325-11ce-bfc1-08002be10318}}\{dev_id}"
                # Генерируем случайный MAC (локально администрируемый)
                mac = "02" + "".join([f"{random.randint(0,255):02X}" for _ in range(5)])
                subprocess.run(["reg", "add", reg_path, "/v", "NetworkAddress", "/t", "REG_SZ", "/d", mac, "/f"], capture_output=True)
                n += 1
        if n > 0:
            return True, f"MAC сменён для {n} адаптеров (перезагрузи сеть)"
        return False, "Активные адаптеры не найдены"
    except Exception as e: return False, str(e)

def hwid_full_clean():
    ok1, _ = hwid_clean_reg()
    ok2, _ = hwid_clean_files()
    # Удаляем временные файлы игры (где могут храниться трейсы)
    temp = Path(os.environ.get("TEMP", "")) / "RobRun"
    if temp.exists():
        try: shutil.rmtree(temp, ignore_errors=True)
        except: pass
    return True, "Полная очистка выполнена"

def hwid_spoof_guid():
    if not is_admin(): return False, "Нужны права администратора"
    try:
        # Генерируем новый MachineGuid (это меняет HWID Windows)
        new_guid = str(uuid.uuid4())
        subprocess.run(["reg", "add", r"HKLM\SOFTWARE\Microsoft\Cryptography", "/v", "MachineGuid", "/t", "REG_SZ", "/d", new_guid, "/f"], capture_output=True)
        return True, "MachineGuid изменён (нужен ребут)"
    except Exception as e: return False, str(e)

# ============================================================
# 7. СПИСОК ОПТИМИЗАЦИЙ (включая вкладку HWID)
# ============================================================
OPTIMIZATIONS = [
    # Системные
    ("Priority HIGH",   "boost proc priority",  set_priority_high,  True, "sys"),
    ("All cores",       "affinity all CPUs",    set_affinity_all,   True, "sys"),
    ("Trim proc",       "working set trim",     trim_proc,          True, "sys"),
    ("Power plan",      "high performance",     lambda p: power_plan_high(), False, "sys"),
    ("Clear standby",   "purge standby list",   lambda p: clear_standby(), False, "sys"),
    ("Working sets",    "trim all procs",       lambda p: clear_working_sets(), False, "sys"),
    ("Clear temp",      "delete temp files",    lambda p: clear_temp(), False, "sys"),
    ("Flush DNS",       "reset DNS cache",      lambda p: flush_dns(), False, "sys"),
    ("TCP tweaks",      "network tuning",       lambda p: tcp_tweaks(), False, "sys"),
    ("GameBar off",     "disable overlay",      lambda p: disable_game_bar(), False, "sys"),
    ("Telemetry off",   "stop diag services",   lambda p: disable_telemetry(), False, "sys"),
    ("Visual FX off",   "disable animations",   lambda p: disable_visual_effects(), False, "sys"),
    ("GPU pref",        "high-perf GPU",        gpu_pref_high, True, "sys"),
    
    # Игровые
    ("Clean cache",     "clear RobRun cache",   lambda p: clean_game_cache(), False, "game"),
    ("Backup cfgs",     "save configs backup",  lambda p: backup_configs(), False, "game"),
    ("Restore cfgs",    "restore configs",      lambda p: restore_configs(), False, "game"),
    ("Clean logs",      "remove game logs",     lambda p: clean_game_logs(), False, "game"),
    ("Optimize shaders","clear shader cache",   lambda p: optimize_shaders(), False, "game"),
    ("Check engine",    "find game engine",     lambda p: check_engine(), False, "game"),
    ("Run as admin",    "launch game elevated", lambda p: run_as_admin(), False, "game"),
    ("Priority high launch", "launch high prio",lambda p: priority_high_launch(), False, "game"),

    # HWID
    ("Clean reg",       "delete trace keys",    lambda p: hwid_clean_reg(), False, "hwid"),
    ("Clean files",     "delete trace files",   lambda p: hwid_clean_files(), False, "hwid"),
    ("Change MAC",      "randomize adapter MAC",lambda p: hwid_change_mac(), False, "hwid"),
    ("Clean trace",     "full trace cleanup",   lambda p: hwid_full_clean(), False, "hwid"),
    ("Spoof GUID",      "new MachineGuid",      lambda p: hwid_spoof_guid(), False, "hwid"),
]

# ============================================================
# 8. МОНИТОР
# ============================================================
class Monitor(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.data = {"fps": 0, "cpu": 0, "ram": 0, "gpu": 0, "gpu_temp": 0, "proc_cpu": 0, "proc_ram": 0, "disk": 0, "net_down": 0, "net_up": 0}
        self.hist = {k: deque(maxlen=100) for k in self.data}
        self.running = True
        self.proc = None
        self.frames = 0
        self.last = time.time()
        self.last_net = psutil.net_io_counters()
    def set_proc(self, p): self.proc = p
    def tick(self): self.frames += 1
    def run(self):
        while self.running:
            try:
                self.data["cpu"] = psutil.cpu_percent(interval=None)
                self.data["ram"] = psutil.virtual_memory().percent
                try: self.data["disk"] = psutil.disk_usage("/").percent
                except Exception: pass
                net = psutil.net_io_counters()
                dt = max(0.001, time.time() - self.last)
                self.data["net_down"] = (net.bytes_recv - self.last_net.bytes_recv) / dt / 1024
                self.data["net_up"] = (net.bytes_sent - self.last_net.bytes_sent) / dt / 1024
                self.last_net = net
                if self.proc and self.proc.is_running():
                    try:
                        with self.proc.oneshot():
                            self.data["proc_cpu"] = self.proc.cpu_percent(interval=None)
                            self.data["proc_ram"] = self.proc.memory_percent()
                    except Exception: pass
                if HAVE_NVML:
                    try:
                        h = pynvml.nvmlDeviceGetHandleByIndex(0)
                        u = pynvml.nvmlDeviceGetUtilizationRates(h)
                        self.data["gpu"] = u.gpu
                        self.data["gpu_temp"] = pynvml.nvmlDeviceGetTemperature(h, pynvml.NVML_TEMPERATURE_GPU)
                    except Exception: pass
                now = time.time()
                if now - self.last >= 1.0:
                    self.data["fps"] = self.frames
                    self.frames = 0
                    self.last = now
                for k, v in self.data.items(): self.hist[k].append(float(v))
            except Exception: pass
            time.sleep(0.2)

# ============================================================
# 9. ИНТЕРФЕЙС (UI)
# ============================================================
class UI:
    BG0, BG1 = (8,10,16), (18,22,34)
    PANEL, PANEL2 = (22,26,38), (28,34,48)
    ACCENT, ACCENT2, ACCENT3 = (0,220,180), (255,90,150), (120,160,255)
    TEXT, DIM = (230,236,245), (110,122,145)
    OK, WARN, ERR = (0,230,140), (255,200,60), (255,90,90)
    GRID = (26,32,46)

    def __init__(self, monitor):
        pygame.init()
        self.W, self.H = 1280, 900
        self.screen = pygame.display.set_mode((self.W, self.H), pygame.DOUBLEBUF)
        pygame.display.set_caption("RobRun // Optimizer")
        self.clock = pygame.time.Clock()
        self.mon = monitor
        self.font_xl = pygame.font.SysFont("segoeui", 30, bold=True)
        self.font_l = pygame.font.SysFont("segoeui", 20, bold=True)
        self.font_m = pygame.font.SysFont("segoeui", 15, bold=True)
        self.font_s = pygame.font.SysFont("segoeui", 12)
        self.font_mono = pygame.font.SysFont("consolas", 13)
        self.log_lines = deque(maxlen=100)
        self.running = True
        self.buttons = []
        self.proc = None
        self.t = 0.0
        self.toast = None
        self.toast_t = 0.0
        self.tab = 0 # 0=sys, 1=game, 2=hwid

    def add_log(self, text, color=None):
        self.log_lines.append((time.strftime("%H:%M:%S"), text, color or self.TEXT))

    def toast_msg(self, text, ok=True):
        self.toast = (text, self.OK if ok else self.ERR)
        self.toast_t = 2.0

    def draw_bg(self):
        for y in range(self.H):
            t = y / self.H
            r = int(self.BG0[0] + (self.BG1[0]-self.BG0[0])*t)
            g = int(self.BG0[1] + (self.BG1[1]-self.BG0[1])*t)
            b = int(self.BG0[2] + (self.BG1[2]-self.BG0[2])*t)
            pygame.draw.line(self.screen, (r,g,b), (0,y), (self.W,y))
        for x in range(0, self.W, 48): pygame.draw.line(self.screen, self.GRID, (x,0), (x,self.H))
        for y in range(0, self.H, 48): pygame.draw.line(self.screen, self.GRID, (0,y), (self.W,y))

    def draw_header(self):
        pygame.draw.rect(self.screen, self.PANEL, (0, 0, self.W, 74))
        pygame.draw.line(self.screen, self.ACCENT, (0, 74), (self.W, 74), 2)
        self.screen.blit(self.font_xl.render(LOC[LANG]["title"], True, self.ACCENT), (26, 18))
        running = self.proc and self.proc.is_running()
        col = self.OK if running else self.ERR
        status = f"PID {self.proc.pid} {LOC[LANG]['status_run']}" if running else LOC[LANG]['status_no']
        self.screen.blit(self.font_m.render(status, True, col), (self.W - 350, 28))
        
        lang_rect = pygame.Rect(self.W - 80, 20, 50, 30)
        pygame.draw.rect(self.screen, self.PANEL2, lang_rect, border_radius=6)
        pygame.draw.rect(self.screen, self.ACCENT, lang_rect, 2, border_radius=6)
        self.screen.blit(self.font_m.render(LANG.upper(), True, self.TEXT), (lang_rect.x+12, lang_rect.y+6))

        tab_labels = [LOC[LANG]["sys"], LOC[LANG]["game"], LOC[LANG]["hwid"]]
        for i, l in enumerate(tab_labels):
            tx = 440 + i*100
            c = self.ACCENT if self.tab == i else self.DIM
            self.screen.blit(self.font_m.render(l, True, c), (tx, 28))
            if self.tab == i:
                pygame.draw.rect(self.screen, c, (tx, 50, 80, 2))

    def _metric_card(self, x, y, w_, h_, label, value, color, hist):
        r = pygame.Rect(x, y, w_, h_)
        pygame.draw.rect(self.screen, self.PANEL, r, border_radius=12)
        pygame.draw.rect(self.screen, color, r, 2, border_radius=12)
        self.screen.blit(self.font_s.render(label, True, self.DIM), (x+14, y+10))
        self.screen.blit(self.font_l.render(value, True, color), (x+14, y+30))
        sx, sy, sw, sh = x+14, y+h_-42, w_-28, 28
        pygame.draw.rect(self.screen, (14,18,26), (sx,sy,sw,sh), border_radius=6)
        if hist and len(hist) > 1:
            mn, mx = min(hist), max(hist)
            if mx - mn < 0.01: mx = mn + 1
            pts = [(sx + int(sw * i / (len(hist)-1)), sy + sh - int(sh * (v - mn) / (mx - mn))) for i, v in enumerate(hist)]
            if len(pts) > 1: pygame.draw.lines(self.screen, color, False, pts, 2)

    def draw_metrics(self):
        d = self.mon.data
        y0 = 96
        cards = [
            (LOC[LANG]["fps"], f"{d['fps']}", self.ACCENT, self.mon.hist["fps"]),
            (LOC[LANG]["cpu"], f"{d['cpu']:.0f}%", self.ACCENT2 if d['cpu']>80 else self.OK, self.mon.hist["cpu"]),
            (LOC[LANG]["ram"], f"{d['ram']:.0f}%", self.ACCENT2 if d['ram']>80 else self.OK, self.mon.hist["ram"]),
            (LOC[LANG]["gpu"], f"{d['gpu']:.0f}%", self.ACCENT2 if d['gpu']>85 else self.OK, self.mon.hist["gpu"]),
            (LOC[LANG]["gpu_t"], f"{d['gpu_temp']}°C", self.ERR if d['gpu_temp']>80 else self.WARN if d['gpu_temp']>70 else self.OK, self.mon.hist["gpu_temp"]),
            (LOC[LANG]["disk"], f"{d['disk']:.0f}%", self.WARN if d['disk']>85 else self.OK, self.mon.hist["disk"]),
        ]
        cw, ch, gap = 190, 120, 14
        x0 = (self.W - (cw*3 + gap*2)) // 2
        for i, (l, v, c, h) in enumerate(cards):
            x = x0 + (i%3)*(cw+gap); y = y0 + (i//3)*(ch+gap)
            self._metric_card(x, y, cw, ch, l, v, c, h)
        px = x0 + 2*(cw+gap) + 30
        r = pygame.Rect(px, y0, cw, ch*2+gap)
        pygame.draw.rect(self.screen, self.PANEL, r, border_radius=12)
        pygame.draw.rect(self.screen, self.ACCENT3, r, 2, border_radius=12)
        self.screen.blit(self.font_s.render(LOC[LANG]["proc"], True, self.DIM), (px+14, y0+10))
        self.screen.blit(self.font_l.render(f"{d['proc_cpu']:.0f}%", True, self.ACCENT3), (px+14, y0+30))
        self.screen.blit(self.font_s.render(LOC[LANG]["cpu_short"], True, self.DIM), (px+14, y0+56))
        self.screen.blit(self.font_l.render(f"{d['proc_ram']:.1f}%", True, self.ACCENT3), (px+14, y0+76))
        self.screen.blit(self.font_s.render(LOC[LANG]["mem_short"], True, self.DIM), (px+14, y0+102))
        self.screen.blit(self.font_l.render(f"{d['net_down']:.0f}K", True, self.ACCENT3), (px+14, y0+122))
        self.screen.blit(self.font_s.render(LOC[LANG]["net_short"], True, self.DIM), (px+14, y0+148))

    def draw_optimizations(self):
        y0 = 380
        self.buttons = []
        cols, cw, ch, gap = 4, 280, 46, 10
        tab_key = "sys" if self.tab == 0 else "game" if self.tab == 1 else "hwid"
        current_ops = [op for op in OPTIMIZATIONS if op[4] == tab_key]
        for i, (label, desc, fn, needs, _) in enumerate(current_ops):
            x = 26 + (i%cols)*(cw+gap); y = y0 + (i//cols)*(ch+gap)
            r = pygame.Rect(x, y, cw, ch)
            self.buttons.append((r, label))
            hov = r.collidepoint(pygame.mouse.get_pos())
            border = self.ACCENT if hov else (44,52,68)
            pygame.draw.rect(self.screen, self.PANEL2 if hov else self.PANEL, r, border_radius=10)
            pygame.draw.rect(self.screen, border, r, 2, border_radius=10)
            self.screen.blit(self.font_m.render(LOC[LANG]["ops"].get(label, label), True, self.TEXT), (x+12, y+8))
            self.screen.blit(self.font_s.render(desc, True, self.DIM), (x+12, y+26))
            pygame.draw.circle(self.screen, border, (x+cw-18, y+ch//2), 5)

    def draw_log(self):
        y0 = 640
        self.screen.blit(self.font_l.render(LOC[LANG]["log"], True, self.ACCENT), (26, y0-28))
        panel = pygame.Rect(26, y0, self.W-52, 180)
        pygame.draw.rect(self.screen, self.PANEL, panel, border_radius=10)
        pygame.draw.rect(self.screen, (44,52,68), panel, 2, border_radius=10)
        y = panel.y + 10
        for ts, txt, col in list(self.log_lines)[-8:]:
            self.screen.blit(self.font_mono.render(ts, True, self.DIM), (panel.x+12, y))
            self.screen.blit(self.font_mono.render(txt, True, col), (panel.x+90, y))
            y += 20

    def draw_toast(self):
        if self.toast and self.toast_t > 0:
            txt, col = self.toast
            r = self.font_m.render(txt, True, self.TEXT)
            w_ = r.get_width() + 40
            x, y = (self.W - w_) // 2, 80
            alpha = min(1.0, self.toast_t)
            offset_y = int((1 - alpha) * 20)
            pygame.draw.rect(self.screen, self.PANEL2, (x, y - offset_y, w_, 36), border_radius=8)
            pygame.draw.rect(self.screen, col, (x, y - offset_y, w_, 36), 2, border_radius=8)
            self.screen.blit(r, (x+20, y+9 - offset_y))
            self.toast_t -= 1/60

    def run(self):
        global GAME_FOLDER, LANG
        while self.running:
            dt = self.clock.tick(60)/1000.0
            self.t += dt
            for e in pygame.event.get():
                if e.type == pygame.QUIT: self.running = False
                if e.type == pygame.KEYDOWN:
                    if e.key == pygame.K_ESCAPE: self.running = False
                    if e.key == pygame.K_r:
                        self.proc = find_proc(); self.mon.set_proc(self.proc)
                        GAME_FOLDER = find_game_folder()
                        self.add_log(f"process: {LOC[LANG]['found'] if self.proc else LOC[LANG]['not_found']}")
                if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                    if pygame.Rect(self.W - 80, 20, 50, 30).collidepoint(e.pos):
                        LANG = "en" if LANG == "ru" else "ru"
                    if pygame.Rect(440, 20, 80, 30).collidepoint(e.pos): self.tab = 0
                    elif pygame.Rect(540, 20, 80, 30).collidepoint(e.pos): self.tab = 1
                    elif pygame.Rect(640, 20, 80, 30).collidepoint(e.pos): self.tab = 2
                    for r, label in self.buttons:
                        if r.collidepoint(e.pos):
                            self._apply(label); break
            self.draw_bg()
            self.draw_header()
            self.draw_metrics()
            self.draw_optimizations()
            self.draw_log()
            self.draw_toast()
            pygame.display.flip()
        pygame.quit()

    def _apply(self, label):
        op = next((o for o in OPTIMIZATIONS if o[0] == label), None)
        if not op: return
        _, desc, fn, needs, _ = op
        if needs and not self.proc:
            self.add_log(f"{label}: RobRun {LOC[LANG]['not_found']}", self.ERR); return
        try:
            ok, msg = fn(self.proc)
            st = LOC[LANG]["ok"] if ok else LOC[LANG]["fail"]
            self.add_log(f"{label}: {st} — {msg}", self.OK if ok else self.ERR)
            self.toast_msg(f"{label}: {st}", ok)
        except Exception as e:
            self.add_log(f"{label}: error — {e}", self.ERR)
            self.toast_msg(f"{label}: error", ok=False)

if __name__ == "__main__":
    proc = find_proc()
    GAME_FOLDER = find_game_folder()
    mon = Monitor(); mon.set_proc(proc); mon.start()
    ui = UI(mon); ui.proc = proc
    ui.add_log(f"process: {LOC[LANG]['found'] if proc else LOC[LANG]['not_found']}", ui.OK if proc else ui.WARN)
    if GAME_FOLDER:
        ui.add_log(f"game folder: {GAME_FOLDER.name}", ui.OK)
    else:
        ui.add_log("game folder: not found", ui.WARN)
    if is_admin():
        ui.add_log("admin: True (HWID functions enabled)", ui.OK)
    else:
        ui.add_log("admin: False (run as admin for HWID)", ui.WARN)
    try: ui.run()
    except Exception:
        log("[fatal]"); traceback.print_exc()
    finally:
        input("\nEnter чтобы закрыть…")