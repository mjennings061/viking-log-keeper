# Log Keeper

661 VGS - All-in-one log keeper for the Viking fleet. Records launches from 2965D log sheets, uploads to MongoDB Atlas, and provides a web interface for viewing statistics.

![image](https://github.com/mjennings061/viking-log-keeper/assets/24479573/cd4929e4-7a13-4d48-b4b6-1cd52f865b8d)

## Contents

1. [Installation](#installation)
1. [Usage](#usage)
1. [Python Dashboard](#python-dashboard)
1. [Contribution](#contribution)
1. [Testing](#testing)
1. [Support](#support)
1. [License](#license)

## Installation

1. Create a directory on your sharepoint to store the log sheets e.g. `Log Sheets`.

1. Save the `2965B_YYMMDD_ZEXXX.xlsx` template (See `docs/`) into the `Log Sheets` directory.

    ![image](https://github.com/mjennings061/viking-log-keeper/assets/24479573/ea8e51e0-ee2b-481a-88ce-63a544e0da1b)

1. Get started with creating some log sheets to test it out. Note, you will need to update the hidden `INPUT_DATA` sheet to add your aircraft and pilots:

    ![image](https://github.com/mjennings061/viking-log-keeper/assets/24479573/0b826db1-fbf1-43e0-b07a-389521f9f697)

1. Ask the project owner for your squadron's dashboard username and password.

## Usage

### Normal Usage

1. Login to the dashboard:

    ![Dashboard login](docs/dashboard.png)

1. Upload your completed log sheets. Note, the re-uploading log sheets will overwrite the existing data:

    ![Upload page](docs/login.png)

## Python Dashboard

1. To run the dashboard yourself, set up the secrets. Get the database address and ops form link from the project owner:

    ```bash
    echo 'MONGO_URI = "<YOUR_MONGO_URI>"' > .streamlit/secrets.toml
    echo 'OPS_FORM_URL = "<YOUR_OPS_FORM_URL>"' >> .streamlit/secrets.toml
    # COOKIE_SECRET keeps users logged in across page refreshes. Generate one:
    echo "COOKIE_SECRET=\"$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')\"" >> .streamlit/secrets.toml
    ```

    The Roster page appears for a squadron only when its roster API is set in the secrets file. To enable it, add the following to `.streamlit/secrets.toml`:

    ```toml
    [roster."661vgs"]
    url = "<VGS_STARS_URL>"
    key = "<ROSTER_READ_KEY>"
    ```

    > When deploying to Streamlit Community Cloud, add the same secrets
    > (`MONGO_URI`, `OPS_FORM_URL`, `COOKIE_SECRET` and any `[roster.*]` block) under the app's
    > *Settings → Secrets*. If `COOKIE_SECRET` is omitted the app still works,
    > but logins are not persisted across refreshes. Rotating it logs everyone
    > out once.

1. From the repo folder, install the app and start it:

    ```bash
    pip install .
    viking-dashboard
    ```

    ![image](https://github.com/mjennings061/viking-log-keeper/assets/24479573/5939a9e6-9dc9-41a2-ab27-60f929ff1214)

### Run in a container

The image builds on Docker's free hardened Python image, so log in once with your Docker Hub account first:

```bash
docker login dhi.io
docker build -t viking-dashboard .
docker run --rm --read-only --tmpfs /tmp --cap-drop ALL \
    -p 127.0.0.1:8080:8080 \
    -v "$PWD/.streamlit/secrets.toml:/secrets/secrets.toml:ro" \
    viking-dashboard
```

Then open <http://localhost:8080>. The secrets file is passed in when the container starts and is never copied into the image.

## Contribution

- After changing the Cloudflare script, put it live with `npx wrangler@4 deploy --config cloudflare/wrangler.jsonc`.

- Install [Python 3.14](https://www.python.org/downloads/).

- [Issue Tracker](https://github.com/mjennings061/viking-log-keeper/issues)

- [Link to Source Code](https://github.com/mjennings061/viking-log-keeper/tree/main)

### Testing

To run the tests, run the following commands:

```bash
pip install -r requirements-dev.txt
playwright install
python -m pytest
```

## Support

For questions and assistance, consider raising an issue on the [issue tracker](https://github.com/mjennings061/viking-log-keeper/issues). All other queries can be directed to [mjennings061@gmail.com](mjennings061@gmail.com)

## License

The project is licensed under the MIT License.
