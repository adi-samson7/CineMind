"""Offline ranking evaluation on local interactions with a time-based split."""

from __future__ import annotations

import argparse
import json

import _common  # noqa: F401

from app.database.session import session_scope
from app.services.analytics_service import AnalyticsService


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-k", type=int, default=10)
    args = parser.parse_args()
    with session_scope() as db:
        report = AnalyticsService.run_offline_evaluation(db, args.k)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
