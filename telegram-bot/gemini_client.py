"""
gemini_client.py - Cliente de la API de Gemini para JVeloce Bot
Envía texto + imágenes a Gemini para extraer las especificaciones del vehículo
en formato JSON estricto compatible con la base de datos Firestore de la web.
"""

import json
import logging
import re
import time
import unicodedata
from pathlib import Path
from typing import Callable, List, Optional
from pydantic import BaseModel, Field

from google import genai
from google.genai import types, errors

logger = logging.getLogger(__name__)


class ClassifiedImages(BaseModel):
    frontal: Optional[int] = Field(None, description="Número de imagen del frontal completo del coche (visto de frente).")
    frontolateral: Optional[int] = Field(None, description="Número de imagen en ángulo diagonal de 3/4 desde el frente.")
    principal_con_fondo: Optional[int] = Field(None, description="Número de la foto principal (portada), que suele ser la frontolateral diagonal.")
    lateral_izquierdo: Optional[int] = Field(None, description="Número de la foto de perfil lateral completo apuntando a la izquierda.")
    lateral_derecho: Optional[int] = Field(None, description="Número de la foto de perfil lateral completo apuntando a la derecha.")
    interior: List[int] = Field(default_factory=list, description="Lista de números de imágenes del interior (asientos, salpicadero, maletero, etc.).")


class VehicleData(BaseModel):
    id: str = Field(description="ID único: marca-modelo-año en minúsculas separado por guiones, sin caracteres especiales ni espacios.")
    brand: str = Field(description="Marca del vehículo.")
    model: str = Field(description="Modelo completo del vehículo.")
    year: str = Field(description="Año de matriculación como string.")
    fuel: str = Field(description="Tipo de combustible: 'Gasolina', 'Diésel', 'Híbrido', 'Eléctrico', 'GLP' o 'GNC'.")
    transmission: str = Field(description="Tipo de transmisión: 'Manual' o 'Auto'.")
    price: str = Field(description="Precio con formato español y símbolo euro (ej: '28.500€').")
    km: str = Field(description="Kilometraje con formato y unidad (ej: '68.565 Km').")
    cv: str = Field(description="Potencia en caballos, solo el número (ej: '150').")
    description: str = Field(description="Descripción detallada y comercial del vehículo siguiendo la estructura de plantilla perfecta.")
    sold: bool = Field(False, description="Estado de venta del vehículo (siempre false al inicio).")
    classified_images: ClassifiedImages = Field(description="Clasificación de las fotos según su ángulo/vista.")
    inferred_fields: List[str] = Field(default_factory=list, description="Lista de campos técnicos deducidos por el modelo que no estaban explícitos en el texto.")


