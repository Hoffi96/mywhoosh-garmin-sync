import logging
import os
import tempfile
from pathlib import Path

from app.config import FIT_FIX_ENABLED

logger = logging.getLogger(__name__)

GARMIN_MANUFACTURER = 1
GARMIN_PRODUCT = int(os.getenv("FIT_GARMIN_PRODUCT", "3122"))  # 3122 = Edge 830
GARMIN_SERIAL = int(os.getenv("FIT_GARMIN_SERIAL", "3400000001"))
GARMIN_SW_VERSION = 20.0


class FitFixError(Exception):
    pass


def fix_fit(
    content: bytes,
    activity_name: str = "MyWhoosh Ride",
    training_stress_score: float | None = None,
) -> bytes:
    """Bereitet eine MyWhoosh-FIT-Datei für Garmin Connect auf (emuliert ein Garmin-Gerät)."""
    if not FIT_FIX_ENABLED:
        return content

    try:
        import fit_tool
        from fit_tool.definition_message import DefinitionMessage
        from fit_tool.fit_file_builder import FitFileBuilder
        from fit_tool.profile.messages.session_message import SessionMessage
        from fit_tool.profile.messages.record_message import RecordMessage
        from fit_tool.profile.messages.file_id_message import FileIdMessage
        from fit_tool.profile.messages.device_info_message import DeviceInfoMessage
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

        messages = [
            r.message for r in fit_file.records
            if not isinstance(r.message, DefinitionMessage)
        ]

        session = None
        records = []

        for message in messages:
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
            for field in ("training_stress_score", "total_training_stress_score"):
                if hasattr(session, field):
                    try:
                        setattr(session, field, round(training_stress_score))
                        break
                    except Exception as exc:
                        logger.warning("TSS konnte nicht in %s geschrieben werden: %s", field, exc)

        has_device_info = False
        for message in messages:
            if isinstance(message, FileIdMessage):
                message.manufacturer = GARMIN_MANUFACTURER
                message.product = GARMIN_PRODUCT
                message.serial_number = GARMIN_SERIAL
            elif isinstance(message, DeviceInfoMessage):
                has_device_info = True
                message.manufacturer = GARMIN_MANUFACTURER
                message.product = GARMIN_PRODUCT
                message.serial_number = GARMIN_SERIAL
                message.software_version = GARMIN_SW_VERSION
                try:
                    message.garmin_product = GARMIN_PRODUCT
                except Exception:
                    pass

        builder = FitFileBuilder(auto_define=True)
        device_info_added = has_device_info
        for message in messages:
            if isinstance(message, RecordMessage) and hasattr(message, "temperature"):
                message.temperature = None
            builder.add(message)
            if isinstance(message, FileIdMessage) and not device_info_added:
                info = DeviceInfoMessage()
                info.device_index = 0
                info.manufacturer = GARMIN_MANUFACTURER
                info.product = GARMIN_PRODUCT
                info.serial_number = GARMIN_SERIAL
                info.software_version = GARMIN_SW_VERSION
                builder.add(info)
                device_info_added = True

        output = builder.build()
        output.to_file(str(target))
        return target.read_bytes()
