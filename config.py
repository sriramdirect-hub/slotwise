import os
from dotenv import load_dotenv
import mysql.connector

load_dotenv()


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_NAME = os.getenv("DB_NAME", "slotwise")
    DB_TEST_NAME = os.getenv("DB_TEST_NAME", "slotwise_test")


def get_connection(test=False):
    """Return a MySQL connection to the main or test database."""
    return mysql.connector.connect(
        host=Config.DB_HOST,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        database=Config.DB_TEST_NAME if test else Config.DB_NAME,
    )