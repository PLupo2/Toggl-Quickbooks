"""Needs Attention dismissal: per-entry/per-group dismiss (and reversal)
that removes an entry from the card + dashboard count and excludes it from
future sync runs + preflight counts, without ever touching sync_log, Toggl,
or QBO.

Route-level tests drive a temp SQLite DB built from db.init_db (real schema,
including the new needs_attention_dismissal table). sync_engine-level tests
mock Toggl/Back Office/QBO the same way tests/test_preflight_mapping_hold.py
does, to prove the real sync walk (not just the preflight predictor) skips a
dismissed entry.
"""
import pytest

import back_office_client
import db
import qbo_client
import routes
import sync_engine
from toggl_client import TogglClient


class _FakeRequest:
    """Stands in for the FastAPI Request auth.require_access reads; avoids
    pulling a real Cloudflare JWT into these tests."""


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    path = tmp_path / "t.db"
    monkeypatch.setattr(db, "DB_PATH", str(path))
    db.init_db()
    monkeypatch.setattr(back_office_client, "build_mapping_lookups", lambda abort_on_failure=True: {
        "users": {}, "clients": {}, "tasks": {}, "projects": {},
    })
    monkeypatch.setattr("auth.require_access", lambda request: "philip@pltheatrical.com")
    return str(path)


def _insert(**f):
    cols = ["synced_at", "toggl_entry_id", "qbo_timeactivity_id", "date", "duration",
            "toggl_user", "qbo_employee", "toggl_client", "toggl_project", "qbo_customer",
            "qbo_project", "toggl_task", "qbo_service_item", "description", "billable",
            "status", "error", "toggl_project_id", "toggl_task_id", "toggl_user_id"]
    defaults = {c: "" for c in cols}
    defaults["billable"] = 0
    defaults.update(f)
    conn = db.get_db()
    conn.execute(
        f"INSERT INTO sync_log ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
        [defaults[c] for c in cols],
    )
    conn.commit()
    conn.close()


def _dismissal_rows():
    conn = db.get_db()
    rows = [dict(r) for r in conn.execute("SELECT * FROM needs_attention_dismissal")]
    conn.close()
    return rows


# ---- dismissNeedsAttention / undismissNeedsAttention ----

def test_dismiss_removes_entry_from_card_and_dashboard_count(temp_db):
    _insert(toggl_entry_id="A", status="Failed", toggl_project="HTS", toggl_user="Jane",
            date="2026-11-10", duration="1:30",
            error="No QBO customer mapping for client: (no client)")
    assert routes._get_needs_attention({})["count"] == 1
    assert routes._get_dashboard({})["needs_attention_count"] == 1

    result = routes._post_dismiss_needs_attention({"entryIds": ["A"], "_request": _FakeRequest()})
    assert result["dismissed"] == 1

    assert routes._get_needs_attention({})["count"] == 0
    assert routes._get_dashboard({})["needs_attention_count"] == 0


def test_dismiss_records_who_and_when(temp_db):
    _insert(toggl_entry_id="B", status="Held",
            error="Waiting on bill rate: no bill rate set in Back Office for this role on this project.")
    routes._post_dismiss_needs_attention({"entryIds": ["B"], "_request": _FakeRequest()})

    rows = _dismissal_rows()
    assert len(rows) == 1
    assert rows[0]["toggl_entry_id"] == "B"
    assert rows[0]["dismissed_by"] == "philip@pltheatrical.com"
    assert rows[0]["reason"] == "no_rate"
    assert rows[0]["dismissed_at"]  # non-empty timestamp


def test_dismiss_does_not_delete_sync_log_row(temp_db):
    _insert(toggl_entry_id="C", status="Failed", error="No QBO service item mapping for task: (no task).")
    routes._post_dismiss_needs_attention({"entryIds": ["C"], "_request": _FakeRequest()})

    conn = db.get_db()
    row = conn.execute("SELECT * FROM sync_log WHERE toggl_entry_id='C'").fetchone()
    conn.close()
    assert row is not None
    assert row["status"] == "Failed"  # untouched


