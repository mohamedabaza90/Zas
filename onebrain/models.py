"""Shared Data Layer — the master records every OneBrain module builds on.

Every table carries `company_id` so the same system can later serve several
companies (multi-tenant SaaS) with each company's data kept separate.
"""

from datetime import date, datetime, timezone
from enum import Enum
from typing import Optional

from sqlmodel import Field, SQLModel, UniqueConstraint


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Role(str, Enum):
    ceo = "ceo"
    project_manager = "project_manager"
    tech_office = "tech_office"
    site_engineer = "site_engineer"
    finance = "finance"
    sales = "sales"
    procurement = "procurement"
    marketing = "marketing"
    hr = "hr"


ROLE_LABELS = {
    Role.ceo: "الإدارة التنفيذية",
    Role.project_manager: "مدير مشروعات",
    Role.tech_office: "المكتب الفني",
    Role.site_engineer: "مهندس موقع",
    Role.finance: "الحسابات",
    Role.sales: "المبيعات",
    Role.procurement: "المشتريات",
    Role.marketing: "التسويق",
    Role.hr: "الموارد البشرية",
}


class Stage(str, Enum):
    """The 10-step project journey from the OneBrain vision document."""

    lead = "lead"
    sales = "sales"
    design = "design"
    pricing = "pricing"
    contract = "contract"
    planning = "planning"
    execution = "execution"
    control = "control"
    handover = "handover"
    aftercare = "aftercare"


STAGE_LABELS = {
    Stage.lead: "جذب",
    Stage.sales: "بيع ومعاينة",
    Stage.design: "تصميم",
    Stage.pricing: "تسعير BOQ",
    Stage.contract: "تعاقد",
    Stage.planning: "تخطيط",
    Stage.execution: "تنفيذ",
    Stage.control: "متابعة",
    Stage.handover: "تسليم",
    Stage.aftercare: "خدمة وضمان",
}

STAGE_ORDER = list(Stage)
PRE_CONTRACT = {Stage.lead, Stage.sales, Stage.design, Stage.pricing}


class UnitType(str, Enum):
    apartment = "apartment"
    duplex = "duplex"
    villa = "villa"
    commercial = "commercial"


UNIT_LABELS = {
    UnitType.apartment: "شقة",
    UnitType.duplex: "دوبلكس",
    UnitType.villa: "فيلا",
    UnitType.commercial: "تجاري",
}


class ContractModel(str, Enum):
    cost_plus_fee = "cost_plus_fee"
    fixed_fee = "fixed_fee"


CONTRACT_LABELS = {
    ContractModel.cost_plus_fee: "نسبة إشراف (Cost-plus)",
    ContractModel.fixed_fee: "أتعاب ثابتة",
}


