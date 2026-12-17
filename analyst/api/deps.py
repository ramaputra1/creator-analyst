"""Shared FastAPI dependencies: one DB connection per request, and the session check."""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import Depends

from analyst import db, jobs, security


def conn():
    c = db.connect(jobs.DB_PATH)
    try:
        yield c
    finally:
        c.close()


Conn = Annotated[sqlite3.Connection, Depends(conn)]

# Every /api router except the health check uses this.
auth = [Depends(security.require_session)]
