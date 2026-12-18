import os
from pathlib import Path
from urllib.parse import urlsplit

import dj_database_url
from dotenv import load_dotenv
from django.core.exceptions import ImproperlyConfigured


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

DEBUG = os.getenv('PORTAL_DEBUG', 'True').strip().lower() in {'1', 'true', 'yes', 'on'}
SECRET_KEY = os.getenv('PORTAL_SECRET_KEY', '').strip()
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured('PORTAL_SECRET_KEY must be configured when PORTAL_DEBUG is false.')
    SECRET_KEY = 'insecure-local-technician-portal-key'

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv('PORTAL_ALLOWED_HOSTS', '').split(',')
    if host.strip()
]
if DEBUG:
    ALLOWED_HOSTS.extend(('localhost', '127.0.0.1'))
if not DEBUG and not ALLOWED_HOSTS:
    raise ImproperlyConfigured('Configure PORTAL_ALLOWED_HOSTS for the technician portal.')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'portal',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'portal_config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'portal_config.wsgi.application'
ASGI_APPLICATION = 'portal_config.asgi.application'

DATABASE_URL = os.getenv('PORTAL_DATABASE_URL', '').strip()
if DATABASE_URL:
    DATABASES = {
        'default': dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=600,
            ssl_require=not DEBUG,
        )
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'portal.sqlite3',
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Africa/Nairobi'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
STORAGES = {
    'staticfiles': {
        'BACKEND': (
            'django.contrib.staticfiles.storage.StaticFilesStorage'
            if DEBUG
            else 'whitenoise.storage.CompressedManifestStaticFilesStorage'
        ),
    },
}

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard'
LOGOUT_REDIRECT_URL = 'login'

MAIN_SITE_API_URL = os.getenv('MAIN_SITE_API_URL', 'http://127.0.0.1:8000').strip().rstrip('/')
TECHNICIAN_API_KEY = os.getenv('TECHNICIAN_API_KEY', '').strip()
api_url = urlsplit(MAIN_SITE_API_URL)
if api_url.scheme not in {'http', 'https'} or not api_url.hostname:
    raise ImproperlyConfigured('MAIN_SITE_API_URL must be an absolute HTTP or HTTPS URL.')
if not DEBUG and api_url.scheme != 'https':
    raise ImproperlyConfigured('MAIN_SITE_API_URL must use HTTPS outside local development.')
if not DEBUG and not TECHNICIAN_API_KEY:
    raise ImproperlyConfigured('TECHNICIAN_API_KEY must be configured for the technician portal.')

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = os.getenv('SECURE_SSL_REDIRECT', 'True').strip().lower() in {'1', 'true', 'yes', 'on'}
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 3600
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
