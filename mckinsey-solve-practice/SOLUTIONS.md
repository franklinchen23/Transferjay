# SPOILERS — answer key and design notes

Attempt the puzzle in `README.md` before reading this.

## Step 1 — location

Count how many species tolerate each location (the real game's heuristic:
maximize your options):

| Loc | Eligible species | Sustainable 7-picks |
|-----|-----------------:|--------------------:|
| A — North Ridge | 14 | 768 of 3,432 (22%) |
| **B — Larch Valley** | **16** | **2,076 of 11,440 (18%)** |
| C — Summit Plateau | 9 | 14 of 36 (39%) |

**B is the best choice** — the most eligible species and by far the most ways
to win. C is a trap: only 9 species survive there, so two bad picks leave you
unable to field a chain at all.

Terrain screen at B (elev 1,800 / 11 °C / 130 cm / pH 5.6):
eligible = P1, P2, P4, F1, H1, H2, H4, H6, O1, O2, O3, O4, C1, C2, C3, C4.
Excluded: P3, P5, F2, H3, H5 (wrong elevation/temperature).

## Model solution at B (the "textbook pyramid" pick)

**P1, P2, P4, F1 + H1, H6 + O1** — 3 plants, 1 fungus, 2 herbivores,
1 omnivore.

Eating simulation (descending Calories Provided):

1. H1 Snowshoe Hare (needs 1,200) eats P2 Bilberry: 4,600 → 3,400
2. H6 Black Grouse (needs 1,050) eats P4 Stone Pine: 5,100 → 4,050
3. O1 Red Fox (needs 1,250) eats F1 Porcini (highest remaining): 3,800 → 2,550

Everything is fed, nothing approaches 0. Huge margins — that is the point of
a bottom-heavy pyramid.

## Why bottom-heavy wins (brute-force evidence)

Pass rate of all 11,440 possible 7-picks at Larch Valley, grouped by
composition:

| # producers | pass rate |    | # carnivores | pass rate |
|------------:|----------:|----|-------------:|----------:|
| 0 | 0% |  | 0 | 49% |
| 1 | 2% |  | 1 | 31% |
| 2 | 22% |  | 2 | 11% |
| 3 | 44% |  | 3 | 1% |
| 4 | 52% |  | 4 | 0% |

Exactly the 10%-energy-transfer pyramid from real ecology: every producer you
add roughly doubles your survival odds; every predator you add cuts them by
two-thirds or more.

## Built-in traps

- **H3 Mountain Goat / H5 Pika at B** — great calorie stats, wrong terrain
  (instant fail; always screen terrain first).
- **C1 Golden Eagle without prey** — its food list is H1, H2, H5, O4; select
  none of them and it starves regardless of how rich your producers are.
- **O3 Brown Bear (needs 3,000)** — legal, but it devours an entire producer's
  worth of margin; most bear picks that also include another heavy eater
  (H4 Red Deer, C3 Gray Wolf) collapse.
- **C3 Gray Wolf (needs 2,500)** — eats before almost everyone (2,300
  provided), and its 2,500 draw kills any prey that another predator also
  leans on.

## Other valid picks at B (samples)

- P1, P2, P4, F1, H1, H2, H6 (4 producers + 3 herbivores — safest shape)
- P1, P2, P4, F1, H1, H6, O2
- P2, P4, F1, H1, H6, O1, C4 (one light carnivore works if its prey is safe)

A and C are also solvable (e.g. A: P1, P3, P4, F2, H1, H3, H5;
C: P1, P3, P5, F2, H3, H5, O4) — but with far fewer ways to be right.
