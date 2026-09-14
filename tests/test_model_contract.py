from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import numpy as np

from mymulme.config import JINA_CODE_REVISION, JINA_MODEL_ID, JINA_MODEL_REVISION
from mymulme.models import JinaService


class FakeModel:
    def eval(self):
        return self

    def to(self, device):
        self.device = device
        return self


def test_jina_loader_uses_exact_model_revisions_and_current_dtype_keyword():
    captured = {}

    class AutoModel:
        @staticmethod
        def from_pretrained(model_id, **kwargs):
            captured["model_id"] = model_id
            captured.update(kwargs)
            return FakeModel()

    fake_torch = ModuleType("torch")
    fake_torch.float16 = "fp16"
    fake_torch.float32 = "fp32"
    fake_torch.cuda = SimpleNamespace(is_available=lambda: False, empty_cache=lambda: None)
    fake_transformers = ModuleType("transformers")
    fake_transformers.AutoModel = AutoModel

    with patch.dict(sys.modules, {"torch": fake_torch, "transformers": fake_transformers}):
        service = JinaService(force_cpu=True)
        service.load()

    assert captured["model_id"] == JINA_MODEL_ID
    assert captured["revision"] == JINA_MODEL_REVISION
    assert captured["code_revision"] == JINA_CODE_REVISION
    assert captured["dtype"] == "fp32"
    assert "torch_dtype" not in captured
    assert captured["trust_remote_code"] is True
    assert captured["use_text_flash_attn"] is False
    assert captured["use_vision_xformers"] is False


def test_jina_selects_cpu_proactively_on_four_gb_cuda_device():
    captured = {}

    class AutoModel:
        @staticmethod
        def from_pretrained(model_id, **kwargs):
            captured.update(kwargs)
            return FakeModel()

    fake_torch = ModuleType("torch")
    fake_torch.float16 = "fp16"
    fake_torch.float32 = "fp32"
    fake_torch.cuda = SimpleNamespace(
        is_available=lambda: True,
        get_device_properties=lambda index: SimpleNamespace(total_memory=4 * 1024**3),
        empty_cache=lambda: None,
    )
    fake_transformers = ModuleType("transformers")
    fake_transformers.AutoModel = AutoModel

    with patch.dict(sys.modules, {"torch": fake_torch, "transformers": fake_transformers}):
        service = JinaService(force_cpu=False)
        service.load()

    assert service.device == "cpu"
    assert service.dtype_name == "float32"
    assert "below 6-GB" in service.device_policy
    assert captured["dtype"] == "fp32"
