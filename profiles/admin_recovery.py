import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .forms import AdminRecoveryForm


def _recovery_marker_key(token):
    marker = hashlib.sha256(f'lash-haven-admin-recovery:{token}'.encode()).hexdigest()
    return marker[:32]


@never_cache
@require_http_methods(['GET', 'POST'])
def recover_admin_password(request):
    recovery_token = settings.ADMIN_RECOVERY_TOKEN
    username = settings.ADMIN_RECOVERY_USERNAME
    if len(recovery_token) < 32 or not username:
        raise Http404

    marker_key = _recovery_marker_key(recovery_token)
    if Session.objects.filter(session_key=marker_key).exists():
        raise Http404

    user_model = get_user_model()
    user = user_model.objects.filter(username=username).first()
    form = AdminRecoveryForm(user, request.POST or None)
    if request.method == 'POST':
        submitted_token = form.data.get('recovery_token', '')
        if not secrets.compare_digest(submitted_token, recovery_token):
            form.add_error('recovery_token', 'The recovery token is invalid.')
        elif form.is_valid():
            try:
                with transaction.atomic():
                    Session.objects.create(
                        session_key=marker_key,
                        session_data='',
                        expire_date=timezone.now() + timedelta(days=3650),
                    )
                    if user is None:
                        user_model.objects.create_superuser(
                            username=username,
                            email='',
                            password=form.cleaned_data['new_password'],
                        )
                    else:
                        if not user.is_active:
                            raise Http404
                        user.is_staff = True
                        user.is_superuser = True
                        user.set_password(form.cleaned_data['new_password'])
                        user.save(update_fields=[
                            'is_staff',
                            'is_superuser',
                            'password',
                        ])
            except IntegrityError:
                raise Http404
            return render(
                request,
                'profiles/admin_recovery.html',
                {'success': True},
            )

    return render(request, 'profiles/admin_recovery.html', {'form': form})
