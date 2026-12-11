"""Login / captcha handoff: stop, save state, wait for a human, then resume."""
from __future__ import annotations

from .search import _tb, goto


def await_human(prompt: str, inp=input) -> str:
    """Print the prompt and wait for the human to press Enter.

    `inp` is injectable for tests. We never attempt to solve captchas.
    """
    print(f"\n=== HUMAN HANDOFF ===\n{prompt}\n"
          "Please complete login/captcha in the browser, then press Enter: ",
          end="", flush=True)
    return inp(prompt)


def login_handoff(page, state, store, replay, base_url: str,
                  inp=input) -> None:
    """Pause at the login/captcha screen until a human confirms.

    Saves state first so the run can resume at this exact stage. If the site
    shows a session-timeout card after the human confirms, it asks once more
    and clicks through the re-login button before continuing.
    """
    store.save(state)          # state.stage is already 'login_handoff'
    replay.step("login_handoff",
                {"message": "waiting for human login/captcha"}, page=page)
    await_human(
        "Please complete login/captcha in the browser, then press Enter.",
        inp=inp)
    # After the human confirms, the page may show a session-timeout card.
    timeout_card = page.locator('[data-tb="timeout-card"]')
    if timeout_card.count() and timeout_card.first.is_visible():
        replay.step("session_timeout", page=page)
        store.save(state)
        await_human(
            "Session timed out — please log in again, then press Enter.",
            inp=inp)
        relogin = page.locator('[data-tb="relogin-btn"]')
        if relogin.count():
            relogin.first.click()
    _tb(page, "passengers-card", timeout=15000)
    state.advance()
    store.save(state)
