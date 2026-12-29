from __future__ import annotations

import sys
import types
from unittest.mock import Mock, patch

from ipv8.test.base import TestBase

import run_tribler
from tribler.test_unit.mocks import MockTriblerConfigManager


class TestMacosDockIcon(TestBase):
    """
    Tests for the macOS Dock icon helpers in the Tribler launcher.
    """

    def test_set_macos_dock_icon_hidden_ignores_other_platforms(self) -> None:
        """
        Test if changing the Dock icon visibility is a no-op outside macOS.
        """
        with patch.object(run_tribler.sys, "platform", "linux"):
            run_tribler.set_macos_dock_icon_hidden(True)

    def test_set_macos_dock_icon_hidden_sets_activation_policy(self) -> None:
        """
        Test if hiding and showing the Dock icon sets the matching activation policy.
        """
        app = Mock()
        appkit = types.ModuleType("AppKit")
        appkit.NSApplication = Mock()
        appkit.NSApplication.sharedApplication.return_value = app
        appkit.NSApplicationActivationPolicyAccessory = "accessory"
        appkit.NSApplicationActivationPolicyRegular = "regular"

        with patch.object(run_tribler.sys, "platform", "darwin"), patch.dict(sys.modules, {"AppKit": appkit}):
            run_tribler.set_macos_dock_icon_hidden(True)
            app.setActivationPolicy_.assert_called_once_with("accessory")

            run_tribler.set_macos_dock_icon_hidden(False)
            app.setActivationPolicy_.assert_called_with("regular")

    def test_register_macos_dock_icon_setting_applies_startup_and_changes(self) -> None:
        """
        Test if the startup value is applied and later changes update the Dock icon.
        """
        config = MockTriblerConfigManager()
        config.set("hide_dock_icon", True)

        with patch.object(run_tribler.sys, "platform", "darwin"), patch.object(
            run_tribler, "set_macos_dock_icon_hidden"
        ) as set_hidden:
            run_tribler.register_macos_dock_icon_setting(config)
            set_hidden.assert_called_once_with(True)
            set_hidden.reset_mock()

            config.set("hide_dock_icon", True)
            set_hidden.assert_not_called()

            config.set("hide_dock_icon", False)
            set_hidden.assert_called_once_with(False)

    def test_register_macos_dock_icon_setting_ignores_other_platforms(self) -> None:
        """
        Test if registering the setting is a no-op outside macOS.
        """
        config = MockTriblerConfigManager()
        config.set("hide_dock_icon", True)

        with patch.object(run_tribler.sys, "platform", "linux"), patch.object(
            run_tribler, "set_macos_dock_icon_hidden"
        ) as set_hidden:
            run_tribler.register_macos_dock_icon_setting(config)
            config.set("hide_dock_icon", False)
            set_hidden.assert_not_called()
