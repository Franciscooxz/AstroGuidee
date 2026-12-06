"""Adaptadores HTTP para operaciones transaccionales."""

from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .. import attempts
from ..economy import OperationError
from ..security import rate_limit, validated_answers


def finish_response(request, kind, target_id):
    try:
        return JsonResponse(attempts.finish(request, kind, target_id))
    except OperationError as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status)


@require_POST
@rate_limit("draft", limit=90, window=60)
@validated_answers
def save_attempt(request, pk):
    try:
        return JsonResponse(attempts.save_draft(request, pk))
    except OperationError as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status)
