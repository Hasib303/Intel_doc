import pytest
from fastapi.testclient import TestClient

from app.main import app


DOCUMENTS = "/api/documents"


@pytest.mark.parametrize(("url", "params"), [
    (DOCUMENTS, {"limit": -1}),
    (DOCUMENTS, {"offset": -1}),
    (DOCUMENTS, {"status": "unknown"}),
    (f"{DOCUMENTS}/search", {"q": "  "}),
    (f"{DOCUMENTS}/search", {"q": "invoice", "limit": 0}),
])
def test_invalid_list_and_search_parameters_return_422(url, params):
    assert TestClient(app).get(url, params=params).status_code == 422
