"""Tests des scénarios exigés par le sujet.

Chaque cas du sujet a son test : billet valide, billet invalide,
billet déjà utilisé, erreur de lecture, retour à l'état initial.
L'horloge est simulée en passant ``now_ms`` explicitement.
"""

import pytest

from controller import fsm, tickets

DISPLAY_MS = 3000


@pytest.fixture
def controller():
    registry = tickets.TicketRegistry(
        {
            "TKT-0001": tickets.VALID,
            "TKT-0002": tickets.USED,
            "TKT-0003": tickets.REVOKED,
        }
    )
    return fsm.AccessController(registry, now_ms=0, display_ms=DISPLAY_MS)


# --- Cas 1 : billet valide -> accès autorisé --------------------------------
def test_billet_valide_acces_autorise(controller):
    controller.scan("TKT-0001", now_ms=0)

    assert controller.state == fsm.GRANTED
    out = controller.outputs()
    assert out["green_led"] is True
    assert out["red_led"] is False
    assert out["buzzer"] is False
    assert out["message"] == "ACCES AUTORISE"


# --- Cas 2 : billet invalide -> accès refusé --------------------------------
def test_billet_inconnu_acces_refuse(controller):
    controller.scan("TKT-9999", now_ms=0)  # absent du registre

    assert controller.state == fsm.DENIED
    out = controller.outputs()
    assert out["red_led"] is True
    assert out["buzzer"] is True
    assert out["message"] == "BILLET INVALIDE"


def test_billet_revoque_acces_refuse(controller):
    controller.scan("TKT-0003", now_ms=0)

    assert controller.state == fsm.DENIED
    assert controller.outputs()["message"] == "BILLET INVALIDE"


# --- Cas 3 : billet déjà utilisé -> accès refusé ----------------------------
def test_billet_deja_utilise_acces_refuse(controller):
    controller.scan("TKT-0002", now_ms=0)

    assert controller.state == fsm.DENIED
    assert controller.outputs()["message"] == "BILLET DEJA UTILISE"


def test_billet_valide_puis_represente_est_refuse(controller):
    """Un billet accepté est consommé : le second passage est refusé."""
    controller.scan("TKT-0001", now_ms=0)
    assert controller.state == fsm.GRANTED

    controller.tick(now_ms=DISPLAY_MS)  # retour en IDLE
    controller.scan("TKT-0001", now_ms=DISPLAY_MS)

    assert controller.state == fsm.DENIED
    assert controller.outputs()["message"] == "BILLET DEJA UTILISE"


# --- Cas 4 : erreur de lecture ----------------------------------------------
@pytest.mark.parametrize("frame", [None, "", "GARBLED##", "TKT-"])
def test_lecture_illisible_signale_une_erreur(controller, frame):
    controller.scan(frame, now_ms=0)

    assert controller.state == fsm.ERROR
    out = controller.outputs()
    assert out["red_led"] is True
    assert out["message"] == "ERREUR LECTURE - REESSAYEZ"


def test_apres_erreur_un_nouveau_scan_est_possible(controller):
    controller.scan(None, now_ms=0)
    controller.tick(now_ms=DISPLAY_MS)
    controller.scan("TKT-0001", now_ms=DISPLAY_MS)

    assert controller.state == fsm.GRANTED


# --- Cas 5 : retour à l'état initial après décision -------------------------
@pytest.mark.parametrize("frame", ["TKT-0001", "TKT-9999", "TKT-0002", None])
def test_retour_a_idle_apres_chaque_decision(controller, frame):
    controller.scan(frame, now_ms=0)
    assert controller.state in (fsm.GRANTED, fsm.DENIED, fsm.ERROR)

    controller.tick(now_ms=DISPLAY_MS - 1)
    assert controller.state != fsm.IDLE  # affichage encore en cours

    controller.tick(now_ms=DISPLAY_MS)
    assert controller.state == fsm.IDLE
    out = controller.outputs()
    assert out == {
        "green_led": False,
        "red_led": False,
        "buzzer": False,
        "message": "PRESENTEZ VOTRE BILLET",
    }


