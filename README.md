# Densha Bridge

**English** · [Deutsch](README.de.md)

Play **Retro Rail: Japan!**, **Japanese Rail Sim: Operating the MEITETSU Line**, **Japanese Rail Sim: Journey to Kyoto** and **JR EAST Train Simulator** with the two-lever PlayStation 1 "Densha de GO!" controller (SLPH-00051) on a USB adapter, on **Linux** and **Windows**.

![Main window](docs/screenshots/en_2_xbox.png)

The adapter shows the levers as odd combinations of buttons. Densha Bridge turns them back into notches and passes them on to the game.

## Download

[Latest release](https://github.com/Schnubbirunkel/densha-bridge/releases/latest)

- **Linux:** `Densha_Bridge.AppImage`, make it executable and start it.
- **Windows:** `Densha_Bridge.exe`. It isn't signed, so SmartScreen may warn you: "More info" → "Run anyway".

New versions are announced in the program and installed with one click.

## Getting started

1. In Steam: your game → Properties → Controller → **Disable Steam Input**.
2. Click **Set up controller** and follow the steps.
3. Pick the game profile. The settings are saved per game and the start button opens the matching one. Click **Connect**, then start the game.
4. Retro Rail: before every run, put the brake lever on B8, not on emergency: emergency ends the run. If the notches ever get out of step, hold SELECT, move the levers to the notch the game shows, and let go.

### Retro Rail: Japan!

| Mode | System | How it works |
|---|---|---|
| Xbox controller | Linux, Windows | Sends single steps up or down. Choose which control is used while the game runs. Windows needs the free [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases/latest) driver. |
| Keyboard | Linux, Windows | Same, with keys. Needs no driver. |
| ZUIKI Mascon (recommended) | Linux | Every notch has its own value, so nothing can get out of step. Needs the launch option `PROTON_ENABLE_HIDRAW=0x0F0D/0x00C1 %command%`. |

In menus, hold SELECT and press A (up), B (down) or C (right).

### Japanese Rail Sim: Operating the MEITETSU Line

The profile needs no launch option and no choice of mode. The game sees an Xbox controller; on Windows this needs ViGEmBus. Every notch becomes presses of A (towards power) or Y (towards brake), neutral is X. The first lever move of a run syncs the notches. The game has 7 brake notches, so B8 acts like B7. C is the horn. A (confirm) and B (back) are for menus only: during a run they change the notch. Don't move the levers in menus, or hold SELECT while you do.

If the power notch jumps back and forth while you move the lever, tick **Smooth the power lever**. The setting is saved per game profile.

### Japanese Rail Sim: Journey to Kyoto

The game gets key presses, so it needs no driver and no Steam setting, but its window must be in front and its keys must be at their defaults. The game has two levers itself, and each one follows yours. It has 4 power notches and 7 brake notches, so P5 acts like P4 and B8 like B7. A is confirm, B is back, C is the horn, START is pause, SELECT changes the driver's view. If the notches get out of step, put both levers in their home position. As an alternative the profile can use an emulated Xbox controller (layout TYPE-A in the game, Steam Input disabled, ViGEmBus on Windows).

### JR EAST Train Simulator

The game gets key presses, so it needs no driver and no launch option, but its window must be in front. Choose in the profile whether the train has one lever (e.g. E233) or two (e.g. 211), how many brake notches it has, and your keyboard layout. A is confirm and horn, B is ATS confirm, C is EB reset, START is pause, SELECT shows or hides the cab. If the notches get out of step, put both levers in their home position. The 185 series and the KiHa 54 aren't supported yet.

## Status

The MEITETSU profile is confirmed in the game on Linux. The JR EAST and Journey to Kyoto profiles have only been tested in simulation so far.


ZUIKI mode and Xbox mode are confirmed in the game on Linux; ZUIKI mode is the better choice. The Windows version has not been tested with real hardware yet. On Windows the game also sees the adapter itself; if it asks you to set up a controller, cancel that. Adapters that can't report left and right at the same time may confuse some power notches.

## Development

```sh
pip install -r requirements.txt pytest
python -m densha_bridge
python -m pytest
```

## Credits

Lever encoding and ZUIKI values: documentation and projects by [Marc Riera](https://github.com/MarcRiera/ddgo-converter). Xbox emulation on Windows: ViGEmClient by Nefarius (MIT). License: MIT. Not affiliated with the makers of the game or the controllers.
