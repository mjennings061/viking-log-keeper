"""idle_page.py - A small test page with things that should stop a pause."""

from pathlib import Path

import streamlit as st

IDLE_TIMER = Path(__file__).parents[1] / "src" / "dashboard" / "idle.html"
st.html(IDLE_TIMER, unsafe_allow_javascript=True)


@st.dialog("Edit")
def edit() -> None:
    """A pop-up with something to save."""
    st.button("Save", type="primary")


st.text_input("Comment")
st.date_input("Check by", key="yd_check_today")
if st.file_uploader("Log sheet"):
    st.button("Store template", key="store_template")
if st.button("Email code"):
    st.text_input("Code", key="roster_code")
if st.button("Edit"):
    edit()
with st.popover("Reject"):
    st.text_input("Reason")
