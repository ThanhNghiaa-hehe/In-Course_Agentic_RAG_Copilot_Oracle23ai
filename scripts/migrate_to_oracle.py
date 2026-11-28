import argparse
import array
import json
import re
import sys
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import oracledb
from fastembed import TextEmbedding
from tqdm import tqdm

from app.config import settings
from app.services.embedding import _setup_cuda_dlls
from scripts.ingest_code import CppASTChunker

TRANSCRIPTS_DIR = PROJECT_ROOT / "data" / "transcripts"
SAMPLE_CODES_DIR = PROJECT_ROOT / "data" / "sample_codes"
BINDING_MANIFEST_PATH = PROJECT_ROOT / "data" / "metadata" / "lesson_code_video_binding.json"


def load_video_bindings() -> Dict[str, int]:
    if BINDING_MANIFEST_PATH.exists():
        data = json.loads(BINDING_MANIFEST_PATH.read_text(encoding="utf-8"))
        return data.get("bindings", {})
    return {}


def parse_lesson_seq(lesson_id: str, fallback: int = 1) -> int:
    m = re.search(r"(\d+)", lesson_id)
    return int(m.group(1)) if m else fallback


def collect_video_chunks() -> List[Dict[str, Any]]:
    """Thu thập toàn bộ video transcript chunks đã làm sạch từ data/transcripts/*/*_chunks.json."""
    records: List[Dict[str, Any]] = []
    if not TRANSCRIPTS_DIR.exists():
        return records

    for course_dir in sorted(p for p in TRANSCRIPTS_DIR.iterdir() if p.is_dir()):
        course_id = course_dir.name
        for chunk_file in sorted(course_dir.rglob("*_chunks.json")):
            m = re.match(r"^(lesson-\d+)", chunk_file.stem)
            lesson_id = m.group(1) if m else chunk_file.parent.name.split("_")[0]
            lesson_seq = parse_lesson_seq(lesson_id, fallback=1)
            folder_title = chunk_file.parent.name

            chunks = json.loads(chunk_file.read_text(encoding="utf-8"))
            for c in chunks:
                raw_text = unicodedata.normalize("NFC", (c.get("raw_text") or "").strip())
                if not raw_text:
                    continue
                start_sec = int(c.get("start_sec", 0) or 0)
                end_sec = int(c.get("end_sec", start_sec) or start_sec)
                if end_sec < start_sec:
                    end_sec = start_sec

                det_key = f"{course_id}_{lesson_id}_chunk_{start_sec}_{end_sec}"
                chunk_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, det_key))

                records.append(
                    {
                        "chunk_id": chunk_id,
                        "lesson_id": lesson_id,
                        "course_id": course_id,
                        "lesson_seq": lesson_seq,
                        "content_type": "video_transcript",
                        "start_sec": start_sec,
                        "end_sec": end_sec,
                        "start_label": c.get("start_label") or f"{start_sec // 60:02d}:{start_sec % 60:02d}",
                        "end_label": c.get("end_label") or f"{end_sec // 60:02d}:{end_sec % 60:02d}",
                        "raw_text": raw_text,
                        "video_title": f"{folder_title}.mp4",
                        "code_scope": None,
                        "code_language": None,
                        "file_path": None,
                        "start_line": None,
                        "end_line": None,
                        "context_code": None,
                        "approx_video_sec": None,
                        "embed_input": unicodedata.normalize("NFC", f"passage: {raw_text}"),
                    }
                )
    return records


