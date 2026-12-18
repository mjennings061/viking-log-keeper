"""get_config.py - Database user, client and collection helpers."""

# Get packages.
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional
from urllib.parse import quote_plus

import pandas as pd
from pymongo.collection import Collection
from pymongo.errors import OperationFailure
from pymongo.mongo_client import MongoClient
from pymongo.server_api import ServerApi

# User defined modules.
from dashboard import logger


@dataclass
class DbUser:
    """Store the database user configuration values.

    Attributes:
        username (str): The username of the database user.
        password (str): The password of the database user.
        uri (str): The URI of the database."""

    username: str
    password: str
    uri: str

    def __post_init__(self):
        """Post-initialization method to validate the attributes."""
        # Validate the username.
        if not self.username:
            raise ValueError("Username is required.")
        # Validate the password.
        if not self.password:
            raise ValueError("Password is required.")
        # Validate the URI.
        if not self.uri:
            raise ValueError("URI is required.")

    def get_connection_string(self):
        """Get the connection string to the database.

        Returns:
            str: The connection string."""
        # Odd characters like @ in a password would break the address
        user, password = quote_plus(self.username), quote_plus(self.password)
        return f"mongodb+srv://{user}:{password}@{self.uri}"


class Client(MongoClient):
    def __init__(self, db_user: DbUser):
        """Initialize the Client object to inherit from MongoClient."""
        # Validate db_user.
        super().__init__(
            db_user.get_connection_string(),
            server_api=ServerApi("1"),
            tls=True,
        )
        self.db_user = db_user
        self._authenticated = False
        self._available_databases = []
        self._default_database = None

    def log_in(self):
        """Log in to the database.

        Returns:
            bool: True if the user is logged in, otherwise False."""
        try:
            # Try to ping the database.
            self.admin.command("ping")
            self._authenticated = True
            logger.info("%s logged in to DB.", self.db_user.username)
            # Retrieve the list of databases.
            self._available_databases = self._get_readable_databases()
            # Set the default database.
            self._set_default_database()
            return True
        except OperationFailure:
            self._authenticated = False
            logger.error("Could not log in to DB.")
            return False

    def authenticated(self):
        """Check if the user is authenticated.

        Returns:
            bool: True if the user is authenticated, otherwise False."""
        return self._authenticated

    def _get_readable_databases(self):
        """Get the readable databases for the user.

        Returns:
            list: The list of readable databases."""
        try:
            # Get the list of databases.
            databases = self.list_database_names()
            # Filter "admin" and "local" databases.
            databases = [db for db in databases if db not in ["admin", "local"]]
            logger.debug("User can access: %s", databases)
            return databases
        except OperationFailure:
            logger.error("Could not get readable databases.")
            return []

    def _set_default_database(self):
        """Set the default database for the user."""
        DEFAULT_DB = "test"
        # Check if the user is authenticated.
        if not self.authenticated():
            logger.error("User is not authenticated.")
            self._default_database = DEFAULT_DB
            return

        # Set the default database to the user's username.
        username_db = self.db_user.username
        if username_db in self._available_databases:
            self._default_database = username_db
        else:
            self._default_database = DEFAULT_DB

    @property
    def available_databases(self):
        """Get the available databases for the user.

        Returns:
            list: The available databases."""
        if not self.authenticated():
            logger.error("User is not authenticated.")
            return []
        return self._available_databases

    @property
    def default_database(self):
        """Get the default database for the user.

        Returns:
            str: The default database."""
        if not self.authenticated():
            logger.error("User is not authenticated.")
            return "test"
        return self._default_database


