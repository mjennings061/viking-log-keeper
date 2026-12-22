"""dashboard.py - Streamlit app for displaying the stats dashboard.
"""

# Import modules.
import sys
import os
import subprocess
import threading
import streamlit as st
import pandas as pd
from pathlib import Path
from urllib.parse import urlparse
from pymongo.errors import ConfigurationError, ConnectionFailure

# Database is down or its address is wrong which is not the same as a bad password
DATABASE_DOWN = (ConfigurationError, ConnectionFailure)

# Ensure the src directory is in the sys.path.
src_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if src_path not in sys.path:
    sys.path.append(src_path)

# User defined modules.
from log_keeper.get_config import DbUser, Client, Database  # noqa: E402
from dashboard import logger    # noqa: E402
from dashboard.plots import (   # noqa: E402
    plot_duty_pie_chart,
    plot_launches_by_commander,
    plot_longest_flight_times,
    plot_monthly_launches,
    table_all_launches,
    quarterly_summary,
    show_logbook_helper,
    plot_firstlast_launch_table,
    launches_by_type_table,
    table_aircraft_weekly_summary,
    generate_aircraft_daily_summary,
    show_single_metrics,
    show_logo,
    show_login_hero,
    show_dashboard_header,
    aircraft_flown_per_day,
    launches_daily_summary,
    table_gifs_per_date,
    plot_gif_bar_chart,
    table_aircraft_totals,
    table_gur_summary,
    table_solo_dual_summary,
    ops_form_helper,
)
from dashboard.weather import weather_page  # noqa: E402
from dashboard.roster import roster_page  # noqa: E402
from dashboard.roster_api import RosterError, call, roster_config  # noqa: E402
from dashboard.roster_signin import ROSTER_COOKIE, sign_out  # noqa: E402
from dashboard.utils import (   # noqa: E402
    LOGO_PATH,
    upload_log_sheets,
    date_filter,
    get_prefilled_log_sheet,
    update_template_from_upload,
    trainee_names,
    trainee_launches,
)
from dashboard.session import (   # noqa: E402
    COOKIE_ATTRS,
    COOKIE_NAME,
    clear_auth_cookie,
    cookie_expiry,
    decrypt_credentials,
    decrypt_value,
    encrypt_credentials,
    get_cookie_manager,
    persistence_available,
)

# Per-user cached data that must not leak from one login to the next.
_USER_DATA_KEYS = (
    "db_name",
    "log_sheet_db",
    "df",
    "aircraft_df",
    "cgs_df",
    "cgs_match_count",
    "weather",
    # Roster sign-in; the remembered-device cookie signs them back in.
    "roster_token",
    "roster_me",
    "roster_checked",
    "roster_layout",
    "roster_step", "roster_nonce", "roster_person",
    # The "Signed out" toast from logout is not for the next person.
    "roster_flash",
    # The next person gets to pick their own dates
    "filter_quarter", "main_filter_filter_radio",
    "main_filter_date_range", "main_filter_financial_year",
)


def get_launches_for_dashboard(db: Database) -> pd.DataFrame:
    """Get the launches from the database. Store in session state.

    Args:
        db (Database): The VGS database class.

    Returns:
        pd.DataFrame: The launches DataFrame."""
    # Fetch data from MongoDB
    st.session_state['df'] = db.get_launches_dataframe()

    # Ensure the data is not empty by preallocating the DataFrame.
    if st.session_state['df'].empty:
        # Make a dictionary of one row to display the columns.
        st.session_state['df'] = db.dummy_launches_dataframe()
        logger.error("No data found in the database, using dummy data.")
        st.error("No data found in the database, using dummy data.")
    return st.session_state['df']


