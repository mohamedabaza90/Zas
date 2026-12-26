"""Section 2 — users, login, Permission Matrix, Approval Matrix, data visibility."""

import hashlib
import hmac
import secrets
from datetime import timedelta

from sqlmodel import Session, delete, func, select

from .models import (
    ROLE_LABELS,
    ApprovalAction,
    ApprovalRule,
    AuditLog,
    Company,
    Permission,
    Person,
    Project,
    ProjectMember,
    Role,
    RolePermission,
    utcnow,
)
from .services import ValidationError, create_person, log

P = Permission

# Starting point only — the CEO can change it from the «الصلاحيات» screen.
DEFAULT_ROLE_PERMISSIONS: dict[Role, set[Permission]] = {
    Role.ceo: set(Permission),
    Role.project_manager: {P.view_all_projects, P.edit_projects, P.view_clients, P.view_people, P.view_audit},
    Role.tech_office: {P.view_all_projects, P.view_clients},
    Role.site_engineer: {P.view_assigned_projects},
    Role.finance: {P.view_all_projects, P.view_clients, P.view_people, P.view_audit, P.view_finance},
    Role.sales: {P.view_assigned_projects, P.edit_projects, P.view_clients, P.edit_clients},
    Role.procurement: {P.view_all_projects},
    Role.marketing: {P.view_clients},
    Role.hr: {P.view_people},
}

PROCESS_LABELS = {
    "quotation": "عرض السعر للعميل (Quotation)",
    "contractor_claim": "مستخلص المقاول",
    "progress": "إثبات التقدم والجودة في الموقع",
    "purchase": "الشراء (طلب خامة ← أمر شراء)",
    "payroll": "الرواتب",
    "change_order": "أمر تغيير (Change Order)",
}

A = ApprovalAction
# (process, step, action, role, note) — from the OneBrain document, section 03. Steps belong to a job title;
# the CEO can pin a step to one named person from the «الصلاحيات» screen.
DEFAULT_APPROVALS = [
    ("quotation", 1, A.prepare, Role.tech_office, "المكتب الفني يعد العرض"),
    ("quotation", 2, A.approve, Role.ceo, "الموافقة التجارية النهائية عند الـ CEO"),
    ("contractor_claim", 1, A.prepare, Role.tech_office, "يجهز المستخلص"),
    ("contractor_claim", 2, A.approve, Role.project_manager, "يعتمد"),
    ("contractor_claim", 3, A.pay, Role.finance, "ينفذ الصرف وفق الصلاحيات الحالية"),
    ("progress", 1, A.prepare, Role.site_engineer, "مهندس الموقع يثبت بالصور والقياسات"),
    ("progress", 2, A.review, Role.project_manager, "مدير المشروعات يتحقق"),
    ("purchase", 1, A.review, Role.tech_office, "الفني يراجع المواصفات والكميات"),
    ("purchase", 2, A.approve, Role.ceo, "صاحب الصلاحية يعتمد الشراء — يحتاج تأكيد"),
    ("purchase", 3, A.pay, Role.finance, "الحسابات تصرف وفق المستندات"),
    ("payroll", 1, A.prepare, Role.hr, "مسودة رواتب"),
    ("payroll", 2, A.review, Role.finance, "مراجعة الحسابات"),
    ("payroll", 3, A.approve, Role.ceo, "اعتماد نهائي"),
    ("change_order", 1, A.prepare, Role.tech_office, "قياس أثر السعر والوقت"),
    ("change_order", 2, A.review, Role.project_manager, "أثر على الجدول"),
    ("change_order", 3, A.approve, Role.ceo, "اعتماد قبل العرض على العميل"),
]


# ---------- passwords ----------
_ITER = 200_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), _ITER).hex()
    return f"pbkdf2_sha256${_ITER}${salt}${digest}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        _, iters, salt, digest = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iters)).hex()
    except ValueError:
        return False
    return hmac.compare_digest(calc, digest)


def session_stamp(person: Person) -> str:
    """Stored in the login cookie; changes with the password, so old logins stop working after a reset."""
    return hashlib.sha256((person.password_hash or "").encode()).hexdigest()[:16]


def _check_password(password: str) -> None:
    if len(password or "") < 8:
        raise ValidationError("كلمة السر لازم تكون 8 حروف أو أرقام على الأقل")


def _clean_username(username: str) -> str:
    u = (username or "").strip().lower()
    if not u or not all(ch.isalnum() or ch in "._-" for ch in u) or not u.isascii():
        raise ValidationError("اسم الدخول لازم يكون بالإنجليزي (حروف وأرقام بس، من غير مسافات)")
    return u


