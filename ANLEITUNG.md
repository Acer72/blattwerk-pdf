# Blattwerk PDF

PDF-Betrachter und -Editor für **macOS und Windows**.

## Starten

| | Mac | Windows |
|---|---|---|
| Fertige App | ist unter „Programme“ installiert | Download: https://github.com/Acer72/blattwerk-pdf/releases/latest |
| Direkt aus dem Quellcode | `Start Mac.command` doppelklicken | `Start Windows.bat` doppelklicken |
| Eigene App bauen | `App bauen Mac.command` | `App bauen Windows.bat` → `dist\Blattwerk PDF\Blattwerk PDF.exe` und ZIP zum Weitergeben |

Voraussetzung für Skripte: Python 3.9 oder neuer (Windows: https://www.python.org, beim Installieren „Add to PATH“ anhaken).
Beim ersten Start werden PySide6 und PyMuPDF automatisch installiert.

> Windows ohne Installation: Wer statt der einzelnen .exe lieber einen Ordner möchte, nimmt **Blattwerk-PDF-Windows.zip**
> (gibt es ab der nächsten veröffentlichten Version): Rechtsklick → „Alle extrahieren“, dann im Ordner „Blattwerk PDF“
> doppelklicken. Nicht direkt aus dem ZIP starten, und den Ordner zusammenlassen.

> Mac: Beim ersten Öffnen der App ggf. **Rechtsklick → Öffnen**, da sie nicht von Apple signiert ist.

## Aufbau des Fensters

Oben stehen sechs Reiter: **Ansehen, Kommentieren, Bearbeiten, Seiten, Formular, Schützen**. Jeder zeigt nur die
Werkzeuge, die dazu gehören. Links die Seitenleiste mit **Seiten, Lesezeichen und Kommentaren**. Farbe, Linienstärke und
Schriftgröße erscheinen unten rechts, sobald das gewählte Werkzeug sie braucht. **Esc** führt immer zurück zu „Auswählen“.

## Funktionen

- **Ansehen:** mehrere Dokumente in Tabs, Zoom (Strg/Cmd + Mausrad, Trackpad-Pinch), Suche (Strg/Cmd+F, F3), Drucken,
  Lesezeichen anlegen/umbenennen/löschen, Text auch über mehrere Seiten auswählen, mit anderer PDF vergleichen (nur Text)
- **Links:** Sprünge im Dokument gehen sofort. Vor Internetadressen wird die echte Adresse gezeigt und gefragt.
  Links auf Programme oder andere Dateien werden nicht geöffnet.
- **Kommentieren:** Markieren, Unterstreichen, Durchstreichen, Notizen, Text, Freihand, Formen, Stempel, Radierer.
  Anklicken und ziehen verschiebt, die Anfasser ändern die Größe, **Entf** löscht, Doppelklick ändert den Text.
  Markierungen von Text bleiben am Text und lassen sich nur löschen oder umfärben.
- **Bearbeiten:** vorhandenen Text ändern, Bild und Unterschrift einfügen (danach verschiebbar), Link einfügen, Bereich
  abdecken, Kopf-/Fußzeile, Seitenzahlen, Wasserzeichen
- **Seiten:** drehen, löschen, leere Seite, PDF/Bild einfügen, anhängen, per Drag & Drop umsortieren, als neue PDF
  speichern, aufteilen (nach Seitenzahl, Bereichen oder Lesezeichen), zuschneiden
- **Formular:** Felder direkt auf der Seite ausfüllen (**Tab** springt zum nächsten); Textfeld, Kontrollkästchen und
  Auswahlliste anlegen, anordnen und löschen; Kommentare und Felder fest einbetten
- **Schützen:** Bereich oder alle Treffer eines Begriffs schwärzen, Passwort und Berechtigungen setzen/entfernen,
  Dokumenteigenschaften ändern oder entfernen, PDF verkleinern
- **Datei → Exportieren:** Seiten als PNG/JPEG, Text als TXT
- Rückgängig/Wiederholen (je Dokument, bis zu 50 Schritte, bei sehr großen Dateien weniger)
- Öffnet auch Bilder (PNG/JPG/TIFF), XPS und EPUB und wandelt sie in PDF um

## Hinweise und Grenzen

- „Text bearbeiten“ ersetzt den angeklickten Textabschnitt. Ist die Originalschrift nicht verfügbar, wird eine ähnliche
  Standardschrift (Helvetica/Times/Courier) verwendet.
- **Die Unterschrift ist ein Bild**, keine digitale Signatur mit Zertifikat. Digitale Signaturen werden weder erstellt
  noch geprüft; eine vorhandene wird durch Ändern und Speichern ungültig.
- **Keine Texterkennung (OCR):** In eingescannten Seiten kann nicht gesucht und kein Text geändert werden. „Alle Treffer
  schwärzen“ findet dort nichts und weist darauf hin.
- „Abdecken“ und „Zuschneiden“ verstecken nur. Vertrauliches mit **Schwärzen** entfernen, speichern und das Ergebnis
  selbst noch einmal ansehen. Begriffe in Kommentaren, Lesezeichen oder Eigenschaften meldet das Programm, entfernt sie
  aber nicht von allein.
- **Passwort:** Nur ein Passwort zum Öffnen verschlüsselt wirklich (AES-256). Berechtigungen (z. B. „kein Drucken“) sind
  eine Bitte an andere Programme; Blattwerk selbst setzt sie beim Bearbeiten nicht durch. Ein vorhandener Schutz bleibt
  beim Speichern erhalten. Vergessene Passwörter lassen sich nicht wiederherstellen.
- Beim **Aufteilen** und bei „Als neue PDF“ entstehen Dateien ohne den Passwortschutz des Originals, sofern kein neuer
  Schutz gesetzt wurde.
- Kopfzeilen, Seitenzahlen und Wasserzeichen werden Teil der Seite. Entfernen geht nur über Rückgängig.
- Formulare mit eigenen Berechnungen (JavaScript) rechnen nicht automatisch; Optionsfelder lassen sich ausfüllen, aber
  nicht neu anlegen.
- Lizenz: PyMuPDF steht unter AGPL – für private Nutzung problemlos; bei kommerziellem Weitervertrieb Lizenz beachten.
