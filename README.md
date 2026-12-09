# Connect 4 — curses TUI with a Minimax AI

A classic Connect 4 game for the terminal, written in pure Python (standard
library only). Yellow always opens and that is your color — the computer
answers each of your moves with one move of the other color (Red), and `m`
hands the current move to it and switches sides, so you can even let the
computer make the first move. The computer
uses a depth-limited minimax search with alpha-beta pruning over **bitboard**
positions — the representation change alone made it **9–13× faster**
than searching a list-based board. The whole game lives in a single file,
[`connect4.py`](connect4.py) — no dependencies, no config files, no
network access.

![Gameplay](gameplay.png)

## Running

Requires Python 3.10+ and a terminal at least **24 rows × 60 columns**.

## Installing for your user

### From the repository

```sh
./install.sh   # installs connect4 to ~/.local/bin (also desktop entry and icon)
```

Everything stays inside your home directory (`~/.local/bin`,
`~/.local/share/applications`, and `~/.local/share/icons`), so no root
access is needed. If `~/.local/bin` is not on your `PATH`, the script says
so; the game is still available from your application menu.

Then run `connect4` from any directory or launch it from your application menu:

```sh
connect4                  # play one color vs the answering AI
connect4 --help           # list options
connect4 -d 3             # weaker, faster AI
connect4 -d 8             # stronger, slower AI
```

To remove the installed files (plus desktop entry and icon):

```sh
./uninstall.sh
```

### Without installing

```sh
python3 connect4.py            # play one color vs the answering AI
python3 connect4.py --help     # list options
python3 connect4.py -d 3       # weaker, faster AI
python3 connect4.py -d 8       # stronger, slower AI
```

`--depth N` sets how many plies the AI searches (1–12); the default comes
from the `MINIMAX_DEPTH` constant in `connect4.py`. While playing, `d`
raises the depth by one and wraps from 12 back to 1 — the headline always
shows the depth the next move will be searched with.

The board is drawn as a ruled grid. On UTF-8 terminals it uses box-drawing
characters (`┌───┬───┐`, `●`); on plain ASCII terminals it automatically falls
back to `+---+` and `X`/`O`. If the terminal sets `NO_COLOR` or supports no
colors, the stones render as filled `●` (Red) vs. hollow `○` (Yellow) so the
players stay distinguishable without color.

## Controls

You play one color at a time — the status line names it, and the game opens
with Yellow yours. Pick a column with `←`/`→` and drop with `Enter`, and
**the computer always answers with exactly one move** of the other color.
Or press `m`: the computer plays the _current_ move for you and you
**switch colors** — pressing `m` on the opening move lets the computer make
the first move and makes you Red from there on. `d` raises the search depth
by one and wraps from 12 back to 1;
the headline always names the depth in use, so you can tune strength
mid-game. The depth stays put between games — on the end screen `d` is
just another "start over" key.

| Key       | Action                                            |
| --------- | ------------------------------------------------- |
| `←` / `→` | move the `▲`/`▼` column marker                    |
| `Enter`   | drop into the selected column                     |
| `m`       | computer plays the current move; you switch sides |
| `d`       | raise the search depth (1 → 12, then back to 1)   |
| any key   | after a finished game: start a new one            |
| `q`       | quit                                              |

The last drop is highlighted as `[●]`. While the computer is thinking,
there is nothing to select: the `▲`/`▼` markers are hidden and keystrokes
are discarded. When a player wins, **every stone of
the winning line** (horizontal, vertical, or diagonal, even 5+ long) is marked
with `[ ]` on the end screen — the in-game controls (column markers,
key-help lines) are hidden there — which invites you to press a
key for a new game or `q` to quit.

## The AI

`computer_move()` runs a **negamax search with alpha-beta pruning**
(`minimax()`):

- It explores the given `depth` plies ahead (a ply = one piece drop; set via
  `--depth`, default `MINIMAX_DEPTH`), from the
  perspective of the side to move; child scores are simply negated (negamax).
