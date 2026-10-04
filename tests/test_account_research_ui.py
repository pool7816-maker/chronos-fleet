from pathlib import Path
import sqlite3
import pytest

def test_new_research_panel_has_no_import_load_database_or_network(monkeypatch):
    def deny(*a,**k):raise AssertionError("UI load must not access DB/network")
    monkeypatch.setattr(sqlite3,"connect",deny)
    import socket
    monkeypatch.setattr(socket.socket,"connect",deny)
    from streamlit.testing.v1 import AppTest
    app=AppTest.from_string("import streamlit as st\nfrom ui.account_research_panel import render_account_research_panel\nrender_account_research_panel(st)\n").run(timeout=15)
    assert not app.exception
    assert any("동결 계좌 연구 입력" in str(item.label) for item in app.get("file_uploader"))

def test_system_health_new_panel_read_only(temp_db,monkeypatch):
    from database import require_database_path
    import socket
    monkeypatch.setattr(socket.socket,"connect",lambda *a,**k:(_ for _ in ()).throw(AssertionError("network forbidden")))
    from streamlit.testing.v1 import AppTest
    path=Path(require_database_path());before=path.read_bytes()
    app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"pages"/"10_system_health.py")).run(timeout=30)
    assert not app.exception
    assert path.read_bytes()==before
