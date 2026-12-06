"""Optional Level 2 frozen MuRIL multilingual encoder and pooling utilities.

Note:
- Level 1 baseline (Char/Word TF-IDF + Logistic Regression) remains the default model.
- This module is explicitly opt-in (`level2_muril.enabled: true` or `FrozenMuRILEncoder`)
  and does not import `torch` or `transformers` unless invoked.
- Verified upstream metadata for `google/muril-base-cased`: Apache-2.0 license,
  BERT-base cased architecture (hidden_size=768, max_position_embeddings=512).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
import gc
import importlib
import threading
import time
from typing import Any, Optional

import numpy as np

from feedback_engine.logging_utils import get_logger

logger = get_logger(__name__)

DEFAULT_MURIL_CHECKPOINT = "google/muril-base-cased"
DEFAULT_MURIL_LICENSE = "apache-2.0"
DEFAULT_POOLING = "attention_mask_mean"
DEFAULT_MAX_LENGTH = 160
DEFAULT_BATCH_SIZE = 32
DEFAULT_DEVICE = "cpu"
DEFAULT_EMBEDDING_DIM = 768
MODEL_VERSION_TAG = "level2-muril-frozen-v1"


class MuRILDependencyError(ImportError):
    """Raised when optional MuRIL runtime packages (`torch`, `transformers`) are missing."""


class MuRILLoadError(RuntimeError):
    """Raised when the configured MuRIL tokenizer or model checkpoint cannot be loaded."""


@dataclass(frozen=True)
class MuRILEncodingOutput:
    """Embeddings plus explicit Level 2 provenance and execution metadata."""

    embeddings: np.ndarray
    checkpoint: str
    pooling: str
    frozen: bool
    device: str
    max_length: int
    batch_size: int
    n_records: int
    embedding_dim: int
    at_max_length_count: int
    max_sequence_length_observed: int
    load_seconds: float
    encode_seconds: float
    feature_provenance: str
    model_version: str = MODEL_VERSION_TAG


def _import_muril_runtime() -> tuple[Any, Any, Any]:
    """Lazily import `torch`, `AutoTokenizer`, and `AutoModel` only when needed."""
    missing: list[str] = []
    torch_mod: Any = None
    transformers_mod: Any = None

    try:
        torch_mod = importlib.import_module("torch")
    except ImportError:
        missing.append("torch")

    try:
        transformers_mod = importlib.import_module("transformers")
    except ImportError:
        missing.append("transformers")

    if missing:
        raise MuRILDependencyError(
            "Optional MuRIL dependencies missing: "
            f"{', '.join(missing)}. Install them cleanly with `pip install -e '.[muril]'` "
            "(Level 1 TF-IDF baseline does not require PyTorch/Transformers)."
        )

    auto_tokenizer = getattr(transformers_mod, "AutoTokenizer", None)
    auto_model = getattr(transformers_mod, "AutoModel", None)
    if auto_tokenizer is None or auto_model is None:
        raise MuRILDependencyError(
            "Installed `transformers` package does not expose AutoTokenizer/AutoModel."
        )
    return torch_mod, auto_tokenizer, auto_model


def _resolve_device(device: str, torch_mod: Any) -> str:
    """Validate execution device with strict CPU-first semantics."""
    norm_dev = str(device).strip().lower()
    if norm_dev == "cpu":
        return "cpu"
    if norm_dev == "mps":
        mps_backend = getattr(getattr(torch_mod, "backends", None), "mps", None)
        if mps_backend is None or not (mps_backend.is_built() and mps_backend.is_available()):
            raise RuntimeError(
                "MPS device requested for MuRIL, but PyTorch MPS backend is unavailable. "
                "Use device='cpu' instead."
            )
        return "mps"
    raise ValueError(
        f"Unsupported MuRIL execution device {device!r}. Supported values: 'cpu', 'mps'."
    )


def mean_pool_hidden_states(last_hidden_state: Any, attention_mask: Any, torch_mod: Any = None) -> Any:
    """Compute float32 attention-mask-weighted mean pooling excluding padding tokens.

    Formula:
        embedding = sum(hidden_state * attention_mask) / sum(attention_mask)
    Rows whose attention mask sums to zero safely evaluate to finite zeros.
    """
    torch_rt = torch_mod if torch_mod is not None else importlib.import_module("torch")
    if getattr(last_hidden_state, "ndim", None) != 3:
        raise ValueError(
            f"last_hidden_state must be a 3D tensor (B, L, H), got ndim={getattr(last_hidden_state, 'ndim', None)}."
        )
    if tuple(attention_mask.shape) != tuple(last_hidden_state.shape[:2]):
        raise ValueError(
            f"attention_mask shape {tuple(attention_mask.shape)} does not match "
            f"last_hidden_state batch/sequence shape {tuple(last_hidden_state.shape[:2])}."
        )

    state_f32 = last_hidden_state.to(dtype=torch_rt.float32)
    mask_f32 = attention_mask.to(device=state_f32.device, dtype=torch_rt.float32).unsqueeze(-1)
    # Zero out masked positions before multiplying so pad-slot NaN/Inf cannot propagate via 0 * NaN.
    safe_state = state_f32.masked_fill(mask_f32 == 0.0, 0.0)
    masked_sum = (safe_state * mask_f32).sum(dim=1)
    token_counts = mask_f32.sum(dim=1)
    pooled = torch_rt.where(
        token_counts > 0.0,
        masked_sum / token_counts.clamp(min=1e-9),
        torch_rt.zeros_like(masked_sum),
    )
    return pooled.to(dtype=torch_rt.float32)


def _validate_texts_input(texts: Sequence[str]) -> list[str]:
    if isinstance(texts, (str, bytes)):
        raise TypeError("`texts` must be a sequence of strings (e.g., list[str]), not a single str/bytes.")
    text_list = list(texts)
    for idx, item in enumerate(text_list):
        if not isinstance(item, str):
            raise TypeError(f"All items in `texts` must be str; got {type(item).__name__} at index {idx}.")
    return text_list


class FrozenMuRILEncoder:
    """Lazy-loading, frozen Level 2 multilingual encoder (`google/muril-base-cased`)."""

    def __init__(
        self,
        checkpoint: str = DEFAULT_MURIL_CHECKPOINT,
        *,
        max_length: int = DEFAULT_MAX_LENGTH,
        batch_size: int = DEFAULT_BATCH_SIZE,
        device: str = DEFAULT_DEVICE,
        pooling: str = DEFAULT_POOLING,
        frozen: bool = True,
        trust_remote_code: bool = False,
        local_files_only: bool = False,
        default_embedding_dim: int = DEFAULT_EMBEDDING_DIM,
        tokenizer: Any = None,
        model: Any = None,
        tokenizer_loader: Optional[Callable[..., Any]] = None,
        model_loader: Optional[Callable[..., Any]] = None,
    ) -> None:
        if not checkpoint or not str(checkpoint).strip():
            raise ValueError("MuRIL `checkpoint` identifier must be a non-empty string.")
        if bool(trust_remote_code):
            raise ValueError("`trust_remote_code=True` is prohibited for MuRIL checkpoint loading.")
        if not bool(frozen):
            raise ValueError(
                "Only frozen MuRIL feature extraction (`frozen=True`) is allowed in this iteration; "
                "transformer fine-tuning is disabled."
            )
        if str(pooling) != DEFAULT_POOLING:
            raise ValueError(
                f"Unsupported pooling mode {pooling!r}; only {DEFAULT_POOLING!r} is supported."
            )
        if int(max_length) <= 0:
            raise ValueError(f"`max_length` must be positive, got {max_length}.")
        if int(batch_size) <= 0:
            raise ValueError(f"`batch_size` must be positive, got {batch_size}.")
        if int(default_embedding_dim) <= 0:
            raise ValueError(f"`default_embedding_dim` must be positive, got {default_embedding_dim}.")

        self.checkpoint = str(checkpoint).strip()
        self.max_length = int(max_length)
        self.batch_size = int(batch_size)
        self.requested_device = str(device).strip().lower()
        self.pooling = str(pooling)
        self.frozen = True
        self.trust_remote_code = False
        self.local_files_only = bool(local_files_only)
        self._default_embedding_dim = int(default_embedding_dim)

        self._tokenizer = tokenizer
        self._model = model
        self._tokenizer_loader = tokenizer_loader
        self._model_loader = model_loader
        self._resolved_device: Optional[str] = None
        self._last_load_seconds: float = 0.0
        self._lock = threading.RLock()

    @classmethod
    def from_config(
        cls,
        model_cfg: Mapping[str, Any],
        *,
        require_enabled: bool = False,
        local_files_only: bool = False,
    ) -> "FrozenMuRILEncoder":
        """Instantiate encoder settings strictly from `configs/model.yaml` (`level2_muril`)."""
        l2_cfg = model_cfg.get("level2_muril", {}) if isinstance(model_cfg, Mapping) else {}
        if not isinstance(l2_cfg, Mapping):
            raise ValueError("`level2_muril` configuration section must be a mapping.")
        if require_enabled and not bool(l2_cfg.get("enabled", False)):
            raise RuntimeError(
                "Level 2 MuRIL encoder is disabled by configuration (`level2_muril.enabled: false`). "
                "Level 1 TF-IDF baseline remains active."
            )
        return cls(
            checkpoint=str(l2_cfg.get("checkpoint", DEFAULT_MURIL_CHECKPOINT)),
            max_length=int(l2_cfg.get("max_length", DEFAULT_MAX_LENGTH)),
            batch_size=int(l2_cfg.get("batch_size", DEFAULT_BATCH_SIZE)),
            device=str(l2_cfg.get("device", DEFAULT_DEVICE)),
            pooling=str(l2_cfg.get("pooling", DEFAULT_POOLING)),
            frozen=bool(l2_cfg.get("frozen", True)),
            trust_remote_code=bool(l2_cfg.get("trust_remote_code", False)),
            local_files_only=local_files_only,
        )

    @property
    def is_loaded(self) -> bool:
        return self._tokenizer is not None and self._model is not None

    @property
    def device(self) -> str:
        return self._resolved_device or self.requested_device

    @property
    def embedding_dim(self) -> int:
        if self._model is not None:
            cfg = getattr(self._model, "config", None)
            h_size = getattr(cfg, "hidden_size", None)
            if isinstance(h_size, int) and h_size > 0:
                return h_size
        return self._default_embedding_dim

    @property
    def last_load_seconds(self) -> float:
        return self._last_load_seconds

    @property
    def feature_provenance(self) -> str:
        return f"level2_frozen_muril_{self.pooling}:{self.checkpoint}:{self.device}"

    @property
    def is_frozen(self) -> bool:
        if self._model is None:
            return True
        if getattr(self._model, "training", False):
            return False
        params = list(self._model.parameters()) if hasattr(self._model, "parameters") else []
        return all(not getattr(p, "requires_grad", False) for p in params)

    def metadata(self) -> dict[str, Any]:
        return {
            "checkpoint": self.checkpoint,
            "verified_license": DEFAULT_MURIL_LICENSE,
            "pooling": self.pooling,
            "frozen": self.frozen,
            "trust_remote_code": self.trust_remote_code,
            "max_length": self.max_length,
            "batch_size": self.batch_size,
            "device": self.device,
            "embedding_dim": self.embedding_dim,
            "loaded": self.is_loaded,
            "is_frozen_verified": self.is_frozen,
            "load_seconds": self._last_load_seconds,
            "feature_provenance": self.feature_provenance,
            "model_version": MODEL_VERSION_TAG,
        }

    def load(self) -> float:
        """Lazily load tokenizer & model, freeze parameters, set eval mode, and move to device."""
        with self._lock:
            if self.is_loaded and self._resolved_device is not None:
                return 0.0

            torch_mod, auto_tokenizer_cls, auto_model_cls = _import_muril_runtime()
            resolved_dev = _resolve_device(self.requested_device, torch_mod)

            t0 = time.perf_counter()
            try:
                loaded_tok = self._tokenizer
                if loaded_tok is None:
                    tok_loader = self._tokenizer_loader or auto_tokenizer_cls.from_pretrained
                    loaded_tok = tok_loader(
                        self.checkpoint,
                        trust_remote_code=False,
                        local_files_only=self.local_files_only,
                    )
                loaded_mdl = self._model
                if loaded_mdl is None:
                    mdl_loader = self._model_loader or auto_model_cls.from_pretrained
                    loaded_mdl = mdl_loader(
                        self.checkpoint,
                        trust_remote_code=False,
                        local_files_only=self.local_files_only,
                    )
            except MuRILDependencyError:
                raise
            except Exception as exc:
                raise MuRILLoadError(
                    f"Failed to load MuRIL checkpoint {self.checkpoint!r} "
                    f"(local_files_only={self.local_files_only}): {type(exc).__name__}: {exc}. "
                    "Verify network/Hugging Face cache access (note: set HF_HUB_DISABLE_XET=1 if "
                    "hf_xet stalls on large downloads)."
                ) from exc

            max_pos = getattr(getattr(loaded_mdl, "config", None), "max_position_embeddings", None)
            if isinstance(max_pos, int) and self.max_length > max_pos:
                raise ValueError(
                    f"Configured max_length={self.max_length} exceeds model "
                    f"max_position_embeddings={max_pos} for {self.checkpoint!r}."
                )

            if hasattr(loaded_mdl, "parameters"):
                for param in loaded_mdl.parameters():
                    param.requires_grad_(False)
            if hasattr(loaded_mdl, "eval"):
                loaded_mdl.eval()
            if hasattr(loaded_mdl, "to"):
                loaded_mdl = loaded_mdl.to(resolved_dev)

            self._tokenizer = loaded_tok
            self._model = loaded_mdl

            self._resolved_device = resolved_dev
            self._last_load_seconds = float(max(time.perf_counter() - t0, 0.0))
            logger.info(
                "Loaded frozen MuRIL encoder %s on %s in %.3fs (dim=%d).",
                self.checkpoint,
                resolved_dev,
                self._last_load_seconds,
                self.embedding_dim,
            )
            return self._last_load_seconds

    def encode_with_metadata(
        self,
        texts: Sequence[str],
        *,
        batch_size: Optional[int] = None,
        max_length: Optional[int] = None,
    ) -> MuRILEncodingOutput:
        """Encode strings into float32 attention-mask mean-pooled embeddings in input order."""
        text_list = _validate_texts_input(texts)
        eff_batch_size = int(batch_size) if batch_size is not None else self.batch_size
        eff_max_length = int(max_length) if max_length is not None else self.max_length
        if eff_batch_size <= 0:
            raise ValueError(f"`batch_size` must be positive, got {eff_batch_size}.")
        if eff_max_length <= 0:
            raise ValueError(f"`max_length` must be positive, got {eff_max_length}.")

        if not text_list:
            dim = self.embedding_dim
            empty = np.empty((0, dim), dtype=np.float32)
            return MuRILEncodingOutput(
                embeddings=empty,
                checkpoint=self.checkpoint,
                pooling=self.pooling,
                frozen=True,
                device=self.device,
                max_length=eff_max_length,
                batch_size=eff_batch_size,
                n_records=0,
                embedding_dim=dim,
                at_max_length_count=0,
                max_sequence_length_observed=0,
                load_seconds=self._last_load_seconds,
                encode_seconds=0.0,
                feature_provenance=self.feature_provenance,
            )

        torch_mod, _, _ = _import_muril_runtime()
        load_elapsed = self.load()

        max_pos = getattr(getattr(self._model, "config", None), "max_position_embeddings", None)
        if isinstance(max_pos, int) and eff_max_length > max_pos:
            raise ValueError(
                f"Requested max_length={eff_max_length} exceeds model "
                f"max_position_embeddings={max_pos} for {self.checkpoint!r}."
            )

        target_dev = self._resolved_device or _resolve_device(self.requested_device, torch_mod)
        if not self.is_frozen:
            for param in self._model.parameters():
                param.requires_grad_(False)
            self._model.eval()

        batches_out: list[np.ndarray] = []
        at_max_len = 0
        max_seq_len_seen = 0

        t0 = time.perf_counter()
        with torch_mod.inference_mode():
            for start in range(0, len(text_list), eff_batch_size):
                batch_texts = text_list[start : start + eff_batch_size]
                tokenized = self._tokenizer(
                    batch_texts,
                    padding=True,
                    truncation=True,
                    max_length=eff_max_length,
                    return_tensors="pt",
                )
                attn_mask = tokenized.get("attention_mask") if hasattr(tokenized, "get") else tokenized["attention_mask"]
                if attn_mask is None:
                    raise RuntimeError("Tokenizer did not return `attention_mask` required for mean pooling.")

                # Track observed tokenized sequence lengths before device transfer
                row_lengths = attn_mask.sum(dim=1)
                if row_lengths.numel() > 0:
                    max_seq_len_seen = max(max_seq_len_seen, int(attn_mask.shape[1]))
                    at_max_len += int((row_lengths >= eff_max_length).sum().item())

                model_inputs = {
                    k: (v.to(target_dev) if hasattr(v, "to") else v)
                    for k, v in tokenized.items()
                }
                outputs = self._model(**model_inputs)
                hidden_states = (
                    outputs.last_hidden_state
                    if hasattr(outputs, "last_hidden_state")
                    else outputs[0]
                )
                pooled = mean_pool_hidden_states(
                    hidden_states,
                    model_inputs["attention_mask"],
                    torch_mod=torch_mod,
                )
                batch_arr = np.ascontiguousarray(
                    pooled.detach().to(device="cpu", dtype=torch_mod.float32).numpy(),
                    dtype=np.float32,
                )
                if not np.all(np.isfinite(batch_arr)):
                    raise RuntimeError("MuRIL encoder produced non-finite (NaN/Inf) embedding values.")
                batches_out.append(batch_arr)

        encode_elapsed = float(max(time.perf_counter() - t0, 0.0))
        embeddings = (
            np.vstack(batches_out).astype(np.float32, copy=False)
            if len(batches_out) > 1
            else batches_out[0]
        )
        return MuRILEncodingOutput(
            embeddings=embeddings,
            checkpoint=self.checkpoint,
            pooling=self.pooling,
            frozen=True,
            device=target_dev,
            max_length=eff_max_length,
            batch_size=eff_batch_size,
            n_records=len(text_list),
            embedding_dim=int(embeddings.shape[1]),
            at_max_length_count=at_max_len,
            max_sequence_length_observed=max_seq_len_seen,
            load_seconds=load_elapsed if load_elapsed > 0.0 else self._last_load_seconds,
            encode_seconds=encode_elapsed,
            feature_provenance=self.feature_provenance,
        )

    def encode(
        self,
        texts: Sequence[str],
        *,
        batch_size: Optional[int] = None,
        max_length: Optional[int] = None,
    ) -> np.ndarray:
        """Encode input strings in exact order as a `(N, D)` `float32` NumPy array."""
        return self.encode_with_metadata(
            texts,
            batch_size=batch_size,
            max_length=max_length,
        ).embeddings

    def unload(self) -> None:
        """Release model and tokenizer references and free accelerator caches cleanly."""
        with self._lock:
            was_mps = self._resolved_device == "mps"
            self._model = None
            self._tokenizer = None
            self._resolved_device = None
            gc.collect()
            if was_mps:
                try:
                    torch_mod = importlib.import_module("torch")
                    mps_mod = getattr(torch_mod, "mps", None)
                    if mps_mod is not None and hasattr(mps_mod, "empty_cache"):
                        mps_mod.empty_cache()
                except Exception:
                    pass

    close = unload

    def __enter__(self) -> "FrozenMuRILEncoder":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.unload()


def encode_with_frozen_muril(
    texts: Sequence[str],
    *,
    enabled: bool = False,
    model_cfg: Optional[Mapping[str, Any]] = None,
    checkpoint: str = DEFAULT_MURIL_CHECKPOINT,
    max_length: Optional[int] = None,
    batch_size: Optional[int] = None,
    device: str = DEFAULT_DEVICE,
    local_files_only: bool = False,
    encoder: Optional[FrozenMuRILEncoder] = None,
    return_metadata: bool = False,
) -> np.ndarray | MuRILEncodingOutput:
    """Explicit opt-in functional interface for Level 2 frozen MuRIL embeddings."""
    cfg_enabled = bool((model_cfg or {}).get("level2_muril", {}).get("enabled", False))
    if not (bool(enabled) or cfg_enabled):
        raise RuntimeError(
            "Level 2 frozen MuRIL feature extraction is disabled by default (`level2_muril.enabled: false`). "
            "Level 1 TF-IDF + Logistic Regression remains the default classifier. "
            "Pass `enabled=True` (or set `level2_muril.enabled=true` in config) to opt in."
        )

    if encoder is not None:
        res = encoder.encode_with_metadata(texts, batch_size=batch_size, max_length=max_length)
    elif model_cfg is not None:
        with FrozenMuRILEncoder.from_config(
            model_cfg,
            require_enabled=not bool(enabled),
            local_files_only=local_files_only,
        ) as active_encoder:
            res = active_encoder.encode_with_metadata(texts, batch_size=batch_size, max_length=max_length)
    else:
        with FrozenMuRILEncoder(
            checkpoint=checkpoint,
            max_length=max_length if max_length is not None else DEFAULT_MAX_LENGTH,
            batch_size=batch_size if batch_size is not None else DEFAULT_BATCH_SIZE,
            device=device,
            local_files_only=local_files_only,
        ) as active_encoder:
            res = active_encoder.encode_with_metadata(texts)

    return res if return_metadata else res.embeddings
