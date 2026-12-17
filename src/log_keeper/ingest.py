"""ingest.py

This file handles log sheet extraction and sanitisation.
"""

# Get packages.
import datetime as dt
from pathlib import Path
from typing import Tuple
import pandas as pd

# User defined modules.
from log_keeper import logger


def ingest_log_sheet_from_upload(file) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Extract data from an uploaded excel log sheet.

    Parameters:
        file (UploadedFile/BytesIO): The uploaded excel log sheet file.

    Returns:
        raw_df (pandas.DataFrame): The extracted data as a pandas dataframe.
        aircraft_info (pandas.DataFrame): The extracted aircraft information
            e.g. launches/hours.
    """
    # Validate the file extension.
    if Path(file.name).suffix != ".xlsx":
        raise ValueError("Invalid file extension. Expected .xlsx")

    # Read the excel file.
    with pd.ExcelFile(file) as xls:
        # Extract the launches.
        raw_df = extract_launches(xls)

        # Extract the aircraft information.
        aircraft_info = extract_aircraft_info(xls)
    return raw_df, aircraft_info


def extract_launches(xls: pd.ExcelFile) -> pd.DataFrame:
    """Extract the launches from the excel file.

    Args:
        xls (pd.ExcelFile): The excel file object.

    Returns:
        pd.DataFrame: The extracted launches dataframe."""
    # Constants.
    SHEET_NAME = "FORMATTED"

    # Read from the log sheet.
    raw_df = pd.read_excel(
        xls,
        sheet_name=SHEET_NAME,
        dtype={
            'AircraftCommander': 'string',
            '2ndPilot': 'string',
            'Duty': 'string',
            'FlightTime': 'UInt16',
            'SPC': 'UInt8',
            'PLF': 'bool',
            'Aircraft': 'string',
            'Date': 'datetime64[ns]',
            'P1': 'bool',
            'P2': 'bool'
        }
    )

    # The sheet holds a plain clock time, so put the sortie date back on it.
    for column in ('TakeOffTime', 'LandingTime'):
        raw_df[column] = _combine_date_time(raw_df['Date'], raw_df[column])

    # Validate the log sheet. Raise an error if invalid.
    validate_log_sheet(raw_df)
    return raw_df


def _combine_date_time(dates: pd.Series, times: pd.Series) -> pd.Series:
    """Join a plain clock time to its sheet date.

    Args:
        dates (pd.Series): The sortie dates.
        times (pd.Series): Clock times, or whole datetimes on older sheets.

    Returns:
        pd.Series: Datetimes, NaT where either value is missing.
    """
    combined = [
        pd.Timestamp.combine(date.date(), time)
        if isinstance(time, dt.time) and pd.notna(date) else time
        for date, time in zip(dates, times)
    ]
    return pd.to_datetime(
        pd.Series(combined, index=times.index),
        errors='coerce'
    )


def parse_hours_after(s):
    """Parse the hours after string into number of minutes.

    Args:
        s (str): The hours after string.

    Returns:
        int: The total minutes."""
    if pd.isna(s):
        logger.warning("Hours after is NaT.")
        return pd.NA
    try:
        total_minutes = s.days * 24 * 60 + s.seconds // 60
        return total_minutes
    except (ValueError, AttributeError):
        # Handle cases where the format is incorrect or the value
        # is not a string.
        logger.warning("Invalid hours after format: %s", s)
        return pd.NA


def extract_aircraft_info(xls: pd.ExcelFile) -> dict:
    """Extract aircraft information from the excel file.

    Args:
        xls (pd.ExcelFile): The excel file object.

    Returns:
        dict: The extracted aircraft information."""
    # Constants.
    SHEET_NAME = "_AIRCRAFT"

    # Read from the log sheet.
    try:
        raw_df = pd.read_excel(
            xls,
            sheet_name=SHEET_NAME,
            dtype={
                'Date': 'datetime64[ns]',
                'Aircraft': 'string',
                'Launches After': 'UInt32'
            },
            converters={
                'Hours After': parse_hours_after
            }
        )
        # Validate the log sheet. Raise an error if invalid.
        validate_aircraft_info(raw_df)
    except Exception:
        logger.error("Could not read aircraft info.", exc_info=True)
        raw_df = pd.DataFrame()
    return raw_df


def validate_aircraft_info(aircraft_info_df: pd.DataFrame):
    """Validate the aircraft information dataframe.

    Args:
        aircraft_info_df (pd.DataFrame): The aircraft information dataframe."""
    # Check if the dataframe is empty.
    if aircraft_info_df.empty:
        raise ValueError("Aircraft information is empty.")

    # Check for an empty cell.
    if aircraft_info_df.isna().any().any():
        raise ValueError("Aircraft information contains empty values.")

    # Check aircraft name does not contain "ZEXXX".
    if not any("ZE" in aircraft for aircraft in aircraft_info_df['Aircraft']):
        raise ValueError("Aircraft name does not contain 'ZE'.")

    # Check for NaT (not a time).
    columns_to_check = ['Date']
    if aircraft_info_df[columns_to_check].isna().any().any():
        raise ValueError("Date column contains NaT values.")

    # Check for wild values in the Launches After column.
    launches_after = aircraft_info_df['Launches After']
    if any(launches_after < 0) or any(launches_after > 100e6):
        raise ValueError("Difference in AC launches is too large.")

    # Check for wild values in the Hours After column.
    hours_after = aircraft_info_df['Hours After']
    max_minutes = 100e3 * 60
    if any(hours_after <= 0) or any(hours_after > max_minutes):
        raise ValueError("Difference in AC hours is too large.")


def validate_log_sheet(log_sheet_df: pd.DataFrame):
    """
    Validate the log sheet dataframe.

    Parameters:
    - log_sheet_df (pandas.DataFrame): The log sheet dataframe to be validated.
    """
    # Constants.
    MAX_FLIGHT_TIME = 240   # [Minutes].

    # Check if the dataframe is empty.
    if log_sheet_df.empty:
        raise ValueError("Log sheet is empty.")

    # Check for NaT (not a time).
    columns_to_check = ['Date', 'TakeOffTime', 'LandingTime']
    if log_sheet_df[columns_to_check].isna().any().any():
        raise ValueError("Date or time columns contain NaT values.")

    # Check if the LandingTime is before the TakeOffTime.
    if (log_sheet_df['LandingTime'] < log_sheet_df['TakeOffTime']).any():
        raise ValueError("LandingTime is before TakeOffTime.")

    # Check for wild values in the FlightTime column.
    if log_sheet_df['FlightTime'].max() > MAX_FLIGHT_TIME:
        raise ValueError("FlightTime column contains huge value.")

    # Check there is an aircraft. Excel defaults to 0 if empty.
    if (log_sheet_df['Aircraft'] == '0').any():
        raise ValueError("Aircraft column has no aircraft.")


def sanitise_log_sheets(log_sheet_df):
    """
    Filter and replace data in the master log dataframe.

    Parameters:
    log_sheet_df (pandas.DataFrame): The master log dataframe to
        be filtered and modified.

    Returns:
    pandas.DataFrame: The filtered and modified master log dataframe.
    """
    # Filter the log sheets to remove AircraftCommander "0"
    log_sheet_df = log_sheet_df[log_sheet_df.AircraftCommander != "0"]

    # Filter "launches" with a takeoff time equal to 00:00:00.
    log_sheet_df = log_sheet_df[
        log_sheet_df['TakeOffTime'].dt.time != pd.Timestamp('00:00:00').time()
    ]

    # Change Duty column to upper case.
    log_sheet_df.loc[:, 'Duty'] = log_sheet_df['Duty'].str.upper()

    # Change GIC to GIF.
    log_sheet_df.loc[log_sheet_df['Duty'] == 'GIC', 'Duty'] = 'GIF'

    # Change SGS to G/S.
    log_sheet_df.loc[log_sheet_df['Duty'] == 'SGS', 'Duty'] = 'G/S'

    # Change GWGT to AGT.
    log_sheet_df.loc[log_sheet_df['Duty'] == 'GWGT', 'Duty'] = 'AGT'

    # Add SCT into QGI and U/T duties e.g. "QGI" -> "SCT QGI"
    log_sheet_df.loc[log_sheet_df['Duty'] == 'U/T', 'Duty'] = 'SCT U/T'
    log_sheet_df.loc[log_sheet_df['Duty'] == 'QGI', 'Duty'] = 'SCT QGI'

    # Change aircraft commander and second pilot to Upper Case.
    log_sheet_df.loc[:, 'AircraftCommander'] = \
        log_sheet_df['AircraftCommander'].str.title()
    log_sheet_df.loc[:, '2ndPilot'] = log_sheet_df['2ndPilot'].str.title()

    # Remove trailing whitespace in AircraftCommander and 2ndPilot.
    log_sheet_df.loc[:, 'AircraftCommander'] = \
        log_sheet_df['AircraftCommander'].str.strip()
    log_sheet_df.loc[:, '2ndPilot'] = log_sheet_df['2ndPilot'].str.strip()

    # Sort by takeofftime.
    log_sheet_df = log_sheet_df.sort_values(
        by="TakeOffTime",
        ascending=True,
        na_position="first"
    )

    # Codes 2 to 5 are the aerotow profiles.
    log_sheet_df['Aerotow'] = log_sheet_df['SPC'].isin([2, 3, 4, 5])

    # Rename 2ndPilot to SecondPilot.
    log_sheet_df.rename(columns={"2ndPilot": "SecondPilot"}, inplace=True)

    return log_sheet_df
