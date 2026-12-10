from apscheduler.schedulers.background import BackgroundScheduler
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy

from app.shared.timezone import BRAZIL_TZ


db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
scheduler = BackgroundScheduler(timezone=BRAZIL_TZ)


__all__ = ["db", "migrate", "login_manager", "scheduler"]