def collect_code_ast_chunks(video_bindings: Dict[str, int]) -> List[Dict[str, Any]]:
    """Thu thập toàn bộ Code AST chunks từ data/sample_codes/*."""
    records: List[Dict[str, Any]] = []
    if not SAMPLE_CODES_DIR.exists():
        return records

    chunker = CppASTChunker()
    for course_dir in sorted(p for p in SAMPLE_CODES_DIR.iterdir() if p.is_dir()):
        course_id = course_dir.name
        if course_id == "28tech_oop":
            continue
        for cpp_file in sorted(course_dir.glob("*.cpp")):
            m = re.search(r"(\d+)", cpp_file.stem)
            seq_num = int(m.group(1)) if m else 1
            lesson_id = f"lesson-{seq_num:02d}"

            ast_json = cpp_file.with_name(f"{cpp_file.stem}_ast_chunks.json")
            if ast_json.exists():
                ast_chunks = json.loads(ast_json.read_text(encoding="utf-8"))
            else:
                ast_chunks = chunker.chunk_file(cpp_file, course_id, lesson_id, seq_num)

            rel_path = str(cpp_file.resolve().relative_to(PROJECT_ROOT.resolve())).replace("\\", "/")
            for c in ast_chunks:
                raw_text = unicodedata.normalize("NFC", (c.get("raw_text") or "").strip())
                context_code = unicodedata.normalize("NFC", (c.get("context_code") or raw_text).strip())
                if not context_code:
                    continue
                code_scope = c.get("code_scope") or "unknown_scope"
                chunk_tag = c.get("chunk_id") or f"{code_scope}_{c.get('start_line', 0)}_{c.get('end_line', 0)}"
                det_key = f"{course_id}_{lesson_id}_ast_{chunk_tag}"
                chunk_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, det_key))

                approx_sec = video_bindings.get(f"{lesson_id}:{code_scope}")
                if approx_sec is None:
                    approx_sec = (
                        video_bindings.get(f"{lesson_id}:function_main")
                        or video_bindings.get(f"{lesson_id}:header_preamble")
                    )

                records.append(
                    {
                        "chunk_id": chunk_id,
                        "lesson_id": lesson_id,
                        "course_id": course_id,
                        "lesson_seq": seq_num,
                        "content_type": "code_ast",
                        "start_sec": int(approx_sec) if approx_sec is not None else 0,
                        "end_sec": int(approx_sec) if approx_sec is not None else 0,
                        "start_label": None,
                        "end_label": None,
                        "raw_text": raw_text or context_code,
                        "video_title": None,
                        "code_scope": code_scope,
                        "code_language": "cpp",
                        "file_path": rel_path,
                        "start_line": int(c.get("start_line") or 0),
                        "end_line": int(c.get("end_line") or 0),
                        "context_code": context_code,
                        "approx_video_sec": int(approx_sec) if approx_sec is not None else None,
                        "embed_input": unicodedata.normalize("NFC", f"passage: Ngôn ngữ C++ ({code_scope}):\n{context_code}"),
                    }
                )
    return records


