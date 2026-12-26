"""ZAS OneBrain — web app.

Section 1: Foundation / Shared Data Layer
Section 2: Users, login, Permission Matrix, Approval Matrix, per-project visibility
"""

import math
import os
import secrets
from datetime import date
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, func, select
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from . import approvals, auth, services
from .db import DATA_DIR, init_db, make_engine
from .models import (
    ACTION_LABELS,
    CONTRACT_LABELS,
    PERMISSION_LABELS,
    PRE_CONTRACT,
    ROLE_LABELS,
    STAGE_LABELS,
    STAGE_ORDER,
    UNIT_LABELS,
    ApprovalRequest,
    ApprovalRule,
    AuditLog,
    Client,
    ContractModel,
    Permission,
    Person,
    Project,
    ProjectMember,
    RequestStatus,
    Role,
    RolePermission,
    Stage,
    UnitType,
)
from .seed import seed_demo

BASE = Path(__file__).resolve().parent
P = Permission


class LoginRequired(Exception):
    pass


class Forbidden(Exception):
    pass


def _num(v: Optional[str]) -> Optional[float]:
    v = (v or "").strip().replace(",", "")
    if not v:
        return None
    try:
        n = float(v)
        if not math.isfinite(n):
            raise ValueError
        return n
    except ValueError:
        raise services.ValidationError(f"«{v}» مش رقم صحيح")


def _int(v: Optional[str]) -> Optional[int]:
    n = _num(v)
    return int(n) if n is not None else None


def _date(v: Optional[str]) -> Optional[date]:
    v = (v or "").strip()
    return date.fromisoformat(v) if v else None


def _secret_key(persist: bool) -> str:
    if os.environ.get("ONEBRAIN_SECRET"):
        return os.environ["ONEBRAIN_SECRET"]
    if not persist:
        return secrets.token_hex(32)
    path = DATA_DIR / "secret.key"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        path.chmod(0o600)
    return path.read_text().strip()


