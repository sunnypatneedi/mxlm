"""Browse MLX-community models on Hugging Face without leaving the terminal.

Uses HF as a CDN/catalog, NOT as a runtime. All inference still runs locally.

Commands:
  mxlm models browse              List popular MLX models
  mxlm models search "gemma"      Search by name
  mxlm models filter --vision     Filter by capability (vision/text/audio)
  mxlm models compare             Compare with currently active model
  mxlm models updates             Check if your active model has a newer version
"""

import re
from datetime import datetime
from pathlib import Path

from .config import Config


def _hf_api():
    """Lazy import HF API."""
    try:
        from huggingface_hub import HfApi
        return HfApi()
    except ImportError:
        return None


def _format_size(num_params: int | None) -> str:
    """Format parameter count as human-readable."""
    if not num_params:
        return ""
    if num_params >= 1_000_000_000:
        return f"{num_params / 1_000_000_000:.1f}B"
    if num_params >= 1_000_000:
        return f"{num_params / 1_000_000:.0f}M"
    return str(num_params)


def _detect_size(model_id: str) -> str:
    """Extract size hint from model name (e.g., '31b', '4b', '70B')."""
    match = re.search(r"(\d+(?:\.\d+)?[bBmM])(?![^-_])", model_id)
    if match:
        return match.group(1).upper()
    return ""


def _detect_quantization(model_id: str) -> str:
    """Extract quantization hint from model name."""
    lower = model_id.lower()
    for q in ["1bit", "2bit", "3bit", "4bit", "5bit", "6bit", "8bit", "fp16", "bf16", "fp32",
              "q4_k_m", "q5_k_m", "q8_0", "mxfp4"]:
        if q in lower:
            return q.upper()
    return ""


def _detect_capability(model_id: str, tags: list[str]) -> list[str]:
    """Detect what the model can do from tags and name."""
    caps = []
    lower = model_id.lower()
    tag_str = " ".join(tags or []).lower()

    if any(k in lower for k in ["vl", "vision", "vlm", "multimodal", "llava", "qwen-vl", "gemma-3", "gemma-4"]):
        caps.append("vision")
    if any(k in tag_str for k in ["image-text-to-text", "vision"]):
        caps.append("vision")
    if any(k in lower for k in ["whisper", "parakeet", "tts", "stt", "audio", "kokoro"]):
        caps.append("audio")
    if any(k in lower for k in ["embedding", "embed", "bge", "sentence"]):
        caps.append("embedding")
    if any(k in lower for k in ["coder", "code-", "starcoder", "deepseek-coder"]):
        caps.append("code")
    if not caps:
        caps.append("text")
    # Dedupe while preserving order
    seen = set()
    return [c for c in caps if not (c in seen or seen.add(c))]


def browse_models(
    search: str | None = None,
    capability: str | None = None,
    limit: int = 20,
    sort: str = "downloads",
) -> list[dict]:
    """Browse MLX-community models."""
    api = _hf_api()
    if not api:
        return []

    kwargs = {
        "author": "mlx-community",
        "limit": limit * 3,  # Over-fetch to allow filtering
        "sort": sort,
    }
    if search:
        kwargs["search"] = search

    models = []
    try:
        for m in api.list_models(**kwargs):
            tags = list(m.tags or [])
            caps = _detect_capability(m.id, tags)

            if capability and capability not in caps:
                continue

            models.append({
                "id": m.id,
                "name": m.id.replace("mlx-community/", ""),
                "downloads": m.downloads or 0,
                "likes": m.likes or 0,
                "size": _detect_size(m.id),
                "quant": _detect_quantization(m.id),
                "capabilities": caps,
                "tags": tags[:5],
                "modified": str(m.last_modified)[:10] if m.last_modified else "",
            })

            if len(models) >= limit:
                break
    except Exception as e:
        print(f"  HF API error: {e}")
        return []

    return models


def get_active_model_info(config: Config) -> dict | None:
    """Get info about the currently active model."""
    api = _hf_api()
    if not api or not config.model:
        return None

    try:
        info = api.model_info(config.model)
        return {
            "id": info.id,
            "downloads": info.downloads or 0,
            "likes": info.likes or 0,
            "modified": str(info.last_modified)[:10] if info.last_modified else "",
            "size": _detect_size(info.id),
            "quant": _detect_quantization(info.id),
            "capabilities": _detect_capability(info.id, list(info.tags or [])),
        }
    except Exception:
        return None


def find_updates(config: Config) -> list[dict]:
    """Find models in the same family as the active model that might be newer."""
    if not config.model:
        return []

    # Extract base name (e.g., "gemma" from "mlx-community/gemma-4-31b-it-4bit")
    name = config.model.replace("mlx-community/", "").lower()
    base = re.split(r"[-_\d]", name, 1)[0]
    if len(base) < 3:
        return []

    # Search for newer models in the same family
    candidates = browse_models(search=base, limit=30)

    # Filter to similar size (within 2x)
    active = get_active_model_info(config)
    if not active:
        return candidates[:10]

    active_size = active.get("size", "")
    return [
        c for c in candidates
        if c["id"] != config.model
        and (not active_size or _size_similar(c["size"], active_size))
    ][:10]


def _size_similar(a: str, b: str) -> bool:
    """Check if two size strings are within 2x of each other."""
    if not a or not b:
        return True
    try:
        a_num = float(re.sub(r"[^\d.]", "", a))
        b_num = float(re.sub(r"[^\d.]", "", b))
        if "B" in b.upper():
            b_num *= 1000
        if "B" in a.upper():
            a_num *= 1000
        return 0.5 <= a_num / b_num <= 2.0
    except (ValueError, ZeroDivisionError):
        return True
