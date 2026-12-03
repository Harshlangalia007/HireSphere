"""Tests for Feature 01 (core layout and landing page)."""

from django.test import SimpleTestCase
from django.urls import reverse


class HomeViewTests(SimpleTestCase):
    """Verify landing page routing and Bootstrap 5 base template rendering."""

    def test_home_page_renders_successfully(self):
        response = self.client.get(reverse("core:home"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "core/home.html")
        self.assertTemplateUsed(response, "base/base.html")
        self.assertContains(response, "HireSphere")
        self.assertContains(response, "Hybrid Job Portal")
