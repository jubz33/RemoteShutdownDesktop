import tkinter as tk
import qrcode
import json
import threading
import os
import subprocess
import sys
import socket
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageDraw, ImageTk
import uuid
import secrets

try:
    import pystray
except ImportError:
    pystray = None

try:
    import firebase_admin
    from firebase_admin import credentials, db
except ImportError:
    firebase_admin = None
    credentials = None
    db = None

# =========================
# CONFIGURATION
# =========================
APP_NAME = "RCTNS"
FIREBASE_CREDENTIALS_FILE = os.environ.get(
    "GOOGLE_APPLICATION_CREDENTIALS",
    "firebase_credentials.json"
)
FIREBASE_DATABASE_URL = os.environ.get("RCTNS_FIREBASE_DATABASE_URL", "")
startup_mode = "--startup" in sys.argv

status = None
dashboard_refresh_job = None
dashboard_value_labels = {}
dashboard_badges = {}
firebase_ready = False
firebase_command_ref = None
firebase_listener = None
last_firebase_command_id = None
tray_icon = None
tray_thread = None
app_is_exiting = False
ui_startup_alert_status = "No Active Alert"
ui_remote_command_status = "Waiting for Command"
ui_auth_status = "Waiting for Authorization"
cached_device_id = None
cached_device_name = None
cached_device_config = None

COLOR_BG = "#111315"
COLOR_PANEL = "#181a1d"
COLOR_PANEL_ALT = "#202327"
COLOR_TEXT = "#f4f4f5"
COLOR_MUTED = "#a1a1aa"
COLOR_PRIMARY = "#1d4ed8"
COLOR_PRIMARY_DARK = "#1e40af"
COLOR_SUCCESS = "#166534"
COLOR_WARNING = "#92400e"
COLOR_DANGER = "#991b1b"
COLOR_BORDER = "#2b2f34"
COLOR_BUTTON_MUTED = "#262a2f"


def get_app_data_dir():
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        app_dir = Path(local_app_data) / APP_NAME
    else:
        app_dir = Path.home() / f".{APP_NAME.lower()}"

    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir


def resource_path(relative_path):
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative_path
    return Path(__file__).parent / relative_path


CONFIG_PATH = get_app_data_dir() / "config.json"
QR_PAIRING_PATH = get_app_data_dir() / "qr_pairing.png"
LOG_PATH = get_app_data_dir() / "logs" / "app.log"


def setup_logging():
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(APP_NAME)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    handler = RotatingFileHandler(
        LOG_PATH,
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    return logger


logger = setup_logging()


# =========================
# DEVICE CONFIG
# =========================
VIRTUAL_ADAPTER_KEYWORDS = (
    "bluetooth",
    "hyper-v",
    "loopback",
    "microsoft wi-fi direct",
    "tap",
    "teredo",
    "virtual",
    "virtualbox",
    "vmware",
    "vpn",
    "wan miniport",
)

VIRTUAL_MAC_PREFIXES = (
    "000569",  # VMware
    "000C29",  # VMware
    "001C14",  # VMware
    "005056",  # VMware
    "080027",  # VirtualBox
    "00155D",  # Hyper-V
)


def normalize_mac_address(mac_address):
    mac_hex = "".join(char for char in str(mac_address).upper() if char in "0123456789ABCDEF")
    if len(mac_hex) != 12:
        return None
    return mac_hex


def is_virtual_adapter(name, mac_hex):
    normalized_name = str(name or "").lower()
    if any(keyword in normalized_name for keyword in VIRTUAL_ADAPTER_KEYWORDS):
        return True
    return any(mac_hex.startswith(prefix) for prefix in VIRTUAL_MAC_PREFIXES)


def get_windows_physical_mac_address():
    if os.name != "nt":
        return None

    command = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        (
            "Get-CimInstance Win32_NetworkAdapter | "
            "Where-Object { $_.PhysicalAdapter -eq $true -and $_.NetEnabled -eq $true -and $_.MACAddress } | "
            "Select-Object Name,MACAddress,NetConnectionID | ConvertTo-Json -Compress"
        ),
    ]

    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=creationflags,
        )

        if result.returncode != 0 or not result.stdout.strip():
            logger.info("Physical MAC lookup returned no adapters.")
            return None

        adapters = json.loads(result.stdout)
        if isinstance(adapters, dict):
            adapters = [adapters]

        candidates = []
        for adapter in adapters:
            mac_hex = normalize_mac_address(adapter.get("MACAddress"))
            if not mac_hex:
                continue

            adapter_name = " ".join(
                str(adapter.get(key) or "")
                for key in ("Name", "NetConnectionID")
            )

            if is_virtual_adapter(adapter_name, mac_hex):
                logger.info("Ignoring virtual adapter for device name: %s %s", adapter_name, mac_hex)
                continue

            candidates.append((adapter_name, mac_hex))

        if not candidates:
            logger.info("No non-virtual physical MAC adapter found.")
            return None

        preferred_keywords = ("wi-fi", "wifi", "wireless", "ethernet")
        candidates.sort(
            key=lambda candidate: (
                not any(keyword in candidate[0].lower() for keyword in preferred_keywords),
                candidate[0].lower(),
            )
        )

        adapter_name, mac_hex = candidates[0]
        logger.info("Using physical adapter for device name: %s %s", adapter_name, mac_hex)
        return mac_hex
    except Exception as e:
        logger.exception("Physical MAC lookup failed: %s", e)
        return None


