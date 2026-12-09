from pathlib import Path

from setuptools import find_namespace_packages, setup

README = Path(__file__).parent / "cli_anything" / "claude_desktop" / "README.md"

setup(
    name="cli-anything-claude-desktop",
    version="1.3.0",
    description="Agent-native CLI for Claude Desktop's Code mode (Windows, macOS, Linux)",
    long_description=README.read_text(encoding="utf-8") if README.is_file() else "",
    long_description_content_type="text/markdown",
    packages=find_namespace_packages(include=["cli_anything.*"]),
    package_data={"cli_anything.claude_desktop": ["skills/*.md", "README.md", "tests/TEST.md"]},
    include_package_data=True,
    install_requires=[
        "click>=8.0.0",
        "prompt-toolkit>=3.0.0",
    ],
    extras_require={
        # Only the commands tagged [UI automation] need these.
        "ui": ["pyautogui>=0.9.54", "pyperclip>=1.8.2"],
        "test": ["pytest>=7.0"],
    },
    entry_points={
        "console_scripts": [
            "cli-anything-claude-desktop=cli_anything.claude_desktop.claude_desktop_cli:main",
        ],
    },
    license="MIT",
    python_requires=">=3.10",
    classifiers=[
        "Operating System :: MacOS",
        "Operating System :: Microsoft :: Windows",
        "Operating System :: POSIX :: Linux",
        "Programming Language :: Python :: 3",
    ],
)
