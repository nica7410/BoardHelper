"""게시글과 댓글의 변경을 감지하고 로컬 E5 벡터를 SQLite에 저장한다."""
import hashlib
from contextlib import closing
from functools import lru_cache
from threading import Lock

import numpy as np

from db import get_connection
from download_model import MODEL_DIR, REVISION
from services.posts import _get_post

SIZE, OVERLAP = 360, 65
_index_lock = Lock()


@lru_cache(maxsize=1)
def _encoder():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    if not (MODEL_DIR / "model_quantized.onnx").exists():
        raise RuntimeError("python download_model.py를 먼저 실행하세요.")
    tokenizer = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    session = ort.InferenceSession(str(MODEL_DIR / "model_quantized.onnx"),
                                   options, providers=["CPUExecutionProvider"])
    return tokenizer, session


def embed(texts, *, query=False):
    """E5의 query/passage 접두어를 적용하고 패딩을 제외한 평균을 정규화한다."""
    tokenizer, session = _encoder()
    prefix = "query: " if query else "passage: "
    result = []
    for start in range(0, len(texts), 8):
        batch = tokenizer.encode_batch([prefix + x for x in texts[start:start + 8]])
        inputs = {
            key: np.asarray([getattr(item, attr) for item in batch], dtype=np.int64)
            for key, attr in [("input_ids", "ids"), ("attention_mask", "attention_mask"),
                              ("token_type_ids", "type_ids")]
        }
        hidden = session.run(None, inputs)[0]
        mask = inputs["attention_mask"][:, :, None].astype(np.float32)
        vectors = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
        vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)
        result.extend(vectors)
    return result


def documents(post):
    header = f"{post['title'][:120]}\n{' '.join(post['tags'])[:100]}\n"
    body = post["body"] + "".join(f"\n댓글 · {c['body']}" for c in post["comments"])
    parts = []
    for i in range(0, len(body), SIZE - OVERLAP):
        parts.append(header + body[i:i + SIZE])
        if i + SIZE >= len(body):
            break
    return parts


def sync_index(post_id=None):
    """소규모 게시판에서 원문 해시가 달라진 글만 다시 계산한다."""
    with _index_lock, closing(get_connection()) as conn, conn:
        ids = [post_id] if post_id else [r[0] for r in conn.execute("SELECT id FROM posts")]
        pending = []
        for key in ids:
            post = _get_post(conn, key)
            if not post:
                continue
            parts = documents(post)
            signature = hashlib.sha256((REVISION + "\0".join(parts)).encode()).hexdigest()
            existing = conn.execute(
                "SELECT fingerprint FROM chunks WHERE post_id=? AND position=0", (key,)
            ).fetchone()
            if not existing or existing[0] != signature:
                pending.append((key, signature, parts))
        vectors = iter(embed([s for _, _, parts in pending for s in parts])) if pending else iter(())
        for key, signature, parts in pending:
            conn.execute("DELETE FROM chunks WHERE post_id=?", (key,))
            conn.executemany(
                "INSERT INTO chunks(post_id, position, content, vector, fingerprint) VALUES (?,?,?,?,?)",
                [(key, i, part, next(vectors).tobytes(), signature) for i, part in enumerate(parts)],
            )
        return len(pending)


def retrieve(question, k=3, threshold=0.86):
    sync_index()
    with closing(get_connection()) as conn:
        rows = conn.execute("""
            SELECT p.id, p.title, c.content, c.vector
            FROM chunks c JOIN posts p ON p.id=c.post_id
            ORDER BY p.id, c.position
        """).fetchall()
    if not rows:
        return []
    matrix = np.stack([np.frombuffer(row["vector"], dtype=np.float32) for row in rows])
    scores = matrix @ embed([question], query=True)[0]
    results = {}
    for idx in np.argsort(-scores):
        row = rows[idx]
        if scores[idx] < threshold or len(results) == k:
            break
        results.setdefault(row["id"], dict(id=row["id"], title=row["title"],
                                           score=round(float(scores[idx]), 4), context=row["content"]))
    return list(results.values())
