"""Optional offline Chromium test. No account, phone or external service required."""
import os
import shutil
import tempfile
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright, expect
from server import make_server


def run():
    with tempfile.TemporaryDirectory() as home, sync_playwright() as pw:
        db = Path(home) / 'pilot.sqlite3'
        browser = pw.chromium.launch(executable_path=os.getenv('AGENTC_CHROMIUM') or shutil.which('chromium'),
                                     chromium_sandbox=True)
        desktop = browser.new_page(viewport={'width': 1360, 'height': 900})
        mobile = browser.new_page(viewport={'width': 375, 'height': 812}, is_mobile=True, has_touch=True)
        errors = []
        for page in (desktop, mobile):
            page.set_default_timeout(5000)
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('dialog', lambda dialog: dialog.accept())
        server = make_server(0, db)
        port = server.server_port
        url = f'http://127.0.0.1:{port}/'

        def start():
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            return thread

        def stop():
            server.shutdown()
            thread.join()
            server.server_close()

        thread = start()
        try:
            for page in (desktop, mobile):
                page.goto(url)
                slot = page.get_by_test_id('slot-09:00')
                expect(slot).to_be_visible()
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                slot.click()
            desktop.get_by_test_id('confirm').click()
            expect(desktop.get_by_test_id('booking-1')).to_be_visible()
            with mobile.expect_response('**/api/book') as conflict:
                mobile.get_by_test_id('confirm').click()
            assert conflict.value.status == 409
            expect(mobile.get_by_test_id('booking-1')).to_have_count(0)
            desktop.get_by_test_id('retry').click()
            expect(desktop.get_by_test_id('reminder-1')).to_be_visible()
            stop()
            server = make_server(port, db)
            thread = start()
            desktop.reload()
            expect(desktop.get_by_test_id('reminder-1')).to_have_count(1)
            desktop.get_by_test_id('cancel-1').click()
            expect(desktop.get_by_test_id('slot-09:00')).to_be_enabled()
            mobile.get_by_test_id('refresh').click()
            mobile.get_by_test_id('slot-09:00').click()
            with mobile.expect_response('**/api/book') as rebook:
                mobile.get_by_test_id('confirm').click()
            assert rebook.value.status == 200
            booking, = rebook.value.json()['bookings']
            assert booking['slot'] == '09:00' and booking['id'] != 1
            row = f"booking-{booking['id']}"
            expect(mobile.get_by_test_id(row)).to_be_visible()
            desktop.reload()
            expect(desktop.get_by_test_id('slot-09:30')).to_be_visible()
            expect(desktop.get_by_test_id(row)).to_have_count(0)
            assert not errors, errors
            print('PASS desktop and mobile: conflict, retry, restart, cancel, rebook, privacy')
        finally:
            stop()
            browser.close()


if __name__ == '__main__':
    run()
