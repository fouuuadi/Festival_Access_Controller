# Simulation Wokwi (ESP32 + MicroPython)

Simulation du contrôleur d'accès sur un ESP32 virtuel — aucun matériel ni
installation nécessaire, tout tourne dans le navigateur.

## Démo en ligne

Projet prêt à l'emploi : **<https://wokwi.com/projects/470454122136604673>**
— ouvrir le lien puis cliquer sur ▶.

## Recréer le projet depuis ce dépôt

1. Ouvrir [wokwi.com](https://wokwi.com) → **New Project** → **ESP32** →
   modèle **MicroPython** (vierge).
2. Remplacer le contenu de `diagram.json` du projet Wokwi par celui de
   [`diagram.json`](diagram.json).
3. Ajouter les fichiers suivants au projet (bouton *Add file*, tous **à la
   racine**) :

   | Fichier Wokwi | Source dans ce dépôt |
   |---|---|
   | `main.py` | `wokwi/main.py` |
   | `ssd1306.py` | `wokwi/ssd1306.py` |
   | `fsm.py` | `controller/fsm.py` |
   | `tickets.py` | `controller/tickets.py` |

4. Lancer avec le bouton ▶.

> Si l'éditeur Wokwi signale une broche inconnue dans `diagram.json`
> (les noms varient légèrement selon les versions de la carte), recâbler
> le fil en question directement dans l'éditeur graphique.

## Piloter la démo

Chaque bouton simule la présentation d'un billet au lecteur :

| Bouton | Trame envoyée | Résultat attendu |
|---|---|---|
| 🟢 Billet valide | `TKT-0001` | LED verte, « ACCES AUTORISE » (au 2ᵉ appui : refusé, billet consommé) |
| 🟡 Déjà utilisé | `TKT-0002` | LED rouge + buzzer, « BILLET DEJA UTILISE » |
| 🔴 Billet inconnu | `TKT-9999` | LED rouge + buzzer, « BILLET INVALIDE » |
| 🔵 Erreur lecture | `GARBLED##` | LED rouge, « ERREUR LECTURE - REESSAYEZ » |

Après chaque décision, l'affichage reste 3 secondes puis le contrôleur
revient à l'état initial (« PRESENTEZ VOTRE BILLET ») — les scans sont
ignorés pendant l'affichage, comme sur un portique réel.

## Câblage

| Périphérique | Broches ESP32 |
|---|---|
| OLED SSD1306 (I2C) | SDA 21, SCL 22 |
| LED verte (autorisé) | 26 (via 220 Ω) |
| LED rouge (refusé/erreur) | 27 (via 220 Ω) |
| Buzzer | 25 |
| Boutons | 32, 33, 14, 13 (pull-up interne, actif bas) |

## Moniteur série

Chaque transition de la machine à états est tracée :

```
[BOOT] Festival Access Controller - pret
[SCAN] trame recue: 'TKT-0001'
[FSM] IDLE --(SCAN)--> READING
[FSM] READING --(READ_OK)--> VALIDATING
[FSM] VALIDATING --(TICKET_VALID)--> GRANTED
[FSM] GRANTED --(TIMEOUT)--> IDLE
```

## Limites connues (simulation)

- `time.ticks_ms()` déborde après ~12 jours ; un firmware de production
  utiliserait `time.ticks_diff()`. Sans impact sur une session de
  simulation.
- Le buzzer sonne en continu pendant les 3 s d'affichage d'un refus ; un
  produit réel émettrait un motif court (bip-bip) via PWM.
