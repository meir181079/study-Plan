from __future__ import annotations

import json

from app.utils.config_manager import ConfigManager, Settings


def test_legacy_daily_times_migrate_to_weekday_settings(tmp_path):
    manager = ConfigManager(tmp_path)
    manager.config_dir.mkdir(exist_ok=True)
    manager.path.write_text(json.dumps({
        "default_daily_minutes": 210,
        "friday_minutes": 80,
        "saturday_minutes": 40,
    }), encoding="utf-8")

    settings = manager.load()

    assert [
        settings.study_sunday_minutes,
        settings.study_monday_minutes,
        settings.study_tuesday_minutes,
        settings.study_wednesday_minutes,
        settings.study_thursday_minutes,
    ] == [210] * 5
    assert settings.study_friday_minutes == 80
    assert settings.study_saturday_minutes == 40


def test_weekday_study_times_persist_and_validate(tmp_path):
    manager = ConfigManager(tmp_path)
    settings = Settings(
        study_sunday_minutes=60, study_friday_minutes=240, bagrut_prep_minutes=210,
    )
    assert settings.validate() == []
    manager.save(settings)
    loaded = manager.load()
    assert loaded.study_sunday_minutes == 60
    assert loaded.study_friday_minutes == 240
    assert loaded.bagrut_prep_minutes == 210

    settings.study_sunday_minutes = 1441
    assert settings.validate()
