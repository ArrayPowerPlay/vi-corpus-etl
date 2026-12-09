"""Di chuyển một prefix trên MinIO (bucket `datacrawl`) khi rclone server-side copy không dùng được (403 HeadObject, 504 khi liệt kê).

Cuốn chiếu: liệt kê trang nhỏ (<= 200 key) -> CopyObject (không HEAD) -> xoá theo lô đúng những file server xác nhận đã copy
-> trang kế. Chạy lại được (nguồn còn gì thì chuyển nốt). XOÁ nguồn: liệt kê đích và nguồn trước khi chạy.

    source /home/jovyan/dinh/minio.env
    uv run --no-project --with boto3 python scripts/minio/move_prefix.py <nguồn>=<đích> [...] [--workers 8]
"""
import argparse, base64, collections, hashlib, os, time
from concurrent.futures import ThreadPoolExecutor

import boto3
from botocore.config import Config

BUCKET = "datacrawl"
E = os.environ
s3 = boto3.client("s3", endpoint_url=E["RCLONE_CONFIG_MINIO_ENDPOINT"], region_name="us-east-1",
                  aws_access_key_id=E["RCLONE_CONFIG_MINIO_ACCESS_KEY_ID"],
                  aws_secret_access_key=E["RCLONE_CONFIG_MINIO_SECRET_ACCESS_KEY"],
                  config=Config(max_pool_connections=64, read_timeout=300, connect_timeout=20,
                                retries={"max_attempts": 4, "mode": "adaptive"},
                                s3={"addressing_style": "path"}))


def add_md5(params, **kw):
    """MinIO đòi Content-MD5 cho DeleteObjects."""
    params["headers"]["Content-MD5"] = base64.b64encode(hashlib.md5(params["body"]).digest()).decode()


s3.meta.events.register("before-call.s3.DeleteObjects", add_md5)


def log(*a):
    """In một dòng log kèm giờ."""
    print(time.strftime("%T"), *a, flush=True)


def multipart_copy(source, key, size, part=128 * 2**20):
    """Copy file lớn theo từng đoạn (UploadPartCopy), không cần HeadObject; tránh 504 của gateway."""
    up = s3.create_multipart_upload(Bucket=BUCKET, Key=key)["UploadId"]
    try:
        def one(i):
            """Copy một đoạn."""
            lo = i * part
            r = s3.upload_part_copy(Bucket=BUCKET, Key=key, UploadId=up, PartNumber=i + 1, CopySource=source,
                                    CopySourceRange=f"bytes={lo}-{min(lo + part, size) - 1}")
            return {"PartNumber": i + 1, "ETag": r["CopyPartResult"]["ETag"]}
        with ThreadPoolExecutor(2) as pool:
            parts = list(pool.map(one, range((size + part - 1) // part)))
        s3.complete_multipart_upload(Bucket=BUCKET, Key=key, UploadId=up, MultipartUpload={"Parts": parts})
    except Exception:
        s3.abort_multipart_upload(Bucket=BUCKET, Key=key, UploadId=up)
        raise


def page(prefix, token, delimiter, size):
    """Liệt kê một trang; 504/lỗi thì giảm cỡ trang và thử lại."""
    for attempt in range(40):
        kw = dict(Bucket=BUCKET, Prefix=prefix + "/", MaxKeys=size)
        if delimiter:
            kw["Delimiter"] = "/"
        if token:
            kw["ContinuationToken"] = token
        try:
            return s3.list_objects_v2(**kw), size
        except Exception as ex:
            log("list lỗi", prefix, size, str(ex)[:100])
            size = max(50, size // 2)
            time.sleep(min(15 * (attempt + 1), 120))
    raise SystemExit("không liệt kê được " + prefix)


def move_unit(src, dst, workers, delimiter=False):
    """Chuyển một prefix; trả (sạch?, danh sách thư mục con nếu dùng delimiter)."""
    dirs, stall = set(), 0
    for rnd in range(1, 15):
        token, size, seen, moved, bad = None, 200, 0, 0, 0
        errs, t, mark = collections.Counter(), time.time(), 0
        while True:
            r, size = page(src, token, delimiter, size)
            dirs |= {p["Prefix"][len(src) + 1:-1] for p in r.get("CommonPrefixes", [])}
            objs = r.get("Contents", [])

            def copy(o):
                """Copy một file; trả key nguồn nếu thành công."""
                key, n, etag = o["Key"], o["Size"], o["ETag"]
                target = dst + key[len(src):]
                source = {"Bucket": BUCKET, "Key": key}
                try:
                    if n > 256 * 2**20:
                        multipart_copy(source, target, n)
                    else:
                        new = s3.copy_object(CopySource=source, Bucket=BUCKET, Key=target)["CopyObjectResult"]["ETag"]
                        if "-" not in etag and new.strip('"') != etag.strip('"'):
                            errs["etag"] += 1
                            return None
                    return key
                except Exception as ex:
                    resp = getattr(ex, "response", None) or {}
                    errs[resp.get("Error", {}).get("Code", type(ex).__name__)] += 1
                    return None

            with ThreadPoolExecutor(workers) as pool:
                done = [k for k in pool.map(copy, objs) if k]
            seen += len(objs)
            if done:
                try:
                    e = len(s3.delete_objects(Bucket=BUCKET, Delete={"Objects": [{"Key": k} for k in done], "Quiet": True}).get("Errors", []))
                except Exception as ex:
                    log("xoá lỗi", str(ex)[:120])
                    e = len(done)
                bad += e
                moved += len(done) - e
            if seen - mark >= 2000:
                mark = seen
                log(f"  {src} đã chuyển {moved} ({moved / (time.time() - t):.1f}/s) lỗi={dict(errs)}")
            if not r.get("IsTruncated"):
                break
            token = r["NextContinuationToken"]
        if not seen:
            return True, dirs
        log(f"{src} vòng {rnd}: thấy={seen} chuyển={moved} trong {time.time() - t:.0f}s lỗi={dict(errs)} xoá lỗi={bad}")
        stall = stall + 1 if moved == 0 else 0
        if stall >= 4:
            break
    return False, dirs


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("pairs", nargs="+", help="SRC=DST")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    bad = []
    for p in a.pairs:
        src, dst = p.split("=")
        log("START", src, "->", dst)
        ok, dirs = move_unit(src, dst, a.workers, True)
        for x in sorted(dirs):
            ok &= move_unit(f"{src}/{x}", f"{dst}/{x}", a.workers)[0]
        log("END" if ok else "FAIL", src)
        if not ok:
            bad.append(src)
    log("ALLDONE, chưa sạch:", bad)
