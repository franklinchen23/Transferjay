#!/usr/bin/env python3
"""Text-based practice replica of the McKinsey Solve "Ecosystem Building" game.

You choose ONE location and SEVEN species that form a self-sustaining food
chain under the game's terrain and calorie rules.

Rules implemented (stated in README.md):
  1. Every selected species must tolerate all four terrain specs of the
     chosen location (ranges are inclusive).
  2. Producers (plants & fungi) provide calories and eat nothing.
  3. Consumers eat in descending order of Calories Provided (tie -> lower ID).
  4. On its turn, a consumer eats from whichever of its selected food sources
     has the highest REMAINING Calories Provided (tie -> lower ID), drawing
     calories equal to its Calories Needed.
  5. If a species' remaining Calories Provided reaches 0, it is eaten to
     extinction -> ecosystem fails. (The eater then moves to its next source.)
  6. A consumer that cannot fully meet its Calories Needed starves ->
     ecosystem fails.
  7. Success = all 7 species alive and fed. Uneaten species are fine.

Usage:
  python3 simulator.py --play                 interactive practice round
  python3 simulator.py --check B P1 P2 ...    grade a specific selection
  python3 simulator.py --eligible B           list species that survive at B
  python3 simulator.py --count                brute-force solution counts
"""

import argparse
import itertools
import sys

LOCATIONS = {
    "A": {"name": "North Ridge",    "elev": 2600, "temp": 5,  "precip": 90,  "ph": 6.2},
    "B": {"name": "Larch Valley",   "elev": 1800, "temp": 11, "precip": 130, "ph": 5.6},
    "C": {"name": "Summit Plateau", "elev": 3200, "temp": 0,  "precip": 55,  "ph": 7.0},
}

# id: (name, category, cal_provided, cal_needed, eats,
#      (elev_lo, elev_hi), (temp_lo, temp_hi), (precip_lo, precip_hi), (ph_lo, ph_hi))
SPECIES = {
    # Producers - plants
    "P1": ("Alpine Fescue",     "plant", 4000, 0, [], (1500, 3400), (-5, 15),  (50, 140),  (5.0, 7.5)),
    "P2": ("Bilberry Shrub",    "plant", 4600, 0, [], (1200, 2400), (4, 16),   (90, 160),  (4.8, 6.0)),
    "P3": ("Dwarf Willow",      "plant", 3900, 0, [], (2200, 3500), (-8, 8),   (40, 100),  (5.5, 7.5)),
    "P4": ("Stone Pine",        "plant", 5100, 0, [], (1400, 2700), (2, 13),   (70, 150),  (5.0, 6.5)),
    "P5": ("Moss Campion",      "plant", 3300, 0, [], (2800, 3600), (-10, 4),  (40, 80),   (6.0, 7.5)),
    # Producers - fungi
    "F1": ("Porcini Fungus",    "fungus", 3800, 0, [], (1300, 2300), (6, 14),  (100, 160), (5.0, 6.2)),
    "F2": ("Scarlet Cup Fungus","fungus", 3000, 0, [], (2400, 3400), (-6, 6),  (50, 95),   (5.8, 7.2)),
    # Herbivores
    "H1": ("Snowshoe Hare",     "herbivore", 2600, 1200, ["P1", "P2", "P3"], (1500, 2800), (-5, 13),  (60, 150), (4.5, 8.0)),
    "H2": ("Alpine Marmot",     "herbivore", 2900, 1500, ["P1", "P2"],       (1600, 3000), (-3, 12),  (50, 140), (4.5, 8.0)),
    "H3": ("Mountain Goat",     "herbivore", 3400, 1700, ["P1", "P3", "P5"], (2300, 3600), (-10, 7),  (40, 100), (4.5, 8.0)),
    "H4": ("Red Deer",          "herbivore", 3600, 2000, ["P2", "P4"],       (1200, 2500), (5, 15),   (80, 160), (4.5, 8.0)),
    "H5": ("Pika",              "herbivore", 2200, 950,  ["P1", "P5", "F2"], (2500, 3600), (-10, 6),  (40, 95),  (4.5, 8.0)),
    "H6": ("Black Grouse",      "herbivore", 2400, 1050, ["P2", "P4", "F1"], (1400, 2500), (3, 13),   (80, 150), (4.5, 8.0)),
    # Omnivores
    "O1": ("Red Fox",           "omnivore", 2000, 1250, ["P2", "F1", "H1", "H5", "H6"], (1200, 3000), (-5, 14),  (50, 160), (4.5, 8.0)),
    "O2": ("Eurasian Badger",   "omnivore", 1900, 1150, ["P2", "F1", "H6"],             (1200, 2200), (6, 15),   (90, 160), (4.5, 8.0)),
    "O3": ("Brown Bear",        "omnivore", 3100, 3000, ["P2", "F1", "H1", "H2", "H4"],(1200, 2400), (4, 14),   (80, 160), (4.5, 8.0)),
    "O4": ("Common Raven",      "omnivore", 1700, 950,  ["P1", "F2", "H5"],             (1200, 3600), (-10, 15), (40, 160), (4.5, 8.0)),
    # Carnivores
    "C1": ("Golden Eagle",      "carnivore", 1800, 1500, ["H1", "H2", "H5", "O4"], (1800, 3600), (-10, 12), (40, 140), (4.5, 8.0)),
    "C2": ("Eurasian Lynx",     "carnivore", 2100, 1900, ["H1", "H3", "H6"],       (1500, 2800), (-5, 12),  (60, 140), (4.5, 8.0)),
    "C3": ("Gray Wolf",         "carnivore", 2300, 2500, ["H2", "H3", "H4", "O1"], (1500, 3000), (-8, 12),  (50, 140), (4.5, 8.0)),
    "C4": ("Stoat",             "carnivore", 1500, 850,  ["H1", "H5", "H6"],       (1500, 3400), (-8, 12),  (40, 140), (4.5, 8.0)),
}

