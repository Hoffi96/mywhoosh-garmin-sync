# C#-Version

Diese Branch-Version ist eine ASP.NET-Core-8-Konvertierung der Python-/FastAPI-Anwendung.

## Starten

```bash
cp .env.example .env
# Zugangsdaten in .env ergänzen
docker compose up --build -d
```

Die Weboberfläche ist anschließend unter `http://localhost:8000/` erreichbar.

## Endpunkte

- `GET /health`
- `GET /`
- `POST /refresh`
- `POST /sync/{activityId}`
- `POST /sync-all`

## Hinweise

- Die MyWhoosh-Logik, Aktivitäts-Parsing, SQLite-Datenmodell, Sync-Statusmaschine und der Hintergrund-Sync sind in C# implementiert.
- Die FIT-Nachbearbeitung ist standardmäßig deaktiviert. Der `FitService` ist der Integrationspunkt für eine C#-FIT-Bibliothek.
- Der Garmin-Upload verwendet einen konfigurierbaren Garmin-Connect-Endpunkt. Je nach Garmin-Authentifizierung kann ein OAuth-/Session-Token-Flow ergänzt werden müssen.
