from functools import wraps

from django.core.exceptions import PermissionDenied
from django.contrib.auth.decorators import login_required

def _requiere(propiedad):
    def decorador(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not getattr(request.user, propiedad):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorador


admin_required = _requiere("es_admin")
superadmin_required = _requiere("es_superadmin")
maestro_required = _requiere("es_maestro")
personal_required = _requiere("es_personal")