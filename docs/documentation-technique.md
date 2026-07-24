# Festival Access Controller — Documentation technique

Sujet de rattrapage HETIC — bloc **Microcontrôleurs**
Fouad Lamnaouar

- Dépôt : <https://github.com/fouuuadi/Festival_Access_Controller>
- Démo en ligne (ESP32 simulé, rien à installer) :
  <https://wokwi.com/projects/470454122136604673>

---

## 1. Objectif

Simuler le fonctionnement d'un contrôleur d'accès pour une exposition du
festival, sans matériel physique : un microcontrôleur reçoit une demande
d'entrée, vérifie l'état du billet, applique une **machine à états
explicite** et produit un retour clair pour l'agent d'accueil et le
visiteur.

Les cinq cas exigés sont vérifiables à la fois par les **tests
automatisés** (pytest, exécutés en CI) et par la **simulation
interactive** (ESP32 sur Wokwi) :

1. billet valide → accès autorisé ;
2. billet invalide → accès refusé ;
3. billet déjà utilisé → accès refusé ;
4. erreur de lecture → erreur signalée, nouveau scan possible ;
5. retour à l'état initial après chaque décision.

## 2. Architecture

Le projet sépare strictement la **logique de décision** (portable,
testable) de la **couche matérielle** (spécifique à la carte) :

```
┌────────────────────────── ESP32 (simulé) ──────────────────────────┐
│                                                                    │
│  wokwi/main.py — couche matérielle                                 │
│  ┌──────────┐   trame    ┌──────────────────┐   outputs()  ┌────┐  │
│  │ 4 boutons ├──────────▶│ controller/fsm.py ├─────────────▶ LED │  │
│  │ (lecteur) │  scan()   │ machine à états   │              │OLED│  │
│  └──────────┘           │        │          │              │buzz│  │
│                          │        ▼          │              └────┘  │
│   time.ticks_ms() ──────▶│ controller/       │                     │
│        tick()            │ tickets.py        │──▶ moniteur série   │
│                          │ (registre local)  │    (transitions)    │
│                          └──────────────────┘                     │
└────────────────────────────────────────────────────────────────────┘
```

| Module | Rôle | Dépendances |
|---|---|---|
| `controller/fsm.py` | Machine à états, décodage de trame, sorties logiques | Aucune (Python pur, compatible MicroPython) |
| `controller/tickets.py` | Registre local des billets | Aucune |
| `wokwi/main.py` | Firmware : boutons, LED, buzzer, OLED, boucle principale | `machine`, `ssd1306` (MicroPython) |
| `tests/test_fsm.py` | 26 tests des scénarios exigés et cas limites | pytest |

Choix de conception notables :

- **Le cœur est identique sur machine et sur cible** : `fsm.py` ne
  contient ni `enum` ni `typing` (absents de MicroPython) ; le même
  fichier est testé par pytest et exécuté sur l'ESP32.
- **Le temps est injecté, jamais lu** : la FSM reçoit `now_ms` en
  paramètre (`scan(frame, now_ms)`, `tick(now_ms)`). La boucle du
  firmware reste non bloquante (aucun `sleep` pendant une décision) et
  les tests pilotent l'horloge sans attente réelle.
