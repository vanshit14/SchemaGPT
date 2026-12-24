"""Manually verify the discovery connection."""
from app.db import test_connection


if __name__ == "__main__":
    test_connection()
