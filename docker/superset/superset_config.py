import os

SECRET_KEY = os.environ.get("SUPERSET_SECRET_KEY", "change_me")
SQLALCHEMY_DATABASE_URI = os.environ.get("SQLALCHEMY_DATABASE_URI")
ENABLE_PROXY_FIX = True
PREFERRED_URL_SCHEME = "https"
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"

FEATURE_FLAGS = {
    "DASHBOARD_NATIVE_FILTERS": True,
    "ENABLE_TEMPLATE_PROCESSING": True,
}

# Gold dashboard data only. Keep all other datasets uncached as before.
from flask import has_request_context as _gold_has_request, request as _gold_request
from flask_caching.backends.filesystemcache import FileSystemCache as _GoldFileCache


class GoldOnlyFileSystemCache(_GoldFileCache):
    @staticmethod
    def _gold_allowed():
        if not _gold_has_request():
            return False
        body = _gold_request.get_json(silent=True)
        if not isinstance(body, dict):
            return False
        datasource = body.get('datasource')
        if not isinstance(datasource, dict) or datasource.get('type') != 'table':
            return False
        return type(datasource.get('id')) is int and datasource['id'] in {30, 32, 34, 35, 36}

    def get(self, key):
        return super().get(key) if key == getattr(self, '_fs_count_file', None) or self._gold_allowed() else None

    def set(self, key, value, timeout=None, **kwargs):
        allowed = kwargs.get('mgmt_element') is True or self._gold_allowed()
        return super().set(key, value, timeout, **kwargs) if allowed else False

    def add(self, key, value, timeout=None):
        return super().add(key, value, timeout) if self._gold_allowed() else False


DATA_CACHE_CONFIG = {
    'CACHE_TYPE': 'superset_config.GoldOnlyFileSystemCache',
    'CACHE_DIR': '/tmp/koin-gold-query-cache',
    'CACHE_DEFAULT_TIMEOUT': 60,
    'CACHE_THRESHOLD': 500,
    'CACHE_MODE': 0o600,
    'CACHE_IGNORE_ERRORS': False,
}
