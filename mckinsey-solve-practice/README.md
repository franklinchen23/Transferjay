# McKinsey Solve — Ecosystem Building practice set (text only)

A text-based replica of the Solve "Ecosystem Building" mini-game: pick **one
location** and **seven species** that form a self-sustaining food chain.
No images needed — everything is in the tables below.

## How to win

Your ecosystem is sustainable if all three hold:

1. **Terrain** — every selected species tolerates all four specs of your
   location (ranges are inclusive).
2. **Everyone eats** — every animal fully meets its Calories Needed from food
   sources you actually selected.
3. **No extinction** — no species has its Calories Provided eaten down to 0.

## Eating rules (same logic as the real game)

- Producers (plants and fungi) provide calories and eat nothing.
- Animals eat one at a time, in **descending order of Calories Provided**
  (tie → lower ID).
- On its turn, an animal eats from whichever of its food sources has the
  **highest remaining Calories Provided**, drawing calories equal to its
  Calories Needed. If that source runs dry it moves to its next-best source —
  but a source hitting 0 is an extinction, so the run is already lost.
- Species nobody eats are fine. Not every species needs a predator.

## Step 1 — choose a location

| Loc | Name | Elevation | Temp | Precip | Soil pH |
|-----|------|-----------|------|--------|---------|
| A | North Ridge | 2,600 m | 5 °C | 90 cm/yr | 6.2 |
| B | Larch Valley | 1,800 m | 11 °C | 130 cm/yr | 5.6 |
| C | Summit Plateau | 3,200 m | 0 °C | 55 cm/yr | 7.0 |

## Step 2 — choose 7 species

Terrain columns are tolerated ranges, formatted `low…high`.

### Producers — plants and fungi (Calories Needed = 0)

| ID | Species | Cal. Provided | Elev (m) | Temp (°C) | Precip (cm) | pH |
|----|---------|--------------:|----------|-----------|-------------|-----|
| P1 | Alpine Fescue | 4,000 | 1500…3400 | -5…15 | 50…140 | 5.0…7.5 |
| P2 | Bilberry Shrub | 4,600 | 1200…2400 | 4…16 | 90…160 | 4.8…6.0 |
| P3 | Dwarf Willow | 3,900 | 2200…3500 | -8…8 | 40…100 | 5.5…7.5 |
| P4 | Stone Pine | 5,100 | 1400…2700 | 2…13 | 70…150 | 5.0…6.5 |
| P5 | Moss Campion | 3,300 | 2800…3600 | -10…4 | 40…80 | 6.0…7.5 |
| F1 | Porcini Fungus | 3,800 | 1300…2300 | 6…14 | 100…160 | 5.0…6.2 |
| F2 | Scarlet Cup Fungus | 3,000 | 2400…3400 | -6…6 | 50…95 | 5.8…7.2 |

### Herbivores

| ID | Species | Provided | Needed | Eats | Elev (m) | Temp (°C) | Precip (cm) | pH |
|----|---------|---------:|-------:|------|----------|-----------|-------------|-----|
| H1 | Snowshoe Hare | 2,600 | 1,200 | P1, P2, P3 | 1500…2800 | -5…13 | 60…150 | 4.5…8.0 |
| H2 | Alpine Marmot | 2,900 | 1,500 | P1, P2 | 1600…3000 | -3…12 | 50…140 | 4.5…8.0 |
| H3 | Mountain Goat | 3,400 | 1,700 | P1, P3, P5 | 2300…3600 | -10…7 | 40…100 | 4.5…8.0 |
| H4 | Red Deer | 3,600 | 2,000 | P2, P4 | 1200…2500 | 5…15 | 80…160 | 4.5…8.0 |
| H5 | Pika | 2,200 | 950 | P1, P5, F2 | 2500…3600 | -10…6 | 40…95 | 4.5…8.0 |
| H6 | Black Grouse | 2,400 | 1,050 | P2, P4, F1 | 1400…2500 | 3…13 | 80…150 | 4.5…8.0 |

### Omnivores

| ID | Species | Provided | Needed | Eats | Elev (m) | Temp (°C) | Precip (cm) | pH |
|----|---------|---------:|-------:|------|----------|-----------|-------------|-----|
| O1 | Red Fox | 2,000 | 1,250 | P2, F1, H1, H5, H6 | 1200…3000 | -5…14 | 50…160 | 4.5…8.0 |
| O2 | Eurasian Badger | 1,900 | 1,150 | P2, F1, H6 | 1200…2200 | 6…15 | 90…160 | 4.5…8.0 |
| O3 | Brown Bear | 3,100 | 3,000 | P2, F1, H1, H2, H4 | 1200…2400 | 4…14 | 80…160 | 4.5…8.0 |
| O4 | Common Raven | 1,700 | 950 | P1, F2, H5 | 1200…3600 | -10…15 | 40…160 | 4.5…8.0 |

### Carnivores

| ID | Species | Provided | Needed | Eats | Elev (m) | Temp (°C) | Precip (cm) | pH |
|----|---------|---------:|-------:|------|----------|-----------|-------------|-----|
| C1 | Golden Eagle | 1,800 | 1,500 | H1, H2, H5, O4 | 1800…3600 | -10…12 | 40…140 | 4.5…8.0 |
| C2 | Eurasian Lynx | 2,100 | 1,900 | H1, H3, H6 | 1500…2800 | -5…12 | 60…140 | 4.5…8.0 |
| C3 | Gray Wolf | 2,300 | 2,500 | H2, H3, H4, O1 | 1500…3000 | -8…12 | 50…140 | 4.5…8.0 |
| C4 | Stoat | 1,500 | 850 | H1, H5, H6 | 1500…3400 | -8…12 | 40…140 | 4.5…8.0 |

## Checking your answer

Run the simulator (Python 3, no dependencies):

```bash
python3 simulator.py --play                            # interactive round
python3 simulator.py --check B P1 P2 P4 F1 H1 H6 O1    # grade a selection
python3 simulator.py --eligible A                      # terrain screen helper
python3 simulator.py --count                           # brute-force stats
```

Answer key, traps, and difficulty statistics: see `SOLUTIONS.md`
(spoilers — attempt the puzzle first).