PRODUCER_CATS = {"plant", "fungus"}


def tolerates(sid, loc):
    _, _, _, _, _, elev, temp, precip, ph = SPECIES[sid]
    L = LOCATIONS[loc]
    return (elev[0] <= L["elev"] <= elev[1] and temp[0] <= L["temp"] <= temp[1]
            and precip[0] <= L["precip"] <= precip[1] and ph[0] <= L["ph"] <= ph[1])


def eligible(loc):
    return [sid for sid in SPECIES if tolerates(sid, loc)]


def simulate(loc, picks, verbose=False):
    """Return (success, log_lines). Applies rules 1-7."""
    log = []
    ok = True
    picks = list(picks)

    for sid in picks:
        if not tolerates(sid, loc):
            log.append(f"FAIL terrain: {sid} {SPECIES[sid][0]} cannot survive at "
                       f"{loc} ({LOCATIONS[loc]['name']}).")
            ok = False
    if not ok:
        return False, log

    remaining = {sid: SPECIES[sid][2] for sid in picks}
    dead, starved = set(), set()

    consumers = sorted(
        (s for s in picks if SPECIES[s][1] not in PRODUCER_CATS),
        key=lambda s: (-SPECIES[s][2], s),
    )
    for eater in consumers:
        need = SPECIES[eater][3]
        sources = [s for s in SPECIES[eater][4] if s in picks]
        if not sources:
            starved.add(eater)
            log.append(f"FAIL starvation: {eater} {SPECIES[eater][0]} has no food "
                       f"source in the selection.")
            continue
        log.append(f"{eater} {SPECIES[eater][0]} (needs {need}) hunts among "
                   + ", ".join(f"{s}:{remaining[s]}" for s in sources))
        while need > 0:
            live = [s for s in sources if s not in dead and remaining[s] > 0]
            if not live:
                starved.add(eater)
                log.append(f"  -> FAIL starvation: {eater} is short {need} calories.")
                break
            # target: highest remaining calories, tie -> lower ID
            live.sort(key=lambda s: (-remaining[s], s))
            target = live[0]
            bite = min(need, remaining[target])
            remaining[target] -= bite
            need -= bite
            log.append(f"  -> eats {bite} from {target} {SPECIES[target][0]} "
                       f"(remaining {remaining[target]})")
            if remaining[target] <= 0:
                dead.add(target)
                log.append(f"  -> FAIL extinction: {target} {SPECIES[target][0]} "
                           f"was eaten to 0 calories.")

    success = not dead and not starved
    if success:
        log.append("SUCCESS: all 7 species survive and are fed.")
        for sid in picks:
            log.append(f"  {sid} {SPECIES[sid][0]}: {remaining[sid]} calories left")
    return success, log


