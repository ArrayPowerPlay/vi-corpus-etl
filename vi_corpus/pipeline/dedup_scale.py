"""
Dedup vòng 2 cho kho dấu vân tay LỚN (hàng trăm triệu văn bản, SEA): cùng luật với vi_corpus.pipeline.dedup_global nhưng toàn bộ bằng mảng numpy / Arrow, không dựng
dict Python cho từng văn bản (bản cũ cần hàng TB RAM ở cỡ SEA).

Giữ nguyên ngữ nghĩa (kiểm bằng tests/test_dedup_scale.py và so với bản cũ trên kho thật):
- mỗi (nhóm, doc_id) lấy dòng written_at mới nhất (bằng nhau thì file đọc sau theo tên); dòng mới nhất là bia mộ -> "dropped";
- thứ tự ưu tiên giữ: (ưu tiên nguồn, -điểm, doc_id); đại diện họ = văn bản đứng đầu theo thứ tự này;
- gộp chính xác theo sha256, gộp mờ theo MinHash + LSH (cùng hàm băm băng, cùng luật bucket lớn), ngưỡng theo định danh cho văn bản luật.
Khác biệt duy nhất: verdict ghi THEO TỪNG LẦN CHẠY (<out>/<run>.parquet, các dòng của mọi văn bản có trong kho của lần chạy đó) để finalize mỗi phần chỉ đọc
phần của mình. Không hỗ trợ rights_gate="enforce".
"""

import hashlib
import logging
import multiprocessing as mp
import re
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from vi_corpus.pipeline.dedup import BANDS, IDENT_GROUP_MAX, MAX_BUCKET_PAIRS, NUM_PERM, ROWS, family_id, ident_threshold
from vi_corpus.pipeline.dedup_global import VERDICT_SCHEMA

logger = logging.getLogger("vi_corpus")

VERIFY_BLOCK = 2_000_000  # số cặp mỗi khối khi xác nhận Jaccard (2 triệu x 128 x 2 x 4 byte ~ 2 GB tạm)
_G: dict = {}  # mảng toàn cục chia sẻ cho tiến trình con (fork)


def _hash128(values: list[str]) -> np.ndarray:
    """Băm blake2b 16 byte của từng chuỗi -> mảng (n, 2) uint64."""
    raw = b"".join(hashlib.blake2b(v.encode("utf-8"), digest_size=16).digest() for v in values)
    return np.frombuffer(raw, dtype=np.uint64).reshape(len(values), 2)


def read_file(path: Path) -> dict:
    """Đọc một file kho thành các mảng gọn (chạy trong tiến trình con)."""
    t = pq.read_table(path)
    n = t.num_rows
    group = t.column("dedup_group").to_pylist()
    doc = t.column("doc_id").to_pylist()
    key = _hash128([f"{g}\x00{d}" for g, d in zip(group, doc)])
    sha = _hash128([s or "" for s in t.column("doc_sha256").to_pylist()])
    blobs = t.column("minhash").to_pylist()
    has_sig = np.fromiter((b is not None for b in blobs), dtype=bool, count=n)
    sig = np.frombuffer(b"".join(b for b in blobs if b is not None), dtype=np.uint32).reshape(int(has_sig.sum()), NUM_PERM)
    alive = np.fromiter((a is not False for a in t.column("alive").to_pylist()), dtype=bool, count=n)
    written = t.column("written_at").to_pylist()
    stamps = sorted({w or "" for w in written})
    idents = t.column("ident").to_pylist() if "ident" in t.column_names else [None] * n
    return {"n": n, "key": key, "sha": sha, "sig": sig, "has_sig": has_sig, "alive": alive,
            "stamps": stamps, "stamp_code": np.fromiter((stamps.index(w or "") for w in written), dtype=np.int32, count=n) if len(stamps) < 50
            else np.searchsorted(np.array(stamps), np.array([w or "" for w in written])).astype(np.int32),
            "doc_id": pa.array(doc, type=pa.large_string()), "source": t.column("source_key").combine_chunks().dictionary_encode(),
            "group": t.column("dedup_group").combine_chunks().dictionary_encode(),
            "score": np.nan_to_num(t.column("quality_score").to_numpy(zero_copy_only=False).astype(np.float64)),
            "priority": np.nan_to_num(t.column("priority").to_numpy(zero_copy_only=False).astype(np.float64)).astype(np.int64),
            "ident": [(i, v) for i, v in enumerate(idents) if v is not None]}


