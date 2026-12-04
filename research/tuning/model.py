"""Offline Qwen2 causal LM and supervised, completion-only LoRA."""

import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import random

from . import evaluation
from .dataset import TOOLS, digest, packed, require

PACKAGES = {"torch": "2.9.1", "transformers": "4.57.6", "peft": "0.18.1", "safetensors": "0.6.2"}
PARAMS = dict(seed=1649, rank=8, alpha=16, epochs=2, learning_rate=0.0002, max_tokens=768, max_new_tokens=80)
BASE_FILES = {
    "config.json",
    "tokenizer_config.json",
    "tokenizer.json",
    "generation_config.json",
    "model.safetensors",
    "special_tokens_map.json",
    "vocab.json",
    "merges.txt",
    "LICENSE",
    "chat_template.jinja",
}
ADAPTER_FILES = {"adapter_config.json", "adapter_model.safetensors"}


def fingerprint(folder, adapter=False):
    allowed = ADAPTER_FILES if adapter else BASE_FILES
    files = {p.name for p in folder.iterdir()}
    required = (
        ADAPTER_FILES
        if adapter
        else {"config.json", "tokenizer_config.json", "tokenizer.json", "model.safetensors", "LICENSE"}
    )
    require(
        required <= files and files <= allowed | ({"README.md"} if adapter else set()),
        "Unexpected model bundle inventory",
    )
    receipt = {}
    for name in sorted(files & allowed):
        path = folder / name
        require(
            path.is_file() and path.stat().st_size <= (100_000_000 if adapter else 3_000_000_000),
            "Unexpected model file size",
        )
        with path.open("rb") as f:
            receipt[name] = hashlib.file_digest(f, "sha256").hexdigest()
    return digest(receipt)


def environment():
    from importlib.metadata import distributions
    import platform
    import torch

    for name, version in PACKAGES.items():
        require(
            importlib.metadata.version(name).split("+")[0] == version,
            "Install the pinned training dependencies",
        )
    return dict(
        python=platform.python_version(),
        platform=platform.platform(),
        torch_cuda=torch.version.cuda,
        packages={dist.metadata["Name"]: dist.version for dist in distributions() if dist.metadata["Name"]},
    )


def seed():
    import torch

    random.seed(PARAMS["seed"])
    torch.manual_seed(PARAMS["seed"])
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(1)


def load_base(folder, device):
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        CUBLAS_WORKSPACE_CONFIG=":4096:8",
    )
    import torch
    from transformers import AutoTokenizer, Qwen2ForCausalLM

    seed()
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    require(
        config["model_type"] == "qwen2"
        and config["hidden_size"] <= 1024
        and config["num_hidden_layers"] <= 32,
        "Expected the reviewed small Qwen2 architecture",
    )
    tokenizer = AutoTokenizer.from_pretrained(folder, local_files_only=True, trust_remote_code=False)
    model = Qwen2ForCausalLM.from_pretrained(
        folder, local_files_only=True, use_safetensors=True, dtype=torch.float32, attn_implementation="eager"
    )
    return model.to(device).eval(), tokenizer


def tokens(tokenizer, messages):
    return tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True)


def fit(model, tokenizer, rows, output):
    import torch
    from peft import LoraConfig, get_peft_model

    seed()
    adapter = get_peft_model(
        model,
        LoraConfig(
            r=PARAMS["rank"],
            lora_alpha=PARAMS["alpha"],
            target_modules=["q_proj", "v_proj"],
            lora_dropout=0.0,
            bias="none",
            task_type="CAUSAL_LM",
        ),
    )
    adapter.train()
    trainable = [p for p in adapter.parameters() if p.requires_grad]
    require(
        trainable and all("lora_" in name for name, p in adapter.named_parameters() if p.requires_grad),
        "Unexpected trainable base weights",
    )
    optim = torch.optim.AdamW(trainable, lr=PARAMS["learning_rate"])
    rng = random.Random(PARAMS["seed"])
    ordered = sorted(rows, key=lambda r: r["id"])
    # Leave the current family out of retrieval, including all its other checkpoints.
    samples = []
    for row in ordered:
        pool = [r for r in ordered if r["family"] != row["family"]]
        prefix = tokens(tokenizer, evaluation.messages(row["input"], pool))
        target = tokenizer.encode(packed(row["answer"]).decode(), add_special_tokens=False) + [
            tokenizer.eos_token_id
        ]
        require(len(prefix) + len(target) <= PARAMS["max_tokens"], "Training example exceeds context budget")
        samples.append((prefix, target))
    losses = []
    for _ in range(PARAMS["epochs"]):
        rng.shuffle(samples)
        for prefix, target in samples:
            ids = torch.tensor([prefix + target], device=model.device)
            labels = torch.tensor([[-100] * len(prefix) + target], device=model.device)
            optim.zero_grad(set_to_none=True)
            loss = adapter(input_ids=ids, labels=labels, use_cache=False).loss
            require(torch.isfinite(loss).item(), "Non-finite training loss")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(trainable, 1.0, error_if_nonfinite=True)
            optim.step()
            losses.append(loss.item())
    adapter.eval().save_pretrained(output, safe_serialization=True)
    return adapter, dict(
        steps=len(losses),
        mean_loss=sum(losses) / len(losses),
        trainable_parameters=sum(p.numel() for p in trainable),
    )


def predict(model, tokenizer, x, training, assisted=True):
    import torch

    prefix = tokens(tokenizer, evaluation.messages(x, training, assisted))
    require(
        len(prefix) + PARAMS["max_new_tokens"] <= PARAMS["max_tokens"],
        "Inference example exceeds context budget",
    )
    inputs = torch.tensor([prefix], device=model.device)
    with torch.inference_mode():
        output = model.generate(
            inputs,
            attention_mask=torch.ones_like(inputs),
            do_sample=False,
            num_beams=1,
            max_new_tokens=PARAMS["max_new_tokens"],
            pad_token_id=tokenizer.eos_token_id,
        )
    text = tokenizer.decode(output[0, len(prefix) :], skip_special_tokens=True)
    try:
        result = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return (
        result if type(result) is list and 1 <= len(result) <= 8 and all(t in TOOLS for t in result) else None
    )


def load_adapter(model, folder):
    from peft import PeftModel

    return PeftModel.from_pretrained(model, Path(folder), is_trainable=False, local_files_only=True).eval()
