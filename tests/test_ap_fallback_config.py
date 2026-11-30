"""`wifi_auto_ap_fallback: false` must stop Ragnar from turning the Wi-Fi radio
into a hotspot on its own. The endless loop used to ignore it, so a host with no
internet (a lab LAN, or a laptop/handheld running Ragnar in a container with
host networking) had its Wi-Fi address flushed when the AP was set up.

A hotspot the user asks for from the web UI still starts."""

from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def wm():
    from wifi_manager import WiFiManager
    shared = MagicMock()
    shared.config = {'wifi_ap_ssid': 'Ragnar', 'wifi_ap_password': 'x',
                     'wifi_default_interface': 'auto',
                     'wifi_auto_ap_fallback': False}
    shared.storage_manager = None
    shared.currentdir = '/tmp'
    with patch('wifi_manager.detect_wifi_interface', return_value='wlan0'), \
         patch('wifi_manager.get_db', return_value=None), \
         patch.object(WiFiManager, 'setup_ap_logger'), \
         patch.object(WiFiManager, 'load_wifi_config'):
        m = WiFiManager(shared)
    m.ap_logger = MagicMock()
    m.logger = MagicMock()
    m.wifi_connected = True
    m.disconnect_wifi = MagicMock()
    m.start_ap_mode = MagicMock(return_value=True)
    return m


def test_automatic_fallback_is_skipped_when_disabled(wm):
    wm._endless_loop_start_ap_mode()
    assert not wm.start_ap_mode.called
    assert not wm.ap_mode_active


def test_automatic_fallback_still_runs_by_default(wm):
    del wm.shared_data.config['wifi_auto_ap_fallback']
    wm._endless_loop_start_ap_mode()
    assert wm.start_ap_mode.called


def test_failed_validation_keeps_wifi_when_fallback_disabled(wm):
    """Every validation failing (no internet) used to disconnect, then start the AP."""
    wm.wifi_validation_retries = 2
    wm.wifi_validation_retry_interval = 0
    wm.check_wifi_connection = MagicMock(return_value=False)
    wm._perform_wifi_validation()
    assert not wm.disconnect_wifi.called
    assert not wm.start_ap_mode.called


def test_web_request_starts_ap_even_when_fallback_disabled(wm):
    wm.endless_loop_active = True
    wm._refuse_ap_if_unsupported = MagicMock(return_value=False)
    wm.enable_ap_mode_from_web()
    assert wm.start_ap_mode.called
