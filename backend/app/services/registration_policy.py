from sqlalchemy import select

from app.models import SystemSetting


def registration_enabled(db):
    return (
        db.scalar(
            select(SystemSetting.setting_value).where(
                SystemSetting.setting_key == "registration_enabled"
            )
        )
        is not False
    )