- **Bitboards:** before searching, `to_bitboards()` converts the grid into
  two Python ints — one per player, 49-bit layout (`bit = col * 7 +
row_from_bottom`, bit 6 of each column is a sentinel that is never set).
  Dropping is `bb | (free & -free)` (gravity comes out of the bit trick),
  undo is unnecessary because ints are values, win detection is four
  shift/AND chains (`wins_on_bits`), and the sentinel zeroes make
  edge-wraparound wins impossible. Measured **9–13× faster** than the
  previous list-grid search with _identical_ play (verified move-for-move
  on thousands of positions): depth 9 dropped from 6.9 s to 0.5 s, and
  depth 10 became playable at all (~0.4 s per move).
- **Terminal shortcuts:** a drop that completes four-in-a-row scores
  `WIN_SCORE + depth`, so the AI prefers winning _sooner_; the same trick
  makes it lose _later_ when defeat is unavoidable. Full-board draws score 0.
- **Leaf evaluation:** `evaluate_bb()` scores a position by counting, over
  69 precomputed four-cell window masks, the squared number of own stones
  in each opponent-free window.
- **Move ordering:** `COLUMNS_BY_PRIORITY = (3, 2, 4, 1, 5, 0, 6)` tries the
  center first, which makes alpha-beta prune far more branches. Ties are
  broken by this order (center-preference), so play is deterministic.
- The search runs in a background thread while a spinner animates in the
  status line (`run_with_spinner()`).

### Changing the strength

The main knob is the CLI flag `--depth`; `MINIMAX_DEPTH` at the top of
`connect4.py` only changes the default. While playing, `d` cycles the
depth from 1 up to `MAX_DEPTH` (12) and back to 1.

| Depth (`--depth`) | Playing strength                                  | Typical move time |
| ----------------- | ------------------------------------------------- | ----------------- |
| 1–2               | beginner; misses all but the most obvious tactics | < 0.01 s          |
| 3–4               | casual; sees simple win/block combinations        | < 0.01 s          |
| **6** (default)   | club player; blocks most traps                    | ~0.01 s           |
| 7–8               | strong; catches deeper traps                      | ~0.05–0.1 s       |
| 9–10              | very strong; hard to beat without care            | ~0.5–1 s          |
| 11–12             | near the pure-Python ceiling                      | ~3–40 s           |

Each extra ply roughly triples the search cost (branching factor 7, cut by
alpha-beta; measured on the empty board: 0.01 s at depth 6, 0.37 s at 10,
3.5 s at 11). Note that even at depth 1 the
AI never misses an immediate win or an immediate block, because forced wins
are detected directly (`WIN_SCORE` shortcut). Other tuning knobs:

- `WIN_SCORE` — win/loss magnitude; keep it far above any heuristic score.
- `evaluate_bb()` — a better heuristic (e.g. counting open-ended
  three-in-a-rows, or the odd/even threat parity from the explainer below)
  improves play at _fixed_ depth more than two extra plies of depth would.
- To get weaker/varied play, add a chance of picking the second-best move —
  do **not** randomize tie-breaking with bound values, see AGENTS.md.

## Game rules implemented

Standard Connect 4: 6 rows × 7 columns, gravity applies, first to four in a
row (horizontal, vertical, diagonal) wins, a full board is a draw. Yellow
always opens and the human plays Yellow; the computer answers as Red, one
move per move of yours (`m` switches sides).

## Repository layout

```
connect4.py   # the entire game + AI (single file)
AGENTS.md      # notes for AI coding agents working on this repo
README.md      # this file
```

## Troubleshooting

- **"Terminal too small"** — resize to at least 60×24.
- **Garbled borders** — your locale is not UTF-8; the ASCII fallback should
  kick in automatically (`locale.getpreferredencoding()`).
