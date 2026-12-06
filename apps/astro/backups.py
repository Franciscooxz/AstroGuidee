"""Copias portables de base e imágenes referenciadas; restaurar solo a destinos nuevos."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.core.files.storage import default_storage

from .models import Card, Question


def digest(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def pg_env(config):
    env = os.environ.copy()
    for key, setting in [
        ("PGHOST", "HOST"),
        ("PGPORT", "PORT"),
        ("PGUSER", "USER"),
        ("PGPASSWORD", "PASSWORD"),
        ("PGDATABASE", "NAME"),
    ]:
        env[key] = str(config.get(setting) or "")
    env["PGSSLMODE"] = config.get("OPTIONS", {}).get("sslmode", "prefer")
    env["PGCONNECT_TIMEOUT"] = "15"
    return env


def pg_run(command, config, output=None):
    if not shutil.which(command[0]):
        raise ValueError(
            f"Instala el cliente PostgreSQL que incluye {command[0]} (misma versión principal o posterior al servidor)."
        )
    result = subprocess.run(
        command,
        env=pg_env(config),
        stdout=output or subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        timeout=600,
    )
    if result.returncode:
        raise ValueError(
            f"{command[0]} falló; verifica conectividad, permisos y versión del cliente. No se considera una copia/restauración válida."
        )


def backup_bundle(destination):
    destination = Path(destination).resolve()
    if destination.exists():
        raise ValueError("El destino ya existe; usa un nombre nuevo.")
    if any(
        destination.is_relative_to(Path(folder).resolve())
        for folder in (settings.MEDIA_ROOT, settings.STATIC_ROOT)
    ):
        raise ValueError(
            "Las copias contienen datos privados; no pueden guardarse en media/static."
        )
    config = settings.DATABASES["default"]
    engine = "sqlite" if config["ENGINE"].endswith("sqlite3") else "postgresql"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        database = root / "database.dump"
        if engine == "sqlite":
            with (
                closing(sqlite3.connect(config["NAME"])) as source,
                closing(sqlite3.connect(database)) as target,
            ):
                source.backup(target)
        else:
            with database.open("wb") as output:
                pg_run(["pg_dump", "--format=custom", "--no-owner", "--no-acl"], config, output)
        entries = {"database.dump": database}
        names = set(
            Card.objects.exclude(image="")
            .exclude(image__isnull=True)
            .values_list("image", flat=True)
        )
        names.update(
            Question.objects.exclude(image="")
            .exclude(image__isnull=True)
            .values_list("image", flat=True)
        )
        for index, name in enumerate(sorted(names)):
            safe_name(name)
            local = root / f"image-{index}"
            with default_storage.open(name, "rb") as source, local.open("wb") as target:
                shutil.copyfileobj(source, target)
            entries["media/" + name] = local
        manifest = {
            "format": 1,
            "engine": engine,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "files": {name: digest(path) for name, path in entries.items()},
        }
        destination.parent.mkdir(parents=True, exist_ok=True)
        # 'x' impide sobrescribir una copia existente incluso con otra tarea simultánea.
        with destination.open("xb") as output:
            os.chmod(destination, 0o600)
            try:
                with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr("manifest.json", json.dumps(manifest))
                    for name, path in entries.items():
                        archive.write(path, name)
            except Exception:
                output.close()
                destination.unlink(missing_ok=True)
                raise
    return manifest


def safe_name(name):
    path = PurePosixPath(name)
    if not name or path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
        raise ValueError("Ruta no válida en la copia.")


def verify_bundle(bundle, root):
    with zipfile.ZipFile(bundle) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        if manifest.get("format") != 1 or manifest.get("engine") not in {"sqlite", "postgresql"}:
            raise ValueError("Formato de copia no admitido.")
        files = manifest["files"]
        if "database.dump" not in files or set(archive.namelist()) != set(files) | {
            "manifest.json"
        }:
            raise ValueError("La copia está incompleta o contiene entradas inesperadas.")
        for name, expected in files.items():
            safe_name(name)
            if name != "database.dump" and not name.startswith("media/"):
                raise ValueError("Entrada inesperada en la copia.")
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(name) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            if digest(target) != expected:
                raise ValueError("La integridad de la copia no coincide.")
    return manifest


def restore_bundle(bundle, media_destination, database_destination=None, pg_config=None):
    media_destination = Path(media_destination).resolve()
    if media_destination.exists() or media_destination == Path(settings.MEDIA_ROOT).resolve():
        raise ValueError("Las imágenes deben restaurarse en una carpeta nueva y aislada.")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        manifest = verify_bundle(bundle, root)
        database = root / "database.dump"
        if manifest["engine"] == "sqlite":
            if not database_destination:
                raise ValueError("Especifica --database-path para la restauración SQLite.")
            destination = Path(database_destination).resolve()
            if (
                destination.exists()
                or destination == Path(settings.DATABASES["default"]["NAME"]).resolve()
            ):
                raise ValueError("La base de destino debe ser un archivo nuevo.")
            with closing(sqlite3.connect(database)) as restored:
                if restored.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("La base de la copia está dañada.")
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("xb") as output, database.open("rb") as source:
                os.chmod(destination, 0o600)
                shutil.copyfileobj(source, output)
        else:
            if not pg_config or pg_config["NAME"] == settings.DATABASES["default"]["NAME"]:
                raise ValueError("RESTORE_DATABASE_URL debe apuntar a otra base vacía.")
            import psycopg2

            env = pg_env(pg_config)
            with closing(
                psycopg2.connect(
                    host=env["PGHOST"],
                    port=env["PGPORT"] or 5432,
                    dbname=env["PGDATABASE"],
                    user=env["PGUSER"],
                    password=env["PGPASSWORD"],
                    sslmode=env["PGSSLMODE"],
                    connect_timeout=15,
                )
            ) as target:
                with target.cursor() as cursor:
                    cursor.execute(
                        "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'"
                    )
                    if cursor.fetchone()[0]:
                        raise ValueError("La base de destino no está vacía.")
            pg_run(
                [
                    "pg_restore",
                    "--exit-on-error",
                    "--single-transaction",
                    "--no-owner",
                    "--no-acl",
                    "--dbname",
                    pg_config["NAME"],
                    str(database),
                ],
                pg_config,
            )
        media_destination.mkdir(parents=True)
        if (root / "media").exists():
            shutil.copytree(root / "media", media_destination, dirs_exist_ok=True)
    return manifest