def get_aircraft_for_dashboard(db: Database) -> pd.DataFrame:
    """Fetch the aircraft data from the database.

    Args:
        db (Database): The VGS database class.

    Returns:
        pd.DataFrame: The aircraft DataFrame."""
    # Fetch data from MongoDB.
    st.session_state['aircraft_df'] = db.get_aircraft_info()

    # Ensure the data is not empty by preallocating the DataFrame.
    if st.session_state['aircraft_df'].empty:
        # Make a dictionary of one row to display the columns.
        st.session_state['aircraft_df'] = db.dummy_aircraft_info_dataframe()
        logger.error("No AC data found in the database, using dummy data.")
        st.error("No aircraft data found in the database, using dummy data.")
    return st.session_state['aircraft_df']


def get_personal_df(filtered_df: pd.DataFrame, client: Client) -> pd.DataFrame:
    """Combine launches from CGS if any VGS Aircraft Commanders appear
    in CGS data."""

    if filtered_df.empty:
        return filtered_df

    # Extract all unique AircraftCommanders from VGS data
    df = st.session_state['df']
    ac_names = (
        df["AircraftCommander"]
        .unique()
    )

    # ✅ Initialize if not already set
    if "cgs_match_count" not in st.session_state:
        st.session_state["cgs_match_count"] = {}

    # Reset CGS match count
    st.session_state["cgs_match_count"].clear()

    if "cgs" in client.available_databases:
        try:
            # Fetched once per login, not on every rerun.
            if "cgs_df" not in st.session_state:
                cgs_db = Database(client, "cgs")
                st.session_state["cgs_df"] = cgs_db.get_launches_dataframe()
            cgs_df = st.session_state["cgs_df"]

            # Filter CGS where either role matches any AircraftCommander
            cgs_user_df = cgs_df[
                cgs_df["AircraftCommander"].isin(ac_names) |
                cgs_df["SecondPilot"].isin(ac_names)
            ]

            # Count matches per name
            for name in ac_names:
                count = cgs_user_df[
                    (cgs_user_df["AircraftCommander"] == name) |
                    (cgs_user_df["SecondPilot"] == name)
                ].shape[0]
                st.session_state["cgs_match_count"][name] = count

            if not cgs_user_df.empty:
                return pd.concat([filtered_df, cgs_user_df], ignore_index=True)
        except Exception:
            st.error("Failed to pull or filter CGS launches.")

    return filtered_df


def _wake_roster(squadron: str) -> None:
    """Wake the roster API so the Roster page opens fast.

    Args:
        squadron (str): Database name of the squadron."""
    try:
        call(squadron, "GET", "/health")
    except RosterError:
        logger.exception("Roster API did not wake.")


def refresh_data():
    """Refresh the data in the session state."""
    logger.info("Refreshing data.")
    db = st.session_state["log_sheet_db"]
    st.session_state['df'] = get_launches_for_dashboard(db)
    st.session_state['aircraft_df'] = get_aircraft_for_dashboard(db)
    # Dropped so get_personal_df fetches fresh CGS launches next.
    st.session_state.pop("cgs_df", None)
    st.toast("Data Refreshed!", icon="✅")


