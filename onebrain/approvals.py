"""Approval chain in action: contractor claims and final pricing.

The order of steps and who does each one come from the Approval Matrix (ApprovalRule).
Nothing here moves money: the «pay» step only records that finance made the payment.
"""

from sqlmodel import Session, func, select, update

from . import auth
from .models import (
    ApprovalAction,
    ApprovalEvent,
    ApprovalRequest,
    ApprovalRule,
    Company,
    Permission,
    Person,
    Project,
    RequestStatus,
)
from .services import ValidationError, log

# Processes with a working screen. The rest of the matrix waits for its own section in the roadmap.
LIVE_PROCESSES = ["contractor_claim", "quotation"]

DONE_LABELS = {"contractor_claim": "اتصرف", "quotation": "سعر معتمد"}
WAITING_LABELS = {
    ApprovalAction.review: "مستني مراجعة",
    ApprovalAction.approve: "مستني اعتماد",
    ApprovalAction.pay: "مستني صرف",
}


def rules_of(s: Session, company_id: int, process: str) -> list[ApprovalRule]:
    return list(s.exec(select(ApprovalRule).where(ApprovalRule.company_id == company_id,
                                                  ApprovalRule.process == process).order_by(ApprovalRule.step)).all())


def can_start(s: Session, me: Person, process: str) -> bool:
    return process in LIVE_PROCESSES and auth.may_perform(s, me, process, 1)


def _can_see_process(s: Session, me: Person, process: str) -> bool:
    """Amounts are shown only to finance viewers and to the people in that process's chain."""
    return auth.can(s, me, Permission.view_finance) or any(
        auth.may_perform(s, me, process, r.step) for r in rules_of(s, me.company_id, process))


def visible_requests(s: Session, me: Person, project_id: int | None = None) -> list[ApprovalRequest]:
    processes = [p for p in LIVE_PROCESSES if _can_see_process(s, me, p)]
    q = select(ApprovalRequest).where(ApprovalRequest.company_id == me.company_id,
                                      ApprovalRequest.process.in_(processes))
    ids = auth.visible_project_ids(s, me)
    if ids is not None:
        q = q.where(ApprovalRequest.project_id.in_(ids))
    if project_id is not None:
        q = q.where(ApprovalRequest.project_id == project_id)
    return list(s.exec(q.order_by(ApprovalRequest.id.desc())).all())


def can_see_request(s: Session, me: Person, r: ApprovalRequest) -> bool:
    project = s.get(Project, r.project_id)
    return (r.company_id == me.company_id and auth.can_see_project(s, me, project)
            and _can_see_process(s, me, r.process))


def events_of(s: Session, r: ApprovalRequest) -> list[ApprovalEvent]:
    return list(s.exec(select(ApprovalEvent).where(ApprovalEvent.request_id == r.id).order_by(ApprovalEvent.id)).all())


def why_cannot_act(s: Session, me: Person, r: ApprovalRequest) -> str | None:
    """None = this person may do the waiting step now. Otherwise the reason, ready to show."""
    if r.status != RequestStatus.open:
        return "الطلب ده اتقفل خلاص"
    if not can_see_request(s, me, r) or not auth.may_perform(s, me, r.process, r.step):
        return "الخطوة دي مش من صلاحياتك"
    if any(e.person_id == me.id for e in events_of(s, r)):
        return "انت عملت خطوة قبل كده في الطلب ده، فلازم حد تاني يعمل الخطوة دي"
    return None


def waiting_for(s: Session, me: Person) -> list[ApprovalRequest]:
    return [r for r in visible_requests(s, me) if why_cannot_act(s, me, r) is None]


def next_people(s: Session, r: ApprovalRequest) -> list[Person]:
    if r.status != RequestStatus.open:
        return []
    return [p for p in auth.approvers_for(s, r.company_id, r.process, r.step) if why_cannot_act(s, p, r) is None]


