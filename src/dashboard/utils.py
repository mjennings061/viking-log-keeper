"""utils.py - Utility functions for the Streamlit app."""

import logging
import pandas as pd
from pathlib import Path
import streamlit as st
from typing import List, Sequence
from io import BytesIO
from datetime import date, timedelta, datetime

# User defined modules.
from log_keeper.ingest import ingest_log_sheet_from_upload, sanitise_log_sheets
from log_keeper.output import (
    update_launches_collection,
    update_aircraft_info,
    fill_log_sheet,
)

# Get the logger instance.
logger = logging.getLogger(__name__)

# Set global variables.
LOGO_PATH = Path(__file__).resolve().parent / "media/2fts-logo.png"


def is_streamlit_running() -> bool:
    """Check if Streamlit is running.

    Returns:
        bool: True if Streamlit is running, False otherwise.
    """
    try:
        import streamlit as st
        # Check if Streamlit is running by accessing a Streamlit attribute
        if hasattr(st, 'runtime') and st.runtime.exists():
            return True
        else:
            return False
    except ImportError:
        return False


def main():
    """Run utils as a Streamlit app e.g.
    python -m streamlit run src/dashboard/utils.py"""
    # Create a Streamlit app.
    import streamlit as st
    st.title("Streamlit App")

    # Check if Streamlit is running.
    if is_streamlit_running():
        logger.info("Streamlit is running.")
        st.write("Streamlit is running.")
    else:
        logger.info("Streamlit is not running.")
        st.write("Streamlit is not running.")


def get_financial_year(df) -> int:
    """Get the financial year from the last df entry.

    Args:
        df (pd.DataFrame): The DataFrame to get the financial year from.

    Returns:
        int: The financial year"""
    # Check if the DataFrame is empty.
    if df.empty:
        return datetime.now().year

    # Get the last date in the DataFrame
    last_date = df['Date'].iloc[0]
    # Get the year from the last date
    if last_date.month >= 4:
        return last_date.year
    else:
        return last_date.year - 1


def filter_by_financial_year(df, year):
    """Filter DataFrame by financial year.

    Args:
        df (pd.DataFrame): The DataFrame to filter.
        year (int): The year to filter by.

    Returns:
        pd.DataFrame: The filtered DataFrame"""
    start_date = pd.Timestamp(year, 4, 1)  # Assuming FY starts from April 1st
    end_date = pd.Timestamp(year + 1, 3, 31)  # Assuming FY ends on March 31st
    filtered_df = df[
        (df['Date'] >= start_date) & (df['Date'] <= end_date)
    ].reset_index(drop=True)
    return filtered_df


def total_launches_for_financial_year(df, year) -> int:
    """Calculate total launches for a given financial year.

    Args:
        df (pd.DataFrame): The DataFrame to filter.
        year (int): The year to filter by.

    Returns:
        int: The total number of launches for the financial year"""
    filtered_df = filter_by_financial_year(df, year)
    return filtered_df.shape[0]  # Count number of rows (launches)


def delta_launches_previous_day(df) -> int:
    """Calculate the number of launches in the last day.

    Args:
        df (pd.DataFrame): The DataFrame to filter.

    Returns:
        int: The difference in launches between the last day"""
    # Check if the DataFrame is empty.
    if df.empty:
        return 0

    # Check if there are at least two dates in the DataFrame.
    if df['Date'].nunique() < 1:
        return 0

    # Sort the DataFrame by date and find numel of the last date.
    dates = df['Date'].sort_values(ascending=False).reset_index(drop=True)
    last_date = dates[0]
    last_date_df = dates[dates == last_date]
    delta = last_date_df.size
    return delta


