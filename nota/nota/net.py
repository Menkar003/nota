"""Запросы в сеть с оглядкой: только https (и после переадресации тоже) и не больше обещанного.

Чужой или взломанный сайт может ответить чем угодно: бесконечным файлом, адресом file:///… — нота от этого не должна ни зависнуть, ни прочитать твои файлы.
"""
import http.client
import json
import time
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


class _None(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None                      # наш сервер никуда не пересылает


def ask(url: str, body: bytes | None = None, headers: dict | None = None, limit: int = 100_000, timeout: float = 8) -> tuple[int, bytes]:
    """Спросить (или с body — отправить) без переадресаций. → (код, ответ); timeout — и на весь ответ целиком."""
    _https(url)
    till = time.monotonic() + timeout
    req = urllib.request.Request(url, data=body, headers=headers or {}, method="GET" if body is None else "POST")
    try:
        r = urllib.request.build_opener(_None).open(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        e.close()
        return e.code, b""
    except (http.client.HTTPException, ValueError) as e:       # ответ не по правилам — та же беда с сетью
        raise urllib.error.URLError(type(e).__name__) from None
    with r:
        data = b""
        try:
            while part := r.read1(65536):
                data += part
                if len(data) > limit or time.monotonic() > till:
                    raise urllib.error.URLError("ответ больше или дольше обещанного")
        except (http.client.HTTPException, ValueError) as e:
            raise urllib.error.URLError(type(e).__name__) from None
        return r.status, data
