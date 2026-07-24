"""Firmware MicroPython du contrôleur d'accès (ESP32 simulé sur Wokwi).

Couche matérielle uniquement — toute la logique de décision vit dans
``fsm.py`` (testée par pytest, inchangée ici) :

- chaque bouton simule la trame envoyée par le lecteur de billets ;
- LED, buzzer et écran OLED reflètent ``outputs()`` ;
- le moniteur série trace chaque transition de la machine à états.

La boucle est non bloquante : le temps (``time.ticks_ms()``) est injecté
dans la FSM à chaque tour, jamais lu par elle.

Fichiers attendus à plat sur le flash : main.py, fsm.py, tickets.py,
ssd1306.py (voir wokwi/README.md pour l'installation).
"""

import time

import fsm
import ssd1306
import tickets
from machine import Pin, SoftI2C

# --- Matériel ---------------------------------------------------------------
i2c = SoftI2C(scl=Pin(22), sda=Pin(21))
oled = ssd1306.SSD1306_I2C(128, 64, i2c)

led_green = Pin(26, Pin.OUT)  # accès autorisé
led_red = Pin(27, Pin.OUT)  # accès refusé / erreur
buzzer = Pin(25, Pin.OUT)  # signal sonore de refus

# Chaque bouton "présente" un billet : (broche, trame envoyée par le lecteur).
BUTTONS = (
    (Pin(32, Pin.IN, Pin.PULL_UP), "TKT-0001"),  # billet valide
    (Pin(33, Pin.IN, Pin.PULL_UP), "TKT-0002"),  # billet déjà utilisé
    (Pin(14, Pin.IN, Pin.PULL_UP), "TKT-9999"),  # billet inconnu -> invalide
    (Pin(13, Pin.IN, Pin.PULL_UP), "GARBLED##"),  # trame corrompue -> erreur
)

# --- Contrôleur -------------------------------------------------------------
# Copie locale du registre, synchronisée avant l'ouverture des portes.
registry = tickets.TicketRegistry(
    {
        "TKT-0001": tickets.VALID,
        "TKT-0002": tickets.USED,
        "TKT-0003": tickets.REVOKED,
        "TKT-0004": tickets.VALID,
    }
)
ctrl = fsm.AccessController(registry, now_ms=time.ticks_ms())

# Sentinelle : ``None`` est déjà une trame illisible valide à tester.
_NO_SCAN = object()


def poll_buttons(last_pressed):
    """Détection de front descendant ; retourne la trame scannée ou ``_NO_SCAN``."""
    frame = _NO_SCAN
    for i, (pin, pin_frame) in enumerate(BUTTONS):
        pressed = pin.value() == 0  # pull-up : appuyé = niveau bas
        if pressed and not last_pressed[i]:
            frame = pin_frame
        last_pressed[i] = pressed
    return frame


def wrap(message, width=16):
    """Coupe le message en lignes de ``width`` caractères (police 8x8, 128 px)."""
    lines, line = [], ""
    for word in message.split():
        candidate = (line + " " + word).strip()
        if len(candidate) <= width:
            line = candidate
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def render(out, state):
    """Reflète les sorties de la FSM sur le matériel."""
    led_green.value(1 if out["green_led"] else 0)
    led_red.value(1 if out["red_led"] else 0)
    buzzer.value(1 if out["buzzer"] else 0)

    oled.fill(0)
    oled.text("ETAT: " + state, 0, 0)
    oled.hline(0, 12, 128, 1)
    for i, line in enumerate(wrap(out["message"])):
        oled.text(line, 0, 24 + 12 * i)
    oled.show()


def main():
    last_pressed = [False for _ in BUTTONS]
    previous = None
    print("[BOOT] Festival Access Controller - pret")

    while True:
        now = time.ticks_ms()

        frame = poll_buttons(last_pressed)
        if frame is not _NO_SCAN:
            print("[SCAN] trame recue:", repr(frame))
            ctrl.scan(frame, now)
        ctrl.tick(now)

        # Trace des transitions pour le moniteur série, puis purge
        # (mémoire bornée : indispensable sur microcontrôleur).
        for origin, event, target in ctrl.history:
            print("[FSM]", origin, "--(" + event + ")-->", target)
        del ctrl.history[:]

        out = ctrl.outputs()
        snapshot = (ctrl.state, out["message"])
        if snapshot != previous:  # ne redessine l'OLED qu'au changement
            render(out, ctrl.state)
            previous = snapshot

        time.sleep_ms(20)


main()