def generate_device_id():
    global cached_device_id

    if cached_device_id is not None:
        return cached_device_id

    mac_hex = get_windows_physical_mac_address() or normalize_mac_address(f"{uuid.getnode():012X}")
    if not mac_hex:
        mac_hex = secrets.token_hex(6).upper()
        logger.warning("MAC lookup failed completely; generated fallback device ID suffix: %s", mac_hex)
    cached_device_id = f"PC_{mac_hex}"
    return cached_device_id


def generate_device_name():
    global cached_device_name

    if cached_device_name is not None:
        return cached_device_name

    hostname = socket.gethostname().strip()
    cached_device_name = hostname or generate_device_id()
    return cached_device_name


def load_or_create_device_config():
    global cached_device_config

    if cached_device_config is not None:
        return dict(cached_device_config)

    logger.info("Using config file: %s", CONFIG_PATH)
    config = {}
    should_save_config = False

    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH, "r") as file:
                loaded_config = json.load(file)

            if isinstance(loaded_config, dict):
                config = loaded_config
            else:
                logger.warning("Config load error: config.json did not contain a JSON object.")
        except Exception as e:
            logger.exception("Config load error: %s", e)

    current_device_id = generate_device_id()
    current_device_name = generate_device_name()

    if config.get("device_name") == current_device_name:
        logger.info("Loaded existing device name: %s", config["device_name"])
    else:
        config["device_name"] = current_device_name
        should_save_config = True
        logger.info("Loaded Windows PC name: %s", config["device_name"])

    if config.get("device_id") == current_device_id:
        logger.info("Loaded existing device ID: %s", config["device_id"])
    else:
        config["device_id"] = current_device_id
        should_save_config = True
        logger.info("Generated device ID from physical MAC address: %s", config["device_id"])

    if not config.get("token"):
        config["token"] = secrets.token_hex(16)
        should_save_config = True

    if "paired" not in config:
        config["paired"] = False
        should_save_config = True

    if should_save_config:
        save_device_config(config)
    else:
        cached_device_config = dict(config)

    return dict(config)


def save_device_config(config):
    global cached_device_config

    with open(CONFIG_PATH, "w") as file:
        json.dump(config, file, indent=4)

    cached_device_config = dict(config)


def save_paired_status():
    config = load_or_create_device_config()
    config["paired"] = True
    config["last_paired_at"] = datetime.now().isoformat(timespec="seconds")

    save_device_config(config)


def save_unpaired_status():
    config = load_or_create_device_config()
    config["paired"] = False
    config["last_unpaired_at"] = datetime.now().isoformat(timespec="seconds")

    save_device_config(config)