def show_log_sheets_page(db: Database, aircraft_df: pd.DataFrame, redirect_page):
    """Render Log Sheets page: pre-filled download, template update and sheet upload.

    Args:
        db (Database): The VGS database class.
        aircraft_df (pd.DataFrame): Aircraft info for the brought-forward
            lookup and the aircraft drop-down.
        redirect_page (st.Page): Page to switch to after a successful upload."""
    # Download a pre-filled 2965B for a chosen aircraft.
    st.subheader("⬇️ Download pre-filled log sheet")
    if not aircraft_df.empty:
        # Only offer the most recently flown aircraft.
        recent = (
            aircraft_df.dropna(subset=["Date", "Aircraft"])
            .sort_values("Date", ascending=False)
            .drop_duplicates("Aircraft")
        )
        known_aircraft = sorted(recent["Aircraft"].head(6))
    else:
        known_aircraft = []
    chosen = st.selectbox(
        "Aircraft",
        known_aircraft,
        index=None,
        accept_new_options=True,
        placeholder="Select or type an aircraft, e.g. ZE683",
        key="prefill_aircraft",
        help="Pick a known aircraft or type a new tail number.",
    )
    if chosen:
        result = get_prefilled_log_sheet(
            db, chosen.strip().upper(), aircraft_df)
        if result:
            data, filename = result
            st.download_button(
                "Download pre-filled log sheet",
                data=data,
                file_name=filename,
                mime="application/vnd.openxmlformats-officedocument."
                     "spreadsheetml.sheet",
                key="download_prefilled",
            )

    # Replace the stored template (holds squadron-specific INPUT_DATA).
    with st.expander("⚙️ Update log sheet template"):
        template_file = st.file_uploader(
            "Upload a new 2965B template (.xltx/.xlsx) with the "
            "INPUT_DATA sheet filled in.",
            type=["xltx", "xlsx"],
            key="template_upload",
        )
        if template_file and st.button("Store template", key="store_template"):
            update_template_from_upload(db, template_file)

    st.divider()

    # Upload completed log sheets.
    st.subheader("⬆️ Upload completed log sheets")
    files = st.file_uploader(
        "Upload log sheets below. Existing files will be updated.",
        type=["xlsx"],
        accept_multiple_files=True,
        key="upload_log_sheets",
        on_change=None,
        help="Upload the log sheets to update the dashboard.",
    )

    if files:
        # Upload the log sheets and refresh data.
        success = upload_log_sheets(files)
        refresh_data()
        # Jump to the stats page on a successful upload.
        if success:
            st.switch_page(redirect_page)


