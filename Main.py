#!/usr/bin/env python3
"""
Phone-like UI for Raspberry Pi Zero + 3.5" touchscreen (480x320)
Home screen with app icons + a working "Settings" app with a REAL WiFi
section (uses nmcli to scan and connect to actual WiFi networks).

Runs FULLSCREEN and rotated 90 degrees clockwise so the screen can be
held like a phone (portrait, 320 wide x 480 tall) even though the
physical panel is a landscape 480x320 3.5" display.

Controls:
  - Touch / mouse click to interact
  - Swipe up (drag finger/mouse upward) from anywhere inside an app to
    return to the Home Screen
  - ESC key quits (handy when testing on a desktop)

REAL WIFI:
  Uses the `nmcli` command line tool (NetworkManager), which is present
  by default on Raspberry Pi OS Bookworm and later. It runs:
    - `nmcli -t -f SSID,SIGNAL,SECURITY dev wifi list` to scan
    - `nmcli dev wifi connect "<ssid>" password "<password>"` to connect
  This needs to be run as a user allowed to control NetworkManager
  (usually fine as the default `pi` user, or run the whole script with
  `sudo`). If `nmcli` isn't available or a command fails, the code
  falls back gracefully and shows an error rather than crashing.
"""

import pygame
import sys
import math
import random
import time
import subprocess
import shutil
import threading

# ---------------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------------
# Physical panel is landscape 480x320. We want to hold the Pi like a phone
# (portrait), so the UI is drawn to a 320x480 "logical" surface and then
# rotated 90 degrees clockwise onto the real 480x320 physical framebuffer.
SCREEN_W, SCREEN_H = 320, 480      # logical (portrait) resolution the UI uses
PHYSICAL_W, PHYSICAL_H = 480, 320  # actual panel resolution (landscape)
FULLSCREEN = True                  # set False for windowed desktop testing
FPS = 30

# Colors
WHITE = (255, 255, 255)
BLACK = (10, 10, 14)
DARK = (24, 26, 34)
PANEL = (32, 35, 46, 235)
PANEL_SOLID = (32, 35, 46)
ACCENT = (64, 156, 255)        # iOS-ish blue
ACCENT_DARK = (40, 110, 200)
GREEN = (70, 200, 120)
RED = (235, 90, 90)
GRAY = (140, 144, 156)
LIGHT_GRAY = (200, 202, 210)
ROW_BG = (44, 47, 60)
ROW_BG_HOVER = (54, 58, 74)
TRACK_OFF = (90, 92, 102)

SWIPE_UP_THRESHOLD = 60  # px of upward drag to trigger "go home"

# ---------------------------------------------------------------------------
# INIT
# ---------------------------------------------------------------------------
pygame.init()
pygame.mouse.set_visible(False)  # touchscreen - no need for a cursor

if FULLSCREEN:
    # The real physical framebuffer, landscape 480x320
    physical_screen = pygame.display.set_mode((PHYSICAL_W, PHYSICAL_H), pygame.FULLSCREEN)
else:
    # Windowed testing on a desktop - show the physical (landscape) window
    physical_screen = pygame.display.set_mode((PHYSICAL_W, PHYSICAL_H))

pygame.display.set_caption("Phone UI")

# All drawing happens on this logical portrait surface (320x480), which we
# then rotate 90 degrees and blit onto the physical landscape screen.
screen = pygame.Surface((SCREEN_W, SCREEN_H))

clock = pygame.time.Clock()

FONT_TINY = pygame.font.SysFont("arial", 12)
FONT_SMALL = pygame.font.SysFont("arial", 14)
FONT_MED = pygame.font.SysFont("arial", 18, bold=True)
FONT_LARGE = pygame.font.SysFont("arial", 26, bold=True)
FONT_ICON = pygame.font.SysFont("arial", 28, bold=True)


def draw_text(surface, text, font, color, x, y, center=False, center_x=False):
    img = font.render(text, True, color)
    rect = img.get_rect()
    if center:
        rect.center = (x, y)
    elif center_x:
        rect.midtop = (x, y)
    else:
        rect.topleft = (x, y)
    surface.blit(img, rect)
    return rect


def rounded_rect(surface, rect, color, radius=12, width=0):
    pygame.draw.rect(surface, color, rect, width=width, border_radius=radius)


# ---------------------------------------------------------------------------
# BACKGROUND (animated gradient + soft blobs, generated procedurally so
# it's not an ugly solid color, and no external image files needed)
# ---------------------------------------------------------------------------
def make_gradient_surface(w, h, top_color, bottom_color):
    surf = pygame.Surface((w, h))
    for y in range(h):
        t = y / h
        r = int(top_color[0] + (bottom_color[0] - top_color[0]) * t)
        g = int(top_color[1] + (bottom_color[1] - top_color[1]) * t)
        b = int(top_color[2] + (bottom_color[2] - top_color[2]) * t)
        pygame.draw.line(surf, (r, g, b), (0, y), (w, y))
    return surf