def is_first_time_user():
    config = load_or_create_device_config()
    return not config.get("paired", False)


# =========================
# FIREBASE RELAY
# =========================
def firebase_timestamp():
    return datetime.now().isoformat(timespec="seconds")


def firebase_device_ref():
    if not firebase_ready:
        return None

    config = load_or_create_device_config()
    return db.reference(f"devices/{config['device_id']}")


def initialize_firebase():
    global firebase_ready

    if firebase_admin is None:
        logger.warning("Firebase Admin SDK is not installed. Relay mode disabled.")
        return False

    cred_path = resource_path(FIREBASE_CREDENTIALS_FILE)
    logger.info("Firebase credential path: %s", cred_path)
    logger.info("Firebase credential file exists: %s", cred_path.exists())

    if not cred_path.exists():
        logger.warning("Firebase credential file not found at %s. Relay mode disabled.", cred_path)
        return False

    if not FIREBASE_DATABASE_URL:
        logger.warning("FIREBASE_DATABASE_URL is not set. Firebase relay mode disabled.")
        return False

    try:
        if not firebase_admin._apps:
            cred = credentials.Certificate(str(cred_path))
            firebase_admin.initialize_app(cred, {
                "databaseURL": FIREBASE_DATABASE_URL
            })

        firebase_ready = True
        logger.info("Firebase relay mode initialized.")
        return True
    except Exception as e:
        firebase_ready = False
        logger.exception("Firebase initialization error using credential file %s: %s", cred_path, e)
        return False


def firebase_write_state(status_text=None, startup_alert=None, last_message=None, paired=None):
    ref = firebase_device_ref()

    if ref is None:
        return

    payload = {
        "updated_at": firebase_timestamp()
    }

    if status_text is not None:
        payload["status"] = status_text

    if startup_alert is not None:
        payload["startup_alert"] = startup_alert

    if last_message is not None:
        payload["last_message"] = last_message

    if paired is not None:
        payload["paired"] = paired

    try:
        ref.update(payload)
    except Exception as e:
        logger.exception("Firebase write error: %s", e)


def firebase_send_startup_alert():
    global ui_startup_alert_status

    config = load_or_create_device_config()

    if not config.get("paired", False):
        ui_startup_alert_status = "No Active Alert"
        firebase_write_state(
            status_text="unpaired",
            startup_alert={
                "active": False,
                "message": "Desktop is waiting for pairing",
                "device_name": config["device_name"],
                "device_id": config["device_id"],
                "sent_at": firebase_timestamp()
            },
            last_message="Desktop is waiting for pairing",
            paired=False
        )
        return

    ui_startup_alert_status = "Alert Active"

    firebase_write_state(
        status_text="online",
        startup_alert={
            "active": True,
            "message": "Computer has been turned on",
            "device_name": config["device_name"],
            "device_id": config["device_id"],
            "sent_at": firebase_timestamp()
        },
        last_message="Computer has been turned on",
        paired=config.get("paired", False)
    )


def firebase_clear_pending_command():
    ref = firebase_device_ref()

    if ref is None:
        return

    try:
        ref.child("command").delete()
        logger.info("Cleared stale Firebase command on startup.")
    except Exception as e:
        logger.exception("Firebase startup command cleanup error: %s", e)


def firebase_reconcile_pairing_state():
    ref = firebase_device_ref()

    if ref is None:
        return False

    try:
        remote_state = ref.get()
    except Exception as e:
        logger.exception("Firebase startup pairing reconciliation error: %s", e)
        return False

    if not isinstance(remote_state, dict):
        logger.info("Firebase startup pairing reconciliation skipped: no remote device state.")
        return False

    command_data = remote_state.get("command")
    if isinstance(command_data, dict) and command_data.get("command") in ("paired", "unpaired"):
        logger.info("Firebase startup pairing reconciliation found pending pairing command.")
        handle_firebase_command(command_data)
        return True

    config = load_or_create_device_config()
    remote_paired = remote_state.get("paired")
    remote_status = str(remote_state.get("status") or "").lower()

    if config.get("paired", False) and (remote_paired is False or remote_status == "unpaired"):
        logger.info("Firebase startup pairing reconciliation detected remote unpaired state.")
        save_unpaired_status()
        app.after(0, lambda: show_pairing_screen())
        return True

    if not config.get("paired", False) and (remote_paired is True or remote_status == "paired"):
        logger.info("Firebase startup pairing reconciliation detected remote paired state.")
        save_paired_status()
        app.after(0, lambda: show_dashboard("Status: Device Paired (Firebase)"))
        return True

    return False