def validate_log_sheet(file: BytesIO) -> bool:
    """Validate the log sheet file.

    Args:
        file (BytesIO): The log sheet file to validate.

    Returns:
        bool: True if the log sheet is valid, False otherwise."""
    # Contants.
    TEMPLATE_LOG_SHEET = "2965B_YYMMDD_ZEXXX.xlsx"
    MAX_FILE_SIZE = 1 * 1024 * 1024  # 1 MB

    # Validate the file is an Excel file.
    if not file.name.endswith(".xlsx"):
        error_msg = f"Invalid file: {file.name}"
        st.warning(error_msg)
        logger.warning(error_msg)
        return False

    # Check for the template log sheet.
    if file.name == TEMPLATE_LOG_SHEET:
        error_msg = "Template log sheet detected."
        st.warning(error_msg)
        logger.warning(error_msg)
        return False

    # Check file size.
    if file.size > MAX_FILE_SIZE:
        error_msg = f"File size too large: {file.size} bytes."
        st.warning(error_msg)
        logger.warning(error_msg)
        return False

    # Checks pass.
    return True


def upload_log_sheets(files: Sequence[BytesIO]) -> bool:
    """Upload multiple log sheets to the database.

    Args:
        files (Sequence[BytesIO]): The log sheet files to upload.

    Returns:
        bool: True if the upload to the database succeeded, False otherwise."""
    # Output preallocated list.
    log_sheet_list = []
    aircraft_info_list = []

    # Progress bar.
    n_files = len(files)
    logger.info("Processing %d log sheets...", int(n_files))
    st.toast(f"Processing {n_files} Log Sheets...", icon="⏳")
    progress_bar = st.progress(0, f"Uploading 0/{n_files}")

    for index, file in enumerate(files):
        # Update the progress bar.
        progress_bar.progress((index + 1) / n_files,
                              text=f"Uploading {index + 1}/{n_files}")

        # Validate the file is an Excel file.
        if not validate_log_sheet(file):
            continue

        try:
            # Read the log sheet to a DataFrame.
            sheet_df, aircraft_info = ingest_log_sheet_from_upload(file)

            # Append log sheets to a list of dataframes.
            log_sheet_list.append(sheet_df)
            aircraft_info_list.append(aircraft_info)
        except Exception:  # pylint
            warning_msg = f"Log sheet invalid: {file.name}"
            st.warning(warning_msg)
            logger.warning(warning_msg)

    # Update GUI elements.
    progress_bar.empty()

    # Process the uploaded log sheets.
    with st.status("Uploading to Database...", expanded=True) as status_text:

        # Concatenate the log sheets.
        st.write("Concatenating log sheets...")
        log_sheet_df = pd.concat(log_sheet_list, ignore_index=True)
        aircraft_info_df = pd.concat(aircraft_info_list, ignore_index=True)

        # Sanitise the log sheets.
        st.write("Sanitising log sheets...")
        collated_df = sanitise_log_sheets(log_sheet_df)

        try:
            # Upload the log sheets to the database.
            st.write("Uploading to DB...")
            update_launches_collection(
                launches_df=collated_df,
                db=st.session_state["log_sheet_db"]
            )
            update_aircraft_info(
                aircraft_info=aircraft_info_df,
                db=st.session_state["log_sheet_db"]
            )
            status_text.update(label="Log Sheets Uploaded!",
                               state="complete", expanded=False)

            # Display a success message.
            logger.info("Done uploading log sheets.")
            st.toast("Log Sheets Uploaded!", icon="✅")
            return True
        except Exception:  # pylint: disable=broad-except
            # Log the error.
            logger.error("Failed to upload log sheets.", exc_info=True)
            st.error("Failed to upload log sheets.")
            status_text.update(label="Failed to upload log sheets.",
                               state="error", expanded=True)
            return False


def get_prefilled_log_sheet(db, aircraft: str, aircraft_df: pd.DataFrame):
    """Build a pre-filled 2965B log sheet for an aircraft.

    Args:
        db (Database): The VGS database.
        aircraft (str): Aircraft number, e.g. "ZE683".
        aircraft_df (pd.DataFrame): Aircraft info (already in session state).

    Returns:
        tuple[bytes, str] | None: (file bytes, filename), or None if no template
        is stored."""
    template = db.get_template()
    if not template:
        st.warning("No log sheet template stored yet. Use 'Update log sheet "
                   "template' below to add one.")
        return None

    # Most recent brought-forward totals for this aircraft, if it has any.
    launches_bf = hours_bf = None
    if not aircraft_df.empty:
        rows = aircraft_df[aircraft_df["Aircraft"] == aircraft]
        if not rows.empty:
            row = rows.iloc[0]  # aircraft_df is sorted by Date descending.
            # Nullable UInt32 columns hold pd.NA, which int() can't convert;
            if pd.notna(row["Launches After"]) and pd.notna(row["Hours After"]):
                launches_bf = int(row["Launches After"])
                hours_bf = int(row["Hours After"])

    today = date.today()
    if launches_bf is None:
        st.info(f"No brought-forward data for {aircraft} — Launches B/F and "
                "Hours B/F will be left blank.")
    else:
        st.caption(f"Launches B/F: {launches_bf}  |  Hours B/F: "
                   f"{format_minutes_to_HHHH_mm(hours_bf)}  |  "
                   f"Date: {today:%d %b %y}")

    data = fill_log_sheet(template, aircraft, launches_bf, hours_bf, today)
    return data, f"2965B_{today:%y%m%d}_{aircraft}.xlsx"


