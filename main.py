"""Money Tracker — entry point.

Run on desktop for development:
    flet run

Build an Android APK later:
    flet build apk
"""

import flet as ft

from money_tracker.app import main

if __name__ == "__main__":
    ft.run(main)