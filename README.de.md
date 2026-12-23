# Densha Bridge

[English](README.md) · **Deutsch**

**Retro Rail: Japan!** und **Japanese Rail Sim: Operating the MEITETSU Line** mit dem PlayStation-1-Controller „Densha de GO!“ mit zwei Hebeln (SLPH-00051) am USB-Adapter spielen, unter **Linux** und **Windows**.

![Hauptfenster](docs/screenshots/de_2_xbox.png)

Der Adapter meldet die Hebel als seltsame Tastenkombinationen. Densha Bridge macht daraus wieder Stufen und gibt sie ans Spiel weiter.

## Download

[Neueste Version](https://github.com/Schnubbirunkel/densha-bridge/releases/latest)

- **Linux:** `Densha_Bridge.AppImage` ausführbar machen und starten.
- **Windows:** `Densha_Bridge.exe`. Die Datei ist nicht signiert, SmartScreen warnt deshalb eventuell: „Weitere Informationen“ → „Trotzdem ausführen“.

Neue Versionen meldet das Programm selbst und spielt sie mit einem Klick ein.

## Loslegen

1. In Steam: dein Spiel → Eigenschaften → Controller → **Steam Input deaktivieren**.
2. **Controller einrichten** anklicken und den Schritten folgen.
3. Spielprofil wählen. Die Einstellungen sind pro Spiel gespeichert, und der Startknopf öffnet das passende. **Verbinden** anklicken, dann das Spiel starten.
4. Retro Rail: Vor jeder Fahrt den Bremshebel auf B8 stellen, nicht auf Notbremse: Die beendet die Fahrt. Verrutschen die Stufen doch einmal, SELECT halten, die Hebel auf die Stufe stellen, die das Spiel anzeigt, und loslassen.

### Retro Rail: Japan!

| Modus | System | So funktioniert er |
|---|---|---|
| Xbox-Controller | Linux, Windows | Sendet einzelne Schritte hoch oder runter. Womit, lässt sich im laufenden Spiel umstellen. Windows braucht den kostenlosen Treiber [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases/latest). |
| Tastatur | Linux, Windows | Genauso, mit Tasten. Braucht keinen Treiber. |
| ZUIKI-Mascon (empfohlen) | Linux | Jede Raste hat ihren eigenen Wert, es kann nichts verrutschen. Braucht die Startoption `PROTON_ENABLE_HIDRAW=0x0F0D/0x00C1 %command%`. |

In Menüs SELECT halten und A (hoch), B (runter) oder C (rechts) drücken.

### Japanese Rail Sim: Operating the MEITETSU Line

Das Profil braucht keine Startoption und keine Moduswahl. Das Spiel sieht einen Xbox-Controller, unter Windows ist dafür ViGEmBus nötig. Jede Raste wird zu Drücken auf A (Richtung Fahren) oder Y (Richtung Bremse), Neutral ist X. Der erste Hebelzug einer Fahrt gleicht die Stufen ab. Das Spiel hat 7 Bremsstufen, B8 wirkt deshalb wie B7. C ist die Hupe. A (Bestätigen) und B (Zurück) sind nur für Menüs: Während der Fahrt verstellen sie die Stufe. In Menüs die Hebel nicht bewegen, oder dabei SELECT halten.

Springt die Fahrstufe beim Bewegen des Hebels hin und her, hilft der Haken **Fahrhebel glätten**. Er wird pro Spielprofil gespeichert.

### Japanese Rail Sim: Journey to Kyoto

Das Spiel bekommt Tastendrücke. Treiber und Steam-Einstellungen sind nicht nötig, aber sein Fenster muss im Vordergrund sein und seine Tasten müssen auf Standard stehen. Das Spiel hat selbst zwei Hebel, und jeder folgt deinem. Es kennt 4 Fahrstufen und 7 Bremsstufen, P5 wirkt deshalb wie P4 und B8 wie B7. A ist Bestätigen, B Zurück, C die Hupe, START Pause, SELECT wechselt die Führerstandsansicht. Verrutschen die Stufen, beide Hebel in Grundstellung bringen. Ersatzweise kann das Profil einen Xbox-Controller nachbilden (im Spiel Belegung TYPE-A, Steam Input deaktiviert, unter Windows ViGEmBus).

### JR EAST Train Simulator

Das Spiel bekommt Tastendrücke. Treiber und Startoption sind nicht nötig, aber sein Fenster muss im Vordergrund sein. Im Profil wählst du, ob der Zug einen Hebel (etwa E233) oder zwei (etwa 211) hat, wie viele Bremsstufen er kennt und welche Tastaturbelegung dein PC nutzt. A ist Bestätigen und Hupe, B bestätigt ATS, C ist EB-Reset, START ist Pause, SELECT blendet den Führerstand ein und aus. Verrutschen die Stufen, beide Hebel in Grundstellung bringen. Die Baureihe 185 und der KiHa 54 gehen noch nicht.

## Stand

Das MEITETSU-Profil ist unter Linux im Spiel bestätigt. Die Profile für JR EAST und Journey to Kyoto sind bisher nur simuliert getestet.


Unter Linux sind ZUIKI- und Xbox-Modus im Spiel bestätigt, der ZUIKI-Modus ist die bessere Wahl. Die Windows-Version ist noch nicht mit echter Hardware getestet. Unter Windows sieht das Spiel zusätzlich den Adapter selbst. Fragt es nach der Einrichtung eines Controllers, brich das ab. Adapter, die links und rechts nicht gleichzeitig melden können, bringen eventuell einzelne Fahrstufen durcheinander.

## Entwicklung

```sh
pip install -r requirements.txt pytest
python -m densha_bridge
python -m pytest
```

## Dank

Hebel-Kodierung und ZUIKI-Werte: Dokumentation und Projekte von [Marc Riera](https://github.com/MarcRiera/ddgo-converter). Xbox-Nachbildung unter Windows: ViGEmClient von Nefarius (MIT). Lizenz: MIT. Keine Verbindung zu den Herstellern des Spiels oder der Controller.
