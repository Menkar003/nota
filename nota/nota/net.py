"""Запросы в сеть с оглядкой: только https (и после переадресации тоже) и не больше обещанного.

Чужой или взломанный сайт может ответить чем угодно: бесконечным файлом, адресом file:///… — нота от этого не должна ни зависнуть, ни прочитать твои файлы.
"""
import json
import urllib.error
import urllib.request


def _https(url: str):
    if not url.lower().startswith("https://"):
        raise urllib.error.URLError("адрес не https")


class _Only(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _https(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, limit: int, timeout: float = 15, headers: dict | None = None) -> bytes:
    _https(url)
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.build_opener(_Only).open(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise urllib.error.URLError("ответ больше обещанного")       # OSError: как и любая беда с сетью
    return data


def fetch_json(url: str, timeout: float = 15, headers: dict | None = None, limit: int = 5_000_000):
    return json.loads(fetch(url, limit, timeout, headers).decode())
