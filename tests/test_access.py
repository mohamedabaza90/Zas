"""Section 2: login, who sees what, and the approval chains — tested through the real screens."""

import re
import sqlite3

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from onebrain import approvals, auth, services
from onebrain.db import init_db, make_engine
from onebrain.main import create_app
from onebrain.models import ApprovalRule, AuditLog, Permission, Person, Project, Role

PW = "secret-pass-1"
VILLA, FLAT, DUPLEX = 1, 2, 3  # demo projects; site1 is on the villa team, sales1 on the duplex team
CLAIM, QUOTE = 1, 2  # demo requests

# What each job title can open. Everything not listed must answer 403.
PAGES = ["/", "/account", "/approvals", "/projects", "/clients", "/people", "/people/1", "/audit", "/permissions",
         "/projects/1", "/projects/2", "/projects/3", "/approvals/1", "/approvals/2"]
OPEN = {"/", "/account", "/approvals"}
ALLOWED = {
    Role.ceo: set(PAGES),
    Role.project_manager: OPEN | {"/projects", "/clients", "/people", "/audit", "/projects/1", "/projects/2",
                                  "/projects/3", "/approvals/1"},
    Role.tech_office: OPEN | {"/projects", "/clients", "/projects/1", "/projects/2", "/projects/3", "/approvals/1",
                              "/approvals/2"},
    Role.site_engineer: OPEN | {"/projects", "/projects/1"},
    Role.finance: OPEN | {"/projects", "/clients", "/people", "/audit", "/projects/1", "/projects/2", "/projects/3",
                          "/approvals/1", "/approvals/2"},
    Role.sales: OPEN | {"/projects", "/clients", "/projects/3"},
    Role.procurement: OPEN | {"/projects", "/projects/1", "/projects/2", "/projects/3"},
    Role.marketing: OPEN | {"/clients"},
    Role.hr: OPEN | {"/people"},
}


@pytest.fixture(autouse=True)
def fast_hash(monkeypatch):
    monkeypatch.setattr(auth, "_ITER", 1000)


@pytest.fixture
def url(tmp_path):
    return f"sqlite:///{tmp_path / 't.db'}"


@pytest.fixture
def app(url):
    app = create_app(url)
    with Session(make_engine(url)) as s:
        co = services.get_or_create_company(s)
        auth.create_owner(s, co, "المدير", "ceo", PW)
        have = {p.role for p in s.exec(select(Person)).all()}
        for role in Role:
            if role not in have:
                services.create_person(s, co, name=role.value, role=role)
        for p in s.exec(select(Person)).all():
            if p.role != Role.ceo:
                auth.set_login(s, co, p, p.role.value, PW, actor="test")
    return app


@pytest.fixture
def db(app, url):
    with Session(make_engine(url)) as s:
        yield s


def login(app, role: Role) -> TestClient:
    c = TestClient(app, follow_redirects=False)
    r = c.post("/login", data={"username": role.value, "password": PW})
    assert r.headers.get("location") == "/", r.text
    return c


def person(db, role: Role) -> Person:
    return db.exec(select(Person).where(Person.role == role)).first()


def app_routes(app):
    for route in app.routes:
        for method in getattr(route, "methods", None) or []:
            if method != "HEAD":
                yield method, re.sub(r"{\w+}", "1", route.path)


# ---------- login ----------
def test_every_route_needs_login(app):
    public = {"/login", "/setup", "/logout"}
    checked = 0
    for method, path in app_routes(app):
        if path in public:
            continue
        r = TestClient(app, follow_redirects=False).request(method, path, data={} if method == "POST" else None)
        # A form without its fields may be refused as incomplete (400) before login is looked at; it never runs.
        assert (r.status_code, r.headers.get("location")) == (303, "/login") or \
            (method == "POST" and r.status_code == 400 and "تسجيل الدخول" not in r.text), (method, path, r.status_code)
        checked += 1
    assert checked >= 20
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert TestClient(app).get(path).status_code == 404