def _codes(arr: pa.DictionaryArray, vocab: list[str]) -> np.ndarray:
    """Đổi mảng từ điển của một file sang mã theo bảng chung `vocab` (thêm giá trị mới)."""
    local = arr.dictionary.to_pylist()
    for v in local:
        if v not in vocab:
            vocab.append(v)
    table = np.array([vocab.index(v) for v in local], dtype=np.int16)
    return table[arr.indices.to_numpy(zero_copy_only=False)] if len(local) else np.zeros(0, dtype=np.int16)


def load_index(files: list[Path], workers: int) -> dict:
    """Đọc song song mọi file kho và nối thành mảng toàn cục; `file_end` = vị trí cuối (không gồm) của từng file."""
    sources: list[str] = []
    groups: list[str] = []
    parts: dict[str, list] = {k: [] for k in ("key", "sha", "alive", "doc_id", "source", "group", "score", "priority", "stamp", "has_sig")}
    sig_parts: list[np.ndarray] = []
    stamps: list[tuple[list[str], np.ndarray]] = []
    ident: dict[int, str] = {}
    ends, offset = [], 0
    with ProcessPoolExecutor(workers) as pool:
        for k, r in enumerate(pool.map(read_file, files)):
            for name in ("key", "sha", "alive", "doc_id", "score", "priority", "has_sig"):
                parts[name].append(r[name])
            parts["source"].append(_codes(r["source"], sources))
            parts["group"].append(_codes(r["group"], groups))
            sig_parts.append(r["sig"])
            stamps.append((r["stamps"], r["stamp_code"]))
            ident.update((offset + i, v) for i, v in r["ident"])
            offset += r["n"]
            ends.append(offset)
            if (k + 1) % 50 == 0:
                logger.info("đọc kho: %d/%d file, %d dòng", k + 1, len(files), offset)
    all_stamps = sorted({s for st, _ in stamps for s in st})
    rank = {s: i for i, s in enumerate(all_stamps)}
    stamp = np.concatenate([np.array([rank[s] for s in st], dtype=np.int32)[code] for st, code in stamps])
    out = {k: np.concatenate(parts[k]) for k in ("key", "sha", "alive", "source", "group", "score", "priority", "has_sig")}
    out["doc_id"] = pa.chunked_array(parts["doc_id"], type=pa.large_string())
    sig = np.empty((sum(len(s) for s in sig_parts), NUM_PERM), dtype=np.uint32)
    pos = 0
    for i, s in enumerate(sig_parts):
        sig[pos:pos + len(s)] = s
        pos += len(s)
        sig_parts[i] = None
    out.update(sig=sig, stamp=stamp, ident=ident, sources=sources, groups=groups, file_end=np.array(ends))
    return out