def show_data_dashboard(db: Database, cookie_manager):
    """Display the dashboard.

    Args:
        db (Database): Database class for the VGS.
        cookie_manager: The cookie manager component, for the roster sign-in."""
    # Set the page title.
    logger.info("Displaying %s dashboard.", db.database_name)
    vgs = db.database_name.upper()
    show_dashboard_header(LOGO_PATH, f"{vgs} Dashboard")

    # Get dataframe of launches and aircraft info.
    if "df" not in st.session_state:
        logger.debug("Fetching launches for dashboard.")
        # Once per login: wake the roster API now to warm it up.
        if roster_config(db.database_name):
            threading.Thread(
                target=_wake_roster, args=(db.database_name,), daemon=True
            ).start()
        st.session_state['df'] = get_launches_for_dashboard(db)

    if "aircraft_df" not in st.session_state:
        logger.debug("Fetching aircraft info for dashboard.")
        st.session_state['aircraft_df'] = get_aircraft_for_dashboard(db)

    # Get the data from the session state.
    df = st.session_state['df']
    aircraft_df = st.session_state['aircraft_df']

    # Setup sidebar filters.
    st.sidebar.markdown("# Dashboard Filters")

    # Filter by AircraftCommander.
    commander = st.sidebar.selectbox(
        "Filter by Pilot",
        sorted(df["AircraftCommander"].unique()),
        index=None,
        help="Select the pilot to filter by.",
        placeholder="All",
        key="filter_commander"
    )

    # Create a list of quarters from the data.
    quarters = df["Date"].dt.to_period("Q").unique()

    # Filter by quarter.
    st.sidebar.markdown("## Quarterly Summary")
    quarter = st.sidebar.selectbox(
        "Select Quarter",
        quarters,
        index=None,
        help="Select the quarter to display.",
        bind="query-params",
        key="filter_quarter"
    )

    # Add a date filter to the sidebar (this will apply to both DataFrames)
    filtered_df = date_filter(df, key="main_filter")

    # Pages are callables sharing the filter state computed above.
    def statistics_page():
        """Render the Statistics page."""
        # Combine CGS launches if the user flew there; only this page uses them.
        personal_df = get_personal_df(filtered_df, st.session_state["client"])

        # Refresh data button.
        if st.button("🔃 Refresh Data", key="refresh"):
            refresh_data()

        # Display metrics for financial year.
        show_single_metrics(filtered_df)

        left, right = st.columns(2, gap="medium")
        with left:
            # Plot the number of launches by unique AircraftCommander.
            plot_launches_by_commander(filtered_df)
        with right:
            # Plot the ten unique longest flight times
            plot_longest_flight_times(filtered_df)
            # Plot the pie chart to show launches per duty
            plot_duty_pie_chart(filtered_df)

        # Plot the number of launches per month
        plot_monthly_launches(filtered_df)

        # Plot number of GIFs flown.
        plot_gif_bar_chart(filtered_df)

        # Logbook helper by AircraftCommander.
        show_logbook_helper(personal_df, commander)
        # Show CGS match info if applicable
        if (
            commander
            and "cgs_match_count" in st.session_state
            and commander in st.session_state["cgs_match_count"]
        ):
            match_count = st.session_state["cgs_match_count"][commander]
            if match_count > 0:
                st.info(f"CGS launches for {commander}: {match_count}")

        # Show solo/dual launch summary for selected pilot
        table_solo_dual_summary(personal_df, commander)

        # Filter the data by the selected quarter.
        if quarter and commander:
            quarter_personal_df = get_personal_df(
                filtered_df=df,
                client=st.session_state["client"]
            )
            quarterly_summary(quarter_personal_df, commander, quarter)

    def all_data_page():
        """Render the All Data page."""
        # Plot all launches. Filter by AircraftCommander and date if
        # selected.
        if commander:
            commander_df = filtered_df[
                filtered_df['AircraftCommander'] == commander
            ]
        else:
            commander_df = filtered_df

        # Your trainee stays chosen when you change the dates
        trainee = st.sidebar.selectbox(
            "Filter by Trainee",
            trainee_names(df),
            index=None,
            help="Cadets who've flown G/S, AGT, SCT or PAX. GIF flights don't count.",
            placeholder="All",
            key="filter_trainee",
        )
        if trainee:
            commander_df = trainee_launches(commander_df, trainee)
        table_all_launches(commander_df)

    def stats_gur_page():
        """Render the Stats & GUR Helper page."""
        # Show statistics and glider utilisation return helpers.
        # Stats helpers.
        st.header("Stats Helpers")

        # Stats return - summarise the last flying day by default.
        ops_form_helper(df)

        # Hide the detailed tables behind a toggle.
        if st.toggle("Show more stats", key="more_stats_shown"):
            left, right = st.columns(2, gap="medium")
            with left:
                # Show the first and last launch time table.
                plot_firstlast_launch_table(filtered_df)
                # Show number of GIFs flown by day.
                table_gifs_per_date(filtered_df)
            with right:
                # Show launches by sortie type.
                launches_by_type_table(filtered_df)

        # GUR helpers.
        st.divider()
        st.header("GUR Helpers")
        table_gur_summary(aircraft_df, df)
        left, right = st.columns(2, gap="medium")
        with left:
            table_aircraft_totals(aircraft_df)
            table_aircraft_weekly_summary(filtered_df)
            aircraft_flown_per_day(filtered_df)
        with right:
            generate_aircraft_daily_summary(filtered_df)
            launches_daily_summary(filtered_df)

    def log_sheets_page():
        """Render the Log Sheets page."""
        show_log_sheets_page(db, aircraft_df, gur)

    def weather_view():
        """Render the Weather page."""
        weather_page(db, filtered_df)

    def roster_view():
        """Render the Roster page."""
        roster_page(db.database_name, cookie_manager)

    # Build page objects; title required for callables, emojis kept as icons.
    # Distinct callables (not lambdas) give each page a unique URL pathname.
    stats = st.Page(statistics_page, title="Statistics", icon="📈",
                    default=True)
    gur = st.Page(stats_gur_page, title="Stats & GUR Helper", icon="🧮")
    logs = st.Page(log_sheets_page, title="Log Sheets", icon="📁")
    weather = st.Page(weather_view, title="Weather", icon="⛅")
    all_data = st.Page(all_data_page, title="All Data", icon="🌍")

    # Sidebar nav; order preserved from the old selectbox.
    pages = [stats, logs, gur, weather, all_data]

    # Roster only exists for a squadron with an API in secrets; no entry, no page.
    if roster_config(db.database_name):
        pages.append(st.Page(roster_view, title="Roster", icon="📅"))

    # Re-saved every run, or Streamlit drops the layout while another page is open.
    if "roster_layout" in st.session_state:
        st.session_state["roster_layout"] = st.session_state["roster_layout"]
    nav = st.navigation(pages)
    _restore_requested_page(nav, pages)
    nav.run()


