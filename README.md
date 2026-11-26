# MyWhoosh → Garmin Connect Sync

Docker-basierte Webanwendung zum automatischen Synchronisieren von MyWhoosh-Aktivitäten zu Garmin Connect.

## Funktionen

- Automatischer MyWhoosh-Scan und Garmin-Upload
- Webinterface mit Aktivitätsliste und Sync-Status
- Manueller Sync pro Aktivität oder für die gesamte offene Historie
- FIT-Nachbearbeitung für bessere Garmin-Wertung
- SQLite-Datenbank unter `data/sync.db`
- Konfiguration ausschließlich über `.env`

## Start

```bash
cp .env.example .env
nano .env
docker compose up -d --build
```

Webinterface:

```text
http://localhost:8090/
```

## Wichtige Hinweise

- Garmin Connect stellt keine offizielle öffentliche Upload-API bereit. Die Anwendung nutzt daher die inoffizielle Mobile-SSO-Schnittstelle über `garminconnect`.
- MyWhoosh-API-Endpunkte können sich ändern. Pfade und Basis-URL sind deshalb über `.env` konfigurierbar.
- Zugangsdaten niemals committen. `.env` ist durch `.gitignore` ausgeschlossen.
