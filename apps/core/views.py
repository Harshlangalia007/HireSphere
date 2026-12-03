"""Views for the core application."""

from django.views.generic import TemplateView


class HomeView(TemplateView):
    """Public landing page introducing HireSphere."""

    template_name = "core/home.html"
