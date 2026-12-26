"""Streamlit page: update Myportfolio from the Trading 212 API.

Step 1 "Check Trading 212" reads both T212 accounts and the sheet and shows what
would change. Step 2 "Write to the sheet" applies it. New positions, closed
positions and sales missing from the Sold section are listed for you (or Claude)
to handle; they are never written automatically.
"""
import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials

import t212_api

st.set_page_config(page_title="T212 update", page_icon=":arrows_counterclockwise:", layout="wide")
st.title("Trading 212 update")
st.caption("Reads both Trading 212 accounts through the API. Nothing is written until you click "
           "'Write to the sheet'.")


@st.cache_resource
def workbook():
    info = dict(st.secrets["gcp_service_account"])
    sheet_id = info.pop("sheet_id")
    creds = Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    return gspread.authorize(creds).open_by_key(sheet_id)


def table(rows, cols):
    df = pd.DataFrame(rows)[cols]
    return df.astype(object).where(df.notna(), "")


if st.button("Check Trading 212"):
    with st.spinner("Reading the API and the sheet (this takes about half a minute)..."):
        try:
            st.session_state["plan"] = t212_api.plan(workbook())
        except t212_api.ApiError as e:
            st.session_state.pop("plan", None)
            st.error(str(e))

p = st.session_state.get("plan")
if p:
    if p["notices"]:
        st.subheader("For you to handle in Holdings")
        for n in p["notices"]:
            st.warning(n)
    for r in p["review"]:
        st.info(r)

    st.subheader("Holdings: cash")
    st.dataframe(table([dict(Account=c["account"], Row=c["row"], Now=c["old"], New=c["new"])
                        for c in p["cash"]], ["Account", "Row", "Now", "New"]), hide_index=True)

    st.subheader("Holdings: units changed")
    if p["units"]:
        st.dataframe(table([dict(Account=u["account"], Ticker=u["ticker"], Row=u["row"], Now=u["old"],
                                 New=u["new"], **{"Avg price (D)": u["d"]}) for u in p["units"]],
                           ["Account", "Ticker", "Row", "Now", "New", "Avg price (D)"]), hide_index=True)
    else:
        st.write("No changes.")

    st.subheader("Transactions: new rows")
    if p["new"]:
        st.dataframe(table(p["new"], ["Date", "Account", "Type", "Ticker", "Units", "Amount £", "ID"]),
                     hide_index=True)
    else:
        st.write("Nothing new.")
    for u in p["updates"]:
        st.write(f"Interest {u['ID']}: £{u['old Amount £']:.2f} -> £{u['Amount £']:.2f}")
    for c in p["conflicts"]:
        st.warning(f"Interest {c['ID']} not updated: the sheet has £{c['old Amount £']:.2f} "
                   f"({c['old range']}), the API gives £{c['Amount £']:.2f}.")
    st.caption(f"{p['dup']} items from the API are already on the sheet.")

    nothing = not (p["new"] or p["updates"] or p["cash"] or p["units"])
    if st.button("Write to the sheet", type="primary", disabled=nothing):
        with st.spinner("Writing..."):
            message = t212_api.apply(p)
        st.session_state.pop("plan")
        st.success(message + " Click 'Check Trading 212' again to confirm nothing is left.")
