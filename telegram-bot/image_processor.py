"""
image_processor.py - Procesador de imágenes para JVeloce Bot
Maneja la eliminación de fondo de la imagen principal utilizando la API de bgclear.ai.
"""

import base64
import logging
import os
from pathlib import Path

import requests
from PIL import Image

logger = logging.getLogger(__name__)

BGCLEAR_API_URL = "https://www.bgclear.ai/api/v1/remove"
DEFAULT_TIMEOUT = 30


class BackgroundRemovalError(Exception):
    """Excepción personalizada para errores en la eliminación del fondo."""
    pass


def _sanitize(text: str, api_key: str) -> str:
    """Elimina cualquier aparición de la clave API de textos o trazas de error."""
    if api_key and text:
        return text.replace(api_key, "[REDACTED]")
    return text


def _extract_error_message(response: requests.Response, api_key: str) -> str:
    """Extrae un mensaje legible de una respuesta de error de bgclear.ai."""
    error_msg = ""
    try:
        data = response.json()
        if isinstance(data, dict):
            error = data.get("error")
            if isinstance(error, dict):
                error_msg = error.get("message") or error.get("code") or ""
            elif isinstance(error, str):
                error_msg = error

            if not error_msg:
                error_msg = data.get("message") or data.get("detail") or ""

            if not error_msg:
                errors = data.get("errors")
                if isinstance(errors, list) and errors:
                    first = errors[0]
                    if isinstance(first, dict):
                        error_msg = first.get("title") or first.get("message") or ""
                    elif isinstance(first, str):
                        error_msg = first
    except Exception:
        pass

    if not error_msg:
        error_msg = (response.text or "").strip() or f"HTTP {response.status_code}"

    return _sanitize(str(error_msg), api_key)[:250]


def _extract_image_bytes(response: requests.Response, api_key: str) -> bytes:
    """Normaliza la respuesta 200 de bgclear.ai (binario directo o JSON con base64/URL)."""
    content_type = (response.headers.get("Content-Type") or "").lower()
    raw = response.content or b""

    if "application/json" not in content_type and not raw.lstrip().startswith(b"{"):
        return raw

    try:
        payload = response.json()
    except Exception as err:
        raise BackgroundRemovalError(
            f"Respuesta JSON inválida de bgclear.ai: {_sanitize(str(err), api_key)}"
        ) from err

    candidates = [payload] if isinstance(payload, dict) else []
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        candidates.append(payload["data"])

    b64_keys = ("image_b64", "result_b64", "image_base64", "base64", "image")
    url_keys = ("url", "image_url", "result_url", "download_url", "output_url", "image")

    for obj in candidates:
        for key in b64_keys:
            val = obj.get(key)
            if isinstance(val, str) and val.strip() and not val.strip().startswith(("http://", "https://")):
                b64_data = val.strip()
                if b64_data.startswith("data:") and "," in b64_data:
                    b64_data = b64_data.split(",", 1)[1]
                try:
                    return base64.b64decode(b64_data, validate=False)
                except Exception as err:
                    raise BackgroundRemovalError(
                        f"No se pudo decodificar la imagen base64 de bgclear.ai: {_sanitize(str(err), api_key)}"
                    ) from err

        for key in url_keys:
            val = obj.get(key)
            if isinstance(val, str) and val.strip().startswith(("http://", "https://")):
                img_resp = requests.get(val.strip(), timeout=DEFAULT_TIMEOUT)
                if img_resp.status_code != 200:
                    raise BackgroundRemovalError(
                        f"Error descargando imagen resultante de bgclear.ai (HTTP {img_resp.status_code})"
                    )
                return img_resp.content

    raise BackgroundRemovalError("bgclear.ai devolvió una respuesta JSON sin imagen válida")


def remove_background(image_path: Path, api_key: str | None = None) -> Path:
    """
    Elimina el fondo de una imagen usando la API de bgclear.ai en modo preview.
    Devuelve la ruta al nuevo archivo PNG transparente creado.

    Args:
        image_path: Ruta a la imagen original local.
        api_key: Clave de la API de bgclear.ai (si es None, se lee del entorno).

    Returns:
        Ruta local del nuevo archivo de imagen PNG sin fondo.

    Raises:
        BackgroundRemovalError: Si la API devuelve un error, falta la clave o la salida es inválida.
    """
    image_path = Path(image_path)
    api_key = (api_key or os.getenv("BGCLEAR_API_KEY") or "").strip()
    if not api_key:
        raise BackgroundRemovalError(
            "BGCLEAR_API_KEY no está configurada en el archivo .env"
        )

    logger.info(f"Iniciando eliminación de fondo con bgclear.ai para: {image_path.name}")
    output_path = image_path.parent / f"{image_path.stem}_nobg.png"

    try:
        with open(image_path, "rb") as img_file:
            response = requests.post(
                BGCLEAR_API_URL,
                files={"image_file": img_file},
                data={
                    "size": "preview",
                    "format": "png",
                    "store": "false",
                },
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Accept": "image/png",
                },
                timeout=DEFAULT_TIMEOUT,
            )

        if response.status_code in (401, 403):
            raise BackgroundRemovalError(
                "Error de autenticación con bgclear.ai (revisa BGCLEAR_API_KEY)"
            )
        if response.status_code == 429:
            raise BackgroundRemovalError(
                "Límite de peticiones alcanzado en bgclear.ai (429)"
            )
        if response.status_code != 200:
            error_msg = _extract_error_message(response, api_key)
            raise BackgroundRemovalError(
                f"bgclear.ai API error ({response.status_code}): {error_msg}"
            )

        image_bytes = _extract_image_bytes(response, api_key)
        if not image_bytes:
            raise BackgroundRemovalError("bgclear.ai devolvió una respuesta vacía")

        with open(output_path, "wb") as out_file:
            out_file.write(image_bytes)

        try:
            with Image.open(output_path) as img:
                img.verify()
        except Exception as verify_err:
            output_path.unlink(missing_ok=True)
            raise BackgroundRemovalError(
                f"La respuesta de bgclear.ai no es una imagen válida: {_sanitize(str(verify_err), api_key)}"
            ) from verify_err

        logger.info(f"Fondo eliminado con éxito. Archivo guardado: {output_path.name}")
        return output_path

    except requests.RequestException as e:
        output_path.unlink(missing_ok=True)
        raise BackgroundRemovalError(
            f"Error de red al conectar con bgclear.ai: {_sanitize(str(e), api_key)}"
        ) from e
    except BackgroundRemovalError:
        output_path.unlink(missing_ok=True)
        raise
    except Exception as e:
        output_path.unlink(missing_ok=True)
        raise BackgroundRemovalError(
            f"Error inesperado al quitar el fondo: {_sanitize(str(e), api_key)}"
        ) from e
