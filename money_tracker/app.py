"""Application bootstrap — wires config, logging, database and UI together.

This is the Flet entry target: ``ft.run(main)``.
"""

from __future__ import annotations

import asyncio
import logging

import flet as ft

from money_tracker.config import (
    APP_NAME,
    APP_VERSION,
    LOG_RING_BUFFER_SIZE,
    AppPaths,
)
from money_tracker.core.logging_setup import setup_logging
from money_tracker.data.database import Database
from money_tracker.data.repositories.accounts import AccountRepository
from money_tracker.data.repositories.categories import CategoryRepository
from money_tracker.data.repositories.preferences import PreferencesRepository
from money_tracker.data.repositories.settings import SettingsRepository
from money_tracker.data.repositories.transactions import TransactionRepository
from money_tracker.ui.app_shell import AppShell
from money_tracker.ui.theme import build_theme, to_theme_mode

log = logging.getLogger(__name__)


async def _request_all_files_access(page: ft.Page) -> None:
    """Best-effort 'All files access' request so storage can live in a
    user-browsable folder. Ignored on desktop / preview (no backend)."""
    try:
        import flet_permission_handler as fph

        handler = fph.PermissionHandler()
        page.services.append(handler)
        await asyncio.sleep(0.2)  # let the service register on the client
        status = await handler.get_status(fph.Permission.MANAGE_EXTERNAL_STORAGE)
        if status != fph.PermissionStatus.GRANTED:
            await handler.request(fph.Permission.MANAGE_EXTERNAL_STORAGE)
    except Exception as exc:  # desktop/preview or denied -> fall back to private dir
        log.info("All-files-access not granted (%s)", exc)


async def main(page: ft.Page) -> None:
    await _request_all_files_access(page)

    paths = AppPaths.resolve()
    ring = setup_logging(paths.logs, buffer_size=LOG_RING_BUFFER_SIZE)
    log.info("Storage root: %s", paths.storage)

    # Database
    db = Database(paths.database)
    db.connect()
    db.initialize()

    settings_repo = SettingsRepository(db.conn)
    accounts_repo = AccountRepository(db.conn)
    transactions_repo = TransactionRepository(db.conn)
    categories_repo = CategoryRepository(db.conn)
    preferences_repo = PreferencesRepository(db.conn)

    settings = settings_repo.get()
    logging.getLogger().setLevel(settings.log_level)

    # Page-level setup (device-aware: adaptive controls, system theme by default)
    page.title = APP_NAME
    page.adaptive = True
    page.theme = build_theme()
    page.theme_mode = to_theme_mode(settings.theme_mode)
    page.padding = 0

    shell = AppShell(
        page,
        ring,
        accounts_repo,
        transactions_repo,
        categories_repo,
        settings_repo,
        preferences_repo,
        paths,
    )
    shell.mount()

    def on_disconnect(_: ft.ControlEvent) -> None:
        db.close()

    page.on_disconnect = on_disconnect
    log.info("%s v%s started", APP_NAME, APP_VERSION)