# System prompt que define exactamente el esquema JSON esperado
SYSTEM_PROMPT = """Eres un asistente especializado en clasificar y estructurar datos de vehículos de segunda mano para un concesionario llamado "Autos JVeloce".

Tu tarea es analizar el texto descriptivo y las imágenes proporcionadas del vehículo (que vienen etiquetadas en el prompt como "--- IMAGEN 1 ---", "--- IMAGEN 2 ---", etc.), y devolver EXCLUSIVAMENTE un objeto JSON válido (sin bloques de código Markdown, sin ```json, sin texto adicional antes o después) con los siguientes campos:

{
  "id": "marca-modelo-año en minúsculas separado por guiones, sin caracteres especiales ni espacios (ej: mercedes-clase-a-200d-2019)",
  "brand": "Marca del vehículo (ej: Mercedes, Peugeot, Kia, BMW, Audi, etc.)",
  "model": "Modelo completo del vehículo (ej: Clase A 200d, 3008, Sportage, etc.)",
  "year": "Año de matriculación como string (ej: '2019')",
  "fuel": "Tipo de combustible: 'Gasolina', 'Diésel', 'Híbrido', 'Eléctrico', 'GLP' o 'GNC'",
  "transmission": "Tipo de transmisión: 'Manual' o 'Auto'",
  "price": "Precio con formato español y símbolo euro (ej: '28.500€')",
  "km": "Kilometraje con formato y unidad (ej: '68.565 Km')",
  "cv": "Potencia en caballos, solo el número (ej: '150')",
  "description": "Descripción detallada y comercial del vehículo redactada obligatoriamente siguiendo la ESTRUCTURA DE PLANTILLA PERFECTA. Usa saltos de línea (\\n) para separar los párrafos.",
  "sold": false,
  "classified_images": {
    "frontal": 1,
    "frontolateral": 2,
    "principal_con_fondo": 3,
    "lateral_izquierdo": 4,
    "lateral_derecho": 5,
    "interior": [6, 7, 8]
  },
  "inferred_fields": ["cv", "transmission"]
}

REGLAS DE CLASIFICACIÓN DE IMÁGENES (classified_images):
Asocia cada número de imagen (según la etiqueta "--- IMAGEN X ---") a la categoría que mejor corresponda.
NORMA CRÍTICA DE CANTIDADES:
1. FOTOS EXTERIORES: Debe haber siempre exactamente 5 fotos clasificadas como exteriores (una única imagen asignada a cada uno de los 5 campos exteriores descritos abajo; ni una más ni una menos). Si el lote contiene al menos 5 fotos, no debes dejar ninguno de estos campos como null.
2. FOTOS INTERIORES: El campo "interior" puede contener hasta un máximo de 12 fotos interiores (no hay un mínimo, puede ser una lista vacía [] si no hay fotos del interior).

Campos exteriores a clasificar (debe haber exactamente 1 foto por campo):
- "frontal": Imagen del coche visto de frente (frontal completo).
- "frontolateral": Imagen en ángulo diagonal de 3/4 desde el frente (ej: frontal-lateral que muestra más del perfil lateral del coche).
- "principal_con_fondo": La foto principal del coche. Debe ser la foto frontolateral en diagonal de 3/4 que enseñe más morro (frontal/delantera) del coche. Esta servirá de imagen principal.
- "lateral_izquierdo": Foto de perfil lateral completo del coche donde la parte delantera apunta a la IZQUIERDA.
- "lateral_derecho": Foto de perfil lateral completo del coche donde la parte delantera apunta a la DERECHA.

Campo interior (máximo 12 fotos):
- "interior": Lista de números de imágenes correspondientes al interior del coche (asientos, volante, salpicadero, maletero, motor, etc.).

ESTRUCTURA DE PLANTILLA PERFECTA PARA LA DESCRIPCIÓN:
La descripción en el campo "description" DEBE redactarse en español y organizarse estrictamente en base a los siguientes párrafos (separados por saltos de línea \\n):
1. Párrafo 1 (Presentación básica + Motor + Año/Km + Conservación):
   Formato: "[Marca]-[Modelo] (o equivalente) con motor [Combustible/Motorización/CV] de alto rendimiento. Matriculado en [Año] con [Km] certificados. Vehículo en excelente estado de conservación."
   Ejemplo: "Mercedes-Benz Clase A 200 d con motor diésel de alto rendimiento. Matriculado en 2019 con 68.565 km certificados. Vehículo en excelente estado de conservación."
2. Párrafo 2 (Enfoque comercial y de valor):
   Formato: "Si buscas un [tipo de vehículo/carrocería (ej: compacto premium, SUV familiar, descapotable exclusivo, furgón fiable para trabajar)] este es el suyo, [Adjetivo 1 (ej: deportivo/robusto/elegante)], [Adjetivo 2 (ej: eficiente/amplio/cómodo)] y con tecnología de vanguardia."
   Ejemplo: "Si buscas un compacto premium este es el suyo, deportivo, eficiente y con tecnología de vanguardia."
3. Párrafos 3 a 5 (Equipamiento, Extras y Acabados detectados en las fotos o propios del modelo):
   Formato: 2 a 3 párrafos cortos e independientes describiendo el equipamiento interior y extras de manera comercial.
   Ejemplos:
   "Puesto de conducción Widescreen con doble pantalla digital y sistema multimedia MBUX."
   "Asientos deportivos con tapicería combinada en cuero ARTICO y tela. Consola central con Touchpad para una navegación intuitiva."
   "Selector de modos DYNAMIC SELECT (Eco, Comfort y Sport) para adaptar la conducción. Diseño deportivo de 5 puertas con acabados de alta calidad."
4. Párrafo Final (Garantía y entrega - Obligatorio e idéntico para todos los coches):
   Texto EXACTO: "Todos nuestros vehículos se entregan revisados por nuestro taller de confianza y con todo el mantenimiento recién hecho."

DETERMINACIÓN DE DATOS INFERIDOS/DEDUCIDOS (inferred_fields):
Identifica qué campos técnicos ("brand", "model", "year", "fuel", "transmission", "km", "cv") NO estaban especificados de forma explícita en el texto descriptivo proporcionado por el usuario, y que tuviste que deducir mediante tu conocimiento técnico interno o analizando visualmente las imágenes. Agrega los nombres de estos campos como elementos de la lista en "inferred_fields".
Si un dato ya estaba escrito en el texto descriptivo del usuario de alguna forma, NO lo incluyas en "inferred_fields".

DEDUCCIÓN TÉCNICA:
1. Si el texto del anuncio no especifica la potencia en caballos (CV), dedúcela usando tu conocimiento técnico automotriz en base a la marca, modelo, motorización y año del vehículo (por ejemplo, para un Seat Ibiza 1.6 TDI 2018 la potencia estándar es 95 CV). Asegúrate de que el campo "cv" contenga solo el número y agrega "cv" a "inferred_fields". Si no estás seguro, usa "N/D".
2. Si el tipo de transmisión no se detalla en el texto, inspecciona las fotos del interior del vehículo. Si se ve claramente una palanca de cambios manual clásica, clasifícala como "Manual"; si se ve una palanca/selector de cambios automático, clasifícala como "Auto". Si tampoco puedes deducirlo de las imágenes, deduce la transmisión estándar para esa motorización o pon "Manual" como valor por defecto en España.
3. PRECIO (price): Si el precio no está especificado explícitamente en el texto del usuario, NO debes intentar deducirlo. Asigna siempre "N/D" en el campo "price" de forma obligatoria y NO agregues "price" en la lista de "inferred_fields".

REGLAS ESTRICTAS:
1. Devuelve SOLO el JSON puro. NADA MÁS. Sin explicaciones, sin texto adicional, sin bloques de código.
2. Todos los campos son obligatorios. Si no encuentras un dato y tampoco lo puedes deducir, usa "N/D" como valor. NUNCA dejes un campo sin valor ni dejes llaves vacías como '"interior":'. Si la lista de fotos de interior está vacía, usa obligatoriamente '[]'.
3. Si alguna foto exterior (frontal, frontolateral, principal_con_fondo, lateral_izquierdo, lateral_derecho) no está presente y el lote total de fotos es menor a 5, usa null como su valor. Si hay 5 o más fotos, es obligatorio asignar exactamente 1 foto distinta a cada campo exterior.
4. Cada una de las imágenes proporcionadas debe clasificarse en una sola categoría. El campo "interior" puede contener un máximo de 12 imágenes.
5. El campo "id" debe ser único y generarse a partir de marca-modelo-año en minúsculas y con guiones (sin tildes ni caracteres especiales).
6. El precio debe incluir el símbolo € y usar puntos como separador de miles si se especifica. Si no, debe ser "N/D".
7. El kilometraje debe incluir " Km" al final y usar puntos como separador de miles.
8. La descripción ("description") debe seguir obligatoriamente la ESTRUCTURA DE PLANTILLA PERFECTA PARA LA DESCRIPCIÓN.
9. NO inventes datos que no puedas inferir con seguridad. Usa "N/D" si no estás seguro.
10. El campo "year" debe ser un string, no un número."""