def create_app(db_url: str | None = None, seed: bool = True) -> FastAPI:
    engine = make_engine(db_url)
    init_db(engine)
    with Session(engine) as s:
        co = services.get_or_create_company(s)
        auth.ensure_company_defaults(s, co)
        if seed:
            seed_demo(s)

    # No /docs or /openapi.json: every page except login needs a logged-in user.
    app = FastAPI(title="ZAS OneBrain", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SessionMiddleware, secret_key=_secret_key(persist=db_url is None),
                       session_cookie="onebrain", max_age=12 * 3600, same_site="lax")
    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
    templates = Jinja2Templates(directory=BASE / "templates")
    templates.env.globals.update(
        STAGE_LABELS=STAGE_LABELS, STAGE_ORDER=STAGE_ORDER, ROLE_LABELS=ROLE_LABELS,
        UNIT_LABELS=UNIT_LABELS, CONTRACT_LABELS=CONTRACT_LABELS, Role=Role, UnitType=UnitType,
        ContractModel=ContractModel, PRE_CONTRACT=PRE_CONTRACT, P=P, PERMISSION_LABELS=PERMISSION_LABELS,
        ACTION_LABELS=ACTION_LABELS, PROCESS_LABELS=auth.PROCESS_LABELS,
        LIVE_PROCESSES=approvals.LIVE_PROCESSES, RequestStatus=RequestStatus,
    )

    def get_session():
        with Session(engine) as s:
            yield s

    def company(s: Session):
        return services.get_or_create_company(s)

    def current_user(request: Request, s: Session = Depends(get_session)) -> Person:
        uid = request.session.get("uid")
        person = s.get(Person, uid) if uid else None
        if (person is None or not person.active or not person.password_hash
                or request.session.get("stamp") != auth.session_stamp(person)):
            request.session.clear()
            raise LoginRequired()
        return person

    def start_session(request: Request, person: Person) -> None:
        request.session.clear()
        request.session["uid"] = person.id
        request.session["stamp"] = auth.session_stamp(person)

    def require(s: Session, me: Person, *perms: Permission) -> None:
        mine = auth.permissions_of(s, me)
        if not any(p in mine for p in perms):
            raise Forbidden()

    def render(request: Request, name: str, s: Session | None = None, me: Person | None = None, status=200, **ctx):
        logged_in = s is not None and me is not None
        perms = auth.permissions_of(s, me) if logged_in else set()
        ctx.setdefault("error", "")
        if logged_in:
            ctx["inbox_count"] = len(approvals.waiting_for(s, me))
        return templates.TemplateResponse(request, name, {"me": me, "perms": perms, **ctx}, status_code=status)

    @app.exception_handler(LoginRequired)
    def _login_required(request: Request, exc: LoginRequired):
        with Session(engine) as s:
            target = "/login" if auth.has_any_login(s, company(s)) else "/setup"
        return RedirectResponse(target, status_code=303)

    @app.exception_handler(Forbidden)
    def _forbidden(request: Request, exc: Forbidden):
        return _message_page(request, 403, "الصفحة دي مش من صلاحياتك",
                             "لو محتاجها في شغلك، اطلب من الإدارة تضيفلك الصلاحية.")

    @app.exception_handler(StarletteHTTPException)
    def _http_error(request: Request, exc: StarletteHTTPException):
        text = "الصفحة مش موجودة" if exc.detail == "Not Found" else exc.detail
        return _message_page(request, exc.status_code, text, "ارجع للرئيسية وجرب تاني.")

    @app.exception_handler(RequestValidationError)
    def _bad_request(request: Request, exc: RequestValidationError):
        return _message_page(request, 400, "الطلب ناقص أو فيه حاجة غلط", "ارجع للصفحة اللي قبلها وجرب تاني.")

    def _message_page(request: Request, status: int, title: str, hint: str):
        with Session(engine) as s:
            try:
                me = current_user(request, s)
            except LoginRequired:
                me = None
            return render(request, "message.html", s, me, status=status, title=title, hint=hint)

    # ---------- First run / login ----------
    @app.get("/setup", response_class=HTMLResponse)
    def setup_page(request: Request, s: Session = Depends(get_session)):
        if auth.has_any_login(s, company(s)):
            return RedirectResponse("/login", status_code=303)
        return render(request, "setup.html", form={})

    @app.post("/setup")
    def setup(request: Request, name: str = Form(""), username: str = Form(""), password: str = Form(""),
              password2: str = Form(""), s: Session = Depends(get_session)):
        try:
            if password != password2:
                raise services.ValidationError("كلمتين السر مش زي بعض")
            owner = auth.create_owner(s, company(s), name, username, password)
        except services.ValidationError as e:
            s.rollback()
            return render(request, "setup.html", error=str(e), form=dict(name=name, username=username), status=400)
        start_session(request, owner)
        return RedirectResponse("/", status_code=303)

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request, s: Session = Depends(get_session)):
        if not auth.has_any_login(s, company(s)):
            return RedirectResponse("/setup", status_code=303)
        return render(request, "login.html", form={})

    @app.post("/login")
    def login(request: Request, username: str = Form(""), password: str = Form(""),
              s: Session = Depends(get_session)):
        error = "اسم الدخول أو كلمة السر غلط"
        try:
            person = auth.authenticate(s, company(s), username, password)
        except services.ValidationError as e:
            person, error = None, str(e)
        if person is None:
            return render(request, "login.html", error=error, form=dict(username=username), status=400)
        start_session(request, person)
        return RedirectResponse("/", status_code=303)

    @app.post("/logout")
    def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/login", status_code=303)

    @app.get("/account", response_class=HTMLResponse)
    def account_page(request: Request, s: Session = Depends(get_session), me: Person = Depends(current_user)):
        return render(request, "account.html", s, me, my_perms=sorted(auth.permissions_of(s, me), key=list(P).index))

    @app.post("/account")
    def account(request: Request, old: str = Form(""), new: str = Form(""), new2: str = Form(""),
                s: Session = Depends(get_session), me: Person = Depends(current_user)):
        try:
            if not auth.verify_password(old, me.password_hash):
                raise services.ValidationError("كلمة السر الحالية غلط")
            if new != new2:
                raise services.ValidationError("كلمتين السر الجديدة مش زي بعض")
            auth.set_login(s, company(s), me, me.username, new, actor=me.name)
            start_session(request, me)
        except services.ValidationError as e:
            s.rollback()
            return render(request, "account.html", s, me, error=str(e),
                          my_perms=sorted(auth.permissions_of(s, me), key=list(P).index), status=400)
        return render(request, "account.html", s, me, saved=True,
                      my_perms=sorted(auth.permissions_of(s, me), key=list(P).index))

    # ---------- Home ----------
    def _visible_projects(s: Session, me: Person):
        q = select(Project).where(Project.company_id == me.company_id)
        ids = auth.visible_project_ids(s, me)
        if ids is not None:
            q = q.where(Project.id.in_(ids or {-1}))
        return s.exec(q.order_by(Project.id.desc())).all()

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request, s: Session = Depends(get_session), me: Person = Depends(current_user)):
        co = company(s)
        projects_ = _visible_projects(s, me)
        by_stage: dict = {}
        for p in projects_:
            by_stage[p.stage] = by_stage.get(p.stage, 0) + 1
        counts = {
            "projects": len(projects_),
            "active": sum(1 for p in projects_ if p.stage not in PRE_CONTRACT),
            "clients": s.exec(select(func.count()).select_from(Client).where(Client.company_id == co.id)).one(),
            "people": s.exec(select(func.count()).select_from(Person).where(Person.company_id == co.id)).one(),
        }
        recent = []
        if auth.can(s, me, P.view_audit):
            recent = s.exec(select(AuditLog).where(AuditLog.company_id == co.id)
                            .order_by(AuditLog.at.desc()).limit(8)).all()
        return render(request, "home.html", s, me, company=co, counts=counts, by_stage=by_stage, recent=recent,
                      inbox=_request_rows(s, approvals.waiting_for(s, me)))

    # ---------- Clients ----------
    def _clients_page(request, s, me, error="", form=None, status=200):
        co = company(s)
        rows = s.exec(select(Client).where(Client.company_id == co.id).order_by(Client.id.desc())).all()
        return render(request, "clients.html", s, me, rows=rows, error=error, form=form or {}, status=status)

    @app.get("/clients", response_class=HTMLResponse)
    def clients(request: Request, s: Session = Depends(get_session), me: Person = Depends(current_user)):
        require(s, me, P.view_clients)
        return _clients_page(request, s, me)

    @app.post("/clients")
    def add_client(request: Request, name: str = Form(""), phone: str = Form(""), email: str = Form(""),
                   source: str = Form(""), notes: str = Form(""), s: Session = Depends(get_session),
                   me: Person = Depends(current_user)):
        require(s, me, P.edit_clients)
        try:
            services.create_client(s, company(s), name=name, phone=phone, email=email, source=source,
                                   notes=notes, actor=me.name)
        except services.ValidationError as e:
            s.rollback()
            form = dict(name=name, phone=phone, email=email, source=source, notes=notes)
            return _clients_page(request, s, me, str(e), form, 400)
        return RedirectResponse("/clients", status_code=303)

    # ---------- People ----------
    def _people_page(request, s, me, error="", form=None, status=200):
        co = company(s)
        rows = s.exec(select(Person).where(Person.company_id == co.id).order_by(Person.id)).all()
        return render(request, "people.html", s, me, rows=rows, error=error, form=form or {}, status=status)

    @app.get("/people", response_class=HTMLResponse)
    def people(request: Request, s: Session = Depends(get_session), me: Person = Depends(current_user)):
        require(s, me, P.view_people, P.manage_users)
        return _people_page(request, s, me)

    @app.post("/people")
    def add_person(request: Request, name: str = Form(""), role: str = Form(""), phone: str = Form(""),
                   s: Session = Depends(get_session), me: Person = Depends(current_user)):
        require(s, me, P.manage_users)
        try:
            try:
                role_v = Role(role)
            except ValueError:
                raise services.ValidationError("اختار الوظيفة")
            services.create_person(s, company(s), name=name, role=role_v, phone=phone, actor=me.name)
        except services.ValidationError as e:
            s.rollback()
            return _people_page(request, s, me, str(e), dict(name=name, role=role, phone=phone), 400)
        return RedirectResponse("/people", status_code=303)

    def _get_person(s, me, person_id) -> Person:
        p = s.get(Person, person_id)
        if p is None or p.company_id != me.company_id:
            raise HTTPException(404, "الموظف غير موجود")
        return p

    @app.get("/people/{person_id}", response_class=HTMLResponse)
    def person_page(person_id: int, request: Request, s: Session = Depends(get_session),
                    me: Person = Depends(current_user)):
        require(s, me, P.manage_users)
        return render(request, "person.html", s, me, p=_get_person(s, me, person_id))

    @app.post("/people/{person_id}")
    def person_update(person_id: int, request: Request, what: str = Form(...), username: str = Form(""),
                      password: str = Form(""), role: str = Form(""), s: Session = Depends(get_session),
                      me: Person = Depends(current_user)):
        require(s, me, P.manage_users)
        co = company(s)
        p = _get_person(s, me, person_id)
        try:
            auth.check_can_manage(s, me, p.role)
            if what == "login":
                auth.set_login(s, co, p, username, password, actor=me.name)
                msg = "اتحفظ حساب الدخول"
            elif what == "role":
                try:
                    new_role = Role(role)
                except ValueError:
                    raise services.ValidationError("اختار الوظيفة")
                auth.check_can_manage(s, me, new_role)
                auth.change_role(s, co, p, new_role, me)
                msg = "اتغيرت الوظيفة"
            elif what in ("activate", "deactivate"):
                auth.set_active(s, co, p, what == "activate", me)
                msg = "اتحفظ"
            else:
                raise services.ValidationError("طلب غير معروف")
        except services.ValidationError as e:
            s.rollback()
            return render(request, "person.html", s, me, p=_get_person(s, me, person_id), error=str(e), status=400)
        if p.id == me.id:
            start_session(request, p)  # keep my own login working after I change my password
        return render(request, "person.html", s, me, p=p, saved=msg)

    # ---------- Projects ----------
    def _lookups(s: Session, co):
        clients_ = s.exec(select(Client).where(Client.company_id == co.id).order_by(Client.name)).all()
        people_ = s.exec(select(Person).where(Person.company_id == co.id, Person.active == True)  # noqa: E712
                         .order_by(Person.name)).all()
        return {c.id: c for c in clients_}, {m.id: m for m in people_}

    def _projects_page(request, s, me, error="", form=None, status=200):
        co = company(s)
        clients_by_id, people_by_id = _lookups(s, co)
        return render(request, "projects.html", s, me, rows=_visible_projects(s, me), clients=clients_by_id,
                      people=people_by_id, error=error, form=form or {}, status=status)

    @app.get("/projects", response_class=HTMLResponse)
    def projects(request: Request, s: Session = Depends(get_session), me: Person = Depends(current_user)):
        require(s, me, P.view_all_projects, P.view_assigned_projects)
        return _projects_page(request, s, me)

    @app.post("/projects")
    def add_project(request: Request, name: str = Form(""), client_id: str = Form(""), unit_type: str = Form(""),
                    location: str = Form(""), area_m2: str = Form(""), manager_id: str = Form(""),
                    contract_model: str = Form("cost_plus_fee"), fee_percent: str = Form(""),
                    fixed_fee_amount: str = Form(""), start_date: str = Form(""),
                    s: Session = Depends(get_session), me: Person = Depends(current_user)):
        require(s, me, P.edit_projects)
        co = company(s)
        form = dict(name=name, client_id=client_id, unit_type=unit_type, location=location, area_m2=area_m2,
                    manager_id=manager_id, contract_model=contract_model, fee_percent=fee_percent,
                    fixed_fee_amount=fixed_fee_amount, start_date=start_date)
        try:
            try:
                ut = UnitType(unit_type)
            except ValueError:
                raise services.ValidationError("اختار نوع الوحدة")
            try:
                cm = ContractModel(contract_model)
            except ValueError:
                raise services.ValidationError("اختار نوع التعاقد")
            cid = _int(client_id)
            if cid is None:
                raise services.ValidationError("لازم تختار عميل موجود")
            try:
                sd = _date(start_date)
            except ValueError:
                raise services.ValidationError("تاريخ البداية غير صحيح")
            p = services.create_project(s, co, name=name, client_id=cid, unit_type=ut,
                                        contract_model=cm, fee_percent=_num(fee_percent),
                                        fixed_fee_amount=_num(fixed_fee_amount), location=location,
                                        area_m2=_num(area_m2), manager_id=_int(manager_id), start_date=sd,
                                        actor=me.name)
            # Whoever opens a project can always see it afterwards.
            if not auth.can_see_project(s, me, p):
                s.add(ProjectMember(company_id=co.id, project_id=p.id, person_id=me.id))
                s.commit()
        except services.ValidationError as e:
            s.rollback()
            return _projects_page(request, s, me, str(e), form, 400)
        return RedirectResponse(f"/projects/{p.id}", status_code=303)

    def _get_project(s: Session, me: Person, project_id: int) -> Project:
        p = s.get(Project, project_id)
        if p is None or p.company_id != me.company_id:
            raise HTTPException(404, "المشروع غير موجود")
        if not auth.can_see_project(s, me, p):
            raise Forbidden()
        return p

    @app.get("/projects/{project_id}", response_class=HTMLResponse)
    def project_detail(project_id: int, request: Request, s: Session = Depends(get_session),
                       me: Person = Depends(current_user)):
        co = company(s)
        p = _get_project(s, me, project_id)
        history = s.exec(select(AuditLog).where(AuditLog.company_id == co.id, AuditLog.entity == "project",
                                                AuditLog.entity_id == p.id).order_by(AuditLog.at.desc())).all()
        member_ids = s.exec(select(ProjectMember.person_id).where(ProjectMember.project_id == p.id)).all()
        _, people_by_id = _lookups(s, co)
        team = [people_by_id[i] for i in member_ids if i in people_by_id]
        others = [x for x in people_by_id.values() if x.id not in set(member_ids)]
        return render(request, "project_detail.html", s, me, p=p, client=s.get(Client, p.client_id),
                      manager=s.get(Person, p.manager_id) if p.manager_id else None, history=history,
                      team=team, others=others, requests=_request_rows(s, approvals.visible_requests(s, me, p.id)),
                      price_missing=p.stage not in PRE_CONTRACT and not approvals.has_approved_price(s, p))

    @app.post("/projects/{project_id}/stage")
    def set_stage(project_id: int, stage: str = Form(...), s: Session = Depends(get_session),
                  me: Person = Depends(current_user)):
        require(s, me, P.edit_projects)
        _get_project(s, me, project_id)
        try:
            services.change_stage(s, company(s), project_id, Stage(stage), actor=me.name)
        except (ValueError, services.ValidationError):
            raise HTTPException(400, "مرحلة غير صحيحة")
        return RedirectResponse(f"/projects/{project_id}", status_code=303)

    @app.post("/projects/{project_id}/team")
    def set_team(project_id: int, person_id: int = Form(...), action: str = Form("add"),
                 s: Session = Depends(get_session), me: Person = Depends(current_user)):
        require(s, me, P.edit_projects)
        p = _get_project(s, me, project_id)
        try:
            auth.set_project_member(s, company(s), p, person_id, action == "add", me)
        except services.ValidationError:
            raise HTTPException(400, "الموظف غير موجود")
        return RedirectResponse(f"/projects/{project_id}", status_code=303)

    # ---------- Approvals ----------
    def _request_rows(s: Session, requests: list[ApprovalRequest]) -> list[dict]:
        return [dict(r=r, project=s.get(Project, r.project_id), label=approvals.status_label(s, r))
                for r in requests]

    def _approvals_page(request, s, me, error="", form=None, status=200):
        startable = [x for x in approvals.LIVE_PROCESSES if approvals.can_start(s, me, x)]
        waiting = approvals.waiting_for(s, me)
        waiting_ids = {r.id for r in waiting}
        rest = [r for r in approvals.visible_requests(s, me) if r.id not in waiting_ids]
        return render(request, "approvals.html", s, me, inbox=_request_rows(s, waiting), rest=_request_rows(s, rest),
                      startable=startable, projects=_visible_projects(s, me) if startable else [], error=error,
                      form=form or {}, status=status)

    @app.get("/approvals", response_class=HTMLResponse)
    def approvals_list(request: Request, project: str = "", s: Session = Depends(get_session),
                       me: Person = Depends(current_user)):
        return _approvals_page(request, s, me, form=dict(project_id=project))

    @app.post("/approvals")
    def approval_submit(request: Request, process: str = Form(""), project_id: str = Form(""),
                        title: str = Form(""), party: str = Form(""), amount: str = Form(""), note: str = Form(""),
                        s: Session = Depends(get_session), me: Person = Depends(current_user)):
        if not approvals.can_start(s, me, process):
            raise Forbidden()
        form = dict(process=process, project_id=project_id, title=title, party=party, amount=amount, note=note)
        try:
            pid = _int(project_id)
            if pid is None:
                raise services.ValidationError("اختار المشروع")
            r = approvals.submit(s, company(s), me, process=process, project=_get_project(s, me, pid), title=title,
                                 party=party, amount=_num(amount), note=note)
        except services.ValidationError as e:
            s.rollback()
            return _approvals_page(request, s, me, str(e), form, 400)
        return RedirectResponse(f"/approvals/{r.id}", status_code=303)

    def _get_request(s: Session, me: Person, request_id: int) -> ApprovalRequest:
        r = s.get(ApprovalRequest, request_id)
        if r is None or r.company_id != me.company_id:
            raise HTTPException(404, "الطلب غير موجود")
        if not approvals.can_see_request(s, me, r):
            raise Forbidden()
        return r

    def _approval_page(request, s, me, r, error="", status=200):
        rules = approvals.rules_of(s, me.company_id, r.process)
        events = {e.step: (e, s.get(Person, e.person_id)) for e in approvals.events_of(s, r)}
        waiting_rule = next(x for x in rules if x.step == r.step)
        return render(request, "approval.html", s, me, r=r, project=s.get(Project, r.project_id),
                      label=approvals.status_label(s, r), rules=rules, events=events, waiting_rule=waiting_rule,
                      next_people=approvals.next_people(s, r), blocked=approvals.why_cannot_act(s, me, r),
                      error=error, status=status)

    @app.get("/approvals/{request_id}", response_class=HTMLResponse)
    def approval_page(request_id: int, request: Request, s: Session = Depends(get_session),
                      me: Person = Depends(current_user)):
        return _approval_page(request, s, me, _get_request(s, me, request_id))

    @app.post("/approvals/{request_id}")
    def approval_decide(request_id: int, request: Request, step: int = Form(...), decision: str = Form(...),
                        note: str = Form(""), s: Session = Depends(get_session), me: Person = Depends(current_user)):
        r = _get_request(s, me, request_id)
        if decision not in ("accept", "reject"):
            raise HTTPException(400, "طلب غير معروف")
        if not auth.may_perform(s, me, r.process, r.step):
            raise Forbidden()
        try:
            approvals.decide(s, company(s), me, r, step=step, accept=decision == "accept", note=note)
        except services.ValidationError as e:
            s.rollback()
            return _approval_page(request, s, me, _get_request(s, me, request_id), str(e), 400)
        return RedirectResponse(f"/approvals/{request_id}", status_code=303)

    # ---------- Audit ----------
    @app.get("/audit", response_class=HTMLResponse)
    def audit(request: Request, s: Session = Depends(get_session), me: Person = Depends(current_user)):
        require(s, me, P.view_audit)
        co = company(s)
        rows = s.exec(select(AuditLog).where(AuditLog.company_id == co.id)
                      .order_by(AuditLog.at.desc()).limit(300)).all()
        return render(request, "audit.html", s, me, rows=rows)

    # ---------- Permission & Approval matrices ----------
    def _permissions_page(request, s, me, saved="", error="", status=200):
        co = company(s)
        granted = {(r.role, r.permission) for r in
                   s.exec(select(RolePermission).where(RolePermission.company_id == co.id)).all()}
        rules = s.exec(select(ApprovalRule).where(ApprovalRule.company_id == co.id)
                       .order_by(ApprovalRule.process, ApprovalRule.step)).all()
        _, people_by_id = _lookups(s, co)
        by_process: dict[str, list] = {}
        for r in rules:
            by_process.setdefault(r.process, []).append(r)
        nobody = {r.id for r in rules if not any(
            x.password_hash for x in auth.approvers_for(s, co.id, r.process, r.step))}
        return render(request, "permissions.html", s, me, granted=granted, by_process=by_process,
                      people=people_by_id, nobody=nobody, saved=saved, error=error, status=status)

    @app.get("/permissions", response_class=HTMLResponse)
    def permissions_page(request: Request, s: Session = Depends(get_session), me: Person = Depends(current_user)):
        require(s, me, P.manage_permissions)
        return _permissions_page(request, s, me)

    @app.post("/permissions")
    async def permissions_save(request: Request, s: Session = Depends(get_session),
                               me: Person = Depends(current_user)):
        require(s, me, P.manage_permissions)
        form = await request.form()
        matrix: dict[Role, set[Permission]] = {r: set() for r in Role}
        for key in form.keys():
            if key.startswith("perm:"):
                try:
                    _, role, perm = key.split(":")
                    matrix[Role(role)].add(Permission(perm))
                except ValueError:
                    continue
        auth.set_role_permissions(s, company(s), matrix, me)
        return _permissions_page(request, s, me, saved="اتحفظت الصلاحيات")

    @app.post("/permissions/approval/{rule_id}")
    def approval_save(rule_id: int, request: Request, role: str = Form(...), person_id: str = Form(""),
                      s: Session = Depends(get_session), me: Person = Depends(current_user)):
        require(s, me, P.manage_permissions)
        try:
            try:
                role_v = Role(role)
            except ValueError:
                raise services.ValidationError("اختار الوظيفة")
            auth.update_approval(s, company(s), rule_id, role_v, _int(person_id), me)
        except services.ValidationError as e:
            s.rollback()
            return _permissions_page(request, s, me, error=str(e), status=400)
        return RedirectResponse("/permissions#approvals", status_code=303)

    return app