BASE_BG = make_gradient_surface(SCREEN_W, SCREEN_H, (28, 22, 70), (130, 40, 120))

# Soft glowing blobs drawn once onto a surface with per-pixel alpha, then
# we animate a slow drift by blitting at offsets each frame (cheap on Pi Zero)
def make_blob(radius, color):
    surf = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
    for i in range(radius, 0, -1):
        alpha = int(70 * (i / radius) ** 2)
        pygame.draw.circle(surf, (*color, alpha), (radius, radius), i)
    return surf


BLOBS = [
    {"surf": make_blob(150, (255, 140, 200)), "pos": [60, 60], "speed": (0.15, 0.09)},
    {"surf": make_blob(120, (120, 180, 255)), "pos": [380, 220], "speed": (-0.12, 0.07)},
    {"surf": make_blob(100, (255, 210, 130)), "pos": [250, 280], "speed": (0.08, -0.11)},
]

bg_cache = BASE_BG.copy()


def draw_background(surface, t):
    surface.blit(BASE_BG, (0, 0))
    for b in BLOBS:
        x = b["pos"][0] + math.sin(t * b["speed"][0]) * 40
        y = b["pos"][1] + math.cos(t * b["speed"][1]) * 40
        r = b["surf"].get_width() // 2
        surface.blit(b["surf"], (x - r, y - r), special_flags=pygame.BLEND_RGBA_ADD)


# ---------------------------------------------------------------------------
# STATUS BAR
# ---------------------------------------------------------------------------
def draw_status_bar(surface, wifi_on, connected_name):
    bar_h = 22
    s = pygame.Surface((SCREEN_W, bar_h), pygame.SRCALPHA)
    s.fill((0, 0, 0, 90))
    surface.blit(s, (0, 0))

    # time
    timestr = time.strftime("%H:%M")
    draw_text(surface, timestr, FONT_SMALL, WHITE, 8, 4)

    # wifi icon (top right)
    icon_x = SCREEN_W - 30
    icon_y = 11
    if wifi_on and connected_name:
        color = WHITE
    elif wifi_on:
        color = LIGHT_GRAY
    else:
        color = (110, 110, 116)
    # simple wifi arcs
    for i, rad in enumerate([4, 8, 12]):
        rect = pygame.Rect(0, 0, rad * 2, rad * 2)
        rect.center = (icon_x, icon_y + 6)
        start_angle = math.radians(200)
        end_angle = math.radians(340)
        if i < 3:
            try:
                pygame.draw.arc(surface, color, rect, start_angle, end_angle, 2)
            except Exception:
                pass
    pygame.draw.circle(surface, color, (icon_x, icon_y + 6), 2)

    if not wifi_on:
        # slash through icon
        pygame.draw.line(surface, RED, (icon_x - 14, icon_y - 4), (icon_x + 14, icon_y + 14), 2)

    # battery (decorative)
    batt_rect = pygame.Rect(SCREEN_W - 60, 5, 22, 11)
    pygame.draw.rect(surface, WHITE, batt_rect, width=1, border_radius=2)
    pygame.draw.rect(surface, WHITE, (batt_rect.right, batt_rect.y + 3, 2, 5))
    pygame.draw.rect(surface, GREEN, (batt_rect.x + 2, batt_rect.y + 2, 14, 7))


# ---------------------------------------------------------------------------
# REAL WIFI BACKEND (via nmcli / NetworkManager)
# ---------------------------------------------------------------------------
NMCLI = shutil.which("nmcli")


def _run(cmd, timeout=15):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as e:
        class _Fake:
            returncode = 1
            stdout = ""
            stderr = str(e)
        return _Fake()


def get_active_ssid():
    """Return the SSID currently connected to, or None."""
    if not NMCLI:
        return None
    res = _run(["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi"])
    if res.returncode != 0:
        return None
    for line in res.stdout.strip().splitlines():
        parts = line.split(":", 1)
        if len(parts) == 2 and parts[0] == "yes" and parts[1]:
            return parts[1]
    return None


