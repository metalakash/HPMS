"""Government sources against the migrated test database: snapshots, suggested links, and official values
carried into a profile through maker-checker (skipped without a database). The DoED page is invented.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from backend.app.database import get_db
from backend.app.main import app
from backend.app.models.auth import ProjectOwner, User
from backend.app.models.gov_source import ExternalIdentity, SourceRecord, SourceSnapshot
from backend.app.models.project import Project
from backend.app.services import field_store, gov_sources
from backend.scripts import seed_field_registry as seed
from tests.gov_source_pages import ROWS, page, plants_page

KEY = "doed_hydro_licence"
REASON = "Official licence details from DoED for the credit file (test)"


@pytest.fixture
async def registry(db_session):
    return await seed.install(db_session)


async def add_project(db, code, name, capacity, **kw):
    kw = {"project_stage": "construction", "pipeline_status": "under_construction", **kw}
    project = Project(project_code=code, name_en=name, name_np=name, installed_capacity_mw=D(capacity),
                      is_bank_financed=True, **kw)
    db.add(project)
    await db.flush()
    return project


@pytest.fixture
async def ghatte(db_session, registry):
    return await add_project(db_session, "GS-001", "Ghatte Khola Hydropower Project", "24.5")


async def snapshot(db, html=None, now=None):
    return await gov_sources.take_snapshot(db, KEY, actor="tester", content=html or page(), now=now)


async def test_a_page_that_agrees_with_its_totals_is_kept_and_links_are_suggested(db_session, ghatte):
    await add_project(db_session, "GS-002", "Nowhere Khola", "5")
    shot = await snapshot(db_session)
    assert shot.status == "ok" and shot.row_count == 3 and shot.source_as_of == date(2026, 10, 15)
    assert shot.parsed_capacity_mw == D("64.500") and shot.changes == {"first_copy": True}
    stored = (await db_session.execute(select(SourceRecord).where(SourceRecord.snapshot_id == shot.id))).scalars()
    assert sorted(r.external_id for r in stored) == ["AA-101", "AA-102", "AA-103"]

    links = (await db_session.execute(select(ExternalIdentity))).scalars().all()
    assert [(l.project_id, l.external_id, l.status, l.match_method) for l in links] == [
        (ghatte.id, "AA-101", "suggested", "name_capacity")]
    assert float(links[0].score) >= 0.9
    assert await gov_sources.suggest_links(db_session, KEY) == 0  # already suggested: not again


async def test_the_same_page_again_is_unchanged_and_a_changed_row_is_named(db_session, registry):
    first = await snapshot(db_session, now=datetime.now(timezone.utc) - timedelta(minutes=5))
    again = await snapshot(db_session, now=datetime.now(timezone.utc) - timedelta(minutes=3))
    assert again.status == "unchanged" and again.raw_content is None and again.changes == {"same_as": str(first.id)}
    # The page around the table differs (a menu, a token) but the register does not: still unchanged
    reworded = await snapshot(db_session, page().replace("<h2>", "<h2 class='new'>"),
                              now=datetime.now(timezone.utc) - timedelta(minutes=2))
    assert reworded.status == "unchanged" and reworded.changes == {"same_as": str(first.id)}
    redated = await snapshot(db_session, page(updated="November 2, 2026"),
                             now=datetime.now(timezone.utc) - timedelta(minutes=1))
    assert redated.status == "ok" and redated.changes == {"added": [], "removed": [], "changed": []}

    rows = [ROWS[0][:1] + ("25.000",) + ROWS[0][2:], ROWS[1]]
    changed = await snapshot(db_session, page(rows=rows))
    assert changed.status == "ok" and changed.changes == {"added": [], "removed": ["AA-103"], "changed": ["AA-101"]}
    assert (await gov_sources.latest_snapshot(db_session, KEY)).id == changed.id


async def test_a_page_that_does_not_add_up_is_kept_as_failed_with_no_records(db_session, registry):
    shot = await snapshot(db_session, page(total_count=40))
    assert shot.status == "failed" and "the page says 40" in shot.error and shot.raw_content
    assert (await db_session.execute(select(SourceRecord))).first() is None
    assert await gov_sources.latest_snapshot(db_session, KEY) is None


async def test_a_failed_fetch_is_recorded_and_fetching_again_at_once_is_refused(db_session, registry, monkeypatch):
    async def unavailable(url):
        return 503, "Service Unavailable"

    monkeypatch.setattr(gov_sources, "fetch_page", unavailable)
    shot = await gov_sources.take_snapshot(db_session, KEY, actor="tester")
    assert (shot.status, shot.http_status, shot.error) == (
        "failed", 503, "Department of Electricity Development answered HTTP 503")
    with pytest.raises(gov_sources.TooSoon):
        await gov_sources.take_snapshot(db_session, KEY, actor="tester")


# ---------------------------------------------------------------- API and maker-checker

@pytest.fixture
async def api(db_session, registry):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        yield client
    app.dependency_overrides.pop(get_db, None)


async def login(api, username):
    r = await api.post("/api/v1/auth/login", json={"username": username, "password": f"{username}123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def people(api):
    return {name: await login(api, name) for name in ("maker", "approver", "admin")}


async def own(db, project, username="maker"):
    user = (await db.execute(select(User).where(User.username == username))).scalar_one()
    db.add(ProjectOwner(user_id=user.id, project_id=project.id, ownership_type="direct"))
    await db.flush()


async def propose(api, headers, project, changes):
    return await api.post("/api/v1/mutations/submit-with-justification", headers=headers, json={
        "entity_type": "OFFICIAL_VALUES", "entity_id": str(project.id), "action": "UPDATE", "changes": changes,
        "justification": REASON})


async def approve(api, headers, request_id):
    r = await api.post("/api/v1/mutations/approve", headers=headers, json={"approval_request_id": request_id})
    assert r.status_code == 200, r.text


async def test_only_administrators_fetch_a_source(api, people, monkeypatch):
    async def served(url):
        return 200, page()

    monkeypatch.setattr(gov_sources, "fetch_page", served)
    assert (await api.post(f"/api/v1/sources/{KEY}/sync", headers=people["maker"])).status_code == 403
    r = await api.post(f"/api/v1/sources/{KEY}/sync", headers=people["admin"])
    assert r.status_code == 200, r.text
    assert r.json()["data"]["status"] == "ok" and r.json()["data"]["row_count"] == 3
    assert (await api.post(f"/api/v1/sources/{KEY}/sync", headers=people["admin"])).status_code == 429

    listed = (await api.get("/api/v1/sources", headers=people["maker"])).json()["data"]
    assert listed[0]["key"] == KEY and listed[0]["current"]["source_as_of"] == "2026-10-15"
    found = (await api.get(f"/api/v1/sources/{KEY}/records?q=rato", headers=people["maker"])).json()
    assert [r["licence_no"] for r in found["data"]] == ["AA-102"]


async def test_official_values_reach_the_profile_only_through_a_confirmed_link_and_two_approvals(
        api, db_session, people, ghatte):
    other = await add_project(db_session, "GS-009", "Ghatte Khola Hydropower Project", "24.5")  # not the maker's
    await own(db_session, ghatte)
    shot = await snapshot(db_session)

    suggested = (await api.get(f"/api/v1/sources/{KEY}/links?status=suggested", headers=people["maker"])).json()["data"]
    assert [(l["project"]["code"], l["record"]["name"]) for l in suggested] == [("GS-001", "Ghatte Khola HEP")]
    link = suggested[0]
    assert (await api.get(f"/api/v1/sources/links/{link['id']}/comparison",
                          headers=people["maker"])).status_code == 409  # not confirmed yet

    hidden = (await db_session.execute(select(ExternalIdentity).where(ExternalIdentity.project_id == other.id))
              ).scalar_one()
    assert (await api.post(f"/api/v1/sources/links/{hidden.id}/decision", headers=people["maker"],
                           json={"confirm": True})).status_code == 404
    r = await api.post(f"/api/v1/sources/links/{link['id']}/decision", headers=people["maker"], json={"confirm": True})
    assert r.status_code == 200 and r.json()["data"]["status"] == "confirmed" and r.json()["data"]["decided_by"] == "maker"

    compared = (await api.get(f"/api/v1/sources/links/{link['id']}/comparison", headers=people["maker"])).json()["data"]
    fields = {f["field_key"]: f for f in compared["fields"]}
    assert (fields["district"]["official"], fields["district"]["state"]) == ("KASKI", "missing")
    assert fields["district"]["official_label"] == "Kaski"
    assert (fields["province"]["official"], fields["province"]["official_label"]) == ("Province 4", "Gandaki")
    assert fields["latitude_n"]["official"] == "28.2583" and fields["generation_license_number"]["official"] == "AA-101"
    assert fields["generation_license_issue_date"]["official"] == "2014-06-29"
    assert fields["generation_license_expiry_date"]["state"] == "unavailable"
    assert "2106-03-14 BS" in fields["generation_license_expiry_date"]["note"]

    base = {"source": KEY, "snapshot_id": str(shot.id), "external_id": "AA-101",
            "source_reference": "DoED construction licences, updated October 15, 2026"}
    tampered = await propose(api, people["maker"], ghatte, {**base, "district": "DOLAKHA", "province": "Province 3"})
    assert tampered.status_code == 400 and "is not what the record says" in tampered.text
    wrong_record = await propose(api, people["maker"], ghatte, {**base, "external_id": "AA-102", "district": "DOLAKHA"})
    assert wrong_record.status_code == 400 and "not confirmed as this project" in wrong_record.text

    values = {"province": "Province 4", "district": "KASKI", "latitude_n": "28.2583", "longitude_e": "83.9750",
              "generation_license_number": "AA-101", "generation_license_issue_date": "2014-06-29",
              "issuing_authority": "DoED", "river_water_source": "Ghatte Khola"}
    r = await propose(api, people["maker"], ghatte, {**base, **values})
    assert r.status_code in (200, 201), r.text
    rid = r.json()["data"]["approval_request_id"]
    queue = (await api.get("/api/v1/mutations/approval-queue", headers=people["approver"])).json()["data"]["approvals"]
    assert next(a for a in queue if a["id"] == rid)["entity_label"] == "Official values for Ghatte Khola Hydropower Project (GS-001)"
    assert (await field_store.read_profile(db_session, ghatte.id))["values"]["district"] is None  # not yet

    await approve(api, people["approver"], rid)
    await approve(api, people["admin"], rid)
    profile = await field_store.read_profile(db_session, ghatte.id)
    assert profile["values"]["district"] == "KASKI" and profile["values"]["generation_license_number"] == "AA-101"
    assert profile["values"]["latitude_n"] == D("28.2583")
    p = profile["provenance"]["district"]
    assert (p["provider"], p["channel"], p["status"], p["verified_by"], p["as_of_ad"]) == (
        "doed", "gov_source", "verified", "admin", date(2026, 10, 15))

    after = (await api.get(f"/api/v1/sources/links/{link['id']}/comparison", headers=people["maker"])).json()["data"]
    assert {f["field_key"] for f in after["fields"] if f["state"] == "same"} == set(values)


async def test_a_record_can_be_linked_by_hand_and_a_rejected_suggestion_stays_rejected(api, db_session, people, ghatte):
    await own(db_session, ghatte)
    await snapshot(db_session)
    [link] = (await api.get(f"/api/v1/sources/{KEY}/links?status=suggested", headers=people["maker"])).json()["data"]
    r = await api.post(f"/api/v1/sources/links/{link['id']}/decision", headers=people["maker"],
                       json={"confirm": False, "note": "Different scheme on the same river"})
    assert r.status_code == 200 and r.json()["data"]["status"] == "rejected"
    assert await gov_sources.suggest_links(db_session, KEY) == 0

    r = await api.post(f"/api/v1/sources/{KEY}/links", headers=people["maker"],
                       json={"project_id": str(ghatte.id), "external_id": "AA-102"})
    assert r.status_code == 200, r.text
    assert (r.json()["data"]["status"], r.json()["data"]["match_method"]) == ("confirmed", "manual")
    again = await api.post(f"/api/v1/sources/{KEY}/links", headers=people["maker"],
                           json={"project_id": str(ghatte.id), "external_id": "AA-103"})
    assert again.status_code == 409


async def test_a_plant_in_operation_offers_its_operation_date_and_says_why_it_has_no_district(api, db_session, people):
    plant = await add_project(db_session, "GS-020", "Seto Khola Hydropower", "8", pipeline_status="under_operation",
                              project_stage="operation")
    await own(db_session, plant)
    shot = await gov_sources.take_snapshot(db_session, "doed_hydro_plants", actor="tester", content=plants_page())
    assert shot.status == "ok" and shot.row_count == 3
    ids = sorted(r.external_id for r in (await db_session.execute(
        select(SourceRecord).where(SourceRecord.snapshot_id == shot.id))).scalars())
    assert ids == ["1_gtd/Kalo Khola HEP", "1_gtd/Seto Khola HEP", "AA-101"]

    [link] = (await api.get("/api/v1/sources/doed_hydro_plants/links?status=suggested",
                            headers=people["maker"])).json()["data"]
    assert link["external_id"] == "1_gtd/Seto Khola HEP"
    await api.post(f"/api/v1/sources/links/{link['id']}/decision", headers=people["maker"], json={"confirm": True})
    fields = {f["field_key"]: f for f in (await api.get(
        f"/api/v1/sources/links/{link['id']}/comparison", headers=people["maker"])).json()["data"]["fields"]}
    assert fields["district"]["note"] == "Spans Dolakha and Ramechhap; choose the district by hand"
    assert fields["acod"]["state"] == "unavailable" and fields["acod"]["note"] == "No commercial operation date listed"
    assert fields["generation_license_number"]["official"] == "1_gtd"

    sources = {s["key"]: s for s in (await api.get("/api/v1/sources", headers=people["maker"])).json()["data"]}
    assert "acod" in sources["doed_hydro_plants"]["fields"] and "acod" not in sources[KEY]["fields"]
    assert sources["doed_hydro_plants"]["links"]["confirmed"] == 1


async def test_official_operation_date_reaches_the_profile(api, db_session, people):
    plant = await add_project(db_session, "GS-021", "Kalo Khola Hydropower", "12", pipeline_status="under_operation",
                              project_stage="operation")
    await own(db_session, plant)
    shot = await gov_sources.take_snapshot(db_session, "doed_hydro_plants", actor="tester", content=plants_page())
    [link] = (await api.get("/api/v1/sources/doed_hydro_plants/links?status=suggested",
                            headers=people["maker"])).json()["data"]
    await api.post(f"/api/v1/sources/links/{link['id']}/decision", headers=people["maker"], json={"confirm": True})
    r = await propose(api, people["maker"], plant, {
        "source": "doed_hydro_plants", "snapshot_id": str(shot.id), "external_id": "1_gtd/Kalo Khola HEP",
        "source_reference": "DoED power plants in operation, October 15, 2026", "acod": "2000-07-11",
        "district": "MAKAWANPUR", "province": "Province 3"})
    assert r.status_code in (200, 201), r.text
    rid = r.json()["data"]["approval_request_id"]
    await approve(api, people["approver"], rid)
    await approve(api, people["admin"], rid)
    profile = await field_store.read_profile(db_session, plant.id)
    assert profile["values"]["acod"] == date(2000, 7, 11) and profile["values"]["district"] == "MAKAWANPUR"
    assert profile["provenance"]["acod"]["provider"] == "doed"