def process_authenticated_command(command, source):
    global ui_startup_alert_status, ui_remote_command_status, ui_auth_status

    logger.info("%s command executing: %s", source, command)

    if command == "paired":
        ui_auth_status = "Paired"
        ui_remote_command_status = "Command Received"
        save_paired_status()
        firebase_write_state(
            status_text="paired",
            last_message="Pairing saved",
            paired=True
        )
        app.after(0, lambda: show_dashboard(f"Status: Device Paired ({source})"))
        return "Pairing saved"

    if command == "unpaired":
        ui_auth_status = "Not Paired"
        ui_startup_alert_status = "No Active Alert"
        ui_remote_command_status = "Command Received"
        save_unpaired_status()
        firebase_write_state(
            status_text="unpaired",
            last_message="Pairing removed",
            paired=False
        )
        app.after(0, lambda: show_pairing_screen())
        return "Pairing removed"

    if command == "authorize":
        ui_auth_status = "Authorized"
        ui_startup_alert_status = "No Active Alert"
        ui_remote_command_status = "Command Received"
        safe_status_update(f"Status: Authorized by User ({source})")
        firebase_write_state(
            status_text="authorized",
            startup_alert={
                "active": False,
                "message": "Computer usage authorized",
                "handled_at": firebase_timestamp()
            },
            last_message="Computer usage authorized"
        )
        return "Computer usage authorized"

    if command == "shutdown":
        ui_remote_command_status = "Command Received"
        safe_status_update(f"Status: Shutdown Requested ({source})")
        firebase_write_state(
            status_text="shutdown_requested",
            last_message="Shutdown command received"
        )
        execute_shutdown()
        return "Shutdown command received"

    return None


def handle_firebase_command(command_data):
    global last_firebase_command_id, ui_remote_command_status

    if not isinstance(command_data, dict):
        logger.warning("Firebase command ignored: payload is not an object: %s", command_data)
        ui_remote_command_status = "Error"
        return

    command = command_data.get("command")
    command_id = command_data.get("command_id")
    config = load_or_create_device_config()

    logger.info("Firebase command received: command=%s, command_id=%s", command, command_id)

    if not command:
        logger.warning("Firebase command ignored: missing command value.")
        ui_remote_command_status = "Error"
        return

    if command_id is not None and command_id == last_firebase_command_id:
        logger.info("Firebase command ignored: duplicate command_id=%s", command_id)
        return

    if command_data.get("token") != config["token"]:
        ui_remote_command_status = "Error"
        firebase_write_state(
            status_text="auth_error",
            last_message="Invalid Firebase command token"
        )
        logger.warning("Firebase token valid: False for command_id=%s", command_id)
        logger.warning("Invalid Firebase token attempt.")
        return

    logger.info("Firebase token valid: True for command_id=%s", command_id)
    last_firebase_command_id = command_id
    result = process_authenticated_command(command, "Firebase")

    if result is None:
        ui_remote_command_status = "Error"
        firebase_write_state(
            status_text="error",
            last_message="Unknown Firebase command"
        )
        logger.warning("Firebase command execution failed: unknown command=%s", command)
    else:
        logger.info("Firebase command executed: command=%s, result=%s", command, result)

    try:
        firebase_device_ref().child("command").delete()
        logger.info("Firebase command cleared: command_id=%s", command_id)
    except Exception as e:
        logger.exception("Firebase command cleanup error: %s", e)


def firebase_command_callback(event):
    logger.info("Firebase listener event: path=%s", event.path)

    if event.path in ("/", ""):
        handle_firebase_command(event.data)