def status_label(s: Session, r: ApprovalRequest) -> str:
    if r.status == RequestStatus.rejected:
        return "مرفوض"
    if r.status == RequestStatus.done:
        return DONE_LABELS[r.process]
    rule = next(x for x in rules_of(s, r.company_id, r.process) if x.step == r.step)
    return WAITING_LABELS[rule.action]


def has_approved_price(s: Session, project: Project) -> bool:
    return s.exec(select(ApprovalRequest).where(
        ApprovalRequest.project_id == project.id, ApprovalRequest.process == "quotation",
        ApprovalRequest.status == RequestStatus.done)).first() is not None


def submit(s: Session, company: Company, me: Person, *, process: str, project: Project, title: str,
           amount: float | None, party: str | None = None, note: str = "", is_demo: bool = False) -> ApprovalRequest:
    """Step 1 of the chain: the person who prepares the request sends it to the next one."""
    if not can_start(s, me, process) or not auth.can_see_project(s, me, project):
        raise ValidationError("تجهيز الطلب ده مش من صلاحياتك")
    title, party = (title or "").strip(), (party or "").strip() or None
    if not title:
        raise ValidationError("خانة «البيان» مطلوبة")
    if process == "contractor_claim" and not party:
        raise ValidationError("خانة «اسم المقاول» مطلوبة")
    if amount is None or round(amount, 2) <= 0:
        raise ValidationError("المبلغ لازم يكون أكبر من صفر")
    rules = rules_of(s, company.id, process)
    n = s.exec(select(func.count()).select_from(ApprovalRequest).where(
        ApprovalRequest.company_id == company.id)).one()
    r = ApprovalRequest(company_id=company.id, code=f"REQ-{n + 1:04d}", process=process, project_id=project.id,
                        title=title, party=party if process == "contractor_claim" else None,
                        amount=round(amount, 2), step=rules[1].step, is_demo=is_demo)
    s.add(r)
    s.flush()
    s.add(ApprovalEvent(company_id=company.id, request_id=r.id, step=rules[0].step, action=rules[0].action,
                        person_id=me.id, note=(note or "").strip()))
    # Amounts stay out of the audit log: it is open to people who may not see money.
    log(s, company.id, me.name, "submit", "request", r.id,
        f"{r.code} — {auth.PROCESS_LABELS[process]} — {project.code}")
    s.commit()
    s.refresh(r)
    return r


def decide(s: Session, company: Company, me: Person, r: ApprovalRequest, *, step: int, accept: bool,
           note: str = "") -> ApprovalRequest:
    """Do the waiting step, or reject the request. `step` is the step the person saw on the screen."""
    reason = why_cannot_act(s, me, r)
    if reason:
        raise ValidationError(reason)
    if step != r.step:
        raise ValidationError("الطلب اتغير من ساعة ما فتحت الصفحة. راجعه تاني")
    note = (note or "").strip()
    if not accept and not note:
        raise ValidationError("اكتب سبب الرفض")

    rules = rules_of(s, company.id, r.process)
    rule = next(x for x in rules if x.step == step)
    later = [x.step for x in rules if x.step > step]
    if not accept:
        new_step, status = step, RequestStatus.rejected
    elif later:
        new_step, status = later[0], RequestStatus.open
    else:
        new_step, status = step, RequestStatus.done
    # Conditional update: if two people press at the same moment, only one of them counts.
    changed = s.exec(update(ApprovalRequest).where(
        ApprovalRequest.id == r.id, ApprovalRequest.step == step, ApprovalRequest.status == RequestStatus.open,
    ).values(step=new_step, status=status))
    if changed.rowcount != 1:
        raise ValidationError("حد تاني خلص الخطوة دي قبلك")
    s.add(ApprovalEvent(company_id=company.id, request_id=r.id, step=step, action=rule.action, person_id=me.id,
                        accepted=accept, note=note))
    log(s, company.id, me.name, rule.action.value if accept else "reject", "request", r.id,
        f"{r.code} — {auth.PROCESS_LABELS[r.process]}")
    s.commit()
    s.refresh(r)
    return r
