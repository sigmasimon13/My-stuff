#!/usr/bin/env python3
import pygame
import sys
import math
import time
import subprocess
import shutil
import threading

# ---------------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------------
SCREEN_W, SCREEN_H = 320, 480
PHYSICAL_W, PHYSICAL_H = 480, 320
FULLSCREEN = True
FPS = 30

# Colors
WHITE = (255, 255, 255)
BLACK = (10, 10, 14)
ACCENT = (64, 156, 255)
GREEN = (70, 200, 120)
RED = (235, 90, 90)
GRAY = (140, 144, 156)
ROW_BG = (44, 47, 60)
ROW_BG_HOVER = (54, 58, 74)
TRACK_OFF = (90, 92, 102)

# ---------------------------------------------------------------------------
# AUDIO FIX (ALSA Error Suppression)
# ---------------------------------------------------------------------------
pygame.mixer.pre_init(44100, -16, 2, 2048)
pygame.init()
pygame.mixer.quit()

pygame.mouse.set_visible(False)
physical_screen = pygame.display.set_mode((PHYSICAL_W, PHYSICAL_H), pygame.FULLSCREEN if FULLSCREEN else 0)
screen = pygame.Surface((SCREEN_W, SCREEN_H))
clock = pygame.time.Clock()

FONT_SMALL = pygame.font.SysFont("arial", 14)
FONT_MED = pygame.font.SysFont("arial", 18, bold=True)
FONT_LARGE = pygame.font.SysFont("arial", 26, bold=True)

# ---------------------------------------------------------------------------
# WIFI & SETTINGS LOGIC
# ---------------------------------------------------------------------------
NMCLI = shutil.which("nmcli")

def get_active_ssid():
    if not NMCLI: return None
    res = subprocess.run(["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi"], capture_output=True, text=True)
    for line in res.stdout.splitlines():
        if line.startswith("yes:"): return line.split(":", 1)[1]
    return None

def connect_to_wifi(ssid, password):
    if not NMCLI: return False
    cmd = ["nmcli", "dev", "wifi", "connect", ssid, "password", password] if password else ["nmcli", "dev", "wifi", "connect", ssid]
    return subprocess.run(cmd).returncode == 0

# ---------------------------------------------------------------------------
# NAVIGATION STATE
# ---------------------------------------------------------------------------
STATE_HOME, STATE_SETTINGS, STATE_WIFI = "home", "settings", "wifi"
state = STATE_HOME
wifi_on = True
connected_ssid = get_active_ssid()

# ---------------------------------------------------------------------------
# MAIN LOOP
# ---------------------------------------------------------------------------
def main():
    global state, wifi_on, connected_ssid
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                running = False
            elif event.type == pygame.MOUSEBUTTONUP:
                # Basic touch navigation
                if state == STATE_HOME: state = STATE_SETTINGS
                elif state == STATE_SETTINGS: state = STATE_WIFI
                elif state == STATE_WIFI: state = STATE_HOME

        # Draw UI
        screen.fill(BLACK)
        if state == STATE_HOME:
            draw_text(screen, "HOME SCREEN", FONT_LARGE, WHITE, 160, 240, True)
        elif state == STATE_SETTINGS:
            draw_text(screen, "SETTINGS", FONT_LARGE, ACCENT, 160, 240, True)
        elif state == STATE_WIFI:
            draw_text(screen, f"WiFi: {connected_ssid or 'Not Connected'}", FONT_SMALL, GREEN, 160, 240, True)

        # Rotate and Render
        if FULLSCREEN:
            rotated = pygame.transform.rotate(screen, -90)
            physical_screen.blit(rotated, (0, 0))
        else:
            physical_screen.blit(screen, (0, 0))
        
        pygame.display.flip()
        clock.tick(FPS)

    pygame.quit()
    sys.exit()

def draw_text(surface, text, font, color, x, y, center=False):
    img = font.render(text, True, color)
    rect = img.get_rect()
    if center: rect.center = (x, y)
    surface.blit(img, rect)

if __name__ == "__main__":
    main()