def start_firebase_listener():
    global firebase_command_ref, firebase_listener

    if not initialize_firebase():
        return

    try:
        firebase_reconcile_pairing_state()
        firebase_send_startup_alert()
        firebase_clear_pending_command()
        firebase_command_ref = firebase_device_ref().child("command")
        config = load_or_create_device_config()
        logger.info("Firebase command listener active: devices/%s/command", config["device_id"])
        firebase_listener = firebase_command_ref.listen(firebase_command_callback)
    except Exception as e:
        logger.exception("Firebase listener error: %s", e)


def run_firebase_thread():
    thread = threading.Thread(target=start_firebase_listener, daemon=True)
    thread.start()


# =========================
# UI HELPERS
# =========================
def status_color(value):
    value = str(value).lower()

    if "not paired" in value or "no active" in value or "waiting" in value:
        return COLOR_WARNING

    if "error" in value or "disconnected" in value:
        return COLOR_DANGER

    if "connected" in value or "paired" in value or "authorized" in value or "active" in value or "received" in value:
        return COLOR_SUCCESS

    return COLOR_PRIMARY


def readable_firebase_status():
    return "Connected" if firebase_ready else "Disconnected"


def readable_pairing_status():
    config = load_or_create_device_config()
    return "Paired" if config.get("paired", False) else "Not Paired"


def safe_status_update(text):
    global status

    try:
        if status is not None and status.winfo_exists():
            app.after(0, lambda: status.config(text=text))
        else:
            logger.info(text)
    except Exception as e:
        logger.exception("Status update skipped: %s", e)


def clear_window():
    global status, dashboard_refresh_job, dashboard_value_labels, dashboard_badges

    if dashboard_refresh_job is not None:
        try:
            app.after_cancel(dashboard_refresh_job)
        except Exception:
            pass

    dashboard_refresh_job = None
    dashboard_value_labels = {}
    dashboard_badges = {}
    status = None

    for widget in app.winfo_children():
        widget.destroy()


def setup_window(size):
    app.geometry(size)
    app.configure(bg=COLOR_BG)


def create_shell():
    shell = tk.Frame(app, bg=COLOR_BG, padx=26, pady=22)
    shell.pack(fill="both", expand=True)
    return shell


def create_card(parent, padx=24, pady=22):
    card = tk.Frame(
        parent,
        bg=COLOR_PANEL,
        bd=1,
        relief="solid",
        highlightbackground=COLOR_BORDER,
        highlightcolor=COLOR_BORDER,
        padx=padx,
        pady=pady
    )
    card.pack(fill="both", expand=True)
    return card


def create_section(parent, title, icon=None, padx=18, pady=16):
    section = tk.Frame(
        parent,
        bg=COLOR_PANEL,
        highlightbackground=COLOR_BORDER,
        highlightthickness=1,
        padx=padx,
        pady=pady
    )

    header_text = f"{icon}  {title}" if icon else title
    tk.Label(
        section,
        text=header_text,
        bg=COLOR_PANEL,
        fg=COLOR_TEXT,
        font=("Segoe UI", 12, "bold")
    ).pack(anchor="w", pady=(0, 12))

    return section


def create_status_badge(parent, text, color=None):
    badge = tk.Label(
        parent,
        text=text,
        bg=color or status_color(text),
        fg=COLOR_TEXT,
        padx=12,
        pady=6,
        font=("Segoe UI", 9, "bold")
    )
    return badge


def create_button(parent, text, command, bg=COLOR_PRIMARY, fg="#06101f", width=18):
    active_bg = COLOR_PRIMARY_DARK if bg == COLOR_PRIMARY else bg

    return tk.Button(
        parent,
        text=text,
        command=command,
        width=width,
        height=2,
        bg=bg,
        fg=fg,
        activebackground=active_bg,
        activeforeground=fg,
        bd=0,
        cursor="hand2",
        font=("Segoe UI", 10, "bold"),
        relief="flat"
    )