def scan_wifi_networks():
    """
    Scan for real nearby WiFi networks using nmcli.
    Returns a list of dicts: {ssid, strength(1-4), secured(bool)}
    Falls back to an empty list (with an error flag) if nmcli is missing
    or the scan fails, rather than crashing the UI.
    """
    global wifi_scan_error
    wifi_scan_error = None

    if not NMCLI:
        wifi_scan_error = "nmcli not found on this system"
        return []

    # Ask NetworkManager to rescan first (best effort, ignore failures -
    # rescans can be rate limited by the driver)
    _run(["nmcli", "dev", "wifi", "rescan"], timeout=10)
    time.sleep(1.0)  # give the radio a moment to gather results

    res = _run(["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY", "dev", "wifi", "list"])
    if res.returncode != 0:
        wifi_scan_error = res.stderr.strip() or "WiFi scan failed"
        return []

    seen = set()
    networks = []
    for line in res.stdout.strip().splitlines():
        # nmcli uses ':' as separator; SSIDs with ':' are escaped as '\:'
        parts = line.replace("\\:", "\x00").split(":")
        parts = [p.replace("\x00", ":") for p in parts]
        if len(parts) < 3:
            continue
        ssid, signal, security = parts[0], parts[1], parts[2]
        if not ssid or ssid in seen:
            continue
        seen.add(ssid)
        try:
            sig = int(signal)
        except ValueError:
            sig = 50
        if sig >= 75:
            strength = 4
        elif sig >= 50:
            strength = 3
        elif sig >= 25:
            strength = 2
        else:
            strength = 1
        secured = bool(security and security != "--" and security != "")
        networks.append({"ssid": ssid, "strength": strength, "secured": secured})

    networks.sort(key=lambda n: -n["strength"])
    return networks


def connect_to_wifi(ssid, password):
    """
    Attempt to connect to a real WiFi network via nmcli.
    Returns True on success, False on failure (bad password, etc).
    """
    if not NMCLI:
        return False

    if password:
        cmd = ["nmcli", "dev", "wifi", "connect", ssid, "password", password]
    else:
        cmd = ["nmcli", "dev", "wifi", "connect", ssid]

    res = _run(cmd, timeout=25)
    if res.returncode == 0:
        return True

    # Common failure signatures from nmcli when the password is wrong
    combined = (res.stdout + res.stderr).lower()
    if "secrets" in combined or "password" in combined or "auth" in combined or "key" in combined:
        # clean up the failed connection profile nmcli sometimes creates
        _run(["nmcli", "con", "delete", ssid], timeout=10)
    return False


def wifi_radio_set(on):
    """Turn the WiFi radio on/off via nmcli."""
    if not NMCLI:
        return
    _run(["nmcli", "radio", "wifi", "on" if on else "off"], timeout=10)


def wifi_radio_is_on():
    if not NMCLI:
        return True
    res = _run(["nmcli", "radio", "wifi"], timeout=5)
    return res.stdout.strip().lower().startswith("enabled")


wifi_scan_error = None


# ---------------------------------------------------------------------------
# UI WIDGET HELPERS
# ---------------------------------------------------------------------------
class Button:
    def __init__(self, rect, text=None, font=FONT_SMALL, bg=ROW_BG, fg=WHITE,
                 radius=10, icon_draw=None):
        self.rect = pygame.Rect(rect)
        self.text = text
        self.font = font
        self.bg = bg
        self.fg = fg
        self.radius = radius
        self.icon_draw = icon_draw  # optional callable(surface, rect)

    def draw(self, surface, hover=False):
        color = self.bg
        if hover and isinstance(self.bg, tuple) and len(self.bg) == 3:
            color = tuple(min(255, c + 12) for c in self.bg)
        rounded_rect(surface, self.rect, color, self.radius)
        if self.icon_draw:
            self.icon_draw(surface, self.rect)
        if self.text:
            draw_text(surface, self.text, self.font, self.fg, *self.rect.center, center=True)

    def hit(self, pos):
        return self.rect.collidepoint(pos)