def _show_database_down(error: Exception) -> None:
    """Tell the user the database can't be reached, and log why.

    Args:
        error (Exception): What pymongo raised."""
    logger.error("Could not reach the database: %s", error)
    st.error("Can't reach the database. Try again shortly.")


def login(username: str, password: str):
    """Login to the dashboard.

    Args:
        username (str): The VGS username.
        password (str): The VGS password."""
    try:
        # Create the DB user.
        db_user = DbUser(
            username=username,
            password=password,
            uri=st.secrets["MONGO_URI"],
        )
    except ValueError as e:
        # Handle where username or password is empty.
        st.error(str(e))
        return

    # Validate the password.
    try:
        client = Client(db_user)
        logged_in = client.log_in()
    except DATABASE_DOWN as exc:
        _show_database_down(exc)
        return
    if logged_in:
        # User is authenticated remove the form.
        # Clear any prior user's cached data before starting the new session.
        _clear_user_data()
        st.session_state["authenticated"] = True
        st.session_state["client"] = client
        # Stash the encrypted credentials. main() writes the cookie on the next
        # (completing) run - setting it here then immediately calling st.rerun()
        # drops it, because the set-component never gets to render.
        st.session_state["_auth_token"] = encrypt_credentials(username, password)
        # A fresh login cancels any pending logout from earlier this session.
        st.session_state.pop("_logging_out", None)
        st.toast("Login successful")
        st.rerun()
    else:
        st.error("Invalid Password")


def restore_session(cookie_manager):
    """Restore a login from the auth cookie after a page refresh.

    Args:
        cookie_manager: The cookie manager component."""
    # Nothing to do if already authenticated this session.
    if st.session_state.get("authenticated"):
        return

    # No COOKIE_SECRET: there is never a cookie to restore. Skip the settle
    # rerun entirely and behave exactly like the pre-persistence app.
    if not persistence_available():
        return

    # A logout is pending or done this session: never restore from the cookie.
    # _process_logout() owns deleting it; we must not race that by re-reading.
    if st.session_state.get("_logging_out"):
        return

    # The cookie iframe reports nothing on the first Cloud run; give it one
    # rerun to deliver cookies before falling through to the login form.
    cookies = cookie_manager.get_all()
    if not cookies and not st.session_state.get("_cookies_settled"):
        st.session_state["_cookies_settled"] = True
        st.rerun()

    token = cookie_manager.get(COOKIE_NAME)
    credentials = decrypt_credentials(token) if token else None
    if not credentials:
        return

    username, password = credentials
    try:
        client = Client(DbUser(
            username=username,
            password=password,
            uri=st.secrets["MONGO_URI"],
        ))
        logged_in = client.log_in()
    except ValueError:
        client, logged_in = None, False
    except DATABASE_DOWN as exc:
        # Keep the cookie so they're still signed in once it's back
        _show_database_down(exc)
        # No point showing the sign-in form while it's down
        st.button("Try again")
        st.stop()

    if logged_in:
        st.session_state["authenticated"] = True
        st.session_state["client"] = client
        st.session_state["_auth_token"] = token
        logger.info("Restored session for %s from cookie.", username)
    else:
        # Stale or invalid cookie - drop the connection and clear the cookie.
        if client:
            client.close()
        clear_auth_cookie(cookie_manager, key="del_stale")