def test_post_with_full_form_needs_login(app, db):
    c = TestClient(app, follow_redirects=False)
    for path, data in [("/projects/1/stage", {"stage": "handover"}), ("/projects/1/team", {"person_id": 1}),
                       ("/people/1", {"what": "login", "username": "x", "password": PW}),
                       ("/approvals/1", {"step": 2, "decision": "accept"}),
                       ("/permissions/approval/1", {"role": "sales"})]:
        assert c.post(path, data=data).headers.get("location") == "/login", path
    assert db.get(Project, VILLA).stage.value == "execution"


def test_first_run_setup_only_once(url):
    c = TestClient(create_app(url), follow_redirects=False)
    assert c.get("/").headers["location"] == "/setup"
    data = {"name": "المدير", "username": "boss", "password": PW, "password2": PW}
    assert c.post("/setup", data={**data, "password2": "other"}).status_code == 400
    assert c.post("/setup", data=data).headers["location"] == "/"
    assert c.get("/setup").headers["location"] == "/login"
    assert c.post("/setup", data={**data, "username": "thief"}).status_code == 400


def test_wrong_password_and_lockout(app):
    c = TestClient(app, follow_redirects=False)
    for _ in range(auth.MAX_FAILED_LOGINS):
        assert c.post("/login", data={"username": "finance", "password": "wrong"}).status_code == 400
    r = c.post("/login", data={"username": "finance", "password": PW})
    assert r.status_code == 400 and "محاولات غلط كتير" in r.text
    # A new password from the CEO opens the account again; other accounts were never affected.
    ceo = login(app, Role.ceo)
    pid = re.search(r'/people/(\d+)">محاسب', ceo.get("/people").text).group(1)
    assert ceo.post(f"/people/{pid}", data={"what": "login", "username": "finance", "password": PW}).status_code == 200
    login(app, Role.finance)


def test_stopped_person_and_old_password_are_logged_out(app, db):
    ceo, hr, sales = login(app, Role.ceo), login(app, Role.hr), login(app, Role.sales)
    ceo.post(f"/people/{person(db, Role.hr).id}", data={"what": "deactivate"})
    assert hr.get("/").headers["location"] == "/login"
    ceo.post(f"/people/{person(db, Role.sales).id}", data={"what": "login", "username": "sales", "password": "new-pass-22"})
    assert sales.get("/").headers["location"] == "/login"


def test_changing_my_password_keeps_me_in(app):
    c = login(app, Role.hr)
    assert c.post("/account", data={"old": "bad", "new": "new-pass-22", "new2": "new-pass-22"}).status_code == 400
    assert c.post("/account", data={"old": PW, "new": "new-pass-22", "new2": "new-pass-22"}).status_code == 200
    assert c.get("/account").status_code == 200


# ---------- who sees what ----------
@pytest.mark.parametrize("role", list(Role))
def test_pages_by_role(app, role):
    c = login(app, role)
    got = {p for p in PAGES if c.get(p).status_code == 200}
    assert got == ALLOWED[role]
    assert all(c.get(p).status_code == 403 for p in set(PAGES) - got)


@pytest.mark.parametrize("role", list(Role))
def test_changes_by_role(app, role):
    """Every form that changes data, tried by every job title."""
    c = login(app, role)
    can_edit_projects = role in {Role.ceo, Role.project_manager, Role.sales}
    project = DUPLEX  # the one project sales may see
    tries = {
        "/clients": ({"name": "عميل"}, role in {Role.ceo, Role.sales}),
        "/projects": ({"name": "م", "client_id": 1, "unit_type": "villa", "fee_percent": 10}, can_edit_projects),
        f"/projects/{project}/stage": ({"stage": "design"}, can_edit_projects),
        f"/projects/{project}/team": ({"person_id": 1}, can_edit_projects),
        "/people": ({"name": "س", "role": "hr"}, role == Role.ceo),
        "/people/2": ({"what": "activate"}, role == Role.ceo),
        "/permissions/approval/1": ({"role": "tech_office"}, role == Role.ceo),
        "/approvals": ({"process": "contractor_claim", "project_id": 1, "title": "م", "party": "ق", "amount": 5},
                       role == Role.tech_office),
    }
    for path, (data, allowed) in tries.items():
        status = c.post(path, data=data).status_code
        assert (status in (200, 303)) == allowed and (allowed or status == 403), (path, status)