def update_template_from_upload(db, uploaded_file) -> bool:
    """Validate an uploaded 2965B template and store it in the database.

    Args:
        db (Database): The VGS database.
        uploaded_file (BytesIO): The uploaded template (.xltx/.xlsx).

    Returns:
        bool: True if the template was stored, False otherwise."""
    REQUIRED_SHEETS = {"2965B", "FORMATTED", "_AIRCRAFT", "INPUT_DATA"}
    MAX_FILE_SIZE = 2 * 1024 * 1024  # 2 MB

    if not uploaded_file.name.endswith((".xltx", ".xlsx")):
        st.warning("Template must be a .xltx or .xlsx file.")
        return False
    if uploaded_file.size > MAX_FILE_SIZE:
        st.warning(f"Template too large: {uploaded_file.size} bytes.")
        return False

    # Validate it is a real workbook with the sheets the pipeline relies on.
    data = uploaded_file.getvalue()
    try:
        with pd.ExcelFile(BytesIO(data), engine="openpyxl") as xls:
            missing = REQUIRED_SHEETS - set(map(str, xls.sheet_names))
    except Exception:  # pylint: disable=broad-except
        st.warning("Could not read the template as an Excel file.")
        return False
    if missing:
        st.warning("Template is missing required sheets: "
                   f"{', '.join(sorted(missing))}.")
        return False

    try:
        db.update_template(data, uploaded_file.name)
    except Exception:  # pylint: disable=broad-except
        logger.error("Failed to store the template.", exc_info=True)
        st.error("Failed to store the template.")
        return False
    st.toast("Log sheet template updated!", icon="✅")
    return True


def gifs_flown_per_day(df: pd.DataFrame) -> pd.DataFrame:
    """Show a table of how many unique GIFs were flown each day

    Args:
        df (pd.DataFrame): The data to be displayed."""
    # Filter the data to only include GIFs.
    gif_df = df[df["Duty"] == "GIF"]

    # Get the total number of GIFs flown each day.
    grouped = gif_df.groupby([
        'Date',
        'Aircraft',
        'AircraftCommander',
        'SecondPilot'
    ], as_index=False).size()

    # Group by 'Date'. Count the number elements in the group.
    grouped = grouped.groupby('Date').agg(
        GIFsFlown=('size', 'count')
    ).reset_index()

    # Change the column name.
    grouped.columns = ['Date', 'GIFs Flown']

    # Sort by 'Date' in descending order.
    grouped = grouped.sort_values(by='Date', ascending=False)
    return grouped


def _no_second_pilot(second_pilot: pd.Series) -> pd.Series:
    """Boolean mask: True where there is no second pilot (solo).

    A SecondPilot of NaN, 0, "", "0" or "-" means no second pilot.

    Args:
        second_pilot (pd.Series): The SecondPilot column.

    Returns:
        pd.Series: Boolean mask, True for solo sorties.
    """
    return second_pilot.isna() | second_pilot.isin([0, "", "0", "-"])


def solo_gs_cadet_count(df: pd.DataFrame) -> int:
    """Count unique AircraftCommanders who flew a solo (no SecondPilot) G/S sortie.

    Args:
        df (pd.DataFrame): The launches DataFrame.

    Returns:
        int: Number of distinct solo G/S AircraftCommanders.
    """
    solo_gs = df[(df["Duty"] == "G/S") & _no_second_pilot(df["SecondPilot"])]
    return int(solo_gs["AircraftCommander"].nunique())