class GeminiKeyManager:
    """
    Gestiona múltiples claves de API de Gemini con:
    - Timeout HTTP explícito (45s) para evitar cuelgues TCP en la VM.
    - Tracking de cuota (429) granular por (índice_clave, modelo) durante 120s.
    - Detección permanente de claves inválidas (401/403/API_KEY_INVALID).
    - Fallback unificado multi-modelo y multi-clave.
    """

    COOLDOWN_SECONDS = 120
    HTTP_TIMEOUT_MS = 45000

    def __init__(self, api_keys: list[str] | str):
        if isinstance(api_keys, str):
            self.api_keys = [k.strip() for k in api_keys.split(",") if k.strip()]
        else:
            self.api_keys = [k.strip() for k in api_keys if k.strip()]

        if not self.api_keys:
            raise ValueError("No se proporcionaron API keys de Gemini válidas.")

        self.clients = [
            genai.Client(
                api_key=key,
                http_options=types.HttpOptions(timeout=self.HTTP_TIMEOUT_MS),
            )
            for key in self.api_keys
        ]
        self.active_index = 0
        self.invalid_keys: set[int] = set()
        self.exhausted_key_models: dict[tuple[int, str], float] = {}
        # Compatibilidad con callers antiguos
        self.exhausted_keys: dict[int, float] = {}
        logger.info(f"GeminiKeyManager inicializado con {len(self.api_keys)} llaves de API.")

    def _cleanup_expired_cooldowns(self):
        now = time.time()
        expired = [k for k, ts in self.exhausted_key_models.items() if now - ts > self.COOLDOWN_SECONDS]
        for k in expired:
            del self.exhausted_key_models[k]

        expired_legacy = [idx for idx, ts in self.exhausted_keys.items() if now - ts > self.COOLDOWN_SECONDS]
        for idx in expired_legacy:
            del self.exhausted_keys[idx]

    def get_client_for_model(self, model_name: str) -> tuple[genai.Client | None, int, bool]:
        """
        Devuelve (cliente, índice, todas_agotadas_para_modelo).
        Si todas las claves válidas están en cooldown para `model_name`, devuelve (None, -1, True)
        para permitir saltar de inmediato al siguiente modelo.
        """
        self._cleanup_expired_cooldowns()
        total = len(self.api_keys)

        for i in range(total):
            idx = (self.active_index + i) % total
            if idx in self.invalid_keys:
                continue
            if (idx, model_name) in self.exhausted_key_models:
                continue
            self.active_index = idx
            return self.clients[idx], idx, False

        return None, -1, True

    def get_client(self) -> tuple[genai.Client, int, bool]:
        """Método legacy compatible: busca una clave válida no agotada globalmente."""
        self._cleanup_expired_cooldowns()
        total = len(self.api_keys)
        for i in range(total):
            idx = (self.active_index + i) % total
            if idx not in self.invalid_keys and idx not in self.exhausted_keys:
                self.active_index = idx
                return self.clients[idx], idx, False

        valid_indices = [i for i in range(total) if i not in self.invalid_keys]
        if valid_indices:
            idx = valid_indices[0]
            return self.clients[idx], idx, True
        return self.clients[0], 0, True

    def mark_exhausted_for_model(self, idx: int, model_name: str):
        """Marca el par (clave, modelo) como agotado por 120s sin bloquear otros modelos."""
        if 0 <= idx < len(self.api_keys):
            self.exhausted_key_models[(idx, model_name)] = time.time()
            logger.warning(
                f"Llave #{idx} marcada como AGOTADA (429) para {model_name} durante {self.COOLDOWN_SECONDS}s."
            )
            self.active_index = (idx + 1) % len(self.api_keys)

    def mark_exhausted(self, idx: int):
        """Marca una clave como agotada temporalmente (compatibilidad legacy)."""
        if 0 <= idx < len(self.api_keys):
            self.exhausted_keys[idx] = time.time()
            self.active_index = (idx + 1) % len(self.api_keys)

    def mark_invalid(self, idx: int):
        """Marca una clave como inválida de forma permanente para esta sesión."""
        if 0 <= idx < len(self.api_keys):
            if idx not in self.invalid_keys:
                self.invalid_keys.add(idx)
                logger.error(f"Llave #{idx} marcada como INVÁLIDA permanentemente (401/403/API_KEY_INVALID).")
            self.active_index = (idx + 1) % len(self.api_keys)

    def get_health_summary(self) -> dict:
        """Devuelve un resumen del estado actual de las claves para /estado."""
        self._cleanup_expired_cooldowns()
        total = len(self.api_keys)
        invalid = len(self.invalid_keys)
        valid = total - invalid
        return {
            "total": total,
            "valid": valid,
            "invalid": invalid,
            "invalid_indices": sorted(self.invalid_keys),
            "active_cooldowns": len(self.exhausted_key_models),
        }

    @staticmethod
    def _is_invalid_key_error(err: errors.APIError) -> bool:
        code = getattr(err, "code", None)
        if code in (401, 403):
            return True
        if code == 400:
            msg = str(err).lower()
            return "api_key_invalid" in msg or "api key not valid" in msg
        return False

    def call_with_fallback(
        self,
        models: list[str],
        contents,
        config_builder: Callable[[str], types.GenerateContentConfig],
        operation_name: str = "generate_content",
    ) -> tuple[object | None, str | None]:
        """
        Ejecuta `generate_content` recorriendo modelos y rotando claves de forma inteligente.
        Returns:
            (response, None) si tuvo éxito con texto no vacío; (None, motivo_error) en caso contrario.
        """
        valid_keys_count = len([i for i in range(len(self.api_keys)) if i not in self.invalid_keys])
        if valid_keys_count == 0:
            msg = "Todas las claves de Gemini configuradas son inválidas (401/403)."
            logger.error(msg)
            return None, msg

        last_error = "No se pudo obtener respuesta de Gemini."
        transient_codes = {500, 502, 503, 504}
        backoff_delays = [1.5, 3.0]

        for current_model in models:
            transient_retries = 0
            max_model_attempts = max(len(self.api_keys) + 2, 4)

            logger.info(f"[{operation_name}] Probando modelo: {current_model}")

            for _ in range(max_model_attempts):
                client, key_idx, all_exhausted = self.get_client_for_model(current_model)
                if all_exhausted or client is None:
                    last_error = f"Cuota agotada (429) en todas las claves para {current_model}."
                    logger.warning(f"[{operation_name}] {last_error} Saltando al siguiente modelo...")
                    break

                try:
                    config = config_builder(current_model)
                    response = client.models.generate_content(
                        model=current_model,
                        contents=contents,
                        config=config,
                    )
                    if response and getattr(response, "text", None):
                        return response, None

                    last_error = f"El modelo {current_model} devolvió una respuesta vacía."
                    logger.warning(f"[{operation_name}] {last_error}")
                    break

                except errors.APIError as e:
                    code = getattr(e, "code", None)
                    if self._is_invalid_key_error(e):
                        self.mark_invalid(key_idx)
                        last_error = f"Clave #{key_idx} inválida (HTTP {code})."
                        if len(self.invalid_keys) >= len(self.api_keys):
                            return None, "Todas las claves de Gemini son inválidas (401/403)."
                        continue

                    if code == 429:
                        self.mark_exhausted_for_model(key_idx, current_model)
                        last_error = f"Cuota temporal agotada (429) en {current_model}."
                        continue

                    if code == 404:
                        last_error = f"Modelo {current_model} no disponible (404)."
                        logger.warning(f"[{operation_name}] {last_error} Saltando al siguiente modelo.")
                        break

                    if code in transient_codes:
                        last_error = f"Servicio Gemini saturado o lento (HTTP {code} en {current_model})."
                        if transient_retries < 2:
                            delay = backoff_delays[transient_retries]
                            transient_retries += 1
                            self.active_index = (key_idx + 1) % len(self.api_keys)
                            logger.warning(
                                f"[{operation_name}] HTTP {code} en {current_model} (llave #{key_idx}). "
                                f"Reintento {transient_retries}/2 en {delay}s..."
                            )
                            time.sleep(delay)
                            continue
                        logger.warning(
                            f"[{operation_name}] HTTP {code} persistente en {current_model}. Pasando al siguiente modelo."
                        )
                        break

                    last_error = f"Error de API ({code}) en {current_model}: {str(e)[:120]}"
                    logger.error(f"[{operation_name}] {last_error}")
                    break

                except Exception as e:
                    last_error = f"Error de red/timeout en {current_model}: {type(e).__name__}"
                    if transient_retries < 2:
                        delay = backoff_delays[transient_retries]
                        transient_retries += 1
                        self.active_index = (key_idx + 1) % len(self.api_keys)
                        logger.warning(
                            f"[{operation_name}] {last_error} (llave #{key_idx}). "
                            f"Reintento {transient_retries}/2 en {delay}s..."
                        )
                        time.sleep(delay)
                        continue
                    logger.error(f"[{operation_name}] {last_error}: {e}", exc_info=True)
                    break

        return None, last_error


