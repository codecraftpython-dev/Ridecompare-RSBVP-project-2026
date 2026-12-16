"""Local development and WSGI entrypoint for RideCompare."""

from __future__ import annotations

import os

from ridecompare import create_app
from ridecompare.config import Config, ProductionConfig

_cfg = ProductionConfig if os.getenv("FLASK_ENV", "").strip().lower() == "production" else Config
app = create_app(_cfg)

if __name__ == "__main__":
    app.run(
        host=app.config["HOST"],
        port=app.config["PORT"],
        debug=app.config["DEBUG"],
    )