def draw_toggle(surface, rect, is_on):
    """iOS-style toggle switch"""
    track_color = GREEN if is_on else TRACK_OFF
    rounded_rect(surface, rect, track_color, radius=rect.height // 2)
    knob_r = rect.height // 2 - 2
    if is_on:
        knob_x = rect.right - knob_r - 2
    else:
        knob_x = rect.left + knob_r + 2
    pygame.draw.circle(surface, WHITE, (knob_x, rect.centery), knob_r)


def wifi_strength_icon(surface, x, y, strength, color=WHITE):
    """Draw small signal bars, strength 1-4"""
    bar_w = 3
    gap = 2
    for i in range(4):
        h = 4 + i * 3
        bx = x + i * (bar_w + gap)
        by = y + (12 - h)
        c = color if i < strength else (90, 92, 102)
        pygame.draw.rect(surface, c, (bx, by, bar_w, h), border_radius=1)


def draw_blue_check(surface, x, y):
    pygame.draw.circle(surface, ACCENT, (x, y), 9)
    pygame.draw.lines(surface, WHITE, False,
                       [(x - 4, y), (x - 1, y + 4), (x + 5, y - 5)], 2)


def draw_lock_icon(surface, x, y, color=GRAY):
    body = pygame.Rect(x - 5, y - 1, 10, 8)
    pygame.draw.rect(surface, color, body, border_radius=2)
    pygame.draw.arc(surface, color, (x - 4, y - 9, 8, 10), 0.2, math.pi - 0.2, 2)


# ---------------------------------------------------------------------------
# APP STATE MACHINE
# ---------------------------------------------------------------------------
STATE_HOME = "home"
STATE_SETTINGS = "settings"
STATE_WIFI = "wifi"
STATE_WIFI_PASSWORD = "wifi_password"

state = STATE_HOME
prev_state_stack = []  # for back navigation

wifi_on = wifi_radio_is_on()
connected_ssid = get_active_ssid()
wifi_networks = []
wifi_scanning = False

# password entry state
pw_target_ssid = None
pw_input = ""
pw_error = None
pw_connecting = False
pw_connect_start = 0

# swipe tracking
swipe_start_pos = None
swipe_active = False

# simple on-screen keyboard layout (for password entry, touch-friendly)
KEYBOARD_ROWS = [
    list("1234567890"),
    list("qwertyuiop"),
    list("asdfghjkl"),
    list("zxcvbnm"),
]


def go_to(new_state, push=True):
    global state
    if push and state != new_state:
        prev_state_stack.append(state)
    state = new_state


def go_home():
    global state, prev_state_stack
    state = STATE_HOME
    prev_state_stack.clear()


def go_back():
    global state
    if prev_state_stack:
        state = prev_state_stack.pop()
    else:
        state = STATE_HOME


# ---------------------------------------------------------------------------
# HOME SCREEN
# ---------------------------------------------------------------------------
HOME_APPS = [
    {"name": "Settings", "color": (110, 115, 130), "action": "settings"},
    {"name": "Messages", "color": (90, 200, 110), "action": None},
    {"name": "Camera", "color": (90, 90, 100), "action": None},
    {"name": "Music", "color": (235, 90, 130), "action": None},
    {"name": "Browser", "color": (70, 150, 230), "action": None},
    {"name": "Calendar", "color": (240, 120, 70), "action": None},
    {"name": "Photos", "color": (250, 190, 60), "action": None},
    {"name": "Clock", "color": (60, 60, 70), "action": None},
]

ICON_SIZE = 60
ICON_COLS = 3
ICON_PAD_X = 24
ICON_PAD_Y = 18
GRID_TOP = 70


def app_icon_rects():
    rects = []
    for i, app in enumerate(HOME_APPS):
        col = i % ICON_COLS
        row = i // ICON_COLS
        total_w = ICON_COLS * ICON_SIZE + (ICON_COLS - 1) * ICON_PAD_X
        start_x = (SCREEN_W - total_w) // 2
        x = start_x + col * (ICON_SIZE + ICON_PAD_X)
        y = GRID_TOP + row * (ICON_SIZE + ICON_PAD_Y + 18)
        rects.append(pygame.Rect(x, y, ICON_SIZE, ICON_SIZE))
    return rects


def draw_app_icon(surface, rect, app):
    rounded_rect(surface, rect, app["color"], radius=16)
    # subtle top highlight
    hl = pygame.Surface((rect.w, rect.h // 2), pygame.SRCALPHA)
    hl.fill((255, 255, 255, 28))
    surface.blit(hl, (rect.x, rect.y), special_flags=pygame.BLEND_RGBA_ADD)

    if app["name"] == "Settings":
        # gear icon
        cx, cy = rect.center
        pygame.draw.circle(surface, WHITE, (cx, cy), 11, 3)
        for ang in range(0, 360, 45):
            rad = math.radians(ang)
            x1 = cx + math.cos(rad) * 16
            y1 = cy + math.sin(rad) * 16
            x2 = cx + math.cos(rad) * 20
            y2 = cy + math.sin(rad) * 20
            pygame.draw.line(surface, WHITE, (x1, y1), (x2, y2), 3)
    else:
        letter = app["name"][0]
        draw_text(surface, letter, FONT_ICON, WHITE, rect.centerx, rect.centery, center=True)

    # label
    draw_text(surface, app["name"], FONT_TINY, WHITE, rect.centerx, rect.bottom + 4, center_x=True)


def draw_home_screen(surface, t):
    draw_background(surface, t)
    draw_status_bar(surface, wifi_on, connected_ssid)

    draw_text(surface, "My Pi Phone", FONT_LARGE, WHITE, SCREEN_W // 2, 28, center=True)

    rects = app_icon_rects()
    for rect, app in zip(rects, HOME_APPS):
        draw_app_icon(surface, rect, app)

    # home indicator bar at bottom
    bar = pygame.Rect(SCREEN_W // 2 - 50, SCREEN_H - 10, 100, 4)
    rounded_rect(surface, bar, (255, 255, 255, 160), 2)


def handle_home_click(pos):
    rects = app_icon_rects()
    for rect, app in zip(rects, HOME_APPS):
        if rect.inflate(14, 22).collidepoint(pos):
            if app["action"] == "settings":
                go_to(STATE_SETTINGS, push=False)
                prev_state_stack.clear()
            return


# ---------------------------------------------------------------------------
# SETTINGS APP (main list)
# ---------------------------------------------------------------------------
SETTINGS_ITEMS = [
    {"name": "WiFi", "icon": "wifi", "action": "wifi", "detail": lambda: (
        connected_ssid if (wifi_on and connected_ssid) else ("On" if wifi_on else "Off")
    )},
    {"name": "Bluetooth", "icon": "bt", "action": None, "detail": lambda: "Off"},
    {"name": "Display & Brightness", "icon": "disp", "action": None, "detail": lambda: ""},
    {"name": "Sound", "icon": "sound", "action": None, "detail": lambda: ""},
    {"name": "Battery", "icon": "batt", "action": None, "detail": lambda: "78%"},
    {"name": "About", "icon": "info", "action": None, "detail": lambda: ""},
]

ROW_H = 38
SETTINGS_TOP = 36


def settings_row_rects():
    rects = []
    for i in range(len(SETTINGS_ITEMS)):
        y = SETTINGS_TOP + i * ROW_H
        rects.append(pygame.Rect(14, y, SCREEN_W - 28, ROW_H - 4))
    return rects


def draw_header(surface, title, on_back=None):
    bar = pygame.Rect(0, 0, SCREEN_W, 34)
    s = pygame.Surface((SCREEN_W, 34), pygame.SRCALPHA)
    s.fill((20, 22, 30, 235))
    surface.blit(s, (0, 0))
    if on_back:
        draw_text(surface, "‹ Back", FONT_SMALL, ACCENT, 12, 9)
    draw_text(surface, title, FONT_MED, WHITE, SCREEN_W // 2, 17, center=True)


def draw_settings_icon(surface, rect, kind):
    cx, cy = rect.center
    bg_colors = {
        "wifi": (60, 150, 235), "bt": (60, 120, 235), "disp": (160, 70, 220),
        "sound": (235, 80, 90), "batt": (90, 200, 110), "info": (140, 144, 156),
    }
    box = pygame.Rect(0, 0, 26, 26)
    box.center = (cx, cy)
    rounded_rect(surface, box, bg_colors.get(kind, GRAY), 7)
    if kind == "wifi":
        wifi_strength_icon(surface, cx - 6, cy - 5, 4, WHITE)
    elif kind == "bt":
        draw_text(surface, "B", FONT_TINY, WHITE, cx, cy, center=True)
    elif kind == "disp":
        pygame.draw.circle(surface, WHITE, (cx, cy), 6, 2)
    elif kind == "sound":
        pygame.draw.polygon(surface, WHITE, [(cx - 6, cy - 3), (cx - 6, cy + 3), (cx - 2, cy + 3), (cx + 3, cy + 7), (cx + 3, cy - 7), (cx - 2, cy - 3)])
    elif kind == "batt":
        pygame.draw.rect(surface, WHITE, (cx - 7, cy - 4, 12, 8), border_radius=1)
        pygame.draw.rect(surface, WHITE, (cx + 5, cy - 2, 2, 4))
    elif kind == "info":
        draw_text(surface, "i", FONT_SMALL, WHITE, cx, cy, center=True)


def draw_settings_screen(surface, mouse_pos):
    draw_background(surface, pygame.time.get_ticks() / 1000)
    draw_header(surface, "Settings", on_back=True)

    rects = settings_row_rects()
    for rect, item in zip(rects, SETTINGS_ITEMS):
        hover = rect.collidepoint(mouse_pos)
        color = ROW_BG_HOVER if hover else ROW_BG
        rounded_rect(surface, rect, color, 10)

        icon_rect = pygame.Rect(rect.x + 4, rect.y + 2, 30, 30)
        draw_settings_icon(surface, icon_rect, item["icon"])

        draw_text(surface, item["name"], FONT_SMALL, WHITE, rect.x + 44, rect.centery, center=False)
        # vertically center text properly
        txt_img = FONT_SMALL.render(item["name"], True, WHITE)
        surface.blit(txt_img, (rect.x + 44, rect.centery - txt_img.get_height() // 2))

        detail = item["detail"]()
        if detail:
            d_img = FONT_SMALL.render(str(detail), True, GRAY)
            surface.blit(d_img, (rect.right - d_img.get_width() - 24, rect.centery - d_img.get_height() // 2))

        # chevron
        cx = rect.right - 14
        cy = rect.centery
        pygame.draw.lines(surface, GRAY, False, [(cx - 4, cy - 5), (cx, cy), (cx - 4, cy + 5)], 2)


def handle_settings_click(pos):
    rects = settings_row_rects()
    for rect, item in zip(rects, SETTINGS_ITEMS):
        if rect.collidepoint(pos):
            if item["action"] == "wifi":
                go_to(STATE_WIFI)
                start_wifi_scan()
            return
    # check back button area
    if pygame.Rect(0, 0, 70, 34).collidepoint(pos):
        go_home()


# ---------------------------------------------------------------------------
# WIFI SCREEN
# ---------------------------------------------------------------------------
WIFI_TOGGLE_Y = 44
WIFI_LIST_TOP = 84


def wifi_row_rects():
    rects = []
    for i in range(len(wifi_networks)):
        y = WIFI_LIST_TOP + i * ROW_H
        rects.append(pygame.Rect(14, y, SCREEN_W - 28, ROW_H - 4))
    return rects


def draw_wifi_screen(surface, mouse_pos):
    draw_background(surface, pygame.time.get_ticks() / 1000)
    draw_header(surface, "WiFi", on_back=True)

    # WiFi on/off row
    toggle_row = pygame.Rect(14, WIFI_TOGGLE_Y - 16, SCREEN_W - 28, ROW_H - 4)
    rounded_rect(surface, toggle_row, ROW_BG, 10)
    draw_text(surface, "WiFi", FONT_SMALL, WHITE, toggle_row.x + 12, toggle_row.centery - 8)
    toggle_rect = pygame.Rect(toggle_row.right - 50, toggle_row.centery - 11, 40, 22)
    draw_toggle(surface, toggle_rect, wifi_on)

    if not wifi_on:
        draw_text(surface, "Turn on WiFi to see available networks.",
                   FONT_SMALL, GRAY, SCREEN_W // 2, WIFI_LIST_TOP + 30, center=True)
        return

    if wifi_scanning:
        draw_text(surface, "Scanning for networks...", FONT_SMALL, GRAY,
                   SCREEN_W // 2, WIFI_LIST_TOP + 30, center=True)
        # simple animated spinner dots
        dots = int(pygame.time.get_ticks() / 400) % 4
        draw_text(surface, "." * dots, FONT_SMALL, ACCENT, SCREEN_W // 2, WIFI_LIST_TOP + 50, center=True)
        return

    if wifi_scan_error and not wifi_networks:
        draw_text(surface, "Couldn't scan for WiFi:", FONT_SMALL, RED,
                   SCREEN_W // 2, WIFI_LIST_TOP + 20, center=True)
        # wrap long error text roughly
        err = wifi_scan_error[:60]
        draw_text(surface, err, FONT_TINY, GRAY, SCREEN_W // 2, WIFI_LIST_TOP + 42, center=True)
        return

    draw_text(surface, "NETWORKS", FONT_TINY, GRAY, 18, WIFI_LIST_TOP - 14)

    rects = wifi_row_rects()
    for rect, net in zip(rects, wifi_networks):
        hover = rect.collidepoint(mouse_pos)
        color = ROW_BG_HOVER if hover else ROW_BG
        rounded_rect(surface, rect, color, 10)

        wifi_strength_icon(surface, rect.x + 12, rect.centery - 6, net["strength"])

        name_x = rect.x + 40
        name_img = FONT_SMALL.render(net["ssid"], True, WHITE)
        surface.blit(name_img, (name_x, rect.centery - name_img.get_height() // 2))

        # right-side icons: lock (if secured) + check (if connected) + chevron
        right_x = rect.right - 16
        if connected_ssid == net["ssid"]:
            draw_blue_check(surface, right_x - 10, rect.centery)
            right_x -= 28
        if net["secured"]:
            draw_lock_icon(surface, right_x - 6, rect.centery, GRAY)
            right_x -= 20


def handle_wifi_click(pos):
    global wifi_on
    toggle_row = pygame.Rect(14, WIFI_TOGGLE_Y - 16, SCREEN_W - 28, ROW_H - 4)
    toggle_rect = pygame.Rect(toggle_row.right - 50, toggle_row.centery - 11, 40, 22)
    if toggle_rect.inflate(10, 10).collidepoint(pos):
        wifi_on = not wifi_on
        wifi_radio_set(wifi_on)
        if wifi_on:
            start_wifi_scan()
        return

    if pygame.Rect(0, 0, 70, 34).collidepoint(pos):
        go_back()
        return

    if not wifi_on or wifi_scanning:
        return

    rects = wifi_row_rects()
    for rect, net in zip(rects, wifi_networks):
        if rect.collidepoint(pos):
            open_password_screen(net["ssid"], net["secured"])
            return


# ---------------------------------------------------------------------------
# WIFI PASSWORD ENTRY SCREEN
# ---------------------------------------------------------------------------
def open_password_screen(ssid, secured):
    global pw_target_ssid, pw_input, pw_error, pw_connecting
    pw_target_ssid = ssid
    pw_input = ""
    pw_error = None
    pw_connecting = False

    if not secured:
        # open network - connect immediately with no password
        go_to(STATE_WIFI_PASSWORD)
        start_wifi_connect(ssid, "")
        return

    go_to(STATE_WIFI_PASSWORD)


def keyboard_key_rects():
    rects = {}
    key_w, key_h = 40, 38
    gap = 5
    start_y = 260
    for r, row in enumerate(KEYBOARD_ROWS):
        row_w = len(row) * (key_w + gap) - gap
        start_x = (SCREEN_W - row_w) // 2
        for c, ch in enumerate(row):
            x = start_x + c * (key_w + gap)
            y = start_y + r * (key_h + gap)
            rects[ch] = pygame.Rect(x, y, key_w, key_h)
    return rects


def draw_password_screen(surface, mouse_pos):
    draw_background(surface, pygame.time.get_ticks() / 1000)

    # X to leave (top-left corner, large touch target)
    x_rect = pygame.Rect(14, 14, 34, 34)
    pygame.draw.circle(surface, (60, 62, 74), x_rect.center, 17)
    pygame.draw.line(surface, WHITE, (x_rect.centerx - 7, x_rect.centery - 7),
                      (x_rect.centerx + 7, x_rect.centery + 7), 2)
    pygame.draw.line(surface, WHITE, (x_rect.centerx + 7, x_rect.centery - 7),
                      (x_rect.centerx - 7, x_rect.centery + 7), 2)

    draw_text(surface, "Enter password for", FONT_SMALL, GRAY, SCREEN_W // 2, 30, center=True)
    draw_text(surface, pw_target_ssid or "", FONT_MED, WHITE, SCREEN_W // 2, 54, center=True)

    # password input box
    box = pygame.Rect(24, 84, SCREEN_W - 48, 38)
    rounded_rect(surface, box, ROW_BG, 8)
    masked = "•" * len(pw_input)
    draw_text(surface, masked if pw_input else "Password", FONT_SMALL,
               WHITE if pw_input else GRAY, box.x + 12, box.centery - 7)

    if pw_error:
        draw_text(surface, pw_error, FONT_SMALL, RED, SCREEN_W // 2, 138, center=True)
    elif pw_connecting:
        draw_text(surface, "Connecting...", FONT_SMALL, ACCENT, SCREEN_W // 2, 138, center=True)

    # connect button
    connect_btn = pygame.Rect(SCREEN_W // 2 - 60, 160, 120, 38)
    btn_color = ACCENT if not pw_connecting else ACCENT_DARK
    rounded_rect(surface, connect_btn, btn_color, 10)
    draw_text(surface, "Join" if not pw_connecting else "...", FONT_SMALL, WHITE, *connect_btn.center, center=True)

    # on-screen keyboard
    krects = keyboard_key_rects()
    for ch, rect in krects.items():
        hover = rect.collidepoint(mouse_pos)
        rounded_rect(surface, rect, ROW_BG_HOVER if hover else ROW_BG, 6)
        draw_text(surface, ch, FONT_SMALL, WHITE, *rect.center, center=True)

    # backspace + space
    last_row_y = 260 + len(KEYBOARD_ROWS) * (38 + 5)
    bksp_rect = pygame.Rect(SCREEN_W - 76, last_row_y, 60, 32)
    rounded_rect(surface, bksp_rect, ROW_BG, 6)
    draw_text(surface, "⌫", FONT_SMALL, WHITE, *bksp_rect.center, center=True)

    space_rect = pygame.Rect(16, last_row_y, SCREEN_W - 100, 32)
    rounded_rect(surface, space_rect, ROW_BG, 6)
    draw_text(surface, "space", FONT_TINY, GRAY, *space_rect.center, center=True)

    return x_rect, connect_btn, krects, bksp_rect, space_rect


def handle_password_click(pos):
    global pw_input, pw_error, pw_connecting, pw_connect_start, connected_ssid

    x_rect = pygame.Rect(14, 14, 34, 34)
    if x_rect.inflate(10, 10).collidepoint(pos):
        go_back()
        return

    connect_btn = pygame.Rect(SCREEN_W // 2 - 60, 160, 120, 38)
    if connect_btn.collidepoint(pos):
        try_connect()
        return

    if pw_connecting:
        return

    krects = keyboard_key_rects()
    for ch, rect in krects.items():
        if rect.collidepoint(pos):
            if len(pw_input) < 24:
                pw_input += ch
            pw_error = None
            return

    last_row_y = 260 + len(KEYBOARD_ROWS) * (38 + 5)
    bksp_rect = pygame.Rect(SCREEN_W - 76, last_row_y, 60, 32)
    if bksp_rect.collidepoint(pos):
        pw_input = pw_input[:-1]
        pw_error = None
        return

    space_rect = pygame.Rect(16, last_row_y, SCREEN_W - 100, 32)
    if space_rect.collidepoint(pos):
        if len(pw_input) < 24:
            pw_input += " "
        return


def try_connect():
    """Kick off a background connect attempt (nmcli can take a few seconds)."""
    global pw_error, pw_connecting
    if pw_connecting:
        return
    pw_error = None
    pw_connecting = True
    start_wifi_connect(pw_target_ssid, pw_input)


# ---------------------------------------------------------------------------
# BACKGROUND THREAD HELPERS
# nmcli scans/connects can take 1-10+ seconds - run them off the main
# thread so the UI (and swipe/touch handling) never freezes.
# ---------------------------------------------------------------------------
def start_wifi_scan():
    global wifi_scanning, wifi_networks
    if wifi_scanning:
        return
    wifi_scanning = True

    def worker():
        global wifi_networks, wifi_scanning, connected_ssid
        results = scan_wifi_networks()
        active = get_active_ssid()
        if active:
            connected_ssid = active
        wifi_networks = results
        wifi_scanning = False

    threading.Thread(target=worker, daemon=True).start()


def start_wifi_connect(ssid, password):
    def worker():
        global pw_error, pw_connecting, connected_ssid, state
        ok = connect_to_wifi(ssid, password)
        pw_connecting = False
        if ok:
            connected_ssid = ssid
            pw_error = None
            # only auto-navigate back if we're still on the password screen
            if state == STATE_WIFI_PASSWORD:
                go_back()
        else:
            if state == STATE_WIFI_PASSWORD:
                pw_error = "Incorrect password" if password else "Couldn't connect"

    threading.Thread(target=worker, daemon=True).start()


def physical_to_logical(pos):
    """
    Convert a touch/mouse position from the physical landscape framebuffer
    (480x320) into the logical portrait surface's coordinate space
    (320x480), accounting for the 90-degree clockwise rotation used when
    rendering. If not fullscreen/rotated, this is a passthrough.
    """
    if not FULLSCREEN:
        return pos
    px, py = pos
    # Inverse of a 90-degree clockwise rotation
    lx = py
    ly = PHYSICAL_W - 1 - px
    return (lx, ly)


# ---------------------------------------------------------------------------
# MAIN LOOP
# ---------------------------------------------------------------------------
def main():
    global swipe_start_pos, swipe_active, state

    running = True
    t0 = pygame.time.get_ticks()

    while running:
        mouse_pos = physical_to_logical(pygame.mouse.get_pos())
        t = (pygame.time.get_ticks() - t0) / 1000

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif state == STATE_WIFI_PASSWORD:
                    if event.key == pygame.K_BACKSPACE:
                        globals()['pw_input'] = globals()['pw_input'][:-1]
                    elif event.key == pygame.K_RETURN:
                        try_connect()
                    elif event.unicode and event.unicode.isprintable():
                        globals()['pw_input'] += event.unicode

            elif event.type == pygame.MOUSEBUTTONDOWN:
                swipe_start_pos = physical_to_logical(event.pos)
                swipe_active = True

            elif event.type == pygame.MOUSEBUTTONUP:
                if swipe_active and swipe_start_pos is not None:
                    up_pos = physical_to_logical(event.pos)
                    dx = up_pos[0] - swipe_start_pos[0]
                    dy = up_pos[1] - swipe_start_pos[1]
                    distance = math.hypot(dx, dy)

                    if dy < -SWIPE_UP_THRESHOLD and abs(dy) > abs(dx) and state != STATE_HOME:
                        go_home()
                    elif distance < 12:
                        # treat as a tap/click
                        pos = up_pos
                        if state == STATE_HOME:
                            handle_home_click(pos)
                        elif state == STATE_SETTINGS:
                            handle_settings_click(pos)
                        elif state == STATE_WIFI:
                            handle_wifi_click(pos)
                        elif state == STATE_WIFI_PASSWORD:
                            handle_password_click(pos)
                swipe_active = False
                swipe_start_pos = None

        # ---------------- DRAW ----------------
        if state == STATE_HOME:
            draw_home_screen(screen, t)
        elif state == STATE_SETTINGS:
            draw_settings_screen(screen, mouse_pos)
        elif state == STATE_WIFI:
            draw_wifi_screen(screen, mouse_pos)
        elif state == STATE_WIFI_PASSWORD:
            draw_password_screen(screen, mouse_pos)

        # status bar on sub-screens too (skip on password screen to save space)
        if state in (STATE_SETTINGS, STATE_WIFI):
            pass  # header already drawn; status bar omitted to save vertical space

        # swipe-up hint indicator (small bar at very bottom, like iOS home bar)
        if state != STATE_HOME:
            bar = pygame.Rect(SCREEN_W // 2 - 50, SCREEN_H - 8, 100, 4)
            rounded_rect(screen, bar, (255, 255, 255, 140), 2)

        # ---------------- PRESENT ----------------
        if FULLSCREEN:
            # Rotate the portrait logical surface 90 degrees clockwise so
            # it displays correctly on the landscape physical panel when
            # the Pi is held like a phone (rotated 90 to the right).
            rotated = pygame.transform.rotate(screen, -90)
            physical_screen.blit(rotated, (0, 0))
        else:
            physical_screen.blit(screen, (0, 0))

        pygame.display.flip()
        clock.tick(FPS)

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()