class Database:
    """MongoDB database class to connect to a database."""

    def __init__(self, client: Client, database_name: str):
        # Set collection names.
        self.info_collection = "info"
        self.launches_collection = "log_sheets"
        self.aircraft_info_collection = "aircraft"
        self.weather_collection = "weather"
        self.template_collection = "template"
        # Validate client.
        if not client.authenticated():
            raise ConnectionError("Could not log in to the database.")
        self.client = client

        # Validate database name.
        if not database_name:
            raise ValueError("Database name is required.")
        if database_name not in client.available_databases:
            raise ValueError("Database does not exist.")
        self.database_name = database_name

        # Connect to the database.
        # Throw an error if the user does not have access.
        try:
            self.db = client[self.database_name]
        except Exception:
            logger.error("Could not connect to the database.")
            raise ConnectionError("Could not connect to the database.")

    def get_collection(self, collection_name: str):
        """Get a collection from the database.

        Args:
            collection_name (str): The name of the collection.

        Returns:
            pymongo.collection.Collection: The collection."""
        # Validate collection name.
        if not collection_name:
            raise ValueError("Collection name is required.")

        # Check if the collection exists.
        if collection_name not in self.db.list_collection_names():
            logger.error("Collection does not exist.")
            raise ValueError("Collection does not exist.")

        # Get the collection.
        collection = self.db[collection_name]

        # Check if the collection has data.
        if collection.count_documents({}) == 0:
            logger.warning("Collection is empty.")
        logger.debug("Collection %s fetched.", collection_name)
        return collection

    def get_launches_collection(self) -> Collection:
        """Get the launches collection from the database.

        Returns:
            pymongo.collection.Collection: The launches collection."""
        return self.get_collection(self.launches_collection)

    def get_launches_dataframe(self):
        """Get log sheets collection as a DataFrame.

        Returns:
            pandas.DataFrame: The log sheets collection as a DataFrame."""
        try:
            # Get the collection and convert it to a DataFrame.
            collection = self.get_launches_collection()
            df = pd.DataFrame(collection.find())
            df = df.sort_values(by="Date", ascending=False)
        except Exception:  # pylint: disable=broad-except
            # Log error and return an empty DataFrame.
            logger.error("Could not fetch data from the collection.")
            df = pd.DataFrame()
        return df

    def get_info_collection(self) -> Collection:
        """Get the info collection from the database.

        Returns:
            pymongo.collection.Collection: The VGS info collection."""
        return self.get_collection(self.info_collection)

    def get_info(self) -> pd.DataFrame:
        """Get the VGS information as a dictionary.

        Returns:
            pd.DataFrame: The VGS information as a dataframe."""
        try:
            # Get the collection and convert it to a DataFrame.
            collection = self.get_info_collection()
            df = pd.DataFrame(collection.find())
        except Exception:
            # Log error and return an empty DataFrame.
            logger.error("Could not fetch data from the info collection.")
            df = pd.DataFrame()
        return df

    def get_aircraft_info_collection(self) -> Collection:
        """Get the aircraft information collection from the database.

        Returns:
            pymongo.collection.Collection: The aircraft information
            collection."""
        return self.get_collection(self.aircraft_info_collection)

    def get_aircraft_info(self) -> pd.DataFrame:
        """Get the aircraft information as a dictionary.

        Returns:
            pd.DataFrame: The aircraft information as a dataframe."""
        try:
            # Get the collection and convert it to a DataFrame.
            collection = self.get_aircraft_info_collection()
            df = pd.DataFrame(collection.find())
            df = df.sort_values(by="Date", ascending=False)
        except Exception:  # pylint: disable=broad-except
            # Log error and return an empty DataFrame.
            logger.error("Could not fetch data from aircraft collection.")
            df = pd.DataFrame()
        return df

    def get_template(self) -> Optional[bytes]:
        """Get the stored 2965D log sheet template.

        Returns:
            Optional[bytes]: The template file bytes, or None if not set."""
        try:
            doc = self.db[self.template_collection].find_one({"name": "2965D"})
        except Exception:  # pylint: disable=broad-except
            logger.exception("Could not fetch the log sheet template.")
            return None
        return bytes(doc["data"]) if doc and "data" in doc else None

    def update_template(self, data: bytes, filename: str) -> None:
        """Replace the stored 2965D log sheet template.

        Args:
            data (bytes): The template file bytes.
            filename (str): The original filename, kept for display."""
        self.db[self.template_collection].replace_one(
            {"name": "2965D"},
            {
                "name": "2965D",
                "filename": filename,
                "data": data,
                "uploaded_at": datetime.now(),
            },
            upsert=True,
        )
        logger.info("Log sheet template '%s' stored.", filename)

    def get_weather_collection(self) -> Collection:
        """Get the weather collection from the database.

        Returns:
            pymongo.collection.Collection: The weather collection."""
        return self.get_collection(self.weather_collection)

    def get_weather_dataframe(self) -> pd.DataFrame:
        """Get the weather collection as a DataFrame.

        Returns:
            pandas.DataFrame: The weather collection as a DataFrame."""
        try:
            # Get the collection and convert it to a DataFrame.
            collection = self.get_weather_collection()
            df = pd.DataFrame(collection.find())
            # Make sure datetime is properly converted to timezone-aware format
            df["datetime"] = pd.to_datetime(df["datetime"], utc=True)
            # Convert to the local timezone
            df["datetime"] = df["datetime"].dt.tz_convert("Europe/London")
            df = df.sort_values(by="datetime")
            df = df.drop(columns=["_id"]).reset_index(drop=True)
        except Exception:
            # Log error and return an empty DataFrame.
            logger.error("Could not fetch data from the collection.")
            df = pd.DataFrame()
        return df

    def get_weather_dataframe_by_dates(
        self, start_date: datetime, end_date: datetime
    ) -> pd.DataFrame:
        """Get the weather collection filtered by date range as a DataFrame.

        Args:
            start_date (datetime): The start date for filtering.
            end_date (datetime): The end date for filtering.

        Returns:
            pandas.DataFrame: The filtered weather collection as a DataFrame."""
        try:
            # Get the collection
            collection = self.get_weather_collection()

            # Convert dates to UTC for MongoDB query
            start_utc = (
                pd.to_datetime(start_date)
                .tz_localize("Europe/London")
                .tz_convert("UTC")
            )
            end_utc = (
                pd.to_datetime(end_date).tz_localize("Europe/London").tz_convert("UTC")
            )

            # Add one day to end_date to make it inclusive
            end_utc = end_utc + timedelta(days=1)

            # Create MongoDB query to filter by date range
            query = {
                "datetime": {
                    "$gte": start_utc.to_pydatetime(),
                    "$lt": end_utc.to_pydatetime(),
                }
            }

            # Query the collection with date filter
            df = pd.DataFrame(collection.find(query))

            if not df.empty:
                # Make sure datetime is properly converted to timezone-aware format
                df["datetime"] = pd.to_datetime(df["datetime"], utc=True)
                # Convert to the local timezone
                df["datetime"] = df["datetime"].dt.tz_convert("Europe/London")
                df = df.sort_values(by="datetime")
                df = df.drop(columns=["_id"]).reset_index(drop=True)

        except Exception:
            # Log error and return an empty DataFrame.
            logger.exception(
                "Could not fetch filtered weather data from the collection."
            )
            df = pd.DataFrame()
        return df

    @staticmethod
    def dummy_launches_dataframe():
        """Create a dummy DataFrame with varied data."""
        n_days = 10
        n_rep = 30
        base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        dates = [base_date - timedelta(days=i * 7) for i in range(n_days)]

        all_data = []

        aircraft_list = ["ZE123", "ZE456", "ZE321", "ZE654", "ZE118"]
        commanders = ["Jennings", "White, C", "Abbott", "MacGregor", "Philips"]
        second_pilots = ["Jones", "Clarke", "Taylor", "White", "Green"]
        duties = ["SCT U/T", "GIF", "SCT QGI", "AGT", "G/S"]

        for day in sorted(dates):
            take_off_times = [
                day + timedelta(hours=random.randint(6, 12)) for _ in range(n_rep)
            ]
            flight_time = [random.randint(5, 10) for _ in range(n_rep)]
            landing_times = [
                take_off_times[i] + timedelta(minutes=flight_time[i])
                for i in range(n_rep)
            ]

            daily_data = {
                "Date": [day for _ in range(n_rep)],
                "Aircraft": [random.choice(aircraft_list) for _ in range(n_rep)],
                "AircraftCommander": [random.choice(commanders) for _ in range(n_rep)],
                "SecondPilot": [random.choice(second_pilots) for _ in range(n_rep)],
                "Duty": [random.choice(duties) for _ in range(n_rep)],
                "FlightTime": flight_time,
                "TakeOffTime": take_off_times,
                "LandingTime": landing_times,
                "SPC": [random.randint(0, 5) for _ in range(n_rep)],
                "P1": [random.choice([True, False]) for _ in range(n_rep)],
                "P2": [random.choice([True, False]) for _ in range(n_rep)],
                "PLF": [random.choice([True, False]) for _ in range(n_rep)],
            }

            all_data.append(pd.DataFrame(daily_data))

        df = pd.concat(all_data, ignore_index=True)
        return df

    @staticmethod
    def dummy_aircraft_info_dataframe() -> pd.DataFrame:
        """Create a dummy DataFrame with varied data.

        Returns:
            pd.DataFrame: The dummy DataFrame."""
        # Constants.
        keys = ["_id", "Aircraft", "Date", "Hours After", "Launches After"]
        aircraft_choices = ["ZE123", "ZE456", "ZE321", "ZE654", "ZE118"]
        n_reps = 10

        id = [i for i in range(n_reps)]
        aircraft = [random.choice(aircraft_choices) for i in range(n_reps)]
        date = [datetime.now() - timedelta(weeks=1) for i in range(n_reps)]
        launches_after = [random.randint(10000, 30000) for i in range(n_reps)]
        hours_after = [random.randint(10000, 30000) for i in range(n_reps)]

        # Create the DataFrame.
        df = pd.DataFrame(
            data=[id, aircraft, date, hours_after, launches_after],
            index=keys,
        ).T
        return df