class Company(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    code: str = Field(index=True, unique=True)
    name: str
    created_at: datetime = Field(default_factory=utcnow)


class Person(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    code: str = Field(index=True)  # EMP-001
    name: str
    role: Role
    phone: Optional[str] = None
    active: bool = True
    username: Optional[str] = Field(default=None, index=True)  # login name; None = no system access
    password_hash: Optional[str] = None
    is_demo: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class Client(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    code: str = Field(index=True)  # CL-0001
    name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    source: Optional[str] = None  # where the lead came from (Facebook, referral...)
    notes: Optional[str] = None
    is_demo: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class Project(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    code: str = Field(index=True)  # ZAS-2026-001 — the one Project ID shared by all departments
    name: str
    client_id: int = Field(foreign_key="client.id", index=True)
    manager_id: Optional[int] = Field(default=None, foreign_key="person.id")
    unit_type: UnitType
    location: Optional[str] = None
    area_m2: Optional[float] = None
    stage: Stage = Stage.lead
    contract_model: ContractModel = ContractModel.cost_plus_fee
    fee_percent: Optional[float] = None  # used with cost_plus_fee
    fixed_fee_amount: Optional[float] = None  # EGP, used with fixed_fee
    start_date: Optional[date] = None
    is_demo: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class AuditLog(SQLModel, table=True):
    """Who changed what and when — required before any AI is allowed to act."""

    id: Optional[int] = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    at: datetime = Field(default_factory=utcnow, index=True)
    actor: str
    action: str  # create / update / stage_change
    entity: str  # client / project / person
    entity_id: int
    details: str = ""


class Permission(str, Enum):
    view_all_projects = "view_all_projects"
    view_assigned_projects = "view_assigned_projects"
    edit_projects = "edit_projects"
    view_clients = "view_clients"
    edit_clients = "edit_clients"
    view_people = "view_people"
    manage_users = "manage_users"
    view_audit = "view_audit"
    view_finance = "view_finance"
    manage_permissions = "manage_permissions"


PERMISSION_LABELS = {
    Permission.view_all_projects: "يشوف كل المشروعات",
    Permission.view_assigned_projects: "يشوف مشروعاته بس",
    Permission.edit_projects: "يفتح مشروع / يغير المرحلة / يحدد الفريق",
    Permission.view_clients: "يشوف العملاء",
    Permission.edit_clients: "يضيف عملاء",
    Permission.view_people: "يشوف الموظفين",
    Permission.manage_users: "يضيف موظفين ويدير حساباتهم",
    Permission.view_audit: "يشوف سجل التغييرات",
    Permission.view_finance: "يشوف الأرقام المالية",
    Permission.manage_permissions: "يعدل الصلاحيات ومسارات الاعتماد",
}


class RolePermission(SQLModel, table=True):
    """Permission Matrix: which role can do what, editable per company."""

    id: Optional[int] = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    role: Role
    permission: Permission


class ProjectMember(SQLModel, table=True):
    """People assigned to a project — limits what site engineers / sales can see."""

    id: Optional[int] = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    person_id: int = Field(foreign_key="person.id", index=True)


class ApprovalAction(str, Enum):
    prepare = "prepare"
    review = "review"
    approve = "approve"
    pay = "pay"


ACTION_LABELS = {
    ApprovalAction.prepare: "يجهز / يثبت",
    ApprovalAction.review: "يراجع / يتحقق",
    ApprovalAction.approve: "يعتمد",
    ApprovalAction.pay: "ينفذ الصرف",
}


class ApprovalRule(SQLModel, table=True):
    """Approval Matrix: for each business process, who does each step, in order.

    A step belongs to a specific person if person_id is set, otherwise to anyone with `role`.
    """

    id: Optional[int] = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    process: str  # quotation / contractor_claim / progress / purchase / payroll
    step: int
    action: ApprovalAction
    role: Role
    person_id: Optional[int] = Field(default=None, foreign_key="person.id")
    note: str = ""


class RequestStatus(str, Enum):
    open = "open"
    done = "done"
    rejected = "rejected"


class ApprovalRequest(SQLModel, table=True):
    """One contractor claim or one final quotation moving through its approval chain.

    The content never changes after submission: a wrong request is rejected and a new one is made,
    so what was approved is always exactly what was paid.
    """

    __table_args__ = (UniqueConstraint("company_id", "code"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    code: str = Field(index=True)  # REQ-0001
    process: str = Field(index=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    title: str
    party: Optional[str] = None  # contractor name, for contractor_claim
    amount: float  # EGP
    step: int  # the step waiting to be done; the last step's number once finished
    status: RequestStatus = RequestStatus.open
    is_demo: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class ApprovalEvent(SQLModel, table=True):
    """Who did which step of a request, when, and why (never edited or deleted)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    request_id: int = Field(foreign_key="approvalrequest.id", index=True)
    step: int
    action: ApprovalAction
    person_id: int = Field(foreign_key="person.id")
    accepted: bool = True
    note: str = ""
    at: datetime = Field(default_factory=utcnow)
