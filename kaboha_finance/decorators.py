from django.contrib.auth.decorators import user_passes_test


def staff_required(view_func):
    """Require an authenticated staff user and send failures to Cafena login."""
    return user_passes_test(
        lambda user: user.is_authenticated and user.is_staff,
        login_url='login',
    )(view_func)
