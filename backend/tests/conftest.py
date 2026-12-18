import os
from importlib import import_module


_DATABASE_URL_UNSET = object()


def pytest_configure():
    # Importing the FastAPI app creates its declared schema. Initialize it with
    # an in-memory database, then restore the test runner's original environment.
    original_database_url = os.environ.get("DATABASE_URL", _DATABASE_URL_UNSET)
    os.environ["DATABASE_URL"] = "sqlite://"
    try:
        import_module("app.main")
    finally:
        if original_database_url is _DATABASE_URL_UNSET:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = original_database_url