def gs_cadet_count(df: pd.DataFrame) -> int:
    """Count unique G/S cadets — the SecondPilot on dual G/S sorties.

    Cadets train as SecondPilot to an instructor (the AircraftCommander) and may
    never command themselves, so count distinct real SecondPilots on G/S sorties
    that had a second pilot.

    Args:
        df (pd.DataFrame): The launches DataFrame.

    Returns:
        int: Number of distinct dual G/S SecondPilots (cadets).
    """
    gs = df[df["Duty"] == "G/S"]
    return int(gs.loc[~_no_second_pilot(gs["SecondPilot"]), "SecondPilot"].nunique())


def trainee_names(df: pd.DataFrame) -> list[str]:
    """List everyone who's flown G/S, AGT, SCT or PAX as second pilot.

    Args:
        df (pd.DataFrame): The launches DataFrame.

    Returns:
        list[str]: Sorted unique trainee names.
    """
    trainees = df[(df["Duty"] != "GIF") & ~_no_second_pilot(df["SecondPilot"])]
    return sorted(trainees["SecondPilot"].unique())


def trainee_launches(df: pd.DataFrame, name: str) -> pd.DataFrame:
    """Get a trainee's lessons and solos, leaving out GIF flights.

    Args:
        df (pd.DataFrame): The launches DataFrame.
        name (str): The trainee's name.

    Returns:
        pd.DataFrame: The trainee's launches.
    """
    # Only count their solos so an instructor with the same name isn't added
    solo = (df["AircraftCommander"] == name) & _no_second_pilot(df["SecondPilot"])
    return df[(df["Duty"] != "GIF") & ((df["SecondPilot"] == name) | solo)]


def gif_cadet_count(df: pd.DataFrame) -> int:
    """Total GIF cadets flown — same count as the cumulative GIF table.

    Args:
        df (pd.DataFrame): The launches DataFrame.

    Returns:
        int: Total number of GIFs flown.
    """
    return int(gifs_flown_per_day(df)["GIFs Flown"].sum())


def delta_gifs_previous_day(df: pd.DataFrame) -> int:
    """Count GIF cadets flown on the most recent flying day.

    Args:
        df (pd.DataFrame): The launches DataFrame.

    Returns:
        int: GIFs flown on the last flying day (0 if empty or none that day).
    """
    if df.empty:
        return 0
    last_day_df = df[df["Date"] == df["Date"].max()]
    return gif_cadet_count(last_day_df)


def last_flying_day_summary(df: pd.DataFrame) -> dict:
    """Summarise the most recent flying day for the ops form helper.

    Args:
        df (pd.DataFrame): The launches DataFrame.

    Returns:
        dict: Keys ``date`` (pd.Timestamp), ``first_launch`` and
            ``last_launch`` (str, %H:%M), ``aircraft`` (sorted list of str),
            ``gif_cadets`` (int), ``launches_by_duty`` (DataFrame of Duty and
            Launches). Empty dict if ``df`` is empty.
    """
    if df.empty:
        return {}

    # Restrict to the most recent flying day.
    last_day = df["Date"].max()
    day_df = df[df["Date"] == last_day]

    # First and last launch times of the day.
    first_launch = day_df["TakeOffTime"].min().strftime("%H:%M")
    last_launch = day_df["TakeOffTime"].max().strftime("%H:%M")

    # Aircraft flown that day.
    aircraft = sorted(day_df["Aircraft"].unique().tolist())

    # GIF cadets flown: unique aircraft, commander, second pilot and GIF duty.
    gif_cadets = int(gifs_flown_per_day(day_df)["GIFs Flown"].sum())

    # Launches grouped by duty type, most common first.
    launches_by_duty = (
        day_df["Duty"].value_counts()
        .rename_axis("Duty")
        .reset_index(name="Launches")
    )

    return {
        "date": last_day,
        "first_launch": first_launch,
        "last_launch": last_launch,
        "aircraft": aircraft,
        "gif_cadets": gif_cadets,
        "launches_by_duty": launches_by_duty,
    }