def test_dismiss_group_multiple_entries_at_once(temp_db):
    _insert(toggl_entry_id="D1", status="Failed", error="No QBO customer mapping for client: (no client)")
    _insert(toggl_entry_id="D2", status="Failed", error="No QBO customer mapping for client: (no client)")
    _insert(toggl_entry_id="D3", status="Held",
            error="Waiting on bill rate: no bill rate set in Back Office for this role on this project.")

    result = routes._post_dismiss_needs_attention({"entryIds": ["D1", "D2"], "_request": _FakeRequest()})
    assert result["dismissed"] == 2

    out = routes._get_needs_attention({})
    assert out["count"] == 1
    assert out["entries"][0]["entry_id"] == "D3"


def test_undismiss_restores_entry(temp_db):
    _insert(toggl_entry_id="E", status="Failed", error="No QBO customer mapping for client: (no client)")
    routes._post_dismiss_needs_attention({"entryIds": ["E"], "_request": _FakeRequest()})
    assert routes._get_needs_attention({})["count"] == 0

    result = routes._post_undismiss_needs_attention({"entryIds": ["E"]})
    assert result["undismissed"] == 1
    assert routes._get_needs_attention({})["count"] == 1
    assert _dismissal_rows() == []


def test_dismiss_missing_entry_ids_returns_error(temp_db):
    result = routes._post_dismiss_needs_attention({"_request": _FakeRequest()})
    assert result["dismissed"] == 0
    assert "error" in result


def test_undismiss_missing_entry_ids_returns_error(temp_db):
    result = routes._post_undismiss_needs_attention({})
    assert result["undismissed"] == 0
    assert "error" in result


def test_redismissing_refreshes_who_and_when(temp_db, monkeypatch):
    _insert(toggl_entry_id="F", status="Failed", error="No QBO customer mapping for client: (no client)")
    routes._post_dismiss_needs_attention({"entryIds": ["F"], "_request": _FakeRequest()})

    monkeypatch.setattr("auth.require_access", lambda request: "diego@pltheatrical.com")
    routes._post_dismiss_needs_attention({"entryIds": ["F"], "_request": _FakeRequest()})

    rows = _dismissal_rows()
    assert len(rows) == 1  # upsert, not a duplicate row
    assert rows[0]["dismissed_by"] == "diego@pltheatrical.com"


# ---- getDismissedEntries ----

def test_get_dismissed_entries_lists_with_metadata(temp_db):
    _insert(toggl_entry_id="G", status="Failed", toggl_project="SN26", toggl_user="Phil",
            date="2026-11-12", duration="2:00",
            error="No QBO customer mapping for client: (no client)")
    routes._post_dismiss_needs_attention({"entryIds": ["G"], "_request": _FakeRequest()})

    out = routes._get_dismissed_entries({})
    assert out["count"] == 1
    e = out["entries"][0]
    assert e["entry_id"] == "G"
    assert e["project"] == "SN26" and e["person"] == "Phil"
    assert e["hours"] == 2.0
    assert e["dismissed_by"] == "philip@pltheatrical.com"
    assert e["reason"] == "no_client"


def test_get_dismissed_entries_empty_when_none_dismissed(temp_db):
    assert routes._get_dismissed_entries({}) == {"count": 0, "entries": []}


# ---- action registration ----

def test_actions_registered():
    assert routes.POST_ONLY_ACTIONS["dismissNeedsAttention"] is routes._post_dismiss_needs_attention
    assert routes.POST_ONLY_ACTIONS["undismissNeedsAttention"] is routes._post_undismiss_needs_attention
    assert routes.READ_ACTIONS["getDismissedEntries"] is routes._get_dismissed_entries
    assert "dismissNeedsAttention" not in routes.READ_ACTIONS
    assert "undismissNeedsAttention" not in routes.READ_ACTIONS


def test_dispatch_rejects_get_for_dismiss_actions():
    assert routes._dispatch("dismissNeedsAttention", {}, is_post=False).status_code == 405
    assert routes._dispatch("undismissNeedsAttention", {}, is_post=False).status_code == 405


# ---- sync_engine.sync_approved_entries excludes dismissed entries ----

def _toggl_lookups():
    return {
        "users": {9: "Jane"}, "tags": {}, "tasks": {7: "Role"},
        "projects": {3: {"clientId": "CL", "clientName": "Client", "name": "Proj3"}},
    }