def add_header(parent, title, subtitle):
    header = tk.Frame(parent, bg=COLOR_BG)
    header.pack(fill="x", pady=(0, 18))

    title_block = tk.Frame(header, bg=COLOR_BG)
    title_block.pack(side="left", fill="x", expand=True)

    tk.Label(
        title_block,
        text=title,
        bg=COLOR_BG,
        fg=COLOR_TEXT,
        font=("Segoe UI", 24, "bold")
    ).pack(anchor="w")

    tk.Label(
        title_block,
        text=subtitle,
        bg=COLOR_BG,
        fg=COLOR_MUTED,
        font=("Segoe UI", 10)
    ).pack(anchor="w", pady=(4, 0))

    create_status_badge(header, "LIVE MODE", COLOR_SUCCESS).pack(side="right", anchor="n")


def add_info_row(parent, label, value, row=None):
    frame = tk.Frame(parent, bg=COLOR_PANEL_ALT, padx=12, pady=9)

    if row is None:
        frame.pack(fill="x", pady=4)
    else:
        frame.grid(row=row, column=0, columnspan=2, sticky="ew", pady=4)

    tk.Label(
        frame,
        text=label,
        bg=COLOR_PANEL_ALT,
        fg=COLOR_MUTED,
        font=("Segoe UI", 9)
    ).pack(side="left")

    value_label = tk.Label(
        frame,
        text=value,
        bg=COLOR_PANEL_ALT,
        fg=COLOR_TEXT,
        font=("Segoe UI", 10, "bold")
    )
    value_label.pack(side="right")

    return value_label


def add_status_row(parent, label, value, key):
    row = tk.Frame(parent, bg=COLOR_PANEL, pady=3)
    row.pack(fill="x")

    tk.Label(
        row,
        text=label,
        bg=COLOR_PANEL,
        fg=COLOR_MUTED,
        font=("Segoe UI", 10)
    ).pack(side="left")

    badge = create_status_badge(row, value)
    badge.pack(side="right")
    dashboard_badges[key] = badge
    return badge


def update_badge(key, value, color=None):
    badge = dashboard_badges.get(key)

    if badge is not None and badge.winfo_exists():
        badge.config(text=value, bg=color or status_color(value))


def refresh_dashboard_values():
    global dashboard_refresh_job

    try:
        config = load_or_create_device_config()

        values = {
            "Device Name": config["device_name"],
            "Relay": "Firebase"
        }

        for label, value in values.items():
            value_label = dashboard_value_labels.get(label)

            if value_label is not None and value_label.winfo_exists():
                value_label.config(text=value)

        update_badge("firebase", readable_firebase_status())
        update_badge("pairing", readable_pairing_status())
        update_badge("authorization", ui_auth_status)
        update_badge("startup_alert", ui_startup_alert_status)

        dashboard_refresh_job = app.after(1000, refresh_dashboard_values)
    except Exception as e:
        logger.exception("Dashboard refresh skipped: %s", e)
        dashboard_refresh_job = None


def show_dashboard(initial_status="Status: Running"):
    global status, dashboard_value_labels

    clear_window()
    setup_window("820x430")

    shell = create_shell()
    add_header(
        shell,
        "Remote Shutdown",
        "Firebase remote shutdown control."
    )

    config = load_or_create_device_config()

    main_grid = tk.Frame(shell, bg=COLOR_BG)
    main_grid.pack(fill="x")
    main_grid.columnconfigure(0, weight=1, uniform="main")
    main_grid.columnconfigure(1, weight=1, uniform="main")

    status_section = create_section(main_grid, "Status")
    status_section.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
    add_status_row(status_section, "Firebase", readable_firebase_status(), "firebase")
    add_status_row(status_section, "Pairing", readable_pairing_status(), "pairing")
    add_status_row(status_section, "Authorization", ui_auth_status, "authorization")

    status = tk.Label(
        status_section,
        text=initial_status,
        bg=COLOR_PANEL_ALT,
        fg=COLOR_TEXT,
        anchor="w",
        padx=12,
        pady=10,
        font=("Segoe UI", 10, "bold")
    )
    status.pack(fill="x", pady=(12, 0))

    pairing_section = create_section(main_grid, "Pairing")
    pairing_section.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
    dashboard_value_labels = {
        "Device Name": add_info_row(pairing_section, "Device Name", config["device_name"]),
        "Relay": add_info_row(pairing_section, "Relay", "Firebase")
    }

    button_row = tk.Frame(pairing_section, bg=COLOR_PANEL)
    button_row.pack(fill="x", pady=(16, 0))

    create_button(
        button_row,
        "Show QR Code",
        show_pairing_screen,
        width=16
    ).pack(side="left")

    refresh_dashboard_values()


