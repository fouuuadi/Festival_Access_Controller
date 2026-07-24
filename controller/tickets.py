"""Registre local des billets embarqué dans le contrôleur.

Un contrôleur d'accès réel embarque une copie locale de la liste des
billets (synchronisée avant l'ouverture) : la décision doit rester
possible même sans réseau. Ici, un simple dictionnaire en mémoire.
"""

# Statuts possibles d'un billet connu du registre.
VALID = "valid"
USED = "used"
REVOKED = "revoked"


class TicketRegistry:
    """Table locale ``identifiant -> statut`` des billets."""

    def __init__(self, tickets):
        self._tickets = dict(tickets)

    def status_of(self, ticket_id):
        """Retourne le statut du billet, ou ``None`` s'il est inconnu."""
        return self._tickets.get(ticket_id)

    def mark_used(self, ticket_id):
        """Marque un billet comme consommé (appelé quand l'accès est accordé)."""
        self._tickets[ticket_id] = USED
