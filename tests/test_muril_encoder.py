"""Unit tests for the optional Level 2 frozen MuRIL encoder (mocked & offline-safe)."""

from __future__ import annotations

import importlib
import subprocess
import sys
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import numpy as np
import pytest

if TYPE_CHECKING:
    import torch

from feedback_engine.config import load_configs
from feedback_engine.features import (
    DEFAULT_MURIL_CHECKPOINT,
    FrozenMuRILEncoder,
    MuRILDependencyError,
    MuRILLoadError,
    encode_with_frozen_muril,
    mean_pool_hidden_states,
)


def _deterministic_token_vector(token_id: int, hidden_size: int = 8) -> np.ndarray:
    """Create a deterministic, distinct non-zero vector for each positive token ID."""
    if token_id <= 0:
        # Deliberately huge non-zero sentinel at pad IDs to catch any pooling leak!
        return np.full((hidden_size,), 9999.0, dtype=np.float32)
    base = np.arange(1, hidden_size + 1, dtype=np.float32)
    return np.sin(token_id * 0.37 * base) + (token_id * 0.1)


class _MockBatchTokenizer:
    """Minimal HuggingFace-compatible dynamic-padding mock tokenizer."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __call__(
        self,
        texts: list[str],
        *,
        padding: bool = True,
        truncation: bool = True,
        max_length: int = 160,
        return_tensors: str = "pt",
    ) -> dict[str, Any]:
        import torch

        assert return_tensors == "pt"
        self.calls.append(
            {
                "n_texts": len(texts),
                "padding": padding,
                "truncation": truncation,
                "max_length": max_length,
            }
        )
        encoded_rows: list[list[int]] = []
        for text in texts:
            words = text.strip().split()
            ids = [101] + [1000 + (sum(ord(ch) for ch in w) % 500) for w in words] + [102]
            if truncation:
                ids = ids[:max_length]
            encoded_rows.append(ids)

        max_len = max((len(r) for r in encoded_rows), default=0) if padding else len(encoded_rows[0])
        padded_ids: list[list[int]] = []
        masks: list[list[int]] = []
        for r in encoded_rows:
            pad_len = max_len - len(r)
            padded_ids.append(r + [0] * pad_len)
            masks.append([1] * len(r) + [0] * pad_len)

        return {
            "input_ids": torch.tensor(padded_ids, dtype=torch.long),
            "attention_mask": torch.tensor(masks, dtype=torch.long),
        }


def _make_mock_frozen_bert_model(hidden_size: int = 8, max_position_embeddings: int = 512) -> Any:
    """Construct a tiny deterministic BERT-like PyTorch module lazily (requires optional `torch`)."""
    import torch

    class _MockFrozenBertModel(torch.nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.config = SimpleNamespace(
                hidden_size=hidden_size,
                max_position_embeddings=max_position_embeddings,
            )
            self.hidden_size = hidden_size
            self.proj = torch.nn.Linear(hidden_size, hidden_size, bias=False)
            with torch.no_grad():
                self.proj.weight.copy_(torch.eye(hidden_size))
            self.moved_devices: list[str] = []

        def to(self, *args, **kwargs):  # type: ignore[override]
            target = args[0] if args else kwargs.get("device")
            if target is not None:
                self.moved_devices.append(str(target))
            return super().to(*args, **kwargs)

        def forward(
            self,
            input_ids: torch.Tensor,
            attention_mask: torch.Tensor | None = None,
            token_type_ids: torch.Tensor | None = None,
        ) -> Any:
            bsz, seq_len = input_ids.shape
            hidden = torch.zeros((bsz, seq_len, self.hidden_size), dtype=torch.float32, device=input_ids.device)
            for i in range(bsz):
                for j in range(seq_len):
                    tok = int(input_ids[i, j].item())
                    hidden[i, j] = torch.tensor(
                        _deterministic_token_vector(tok, self.hidden_size),
                        dtype=torch.float32,
                        device=input_ids.device,
                    )
            mask = (input_ids > 0).unsqueeze(-1)
            out = torch.where(mask, self.proj(hidden), hidden)
            return SimpleNamespace(last_hidden_state=out)

    return _MockFrozenBertModel()


def test_default_level1_baseline_unchanged_and_opt_in_enforced():
    cfg = load_configs("configs")
    assert cfg.model["level1_baseline"]["classifier_type"] == "logistic_regression"
    assert cfg.model["level2_muril"]["enabled"] is False
    assert cfg.model["level2_muril"]["checkpoint"] == DEFAULT_MURIL_CHECKPOINT
    assert cfg.model["level2_muril"]["frozen"] is True
    assert cfg.model["level2_muril"]["trust_remote_code"] is False

    # Calling functional wrapper without explicit opt-in stays cleanly blocked
    with pytest.raises(RuntimeError, match="Level 2"):
        encode_with_frozen_muril(["Freezer warm"])

    with pytest.raises(RuntimeError, match="disabled by configuration"):
        FrozenMuRILEncoder.from_config(cfg.model, require_enabled=True)


def test_lazy_import_does_not_load_torch_or_transformers_at_module_import():
    code = (
        "import sys; "
        "import feedback_engine.features.muril_encoder; "
        "assert 'torch' not in sys.modules; "
        "assert 'transformers' not in sys.modules; "
        "print('OK')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert proc.stdout.strip() == "OK"


def test_attention_mask_mean_pooling_formula_and_all_padding_safety():
    torch = pytest.importorskip("torch", reason="Optional [muril] extra ('torch') not installed")
    hidden = torch.tensor(
        [
            [[1.0, 2.0], [3.0, 4.0], [999.0, float("nan")]],
            [[5.0, -5.0], [100.0, 200.0], [300.0, 400.0]],
        ],
        dtype=torch.float32,
    )
    mask = torch.tensor([[1, 1, 0], [0, 0, 0]], dtype=torch.long)
    pooled = mean_pool_hidden_states(hidden, mask, torch_mod=torch)

    assert pooled.dtype == torch.float32
    assert tuple(pooled.shape) == (2, 2)
    assert torch.all(torch.isfinite(pooled))
    assert np.allclose(pooled[0].numpy(), np.array([2.0, 3.0], dtype=np.float32), atol=1e-6)
    assert np.allclose(pooled[1].numpy(), np.array([0.0, 0.0], dtype=np.float32), atol=1e-6)


def test_output_shape_order_padding_exclusion_and_batch_single_consistency():
    pytest.importorskip("torch", reason="Optional [muril] extra ('torch') not installed")
    mock_tok = _MockBatchTokenizer()
    mock_mdl = _make_mock_frozen_bert_model(hidden_size=8)
    mock_mdl.train()  # Start intentionally in train() mode to test automatic eval() switch

    encoder = FrozenMuRILEncoder(
        max_length=16,
        batch_size=2,
        device="cpu",
        tokenizer=mock_tok,
        model=mock_mdl,
    )
    texts = [
        "short",
        "very long complaint with many distinct retail words about freezer failure",
        "upi fail hai",
        "",
        "damaged milk packet at counter 2",
    ]

    emb_batched = encoder.encode(texts, batch_size=3)
    assert emb_batched.shape == (5, 8)
    assert emb_batched.dtype == np.float32
    assert np.all(np.isfinite(emb_batched))

    # Order preservation
    emb_reversed = encoder.encode(list(reversed(texts)), batch_size=2)
    assert np.allclose(emb_batched, emb_reversed[::-1], atol=1e-6)

    # Padding exclusion + Batch vs single-record consistency
    single_embs = np.vstack([encoder.encode([t], batch_size=1) for t in texts])
    assert np.allclose(emb_batched, single_embs, atol=1e-6)

    # Explicitly confirm single short sentence alone == same short sentence padded to length 11
    short_only = encoder.encode(["short"], batch_size=1)
    short_padded = encoder.encode(["short", "a b c d e f g h i"], batch_size=2)[0:1]
    assert np.allclose(short_only, short_padded, atol=1e-6)


def test_empty_inputs_whitespace_truncation_and_invalid_input_types():
    pytest.importorskip("torch", reason="Optional [muril] extra ('torch') not installed")
    mock_tok = _MockBatchTokenizer()
    mock_mdl = _make_mock_frozen_bert_model(hidden_size=12, max_position_embeddings=64)
    encoder = FrozenMuRILEncoder(
        max_length=8,
        batch_size=4,
        tokenizer=mock_tok,
        model=mock_mdl,
        default_embedding_dim=12,
    )

    # Empty list -> (0, 12) float32 without error
    out_empty = encoder.encode_with_metadata([])
    assert out_empty.embeddings.shape == (0, 12)
    assert out_empty.embeddings.dtype == np.float32
    assert out_empty.n_records == 0

    # Empty string & whitespace -> finite float32 (2, 12)
    emb_ws = encoder.encode(["", "   "])
    assert emb_ws.shape == (2, 12)
    assert emb_ws.dtype == np.float32
    assert np.all(np.isfinite(emb_ws))

    # Long input truncation check
    long_text = " ".join(f"word{i}" for i in range(40))
    res_long = encoder.encode_with_metadata(["tiny", long_text], max_length=8)
    assert res_long.max_sequence_length_observed == 8
    assert res_long.at_max_length_count == 1
    assert mock_tok.calls[-1]["truncation"] is True
    assert mock_tok.calls[-1]["max_length"] == 8

    # Reject single scalar string instead of Sequence[str]
    with pytest.raises(TypeError, match="not a single str"):
        encoder.encode("single string")  # type: ignore[arg-type]

    # Reject max_length > max_position_embeddings
    with pytest.raises(ValueError, match="max_position_embeddings"):
        encoder.encode(["hello"], max_length=128)


def test_cpu_device_behavior_frozen_weights_and_cleanup():
    torch = pytest.importorskip("torch", reason="Optional [muril] extra ('torch') not installed")
    mock_tok = _MockBatchTokenizer()
    mock_mdl = _make_mock_frozen_bert_model(hidden_size=8)
    mock_mdl.train()
    before_weights = mock_mdl.proj.weight.detach().clone()

    with FrozenMuRILEncoder(
        device="cpu",
        tokenizer=mock_tok,
        model=mock_mdl,
    ) as encoder:
        assert not encoder.is_frozen  # Still in train() until lazy load runs
        out = encoder.encode_with_metadata(["freezer leak", "checkout slow"], batch_size=2)

        assert out.device == "cpu"
        assert mock_mdl.moved_devices == ["cpu"]
        assert encoder.is_frozen is True
        assert mock_mdl.training is False
        assert all(not p.requires_grad and p.grad is None for p in mock_mdl.parameters())
        assert torch.equal(mock_mdl.proj.weight, before_weights)
        assert out.feature_provenance == f"level2_frozen_muril_attention_mask_mean:{DEFAULT_MURIL_CHECKPOINT}:cpu"
        assert out.model_version == "level2-muril-frozen-v1"

    # Context exit cleanly releases references
    assert encoder.is_loaded is False

    with pytest.raises(ValueError, match="Unsupported MuRIL execution device"):
        FrozenMuRILEncoder(device="cuda:99").load()

    with pytest.raises(ValueError, match="trust_remote_code"):
        FrozenMuRILEncoder(trust_remote_code=True)

    with pytest.raises(ValueError, match="frozen=True"):
        FrozenMuRILEncoder(frozen=False)


def test_mps_unavailable_guard_does_not_silently_fallback(monkeypatch):
    torch = pytest.importorskip("torch", reason="Optional [muril] extra ('torch') not installed")
    mps_backend = getattr(getattr(torch, "backends", None), "mps", None)
    if mps_backend is not None:
        monkeypatch.setattr(mps_backend, "is_available", lambda: False)

    enc = FrozenMuRILEncoder(
        device="mps",
        tokenizer=_MockBatchTokenizer(),
        model=_make_mock_frozen_bert_model(hidden_size=8),
    )
    with pytest.raises(RuntimeError, match="MPS backend is unavailable"):
        enc.load()


def test_from_config_reads_model_yaml_defaults():
    cfg = load_configs("configs")
    enc = FrozenMuRILEncoder.from_config(cfg.model, require_enabled=False, local_files_only=True)
    assert enc.checkpoint == DEFAULT_MURIL_CHECKPOINT
    assert enc.max_length == 160
    assert enc.batch_size == 32
    assert enc.requested_device == "cpu"
    assert enc.pooling == "attention_mask_mean"
    assert enc.trust_remote_code is False
    assert enc.local_files_only is True


def test_missing_optional_dependencies_raises_clear_error(monkeypatch):
    real_import = importlib.import_module

    def _fake_import(name: str, package: str | None = None):
        if name == "transformers":
            raise ImportError("No module named 'transformers'")
        return real_import(name, package)

    monkeypatch.setattr(importlib, "import_module", _fake_import)
    encoder = FrozenMuRILEncoder()
    with pytest.raises(MuRILDependencyError, match=r"pip install -e '\.\[muril\]'"):
        encoder.encode(["test text"])


def test_model_loading_failures_and_trust_remote_code_false():
    pytest.importorskip("torch", reason="Optional [muril] extra ('torch') not installed")
    seen_kwargs: list[dict[str, Any]] = []

    def _ok_tok(ckpt: str, **kwargs: Any):
        seen_kwargs.append({"loader": "tok", "ckpt": ckpt, **kwargs})
        return _MockBatchTokenizer()

    def _failing_mdl(ckpt: str, **kwargs: Any):
        seen_kwargs.append({"loader": "mdl", "ckpt": ckpt, **kwargs})
        raise OSError("Simulated offline HuggingFace Hub connection failure")

    encoder = FrozenMuRILEncoder(
        checkpoint="google/muril-base-cased",
        local_files_only=True,
        tokenizer_loader=_ok_tok,
        model_loader=_failing_mdl,
    )
    with pytest.raises(MuRILLoadError, match="google/muril-base-cased"):
        encoder.load()

    assert encoder.is_loaded is False
    assert all(call["trust_remote_code"] is False for call in seen_kwargs)
    assert all(call["local_files_only"] is True for call in seen_kwargs)

    # Functional opt-in call with custom encoder works and keeps Level 1 cleanly separated
    working = FrozenMuRILEncoder(tokenizer=_MockBatchTokenizer(), model=_make_mock_frozen_bert_model(hidden_size=8))
    res = encode_with_frozen_muril(["opt-in batch"], enabled=True, encoder=working, return_metadata=True)
    assert res.embeddings.shape == (1, 8)
    assert res.frozen is True