- **Décision locale** : le registre des billets est embarqué en mémoire
  (copie synchronisée avant l'ouverture) — le portique fonctionne sans
  réseau, comme un contrôleur d'accès réel.

## 3. Machine à états

### 3.1 Diagramme

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> READING : SCAN
    READING --> VALIDATING : READ_OK
    READING --> ERROR : READ_FAIL
    VALIDATING --> GRANTED : TICKET_VALID
    VALIDATING --> DENIED : TICKET_INVALID
    VALIDATING --> DENIED : TICKET_USED
    GRANTED --> IDLE : TIMEOUT (3 s)
    DENIED --> IDLE : TIMEOUT (3 s)
    ERROR --> IDLE : TIMEOUT (3 s)
```

### 3.2 États

| État | Description | Sorties |
|---|---|---|
| `IDLE` | Attente d'un billet (état initial) | Écran : « PRESENTEZ VOTRE BILLET », LED éteintes |
| `READING` | Décodage de la trame reçue du lecteur | Transitoire (« VERIFICATION... ») |
| `VALIDATING` | Consultation du registre local | Transitoire (« VERIFICATION... ») |
| `GRANTED` | Accès autorisé, billet consommé | LED **verte**, « ACCES AUTORISE » |
| `DENIED` | Accès refusé (invalide **ou** déjà utilisé) | LED **rouge** + buzzer, message selon le motif |
| `ERROR` | Trame illisible | LED **rouge**, « ERREUR LECTURE - REESSAYEZ » |

`READING` et `VALIDATING` sont quasi instantanés en simulation, mais
existent comme états à part entière : sur un matériel réel, la lecture
(trame UART/NFC) et la validation (registre volumineux, éventuel appel
réseau) prennent un temps mesurable.

### 3.3 Événements

| Événement | Déclencheur |
|---|---|
| `SCAN` | Un billet est présenté au lecteur |
| `READ_OK` / `READ_FAIL` | Résultat du décodage de la trame |
| `TICKET_VALID` / `TICKET_INVALID` / `TICKET_USED` | Réponse du registre |
| `TIMEOUT` | 3 s écoulées depuis l'affichage de la décision |

### 3.4 Table de transitions

La machine est **définie par une table explicite** — toute transition
absente de la table est impossible, quel que soit l'enchaînement des
entrées (`controller/fsm.py`) :

| État courant | Événement | État suivant |
|---|---|---|
| `IDLE` | `SCAN` | `READING` |
| `READING` | `READ_OK` | `VALIDATING` |
| `READING` | `READ_FAIL` | `ERROR` |
| `VALIDATING` | `TICKET_VALID` | `GRANTED` |
| `VALIDATING` | `TICKET_INVALID` | `DENIED` |
| `VALIDATING` | `TICKET_USED` | `DENIED` |
| `GRANTED` | `TIMEOUT` | `IDLE` |
| `DENIED` | `TIMEOUT` | `IDLE` |
| `ERROR` | `TIMEOUT` | `IDLE` |

Deux invariants en découlent :

- un scan présenté hors `IDLE` est **ignoré** (le couple
  `(GRANTED, SCAN)` n'existe pas dans la table) : le lecteur est inactif
  pendant l'affichage d'une décision, comme sur un portique réel ;
- « déjà utilisé » et « invalide » partagent l'état `DENIED` : c'est le
  *motif* (`reason`) qui affine le message affiché, pas un état
  supplémentaire — la machine reste minimale.

## 4. Entrées et sorties simulées

### 4.1 Entrées — trames du lecteur

Le lecteur de billets est simulé par 4 boutons ; chacun envoie une trame
comme le ferait un lecteur QR/NFC :

| Bouton | Trame émise | Interprétation |
|---|---|---|
| 🟢 Billet valide | `"TKT-0001"` | Présent au registre, statut `valid` |
| 🟡 Déjà utilisé | `"TKT-0002"` | Présent au registre, statut `used` |
| 🔴 Billet inconnu | `"TKT-9999"` | Absent du registre → invalide |
| 🔵 Erreur lecture | `"GARBLED##"` | Préfixe `TKT-` absent → trame corrompue |

Une trame est jugée **illisible** si elle n'est pas une chaîne, est
vide, ou ne commence pas par le préfixe `TKT-` (billet retiré trop
vite, QR endommagé, parasite sur la liaison...).

### 4.2 Exemple de données — registre embarqué

```python
{
    "TKT-0001": "valid",    # jamais utilisé
    "TKT-0002": "used",     # déjà consommé
    "TKT-0003": "revoked",  # révoqué (remboursement, fraude)
    "TKT-0004": "valid",
}
# Tout identifiant absent du registre est invalide.
```

Lorsqu'un accès est accordé, le billet passe immédiatement à `used`
dans le registre : une seconde présentation du même billet est refusée.

### 4.3 Sorties

| Sortie | Broche ESP32 | Rôle |
|---|---|---|
| LED verte | 26 | Accès autorisé |
| LED rouge | 27 | Accès refusé ou erreur |
| Buzzer | 25 | Signal sonore de refus |
| OLED SSD1306 (I2C) | SDA 21 / SCL 22 | État courant + message pour l'agent/le visiteur |
| Moniteur série | UART0 | Trace de chaque transition (journal technique) |

## 5. Scénarios vérifiés

Chaque scénario ci-dessous est couvert par un test automatisé
(`tests/test_fsm.py`) **et** reproduit dans la simulation (captures).

### 5.1 État initial

Au démarrage, le contrôleur affiche l'invite d'attente, LED éteintes.

![État initial](captures/01-etat-initial.png)

### 5.2 Billet valide → accès autorisé

```
[SCAN] trame recue: 'TKT-0001'
[FSM] IDLE --(SCAN)--> READING
[FSM] READING --(READ_OK)--> VALIDATING
[FSM] VALIDATING --(TICKET_VALID)--> GRANTED
[FSM] GRANTED --(TIMEOUT)--> IDLE
```

LED verte, « ACCES AUTORISE » pendant 3 s, puis retour à l'attente.
Le billet `TKT-0001` est marqué `used` à l'instant de l'autorisation.

![Billet valide](captures/02-billet-valide.png)

### 5.3 Billet déjà utilisé → accès refusé

Le même `TKT-0001` re-présenté après le passage (ou `TKT-0002`, déjà
consommé dans le registre initial) :

```
[SCAN] trame recue: 'TKT-0002'
[FSM] IDLE --(SCAN)--> READING
[FSM] READING --(READ_OK)--> VALIDATING
[FSM] VALIDATING --(TICKET_USED)--> DENIED
[FSM] DENIED --(TIMEOUT)--> IDLE
```

LED rouge + buzzer, « BILLET DEJA UTILISE ».

![Billet déjà utilisé](captures/03-billet-deja-utilise.png)

### 5.4 Billet invalide → accès refusé

`TKT-9999` est bien formé mais absent du registre :

```
[SCAN] trame recue: 'TKT-9999'
[FSM] IDLE --(SCAN)--> READING
[FSM] READING --(READ_OK)--> VALIDATING
[FSM] VALIDATING --(TICKET_INVALID)--> DENIED
[FSM] DENIED --(TIMEOUT)--> IDLE
```

LED rouge + buzzer, « BILLET INVALIDE ». Un billet `revoked` suit le
même chemin.

![Billet invalide](captures/04-billet-invalide.png)

### 5.5 Erreur de lecture

`GARBLED##` ne porte pas le préfixe attendu — le décodage échoue avant
toute consultation du registre :

```
[SCAN] trame recue: 'GARBLED##'
[FSM] IDLE --(SCAN)--> READING
[FSM] READING --(READ_FAIL)--> ERROR
[FSM] ERROR --(TIMEOUT)--> IDLE
```

LED rouge, « ERREUR LECTURE - REESSAYEZ » ; le visiteur peut
re-présenter son billet après le retour en `IDLE`.

![Erreur de lecture](captures/05-erreur-lecture.png)

### 5.6 Retour à l'état initial

Visible à la fin de chaque journal ci-dessus (`--(TIMEOUT)--> IDLE`) :
après 3 s d'affichage, la machine revient en `IDLE` et l'écran
réaffiche « PRESENTEZ VOTRE BILLET ». Le test
`test_retour_a_idle_apres_chaque_decision` le vérifie pour les quatre
décisions possibles, y compris à la milliseconde près (à
`t = 2999 ms`, l'affichage est encore actif ; à `t = 3000 ms`, retour
en `IDLE`).

> **Distinction importante** : le retour à l'état initial réinitialise
> la *machine à états*, pas les *données*. Un billet consommé reste
> consommé — c'est précisément ce qui empêche la réutilisation d'un
> billet (scénario 5.3).

## 6. Scénarios d'erreurs et robustesse

Au-delà des cas nominaux, les tests couvrent :

| Situation | Comportement vérifié |
|---|---|
| Trame `None`, vide, ou sans préfixe (`""`, `"GARBLED##"`, `"TKT-"`) | → `ERROR`, jamais de plantage |
| Trame de type inattendu (`1234`, `b"TKT-0001"`, liste, flottant) | → `ERROR` (le décodeur ne fait confiance à rien) |
| Scan pendant l'affichage d'une décision | Ignoré ; le billet présenté n'est **pas** consommé |
| Refus (invalide/révoqué/déjà utilisé) | Le registre n'est pas modifié |
| `tick()` répété en `IDLE` | Sans effet (aucune transition parasite) |
| File de visiteurs enchaînés (valide → fraude → erreur → inconnu) | Chaque décision est correcte, retour en `IDLE` entre chaque |

## 7. Tests et intégration continue

```bash
pip install -r requirements-dev.txt
pytest        # 26 tests
ruff check .  # lint
```

Chaque *pull request* déclenche la CI GitHub Actions
(`.github/workflows/ci.yml`) : lint `ruff` + tests `pytest` sur
Python 3.12. Le développement a suivi un flux branches + PR (squelette
→ FSM → simulation → documentation).

## 8. Limites connues et évolutions possibles

- `time.ticks_ms()` déborde après ~12 jours ; un firmware de production
  utiliserait `time.ticks_diff()` (sans impact sur la simulation).
- Le buzzer sonne en continu pendant les 3 s de refus ; un produit réel
  émettrait un motif court via PWM.
- Le registre vit en RAM : une coupure de courant perd l'état des
  billets consommés. Piste : journalisation en flash ou
  resynchronisation réseau périodique.
- Évolutions naturelles : anti-passback temporisé, compteur d'affluence
  (jauge de la salle), synchronisation MQTT avec la billetterie.
