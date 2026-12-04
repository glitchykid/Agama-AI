"""Local CPU plumbing check with a random tiny network. Produces no deployable artifact."""

from pathlib import Path
import tempfile

from . import dataset as ds, model as ml
from .evaluation import messages


def main():
    import torch
    from tokenizers import Tokenizer, models, pre_tokenizers, trainers
    from transformers import PreTrainedTokenizerFast, Qwen2Config, Qwen2ForCausalLM

    ml.seed()
    x = ds.features("display", {"fixture/loose_vertices": 1}, [])
    rows = [{"id": "smoke", "input": x, "family": "fixture", "answer": ["mesh.clean"]}]
    with tempfile.TemporaryDirectory() as tmp:
        base, adapter = Path(tmp) / "base", Path(tmp) / "adapter"
        vocab = Tokenizer(models.WordLevel(unk_token="<unk>"))
        vocab.pre_tokenizer = pre_tokenizers.Whitespace()
        vocab.train_from_iterator(
            [m["content"] for m in messages(x, [])] + ['["mesh.clean"]'],
            trainers.WordLevelTrainer(special_tokens=["<unk>", "<eos>"]),
        )
        tok = PreTrainedTokenizerFast(tokenizer_object=vocab, unk_token="<unk>", eos_token="<eos>")
        tok.chat_template = "{% for m in messages %}{{ m['content'] }} {{ eos_token }} {% endfor %}"
        tok.save_pretrained(base)
        net = Qwen2ForCausalLM(
            Qwen2Config(
                vocab_size=len(tok),
                hidden_size=32,
                intermediate_size=64,
                num_hidden_layers=1,
                num_attention_heads=4,
                num_key_value_heads=2,
                max_position_embeddings=1024,
                bos_token_id=1,
                eos_token_id=1,
            )
        )
        net.save_pretrained(base, safe_serialization=True)
        net, tok = ml.load_base(base, "cpu")
        inp = torch.tensor([ml.tokens(tok, messages(x, []))])
        with torch.inference_mode():
            before = net(inp).logits.clone()
        tuned, stats = ml.fit(net, tok, rows, adapter)
        with torch.inference_mode(), tuned.disable_adapter():
            assert torch.equal(before, tuned(inp).logits)
        fresh, tok = ml.load_base(base, "cpu")
        restored = ml.load_adapter(fresh, adapter)
        with torch.inference_mode():
            actual = restored(inp).logits
            assert (before - actual).abs().max().item() > 0
            torch.testing.assert_close(tuned(inp).logits, actual, rtol=0, atol=0)
        repeat, _ = ml.load_base(base, "cpu")
        repeated, _ = ml.fit(repeat, tok, rows, Path(tmp) / "repeat")
        with torch.inference_mode():
            torch.testing.assert_close(repeated(inp).logits, actual, rtol=0, atol=0)
        assert ml.predict(tuned, tok, x, []) == ml.predict(restored, tok, x, [])
        assert ml.fingerprint(adapter, True) and stats["steps"] == 2
        print("CPU smoke passed: two LoRA updates, frozen base, identical reloaded logits. No quality score.")


if __name__ == "__main__":
    main()
