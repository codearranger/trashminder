"""Constants for TrashMinder."""
from __future__ import annotations

DOMAIN = "trashminder"
PLATFORMS = ["binary_sensor", "sensor", "button", "switch", "image"]

# --- config keys ---
CONF_CAMERA = "camera_entity"
CONF_AI_TASK = "ai_task_entity"
CONF_NOTIFY = "notify_services"
CONF_NOTIFY_ENTITIES = "notify_entities"
CONF_PICKUP_DAY = "pickup_day"
CONF_START_TIME = "start_time"
CONF_END_TIME = "end_time"
CONF_LEAD_DAYS = "lead_days"
CONF_INTERVAL = "interval_minutes"
CONF_HOLIDAYS = "holidays"
CONF_BINS_ALWAYS = "bins_always"
CONF_BINS_ALTERNATE = "bins_alternate"
CONF_ALTERNATE_ANCHOR = "alternate_anchor"
CONF_BIN_MARKER = "bin_marker"
CONF_EXTRA_HINTS = "extra_hints"
CONF_CUSTOM_PROMPT = "custom_prompt"
CONF_NOTIFY_ON_DETECT = "notify_on_detect"
CONF_GO2RTC_URL = "go2rtc_url"
CONF_GO2RTC_STREAM = "go2rtc_stream"

# --- defaults ---
DEFAULT_PICKUP_DAY = "thu"
DEFAULT_START_TIME = "15:00:00"
DEFAULT_END_TIME = "07:00:00"
DEFAULT_LEAD_DAYS = 1
DEFAULT_INTERVAL = 60
INTERVAL_OPTIONS = [15, 30, 60, 120]

# Used when no notification target is chosen: the notification bell in the HA UI.
FALLBACK_NOTIFY_SERVICE = "notify.persistent_notification"

# Seconds
SNAPSHOT_TIMEOUT = 20
AI_TIMEOUT = 90

STORAGE_VERSION = 1
SIGNAL_UPDATE = f"{DOMAIN}_update_{{}}"

# go2rtc locations probed when none is configured: the HA OS add-on (host
# network), HA's built-in go2rtc, and a same-host install.
GO2RTC_CANDIDATES = [
    "http://172.30.32.1:1984",
    "http://127.0.0.1:11984",
    "http://127.0.0.1:1984",
    "http://localhost:1984",
]
