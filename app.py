from __future__ import annotations

import io
import os
import re
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

try:
    from dotenv import load_dotenv, set_key

    load_dotenv()
except ImportError:
    set_key = None

from flask import Flask, jsonify, render_template, request, send_file, send_from_directory
from werkzeug.utils import secure_filename

import tools
from agent import Agent
from download_and_check_model import DEFAULT_MODEL_FILE, DEFAULT_MODEL_REPO

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

agent = Agent()

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
app.json.ensure_ascii = False

_DEFAULT_THREADS = str(max(1, min(8, (os.cpu_count() or 4) // 2)))

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".avif"}
IMPORT_SUFFIXES = IMAGE_SUFFIXES | {".md"}
MAX_IMPORT_BYTES = 64 * 1024 * 1024
MAX_IMPORT_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
MAX_IMPORT_ENTRIES = 2000
MAX_IMAGE_BYTES = 16 * 1024 * 1024
IMPORT_PREFIX = "study_cards"

# Chat history is client-supplied, so validate and bound it before handing it to
# the model. 20 turns = 40 messages; only the newest messages are kept.
MAX_CHAT_HISTORY_MESSAGES = 40
MAX_CHAT_HISTORY_CONTENT_CHARS = 8000
CHAT_ROLES = {"user", "assistant"}

CONFIG_GROUPS = [
    {
        "name": "Web search",
        "fields": [
            {
                "key": "BRAVE_API_KEY",
                "label": "Brave Search API key",
                "type": "secret",
                "default": "",
                "hint": "Optional. DuckDuckGo works without a key. Free keys: brave.com/search/api",
            },
            {
                "key": "MAX_SOURCES",
                "label": "Max sources",
                "type": "int",
                "default": "5",
                "min": 1,
                "max": 10,
                "hint": "Sources cited in the answer; the same number of top pages is read in full.",
            },
            {
                "key": "SOURCE_EXCERPT_CHARS",
                "label": "Source excerpt chars",
                "type": "int",
                "default": "1400",
                "min": 200,
                "max": 6000,
                "hint": "Characters of each page sent to the summarizer.",
            },
            {
                "key": "SOURCE_SUMMARY_CHARS",
                "label": "Summary safety cap",
                "type": "int",
                "default": "500",
                "min": 100,
                "max": 2000,
                "hint": "Hard ceiling per summary. The model decides how short to make it.",
            },
            {
                "key": "HTTP_TIMEOUT",
                "label": "HTTP timeout (seconds)",
                "type": "int",
                "default": "10",
                "min": 1,
                "max": 120,
                "hint": "Timeout for search and page requests.",
            },
        ],
    },
    {
        "name": "Model",
        "hint": "Model and server settings apply after a restart.",
        "restart": True,
        "fields": [
            {
                "key": "MODEL_REPO",
                "label": "Model repository",
                "type": "text",
                "default": DEFAULT_MODEL_REPO,
                "hint": "Hugging Face repo (owner/name). Model name is derived from it.",
            },
            {
                "key": "MAX_TOKENS",
                "label": "Max answer tokens",
                "type": "int",
                "default": "350",
                "min": 64,
                "max": 4096,
                "hint": "Longest answer the model may generate.",
                "restart": False,
            },
            {
                "key": "MODEL_FILE",
                "label": "Model file",
                "type": "text",
                "default": DEFAULT_MODEL_FILE,
                "hint": "GGUF file downloaded from the repository.",
            },
            {
                "key": "LLAMA_SERVER_HOST",
                "label": "llama.cpp host",
                "type": "text",
                "default": "127.0.0.1",
                "hint": "Address where run.sh starts the llama.cpp server.",
            },
            {
                "key": "LLAMA_SERVER_PORT",
                "label": "llama.cpp port",
                "type": "int",
                "default": "5001",
                "min": 1,
                "max": 65535,
                "hint": "Port used by the llama.cpp server and the app's HTTP client.",
            },
            {
                "key": "N_CTX",
                "label": "Context window",
                "type": "int",
                "default": "16384",
                "min": 512,
                "max": 32768,
                "hint": "Total context tokens available to the model.",
            },
            {
                "key": "N_THREADS",
                "label": "CPU threads",
                "type": "int",
                "default": _DEFAULT_THREADS,
                "min": 1,
                "max": 64,
                "hint": "CPU threads used for inference.",
            },
            {
                "key": "N_GPU_LAYERS",
                "label": "GPU layers",
                "type": "int",
                "default": "0",
                "min": 0,
                "max": 128,
                "hint": "Layers offloaded to the GPU. 0 means CPU only.",
            },
            {
                "key": "N_BATCH",
                "label": "Batch size",
                "type": "int",
                "default": "512",
                "min": 32,
                "max": 4096,
                "hint": "Prompt batch size used by llama.cpp.",
            },
        ],
    },
    {
        "name": "Server",
        "hint": "Applied after a restart.",
        "restart": True,
        "fields": [
            {
                "key": "FLASK_RUN_HOST",
                "label": "Host",
                "type": "text",
                "default": "127.0.0.1",
                "hint": "Network interface the server listens on.",
            },
            {
                "key": "FLASK_RUN_PORT",
                "label": "Port",
                "type": "int",
                "default": "5000",
                "min": 1,
                "max": 65535,
                "hint": "Port the server listens on.",
            },
            {
                "key": "FLASK_DEBUG",
                "label": "Debug mode",
                "type": "bool",
                "default": "0",
                "hint": "Enables the Flask debug reloader.",
            },
        ],
    },
]


def _config_fields() -> dict:
    fields: dict[str, dict] = {}
    for group in CONFIG_GROUPS:
        for field in group["fields"]:
            fields[field["key"]] = {
                **field,
                "restart": field.get("restart", group.get("restart", False)),
            }
    return fields


def _normalize_setting(field, raw) -> tuple[str | None, str]:
    value = str(raw).strip()
    kind = field["type"]
    if kind == "bool":
        lowered = value.lower()
        if lowered in {"1", "true", "yes", "on"}:
            return None, "1"
        if lowered in {"0", "false", "no", "off", ""}:
            return None, "0"
        return "must be a boolean", value
    if kind == "int":
        try:
            number = int(value)
        except ValueError:
            return "must be a whole number", value
        if number < field["min"] or number > field["max"]:
            return f"must be between {field['min']} and {field['max']}", value
        return None, str(number)
    if not value and field["key"] != "BRAVE_API_KEY":
        return "cannot be empty", value
    if len(value) > 200:
        return "is too long (max 200 characters)", value
    return None, value


def _apply_live_config() -> None:
    tools.HTTP_TIMEOUT = float(os.environ.get("HTTP_TIMEOUT", "10"))


@app.errorhandler(413)
def payload_too_large(_error):
    limit = request.max_content_length
    if limit:
        return jsonify({"error": f"Upload is too large (max {max(1, limit // (1024 * 1024))} MB)."}), 413
    return jsonify({"error": "Upload is too large."}), 413


@app.get("/")
def index():
    return render_template(
        "index.html",
        model=agent.model_name,
        card_folders=_card_folders(),
    )


@app.get("/study_cards/<path:filename>")
def study_card(filename):
    return send_from_directory(str(tools.STUDY_CARDS_DIR), filename)


@app.get("/api/study-cards/export")
def export_study_cards():
    root = tools.STUDY_CARDS_DIR
    if not root.is_dir():
        return jsonify({"error": "No study_cards folder to export."}), 404

    archive = io.BytesIO()
    try:
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for path in sorted(root.rglob("*")):
                if not path.is_file() or path.is_symlink():
                    continue
                relative = path.relative_to(root)
                if any(part.startswith(".") for part in relative.parts):
                    continue
                bundle.write(path, f"study_cards/{relative.as_posix()}")
    except OSError as exc:
        return jsonify({"error": f"Could not export cards: {exc}"}), 500

    archive.seek(0)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return send_file(
        archive,
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"study_cards-{stamp}.zip",
    )


def _import_entry_path(info: zipfile.ZipInfo) -> str | None:
    """Return a safe path inside study_cards for a zip entry, or None to skip it."""
    name = info.filename
    if not name or name.endswith("/"):
        return None

    mode = (info.external_attr >> 16) & 0o170000
    if mode == 0o120000:
        raise ValueError("Archive contains a symbolic link.")

    if "\x00" in name or "\\" in name:
        raise ValueError(f'Archive contains an unsafe path: "{name}".')
    if name.startswith("/"):
        raise ValueError(f'Archive contains an absolute path: "{name}".')

    parts = name.split("/")
    if any(part in {"", ".", ".."} for part in parts) or ":" in parts[0]:
        raise ValueError(f'Archive contains an unsafe path: "{name}".')

    # Skip hidden files and macOS resource-fork folders (.DS_Store, __MACOSX/).
    if any(part.startswith(".") or part == "__MACOSX" for part in parts):
        return None

    # Archives made with the export button wrap everything in study_cards/.
    if len(parts) > 1 and parts[0] == IMPORT_PREFIX:
        parts = parts[1:]

    suffix = Path(parts[-1]).suffix.lower()
    if suffix not in IMPORT_SUFFIXES:
        raise ValueError(
            f'Archive contains "{name}", which is not a .md card or an image.'
        )

    relative = "/".join(parts)
    if len(relative) > 300:
        raise ValueError(f'Archive contains an overly long path: "{name}".')
    return relative


def _plan_import(bundle: zipfile.ZipFile) -> tuple[list[tuple[zipfile.ZipInfo, str]], int]:
    entries: list[tuple[zipfile.ZipInfo, str]] = []
    seen: set[str] = set()
    skipped = 0
    for info in bundle.infolist():
        relative = _import_entry_path(info)
        if relative is None:
            if not info.filename.endswith("/"):
                skipped += 1
            continue
        if relative in seen:
            raise ValueError(f'Archive contains "{relative}" more than once.')
        seen.add(relative)
        entries.append((info, relative))
    return entries, skipped


@app.post("/api/study-cards/import")
def import_study_cards():
    # Uploads are much larger than the JSON API payloads, so raise the cap for this route only.
    try:
        request.max_content_length = MAX_IMPORT_BYTES
    except AttributeError:  # Flask < 3.1 cannot override the limit per request
        pass

    upload = request.files.get("archive")
    if upload is None or not upload.filename:
        return jsonify({"error": "Choose a .zip file to import."}), 400
    if not upload.filename.lower().endswith(".zip"):
        return jsonify({"error": "Only .zip archives can be imported."}), 400

    overwrite = request.form.get("overwrite", "").strip().lower() in {"1", "true", "yes", "on"}

    data = upload.read()
    if not data:
        return jsonify({"error": "The archive is empty."}), 400

    try:
        bundle = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return jsonify({"error": "That file is not a valid .zip archive."}), 400

    with bundle:
        infos = bundle.infolist()
        if len(infos) > MAX_IMPORT_ENTRIES:
            return (
                jsonify({"error": f"Archive has too many files (max {MAX_IMPORT_ENTRIES})."}),
                400,
            )
        if sum(info.file_size for info in infos) > MAX_IMPORT_UNCOMPRESSED_BYTES:
            return jsonify({"error": "Archive is too large once unpacked (max 256 MB)."}), 400

        try:
            entries, skipped = _plan_import(bundle)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        if not entries:
            return jsonify({"error": "The archive has no .md cards or images to import."}), 400

        root = tools.STUDY_CARDS_DIR.resolve()
        try:
            root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return jsonify({"error": f"Could not create study_cards folder: {exc}"}), 500

        conflicts = sorted(relative for _, relative in entries if (root / relative).exists())
        if conflicts and not overwrite:
            return (
                jsonify(
                    {
                        "error": f"{len(conflicts)} file(s) already exist in study_cards.",
                        "conflicts": conflicts,
                    }
                ),
                409,
            )

        created: list[Path] = []
        cards = images = replaced = 0
        try:
            for info, relative in entries:
                destination = (root / relative).resolve()
                destination.relative_to(root)
                existed = destination.exists()
                destination.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(info) as source, destination.open("wb") as target:
                    shutil.copyfileobj(source, target)
                if not existed:
                    created.append(destination)
                if destination.suffix.lower() == ".md":
                    cards += 1
                else:
                    images += 1
                if existed:
                    replaced += 1
        except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
            for path in created:
                try:
                    path.unlink()
                except OSError:
                    pass
            return jsonify({"error": f"Could not import cards: {exc}"}), 500

    return jsonify(
        {
            "ok": True,
            "cards": cards,
            "images": images,
            "replaced": replaced,
            "skipped": skipped,
        }
    )


def _card_slug(content) -> str:
    for line in content.splitlines():
        stripped = line.lstrip()
        if not stripped.startswith("#"):
            continue
        title = stripped.lstrip("#").strip()
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60]
        if slug:
            return slug
        break
    return f"card-{datetime.now():%Y%m%d-%H%M%S}"


def _card_folders() -> list[str]:
    root = tools.STUDY_CARDS_DIR
    try:
        if not root.is_dir():
            return []
        return sorted(
            path.name
            for path in root.iterdir()
            if path.is_dir() and not path.name.startswith(".")
        )
    except OSError:
        return []


def _valid_card_name(name) -> bool:
    if not name or len(name) > 200 or name.startswith(".") or not name.lower().endswith(".md"):
        return False
    if "/" in name or "\\" in name or "\x00" in name:
        return False
    return not any(ord(char) < 32 for char in name)


@app.get("/api/study-cards")
def list_study_cards():
    root = tools.STUDY_CARDS_DIR
    cards = []
    try:
        if root.is_dir():
            for path in root.rglob("*"):
                if not path.is_file() or path.suffix.lower() != ".md":
                    continue
                relative = path.relative_to(root)
                if any(part.startswith(".") for part in relative.parts):
                    continue
                rel = relative.as_posix()
                folder = relative.parent.as_posix()
                cards.append(
                    {
                        "name": path.name,
                        "folder": "" if folder == "." else folder,
                        "path": rel,
                        "url": f"/study_cards/{quote(rel)}",
                    }
                )
    except OSError:
        pass
    cards.sort(key=lambda card: card["path"].lower())
    return jsonify({"cards": cards, "folders": _card_folders()})


@app.get("/api/study-cards/images")
def list_study_card_images():
    root = tools.STUDY_CARDS_DIR
    images = []
    try:
        if root.is_dir():
            for path in root.rglob("*"):
                if not path.is_file() or path.suffix.lower() not in IMAGE_SUFFIXES:
                    continue
                relative = path.relative_to(root)
                if any(part.startswith(".") for part in relative.parts):
                    continue
                rel = relative.as_posix()
                folder = relative.parent.as_posix()
                images.append(
                    {
                        "name": path.name,
                        "folder": "" if folder == "." else folder,
                        "path": rel,
                        "url": f"/study_cards/{quote(rel)}",
                    }
                )
    except OSError:
        pass
    images.sort(key=lambda image: image["path"].lower())
    return jsonify({"images": images})


@app.post("/api/study-card")
def save_study_card():
    payload = request.get_json(silent=True) or {}
    content = payload.get("content")
    name = payload.get("name")
    folder = payload.get("folder")

    if not isinstance(content, str) or not content.strip():
        return jsonify({"error": "Card content is required."}), 400
    if len(content) > 200_000:
        return jsonify({"error": "Card is too large (max 200000 characters)."}), 400
    if name is not None and not isinstance(name, str):
        return jsonify({"error": "Card name must be a string."}), 400
    if folder is not None and not isinstance(folder, str):
        return jsonify({"error": "Folder must be a string."}), 400

    if name is not None and "md" not in name.split("."):
        name = name + ".md"

    root = tools.STUDY_CARDS_DIR
    folder = (folder or "").strip()
    if folder:
        if Path(folder).is_absolute():
            return jsonify({"error": "Invalid card folder."}), 400
        try:
            target_dir = (root / folder).resolve()
            target_dir.relative_to(root.resolve())
        except (OSError, ValueError):
            return jsonify({"error": "Invalid card folder."}), 400
    else:
        target_dir = root

    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        if name:
            if not _valid_card_name(name):
                return jsonify({"error": "Invalid card file name."}), 400
            path = target_dir / name
        else:
            stem = _card_slug(content)
            path = target_dir / f"{stem}.md"
            counter = 2
            while path.exists():
                path = target_dir / f"{stem}-{counter}.md"
                counter += 1
        path.write_text(content.rstrip() + "\n", encoding="utf-8")
        relative = path.relative_to(root.resolve()).as_posix()
    except (OSError, ValueError) as exc:
        return jsonify({"error": f"Could not save card: {exc}"}), 500

    return jsonify({"ok": True, "name": path.name, "path": f"/study_cards/{quote(relative)}"})


@app.delete("/api/study-card")
def delete_study_card():
    payload = request.get_json(silent=True) or {}
    relative = payload.get("path")

    if not isinstance(relative, str) or not relative.strip():
        return jsonify({"error": "Card path is required."}), 400

    root = tools.STUDY_CARDS_DIR.resolve()
    try:
        target = (root / relative).resolve()
        target.relative_to(root)
    except (OSError, ValueError):
        return jsonify({"error": "Invalid card path."}), 400

    if target.suffix.lower() != ".md" or not target.is_file():
        return jsonify({"error": "Card not found."}), 404

    try:
        target.unlink()
        _cleanup_empty_dirs(target.parent, root)
    except OSError as exc:
        return jsonify({"error": f"Could not delete card: {exc}"}), 500

    return jsonify({"ok": True})


def _unique_image_path(directory: Path, stem: str, suffix: str) -> Path:
    path = directory / f"{stem}{suffix}"
    counter = 2
    while path.exists():
        path = directory / f"{stem}-{counter}{suffix}"
        counter += 1
    return path


def _cleanup_empty_dirs(start: Path, root: Path) -> None:
    """Remove empty directories from start upward, stopping at root."""
    root = root.resolve()
    current = start.resolve()
    while current != root:
        try:
            current.relative_to(root)
        except ValueError:
            return
        try:
            current.rmdir()
        except OSError:
            return
        current = current.parent


@app.post("/api/study-card-image")
def upload_study_card_image():
    # Images can be larger than the default JSON API limit; cap this route only.
    try:
        request.max_content_length = MAX_IMAGE_BYTES
    except AttributeError:  # Flask < 3.1 cannot override per request
        pass

    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify({"error": "Choose an image file to upload."}), 400

    suffix = Path(upload.filename).suffix.lower()
    if suffix not in IMAGE_SUFFIXES:
        allowed = ", ".join(sorted(IMAGE_SUFFIXES))
        return jsonify({"error": f"Unsupported image type. Use one of: {allowed}."}), 400

    folder = (request.form.get("folder") or "").strip()
    root = tools.STUDY_CARDS_DIR.resolve()

    if folder:
        if Path(folder).is_absolute() or "\x00" in folder:
            return jsonify({"error": "Invalid image folder."}), 400
        try:
            card_dir = (root / folder).resolve()
            card_dir.relative_to(root)
        except (OSError, ValueError):
            return jsonify({"error": "Invalid image folder."}), 400
        if not card_dir.is_dir():
            return jsonify({"error": f"Folder '{folder}' does not exist."}), 404
        target_dir = card_dir / "images"
    else:
        card_dir = root
        target_dir = root / "images"

    data = upload.read()
    if not data:
        return jsonify({"error": "The image is empty."}), 400
    if len(data) > MAX_IMAGE_BYTES:
        return jsonify(
            {"error": f"Image is too large (max {MAX_IMAGE_BYTES // (1024 * 1024)} MB)."}
        ), 413

    stem = secure_filename(Path(upload.filename).stem)[:100] or "image"
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        path = _unique_image_path(target_dir, stem, suffix)
        path.write_bytes(data)
        relative = path.relative_to(root).as_posix()
    except (OSError, ValueError) as exc:
        return jsonify({"error": f"Could not save image: {exc}"}), 500

    parent = path.parent.relative_to(root).as_posix()
    return jsonify(
        {
            "ok": True,
            "image": {
                "name": path.name,
                "folder": "" if parent == "." else parent,
                "path": relative,
                "url": f"/study_cards/{quote(relative)}",
            },
        }
    )


@app.delete("/api/study-card-image")
def delete_study_card_image():
    payload = request.get_json(silent=True) or {}
    relative = payload.get("path")

    if not isinstance(relative, str) or not relative.strip():
        return jsonify({"error": "Image path is required."}), 400

    root = tools.STUDY_CARDS_DIR.resolve()
    try:
        target = (root / relative).resolve()
        target.relative_to(root)
    except (OSError, ValueError):
        return jsonify({"error": "Invalid image path."}), 400

    if target.suffix.lower() not in IMAGE_SUFFIXES or not target.is_file():
        return jsonify({"error": "Image not found."}), 404

    try:
        target.unlink()
        _cleanup_empty_dirs(target.parent, root)
    except OSError as exc:
        return jsonify({"error": f"Could not delete image: {exc}"}), 500

    return jsonify({"ok": True})


@app.get("/api/config")
def get_config():
    groups = []
    for group in CONFIG_GROUPS:
        fields = []
        for field in group["fields"]:
            fields.append(
                {
                    **field,
                    "value": os.environ.get(field["key"], field["default"]),
                    "restart": field.get("restart", group.get("restart", False)),
                }
            )
        groups.append({"name": group["name"], "hint": group.get("hint", ""), "fields": fields})
    return jsonify(
        {
            "env_path": str(ENV_PATH),
            "env_exists": ENV_PATH.exists(),
            "editable": set_key is not None,
            "groups": groups,
        }
    )

@app.get("/api/health")
def health():
    return jsonify(
        {
            "status": agent.get_health(),
            "loading": agent.is_loading(),
            "model": agent.model_name,
            "backend": "llama.cpp server · local",
        }
    )


@app.post("/api/stop")
def stop():
    agent.close()
    return jsonify({"ok": True, "status": agent.get_health()})


@app.post("/api/config")
def save_config():
    if set_key is None:
        return jsonify({"error": "python-dotenv is required to edit settings."}), 503

    payload = request.get_json(silent=True) or {}
    values = payload.get("values")
    if not isinstance(values, dict) or not values:
        return jsonify({"error": "values must be a non-empty object."}), 400

    fields = _config_fields()
    unknown = sorted(key for key in values if key not in fields)
    if unknown:
        return jsonify({"error": f"Unknown setting: {', '.join(unknown)}."}), 400

    clean: dict[str, str] = {}
    for key, raw in values.items():
        error, value = _normalize_setting(fields[key], raw)
        if error:
            return jsonify({"error": f"{fields[key]['label']}: {error}."}), 400
        clean[key] = value

    try:
        for key, value in clean.items():
            set_key(ENV_PATH, key, value)
            os.environ[key] = value
    except OSError as exc:
        return jsonify({"error": f"Could not write {ENV_PATH}: {exc}"}), 500

    _apply_live_config()
    restart_keys = sorted(key for key in clean if fields[key]["restart"])
    return jsonify(
        {
            "ok": True,
            "saved": sorted(clean),
            "restart_required": bool(restart_keys),
            "restart_keys": restart_keys,
        }
    )


def _validate_chat_history(history):
    """Return (cleaned_history, error_message) for client-supplied chat history."""
    if history is None:
        return [], None
    if not isinstance(history, list):
        return None, "History must be a list."

    cleaned = []
    for index, item in enumerate(history):
        if not isinstance(item, dict):
            return None, f"History item {index} must be an object with role and content."
        role = item.get("role")
        content = item.get("content")
        if not isinstance(role, str) or role not in CHAT_ROLES:
            return None, f"History item {index} has an invalid role (use 'user' or 'assistant')."
        if not isinstance(content, str):
            return None, f"History item {index} must have string content."
        content = content.strip()
        if content:
            cleaned.append({"role": role, "content": content[:MAX_CHAT_HISTORY_CONTENT_CHARS]})

    # Keep the newest messages; older turns are dropped instead of growing the context.
    return cleaned[-MAX_CHAT_HISTORY_MESSAGES:], None


@app.post("/api/chat")
def chat():
    payload = request.get_json(silent=True) or {}
    message = str(payload.get("message", "")).strip()
    search_cards_first = payload.get("search_study_cards_first", True)

    if not message:
        return jsonify({"error": "Message is required."}), 400
    if len(message) > 8000:
        return jsonify({"error": "Message is too long (max 8000 characters)."}), 400
    history, history_error = _validate_chat_history(payload.get("history", []))
    if history_error:
        return jsonify({"error": history_error}), 400
    if not isinstance(search_cards_first, bool):
        return jsonify({"error": "search_study_cards_first must be a boolean."}), 400

    try:
        result = agent.run(
            message,
            history,
            search_study_cards_first=search_cards_first,
        )
    except Exception as exc:
        app.logger.exception("Chat request failed")
        return jsonify({"error": f"Agent error: {exc}"}), 500

    return jsonify(result)


if __name__ == "__main__":
    host = os.getenv("FLASK_RUN_HOST", "127.0.0.1")
    port = int(os.getenv("FLASK_RUN_PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "0").strip().lower() in {"1", "true", "yes"}
    app.run(host=host, port=port, debug=debug, threaded=True)



