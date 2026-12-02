from functools import wraps

from django.core.exceptions import PermissionDenied
from django.contrib.auth.decorators import login_required

def admin_required(view_func):

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.es_admin:
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return _wrapped

def superadmin_required(view_func):

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.es_superadmin:
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return _wrapped

def personal_required(view_func):

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.es_personal:
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return _wrapped