def latest_rows(key: np.ndarray, stamp: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    Với mỗi khoá (nhóm, doc_id): dòng mới nhất (stamp lớn nhất, bằng nhau thì dòng đọc sau).

    Returns:
        (chỉ số dòng được chọn của từng khoá, với mỗi dòng: số thứ tự khoá của nó).
    """
    order = np.lexsort((stamp, key[:, 1], key[:, 0]))  # lexsort ổn định: bằng stamp thì giữ thứ tự đọc
    k = key[order]
    new = np.ones(len(order), dtype=bool)
    new[1:] = (k[1:] != k[:-1]).any(axis=1)
    uid_sorted = np.cumsum(new) - 1
    last = np.append(np.flatnonzero(new)[1:] - 1, len(order) - 1) if len(order) else np.zeros(0, dtype=np.int64)
    uid = np.empty(len(order), dtype=np.int64)
    uid[order] = uid_sorted
    return order[last], uid


def band_pairs(band: int, sigs: np.ndarray, threshold: float) -> np.ndarray:
    """Cặp (i < j) cùng băng LSH `band` và Jaccard ước lượng >= threshold, mã hoá thành i * n + j."""
    n = len(sigs)
    key = np.zeros(n, dtype=np.uint64)
    for c in range(ROWS):
        key = key * np.uint64(1_000_003) ^ sigs[:, band * ROWS + c].astype(np.uint64)
    order = np.argsort(key, kind="stable")
    sk = key[order]
    del key
    starts = np.concatenate(([0], np.flatnonzero(sk[1:] != sk[:-1]) + 1))
    del sk
    sizes = np.diff(np.append(starts, n))
    found: list[np.ndarray] = []

    def verify(a: np.ndarray, b: np.ndarray) -> None:
        """Xác nhận Jaccard theo khối và giữ cặp đạt ngưỡng."""
        for s in range(0, len(a), VERIFY_BLOCK):
            x, y = a[s:s + VERIFY_BLOCK], b[s:s + VERIFY_BLOCK]
            ok = (sigs[x] == sigs[y]).sum(axis=1) >= threshold * NUM_PERM - 1e-9
            found.append(x[ok] * n + y[ok])

    for size in range(2, MAX_BUCKET_PAIRS + 1):
        at = starts[sizes == size]
        if not len(at):
            continue
        ii, jj = np.triu_indices(size, k=1)
        step = max(1, VERIFY_BLOCK // len(ii))
        for s in range(0, len(at), step):
            m = order[at[s:s + step][:, None] + np.arange(size)[None, :]]  # argsort ổn định: chỉ số trong nhóm đã tăng dần
            verify(m[:, ii].ravel(), m[:, jj].ravel())
    for at, size in zip(starts[sizes > MAX_BUCKET_PAIRS], sizes[sizes > MAX_BUCKET_PAIRS]):
        grp = order[at:at + size]
        verify(np.full(size - 1, grp[0]), grp[1:])
    return np.concatenate(found) if found else np.zeros(0, dtype=np.int64)


def _rss_gb() -> float:
    """Bộ nhớ thường trú (RSS) của tiến trình hiện tại, đơn vị GB (đọc /proc/self/status)."""
    for line in open("/proc/self/status"):
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024 / 1024
    return 0.0


def _band_worker(band: int) -> np.ndarray:
    """band_pairs trên mảng chữ ký chia sẻ (tiến trình con fork)."""
    return band_pairs(band, _G["sigs"], _G["threshold"])


def fuzzy_pairs(sigs: np.ndarray, idents: dict[int, str], base: float, ident_thresholds: tuple[float, float, float] | None,
                workers: int) -> np.ndarray:
    """
    Cặp gần trùng (k, 2) trên ma trận chữ ký (hàng đã theo thứ tự ưu tiên), như dedup.lsh_pairs / dedup.ident_pairs.

    `idents`: {hàng: ident} của các văn bản dedup theo định danh.
    """
    n = len(sigs)
    if n < 2:
        return np.zeros((0, 2), dtype=np.int64)
    use_ident = ident_thresholds is not None and bool(idents)
    low = min(base, *ident_thresholds) if use_ident else base
    _G.update(sigs=sigs, threshold=low)
    acc = np.zeros(0, dtype=np.int64)
    t0 = time.time()
    if workers > 1:
        with mp.get_context("fork").Pool(min(workers, BANDS)) as pool:
            for k, codes in enumerate(pool.imap_unordered(_band_worker, range(BANDS))):
                acc = np.union1d(acc, codes)
                logger.info("LSH %d/%d băng, %d cặp (%.0fs)", k + 1, BANDS, len(acc), time.time() - t0)
    else:
        for b in range(BANDS):
            acc = np.union1d(acc, _band_worker(b))
    pairs = np.stack([acc // n, acc % n], axis=1)
    if not use_ident:
        return pairs
    groups: dict[str, list[int]] = {}
    for i in sorted(idents):
        if idents[i]:
            groups.setdefault("|".join(idents[i].split("|")[:2]), []).append(i)
    extra = [acc]
    for members in groups.values():
        if 2 <= len(members) <= IDENT_GROUP_MAX:
            ii, jj = np.triu_indices(len(members), k=1)
            arr = np.array(members, dtype=np.int64)
            a, b = arr[ii], arr[jj]
            ok = (sigs[a] == sigs[b]).sum(axis=1) >= low * NUM_PERM - 1e-9
            extra.append(a[ok] * n + b[ok])
    acc = np.unique(np.concatenate(extra))
    pairs = np.stack([acc // n, acc % n], axis=1)
    if not len(pairs):
        return pairs
    logger.info("LSH xong: %d cặp ứng viên, tính độ giống theo khối (RSS %.0f GB)", len(pairs), _rss_gb())
    sim = np.empty(len(pairs), dtype=np.float64)
    for s in range(0, len(pairs), VERIFY_BLOCK):  # theo khối: gather một lần cả trăm triệu cặp x 128 x 4 byte tốn hàng trăm GB RAM (nghi nguyên nhân chết 2026-12-18)
        x, y = pairs[s:s + VERIFY_BLOCK, 0], pairs[s:s + VERIFY_BLOCK, 1]
        sim[s:s + len(x)] = (sigs[x] == sigs[y]).sum(axis=1) / NUM_PERM
    flag = np.zeros(n, dtype=bool)
    flag[list(idents)] = True
    keep = sim >= base
    for k in np.flatnonzero(flag[pairs[:, 0]] & flag[pairs[:, 1]]):  # chỉ cặp cả hai có ident mới dùng ngưỡng riêng
        keep[k] = sim[k] >= ident_threshold(idents[int(pairs[k, 0])], idents[int(pairs[k, 1])], base, ident_thresholds)
    return pairs[keep]


def dedup_group_arrays(sha: np.ndarray, sig: np.ndarray, sig_row: np.ndarray, idents: dict[int, str], threshold: float,
                       ident_thresholds: tuple[float, float, float] | None, workers: int) -> tuple[np.ndarray, np.ndarray]:
    """
    Gộp họ trùng của một nhóm; các văn bản ĐÃ xếp theo thứ tự ưu tiên.

    Args:
        sha:     (n, 2) băm sha256 văn bản.
        sig:     Ma trận chữ ký của các văn bản có chữ ký, theo đúng thứ tự ưu tiên.
        sig_row: Với mỗi hàng của `sig`: chỉ số văn bản.
        idents:  {chỉ số văn bản: ident}.

    Returns:
        (rep: chỉ số văn bản đại diện của từng văn bản, exact: True nếu sha đã xuất hiện ở văn bản đứng trước).
    """
    n = len(sha)
    if not n:
        return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=bool)
    order = np.lexsort((sha[:, 1], sha[:, 0]))
    s = sha[order]
    new = np.ones(n, dtype=bool)
    new[1:] = (s[1:] != s[:-1]).any(axis=1)
    first = order[np.flatnonzero(new)][np.cumsum(new) - 1]  # lexsort ổn định: phần tử đầu mỗi nhóm có chỉ số nhỏ nhất
    exact = np.zeros(n, dtype=bool)
    exact[order[~new]] = True
    a, b = first[~new], order[~new]
    where = {int(d): r for r, d in enumerate(sig_row)} if idents else {}
    pairs = fuzzy_pairs(sig, {where[d]: v for d, v in idents.items() if d in where}, threshold, ident_thresholds, workers)
    a = np.concatenate([a, sig_row[pairs[:, 0]]])
    b = np.concatenate([b, sig_row[pairs[:, 1]]])
    graph = coo_matrix((np.ones(len(a), dtype=np.int8), (a, b)), shape=(n, n))
    ncomp, label = connected_components(graph, directed=False)
    root = np.empty(ncomp, dtype=np.int64)
    root[label[::-1]] = np.arange(n - 1, -1, -1)  # gán ngược: giá trị cuối cùng còn lại là chỉ số nhỏ nhất của thành phần
    rep = root[label]
    # văn bản không chữ ký (miễn dedup mờ, NS-80) chỉ được là bản trùng y hệt: cùng luật với dedup.unchain_sigless
    first_of = np.empty(n, dtype=np.int64)
    first_of[order] = first
    has_sig = np.zeros(n, dtype=bool)
    has_sig[sig_row] = True
    idx = np.arange(n)
    freed = ~has_sig & (first_of == idx) & (rep != idx)
    if freed.any():
        rep[freed] = idx[freed]
        follow = freed[first_of] & (first_of != idx)
        rep[follow] = first_of[follow]
    return rep, exact


def _write_run(task: tuple[str, list[tuple[int, int]]]) -> int:
    """Ghi verdict của một lần chạy (mọi dòng trong các file kho của nó), chạy trong tiến trình con fork."""
    run, spans = task
    g = _G
    rows = np.concatenate([np.zeros(0, dtype=np.int64), *(np.arange(a, b) for a, b in spans)])
    uid = g["uid"][rows]
    uid, firsts = np.unique(uid, return_index=True)
    rows = rows[firsts]
    best = g["best"][uid]
    dup, rep_row, size, status = g["dup"][uid], g["rep_row"][uid], g["size"][uid], g["status"][uid]
    doc = g["doc_id"].take(pa.array(rows)).to_pylist()
    rep_doc = g["doc_id"].take(pa.array(rep_row)).to_pylist()
    names = ("kept", "duplicate", "dropped")
    table = pa.table({
        "doc_id": doc,
        "source_key": [g["sources"][c] for c in g["source"][best]],
        "dedup_group": [g["groups"][c] for c in g["group"][best]],
        "status": [names[s] for s in status],
        "dup_kind": [("exact" if e else "fuzzy") if d else None for d, e in zip(dup, g["exact"][uid])],
        "dup_of": [r if d else None for r, d in zip(rep_doc, dup)],
        "dedup_family_id": [family_id(r) for r in rep_doc],
        "family_size": size,
    }, schema=VERDICT_SCHEMA)
    out = Path(g["out"]) / f"{run}.parquet"
    tmp = out.with_name(out.name + ".tmp")
    pq.write_table(table, tmp, compression="zstd")
    tmp.replace(out)
    return table.num_rows


def run_scale(files: list[Path], out: Path, threshold: float, priority_of: Callable[[str], int],
              ident_thresholds: tuple[float, float, float] | None, workers: int = 16) -> dict:
    """
    Dedup vòng 2 trên các file kho `files`, ghi <out>/<run>.parquet cho từng lần chạy (tên file kho). Trả về thống kê theo nhóm.
    """
    files = sorted(files, key=lambda p: (str(p.parent), p.name))  # cùng thứ tự đọc với dedup_global.read_index
    idx = load_index(files, workers)
    logger.info("đã đọc %d dòng kho, %d chữ ký", len(idx["stamp"]), len(idx["sig"]))
    best, uid = latest_rows(idx.pop("key"), idx.pop("stamp"))
    nu = len(best)
    alive = idx["alive"][best]
    sig_pos = np.cumsum(idx["has_sig"]) - 1  # dòng kho -> hàng trong ma trận chữ ký
    prio = np.array([priority_of(s) for s in idx["sources"]], dtype=np.int64)[idx["source"][best]]
    status = np.where(alive, 0, 2).astype(np.int8)
    dup = np.zeros(nu, dtype=bool)
    exact_flag = np.zeros(nu, dtype=bool)
    rep_row = best.copy()
    size = np.ones(nu, dtype=np.int64)
    stats: dict = {}
    for code, group in enumerate(idx["groups"]):
        in_group = idx["group"][best] == code
        members = np.flatnonzero(in_group & alive)
        t0 = time.time()
        rows = best[members]
        table = pa.table({"p": prio[members], "s": -idx["score"][rows], "d": idx["doc_id"].take(pa.array(rows))})
        members = members[pc.sort_indices(table, sort_keys=[("p", "ascending"), ("s", "ascending"), ("d", "ascending")]).to_numpy()]
        del table
        rows = best[members]
        logger.info("[%s] %d văn bản sống, đã xếp ưu tiên (%.0fs)", group, len(members), time.time() - t0)
        with_sig = np.flatnonzero(idx["has_sig"][rows])
        sig = idx["sig"][sig_pos[rows[with_sig]]]
        ident = idx["ident"]
        idents = {i: ident[int(r)] for i, r in enumerate(rows) if int(r) in ident} if ident else {}
        rep, exact = dedup_group_arrays(idx["sha"][rows], sig, with_sig, idents, threshold, ident_thresholds, workers)
        del sig
        is_dup = rep != np.arange(len(members))
        sizes = np.bincount(rep, minlength=len(members)) if len(members) else np.zeros(0, dtype=np.int64)
        dup[members] = is_dup
        exact_flag[members] = exact
        status[members[is_dup]] = 1
        rep_row[members] = rows[rep]
        size[members] = sizes[rep]
        src = idx["source"][rows[is_dup]]
        stats[group] = {"docs": int(in_group.sum()), "exact": int((is_dup & exact).sum()), "fuzzy": int((is_dup & ~exact).sum()),
                        "rights_blocked": 0, "dropped": int((in_group & ~alive).sum()),
                        "duplicates_by_source": {idx["sources"][c]: int(k) for c, k in enumerate(np.bincount(src, minlength=len(idx["sources"]))) if k},
                        "largest_family": int(sizes.max()) if len(sizes) else 0}
        logger.info("[%s] %s (%.0fs)", group, stats[group], time.time() - t0)
    del idx["sig"], idx["sha"]
    out.mkdir(parents=True, exist_ok=True)
    spans: dict[str, list[tuple[int, int]]] = {}
    start = 0
    for path, end in zip(files, idx["file_end"]):
        spans.setdefault(path.stem, [])  # lần chạy không có văn bản nào vẫn có file verdict (rỗng) để finalize đọc
        if end > start:
            spans[path.stem].append((start, int(end)))
        start = int(end)
    _G.clear()
    _G.update(uid=uid, best=best, dup=dup, exact=exact_flag, rep_row=rep_row, size=size, status=status, out=str(out),
              doc_id=idx["doc_id"].combine_chunks(), sources=idx["sources"], groups=idx["groups"], source=idx["source"], group=idx["group"])
    t0 = time.time()
    with mp.get_context("fork").Pool(workers) as pool:
        total = 0
        for k, n in enumerate(pool.imap_unordered(_write_run, spans.items())):
            total += n
            if (k + 1) % 50 == 0 or k + 1 == len(spans):
                logger.info("ghi verdict: %d/%d lần chạy, %d dòng (%.0fs)", k + 1, len(spans), total, time.time() - t0)
    _G.clear()
    return stats


def official_files(index_dir: Path, pattern: str) -> list[Path]:
    """Các file kho <index_dir>/<nguồn>/<run>.parquet có tên lần chạy khớp `pattern` (bỏ kho của các lần chạy thử)."""
    rx = re.compile(pattern)
    return [p for p in index_dir.glob("*/*.parquet") if rx.search(p.stem)]
