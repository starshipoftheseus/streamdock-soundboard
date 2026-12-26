"""Dice: press the key to roll. A small example of a plug-in; docs/PLUGINS.md explains each part."""
import asyncio
import random

from soundboard.action import Action, Field


class Roll(Action):
    id = "roll"                  # in layout files this is "dice.roll": the folder name, then this
    name = "Roll dice"
    description = "Roll one to three dice and show the result on the key."
    icon = "dice"
    color = "#8E44AD"
    step = False                 # a macro has no key to show the result on
    fields = (
        Field("dice", "number", "How many dice", 1, min=1, max=3),
        Field("sides", "number", "Sides per die", 6, min=2, max=100),
    )

    rolling = None

    async def press(self):
        if self.rolling:         # pressed again: start over
            self.rolling.cancel()
        # in the background, so press() is done at once
        self.rolling = self.start(self.roll())

    async def roll(self):
        for pause in (0.05, 0.07, 0.1, 0.15):    # slower and slower, like a die coming to rest
            self.show_throw(self.throw())
            await asyncio.sleep(pause)
        self.show_throw(self.throw(), on=True)
        await asyncio.sleep(8)
        self.show(text=None, note=None, on=None)  # None puts the key back to normal

    def throw(self):
        sides = int(self.settings["sides"])
        return [random.randint(1, sides) for _ in range(int(self.settings["dice"]))]

    def show_throw(self, numbers, **look):
        each = " + ".join(map(str, numbers)) if len(numbers) > 1 else None
        self.show(text=str(sum(numbers)), note=each, **look)