def check(loc, picks, verbose=True):
    loc = loc.upper()
    if loc not in LOCATIONS:
        sys.exit(f"Unknown location {loc!r} (use A, B or C)")
    picks = [p.upper() for p in picks]
    bad = [p for p in picks if p not in SPECIES]
    if bad:
        sys.exit(f"Unknown species id(s): {', '.join(bad)}")
    if len(set(picks)) != 7:
        sys.exit(f"Pick exactly 7 distinct species (got {len(set(picks))}).")
    success, log = simulate(loc, picks)
    if verbose:
        print(f"Location {loc} ({LOCATIONS[loc]['name']}) - "
              + ", ".join(picks))
        print("\n".join(log))
        print("\nRESULT:", "SUSTAINABLE ECOSYSTEM - you pass!" if success
              else "ECOSYSTEM COLLAPSES - try again.")
    return success


def brute_force(loc):
    pool = eligible(loc)
    wins = []
    for combo in itertools.combinations(sorted(pool), 7):
        success, _ = simulate(loc, combo)
        if success:
            wins.append(combo)
    return pool, wins


def play():
    print(__doc__.split("Usage:")[0])
    print("Locations:")
    for k, L in LOCATIONS.items():
        print(f"  {k} {L['name']:15s} elev {L['elev']} m, temp {L['temp']} C, "
              f"precip {L['precip']} cm/yr, soil pH {L['ph']}")
    loc = input("\nChoose location (A/B/C): ").strip().upper()
    while loc not in LOCATIONS:
        loc = input("Please enter A, B or C: ").strip().upper()
    print("\nSpecies list (id, name, cal provided, cal needed, eats):")
    for sid, sp in SPECIES.items():
        eats = ", ".join(sp[4]) if sp[4] else "-"
        print(f"  {sid} {sp[0]:18s} {sp[1]:9s} prov {sp[2]:5d} need {sp[3]:5d} eats {eats}")
    raw = input("\nEnter 7 species ids separated by spaces: ").split()
    check(loc, raw)


def main():
    ap = argparse.ArgumentParser(description="Ecosystem practice game")
    ap.add_argument("--play", action="store_true")
    ap.add_argument("--check", nargs="+", metavar=("LOC", "ID"))
    ap.add_argument("--eligible", metavar="LOC")
    ap.add_argument("--count", action="store_true")
    args = ap.parse_args()

    if args.play:
        play()
    elif args.check:
        check(args.check[0], args.check[1:])
    elif args.eligible:
        loc = args.eligible.upper()
        pool = eligible(loc)
        print(f"{len(pool)} species tolerate location {loc}:",
              ", ".join(sorted(pool)))
    elif args.count:
        for loc in LOCATIONS:
            pool, wins = brute_force(loc)
            total = len(list(itertools.combinations(pool, 7))) if len(pool) >= 7 else 0
            print(f"Location {loc} ({LOCATIONS[loc]['name']}): {len(pool)} eligible "
                  f"species, {len(wins)} sustainable picks out of {total} possible")
            for w in wins[:5]:
                print("   e.g.", ", ".join(w))
    else:
        print("Nothing to do - see --help")


if __name__ == "__main__":
    main()
