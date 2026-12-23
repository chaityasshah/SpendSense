"""Local-only Streamlit workflow. Draft lifetime ends on navigation."""

import base64
import hashlib
from io import BytesIO

import streamlit as st

from . import classify, ledger, receipts, workspace
from .imports import _money
from .views import money


def clear(state):
    state.pop("ocr_result", None)
    state.scan_number = state.get("scan_number", 0) + 1


def receipt_form(lines, book, key):
    draft = receipts.extract(lines)
    merchant = st.text_input(
        "Receipt merchant", value=draft.merchant, key=key + "merchant", max_chars=256
    ).strip()
    when = st.text_input(
        "Receipt date (YYYY-MM-DD)", value=draft.date, key=key + "date"
    )
    value = st.text_input(
        "Final total including tax and tip",
        value=f"{draft.amount / 100:.2f}" if draft.amount else "",
        key=key + "total",
    )
    currency = st.text_input("Currency", value=draft.currency, key=key + "currency")
    try:
        amount, sign = _money(value.strip())
        workspace.day(when)
        if currency.strip().upper() != "INR" or not merchant or amount <= 0 or sign < 0:
            raise ValueError
    except (ValueError, OverflowError):
        st.warning(
            "Check the merchant, ISO date, positive total and currency. INR receipts only."
        )
        return None
    warning = receipts.total_warning(lines, amount)
    if warning:
        st.warning(warning)
        if not st.checkbox(
            "I checked the difference against the printed total",
            key=key + "difference" + str(amount),
        ):
            return None
    corrected = receipts.Draft(merchant, when, amount, "INR")
    options = receipts.matches(book, corrected)
    uid = None
    category = "Other"
    if options:
        st.info(
            "Same amount within three days. Link a payment without adding spending. For a separate purchase, use manual cash entry."
        )
        rows = book.current.set_index("id")
        uid = st.radio(
            "Payment to link",
            options,
            index=None,
            format_func=lambda k: (
                f"{rows.loc[k, 'date']:%d %b %Y} · {rows.loc[k, 'merchant']} · {rows.loc[k, 'account']} · {money(amount / 100)} · {k[:6]}"
            ),
        )
        if not uid:
            return None
    else:
        st.caption(
            "No matching payment in this workspace. Add only a missing cash purchase. Import card or UPI history first for other receipts."
        )
        category = st.selectbox(
            "Receipt category", classify.CATEGORIES, index=len(classify.CATEGORIES) - 1
        )
    fingerprint = hashlib.sha256(repr((corrected, uid, category)).encode()).hexdigest()
    checked = st.checkbox(
        "I verified these details against the receipt", key=key + fingerprint
    )
    if st.button(
        "Link receipt" if uid else "Add confirmed cash purchase",
        disabled=not checked,
        type="primary",
    ):
        return receipts.confirm(book, corrected, category, uid, confirmed=checked)
    return None


def statement_form(scans, book, digest, model):
    frame = receipts.statement(scans)
    st.caption(
        "Check every row and sign. If a row is missing, cancel and export a CSV."
    )
    corrected = st.data_editor(frame, hide_index=True, key=digest + "grid")
    nickname = st.text_input("Funding account nickname")
    dayfirst = st.radio("Date order", ["Day first", "Month first"]) == "Day first"
    if not nickname.strip():
        return None
    raw, errors = ledger.parse_rows(
        corrected, ledger.suggest_mapping(corrected), nickname, digest, dayfirst
    )
    if errors or raw.empty:
        st.error("Correct every row before importing.")
        st.text("\n".join(errors[:10]))
        return None
    if any(row["statement"] == workspace.token(digest) for row in book.sources):
        st.info("Already imported. No changes made.")
        return None
    raw["statement"] = digest
    raw["incomplete"] = True
    st.write(
        f"{len(raw)} rows · Out {money(-raw.amount.clip(upper=0).sum() / 100)} · In {money(raw.amount.clip(lower=0).sum() / 100)}"
    )
    checked = st.checkbox(
        "I verified every page, account, date, INR amount and sign",
        key=hashlib.sha256(
            "".join(raw.id).encode()
            + raw.amount.values.tobytes()
            + raw.date.values.tobytes()
        ).hexdigest(),
    )
    if st.button("Append confirmed scan", disabled=not checked):
        return workspace.stage(book, raw, model())
    return None


def render(state, install, model):
    st.title("Scan receipts")
    st.caption(
        "Offline OCR · Drafts only · Photos and unlocked PDFs up to 5 MiB. Images are excluded from backups."
    )
    if state.mode != "Local":
        st.info("Saving starts a separate local workspace. Demo payments are excluded.")
    book = state.book if state.mode == "Local" else workspace.Book()
    kind = st.radio("Document", ["Receipt", "Scanned statement"], horizontal=True)
    if kind == "Scanned statement":
        st.caption(
            "Up to five pages. Each needs a Date Description Amount header and signed INR amounts, one payment per line."
        )
    file = st.file_uploader(
        "Upload scan",
        type=["png", "jpg", "jpeg", "pdf"],
        key=f"scan-{state.generation}-{state.get('scan_number', 0)}",
    )
    if file is None:
        state.pop("ocr_result", None)
        return
    if st.button("Discard scan"):
        clear(state)
        st.rerun()
    data = file.getvalue()
    digest = hashlib.sha256(data).hexdigest()
    turn = st.selectbox("Rotate clockwise", [0, 90, 180, 270])
    key = f"{digest}-{turn}-{kind}-{state.get('scan_number', 0)}"
    if state.get("ocr_result", (None,))[0] != key:
        state.pop("ocr_result", None)
    try:
        images = [im.rotate(-turn, expand=True) for im in receipts.pages(data)]
        if kind == "Receipt" and len(images) > 1:
            st.error("Use one receipt page at a time.")
            return
        left, right = st.columns(2)
        with left:
            page = st.selectbox("Preview page", list(range(1, len(images) + 1)))
            preview = images[page - 1].copy()
            preview.thumbnail((960, 1300))
            buf = BytesIO()
            preview.save(buf, format="JPEG", exif=b"")
            # Inline, re-encoded pixels avoid a shared Streamlit media URL.
            encoded = base64.b64encode(buf.getvalue()).decode("ascii")
            st.markdown(
                f'<img width="100%" alt="Scan preview" src="data:image/jpeg;base64,{encoded}">',
                unsafe_allow_html=True,
            )
        with right:
            if "ocr_result" not in state:
                if not st.button("Read locally", type="primary"):
                    return
                with st.spinner("Reading locally…"):
                    state.ocr_result = (key, receipts.scan(images))
            scans = state.ocr_result[1]
            result = (
                receipt_form(scans[0], book, key)
                if kind == "Receipt"
                else statement_form(scans, book, digest, model)
            )
            if result is not None:
                result.replay()
                clear(state)
                install(result, "Local", fresh=state.mode != "Local")
    except ImportError:
        st.error("Install requirements-ocr.txt locally before scanning.")
    except ValueError as exc:
        st.error(str(exc))