def _mappings():
    return {
        "users": {"9": {"qboEmployeeId": "E9"}},
        "clients": {"CL": {"qboCustomerId": "C1"}},
        "projects": {"3": {"qboProjectId": ""}},
        "tasks": {"7": {"qboServiceItemId": "S7"}},
    }


def _entry(entry_id):
    return {
        "id": entry_id, "user_id": 9, "project_id": 3, "task_id": 7,
        "tags": ["Approved"], "description": "work",
        "start": "2026-11-01T10:00:00Z", "seconds": 3600, "billable": False,
    }


def _patch_sync_run(monkeypatch, entries):
    monkeypatch.setattr(sync_engine, "get_approved_tag_name", lambda: "Approved")
    monkeypatch.setattr(sync_engine, "get_synced_tag_name", lambda: "Synced")
    monkeypatch.setattr(sync_engine, "get_import_date_range",
                         lambda: {"startDate": "2026-11-01", "endDate": "2026-11-30"})
    monkeypatch.setattr(TogglClient, "fetch_tags", lambda self, force_refresh=False: [])
    monkeypatch.setattr(TogglClient, "fetch_time_entries_all_users", lambda self, s, e: entries)
    monkeypatch.setattr(TogglClient, "build_toggl_lookups", lambda self: _toggl_lookups())
    monkeypatch.setattr(TogglClient, "add_tag_to_multiple_entries",
                         lambda self, ids, tag: {"failed": 0, "errors": []})
    monkeypatch.setattr(back_office_client, "build_mapping_lookups", lambda abort_on_failure=True: _mappings())
    monkeypatch.setattr(back_office_client, "get_bill_rates", lambda payload: ({}, {}))
    monkeypatch.setattr(qbo_client, "create_time_activity", lambda td: {"Id": "QBO-1"})


def test_dismissed_entry_is_skipped_by_the_real_sync(temp_db, monkeypatch):
    _patch_sync_run(monkeypatch, [_entry(1), _entry(2)])
    sync_engine.dismiss_entries([{"entry_id": "1", "reason": "unknown"}], "philip@pltheatrical.com")

    result = sync_engine.sync_approved_entries()

    assert result["synced"] == 1
    assert result["syncedEntryIds"] == [2]
    conn = db.get_db()
    logged_ids = {r["toggl_entry_id"] for r in conn.execute("SELECT toggl_entry_id FROM sync_log")}
    conn.close()
    assert logged_ids == {"2"}  # entry 1 never attempted, never logged -- not even a Held/Failed row


def test_force_override_still_syncs_a_dismissed_entry(temp_db, monkeypatch):
    _patch_sync_run(monkeypatch, [_entry(1)])
    sync_engine.dismiss_entries([{"entry_id": "1", "reason": "unknown"}], "philip@pltheatrical.com")

    result = sync_engine.sync_approved_entries(force_entry_ids="1")

    assert result["synced"] == 1
    assert result["syncedEntryIds"] == [1]


def test_undismissed_entry_is_resynced(temp_db, monkeypatch):
    _patch_sync_run(monkeypatch, [_entry(1)])
    sync_engine.dismiss_entries([{"entry_id": "1", "reason": "unknown"}], "philip@pltheatrical.com")
    sync_engine.undismiss_entries(["1"])

    result = sync_engine.sync_approved_entries()
    assert result["synced"] == 1
    assert result["syncedEntryIds"] == [1]


# ---- sync_engine dismissal helpers, directly ----

def test_get_dismissed_entry_ids_reflects_dismiss_and_undismiss(temp_db):
    assert sync_engine.get_dismissed_entry_ids() == set()
    sync_engine.dismiss_entries([{"entry_id": "X", "reason": "no_task"}], "philip@pltheatrical.com")
    assert sync_engine.get_dismissed_entry_ids() == {"X"}
    sync_engine.undismiss_entries(["X"])
    assert sync_engine.get_dismissed_entry_ids() == set()


def test_dismiss_entries_empty_list_is_a_noop(temp_db):
    assert sync_engine.dismiss_entries([], "philip@pltheatrical.com") == []
    assert sync_engine.list_dismissed_entries() == []


def test_undismiss_entries_empty_list_is_a_noop(temp_db):
    assert sync_engine.undismiss_entries([]) == []