def show_pairing_screen(initial_status="Status: Pairing QR ready"):
    global status

    clear_window()
    setup_window("940x560")

    config = load_or_create_device_config()

    data = {
        "device_name": config["device_name"],
        "device_id": config["device_id"],
        "token": config["token"],
        "relay": "firebase",
        "database_url": FIREBASE_DATABASE_URL,
        "command_path": f"devices/{config['device_id']}/command"
    }

    qr_text = json.dumps(data)

    qr = qrcode.QRCode(
        version=1,
        box_size=6,
        border=2
    )

    qr.add_data(qr_text)
    qr.make(fit=True)

    qr_img = qr.make_image(fill_color="black", back_color="white")

    shell = create_shell()
    add_header(
        shell,
        "Pair Mobile App",
        "Scan this QR code from the mobile app to pair through Firebase."
    )

    card = create_section(shell, "Pairing / Authorization Status", padx=22, pady=20)
    card.pack(fill="x")

    content = tk.Frame(card, bg=COLOR_PANEL)
    content.pack(fill="x")
    content.columnconfigure(1, weight=1)

    qr_pil = qr_img.convert("RGB").resize((190, 190))

    qr_image = ImageTk.PhotoImage(qr_pil)

    qr_box = tk.Frame(
        content,
        bg="#ffffff",
        highlightbackground=COLOR_BORDER,
        highlightthickness=1,
        padx=18,
        pady=18
    )
    qr_box.grid(row=0, column=0, rowspan=4, sticky="n", padx=(0, 28))

    qr_label = tk.Label(qr_box, image=qr_image, bg="#ffffff")
    qr_label.image = qr_image
    qr_label.pack()

    tk.Label(
        content,
        text="Ready to scan",
        bg=COLOR_PANEL,
        fg=COLOR_TEXT,
        font=("Segoe UI", 16, "bold")
    ).grid(row=0, column=1, sticky="w")

    tk.Label(
        content,
        text="Open the mobile app, choose Scan QR Code, then point it here. Keep this desktop app open while pairing.",
        bg=COLOR_PANEL,
        fg=COLOR_MUTED,
        wraplength=520,
        justify="left",
        font=("Segoe UI", 10)
    ).grid(row=1, column=1, sticky="w", pady=(6, 16))

    details = tk.Frame(content, bg=COLOR_PANEL)
    details.grid(row=2, column=1, sticky="ew")
    details.columnconfigure(1, weight=1)

    add_info_row(details, "Device Name", config["device_name"], 0)
    add_info_row(details, "Relay", "Firebase", 1)

    status = tk.Label(
        content,
        text=initial_status,
        bg=COLOR_PANEL_ALT,
        fg=COLOR_SUCCESS,
        anchor="w",
        padx=12,
        pady=9,
        font=("Segoe UI", 10, "bold")
    )
    status.grid(row=3, column=1, sticky="ew", pady=(18, 0))

    button_row = tk.Frame(card, bg=COLOR_PANEL)
    button_row.pack(fill="x", pady=(20, 0))

    create_button(
        button_row,
        "Back",
        show_dashboard,
        bg=COLOR_BUTTON_MUTED,
        fg=COLOR_TEXT,
        width=12
    ).pack(side="left")

    create_button(
        button_row,
        "Refresh QR",
        show_pairing_screen,
        width=14
    ).pack(side="left", padx=(12, 0))