# --- Cas limites supplémentaires --------------------------------------------
def test_tick_en_idle_ne_fait_rien(controller):
    """Aucun timeout à appliquer tant qu'aucune décision n'est affichée."""
    controller.tick(now_ms=10 * DISPLAY_MS)

    assert controller.state == fsm.IDLE
    assert controller.history == []


@pytest.mark.parametrize("frame", [1234, b"TKT-0001", ["TKT-0001"], 0.5])
def test_trame_de_type_inattendu_est_une_erreur_de_lecture(controller, frame):
    """Le décodeur ne fait confiance à rien d'autre qu'une chaîne bien formée."""
    controller.scan(frame, now_ms=0)

    assert controller.state == fsm.ERROR


def test_un_refus_ne_modifie_pas_le_registre(controller):
    """Seul un accès accordé consomme le billet."""
    controller.scan("TKT-0003", now_ms=0)  # révoqué -> refusé

    assert controller._registry.status_of("TKT-0003") == tickets.REVOKED


def test_scenario_file_de_visiteurs(controller):
    """Bout en bout : plusieurs visiteurs se succèdent au portique."""
    t = 0

    # Visiteur 1 : billet valide -> entre.
    controller.scan("TKT-0001", now_ms=t)
    assert controller.outputs()["message"] == "ACCES AUTORISE"
    t += DISPLAY_MS
    controller.tick(now_ms=t)

    # Visiteur 2 : réutilise le billet du visiteur 1 -> refusé.
    controller.scan("TKT-0001", now_ms=t)
    assert controller.outputs()["message"] == "BILLET DEJA UTILISE"
    t += DISPLAY_MS
    controller.tick(now_ms=t)

    # Visiteur 3 : QR froissé, lecture ratée...
    controller.scan("GARBLED##", now_ms=t)
    assert controller.outputs()["message"] == "ERREUR LECTURE - REESSAYEZ"
    t += DISPLAY_MS
    controller.tick(now_ms=t)

    # ... puis re-scan réussi : billet inconnu -> refusé.
    controller.scan("TKT-4242", now_ms=t)
    assert controller.outputs()["message"] == "BILLET INVALIDE"
    t += DISPLAY_MS
    controller.tick(now_ms=t)

    # Le portique est revenu à l'état initial, prêt pour la suite.
    assert controller.state == fsm.IDLE
    assert controller.outputs()["message"] == "PRESENTEZ VOTRE BILLET"


# --- Registre de billets -----------------------------------------------------
def test_registre_billet_inconnu_retourne_none():
    registry = tickets.TicketRegistry({"TKT-0001": tickets.VALID})

    assert registry.status_of("TKT-9999") is None


def test_registre_mark_used_consomme_le_billet():
    registry = tickets.TicketRegistry({"TKT-0001": tickets.VALID})
    registry.mark_used("TKT-0001")

    assert registry.status_of("TKT-0001") == tickets.USED


# --- Robustesse de la machine à états ---------------------------------------
def test_scan_ignore_pendant_l_affichage(controller):
    """Le lecteur est inactif tant que la décision est affichée."""
    controller.scan("TKT-9999", now_ms=0)
    assert controller.state == fsm.DENIED

    controller.scan("TKT-0001", now_ms=100)  # pendant l'affichage du refus

    assert controller.state == fsm.DENIED
    # Le billet valide n'a pas été consommé par ce scan ignoré.
    assert controller._registry.status_of("TKT-0001") == tickets.VALID


def test_historique_des_transitions_billet_valide(controller):
    """Le chemin complet IDLE -> ... -> GRANTED est tracé."""
    controller.scan("TKT-0001", now_ms=0)

    assert controller.history == [
        (fsm.IDLE, fsm.EV_SCAN, fsm.READING),
        (fsm.READING, fsm.EV_READ_OK, fsm.VALIDATING),
        (fsm.VALIDATING, fsm.EV_TICKET_VALID, fsm.GRANTED),
    ]


def test_toute_transition_de_la_table_part_d_un_etat_connu():
    """La table ne référence que des états déclarés (garde-fou)."""
    states = {fsm.IDLE, fsm.READING, fsm.VALIDATING, fsm.GRANTED, fsm.DENIED, fsm.ERROR}
    for (state, _event), next_state in fsm.TRANSITIONS.items():
        assert state in states
        assert next_state in states
