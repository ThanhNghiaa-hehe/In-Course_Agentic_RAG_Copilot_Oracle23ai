"""
Phát lại (Replay) các phiên kiểm thử Playground từ log Oracle 23ai sang Qdrant Cloud
để đối chiếu trực tiếp 1-1 chất lượng RAG, Socratic, Timestamp và TelemetryCritic.
Tác giả: Trần Thành Nghĩa (MSSV: 23DH112252) - HUFLIT.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Ép backend sang Qdrant Cloud trong tiến trình replay (không sửa .env)
os.environ["VECTOR_DB_BACKEND"] = "qdrant"

from app.agent.router import get_intent_router
from app.config import settings
from app.schemas.chat import ChatRequest
from app.services.chat import ChatService
from app.services.chat_graph import reset_session_state
from app.services.embedding import get_embedding_service
from app.services.qdrant import check_qdrant_health, close_async_qdrant_client
from app.services.telemetry_critic import get_telemetry_critic_service

DEFAULT_SESSIONS: List[str] = [
    "logs/playground_debug/session_session_r5l974u4mx0l6v2e_20261128_225408.json",
    "logs/playground_debug/session_session_8fyl7gg8mx0lbvkb_20261128_230340.json",
    "logs/playground_debug/session_session_vnglwr0fmx0lodci_20261128_230605.json",
    "logs/playground_debug/session_session_53kjwaiumx0lrcz1_20261128_230828.json",
]


async def replay_turn(
    chat_service: ChatService,
    session_id: str,
    turn_idx: int,
    course_id: str,
    lesson_seq: int,
    prompt: str,
    current_video_sec: Optional[int],
) -> Dict[str, Any]:
    req = ChatRequest(
        prompt=prompt,
        course_id=course_id,
        lesson_seq=lesson_seq,
        current_video_sec=current_video_sec,
        session_id=session_id,
        student_id="23DH112252",
    )
    t0 = time.perf_counter()
    first_token_t: Optional[float] = None
    token_count = 0
    parts: List[str] = []
    meta_dict: Dict[str, Any] = {}

    async for event in chat_service.stream_chat(req):
        ev_type = event.get("event")
        ev_data = event.get("data", "")
        if ev_type == "metadata":
            try:
                meta_dict = json.loads(ev_data)
            except Exception:
                meta_dict = {}
        elif ev_type == "delta":
            try:
                tok = json.loads(ev_data).get("content", "")
            except Exception:
                tok = ""
            if tok:
                if first_token_t is None:
                    first_token_t = time.perf_counter()
                token_count += 1
                parts.append(tok)
        elif ev_type == "done":
            break

    t_end = time.perf_counter()
    total_ms = round((t_end - t0) * 1000)
    ttft_ms = round(((first_token_t - t0) if first_token_t is not None else (t_end - t0)) * 1000)
    gen_sec = max(0.0, (total_ms - ttft_ms) / 1000.0)
    if gen_sec > 0.05 and token_count > 0:
        tok_per_sec = round(token_count / gen_sec, 1)
    elif total_ms > 0 and token_count > 0:
        tok_per_sec = round(token_count / (total_ms / 1000.0), 1)
    else:
        tok_per_sec = 0.0

    return {
        "turn": turn_idx,
        "timestamp": datetime.now().isoformat(),
        "session_id": session_id,
        "course_id": course_id,
        "lesson_seq": lesson_seq,
        "current_video_sec": current_video_sec,
        "prompt": prompt,
        "latency": {
            "action_latency_ms": None,
            "ttft_ms": ttft_ms,
            "total_ms": total_ms,
            "token_count": token_count,
            "tokens_per_sec": tok_per_sec,
        },
        "router": {
            "intent": meta_dict.get("intent", "unknown"),
            "used_fast_path": bool(meta_dict.get("used_fast_path", False)),
            "is_curriculum_navigation": bool(meta_dict.get("is_curriculum_navigation", False)),
        },
        "crag": {
            "retrieval_status": meta_dict.get("retrieval_status", "unknown"),
            "target_lesson_seq": meta_dict.get("target_lesson_seq"),
            "retrieved_chunk_count": int(meta_dict.get("retrieved_chunk_count", 0) or 0),
            "curriculum_matched_seq": meta_dict.get("curriculum_matched_seq"),
            "scoring_source": meta_dict.get("scoring_source"),
            "skip_nav_rerank": bool(meta_dict.get("skip_nav_rerank", False)),
            "is_low_confidence": bool(meta_dict.get("is_low_confidence", False)),
            "is_approximate": bool(meta_dict.get("is_approximate", False)),
        },
        "timestamps": meta_dict.get("suggested_timestamps", []) or [],
        "sources": meta_dict.get("sources", []) or [],
        "response_text": "".join(parts),
    }


def _fmt_ts(ts_list: List[Dict[str, Any]]) -> List[str]:
    out = []
    for item in ts_list or []:
        lbl = item.get("label")
        sec = item.get("sec")
        lseq = item.get("lesson_seq")
        if lbl is not None:
            out.append(f"{lbl}(L{lseq})" if lseq is not None else str(lbl))
        elif sec is not None:
            out.append(f"{sec}s")
    return out


async def run_replay(session_paths: List[Path]) -> Dict[str, Any]:
    assert settings.VECTOR_DB_BACKEND == "qdrant", f"Expected qdrant, got {settings.VECTOR_DB_BACKEND}"
    q_health = await check_qdrant_health()
    print("[QdrantHealth]", q_health)
    assert q_health.get("collection_exists") is True, f"Qdrant unhealthy: {q_health}"

    print("[Warmup] Đang nạp EmbeddingService & IntentRouter...")
    get_embedding_service().warmup()
    get_intent_router().warmup()

    chat_service = ChatService()
    critic_svc = get_telemetry_critic_service()
    session_comparisons: List[Dict[str, Any]] = []

    try:
        for s_path in session_paths:
            raw = json.loads(s_path.read_text(encoding="utf-8"))
            orig_meta = raw.get("metadata", {})
            orig_crit = raw.get("critique", {})
            orig_turns = raw.get("turns", [])
            orig_sid = orig_meta.get("session_id") or s_path.stem

            replay_sid = f"qdrant_replay_{orig_sid}_{datetime.now().strftime('%H%M%S')}"
            reset_session_state(replay_sid)

            print("\n" + "=" * 88)
            print(f"[REPLAY] {orig_sid} ({len(orig_turns)} turns) -> {replay_sid}")
            print("=" * 88)

            qdrant_turns: List[Dict[str, Any]] = []
            for t in orig_turns:
                t_idx = int(t.get("turn") or (len(qdrant_turns) + 1))
                cid = t.get("course_id") or orig_meta.get("course_id") or "cpp-core"
                lseq = int(t.get("lesson_seq") or orig_meta.get("lesson_seq") or 1)
                prompt = t.get("prompt") or ""
                vsec = t.get("current_video_sec")
                if vsec is None and prompt.strip().lower() == "chỗ này đang dạy gì":
                    vsec = 680

                q_turn = await replay_turn(
                    chat_service=chat_service,
                    session_id=replay_sid,
                    turn_idx=t_idx,
                    course_id=cid,
                    lesson_seq=lseq,
                    prompt=prompt,
                    current_video_sec=vsec,
                )
                qdrant_turns.append(q_turn)
                print(
                    f"  [T{t_idx} L{lseq}] intent={q_turn['router']['intent']} "
                    f"status={q_turn['crag']['retrieval_status']} "
                    f"target={q_turn['crag']['target_lesson_seq']} "
                    f"ts={_fmt_ts(q_turn['timestamps'])} "
                    f"TTFT={q_turn['latency']['ttft_ms']}ms"
                )

            q_analysis = critic_svc.analyze_session(
                session_id=replay_sid,
                course_id=orig_meta.get("course_id") or "cpp-core",
                lesson_seq=int(orig_meta.get("lesson_seq") or 1),
                turns=qdrant_turns,
            )

            orig_tc_map = {int(c.get("turn")): c for c in orig_crit.get("turn_critiques", [])}
            q_tc_map = {int(c.get("turn")): c for c in q_analysis.get("turn_critiques", [])}

            turn_diffs: List[Dict[str, Any]] = []
            for ot, qt in zip(orig_turns, qdrant_turns):
                tno = int(qt["turn"])
                oc = orig_tc_map.get(tno, {})
                qc = q_tc_map.get(tno, {})
                turn_diffs.append(
                    {
                        "turn": tno,
                        "course_id": qt["course_id"],
                        "lesson_seq": qt["lesson_seq"],
                        "prompt": qt["prompt"],
                        "oracle": {
                            "intent": ot.get("router", {}).get("intent"),
                            "retrieval_status": ot.get("crag", {}).get("retrieval_status"),
                            "target_lesson_seq": ot.get("crag", {}).get("target_lesson_seq"),
                            "timestamps": _fmt_ts(ot.get("timestamps", [])),
                            "turn_score": oc.get("turn_score"),
                            "socratic_compliance": oc.get("socratic_compliance"),
                            "warnings": oc.get("warnings", []),
                            "ttft_ms": ot.get("latency", {}).get("ttft_ms"),
                            "total_ms": ot.get("latency", {}).get("total_ms"),
                            "preview": (ot.get("response_text") or "").replace("\n", " ")[:180],
                        },
                        "qdrant": {
                            "intent": qt["router"]["intent"],
                            "retrieval_status": qt["crag"]["retrieval_status"],
                            "target_lesson_seq": qt["crag"]["target_lesson_seq"],
                            "timestamps": _fmt_ts(qt["timestamps"]),
                            "turn_score": qc.get("turn_score"),
                            "socratic_compliance": qc.get("socratic_compliance"),
                            "warnings": qc.get("warnings", []),
                            "ttft_ms": qt["latency"]["ttft_ms"],
                            "total_ms": qt["latency"]["total_ms"],
                            "preview": qt["response_text"].replace("\n", " ")[:180],
                        },
                    }
                )

            session_comparisons.append(
                {
                    "source_file": str(s_path.relative_to(PROJECT_ROOT)).replace("\\", "/"),
                    "session_id": orig_sid,
                    "turns_count": len(orig_turns),
                    "oracle": {
                        "health_score": orig_crit.get("overall_health_score"),
                        "socratic_compliance_rate": orig_crit.get("socratic_compliance_rate"),
                        "avg_ttft_ms": orig_crit.get("avg_ttft_ms"),
                    },
                    "qdrant": {
                        "health_score": q_analysis.get("overall_health_score"),
                        "socratic_compliance_rate": q_analysis.get("socratic_compliance_rate"),
                        "avg_ttft_ms": q_analysis.get("avg_ttft_ms"),
                        "intent_fidelity_rate": q_analysis.get("intent_fidelity_rate"),
                    },
                    "turns": turn_diffs,
                }
            )
    finally:
        await close_async_qdrant_client()

    payload = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "qdrant_health": q_health,
        "sessions": session_comparisons,
    }

    json_out = PROJECT_ROOT / "docs" / "benchmarks" / "playground_replay_oracle_vs_qdrant.json"
    md_out = PROJECT_ROOT / "docs" / "benchmarks" / "playground_replay_oracle_vs_qdrant.md"
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    md_lines: List[str] = [
        "# Đối Chiếu Replay Các Kịch Bản Playground Thực Tế: Oracle 23ai vs. Qdrant Cloud",
        "",
        f"- **Thời điểm chạy replay Qdrant:** `{payload['generated_at']}`",
        f"- **Qdrant Collection:** `{q_health.get('target_collection')}` (`points_count={q_health.get('details', {}).get('points_count')}`)",
        "",
        "## 1. Tổng Quan Theo Từng Phiên (Session Health & Socratic)",
        "",
        "| Phiên | Số lượt | Oracle Health | Qdrant Health | Oracle Socratic | Qdrant Socratic | Oracle TTFT TB | Qdrant TTFT TB |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for s in session_comparisons:
        md_lines.append(
            f"| `{s['session_id']}` | {s['turns_count']} | **{s['oracle']['health_score']}/100** | **{s['qdrant']['health_score']}/100** | "
            f"{s['oracle']['socratic_compliance_rate']}% | {s['qdrant']['socratic_compliance_rate']}% | "
            f"{s['oracle']['avg_ttft_ms']} ms | {s['qdrant']['avg_ttft_ms']} ms |"
        )

    md_lines.extend(["", "## 2. Đối Chiếu Chi Tiết Từng Lượt (Turn-by-Turn)"])
    for s in session_comparisons:
        md_lines.extend(
            [
                "",
                f"### Phiên `{s['session_id']}` (`{s['source_file']}`)",
                "",
                "| Turn | Bài | Prompt | Oracle (`intent / status / score / ts`) | Qdrant (`intent / status / score / ts`) |",
                "| :---: | :---: | :--- | :--- | :--- |",
            ]
        )
        for td in s["turns"]:
            o = td["oracle"]
            q = td["qdrant"]
            p_short = " ".join(td["prompt"].split())[:65]
            o_str = f"`{o['intent']}` / `{o['retrieval_status']}` (`{o['turn_score']}`) ts={o['timestamps']}"
            q_str = f"`{q['intent']}` / `{q['retrieval_status']}` (`{q['turn_score']}`) ts={q['timestamps']}"
            if o["warnings"] or q["warnings"]:
                o_str += f" warn={len(o['warnings'])}"
                q_str += f" warn={len(q['warnings'])}"
            md_lines.append(f"| T{td['turn']} | {td['course_id']} L{td['lesson_seq']} | {p_short} | {o_str} | {q_str} |")

    md_out.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"\n[OK] Saved JSON: {json_out}")
    print(f"[OK] Saved MD:   {md_out}")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay các phiên Playground debug sang Qdrant Cloud để đối chiếu với Oracle 23ai.")
    parser.add_argument("--sessions", nargs="+", default=DEFAULT_SESSIONS, help="Danh sách tệp JSON phiên Playground")
    args = parser.parse_args()
    paths = [Path(p) if Path(p).is_absolute() else (PROJECT_ROOT / p) for p in args.sessions]
    asyncio.run(run_replay(paths))


if __name__ == "__main__":
    main()
