"""Local development and WSGI entrypoint for RideCompare."""

from __future__ import annotations

from ridecompare import create_app
from ridecompare.config import Config

app = create_app(Config)

if __name__ == "__main__":
    app.run(
        host=app.config["HOST"],
        port=app.config["PORT"],
        debug=app.config["DEBUG"],
    )
