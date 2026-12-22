import logging

from django.http import Http404
from django.utils.deprecation import MiddlewareMixin


logger = logging.getLogger('django.request')


class ExceptionLoggingMiddleware(MiddlewareMixin):
    def process_exception(self, request, exception):
        if isinstance(exception, Http404):
            return None

        logger.error(
            'Unhandled exception for %s %s',
            request.method,
            request.path,
            exc_info=(type(exception), exception, exception.__traceback__),
        )
