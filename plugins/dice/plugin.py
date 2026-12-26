"""Dice: press the key to roll. Also the example of a plug-in; docs/PLUGINS.md explains each part."""
import asyncio
import random
import weakref

from soundboard import UserError
from soundboard.action import Action, Field

GOLD, PURPLE, GREEN, RED, GREY = "#F4D03F", "#8E44AD", "#2ECC71", "#E74C3C", "#7F8C8D"
LIMITS = {"dice": (1, 30), "stress": (0, 20), "plus": (-100, 100)}  # what "More or fewer dice" can change

changes = {}                     # {(name of a roll, "dice"): how many more than its settings say}
rolls = weakref.WeakSet()        # the dice keys there are now


class Roll(Action):
    id = "roll"                  # in layout files this is "dice.roll": the folder name, then this
    name = "Roll dice"
    description = "Roll dice and show the result on the key: a total, Hope and Fear, or the number of successes."
    icon = "dice"
    color = PURPLE
    step = False                 # a macro has no key to show the result on
    fields = (
        Field("kind", "choice", "Kind of roll", options=(
            ("total", "Add up, like d20 or 3d6+2"), ("hope-fear", "Hope and Fear (2d12, as in Daggerheart)"),
            ("pool", "Count successes (a 6 on a d6, as in Year Zero games)"))),
        Field("dice", "number", "How many dice", 1, min=1, max=30, only={"kind": ["total", "pool"]}),
        Field("sides", "number", "Sides per die", 6, min=2, max=100, only={"kind": ["total", "pool"]}),
        Field("keep", "choice", "Which dice count", only={"kind": ["total"]},
              help="For a d20 with advantage: 2 dice, the highest. With disadvantage: the lowest.",
              options=(("all", "All of them"), ("highest", "Only the highest"), ("lowest", "Only the lowest"))),
        Field("keepDice", "number", "How many of those", 1, min=1, max=30, only={"keep": ["highest", "lowest"]}),
        Field("success", "number", "A success is this or higher", 6, min=2, max=100, only={"kind": ["pool"]}),
        Field("stress", "number", "Stress dice", 0, min=0, max=20, only={"kind": ["pool"]},
              help="Rolled along with the others and count the same, but a 1 on one of them means trouble."),
        Field("extra", "choice", "Extra d6", only={"kind": ["hope-fear"]},
              options=(("none", "None"), ("advantage", "Advantage: add it"), ("disadvantage", "Disadvantage: subtract it"))),
        Field("plus", "number", "Add to the total", 0, min=-100, max=100, only={"kind": ["total", "hope-fear"]}),
        Field("stay", "number", "Show the result for", 8, min=0, max=3600, unit="s", help="0 = until the next roll"),
        Field("name", "text", "Name of this roll",
              help='Only needed for keys with "More or fewer dice", which say with it which roll they change.'),
    )

    rolling = None

    @classmethod
    def check(cls, s):
        if s["keep"] != "all" and s["keepDice"] > s["dice"]:
            raise UserError(f"it can't keep {s['keepDice']} of {s['dice']} dice.")
        if s["kind"] == "pool" and s["success"] > s["sides"]:
            raise UserError(f"a die with {s['sides']} sides never shows {s['success']}.")

    def __init__(self, *args):
        super().__init__(*args)
        rolls.add(self)
        self.show_amount()

    def close(self):
        rolls.discard(self)
        super().close()

    def amount(self, what):
        """A setting that "More or fewer dice" can change, as it is now."""
        low, high = LIMITS[what]
        return min(max(int(self.settings[what]) + changes.get((self.settings["name"], what), 0), low), high)

    def show_amount(self):
        """A key whose dice can change says how many there are."""
        if self.settings["name"] and self.key:
            self.show(label=f"{self.key.base['label']} {self.formula()}".strip())

    def formula(self):
        """Like "3d6+2"."""
        kind, dice, plus, stress = self.settings["kind"], self.amount("dice"), self.amount("plus"), self.amount("stress")
        text = "2d12" if kind == "hope-fear" else f"{dice if dice > 1 else ''}d{int(self.settings['sides'])}"
        if kind == "pool":
            return text + (f" +{stress}" if stress else "")
        return text + (f"{plus:+}" if plus else "")

    async def press(self):
        if self.rolling:         # pressed again: start over
            self.rolling.cancel()
        # in the background, so press() is done at once
        self.rolling = self.start(self.roll())

    async def roll(self):
        for pause in (0.05, 0.07, 0.1, 0.15):    # slower and slower, like a die coming to rest
            self.show(**self.throw(), on=None)
            await asyncio.sleep(pause)
        self.show(**self.throw(), on=True)
        if self.settings["stay"]:
            await asyncio.sleep(self.settings["stay"])
            self.show(text=None, note=None, color=None, on=None)  # None puts the key back to normal

    def throw(self):
        """One throw, as what the key shows for it."""
        return {"total": self.total, "hope-fear": self.hope_and_fear, "pool": self.pool}[self.settings["kind"]]()

    @staticmethod
    def numbers(dice, sides):
        return [random.randint(1, int(sides)) for _ in range(dice)]

    def total(self):
        s, plus = self.settings, self.amount("plus")
        numbers = self.numbers(self.amount("dice"), s["sides"])
        counted = {"all": numbers, "highest": sorted(numbers)[-int(s["keepDice"]):], "lowest": sorted(numbers)[:int(s["keepDice"])]}[s["keep"]]
        note, color = None, None
        if len(counted) < len(numbers):
            note = "of " + ", ".join(map(str, numbers))
        elif len(numbers) > 1:
            note = " + ".join(map(str, numbers))
        if plus:
            note = f"{note or counted[0]} {'+' if plus > 0 else '-'} {abs(plus)}"
        if len(numbers) > 5:     # too many to read on a key
            note = self.formula()
        if s["sides"] == 20 and len(counted) == 1 and counted[0] in (1, 20):
            note, color = f"Natural {counted[0]}", GOLD if counted[0] == 20 else RED
        return {"text": str(sum(counted) + plus), "note": note, "color": color}

    def hope_and_fear(self):
        (hope, fear), (extra,) = self.numbers(2, 12), self.numbers(1, 6)
        extra = {"none": 0, "advantage": extra, "disadvantage": -extra}[self.settings["extra"]]
        if extra:                # shorter, so that it fits
            note = f"{'Crit' if hope == fear else 'H'} {hope}, {'' if hope == fear else 'F '}{fear} {extra:+}"
        else:
            note = f"Critical! {hope} = {fear}" if hope == fear else f"Hope {hope}, Fear {fear}"
        return {"text": str(hope + fear + extra + self.amount("plus")), "note": note,
                "color": GREEN if hope == fear else GOLD if hope > fear else PURPLE}

    def pool(self):
        s = self.settings
        numbers, stress = self.numbers(self.amount("dice"), s["sides"]), self.numbers(self.amount("stress"), s["sides"])
        successes = sum(n >= s["success"] for n in numbers + stress)
        note = " ".join(map(str, sorted(numbers + stress, reverse=True))) if len(numbers + stress) <= 7 else f"of {len(numbers + stress)} dice"
        if trouble := stress.count(1):
            return {"text": str(successes), "note": "Stress: 1" + (f" ({trouble}x)" if trouble > 1 else ""), "color": RED}
        return {"text": str(successes), "note": note, "color": GREEN if successes else GREY}


