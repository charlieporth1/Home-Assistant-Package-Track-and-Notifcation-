"""Constants for Package Tracker."""
from __future__ import annotations

DOMAIN = "package_tracker"
NAME = "Package Tracker"
VERSION = "2.0.0"

# Options
CONF_API_KEY = "api_key"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_KEEP_DELIVERED_DAYS = "keep_delivered_days"

CONF_TTS_ENTITY = "tts_entity"
CONF_MEDIA_PLAYERS = "media_players"
CONF_SATELLITES = "assist_satellites"
CONF_ANNOUNCE_DELIVERED = "announce_delivered"
CONF_ANNOUNCE_OUT_FOR_DELIVERY = "announce_out_for_delivery"
CONF_ANNOUNCE_SHIPPED = "announce_shipped"
CONF_SAY_ITEM_NAMES = "say_item_names"
CONF_QUIET_START = "quiet_hours_start"
CONF_QUIET_END = "quiet_hours_end"
CONF_ANNOUNCE_AFTER_QUIET = "announce_pending_after_quiet_hours"
CONF_VOLUME = "announcement_volume"
CONF_EXPOSE_GOOGLE = "expose_to_google"
CONF_PERSISTENT_NOTIFICATION = "persistent_notification"
CONF_NOTIFY_SERVICES = "notify_services"
CONF_NOTIFY_STATUSES = "notify_statuses"

# Email forwarding: read a mailbox that shipping emails are forwarded to, and add their tracking numbers.
CONF_EMAIL_ENABLED = "email_enabled"
CONF_EMAIL_HOST = "email_host"
CONF_EMAIL_PORT = "email_port"
CONF_EMAIL_USERNAME = "email_username"
CONF_EMAIL_PASSWORD = "email_password"
CONF_EMAIL_FOLDER = "email_folder"
CONF_EMAIL_ALLOWED_SENDERS = "email_allowed_senders"
EMAIL_KEYS = (CONF_EMAIL_ENABLED, CONF_EMAIL_HOST, CONF_EMAIL_PORT, CONF_EMAIL_USERNAME, CONF_EMAIL_PASSWORD,
              CONF_EMAIL_FOLDER, CONF_EMAIL_ALLOWED_SENDERS)
EMAIL_FIRST_DAYS = 7  # the first check reads this many days back
EMAIL_MAX_NEW_PER_CHECK = 20  # each new number uses 17TRACK quota

DEFAULT_OPTIONS = {
    CONF_SCAN_INTERVAL: 15,
    CONF_KEEP_DELIVERED_DAYS: 3,
    CONF_TTS_ENTITY: "",
    CONF_MEDIA_PLAYERS: [],
    CONF_SATELLITES: [],
    CONF_ANNOUNCE_DELIVERED: True,
    CONF_ANNOUNCE_OUT_FOR_DELIVERY: False,
    CONF_ANNOUNCE_SHIPPED: False,
    CONF_SAY_ITEM_NAMES: True,
    CONF_QUIET_START: "22:00:00",
    CONF_QUIET_END: "08:00:00",
    CONF_ANNOUNCE_AFTER_QUIET: True,
    CONF_VOLUME: 0,
    CONF_EXPOSE_GOOGLE: False,
    CONF_PERSISTENT_NOTIFICATION: False,
    CONF_NOTIFY_SERVICES: [],
    CONF_NOTIFY_STATUSES: ["delivered", "out_for_delivery", "available_for_pickup", "exception"],
    CONF_EMAIL_ENABLED: False,
    CONF_EMAIL_HOST: "",
    CONF_EMAIL_PORT: 993,
    CONF_EMAIL_USERNAME: "",
    CONF_EMAIL_PASSWORD: "",
    CONF_EMAIL_FOLDER: "INBOX",
    CONF_EMAIL_ALLOWED_SENDERS: [],
}

# Package statuses, in the order a delivery moves through them (17TRACK's main statuses, grouped).
STATUS_NOT_FOUND = "not_found"  # registered, the carrier has no information yet
STATUS_INFO_RECEIVED = "info_received"  # label created
STATUS_IN_TRANSIT = "in_transit"
STATUS_AVAILABLE_FOR_PICKUP = "available_for_pickup"
STATUS_OUT_FOR_DELIVERY = "out_for_delivery"
STATUS_DELIVERED = "delivered"
STATUS_EXCEPTION = "exception"  # delivery failure, exception or expired

STATUS_RANK = {
    STATUS_NOT_FOUND: 0,
    STATUS_INFO_RECEIVED: 1,
    STATUS_IN_TRANSIT: 2,
    STATUS_AVAILABLE_FOR_PICKUP: 3,
    STATUS_OUT_FOR_DELIVERY: 3,
    STATUS_EXCEPTION: 3,
    STATUS_DELIVERED: 4,
}
ACTIVE_STATUSES = set(STATUS_RANK) - {STATUS_DELIVERED}

# 17TRACK latest_status.status / package_status -> ours.
SEVENTEEN_STATUS = {
    "NotFound": STATUS_NOT_FOUND,
    "InfoReceived": STATUS_INFO_RECEIVED,
    "InTransit": STATUS_IN_TRANSIT,
    "AvailableForPickup": STATUS_AVAILABLE_FOR_PICKUP,
    "OutForDelivery": STATUS_OUT_FOR_DELIVERY,
    "DeliveryFailure": STATUS_EXCEPTION,
    "Exception": STATUS_EXCEPTION,
    "Expired": STATUS_EXCEPTION,
    "Delivered": STATUS_DELIVERED,
}

EVENT_PACKAGE_UPDATED = f"{DOMAIN}_package_updated"
EVENT_ANNOUNCEMENT = f"{DOMAIN}_announcement"
EVENT_EMAIL_IMPORTED = f"{DOMAIN}_email_imported"

STATIC_URL = "/package_tracker_static"
PANEL_URL = "package-tracker"
