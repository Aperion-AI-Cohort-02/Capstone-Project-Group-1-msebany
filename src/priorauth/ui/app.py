"""PriorAuth review screen.

    streamlit run src/priorauth/ui/app.py

Staff pick a case, prepare the packet, read the checklist, letter, QA report and return
risk, ask questions, then approve, reject or request changes. Only an approval saves the
packet.

This screen calls priorauth.service only (never LangGraph), so it can be replaced by a web
front end over an HTTP API on the same service. Each case's run persists in the service's
checkpoints (Postgres or a SQLite file), so a paused run reopens after a restart.
"""

from __future__ import annotations

import streamlit as st

from priorauth import service
from priorauth.schemas import ApprovalDecision, CriterionStatus

STATUS_ICON = {
    CriterionStatus.MET: ":material/check_circle:",
    CriterionStatus.NOT_MET: ":material/cancel:",
    CriterionStatus.UNKNOWN: ":material/help:",
    CriterionStatus.EXCEPTION_APPLIES: ":material/rule:",
    CriterionStatus.NOT_APPLICABLE: ":material/remove:",
}
STATUS_TEXT = {
    CriterionStatus.MET: "met",
    CriterionStatus.NOT_MET: "not met",
    CriterionStatus.UNKNOWN: "unknown",
    CriterionStatus.EXCEPTION_APPLIES: "exception applies (C5)",
    CriterionStatus.NOT_APPLICABLE: "not applicable",
}


@st.cache_resource
def get_service() -> service.ReviewService:
    # One service (graph + checkpointer, set up once) shared by all sessions of this process.
    return service.ReviewService()


# ---------------------------------------------------------------------------
# Callbacks (run before the script, so they may change widget values)
# ---------------------------------------------------------------------------


def case_changed() -> None:
    # Default the date to the one the case is prepared on.
    info = {c.case_id: c for c in get_service().cases}.get(st.session_state.case)
    if info:
        st.session_state.as_of = info.as_of


def ask_question() -> None:
    question = st.session_state.get("question", "").strip()
    if not question:
        return
    try:
        get_service().ask(st.session_state.case, question)
        st.session_state.question = ""
    except Exception as e:  # the run is unchanged
        st.session_state.flash = ("error", f"Could not answer: {e}")


def decide(decision: ApprovalDecision) -> None:
    reviewer = st.session_state.get("reviewer", "").strip()
    if not reviewer:
        st.session_state.flash = ("error", "Enter your name before recording a decision.")
        return
    note = st.session_state.get("note", "").strip() or None
    try:
        get_service().decide(st.session_state.case, decision, reviewer, note)
    except Exception as e:
        st.session_state.flash = ("error", f"Could not record the decision: {e}")


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

st.set_page_config(page_title="PriorAuth review", page_icon=":material/fact_check:", layout="wide")
svc = get_service()
cases = {c.case_id: c for c in svc.cases}
st.session_state.setdefault("flash", None)
if cases:
    st.session_state.setdefault("case", next(iter(cases)))
    st.session_state.setdefault("as_of", cases[st.session_state.case].as_of)

with st.sidebar:
    st.header("Case")
    if not cases:
        st.error(f"No cases found in {svc.cases_dir}.")
        st.stop()
    st.selectbox("Case", list(cases), key="case", on_change=case_changed)
    st.date_input("Prepared as of", key="as_of", help="Rules measure time windows from this date.")
    if st.button(
        "Prepare packet",
        key="prepare",
        type="primary",
        width="stretch",
        icon=":material/play_arrow:",
        help="Runs the case from the start; replaces this case's previous run.",
    ):
        with st.spinner("Preparing the packet..."):
            try:
                svc.prepare(st.session_state.case, st.session_state.as_of)
            except Exception as e:  # shown to the reviewer; nothing was saved
                st.error(f"Could not prepare the packet: {e}")
    st.caption(
        "Gemini is on: coordinator, intake gap-filling, policy search and answers."
        if svc.gemini_enabled
        else "Gemini is off (no key found): the rule-based pipeline runs, and questions "
        "cannot be answered."
    )

st.title("Prior authorization review")
st.caption(
    "Lumbar spine MRI (CPT 72148) under policy CRHP-RAD-014. Nothing is saved or sent "
    "until a reviewer approves."
)

if st.session_state.flash:
    kind, message = st.session_state.flash
    st.session_state.flash = None
    (st.error if kind == "error" else st.info)(message)

case_id = st.session_state.case
view = svc.load(case_id)
if view is None:
    st.info(
        f"{case_id} has not been prepared yet. Select **Prepare packet** to start.",
        icon=":material/arrow_back:",
    )
    st.stop()

s, waiting = view.state, view.waiting

