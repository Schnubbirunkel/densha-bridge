# Densha Bridge

**English** · [Deutsch](README.de.md)

Play **Retro Rail: Japan!** with the two-lever PlayStation 1 "Densha de GO!" controller (SLPH-00051) on a USB adapter, on **Linux** and **Windows**.

![Main window](docs/screenshots/en_2_xbox.png)

The adapter shows the levers as odd combinations of buttons. Densha Bridge turns them back into notches and passes them on to the game.

## Download

[Latest release](https://github.com/Schnubbirunkel/densha-bridge/releases/latest)

- **Linux:** `Densha_Bridge.AppImage`, make it executable and start it.
- **Windows:** `Densha_Bridge.exe`. It isn't signed, so SmartScreen may warn you: "More info" → "Run anyway".

New versions are announced in the program and installed with one click.

## Getting started

1. In Steam: Retro Rail: Japan! → Properties → Controller → **Disable Steam Input**.
2. Click **Set up controller** and follow the steps.
3. Pick a mode, click **Connect**, then start the game.
4. Before every run, put the brake lever on B8, not on emergency: emergency ends the run. If the notches ever get out of step, hold SELECT, move the levers to the notch the game shows, and let go.

| Mode | System | How it works |
|---|---|---|
| Xbox controller | Linux, Windows | Sends single steps up or down. Choose which control is used while the game runs. Windows needs the free [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases/latest) driver. |
| Keyboard | Linux, Windows | Same, with keys. Needs no driver. |
| ZUIKI Mascon | Linux | Every notch has its own value, so nothing can get out of step. Needs the launch option `PROTON_ENABLE_HIDRAW=0x0F0D/0x00C1 %command%`. |

In menus, hold SELECT and press A (up), B (down) or C (right).

## Status

Reading the controller and navigating menus in Xbox mode work on Linux. The lever controls in the game, ZUIKI mode and the Windows version have not been confirmed with real hardware yet. On Windows the game also sees the adapter itself; if it asks you to set up a controller, cancel that. Adapters that can't report left and right at the same time may confuse some power notches.

## Development

```sh
pip install -r requirements.txt pytest
python -m densha_bridge
python -m pytest
```

## Credits

Lever encoding and ZUIKI values: documentation and projects by [Marc Riera](https://github.com/MarcRiera/ddgo-converter). Xbox emulation on Windows: ViGEmClient by Nefarius (MIT). License: MIT. Not affiliated with the makers of the game or the controllers.
