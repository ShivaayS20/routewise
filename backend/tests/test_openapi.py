from app.export_openapi import OPENAPI_PATH, render_openapi


def test_frontend_contract_is_current() -> None:
    """If this fails, run `python -m app.export_openapi`, then `npm run types` in frontend."""
    assert OPENAPI_PATH.read_text(encoding="utf-8") == render_openapi()