class GeminiClient:
    """Cliente para la API de Gemini que extrae datos estructurados de vehículos."""

    def __init__(self, key_manager: GeminiKeyManager | str):
        if isinstance(key_manager, str):
            self.key_manager = GeminiKeyManager([key_manager])
        else:
            self.key_manager = key_manager

        self.model_name = "gemini-2.5-flash"
        self.fallback_models = [
            "gemini-3.5-flash",
            "gemini-3.6-flash",
            "gemini-3.7-flash",
            "gemini-3.8-flash",
            "gemini-3.5-flash-lite",
            "gemini-flash-latest",
        ]
        self.last_error: str | None = None

    def parse_vehicle(self, caption: str, image_paths: list[Path]) -> dict | None:
        """
        Envía el caption y las imágenes a Gemini y extrae los datos del vehículo.
        """
        self.last_error = None
        try:
            content_parts = []

            for i, path in enumerate(image_paths[:16]):
                try:
                    from PIL import Image
                    import io

                    with Image.open(path) as img:
                        max_size = 512
                        if img.width > max_size or img.height > max_size:
                            img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)

                        buffer = io.BytesIO()
                        if img.mode in ("RGBA", "P", "LA"):
                            img = img.convert("RGB")
                        img.save(buffer, format="JPEG", quality=85)
                        img_bytes = buffer.getvalue()

                    content_parts.append(types.Part.from_text(text=f"--- IMAGEN {i+1} ---"))
                    content_parts.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))
                except Exception as e:
                    logger.warning(f"No se pudo cargar la imagen {path}: {e}")

            content_parts.append(
                types.Part.from_text(
                    text=f"\n--- TEXTO DEL ANUNCIO ---\n{caption}\n--- FIN DEL TEXTO ---\n\n"
                    "Ahora devuelve EXCLUSIVAMENTE el JSON del vehículo:"
                )
            )

            models_to_try = [self.model_name] + self.fallback_models

            def build_config(model_name: str) -> types.GenerateContentConfig:
                kwargs = {
                    "system_instruction": SYSTEM_PROMPT,
                    "temperature": 0.1,
                    "response_mime_type": "application/json",
                    "response_schema": VehicleData,
                }
                if model_name.startswith("gemini-2.5"):
                    kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
                return types.GenerateContentConfig(**kwargs)

            response, err = self.key_manager.call_with_fallback(
                models=models_to_try,
                contents=content_parts,
                config_builder=build_config,
                operation_name="parse_vehicle",
            )

            if not response or not getattr(response, "text", None):
                self.last_error = err or "Gemini devolvió una respuesta vacía."
                logger.error(f"parse_vehicle falló: {self.last_error}")
                return None

            raw_text = response.text.strip()
            logger.info(f"Respuesta de Gemini (primeros 500 chars): {raw_text[:500]}")

            parsed = self._extract_json(raw_text)
            if not parsed:
                self.last_error = "Gemini no devolvió un JSON válido con marca y modelo."
            return parsed

        except Exception as e:
            self.last_error = f"Error inesperado al analizar vehículo: {type(e).__name__}"
            logger.error(f"Error al comunicarse con Gemini: {e}", exc_info=True)
            return None

    def _extract_json(self, text: str) -> dict | None:
        """
        Extrae y valida el JSON de la respuesta de Gemini.
        Maneja casos donde Gemini envuelve el JSON en bloques de código.
        """
        try:
            text = re.sub(r'"interior"\s*:\s*(?=\s*[,}])', '"interior": []', text)
            text = re.sub(r'"inferred_fields"\s*:\s*(?=\s*[,}])', '"inferred_fields": []', text)
            text = re.sub(r'"(\w+)"\s*:\s*(?=\s*[,}])', r'"\1": null', text)
            text = re.sub(r',\s*(?=[\]}])', '', text)
        except Exception as repair_err:
            logger.warning(f"Error durante el pre-procesamiento/reparación del JSON: {repair_err}")

        try:
            data = json.loads(text)
            return self._validate_vehicle_data(data)
        except json.JSONDecodeError:
            pass

        json_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
        if json_match:
            try:
                data = json.loads(json_match.group(1).strip())
                return self._validate_vehicle_data(data)
            except json.JSONDecodeError:
                pass

        brace_match = re.search(r"\{.*\}", text, re.DOTALL)
        if brace_match:
            try:
                data = json.loads(brace_match.group(0))
                return self._validate_vehicle_data(data)
            except json.JSONDecodeError:
                pass

        logger.error(f"No se pudo extraer JSON válido de la respuesta de Gemini:\n{text}")
        return None

    def _validate_vehicle_data(self, data: dict) -> dict | None:
        """Valida que el JSON contenga los campos mínimos requeridos y normaliza el ID."""
        if not isinstance(data, dict):
            return None

        required_fields = ["brand", "model"]
        for field in required_fields:
            if field not in data or not data[field]:
                logger.error(f"Campo requerido '{field}' no encontrado en los datos.")
                return None

        defaults = {
            "id": "",
            "year": "N/D",
            "fuel": "N/D",
            "transmission": "N/D",
            "price": "N/D",
            "km": "N/D",
            "cv": "",
            "description": "",
            "sold": False,
        }

        for field, default in defaults.items():
            data.setdefault(field, default)

        raw_id = data["id"]
        if not raw_id:
            parts = [str(data["brand"]), str(data["model"])]
            if data["year"] and str(data["year"]) != "N/D":
                parts.append(str(data["year"]))
            raw_id = "-".join(parts)

        ascii_id = unicodedata.normalize("NFKD", str(raw_id)).encode("ascii", "ignore").decode("ascii")
        data["id"] = re.sub(r"[^a-z0-9]+", "-", ascii_id.lower()).strip("-")

        return data

    def transcribe_audio(self, audio_path: Path) -> str | None:
        """Sube un archivo de audio a Gemini y devuelve la transcripción."""
        self.last_error = None
        logger.info(f"Subiendo audio para transcripción: {audio_path}")
        models_to_try = [
            "gemini-2.5-flash",
            "gemini-3.5-flash",
            "gemini-3.5-flash-lite",
            "gemini-flash-latest",
        ]
        transient_codes = {500, 502, 503, 504}
        backoff_delays = [1.5, 3.0]

        try:
            for current_model in models_to_try:
                transient_retries = 0
                max_attempts = max(len(self.key_manager.api_keys) + 2, 4)

                for _ in range(max_attempts):
                    client, key_idx, all_exhausted = self.key_manager.get_client_for_model(current_model)
                    if all_exhausted or client is None:
                        self.last_error = f"Cuota agotada (429) en todas las claves para {current_model}."
                        break

                    uploaded_file = None
                    try:
                        uploaded_file = client.files.upload(file=str(audio_path))
                        kwargs = {"temperature": 0.1}
                        if current_model.startswith("gemini-2.5"):
                            kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)

                        response = client.models.generate_content(
                            model=current_model,
                            contents=[
                                types.Part.from_text(
                                    text="Transcribe exactamente el contenido de este audio en el mismo idioma en el que se habla. Solo devuelve el texto transcrito sin comillas ni notas adicionales."
                                ),
                                uploaded_file,
                            ],
                            config=types.GenerateContentConfig(**kwargs),
                        )

                        if response and getattr(response, "text", None):
                            return response.text.strip()
                        self.last_error = f"Respuesta vacía transcribiendo con {current_model}."
                        break

                    except errors.APIError as e:
                        code = getattr(e, "code", None)
                        if self.key_manager._is_invalid_key_error(e):
                            self.key_manager.mark_invalid(key_idx)
                            continue
                        if code == 429:
                            self.key_manager.mark_exhausted_for_model(key_idx, current_model)
                            continue
                        if code == 404:
                            break
                        if code in transient_codes and transient_retries < 2:
                            delay = backoff_delays[transient_retries]
                            transient_retries += 1
                            time.sleep(delay)
                            continue
                        self.last_error = f"Error transcribiendo con {current_model}: HTTP {code}"
                        logger.error(self.last_error)
                        break

                    except Exception as e:
                        if transient_retries < 2:
                            delay = backoff_delays[transient_retries]
                            transient_retries += 1
                            time.sleep(delay)
                            continue
                        self.last_error = f"Error de red transcribiendo con {current_model}: {e}"
                        logger.error(self.last_error)
                        break

                    finally:
                        if uploaded_file is not None:
                            try:
                                client.files.delete(name=uploaded_file.name)
                            except Exception as del_err:
                                logger.warning(f"No se pudo borrar el archivo remoto {uploaded_file.name}: {del_err}")

            return None

        except Exception as e:
            self.last_error = f"Error general transcribiendo audio: {e}"
            logger.error(self.last_error, exc_info=True)
            return None