def test_team_member_sees_only_own_projects(app):
    page = login(app, Role.site_engineer).get("/projects").text
    assert "التجمع الخامس" in page and "الشيخ زايد" not in page and "6 أكتوبر" not in page


def test_money_and_phones_hidden(app):
    site = login(app, Role.site_engineer).get(f"/projects/{VILLA}").text
    assert "15%" not in site and "01000000001" not in site and "REQ-0001" not in site
    fin = login(app, Role.finance).get(f"/projects/{VILLA}").text
    assert "15%" in fin and "01000000001" in fin and "REQ-0001" in fin
    # The project manager approves claims but is not in the pricing chain.
    pm = login(app, Role.project_manager)
    assert "1,000,000" not in pm.get("/approvals").text + pm.get(f"/projects/{DUPLEX}").text + pm.get("/audit").text


def test_permission_matrix_change_applies_at_once(app):
    ceo, hr = login(app, Role.ceo), login(app, Role.hr)
    assert hr.get("/people").status_code == 200
    assert ceo.post("/permissions", data={"perm:hr:view_clients": "on"}).status_code == 200
    assert hr.get("/people").status_code == 403 and hr.get("/clients").status_code == 200
    assert ceo.get("/permissions").status_code == 200  # can never lock the CEO out of this screen


def test_user_manager_cannot_take_over_higher_account(app, db):
    co = services.get_or_create_company(db)
    matrix = {r: set(v) for r, v in auth.DEFAULT_ROLE_PERMISSIONS.items()}
    matrix[Role.hr] |= {Permission.manage_users}
    auth.set_role_permissions(db, co, matrix, person(db, Role.ceo))
    hr = login(app, Role.hr)
    ceo_id, proc_id = person(db, Role.ceo).id, person(db, Role.procurement).id
    assert hr.post(f"/people/{ceo_id}", data={"what": "login", "username": "ceo", "password": "hacked-123"}).status_code == 400
    services.create_person(db, co, name="تاني", role=Role.hr)
    new_id = db.exec(select(Person).where(Person.name == "تاني")).one().id
    assert hr.post(f"/people/{new_id}", data={"what": "role", "role": "ceo"}).status_code == 400
    assert hr.post(f"/people/{new_id}", data={"what": "login", "username": "hr2", "password": PW}).status_code == 200
    assert hr.post(f"/people/{proc_id}", data={"what": "role", "role": "hr"}).status_code == 400
    login(app, Role.ceo)


# ---------- approval chains ----------
def act(c, req, step, decision="accept", note=""):
    return c.post(f"/approvals/{req}", data={"step": step, "decision": decision, "note": note}).status_code


def test_contractor_claim_chain(app, db):
    c = {r: login(app, r) for r in Role}
    r = c[Role.tech_office].post("/approvals", data={
        "process": "contractor_claim", "project_id": VILLA, "title": "مستخلص 2", "party": "مقاول", "amount": "12,500.50"})
    assert r.status_code == 303
    req = int(r.headers["location"].split("/")[-1])
    # Nobody but operations can approve, not even finance or the CEO, and finance cannot pay early.
    for role in set(Role) - {Role.project_manager}:
        assert act(c[role], req, 2) == 403, role
    assert act(c[Role.finance], req, 3) == 403
    assert "REQ-0003" in c[Role.project_manager].get("/").text  # shown under «مطلوب منك»
    assert act(c[Role.project_manager], req, 2) == 303
    for role in set(Role) - {Role.finance}:
        assert act(c[role], req, 3) == 403, role
    assert act(c[Role.finance], req, 2) == 400  # an old page still showing the previous step
    assert act(c[Role.finance], req, 3) == 303
    assert "اتصرف" in c[Role.finance].get(f"/approvals/{req}").text
    assert act(c[Role.finance], req, 3) == 400  # cannot be paid twice
    actions = db.exec(select(AuditLog.action).where(AuditLog.entity == "request", AuditLog.entity_id == req)
                      .order_by(AuditLog.id)).all()
    assert actions == ["submit", "approve", "pay"]