# =========================
# SHUTDOWN LOGIC
# =========================
def execute_shutdown():
    def run_shutdown():
        logger.info("PC shutdown executing now.")
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.run(
            ["shutdown", "/s", "/t", "0"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags
        )
        safe_status_update("Status: Shutdown Executed")

    logger.info("PC will shutdown in 3 seconds.")
    threading.Timer(3, run_shutdown).start()


# =========================
# BACKGROUND / SYSTEM TRAY
# =========================
def create_tray_image():
    image = Image.new("RGB", (64, 64), "#111315")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((10, 10, 54, 54), radius=10, fill="#181a1d", outline="#2b2f34", width=2)
    draw.rectangle((24, 18, 40, 34), fill="#1d4ed8")
    draw.rectangle((20, 38, 44, 44), fill=COLOR_SUCCESS)
    return image


def show_app_from_tray(icon=None, item=None):
    def restore_window():
        app.deiconify()
        app.state("normal")
        app.lift()
        app.focus_force()

    app.after(0, restore_window)


def hide_app_to_tray(icon=None, item=None):
    app.after(0, app.withdraw)
    logger.info("App hidden to tray. Background listener is still running.")


def stop_firebase_background_listener():
    global firebase_listener

    if firebase_listener is not None:
        try:
            firebase_listener.close()
        except Exception as e:
            logger.exception("Firebase listener stop skipped: %s", e)
        finally:
            firebase_listener = None


def close_app_window():
    global app_is_exiting

    app_is_exiting = True

    try:
        app.withdraw()
    except Exception:
        pass

    stop_firebase_background_listener()

    try:
        app.quit()
    except Exception as e:
        logger.exception("Tk quit skipped: %s", e)

    try:
        app.destroy()
    except Exception as e:
        logger.exception("Tk destroy skipped: %s", e)


def exit_app_from_tray(icon=None, item=None):
    global app_is_exiting, tray_icon

    app_is_exiting = True
    logger.info("App exiting from tray. Closing window and background listener.")

    try:
        app.after(0, close_app_window)
    except Exception as e:
        logger.exception("App close scheduling skipped: %s", e)

    icon_to_stop = icon or tray_icon
    if icon_to_stop is not None:
        try:
            icon_to_stop.stop()
        except Exception as e:
            logger.exception("Tray icon stop skipped: %s", e)
        finally:
            tray_icon = None


def on_close():
    if app_is_exiting:
        close_app_window()
        return

    if pystray is None:
        logger.warning("pystray is not installed. Install it with: pip install pystray pillow")
        logger.info("App hidden. Background listener is still running.")
        app.withdraw()
        return

    app.withdraw()
    logger.info("App minimized to tray. Background listener is still running.")


def start_tray_icon():
    global tray_icon, tray_thread

    if pystray is None:
        logger.warning("pystray is not installed. Install it with: pip install pystray pillow")
        return

    if tray_icon is not None:
        return

    menu = pystray.Menu(
        pystray.MenuItem("Open RCTNS", show_app_from_tray),
        pystray.MenuItem("Hide to Tray", hide_app_to_tray),
        pystray.MenuItem("Exit", exit_app_from_tray)
    )

    tray_icon = pystray.Icon(
        "remote_shutdown_desktop",
        create_tray_image(),
        "Remote Shutdown Desktop",
        menu
    )

    # pystray runs its own blocking loop, so keep it off the Tkinter UI thread.
    tray_thread = threading.Thread(target=tray_icon.run, daemon=True)
    tray_thread.start()


# =========================
# MAIN APP
# =========================
app = tk.Tk()
app.title("Remote Shutdown Desktop App")
app.minsize(760, 420)
app.protocol("WM_DELETE_WINDOW", on_close)

startup_config = load_or_create_device_config()
start_in_background = startup_mode and startup_config.get("paired", False)

if start_in_background:
    app.withdraw()

run_firebase_thread()
start_tray_icon()

if startup_config.get("paired", False):
    show_dashboard()
else:
    show_pairing_screen()

if start_in_background:
    app.withdraw()
else:
    app.deiconify()

app.mainloop()
