"""Validación de peticiones y límites compartidos en la base de datos."""

import hashlib
import ipaddress
import json
import logging
import unicodedata
import urllib.parse
import urllib.request
from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.db.models import F
from django.http import HttpResponse, JsonResponse
from django.utils import timezone

from .models import RateLimitBucket

HONEYPOT_FIELD = "website"
logger = logging.getLogger(__name__)


def client_ip(request):
    """Ignora XFF salvo que el emisor inmediato sea un proxy configurado."""
    try:
        peer = ipaddress.ip_address(request.META.get("REMOTE_ADDR", ""))
    except ValueError:
        return "unknown"
    networks = [ipaddress.ip_network(net) for net in settings.TRUSTED_PROXY_CIDRS]

    def trusted(address):
        return any(address in net for net in networks)

    if not trusted(peer):
        return str(peer)
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if not forwarded or len(forwarded) > 2048:
        return str(peer)
    try:
        chain = [ipaddress.ip_address(part.strip()) for part in forwarded.split(",")]
    except ValueError:
        return str(peer)
    for address in reversed(chain):
        if not trusted(address):
            return str(address)
    return str(peer)


def _too_many(request, window):
    msg = "Demasiados intentos. Espera un momento e intenta de nuevo."
    if (
        request.content_type == "application/json"
        or request.headers.get("x-requested-with") == "XMLHttpRequest"
    ):
        response = JsonResponse({"error": msg}, status=429)
    else:
        response = HttpResponse(msg, status=429, content_type="text/plain; charset=utf-8")
    response["Retry-After"] = str(window)
    return response


def _consume(scope, identity, limit, window):
    key = hashlib.sha256(f"{scope}:{identity}".encode()).hexdigest()
    now = timezone.now()
    expiry = now + timedelta(seconds=window)
    RateLimitBucket.objects.get_or_create(key=key, defaults={"expires_at": expiry})
    bucket = RateLimitBucket.objects.filter(key=key)
    bucket.filter(expires_at__lte=now).update(count=0, expires_at=expiry)
    # Incremento condicional atómico compartido por todos los workers.
    return bool(bucket.filter(expires_at__gt=now, count__lt=limit).update(count=F("count") + 1))


def rate_limit(scope, limit, window, methods=("POST",), account_field=None):
    """Limita por IP y también por usuario/cuenta cuando corresponde."""

    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.method in methods:
                identities = [f"ip:{client_ip(request)}"]
                if request.user.is_authenticated:
                    identities.append(f"user:{request.user.pk}")
                if account_field:
                    account = (
                        unicodedata.normalize("NFKC", request.POST.get(account_field, ""))
                        .strip()
                        .casefold()
                    )
                    if account:
                        identities.append(f"account:{account}")
                for identity in identities:
                    if not _consume(scope, identity, limit, window):
                        return _too_many(request, window)
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


def json_object(request):
    if request.content_type != "application/json":
        raise ValueError("Se requiere application/json.")
    if len(request.body) > 65536:
        raise ValueError("La petición es demasiado grande.")
    try:
        payload = json.loads(request.body)
    except (ValueError, RecursionError):
        raise ValueError("JSON inválido.") from None
    if not isinstance(payload, dict):
        raise ValueError("Se requiere un objeto JSON.")
    return payload


def validated_answers(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        try:
            request.json_payload = json_object(request)
            answers = request.json_payload.get("answers")
            if not isinstance(answers, dict) or len(answers) > 500:
                raise ValueError("answers debe ser un objeto de hasta 500 respuestas.")
            for key, value in answers.items():
                if (
                    not key.isascii()
                    or not key.isdecimal()
                    or len(key) > 19
                    or not 0 < int(key) < 2**63
                    or str(int(key)) != key
                ):
                    raise ValueError("Identificador de pregunta inválido.")
                if type(value) not in (str, int) or len(str(value)) > 500:
                    raise ValueError("Respuesta inválida: usa texto o un identificador.")
            request.answers = answers
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        return view(request, *args, **kwargs)

    return wrapped


def honeypot_tripped(request):
    return bool(request.POST.get(HONEYPOT_FIELD, "").strip())


def turnstile_ok(request):
    """Con CAPTCHA configurado, un fallo de verificación impide el registro."""
    secret = settings.TURNSTILE_SECRET
    if not secret:
        return True
    token = request.POST.get("cf-turnstile-response", "")
    if not token:
        return False
    try:
        data = urllib.parse.urlencode(
            {"secret": secret, "response": token, "remoteip": client_ip(request)}
        ).encode()
        req = urllib.request.Request(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify", data=data
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.load(resp).get("success") is True
    except Exception:
        logger.warning("No se pudo verificar Turnstile.")
        return False