def authenticate():
    """Prompt and authenticate."""
    # Add auth to session state.
    if "authenticated" not in st.session_state:
        st.session_state["authenticated"] = False

    if st.session_state["authenticated"]:
        return

    # Login screen only: full-size branding above the form.
    show_login_hero(LOGO_PATH)

    # Login form.
    with st.form(key="login_form"):
        st.text_input("Username", help="VGS e.g. '661vgs'", key="username")
        password_value = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Enter")

        if submitted:
            # Pass the password value directly from the variable
            login(
                username=st.session_state["username"],
                password=password_value,
            )


def _persist_cookie(cookie_manager):
    """Write the auth cookie once the login has settled.

    Args:
        cookie_manager: The cookie manager component."""
    token = st.session_state.get("_auth_token")
    if not token:
        return
    # Already stored - nothing to do.
    if cookie_manager.get(COOKIE_NAME) == token:
        return
    cookie_manager.set(
        COOKIE_NAME,
        token,
        key="set_auth",
        expires_at=cookie_expiry(),
        **COOKIE_ATTRS,  # lax + secure; see session.COOKIE_ATTRS for why.
    )


def _clear_user_data():
    """Drop the previous user's cached data so it can't leak into a new login."""
    for key in _USER_DATA_KEYS:
        st.session_state.pop(key, None)


def _process_logout(cookie_manager):
    """Delete the auth cookie on a completing run while a logout is pending."""
    if not st.session_state.get("_logging_out"):
        return
    # Overwrite the cookie expired on this completing run.
    clear_auth_cookie(cookie_manager, key="del_logout")
    # Keep _logging_out set so restore stays suppressed until login or reload.
    for key in ("authenticated", "client", "_auth_token"):
        st.session_state.pop(key, None)
    _clear_user_data()


def _logout_button(cookie_manager):
    """Render a logout button pinned to the bottom of the sidebar."""
    st.sidebar.divider()
    if st.sidebar.button("🚪 Log out", use_container_width=True, key="logout"):
        # End the roster session too, or its cookie signs the next login in as them.
        token = st.session_state.get("roster_token") or decrypt_value(
            cookie_manager.get(ROSTER_COOKIE) or ""
        )
        if token and st.session_state.get("db_name"):
            st.session_state["roster_token"] = token
            sign_out(st.session_state["db_name"])
        # _process_logout() does the work next run, on a completing run.
        st.session_state["_logging_out"] = True
        st.rerun()


def set_db():
    """Set the database to use. Called when the user selects a database."""
    # A stale on_change can fire with db_name reset to None; ignore it.
    if not st.session_state.get("db_name"):
        return

    # Get the previous database name.
    if "log_sheet_db" in st.session_state:
        previous_db_name = st.session_state['log_sheet_db'].database_name
    else:
        previous_db_name = st.session_state['db_name']

    # Set the database to use.
    st.session_state["log_sheet_db"] = Database(
        client=st.session_state["client"],
        database_name=st.session_state["db_name"]
    )

    # Check if the selected DB name is different from the current one.
    if st.session_state['db_name'] != previous_db_name:
        # Refresh the data.
        refresh_data()


def choose_db(client: Client) -> Database:
    """Choose the database to use.

    Args:
        client (Client): The client object."""
    # If more than one database is available, display a select box.
    if all(db == client.db_user.username for db in client.available_databases):
        # Use the default database.
        st.session_state["db_name"] = client.default_database
        set_db()
    elif set(client.available_databases) == {client.db_user.username, "cgs"}:
        st.session_state["db_name"] = client.default_database
        set_db()
    else:
        # Display a select box to choose the database.
        st.selectbox(
            "Select the database to use:",
            client.available_databases,
            index=None,
            help="Select the database to use.",
            key="db_name",
            on_change=set_db
        )


