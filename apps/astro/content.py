"""Publicación explícita de versiones del repositorio; nunca durante migrate."""

import hashlib
import json
import re
from pathlib import Path

from django.db import transaction

from .models import ContentRelease, JobState


def read_release(version):
    if not re.fullmatch(r"[0-9][0-9A-Za-z._-]{0,79}", version):
        raise ValueError("Versión inválida.")
    path = Path(__file__).with_name("content_versions") / (version + ".json")
    raw = path.read_bytes()
    payload = json.loads(raw)
    if payload["version"] != version:
        raise ValueError("El identificador del archivo no coincide.")
    return payload, hashlib.sha256(raw).hexdigest()


@transaction.atomic
def apply_release(version, dry_run=False):
    from .path_build import load_learning_path

    payload, checksum = read_release(version)
    JobState.objects.get_or_create(name="content")
    JobState.objects.select_for_update().get(name="content")
    release = ContentRelease.objects.filter(pk=version).first()
    if release:
        if release.checksum != checksum:
            raise ValueError("Una versión aplicada no puede modificarse; crea otra versión.")
        return False
    load_learning_path(payload=payload)
    ContentRelease.objects.create(version=version, checksum=checksum)
    if dry_run:
        transaction.set_rollback(True)
    return True
