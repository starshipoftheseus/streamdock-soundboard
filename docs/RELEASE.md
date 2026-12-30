## New in 1.3.0

- **Start part-way.** A sound key can begin a set number of seconds into a recording, such as the last minute of a spoken
  countdown or one cue in a long score. A repeating sound comes back to that point, not to the beginning.
- **Pausing timer.** A timer can pause on a second press and go on from there on the next, with a recorded countdown
  lined up again. Hold the key for a second to put it back to the start.
- **A random speaker that moves.** `"random"` now picks a different speaker each time, never the same one twice in a
  row, so footsteps and other sounds seem to move from room to room.

## Downloads

This release is available in two editions of the same program:

- **`…-portable.zip` (recommended).** Right-click the zip, choose **Extract All**, and double-click
  **Stream Dock Soundboard** in the extracted folder. Nothing needs to be installed, and the folder can be kept on a
  USB stick. Because the program is not code-signed, Windows may show a warning; choose **More info** and then
  **Run anyway**.
- **`…-setup.zip` (uses your own Python 3.12 to 3.14).** Intended for modifying the program or adding Python packages.
  Extract the zip and double-click `setup.cmd`, which downloads the remaining dependencies.

**Requirements:** Windows 10 or 11 (64-bit) and a Mirabox Stream Dock 293S V3, although you can set everything up
before the deck arrives. HomePods or other AirPlay speakers are optional.

See the [README](https://github.com/starshipoftheseus/streamdock-soundboard#readme) for full documentation, including
[how to update](https://github.com/starshipoftheseus/streamdock-soundboard#updating) from an earlier version.