def test_final_price_approved_by_ceo_only(app, db):
    c = {r: login(app, r) for r in Role}
    for role in set(Role) - {Role.ceo}:
        assert act(c[role], QUOTE, 2) == 403, role
    assert not approvals.has_approved_price(db, db.get(Project, DUPLEX))
    assert act(c[Role.ceo], QUOTE, 2) == 303
    db.expire_all()
    assert approvals.has_approved_price(db, db.get(Project, DUPLEX))


def test_reject_needs_reason_and_stops_the_chain(app):
    pm, fin = login(app, Role.project_manager), login(app, Role.finance)
    assert act(pm, CLAIM, 2, "reject") == 400
    assert act(pm, CLAIM, 2, "reject", "الكميات غلط") == 303
    page = fin.get(f"/approvals/{CLAIM}").text
    assert "مرفوض" in page and "الكميات غلط" in page
    assert act(fin, CLAIM, 3) == 403 and act(pm, CLAIM, 2) == 400


def test_step_pinned_to_one_person(app, db):
    rule = db.exec(select(ApprovalRule).where(ApprovalRule.process == "contractor_claim", ApprovalRule.step == 2)).one()
    ceo = login(app, Role.ceo)
    assert ceo.post(f"/permissions/approval/{rule.id}",
                    data={"role": "project_manager", "person_id": person(db, Role.ceo).id}).status_code == 303
    assert act(login(app, Role.project_manager), CLAIM, 2) == 403
    assert act(ceo, CLAIM, 2) == 303


def test_same_person_cannot_do_two_steps(app, db):
    tech = person(db, Role.tech_office)
    rule = db.exec(select(ApprovalRule).where(ApprovalRule.process == "contractor_claim", ApprovalRule.step == 2)).one()
    rule.person_id = tech.id
    db.add(rule)
    db.commit()
    assert act(login(app, Role.tech_office), CLAIM, 2) == 400


@pytest.mark.parametrize("bad", [{"amount": "0"}, {"amount": "nan"}, {"amount": "inf"}, {"party": ""}, {"title": " "},
                                 {"project_id": ""}, {"amount": "0.001"}])
def test_bad_claim_refused(app, bad):
    data = {"process": "contractor_claim", "project_id": VILLA, "title": "م", "party": "ق", "amount": "10"} | bad
    assert login(app, Role.tech_office).post("/approvals", data=data).status_code == 400


def test_other_company_is_invisible(app, db):
    other = services.get_or_create_company(db, code="OTH", name="Other")
    auth.ensure_company_defaults(db, other)
    boss = services.create_person(db, other, name="مدير تاني", role=Role.ceo)
    assert approvals.visible_requests(db, boss) == [] and not auth.can_see_project(db, boss, db.get(Project, VILLA))
    assert login(app, Role.ceo).get(f"/people/{boss.id}").status_code == 404


# ---------- upgrading a database made by section 1 ----------
def test_old_database_keeps_working(tmp_path):
    path = tmp_path / "old.db"
    url = f"sqlite:///{path}"
    engine = make_engine(url)
    init_db(engine)
    with Session(engine) as s:
        services.create_person(s, services.get_or_create_company(s), name="قديم", role=Role.finance)
    engine.dispose()
    con = sqlite3.connect(path)
    con.execute("DROP INDEX ix_person_username")
    for col in ("username", "password_hash"):
        con.execute(f"ALTER TABLE person DROP COLUMN {col}")
    for t in ("approvalevent", "approvalrequest", "approvalrule", "rolepermission", "projectmember"):
        con.execute(f"DROP TABLE {t}")
    con.commit()
    con.close()
    c = TestClient(create_app(url, seed=False))
    assert c.post("/setup", data={"name": "م", "username": "ceo", "password": PW, "password2": PW}).status_code == 200
    assert "قديم" in c.get("/people").text
