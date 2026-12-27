"""Conexiones HTTP reutilizadas por hilo; sin reintentos de escrituras."""
from threading import local
import requests

_local = local()
TIMEOUT = (3, 6)


def sesion():
    if not hasattr(_local, "sesion"):
        _local.sesion = requests.Session()
    return _local.sesion


def request(method, url, **kwargs):
    kwargs.setdefault("timeout", TIMEOUT)
    return sesion().request(method, url, **kwargs)


def get(url, **kwargs):
    return request("GET", url, **kwargs)


def post(url, **kwargs):
    return request("POST", url, **kwargs)


def delete(url, **kwargs):
    return request("DELETE", url, **kwargs)
