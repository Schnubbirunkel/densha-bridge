# Densha Bridge

[English](README.md) · **Deutsch**

**Retro Rail: Japan!** mit dem PlayStation-1-Controller „Densha de GO!“ mit zwei Hebeln (SLPH-00051) am USB-Adapter spielen, unter **Linux** und **Windows**.

![Hauptfenster](docs/screenshots/de_2_xbox.png)

Der Adapter meldet die Hebel als seltsame Tastenkombinationen. Densha Bridge macht daraus wieder Stufen und gibt sie ans Spiel weiter.

## Download

[Neueste Version](https://github.com/Schnubbirunkel/densha-bridge/releases/latest)

- **Linux:** `Densha_Bridge.AppImage` ausführbar machen und starten.
- **Windows:** `Densha_Bridge.exe`. Die Datei ist nicht signiert, SmartScreen warnt deshalb eventuell: „Weitere Informationen“ → „Trotzdem ausführen“.

Neue Versionen meldet das Programm selbst und spielt sie mit einem Klick ein.

## Loslegen

1. In Steam: Retro Rail: Japan! → Eigenschaften → Controller → **Steam Input deaktivieren**.
2. **Controller einrichten** anklicken und den Schritten folgen.
3. Modus wählen, **Verbinden** anklicken, dann das Spiel starten.
4. Vor jeder Fahrt den Bremshebel auf B8 stellen, nicht auf Notbremse: Die beendet die Fahrt. Verrutschen die Stufen doch einmal, SELECT halten, die Hebel auf die Stufe stellen, die das Spiel anzeigt, und loslassen.

| Modus | System | So funktioniert er |
|---|---|---|
| Xbox-Controller | Linux, Windows | Sendet einzelne Schritte hoch oder runter. Womit, lässt sich im laufenden Spiel umstellen. Windows braucht den kostenlosen Treiber [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases/latest). |
| Tastatur | Linux, Windows | Genauso, mit Tasten. Braucht keinen Treiber. |
| ZUIKI-Mascon | Linux | Jede Raste hat ihren eigenen Wert, es kann nichts verrutschen. Braucht die Startoption `PROTON_ENABLE_HIDRAW=0x0F0D/0x00C1 %command%`. |

In Menüs SELECT halten und A (hoch), B (runter) oder C (rechts) drücken.

## Stand

Unter Linux funktionieren das Auslesen des Controllers und die Menüs im Xbox-Modus. Die Hebel im Spiel, der ZUIKI-Modus und die Windows-Version sind noch nicht mit echter Hardware bestätigt. Unter Windows sieht das Spiel zusätzlich den Adapter selbst. Fragt es nach der Einrichtung eines Controllers, brich das ab. Adapter, die links und rechts nicht gleichzeitig melden können, bringen eventuell einzelne Fahrstufen durcheinander.

## Entwicklung

```sh
pip install -r requirements.txt pytest
python -m densha_bridge
python -m pytest
```

## Dank

Hebel-Kodierung und ZUIKI-Werte: Dokumentation und Projekte von [Marc Riera](https://github.com/MarcRiera/ddgo-converter). Xbox-Nachbildung unter Windows: ViGEmClient von Nefarius (MIT). Lizenz: MIT. Keine Verbindung zu den Herstellern des Spiels oder der Controller.