def configure_app(LOGO_PATH: Path):
    """Configure the Streamlit app.

    Args:
        LOGO_PATH (Path): The path to the logo."""
    # Set the page title.
    st.set_page_config(
        page_title="VGS Dashboard",
        page_icon=str(LOGO_PATH),
        layout="centered",
        initial_sidebar_state="auto",
        menu_items={
            "Report a Bug": (
                "https://github.com/mjennings061/viking-log-keeper/"
                "issues/new?template=BLANK_ISSUE"
            ),
            "About": (
                "https://github.com/mjennings061/viking-log-keeper"
            )
        }
    )


def _capture_requested_page():
    """Stash a deep-link page path before the login gate discards it."""
    if "_requested_page" in st.session_state:
        return
    st.session_state["_requested_page"] = (
        urlparse(st.context.url).path.rstrip("/").rsplit("/", 1)[-1]
    )


def _restore_requested_page(nav, pages):
    """Switch to a deep link captured before login; consumed once."""
    requested = st.session_state.pop("_requested_page", None)
    if not requested:
        return
    target = next((p for p in pages if p.url_path == requested), None)
    if target and target.url_path != nav.url_path:
        st.switch_page(target)


def main():
    """Main Streamlit App Code."""
    # Confiure the Streamlit app.
    configure_app(LOGO_PATH)
    show_logo(LOGO_PATH)
    # Pause the page if nobody is using it because leaving it open costs money
    st.html(Path(__file__).with_name("idle.html"), unsafe_allow_javascript=True)

    # Deep links are lost during the login reruns unless captured now.
    _capture_requested_page()

    # Cookie manager used to persist the login across page refreshes.
    # Invariant: at most ONE cookie write (set/clear) per completing run - a
    # second write in the same run never renders and silently no-ops.
    cookie_manager = get_cookie_manager()

    # Warn once if persistence is unconfigured - the usual cause of logins not
    # surviving a refresh on Streamlit Cloud (COOKIE_SECRET missing from secrets).
    if not persistence_available() and not st.session_state.get("_warned_no_persist"):
        logger.warning(
            "COOKIE_SECRET is not set - login persistence is disabled. "
            "Add it under Settings -> Secrets to keep users logged in."
        )
        st.session_state["_warned_no_persist"] = True

    # Finish any pending logout before reading the cookie for restore.
    _process_logout(cookie_manager)

    # Restore a previous login from the encrypted auth cookie if present
    restore_session(cookie_manager)

    # Authenticate the user.
    authenticate()

    # User is authenticated display the dashboard.
    if st.session_state["authenticated"]:
        # Persist the login cookie now that we are on a run that completes.
        _persist_cookie(cookie_manager)
        try:
            # Choose the database to use.
            choose_db(client=st.session_state["client"])

            if "log_sheet_db" in st.session_state:
                # Display dashboard.
                show_data_dashboard(
                    st.session_state["log_sheet_db"], cookie_manager
                )
        except Exception:  # pylint: disable=broad-except
            logger.error("Failed to display dashboard.", exc_info=True)
            st.error("Failed to display dashboard.")

            # Clear the session state.
            st.session_state.clear()
            # Drop the cookie next run so a persisted login can't re-restore.
            st.session_state["_logging_out"] = True
            st.rerun()

        # Logout control, pinned to the bottom of the sidebar. Only shown if we
        # did not just clear the session due to an error above.
        if st.session_state.get("authenticated"):
            _logout_button(cookie_manager)


def display_dashboard():
    """Run the Streamlit app."""
    logger.info("Running Streamlit app.")
    app_path = Path(__file__).with_name("app.py")
    subprocess.run(["streamlit", "run", str(app_path)], check=True)


if __name__ == '__main__':
    main()