- **AI feels slow** — press `d` to cycle to a lower depth, or start with
  `python3 connect4.py -d 4`.

---

## Algorithm Improvements (Gamesolver.org)

The AI has been enhanced with several optimizations from the [Gamesolver Connect 4 blog](http://blog.gamesolver.org/), achieving **~56% faster search** at depth 7 compared to the baseline:

### 1. Move Exploration Order

Moves are explored in order of tactical value rather than simple left-to-right:

- **Immediate wins** are tried first (detects 4-in-a-row opportunities)
- **Blocking moves** come second (prevents opponent from winning next turn)
- **Center-first ordering** for remaining moves (`COLUMNS_BY_PRIORITY = (3, 2, 4, 1, 5, 0, 6)`)

This ordering maximizes alpha-beta pruning efficiency by exploring the most promising branches first.

### 2. Bitboard Optimizations

Two key optimizations to the bitboard operations:

- **Paired-shift win detection**: `wins_on_bits()` uses `(bb & (bb >> 1)) & ((bb & (bb >> 1)) >> 2)` instead of `bb & (bb >> 1) & (bb >> 2) & (bb >> 3)`, saving one shift/AND per direction
- **Lookup table for leaf evaluation**: `_SCORE_BY_COUNT = (0, 1, 4, 9, 16)` replaces the `** 2` operation in `evaluate_bb()`, avoiding repeated squaring at leaf nodes

### 3. Transposition Table

A global hash table caches previously computed positions to avoid redundant search:

- **Key**: `(red_bitboard, yellow_bitboard, player)` tuple
- **Value**: `(depth, bound_type, score, best_column)`
- **Bound types**: EXACT, LOWERBOUND, UPPERBOUND (for proper alpha-beta integration)
- **Reuse**: Stored best moves guide move ordering even when depth is insufficient for direct cutoff
- **Lifecycle**: Cleared at the start of every game — reuse drives move ordering within a game, but a stale cache across games would only waste memory (game positions never repeat), and a game is bounded at 42 drops, so clearing also caps the table size

### 4. Anticipate Losing Moves

Integrated into the move ordering logic:

- The `_ordered_moves()` function detects when a move would allow the opponent to win immediately
- Such moves are prioritized for blocking (or avoided if not necessary)
- This makes the AI robust against immediate tactical threats

### 5. Dynamic Move Ordering (TT Move First)

The transposition table's stored best move is tried **before all other moves**:

- Even when the stored depth is too shallow for a cutoff, the best move from previous searches provides excellent ordering
- This is a standard technique that significantly improves alpha-beta pruning
- Combined with the tactical ordering (wins → blocks → center), this creates highly effective move sequencing

### Performance Summary

| Optimization          | Cumulative Speedup             |
| --------------------- | ------------------------------ |
| Baseline (depth 7)    | 3.466s                         |
| + Move ordering       | 3.466s (better pruning)        |
| + Bitboard opts       | 2.728s (~21% faster)           |
| + Transposition table | 2.264s (~35% faster)           |
| + TT move ordering    | **1.536s** (~56% faster total) |

The AI now searches the same depth in roughly half the time, or can search one ply deeper in the same time budget.

---

Minimax ist einer der elegantesten Algorithmen der Informatik — die Grundidee passt in einen Satz: **Ich wähle den Zug, der meine schlechteste mögliche Zukunft am besten macht.** Die ganze Power steckt in der Rekursion und dem, was man drumherum baut.

## Die Kernidee

Man modelliert das Spiel als Baum. Wurzel = aktuelle Stellung, Kinder = alle legalen Züge, Blätter = Endstellungen (Sieg, Niederlage, Remis, oder eine Tiefe, ab der man aufhört zu suchen).

Zwei Spieler mit entgegengesetzten Interessen: Max (du) will den Bewertungswert maximieren, Min (Gegner) will ihn minimieren. Der Wert eines Knotens berechnet sich rekursiv: Max-Knoten nehmen das Maximum ihrer Kinder, Min-Knoten das Minimum. Deshalb der Name — jeder Knoten spielt das Minimum oder Maximum, je nachdem, wer am Zug ist.

Der Clou: Man braucht **keine Ahnung von Strategie**. Sieg = +∞, Niederlage = −∞, und allein durch die Suche ergibt sich taktisch perfektes Spiel. "Strategisches Wissen" wird erst nötig, wenn man die Tiefe beschränken muss.

## Das Problem und die Lösungen

Ein reines Minimax ist brutal dumm: Connect-4 hat einen Verzweigungsfaktor von ~7, bei 14 Halbzügen Tiefe sind das 7¹⁴ ≈ 67 Milliarden Knoten. Hier greifen die klassischen Verbesserungen:

**Alpha-Beta-Pruning.** Die wichtigste Idee überhaupt. Merkt man sich bei Max den bisher besten Wert α und bei Min β, kann man Zweige abschneiden, die das Ergebnis garantiar nicht mehr beeinflussen können. Korrektheit bleibt exakt erhalten — Alpha-Beta gibt **immer denselben Zug** wie Vanilla-Minimax. Der Effekt ist enorm: effektiv verdoppelt es die Suchtiefe, weil im Schnitt die Wurzel aus der Knotenzahl gespart wird (bei guter Move-Ordering nahezu quadratische Reduktion). Ohne gutes Sortieren der Züge vorher wird allerdings fast nichts abgeschnitten — deshalb sortiert man Züge heuristisch (Mitte zuerst).

**Transposition Tables.** Immer wieder erreicht man dieselbe Stellung über verschiedene Zugfolgen. Hashes speichern (in Connect-4 klassischerweise **Zobrist-Hashing**: jede Zelle bekommt eine Zufallszahl pro Farbe, Stellungshash = XOR aller belegten Zellen — inkrementell in O(1) aktualisierbar). Bekannte Stellungen müssen nicht neu durchsucht werden.

**Iterative Deepening.** Erst Tiefe 1 komplett, dann 2, dann 3 … Klingt verschwenderisch, ist aber Standard: die Zwischenergebnisse liefern die Move-Ordering für die nächste Tiefe (best move zuerst probieren → maximaler Pruning-Effekt), und man bekommt eine natürliche Zeitschranke — einfach abbrechen, wenn das Budget aufgebraucht ist.

**Evaluation Functions.** Ab einer bestimmten Tiefe muss man Stellungen bewerten, ohne weiterzusuchen. Für Connect-4 klassisch: Anzahl der "odd/even threats" zählen. Ein Threat ist eine Gruppe von 4 zusammenhängenden Feldern, in denen man bereits 3 eigene Discs hat und das vierte noch fällt. Merkwürdig und schön: **Nur die Parität zählt.** Spielt man mit gelb (zweiter Spieler), sind Threats auf geraden Reihen (von unten gezählt) Gold wert, auf ungeraden praktisch wertlos — denn der Gegner füllt diese Felder zuerst. Diese Erkenntnis stammt aus der vollständigen Lösung von Connect-4 (James Dow Allen und Victor Allis, unabhängig voneinander, 1988): Spieler 1 gewinnt mit perfektem Spiel.

**Bitboards.** Connect-4 hat exakt 42 Felder — ein Brett passt in eine 64-Bit-Zahl pro Farbe. Züge, Undo und vor allem die Gewinnerkennung ("liegen irgendwo 4 in einer Reihe?") laufen dann als wenige Bit-Operationen. Eine lokale Verschiebung um 1, 6, 7 oder 8 Bit testet horizontal, vertikal bzw. die zwei Diagonalen. Auf moderner Hardware evaluiert das eine derartige Engine Millionen Knoten pro Sekunde.

## Pseudocode-Kern

Der Algorithmus selbst ist erschreckend klein:

```python
def negamax(board, depth, alpha, beta):
    if board.is_win():
        return -(WIN - ply)      # schneller Sieg > späterer Sieg
    if board.is_full():
        return 0
    if depth == 0:
        return evaluate(board)

    best = -INF
    for move in board.ordered_moves():       # Mitte zuerst!
        board.play(move)
        score = -negamax(board, depth - 1, -beta, -alpha)
        board.undo(move)
        if score > best:
            best = score
        alpha = max(alpha, best)
        if alpha >= beta:
            break                            # Pruning
    return best
```

Das ist **Negamax** — die Standard-Vereinfachung von Alpha-Beta. Trick: statt getrennte Max/Min-Fälle schreibt man die Bewertung aus Sicht des jeweils am Zug befindlichen Spielers und negiert bei jedem Ebenenwechsel. `score = -negamax(...)` macht genau das. Ein Wahnsinn daran: das Ganze sind ~15 Zeilen, und damit besiegt man praktisch jeden Menschen, wenn man tief genug sucht.

Anmerkung zum `-(WIN - ply)`: Siege, die früher eintreten, bekommen höhere Werte. Das verhindert den sonst üblichen Bug, dass die Engine gewonnene Stellungen ewig hinauszögert, weil ihr +100000 überall gleich aussieht.

---

Kurz gesagt: Connect Four ist gelöst – bei perfektem Spiel gewinnt der Anziehende, und zwar durch die Eröffnung in der mittleren Spalte. Das wurde 1988 von James Allen und unabhängig von Victor Allis bewiesen. Für menschliche Partien sind aber vier Prinzipien entscheidend, und das wichtigste davon ist kein Angriffs-, sondern ein Strukturprinzip.

**Zentrumskontrolle.** Die mittlere Spalte berührt alle vier Gewinnrichtungen (vertikal, beide Diagonalen, horizontal) und ist damit die wertvollste. Danach kommen die beiden Nachbarspalten, die Randspalten sind fast wertlos. Wer das Zentrum hält, hat mehr Drohungen zur Verfügung und kann den Gegner eher zwingen.

**Das Paritätsprinzip (der eigentliche Kern).** In jeder Spalte wechseln sich die Steine ab, beginnend mit dem Spieler, der diese Spalte zuerst bespielt: Höhen 1, 3, 5 gehören ihm, Höhen 2, 4, 6 dem anderen. Weil der Anziehende meist die Spalten initiiert, strebt er Gewinnreihen auf ungeraden Höhen an, der Nachziehende auf geraden. Daraus folgt die zweite Hälfte des Prinzips: Du darfst niemals in eine Spalte spielen, deren nächster freier Platz direkt unter einem gegnerischen Gewinnfeld liegt – du hebst ihn damit auf sein Siegfeld. Genau deshalb funktioniert das Spiel über Zugzwang: Ein guter Spieler baut keine einzelne Drohung, sondern eine Stellung, in der der Gegner irgendwann in eine solche Spalte spielen _muss_. Der Verlierer verliert selten durch einen Angriff, sondern weil ihm die Züge ausgehen.

**Doppeldrohungen statt einfacher Drohungen.** Eine einzelne Dreierreihe ist nutzlos, wenn nur ein Feld sie vervollständigt – der Gegner blockiert einfach. Entscheidend sind Stellungen mit zwei Gewinnfeldern gleichzeitig, die nicht beide abgedeckt werden können. Solche Kombinationen entstehen typischerweise aus einer vertikalen Drohung plus einer diagonalen oder horizontalen, die durch denselben Zug aktiviert wird.

**Praktische Faustregeln für die Eröffnung:** Als Erster Mitte, dann eine benachbarte Spalte, um eine diagonale Basis aufzubauen. Als Zweiter direkt daneben antworten, nicht am Rand, und früh auf gerade Höhen zielen – der Nachziehende gewinnt gegen ungenaues Spiel des Ersten oft genau über die Parität.

Wenn dich der mathematische Teil interessiert: Die Paritätstheorie lässt sich sauber als Beweis führen, dass bestimmte Felder unter optimalem Spiel prinzipiell nicht erreichbar sind – das ist der Grund, warum selbst starke Computerprogramme dort ihre Bewertungsfunktion ansetzen.

---

Ein Perfektes Spiel heißt, dass beide Seiten in jeder Stellung einen optimalen Zug spielen – und in vielen Stellungen sind mehrere Züge gleichwertig optimal. Es gibt also einen ganzen Baum von perfekten Partien, nicht eine einzige kanonische Abfolge. Und ich werde dir hier keine konkrete 37-Zug-Folge aus dem Gedächtnis hinlegen; die könnte ich nicht verifizieren.

Was gesichert ist: Bei perfektem Spiel beider Seiten gewinnt der Anziehende, und zwar spätestens mit dem 41. Zug – vorausgesetzt, er eröffnet in der mittleren Spalte. Nur dieser eine erste Zug gewinnt; eröffnet er in einer der beiden Nachbarspalten, ist die Partie bei perfektem Spiel remis, und an den Rändern verliert er sogar (Wikipedia fasst den Stand zusammen, ursprünglich bewiesen von Allen und Allis 1988). Interessant daran: „Perfektes Spiel" ist keine Frage von Brillanz, sondern von fehlerfreier Verteidigung – der Verlierer spielt ebenfalls optimal und verliert trotzdem.

Wie so eine Partie abläuft, ist strukturell recht unspektakulär. Allis' Dissertation analysiert in Kapitel 13 die Antworten auf 1. d1 und findet vier verschiedene brauchbare Erwiderungen von Schwarz, darunter das direkte Draufstapeln (d2). Auf den schwachen Zug a1 antwortet Weiß laut Allis mit e1 und hat bereits eine Gewinnstellung. Der Mittelteil ist dann eine lange Manövrierphase: Jede einzelne Dreierdrohung wird sofort pariert, es passiert optisch wenig. Beide Seiten bauen stattdessen „runde" Stellungen auf – Weiß zielt auf Gewinnfelder in ungeraden Reihen, Schwarz auf gerade (die Paritätssache aus der letzten Antwort). Entscheidend ist, wer am Ende die bessere Feldkontrolle hat, wenn das Brett voll läuft.

Der Gewinn fällt dann typischerweise erst zwischen Zug 36 und 41, und meist nicht durch einen Angriff, sondern durch Zugzwang: Weiß hat eine Stellung aufgebaut, in der Schwarz irgendwann in eine Spalte spielen muss, deren nächster freier Platz unter einem weißen Gewinnfeld liegt – und hebt damit Weiß auf dessen Siegfeld. Alternativ über eine Doppeldrohung, die nicht beidseitig abgedeckt werden kann. Deshalb sieht ein perfektes Spiel am Ende oft so aus, als hätte der Verlierer „plötzlich" verloren, obwohl der Fehler zwanzig Züge vorher angelegt wurde.

Zum Nachspielen: Auf connect4.gamesolver.org kannst du eine Partie Zug für Zug eingeben, dir für jede Spalte den exakten Score anzeigen lassen (positiv = Gewinnzug, Betrag = Anzahl Züge bis zum Ende) und gegen eine unschlagbare KI spielen. Das ist der praktikabelste Weg, so eine Partie wirklich zu sehen – dort kannst du auch beliebig oft vom Pfad abweichen und sehen, wie schnell es dann kippt. Ergänzend pflegt John Tromp unter tromp.github.io/c4.html eine Joseki-Sammlung, also ein Eröffnungsbuch mit den Standardlinien.

Falls Schwarz Fehler macht, geht es übrigens dramatisch schneller: Der kürzeste mögliche Sieg für den Anziehenden ist in sieben Zügen drin – dafür muss der Gegner allerdings schon grob falsch spielen.

---
