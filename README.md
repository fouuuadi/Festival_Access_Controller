# Festival Access Controller

Simulation d'un contrôleur d'accès embarqué pour une exposition du festival
international de photographie de Paris — sujet de rattrapage HETIC, bloc
**Microcontrôleurs**.

Un microcontrôleur (ESP32 simulé) reçoit une demande d'entrée, vérifie l'état
du billet, applique une **machine à états explicite** et produit un retour
clair pour l'agent d'accueil (LED, buzzer, écran).

## Architecture

```
controller/   Code embarqué : machine à états pure (aucune dépendance)
tests/        Tests pytest des scénarios exigés par le sujet
wokwi/        Simulation ESP32 (firmware MicroPython + câblage virtuel)
docs/         Documentation technique (diagramme d'états, scénarios, captures)
```

📄 **[Documentation technique complète](docs/documentation-technique.md)** —
architecture, diagramme d'états, scénarios illustrés, données d'exemple.

Le cœur (`controller/fsm.py`) est écrit en Python pur compatible MicroPython :
le même code est testé sur machine (pytest) et exécuté sur l'ESP32 simulé
(Wokwi).

## Cas couverts

| Scénario | Résultat attendu |
|---|---|
| Billet valide | Accès autorisé |
| Billet invalide | Accès refusé |
| Billet déjà utilisé | Accès refusé |
| Erreur de lecture | Erreur signalée, nouveau scan possible |
| Après décision | Retour automatique à l'état initial |

## Lancer les tests

Rien à installer pour lire ou simuler le projet. Pour exécuter les tests :

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

Lint :

```bash
ruff check .
```

## Simulation Wokwi

Le contrôleur tourne sur un ESP32 simulé dans le navigateur : 4 boutons
présentent les billets (valide, déjà utilisé, inconnu, trame corrompue),
LED + buzzer + écran OLED restituent la décision, et le moniteur série
trace chaque transition de la machine à états.

**▶ Démo en ligne (rien à installer) :
<https://wokwi.com/projects/470454122136604673>**

Instructions détaillées et câblage : [`wokwi/README.md`](wokwi/README.md).