# ---------- matrix setup ----------
def ensure_company_defaults(s: Session, company: Company) -> None:
    if not s.exec(select(RolePermission).where(RolePermission.company_id == company.id)).first():
        for role, perms in DEFAULT_ROLE_PERMISSIONS.items():
            for perm in perms:
                s.add(RolePermission(company_id=company.id, role=role, permission=perm))
    if not s.exec(select(ApprovalRule).where(ApprovalRule.company_id == company.id)).first():
        for process, step, action, role, note in DEFAULT_APPROVALS:
            s.add(ApprovalRule(company_id=company.id, process=process, step=step, action=action, role=role, note=note))
    s.commit()


# ---------- checks ----------
def permissions_of(s: Session, person: Person) -> set[Permission]:
    rows = s.exec(select(RolePermission.permission).where(
        RolePermission.company_id == person.company_id, RolePermission.role == person.role)).all()
    return set(rows)


def can(s: Session, person: Person, perm: Permission) -> bool:
    return perm in permissions_of(s, person)


def visible_project_ids(s: Session, person: Person) -> set[int] | None:
    """None = sees every project. Otherwise only projects they manage or are a team member of."""
    perms = permissions_of(s, person)
    if P.view_all_projects in perms:
        return None
    if P.view_assigned_projects not in perms:
        return set()
    managed = s.exec(select(Project.id).where(Project.company_id == person.company_id,
                                              Project.manager_id == person.id)).all()
    member = s.exec(select(ProjectMember.project_id).where(ProjectMember.company_id == person.company_id,
                                                           ProjectMember.person_id == person.id)).all()
    return set(managed) | set(member)


def can_see_project(s: Session, person: Person, project: Project) -> bool:
    if project.company_id != person.company_id:
        return False
    ids = visible_project_ids(s, person)
    return ids is None or project.id in ids


def approvers_for(s: Session, company_id: int, process: str, step: int) -> list[Person]:
    rule = s.exec(select(ApprovalRule).where(ApprovalRule.company_id == company_id,
                                             ApprovalRule.process == process, ApprovalRule.step == step)).first()
    if rule is None:
        return []
    if rule.person_id:
        p = s.get(Person, rule.person_id)
        return [p] if p and p.active else []
    return list(s.exec(select(Person).where(Person.company_id == company_id, Person.role == rule.role,
                                            Person.active == True)).all())  # noqa: E712


def may_perform(s: Session, person: Person, process: str, step: int) -> bool:
    """The single check every approval step goes through before it is accepted."""
    return any(p.id == person.id for p in approvers_for(s, person.company_id, process, step))


# ---------- user management ----------
def has_any_login(s: Session, company: Company) -> bool:
    return s.exec(select(Person).where(Person.company_id == company.id,
                                       Person.password_hash != None)).first() is not None  # noqa: E711


MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 10


def is_locked(s: Session, person: Person) -> bool:
    """Too many wrong passwords in a row for this account in the last few minutes."""
    mine = (AuditLog.company_id == person.company_id, AuditLog.entity == "person", AuditLog.entity_id == person.id)
    # A correct login or a new password set by the manager starts the count again.
    last_reset = s.exec(select(func.max(AuditLog.id)).where(
        *mine, AuditLog.action.in_(["login", "set_login"]))).one() or 0
    failed = s.exec(select(func.count()).select_from(AuditLog).where(
        *mine, AuditLog.action == "login_failed", AuditLog.id > last_reset,
        AuditLog.at > utcnow() - timedelta(minutes=LOCK_MINUTES))).one()
    return failed >= MAX_FAILED_LOGINS


def authenticate(s: Session, company: Company, username: str, password: str) -> Person | None:
    u = (username or "").strip().lower()[:60]
    p = s.exec(select(Person).where(Person.company_id == company.id, Person.username == u)).first()
    if p is not None and is_locked(s, p):
        raise ValidationError(f"محاولات غلط كتير. استنى {LOCK_MINUTES} دقايق وجرب تاني، أو خلي المدير يغير كلمة السر")
    ok = p is not None and p.active and verify_password(password, p.password_hash)
    log(s, company.id, p.name if p else u or "?", "login" if ok else "login_failed", "person", p.id if p else 0,
        "دخول ناجح" if ok else f"محاولة دخول فاشلة باسم «{u}»")
    s.commit()
    return p if ok else None


def check_can_manage(s: Session, actor: Person, *roles: Role) -> None:
    """Nobody can hand out, or take over, an account that has more rights than their own."""
    mine = permissions_of(s, actor)
    for role in roles:
        theirs = set(s.exec(select(RolePermission.permission).where(
            RolePermission.company_id == actor.company_id, RolePermission.role == role)).all())
        if not theirs <= mine or (role == Role.ceo and actor.role != Role.ceo):
            raise ValidationError(f"وظيفة «{ROLE_LABELS[role]}» صلاحياتها أعلى من صلاحياتك، فمينفعش تعدل حسابها")


