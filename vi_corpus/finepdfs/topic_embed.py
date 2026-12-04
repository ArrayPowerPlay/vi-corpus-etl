"""
Embedding ~512 token đầu của mọi văn bản bằng `Qwen/Qwen3-Embedding-0.6B` trên nhiều GPU (F2 bước 5-6, docs/design/FinePDFs.md mục 5.4).

Đơn vị việc = một file catalog (một row group, ~1.000 văn bản) -> một file embedding cùng tên, cùng thứ tự dòng (nên ghép với catalog theo vị trí).
`vi_corpus.finepdfs.gpu_pool.run_on_gpus` chia các đơn vị cho 4 GPU qua hàng đợi chung. Mô hình này dùng gộp token ở TOKEN CUỐI (không phải trung bình như
`vi_corpus.pipeline.embed.HfEmbedder`): padding trái, thêm token kết thúc, lấy trạng thái ẩn cuối, chuẩn hoá L2. Lưu float16 (1.024 chiều ~ 2 KB / văn bản).
"""

import logging
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

logger = logging.getLogger("vi_corpus")

DEFAULT_MODEL = "Qwen/Qwen3-Embedding-0.6B"
EMBED_VERSION = "1"
MAX_TOKENS = 512
INPUT_CHARS = 3000  # cắt văn bản trước khi token hoá (đủ cho 512 token)
BATCH_TOKENS = 32_768  # ngân sách token mỗi lô (batch x độ dài đã đệm)


def embeddings_dir(data_root: Path) -> Path:
    """Thư mục file embedding (cùng tên với file catalog tương ứng)."""
    from vi_corpus.finepdfs.layout import FILTER_DIR

    return data_root / FILTER_DIR / "embeddings"


def read_embeddings(path: Path) -> tuple[list[str], np.ndarray]:
    """Đọc một file embedding thành (danh sách id, ma trận (n, dim) float16)."""
    t = pq.read_table(path)
    arr = t.column("emb").combine_chunks()
    dim = arr.type.list_size
    return t.column("id").to_pylist(), arr.values.to_numpy(zero_copy_only=False).reshape(len(arr), dim)


class EmbedWorker:
    """Worker của gpu_pool: nạp mô hình một lần lên GPU được cấp (CUDA_VISIBLE_DEVICES đã đặt), nhúng từng file catalog."""

    def __init__(self, model_id: str = DEFAULT_MODEL, max_tokens: int = MAX_TOKENS, batch_tokens: int = BATCH_TOKENS) -> None:
        """Nạp tokenizer (padding trái) và mô hình (bf16) lên GPU; không có GPU thì báo lỗi, không rơi xuống CPU."""
        import torch
        from transformers import AutoModel, AutoTokenizer

        if not torch.cuda.is_available():
            raise RuntimeError("EmbedWorker cần GPU nhưng torch không thấy CUDA (dừng thay vì chạy CPU rất chậm)")
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(model_id, padding_side="left")
        self.model = AutoModel.from_pretrained(model_id, torch_dtype=torch.bfloat16).to("cuda").eval()
        self.max_tokens, self.batch_tokens = max_tokens, batch_tokens
        self.eos = self.tok.pad_token_id if self.tok.pad_token_id is not None else self.tok.eos_token_id
        logger.info("[embed] %s trên %s, max_tokens=%d", model_id, torch.cuda.get_device_name(0), max_tokens)

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        """Nhúng danh sách văn bản thành ma trận (n, dim) float16 đã chuẩn hoá L2, đúng thứ tự đầu vào (nội bộ sắp theo độ dài để đệm ít)."""
        torch = self.torch
        ids = self.tok([t[:INPUT_CHARS] for t in texts], add_special_tokens=False, truncation=True, max_length=self.max_tokens - 1)["input_ids"]
        ids = [x + [self.eos] for x in ids]
        order = sorted(range(len(ids)), key=lambda i: len(ids[i]))
        out = np.zeros((len(ids), self.model.config.hidden_size), dtype=np.float16)
        i = 0
        while i < len(order):
            j = i + 1
            while j < len(order) and (j - i + 1) * len(ids[order[j]]) <= self.batch_tokens:
                j += 1
            batch = [ids[k] for k in order[i:j]]
            width = max(len(b) for b in batch)
            inp = torch.full((len(batch), width), self.eos, dtype=torch.long)
            mask = torch.zeros((len(batch), width), dtype=torch.long)
            for r, b in enumerate(batch):
                inp[r, width - len(b):] = torch.tensor(b)
                mask[r, width - len(b):] = 1
            with torch.no_grad():
                hid = self.model(input_ids=inp.cuda(), attention_mask=mask.cuda()).last_hidden_state[:, -1]
                vec = torch.nn.functional.normalize(hid.float(), dim=-1).half().cpu().numpy()
            out[order[i:j]] = vec
            i = j
        return out

    def __call__(self, task: dict) -> dict:
        """
        Nhúng một file catalog.

        Args:
            task: {"name", "src": file catalog, "out": file embedding}; có sẵn `out` thì bỏ qua.
        """
        out = Path(task["out"])
        if out.is_file():
            return {"name": task["name"], "rows": pq.ParquetFile(out).metadata.num_rows, "skipped": True}
        t = pq.read_table(task["src"], columns=["id", "head"])
        emb = self.embed_texts([h or "" for h in t.column("head").to_pylist()])
        dim = emb.shape[1]
        col = pa.FixedSizeListArray.from_arrays(pa.array(emb.reshape(-1), type=pa.float16()), dim)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.name + ".tmp")
        pq.write_table(pa.table({"id": t.column("id"), "emb": col}), tmp, compression="zstd")
        tmp.replace(out)
        return {"name": task["name"], "rows": len(emb), "skipped": False}
