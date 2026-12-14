"""Test runner with test-only settings.

* Two-factor sign-in is switched OFF by default: most tests use
  ``client.force_login(admin)`` to test business features. The MFA tests
  (accounts.tests.TwoFactorSignInTests) switch it back on with override_settings.
* An in-memory cache replaces the shared file cache, so tests never read or write
  the cache used by the running application, and counters (e.g. the export rate
  limit) cannot leak from one test run into the next.
"""
from django.test.runner import DiscoverRunner
from django.test.utils import override_settings

TEST_SETTINGS = {
    "PORR_MFA_REQUIRED_ROLES": [],
    "CACHES": {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "porr-tests"}},
}


class PorrTestRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        self._test_settings = override_settings(**TEST_SETTINGS)
        self._test_settings.enable()

    def teardown_test_environment(self, **kwargs):
        self._test_settings.disable()
        super().teardown_test_environment(**kwargs)
