# MyWhoosh → Garmin Connect Sync

Docker-basierte Webanwendung zum automatischen Synchronisieren von MyWhoosh-Aktivitäten zu Garmin Connect – mit Mehrbenutzer-Unterstützung.

## Funktionen

- Mehrere Benutzer (Rollen: Admin und Benutzer) mit eigenem Login
- Zugangsdaten für MyWhoosh und Garmin pro Benutzer im Webinterface unter "Zugangsdaten" (verschlüsselt gespeichert)
- Automatischer MyWhoosh-Scan und Garmin-Upload (Standard: alle 15 Minuten)
- Webinterface mit Aktivitätsliste und Sync-Status
- Manueller Sync und erneuter Sync pro Aktivität
- FIT-Nachbearbeitung für bessere Garmin-Wertung (optional)
- SQLite-Datenbank unter `data/mywhoosh.db`

## Start

Das Image wird bei jedem Push auf `main` per GitHub Actions gebaut und auf Docker Hub veröffentlicht: `hoffi1896/mywhoosh-garmin-sync`.

```bash
cp .env.example .env
nano .env
docker compose pull
docker compose up -d
```

Beispiel `docker-compose.yml`:

```yaml
services:
  mywhoosh-garmin-sync:
    image: hoffi1896/mywhoosh-garmin-sync:latest
    pull_policy: always
    container_name: mywhoosh-garmin-sync
    restart: unless-stopped
    ports:
      - "8090:8000"
    env_file:
      - .env
    volumes:
      - ./data:/app/data
```

Webinterface: `http://localhost:8090/`

### Erster Admin

Setze in der `.env` `INITIAL_ADMIN_EMAIL` und `INITIAL_ADMIN_PASSWORD`. Beim Start wird dieser Admin angelegt, falls er noch nicht existiert. Danach melden sich alle Benutzer über `/login` an und hinterlegen ihre Zugangsdaten unter "Zugangsdaten".

## Daten und Persistenz

Alles liegt im Volume `./data`:

| Pfad | Inhalt |
|---|---|
| `data/mywhoosh.db` | SQLite-Datenbank (Benutzer, Aktivitäten, verschlüsselte Zugangsdaten) |
| `data/secret_key` | Schlüssel für Sitzungen (wird erzeugt, falls `SECRET_KEY` leer ist) |
| `data/credential_key` | Schlüssel zur Verschlüsselung der Zugangsdaten (wird erzeugt, falls `CREDENTIAL_ENCRYPTION_KEY` leer ist) |
| `data/garmin_tokens/user_<id>/` | Garmin-Login-Tokens, ein Ordner pro Benutzer |

Sichere `data/credential_key` zusammen mit der Datenbank. Ohne den Schlüssel lassen sich die gespeicherten Zugangsdaten nicht mehr entschlüsseln.

## Update

```bash
docker compose pull
docker compose up -d
```

Auf einer Synology (Container Manager): Projekt stoppen und danach mit "Erstellen" neu bauen. Mit `pull_policy: always` im Compose-File wird dabei immer das aktuelle Image gezogen.

## Entwicklung und CI

`.github/workflows/docker.yml` baut bei jedem Push auf `main` das Image und pusht es als `hoffi1896/mywhoosh-garmin-sync` (Tags `latest` und `sha-<commit>`) nach Docker Hub. Dafür sind im GitHub-Repository diese Secrets nötig:

- `DOCKERHUB_USERNAME`
- `DOCKERHUB_TOKEN` (Docker-Hub-Access-Token mit Read & Write)

## Wichtige Hinweise

- Garmin Connect stellt keine offizielle öffentliche Upload-API bereit. Die Anwendung nutzt daher die inoffizielle Mobile-SSO-Schnittstelle über `garminconnect`.
- MyWhoosh-API-Endpunkte können sich ändern. Pfade und Basis-URL sind deshalb über `.env` konfigurierbar.
- Zugangsdaten niemals committen. `.env` ist durch `.gitignore` ausgeschlossen.
