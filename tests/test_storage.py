from datetime import date

from parking_sync.storage import extension_for_content_type, write_response


def test_write_response_saves_raw(tmp_path):
    body = '{"ok": true, "id": 42}'
    path = write_response(body, tmp_path, date(2026, 6, 2), "json")

    assert path.name == "parking-2026-06-02.json"
    assert path.read_text(encoding="utf-8") == body


def test_write_response_overwrites_same_date(tmp_path):
    write_response("first", tmp_path, date(2026, 6, 2), "txt")
    path = write_response("second", tmp_path, date(2026, 6, 2), "txt")
    assert path.read_text(encoding="utf-8") == "second"


def test_no_tmp_file_left_behind(tmp_path):
    write_response("x", tmp_path, date(2026, 6, 2), "json")
    assert list(tmp_path.glob("*.tmp")) == []


def test_extension_for_content_type():
    assert extension_for_content_type("application/json") == "json"
    assert extension_for_content_type("application/json; charset=utf-8") == "json"
    assert extension_for_content_type("text/plain") == "txt"
    assert extension_for_content_type("application/xml") == "xml"
    # Unknown or empty types fall back to json.
    assert extension_for_content_type("application/octet-stream") == "json"
    assert extension_for_content_type("") == "json"
