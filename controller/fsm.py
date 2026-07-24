"""Machine à états du contrôleur d'accès.

Écrit en Python pur compatible MicroPython (pas de ``enum`` ni de
``typing``, absents de MicroPython) : le même code est testé sous
pytest et exécuté sur l'ESP32 simulé.

La machine est définie par une table de transitions explicite
``(état, événement) -> état suivant`` : toute transition absente de la
table est impossible, quel que soit l'enchaînement des entrées.
"""

try:
    from controller import tickets
except ImportError:  # MicroPython : fichiers à plat sur le flash, pas de package
    import tickets

# --- États -----------------------------------------------------------------
IDLE = "IDLE"  # attente d'un billet
READING = "READING"  # décodage de la trame du lecteur
VALIDATING = "VALIDATING"  # consultation du registre
GRANTED = "GRANTED"  # accès autorisé (affichage temporaire)
DENIED = "DENIED"  # accès refusé (affichage temporaire)
ERROR = "ERROR"  # lecture illisible (affichage temporaire)

# --- Événements ------------------------------------------------------------
EV_SCAN = "SCAN"  # un billet est présenté au lecteur
EV_READ_OK = "READ_OK"  # trame décodée avec succès
EV_READ_FAIL = "READ_FAIL"  # trame absente ou corrompue
EV_TICKET_VALID = "TICKET_VALID"
EV_TICKET_INVALID = "TICKET_INVALID"  # billet inconnu ou révoqué
EV_TICKET_USED = "TICKET_USED"  # billet déjà consommé
EV_TIMEOUT = "TIMEOUT"  # fin d'affichage du résultat

# --- Table de transitions ---------------------------------------------------
TRANSITIONS = {
    (IDLE, EV_SCAN): READING,
    (READING, EV_READ_OK): VALIDATING,
    (READING, EV_READ_FAIL): ERROR,
    (VALIDATING, EV_TICKET_VALID): GRANTED,
    (VALIDATING, EV_TICKET_INVALID): DENIED,
    (VALIDATING, EV_TICKET_USED): DENIED,
    (GRANTED, EV_TIMEOUT): IDLE,
    (DENIED, EV_TIMEOUT): IDLE,
    (ERROR, EV_TIMEOUT): IDLE,
}

# Motifs de refus (affinent le message sans ajouter d'état).
REASON_INVALID = "invalid"
REASON_USED = "already_used"

# Préfixe attendu des trames émises par le lecteur de billets.
FRAME_PREFIX = "TKT-"


def decode_frame(frame):
    """Décode une trame du lecteur ; ``None`` si elle est illisible.

    Une lecture ratée (badge retiré trop vite, QR endommagé...) se
    traduit par une trame absente, vide ou sans le préfixe attendu.
    """
    if not isinstance(frame, str):
        return None
    if not frame.startswith(FRAME_PREFIX) or len(frame) <= len(FRAME_PREFIX):
        return None
    return frame


class AccessController:
    """Contrôleur d'accès piloté par événements.

    La couche matérielle appelle :

    - ``scan(frame, now_ms)`` quand le lecteur reçoit une trame ;
    - ``tick(now_ms)`` à chaque tour de boucle (retour automatique en
      ``IDLE`` une fois le résultat affiché) ;
    - ``outputs()`` pour rafraîchir LED, buzzer et écran.

    Le temps est toujours injecté (jamais lu ici) : la boucle reste non
    bloquante et les tests pilotent l'horloge.
    """

    def __init__(self, registry, now_ms=0, display_ms=3000):
        self._registry = registry
        self._display_ms = display_ms
        self.state = IDLE
        self._state_since = now_ms
        self.reason = None
        self.history = []  # liste de (état, événement, état suivant)

    # -- Entrées ------------------------------------------------------------
    def scan(self, frame, now_ms):
        """Traite la présentation d'un billet.

        Ignorée hors ``IDLE`` : le lecteur est inactif pendant
        l'affichage d'une décision.
        """
        if self.state != IDLE:
            return
        self.reason = None
        self._transition(EV_SCAN, now_ms)

        ticket_id = decode_frame(frame)
        if ticket_id is None:
            self._transition(EV_READ_FAIL, now_ms)
            return
        self._transition(EV_READ_OK, now_ms)

        status = self._registry.status_of(ticket_id)
        if status == tickets.VALID:
            self._registry.mark_used(ticket_id)
            self._transition(EV_TICKET_VALID, now_ms)
        elif status == tickets.USED:
            self.reason = REASON_USED
            self._transition(EV_TICKET_USED, now_ms)
        else:  # inconnu ou révoqué
            self.reason = REASON_INVALID
            self._transition(EV_TICKET_INVALID, now_ms)

    def tick(self, now_ms):
        """Retour automatique à l'état initial après affichage du résultat."""
        displaying = self.state in (GRANTED, DENIED, ERROR)
        if displaying and now_ms - self._state_since >= self._display_ms:
            self.reason = None
            self._transition(EV_TIMEOUT, now_ms)

    # -- Sorties ------------------------------------------------------------
    def outputs(self):
        """Sorties physiques correspondant à l'état courant."""
        green, red, buzzer = False, False, False
        if self.state == IDLE:
            message = "PRESENTEZ VOTRE BILLET"
        elif self.state == GRANTED:
            green, message = True, "ACCES AUTORISE"
        elif self.state == DENIED:
            red, buzzer = True, True
            message = "BILLET DEJA UTILISE" if self.reason == REASON_USED else "BILLET INVALIDE"
        elif self.state == ERROR:
            red, message = True, "ERREUR LECTURE - REESSAYEZ"
        else:  # READING / VALIDATING : transitoires
            message = "VERIFICATION..."
        return {"green_led": green, "red_led": red, "buzzer": buzzer, "message": message}

    # -- Interne ------------------------------------------------------------
    def _transition(self, event, now_ms):
        """Applique la table ; une transition non déclarée est impossible."""
        next_state = TRANSITIONS.get((self.state, event))
        if next_state is None:
            return
        self.history.append((self.state, event, next_state))
        self.state = next_state
        self._state_since = now_ms