class Change(Action):
    id = "change"
    name = "More or fewer dice"
    description = "Change how many dice another key rolls, or what it adds. Lasts until the soundboard is restarted."
    icon = "dice"
    color = PURPLE
    fields = (
        Field("roll", "text", "Name of the roll", required=True, help='The "Name of this roll" on the dice key.'),
        Field("what", "choice", "Change", options=(("dice", "The dice"), ("stress", "The stress dice"), ("plus", "What is added"))),
        Field("change", "choice", "Do what", options=(("up", "More"), ("down", "Fewer"), ("reset", "Back to the start"))),
        Field("amount", "number", "How many", 1, min=1, max=100, only={"change": ["up", "down"]}),
    )

    async def press(self):
        s = self.settings
        same = [roll for roll in rolls if roll.settings["name"] == s["roll"]]
        if not same:
            raise UserError(f'There is no dice key with the name "{s["roll"]}".')
        what, (low, high) = s["what"], LIMITS[s["what"]]
        step = {"up": int(s["amount"]), "down": -int(s["amount"]), "reset": 0}[s["change"]]
        wanted = min(max(same[0].amount(what) + step, low), high)
        changes[s["roll"], what] = 0 if s["change"] == "reset" else wanted - int(same[0].settings[what])
        for roll in same:
            roll.show_amount()
        self.show(text=str(same[0].amount(what)), note=same[0].formula())
        self.start(self.forget())

    async def forget(self):
        await asyncio.sleep(1.5)
        self.show(text=None, note=None)
