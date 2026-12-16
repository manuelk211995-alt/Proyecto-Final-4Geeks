import os

# Base de datos SQLite en memoria y claves falsas: los tests nunca tocan la BD real ni la API de Gemini
os.environ["DATABASE_URL"] = "sqlite://"
os.environ.setdefault("FLASK_APP_KEY", "test-secret")
os.environ.setdefault("GOOGLE_API_KEY", "test-key")

import pytest  # noqa: E402

from app import app as flask_app  # noqa: E402
from api.models import db  # noqa: E402


@pytest.fixture()
def app():
    flask_app.config.update(TESTING=True)
    with flask_app.app_context():
        db.create_all()
        yield flask_app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def crear_usuario_y_token(client, email="ana@example.com", password="secreta123"):
    client.post("/api/signup", json={"email": email, "password": password})
    res = client.post("/api/login", json={"email": email, "password": password})
    return res.get_json()["token"]


@pytest.fixture()
def token(client):
    return crear_usuario_y_token(client)