def format_minutes_to_HHHH_mm(minutes):
    """Format minutes to HHHH:mm.

    Args:
        minutes (int): The number of minutes to format.

    Returns:
        str: The formatted time."""
    hours = int(minutes) // 60
    mins = int(minutes) % 60
    formatted = f"{hours:04}:{mins:02}"
    return formatted


def date_filter(df: pd.DataFrame, key: str = "date_filter"):
    """Filter the data by date or financial year.

    Args:
        df (pd.DataFrame): The data to be filtered.

    Returns:
        pd.DataFrame: The filtered data.
    """
    # Add a date filter to the sidebar.
    st.sidebar.markdown("<hr>", unsafe_allow_html=True)
    st.sidebar.markdown("## Date Filter")

    # Get the date range from the user.
    min_date = df["Date"].min()
    max_date = df["Date"].max()

    # Get financial year from data.
    financial_year = get_financial_year(df)
    default_min_date = pd.Timestamp(year=financial_year, month=4, day=1)
    default_max_date = min(
        pd.Timestamp(year=financial_year + 1, month=3, day=31),
        max_date
    )

    # Option to filter by date or financial year.
    # Sidebar radio button with a unique key
    filter_option = st.sidebar.radio(
        "Filter by:",
        options=[
            "Financial Year", "Date Range", "All Data",
            "Last 12 Months"
        ],
        index=0,
        help="Select the filter option",
        key=f"{key}_filter_radio"  # 👈 unique key per use
    )

    if filter_option == "Date Range":
        # Use Streamlit's date_input with a range selection.
        date_range = st.sidebar.date_input(
            "Select Date Range",
            value=(default_min_date, default_max_date),
            min_value=min_date,
            max_value=max_date,
            help="Select the date range",
            key=f"{key}_date_range"  # 👈 unique key per use
        )

        # Convert the date to a pandas datetime object.
        if len(date_range) > 1:
            start_date = pd.to_datetime(date_range[0])
            end_date = pd.to_datetime(date_range[1] + timedelta(days=1))
        else:
            start_date = min_date
            end_date = max_date

    elif filter_option == "All Data":
        # No filtering.
        start_date = min_date
        end_date = max_date

    elif filter_option == "Last 12 Months":
        # Filter by the last 12 months.
        start_date = max_date - pd.DateOffset(months=12)
        end_date = max_date

    else:
        # List all financial years in the data as a user selectable box.
        financial_years = sorted(df["Date"].apply(
            lambda x: x.year if x.month >= 4 else x.year - 1
        ).unique(), reverse=True)
        selected_year = st.sidebar.selectbox(
            "Select Financial Year",
            financial_years,
            index=financial_years.index(financial_year),
            key=f"{key}_financial_year",  # 👈 unique key per use
            help="Select the financial year to filter by."
        )

        # Filter by the selected financial year.
        start_date = pd.Timestamp(year=selected_year, month=4, day=1)
        end_date = pd.Timestamp(year=selected_year + 1, month=3, day=31)

    # Validate the date range.
    if start_date < end_date:
        # Filter the data by the date range.
        filtered_df = df[
            (df["Date"] >= start_date) & (df["Date"] <= end_date)
        ]
    else:
        st.error("Error: End date must fall after start date.")
        filtered_df = df

    # Sort by takeoff time.
    filtered_df = filtered_df.sort_values(by='TakeOffTime', ascending=False)
    return filtered_df


def get_weekends(
    start_date: date | str, end_date: date | str
) -> List[date]:
    """Get a list of weekends between two dates (inclusive).

    Args:
        start_date (date): The start date.
        end_date (date): The end date.

    Returns:
        List[date]: A list of weekends between the two dates.
    """
    # Ensure dates are datetime objects.
    if isinstance(start_date, str):
        start_date = date.fromisoformat(start_date)
    if isinstance(end_date, str):
        end_date = date.fromisoformat(end_date)

    # Create a list of all dates in range and filter for weekends.
    all_dates = pd.date_range(start=start_date, end=end_date)
    # Filter for weekends (5=Saturday, 6=Sunday) and convert to date objects
    weekends = [date.date() for date in all_dates if date.weekday() in [5, 6]]
    return weekends


if __name__ == "__main__":
    main()
