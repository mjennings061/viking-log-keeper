"""setup.py - This file is used to install the package and its dependencies."""

import os
import sys
from setuptools import setup, find_packages
from pathlib import Path

# Define console script entry points.
console_scripts = [
    "viking-dashboard=dashboard.main:display_dashboard"
]


def parse_requirements(filename):
    """Parse the requirements file."""
    req_path = Path(__file__).parent / filename
    with open(req_path, 'r') as file:
        return file.read().splitlines()


def run_setup():
    setup(
        name="viking-log-keeper",
        # Release CI passes the git tag. Local builds are always 0.0.0.dev0.
        version=(os.environ.get("PACKAGE_VERSION") or "0.0.0.dev0").lstrip("v"),
        packages=find_packages(where="src"),
        package_dir={"": "src"},
        url="https://github.com/mjennings061/viking-log-keeper",
        license="MIT",
        author="Michael Jennings",
        author_email="mjennings061@gmail.com",
        description="661 VGS - Viking Log Keeper Dashboard",
        long_description=open('README.md').read(),
        long_description_content_type='text/markdown',
        classifiers=[
            "Programming Language :: Python :: 3",
            "License :: OSI Approved :: MIT License",
            "Operating System :: OS Independent",
        ],
        include_package_data=True,
        data_files=[('', ['requirements.txt'])],
        install_requires=parse_requirements('requirements.txt'),
        entry_points={"console_scripts": console_scripts},
    )


if __name__ == "__main__":
    # Check if no commands were supplied
    if len(sys.argv) == 1:
        # Default to 'install' if no command is supplied
        sys.argv.append('install')
    run_setup()
