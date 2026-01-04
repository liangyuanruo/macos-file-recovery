from setuptools import setup, find_packages

setup(
    name="macos-file-recovery",
    version="0.1.0",
    description="A CLI tool for recovering deleted files from macOS",
    author="liangyuanruo",
    python_requires=">=3.9",
    packages=find_packages(),
    install_requires=[
        "textual>=0.47.0",
        "rich>=13.7.0",
        "pytsk3>=20231007",
        "pyobjc-framework-DiskArbitration>=10.1",
        "click>=8.1.7",
        "psutil>=5.9.8",
        "python-magic>=0.4.27",
        "pyyaml>=6.0.1",
    ],
    entry_points={
        "console_scripts": [
            "macos-recovery=src.cli.main:main",
        ],
    },
)
