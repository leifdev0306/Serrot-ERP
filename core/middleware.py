"""Middleware de seguridad y red de seguridad de login."""
from django.conf import settings
from django.contrib.auth.views import redirect_to_login


class LoginRequiredMiddleware:
    """Redirige usuarios anónimos fuera de las rutas públicas."""

    EXEMPT_PREFIXES = (
        '/login/',
        '/logout/',
        '/admin/',
        '/static/',
        '/media/',
        '/webhooks/',
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            not request.user.is_authenticated
            and not request.path.startswith(self.EXEMPT_PREFIXES)
        ):
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        return self.get_response(request)
