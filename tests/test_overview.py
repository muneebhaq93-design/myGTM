"""The read-only "All profiles" page (views/overview.py): numbers per profile plus a total, the
shared 24-hour counter, and every follow-up due today across all profiles. Made-up data only."""
from datetime import date, timedelta
from pathlib import Path

from streamlit.testing.v1 import AppTest

from gtm import db, engine, profiles, queries

ROOT = Path(__file__).parent.parent
TODAY = date.today().isoformat()
YESTERDAY = (date.today() - timedelta(days=1)).isoformat()
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


def setup(tmp_path, monkeypatch):
    base = profiles.load("example.yaml")
    base.pop("file")
    for pid, short in (("agencies", "Agencies"), ("saas", "SaaS")):
        profiles.save({**base, "id": pid, "name": f"{short} profile", "short_name": short})
    profiles.set_active("agencies-profile.yaml")
    conn = db.connect(tmp_path / "t.db")
    a = db.upsert_company(conn, "Bramblewick", profile_id="agencies", company_type="agency")
    s = db.upsert_company(conn, "Quillmark", profile_id="saas", company_type="saas")
    add = lambda cid, name, **f: db.add_person(conn, cid, name, role="Founder", person_type="x", **f)[0]
    add(a, "Rosa Lindqvist")                                        # to connect
    sent = add(a, "Omar Haddad")
    db.set_request_sent(conn, sent, True)                           # request sent (and in the 24-hour counter)
    add(a, "Lucy Tran", status="Connected", next_follow_up=TODAY)   # connected, follow-up due today
    add(a, "Queued Person", date_added=None)                        # waiting in the queue: not on the list yet
    add(s, "Theo Lang", status="In conversation", next_follow_up=YESTERDAY)   # overdue follow-up
    add(s, "Mira Lang", next_follow_up=TOMORROW)                    # not due yet
    skipped = add(s, "Hugo Strand", next_follow_up=TODAY)
    db.mark_not_fit(conn, skipped, "Other")                         # Not a fit: never counted or listed
    real = db.connect
    monkeypatch.setattr(db, "connect", lambda p=tmp_path / "t.db": real(p))
    return conn


def test_numbers_per_profile_and_total(tmp_path, monkeypatch):
    conn = setup(tmp_path, monkeypatch)
    n = queries.profile_numbers(conn, ["agencies", "saas"])
    assert n["People"] == {"agencies": 3, "saas": 2, "total": 5}
    assert n["To connect"] == {"agencies": 1, "saas": 1, "total": 2}
    assert n["Request sent"] == {"agencies": 1, "saas": 0, "total": 1}
    assert n["Connected"] == {"agencies": 1, "saas": 0, "total": 1}
    assert n["In conversation"] == {"agencies": 0, "saas": 1, "total": 1}


def test_follow_ups_due_today_from_every_profile(tmp_path, monkeypatch):
    conn = setup(tmp_path, monkeypatch)
    due = queries.follow_ups_due_everywhere(conn, TODAY)
    assert [(p["name"], p["profile_id"]) for p in due] == [("Theo Lang", "saas"), ("Lucy Tran", "agencies")]


def test_the_page_is_read_only_and_shows_everything(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch)
    monkeypatch.setattr(engine, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not search")))
    at = AppTest.from_file(str(ROOT / "views" / "overview.py"), default_timeout=30).run()
    assert not at.exception
    numbers = at.dataframe[0].value
    assert list(numbers.columns) == ["", "Agencies", "SaaS", "Total"]
    assert numbers.set_index("").loc["People"].tolist() == [3, 2, 5]
    banner = next(m.value for m in at.markdown if 'class="gtm-counter' in m.value)
    assert "1 / 20 (Agencies 1 · SaaS 0)" in banner                  # the shared counter
    due = at.dataframe[1].value
    assert due["Name"].tolist() == ["Theo Lang", "Lucy Tran"] and due["Profile"].tolist() == ["SaaS", "Agencies"]
    assert "(overdue)" in due["Due"].iloc[0]
    # Read only: no Find new people button, no switches, nothing to type into.
    assert not [b for b in at.button if "Find new people" in b.label]
    assert not at.toggle and not at.text_input and not at.selectbox


def test_it_is_first_in_the_menu(tmp_path, monkeypatch):
    from gtm import env
    setup(tmp_path, monkeypatch)
    env.ENV_FILE.write_text("TAVILY_API_KEY=\n", encoding="utf-8")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not at.exception
    # The menu is drawn from this list, top to bottom.
    assert "pages = [overview, today, people, companies, sources, define_icp, setup]" in (ROOT / "app.py").read_text(encoding="utf-8")
