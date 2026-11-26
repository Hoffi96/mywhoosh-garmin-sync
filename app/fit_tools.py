import logging
import tempfile
from pathlib import Path

from app.config import FIT_FIX_ENABLED

logger = logging.getLogger(__name__)


class FitFixError(Exception):
    pass


def fix_fit(
    content: bytes,
    activity_name: str = "MyWhoosh Ride",
    training_stress_score: float | None = None,
) -> bytes:
    """Bereitet eine MyWhoosh-FIT-Datei für Garmin Connect auf."""
    if not FIT_FIX_ENABLED:
        return content

    try:
        import fit_tool
        from fit_tool.fit_file_builder import FitFileBuilder
        from fit_tool.profile.messages.session_message import SessionMessage
        from fit_tool.profile.messages.record_message import RecordMessage
    except ImportError as exc:
        raise FitFixError(
            "FIT-Bearbeitungsbibliothek nicht verfügbar. "
            "Setze FIT_FIX_ENABLED=false oder installiere fit-tool."
        ) from exc

    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "input.fit"
        target = Path(tmp) / "output.fit"
        source.write_bytes(content)

        try:
            fit_file = fit_tool.FitFile.from_file(str(source))
        except Exception as exc:
            raise FitFixError(f"FIT-Datei konnte nicht gelesen werden: {exc}") from exc

        session = None
        records = []

        for message in fit_file.messages:
            if isinstance(message, RecordMessage):
                records.append(message)
            elif isinstance(message, SessionMessage):
                session = message

        if session is None:
            logger.warning("Keine FIT-Session gefunden; Datei wird unverändert hochgeladen.")
            return content

        powers = [r.power for r in records if getattr(r, "power", None) and r.power > 0]
        heart_rates = [
            r.heart_rate for r in records
            if getattr(r, "heart_rate", None) and r.heart_rate > 0
        ]
        cadences = [
            r.cadence for r in records
            if getattr(r, "cadence", None) and r.cadence > 0
        ]

        if powers and not session.avg_power:
            session.avg_power = round(sum(powers) / len(powers))
        if powers and not session.max_power:
            session.max_power = max(powers)
        if heart_rates and not session.avg_heart_rate:
            session.avg_heart_rate = round(sum(heart_rates) / len(heart_rates))
        if heart_rates and not session.max_heart_rate:
            session.max_heart_rate = max(heart_rates)
        if cadences and not session.avg_cadence:
            session.avg_cadence = round(sum(cadences) / len(cadences))

        if training_stress_score and training_stress_score > 0:
            tss_written = False
            for field in (
                "training_stress_score",
                "total_training_stress_score",
            ):
                if hasattr(session, field):
                    try:
                        setattr(session, field, round(training_stress_score))
                        tss_written = True
                        break
                    except Exception as exc:
                        logger.warning(
                            "TSS konnte nicht in FIT-Feld %s geschrieben werden: %s",
                            field,
                            exc,
                        )

            if not tss_written:
                logger.warning(
                    "FIT-Session unterstützt kein TSS-Feld; TSS bleibt unverändert."
                )

        session.manufacturer = 1
        session.product = 2891
        session.sw_version = 1000

        builder = FitFileBuilder(auto_define=True)
        for message in fit_file.messages:
            if isinstance(message, RecordMessage) and hasattr(message, "temperature"):
                message.temperature = None
            builder.add(message)

        output = builder.build()
        output.to_file(str(target))
        return target.read_bytes()