def set_login(s: Session, company: Company, person: Person, username: str, password: str, actor: str) -> Person:
    u = _clean_username(username)
    _check_password(password)
    other = s.exec(select(Person).where(Person.company_id == company.id, Person.username == u,
                                        Person.id != person.id)).first()
    if other:
        raise ValidationError(f"اسم الدخول «{u}» مستخدم مع {other.name}")
    person.username = u
    person.password_hash = hash_password(password)
    s.add(person)
    log(s, company.id, actor, "set_login", "person", person.id, f"{person.code} {person.name}: حساب دخول «{u}»")
    s.commit()
    s.refresh(person)
    return person


def create_owner(s: Session, company: Company, name: str, username: str, password: str) -> Person:
    """First-run: the CEO creates their own account. Only allowed while nobody can log in."""
    if has_any_login(s, company):
        raise ValidationError("الحساب الرئيسي اتعمل قبل كده")
    name = (name or "").strip() or "المدير التنفيذي"
    owner = s.exec(select(Person).where(Person.company_id == company.id, Person.role == Role.ceo)).first()
    if owner is None:
        owner = create_person(s, company, name=name, role=Role.ceo, actor="setup")
    else:
        # The placeholder CEO becomes the real one.
        owner.name, owner.active, owner.is_demo = name, True, False
    return set_login(s, company, owner, username, password, actor="setup")


def set_active(s: Session, company: Company, person: Person, active: bool, actor: Person) -> None:
    if person.id == actor.id and not active:
        raise ValidationError("مينفعش توقف حسابك انت")
    person.active = active
    s.add(person)
    log(s, company.id, actor.name, "activate" if active else "deactivate", "person", person.id,
        f"{person.code} {person.name}: {'تفعيل' if active else 'إيقاف'}")
    s.commit()


def change_role(s: Session, company: Company, person: Person, role: Role, actor: Person) -> None:
    if person.id == actor.id and role != person.role:
        raise ValidationError("مينفعش تغير وظيفتك انت — خلي حد تاني بصلاحية يعملها")
    old = person.role
    person.role = role
    s.add(person)
    log(s, company.id, actor.name, "update", "person", person.id, f"{person.code}: {old.value} → {role.value}")
    s.commit()


def set_role_permissions(s: Session, company: Company, matrix: dict[Role, set[Permission]], actor: Person) -> None:
    # Lock-out guard: the CEO always keeps the right to manage permissions.
    matrix = {r: set(v) for r, v in matrix.items()}
    matrix.setdefault(Role.ceo, set()).add(P.manage_permissions)
    s.exec(delete(RolePermission).where(RolePermission.company_id == company.id))
    for role, perms in matrix.items():
        for perm in perms:
            s.add(RolePermission(company_id=company.id, role=role, permission=perm))
    log(s, company.id, actor.name, "update", "permissions", 0, "تعديل مصفوفة الصلاحيات")
    s.commit()


def update_approval(s: Session, company: Company, rule_id: int, role: Role, person_id: int | None,
                    actor: Person) -> None:
    rule = s.get(ApprovalRule, rule_id)
    if rule is None or rule.company_id != company.id:
        raise ValidationError("الخطوة غير موجودة")
    if person_id:
        p = s.get(Person, person_id)
        if p is None or p.company_id != company.id:
            raise ValidationError("الموظف غير موجود")
    rule.role, rule.person_id = role, person_id or None
    s.add(rule)
    log(s, company.id, actor.name, "update", "approval", rule.id,
        f"{PROCESS_LABELS.get(rule.process, rule.process)} خطوة {rule.step}: {role.value} / {person_id or 'أي حد بالوظيفة'}")
    s.commit()


def set_project_member(s: Session, company: Company, project: Project, person_id: int, add: bool,
                       actor: Person) -> None:
    person = s.get(Person, person_id)
    if person is None or person.company_id != company.id:
        raise ValidationError("الموظف غير موجود")
    existing = s.exec(select(ProjectMember).where(ProjectMember.project_id == project.id,
                                                  ProjectMember.person_id == person_id)).first()
    if add and not existing:
        s.add(ProjectMember(company_id=company.id, project_id=project.id, person_id=person_id))
        log(s, company.id, actor.name, "update", "project", project.id, f"{project.code}: إضافة {person.name} للفريق")
    elif not add and existing:
        s.delete(existing)
        log(s, company.id, actor.name, "update", "project", project.id, f"{project.code}: إزالة {person.name} من الفريق")
    s.commit()
