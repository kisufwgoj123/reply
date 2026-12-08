from pathlib import Path

from setuptools import setup, find_packages

setup(
    name="personals",
    version="1.1.1",
    packages=find_packages(),
    install_requires=[],
    author="Kimich",
    author_email="lauiwpi123@tutamail.com",
    description="A simple Python library",
    long_description=Path(__file__).with_name("README_PLS.md").read_text(encoding="utf-8"),
    long_description_content_type="text/markdown",
    url="https://github.com/kisufwgoj123/reply",
    classifiers=[
        "Programming Language :: Python :: 3",
        "Operating System :: OS Independent",
    ],
    python_requires=">=3.10",
)