st.subheader(case_id)
cols = st.columns(4)
cols[0].metric("Route", s.readiness.route.value if s.readiness else "-")
cols[1].metric("Steps taken", s.guards.steps_taken)
cols[2].metric("Tokens used", f"{s.guards.tokens_used:,}")
cols[3].metric("Decision", "waiting for review" if waiting else s.approval.decision.value)
st.caption(
    f"Prepared as of {s.as_of.isoformat()}. Steps: " + " → ".join(x.value for x in s.step_history)
)

for err in s.errors:
    st.warning(err, icon=":material/warning:")

checklist, letter, qa, risk = st.tabs(["Checklist", "Letter", "QA report", "Return risk"])

with checklist:
    if s.readiness is None:
        st.info("The case was not assessed.")
    else:
        for c in s.readiness.criteria:
            with st.container(border=True):
                st.markdown(
                    f"{STATUS_ICON[c.status]} **{c.criterion.value}**: {STATUS_TEXT[c.status]}"
                )
                st.markdown(c.rationale)
                for conflict in c.conflicts:
                    st.markdown(f":material/warning: Conflict: {conflict}")
                sources = [e.label() for e in c.evidence]
                clauses = [f"CRHP-RAD-014 §{x}" for x in c.policy_clauses]
                if sources or clauses:
                    st.caption("Sources: " + "; ".join([*sources, *clauses]))
        st.markdown("**Missing documents**")
        if s.readiness.missing_documents:
            for m in s.readiness.missing_documents:
                st.markdown(f"- {m.doc_type.value}: {m.reason} (§{m.policy_clause})")
        else:
            st.caption("None.")

with letter:
    if s.packet is None:
        st.info("No letter was drafted.")
    else:
        st.code(s.packet.letter_text, language=None, wrap_lines=True)
        if s.packet.attachments:
            st.caption("Attachments: " + ", ".join(s.packet.attachments))

with qa:
    report = s.packet.qa if s.packet else None
    if report is None:
        st.info("No QA report.")
    else:
        if report.passed:
            st.success(f"QA passed (attempt {report.attempt}).", icon=":material/verified:")
        else:
            st.error(f"QA failed (attempt {report.attempt}).", icon=":material/error:")
        for issue in report.issues:
            where = f"claim {issue.claim_index}: " if issue.claim_index is not None else ""
            st.markdown(f"- {where}{issue.problem}")

with risk:
    r = s.readiness.risk if s.readiness else None
    if r is None:
        st.info(
            "No return-risk score (the risk model is not installed or the case was not assessed)."
        )
    else:
        a, b = st.columns(2)
        a.metric("Probability the packet is returned", f"{r.probability:.0%}")
        b.metric("Risk", r.label)
        st.caption(f"Model: {r.model_name}. Advisory only; it does not change the route.")
        if r.top_factors:
            st.dataframe(
                [
                    {"feature": f.feature, "SHAP contribution": round(f.contribution, 4)}
                    for f in r.top_factors
                ],
                hide_index=True,
                alt="Top features behind the return-risk score; positive values raise the risk.",
            )

st.divider()
st.subheader("Questions")
for m in s.reviewer_chat:
    with st.chat_message("user" if m.role == "reviewer" else "assistant"):
        st.markdown(m.content)
        for citation in m.citations:
            st.caption(f":material/link: {citation}")
if waiting:
    with st.container(horizontal=True, vertical_alignment="bottom"):
        st.text_input("Ask about this case", key="question", placeholder="e.g. Why is C4 met?")
        st.button("Ask", key="ask", on_click=ask_question, icon=":material/send:")
    st.caption(
        "Answers use only the validated facts, results and policy; asking never changes the case."
    )
else:
    st.caption("Questions are possible while a run waits for review.")

st.divider()
st.subheader("Decision")
if waiting:
    st.text_input("Reviewer name", key="reviewer")
    st.text_area("Note (optional)", key="note")
    with st.container(horizontal=True):
        st.button(
            "Approve and save",
            key="approve",
            type="primary",
            icon=":material/check:",
            on_click=decide,
            args=(ApprovalDecision.APPROVED,),
        )
        st.button(
            "Request changes",
            key="changes",
            icon=":material/edit:",
            on_click=decide,
            args=(ApprovalDecision.CHANGES_REQUESTED,),
        )
        st.button(
            "Reject",
            key="reject",
            icon=":material/close:",
            on_click=decide,
            args=(ApprovalDecision.REJECTED,),
        )
elif s.approval.decision is ApprovalDecision.APPROVED:
    st.success(
        f"Approved by {s.approval.reviewer}. Saved to {view.saved_to}",
        icon=":material/task_alt:",
    )
elif s.approval.decision is ApprovalDecision.PENDING:
    st.warning("This run stopped before the approval step; nothing was saved.")
else:
    st.info(
        f"Decision: {s.approval.decision.value} by {s.approval.reviewer}"
        + (f" ({s.approval.note})" if s.approval.note else "")
        + ". Nothing was saved."
    )