def upsert_records_to_oracle(
    records: List[Dict[str, Any]],
    batch_size: int = 64,
    skip_existing: bool = True,
    sync_changed: bool = True,
    force: bool = False,
) -> None:
    if not records:
        print("[OracleMigrate] Không có chunk nào để nạp.")
        return

    oracledb.defaults.fetch_lobs = False
    conn = oracledb.connect(
        user=settings.ORACLE_USER,
        password=settings.ORACLE_PASSWORD,
        dsn=settings.ORACLE_DSN,
    )
    cur = conn.cursor()

    use_merge = force or sync_changed or not skip_existing
    if force:
        print(f"[OracleMigrate] Chế độ --force: re-embed & MERGE INTO toàn bộ {len(records)} chunks.")
    elif sync_changed:
        cur.execute("SELECT chunk_id, raw_text FROM LESSON_CHUNKS WHERE embedding IS NOT NULL")
        existing_texts = {
            row[0]: unicodedata.normalize("NFC", (row[1] or "").strip())
            for row in cur.fetchall()
        }
        if existing_texts:
            before = len(records)
            changed_or_new: List[Dict[str, Any]] = []
            new_cnt = 0
            changed_cnt = 0
            for r in records:
                cid = r["chunk_id"]
                if cid not in existing_texts:
                    changed_or_new.append(r)
                    new_cnt += 1
                elif existing_texts[cid] != r["raw_text"]:
                    changed_or_new.append(r)
                    changed_cnt += 1
            records = changed_or_new
            print(
                f"[OracleMigrate] --sync-changed: bỏ qua {before - len(records)} chunks không đổi; "
                f"cần nạp {new_cnt} mới + {changed_cnt} thay đổi = {len(records)} chunks."
            )
            if not records:
                cur.close()
                conn.close()
                return
    elif skip_existing:
        cur.execute("SELECT chunk_id FROM LESSON_CHUNKS WHERE embedding IS NOT NULL")
        existing_ids = {row[0] for row in cur.fetchall()}
        if existing_ids:
            before = len(records)
            records = [r for r in records if r["chunk_id"] not in existing_ids]
            print(
                f"[OracleMigrate] Bỏ qua {before - len(records)} chunks đã có sẵn trong Oracle; "
                f"còn {len(records)} chunks cần nạp."
            )
            if not records:
                cur.close()
                conn.close()
                return

    _setup_cuda_dlls()
    providers = ["CPUExecutionProvider"]
    try:
        import onnxruntime as ort
        import torch

        if torch.cuda.is_available() and "CUDAExecutionProvider" in ort.get_available_providers():
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    except Exception:
        pass

    print(f"[OracleMigrate] Đang nạp mô hình embedding: {settings.EMBEDDING_MODEL_NAME} (providers={providers})...")
    embed_model = TextEmbedding(settings.EMBEDDING_MODEL_NAME, providers=providers)

    sql_merge = """
        MERGE INTO LESSON_CHUNKS tgt
        USING (SELECT :chunk_id AS cid FROM DUAL) src
        ON (tgt.chunk_id = src.cid)
        WHEN MATCHED THEN UPDATE SET
            tgt.lesson_id        = :lesson_id,
            tgt.course_id        = :course_id,
            tgt.lesson_seq       = :lesson_seq,
            tgt.content_type     = :content_type,
            tgt.start_sec        = :start_sec,
            tgt.end_sec          = :end_sec,
            tgt.start_label      = :start_label,
            tgt.end_label        = :end_label,
            tgt.raw_text         = :raw_text,
            tgt.video_title      = :video_title,
            tgt.code_scope       = :code_scope,
            tgt.code_language    = :code_language,
            tgt.file_path        = :file_path,
            tgt.start_line       = :start_line,
            tgt.end_line         = :end_line,
            tgt.context_code     = :context_code,
            tgt.approx_video_sec = :approx_video_sec,
            tgt.embedding        = :embedding
        WHEN NOT MATCHED THEN INSERT (
            chunk_id, lesson_id, course_id, lesson_seq, content_type,
            start_sec, end_sec, start_label, end_label, raw_text,
            video_title, code_scope, code_language, file_path,
            start_line, end_line, context_code, approx_video_sec, embedding
        ) VALUES (
            :chunk_id, :lesson_id, :course_id, :lesson_seq, :content_type,
            :start_sec, :end_sec, :start_label, :end_label, :raw_text,
            :video_title, :code_scope, :code_language, :file_path,
            :start_line, :end_line, :context_code, :approx_video_sec,
            :embedding
        )
    """

    sql_insert = """
        INSERT INTO LESSON_CHUNKS (
            chunk_id, lesson_id, course_id, lesson_seq, content_type,
            start_sec, end_sec, start_label, end_label, raw_text,
            video_title, code_scope, code_language, file_path,
            start_line, end_line, context_code, approx_video_sec, embedding
        ) VALUES (
            :chunk_id, :lesson_id, :course_id, :lesson_seq, :content_type,
            :start_sec, :end_sec, :start_label, :end_label, :raw_text,
            :video_title, :code_scope, :code_language, :file_path,
            :start_line, :end_line, :context_code, :approx_video_sec, :embedding
        )
    """

    dropped_vector_idx = False
    try:
        # Chỉ tạm gỡ HNSW Vector Index khi nạp lô lớn (>= 500 chunks)
        if len(records) >= 500:
            try:
                cur.execute("DROP INDEX idx_lesson_chunks_vector")
                dropped_vector_idx = True
                print("[OracleMigrate] Đã tạm gỡ idx_lesson_chunks_vector để tăng tốc bulk upsert.")
            except Exception:
                pass

        with tqdm(total=len(records), desc=">> Embed & MERGE Oracle 23ai", unit="chunk") as pbar:
            for start_idx in range(0, len(records), batch_size):
                batch = records[start_idx : start_idx + batch_size]
                inputs = [r["embed_input"] for r in batch]
                vectors = list(embed_model.embed(inputs, batch_size=batch_size))

                batch_rows = []
                for rec, vec in zip(batch, vectors):
                    vec_arr = array.array("f", vec.tolist())
                    batch_rows.append(
                        {
                            "chunk_id": rec["chunk_id"],
                            "lesson_id": rec["lesson_id"],
                            "course_id": rec["course_id"],
                            "lesson_seq": rec["lesson_seq"],
                            "content_type": rec["content_type"],
                            "start_sec": rec["start_sec"],
                            "end_sec": rec["end_sec"],
                            "start_label": rec["start_label"],
                            "end_label": rec["end_label"],
                            "raw_text": rec["raw_text"],
                            "video_title": rec["video_title"],
                            "code_scope": rec["code_scope"],
                            "code_language": rec["code_language"],
                            "file_path": rec["file_path"],
                            "start_line": rec["start_line"],
                            "end_line": rec["end_line"],
                            "context_code": rec["context_code"],
                            "approx_video_sec": rec["approx_video_sec"],
                            "embedding": vec_arr,
                        }
                    )
                cur.setinputsizes(
                    raw_text=oracledb.DB_TYPE_CLOB,
                    context_code=oracledb.DB_TYPE_CLOB,
                    embedding=oracledb.DB_TYPE_VECTOR,
                )
                cur.executemany(sql_merge if use_merge else sql_insert, batch_rows)
                conn.commit()
                pbar.update(len(batch))
    finally:
        if dropped_vector_idx:
            print("[OracleMigrate] Đang dựng lại HNSW Vector Index idx_lesson_chunks_vector...")
            cur.execute(
                """
                CREATE VECTOR INDEX idx_lesson_chunks_vector ON LESSON_CHUNKS(embedding)
                ORGANIZATION INMEMORY NEIGHBOR GRAPH
                DISTANCE COSINE
                TABLESPACE USERS
                """
            )
            print("[OracleMigrate] Đã dựng lại idx_lesson_chunks_vector thành công.")
        cur.close()
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Di trú toàn bộ Transcript & Code AST vào Oracle Database 23ai.")
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--limit", type=int, default=None, help="Giới hạn số chunks để test nhanh")
    parser.add_argument(
        "--sync-changed",
        action="store_true",
        default=True,
        help="Chỉ embed và MERGE INTO các chunk mới hoặc có raw_text thay đổi (NFC).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        default=False,
        help="Re-embed và MERGE INTO toàn bộ chunks bất kể đã tồn tại.",
    )
    args = parser.parse_args()

    bindings = load_video_bindings()
    video_records = collect_video_chunks()
    code_records = collect_code_ast_chunks(bindings)
    all_records = video_records + code_records

    print(
        f"[OracleMigrate] Tổng hợp: {len(video_records)} video_transcript chunks + "
        f"{len(code_records)} code_ast chunks = {len(all_records)} chunks."
    )
    if args.limit:
        all_records = all_records[: args.limit]
        print(f"[OracleMigrate] Áp dụng --limit={args.limit} -> {len(all_records)} chunks.")

    upsert_records_to_oracle(
        all_records,
        batch_size=args.batch_size,
        skip_existing=not args.force,
        sync_changed=args.sync_changed,
        force=args.force,
    )
    print("\n=== HOÀN TẤT NẠP DỮ LIỆU VECTOR VÀO ORACLE DATABASE 23AI ===")


if __name__ == "__main__":
    main()
