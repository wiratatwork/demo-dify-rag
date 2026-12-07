"""วัดคุณภาพ RAG แบบคัดสองรอบ

retrieval  รอบ 1: สร้าง knowledge base ทดลอง 12 ชุด วัด Hit rate / MRR (ไม่เรียก LLM)
answers    รอบ 2: 2 ชุดที่ดีสุด สร้างคำตอบแล้ววัดด้วย Ragas (เรียก LLM)
report     เขียน results.md จากผลที่เก็บไว้
"""

import argparse
import asyncio
import csv
import itertools
import json
import math
import os
import time
from pathlib import Path

HERE = Path(__file__).parent
RESULTS = HERE / "results"
DOCS = Path(os.environ.get("DOCS_DIR", HERE.parent / "sample-docs"))

PROVIDER = "langgenius/gemini/google"
# free tier ของ Gemini: embedding 100 ครั้ง/นาที/โมเดล เกินแล้วรอให้พ้นนาที
QUOTA_WAIT, QUOTA_TRIES = 65, 6
SIZES = [150, 300, 600]
SEPARATORS = {"para": "\n\n", "line": "\n"}
EMBEDDINGS = {"e2": "gemini-embedding-2", "e001": "gemini-embedding-001"}
BASELINE = "eval-300-para-e2"  # ค่าเดียวกับ knowledge base ของแอป

CHAT_MODEL = "gemini-3.5-flash-lite"
NOT_FOUND = "ไม่พบข้อมูลในเอกสาร"
# prompt เดียวกับโหนด llm_doc ใน dify-flow-v3.yml
SYSTEM_PROMPT = """คุณเป็นผู้ช่วยตอบคำถามเรื่องนโยบายบริษัท
ตอบจากข้อมูลอ้างอิงด้านล่างเท่านั้น ตอบสั้นและตรงคำถาม เป็นภาษาไทย
ถ้าข้อมูลอ้างอิงไม่มีคำตอบ ให้ตอบว่า "ไม่พบข้อมูลในเอกสาร" ห้ามเดาหรือใช้ความรู้ภายนอก

ข้อมูลอ้างอิง:
{context}"""


def configs():
    return {
        f"eval-{size}-{sep}-{emb}": (size, sep, emb)
        for size, sep, emb in itertools.product(SIZES, SEPARATORS, EMBEDDINGS)
    }


def load_questions():
    with open(HERE / "questions.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        # "01:ข้อความ|02:ข้อความ" -> [("01", "ข้อความ"), ...]; ว่าง = ต้องตอบว่าไม่รู้
        row["evidence"] = [tuple(p.split(":", 1)) for p in row["evidence"].split("|") if p]
    return rows


def squash(text):
    return "".join(text.split())


def rank_of(evidence, records):
    """อันดับที่หลักฐานครบทุกชิ้น (เริ่มที่ 1), 0 ถ้าไม่ครบ"""
    ranks = []
    for prefix, quote in evidence:
        found = next(
            (
                i
                for i, r in enumerate(records, 1)
                if r["document"].startswith(prefix) and squash(quote) in squash(r["content"])
            ),
            0,
        )
        if not found:
            return 0
        ranks.append(found)
    return max(ranks, default=0)


def retrieval_scores(rows):
    answerable = [r for r in rows if r["answerable"]]
    unknown = [r for r in rows if not r["answerable"]]
    return {
        "hit_rate": sum(1 for r in answerable if r["rank"]) / len(answerable),
        "mrr": sum(1 / r["rank"] for r in answerable if r["rank"]) / len(answerable),
        "unknown_empty": sum(1 for r in unknown if not r["records"]),
    }


def pick(scores):
    """เลือก 2 ชุดเข้ารอบ 2 จาก {ชื่อชุด: {hit_rate, mrr}}"""

    def key(name):
        return round(scores[name]["hit_rate"], 6), round(scores[name]["mrr"], 6)

    ordered = sorted(scores, key=key, reverse=True)
    tied = [n for n in ordered if key(n) == key(ordered[0])]
    if len(tied) <= 2:
        return ordered[:2]
    first = BASELINE if BASELINE in tied else tied[0]
    parts = configs()

    def differs(name):
        return sum(a != b for a, b in zip(parts[name], parts[first]))

    return [first, max((n for n in tied if n != first), key=differs)]


class Dify:
    def __init__(self):
        import requests

        self.base = os.environ.get("DIFY_BASE_URL", "http://nginx/v1")
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {os.environ['DIFY_DATASET_API_KEY']}"

    def call(self, method, path, **kwargs):
        for attempt in range(1, QUOTA_TRIES + 1):
            response = self.session.request(method, self.base + path, timeout=120, **kwargs)
            if response.ok:
                return response.json() if response.content else None
            limited = response.status_code == 429 or "RESOURCE_EXHAUSTED" in response.text
            if not limited or attempt == QUOTA_TRIES:
                raise SystemExit(f"Dify {method} {path} -> HTTP {response.status_code}: {response.text[:300]}")
            print(f"ชนโควตา รอ {QUOTA_WAIT} วินาที", flush=True)
            time.sleep(QUOTA_WAIT)

    def dataset(self, name, embedding):
        found = self.call("GET", "/datasets", params={"limit": 100, "keyword": name})["data"]
        for item in found:
            if item["name"] == name:
                return item["id"]
        body = {
            "name": name,
            "indexing_technique": "high_quality",
            "permission": "only_me",
            "embedding_model": embedding,
            "embedding_model_provider": PROVIDER,
        }
        return self.call("POST", "/datasets", json=body)["id"]

    def index(self, dataset_id, size, separator, embedding):
        listing = f"/datasets/{dataset_id}/documents"
        files = sorted(p for p in DOCS.iterdir() if p.suffix in {".pdf", ".docx"})
        if not files:
            raise SystemExit(f"ไม่พบเอกสารใน {DOCS}")
        settings = {
            "indexing_technique": "high_quality",
            "embedding_model": embedding,
            "embedding_model_provider": PROVIDER,
            "process_rule": {
                "mode": "custom",
                "rules": {
                    "pre_processing_rules": [
                        {"id": "remove_extra_spaces", "enabled": True},
                        {"id": "remove_urls_emails", "enabled": False},
                    ],
                    "segmentation": {"separator": separator, "max_tokens": size, "chunk_overlap": 50},
                },
            },
        }
        for attempt in range(1, QUOTA_TRIES + 1):
            docs = self.call("GET", listing, params={"limit": 100})["data"]
            have = {d["name"] for d in docs if d["indexing_status"] != "error"}
            # ลบเฉพาะไฟล์ที่ index ล้มเหลวในคลัง eval-* แล้วอัปโหลดใหม่
            for d in docs:
                if d["indexing_status"] == "error":
                    self.call("DELETE", f"{listing}/{d['id']}")
            for path in files:
                if path.name in have:
                    continue
                with open(path, "rb") as f:
                    content = f.read()
                self.call(
                    "POST",
                    f"/datasets/{dataset_id}/document/create-by-file",
                    data={"data": json.dumps(settings)},
                    files={"file": (path.name, content)},
                )
            states = self.wait(listing, len(files))
            if "error" not in states.values():
                return
            if attempt < QUOTA_TRIES:
                print(f"index ไม่สำเร็จบางไฟล์ รอ {QUOTA_WAIT} วินาที", flush=True)
                time.sleep(QUOTA_WAIT)
        raise SystemExit(f"index ไม่สำเร็จ: {states}")

    def wait(self, listing, expected):
        """รอจนทุกไฟล์ completed หรือ error"""
        deadline = time.time() + 600
        while True:
            docs = self.call("GET", listing, params={"limit": 100})["data"]
            states = {d["name"]: d["indexing_status"] for d in docs}
            if len(states) == expected and set(states.values()) <= {"completed", "error"}:
                return states
            if time.time() > deadline:
                raise SystemExit(f"รอ index เกิน 10 นาที: {states}")
            time.sleep(3)

    def retrieve(self, dataset_id, query, embedding):
        # ค่าของคลัง "นโยบายบริษัท": โหนดที่มีคลังเดียวและปิด rerank ค้นด้วยค่าของคลัง ไม่ใช่ค่าในโหนด
        body = {
            "query": query,
            "retrieval_model": {
                "search_method": "hybrid_search",
                "reranking_enable": False,
                "reranking_mode": "weighted_score",
                "weights": {
                    "weight_type": "customized",
                    "vector_setting": {
                        "vector_weight": 0.8,
                        "embedding_provider_name": PROVIDER,
                        "embedding_model_name": embedding,
                    },
                    "keyword_setting": {"keyword_weight": 0.2},
                },
                "top_k": 4,
                "score_threshold_enabled": True,
                "score_threshold": 0.6,
            },
        }
        records = self.call("POST", f"/datasets/{dataset_id}/retrieve", json=body)["records"]
        return [
            {
                "document": r["segment"]["document"]["name"],
                "content": r["segment"]["content"],
                "score": r["score"],
            }
            for r in records
        ]


def run_retrieval(only):
    RESULTS.mkdir(exist_ok=True)
    dify = Dify()
    questions = load_questions()
    for name, (size, sep, emb) in configs().items():
        out = RESULTS / f"retrieval-{name}.json"
        if out.exists() or (only and name not in only):
            continue
        embedding = EMBEDDINGS[emb]
        dataset_id = dify.dataset(name, embedding)
        dify.index(dataset_id, size, SEPARATORS[sep], embedding)
        rows = []
        for q in questions:
            records = dify.retrieve(dataset_id, q["question"], embedding)
            rows.append(
                {
                    "id": q["id"],
                    "answerable": bool(q["evidence"]),
                    "rank": rank_of(q["evidence"], records),
                    "records": records,
                }
            )
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        s = retrieval_scores(rows)
        print(f"{name}: hit {s['hit_rate']:.2f} mrr {s['mrr']:.2f}", flush=True)


def load_retrieval():
    return {
        name: json.loads(path.read_text(encoding="utf-8"))
        for name in configs()
        if (path := RESULTS / f"retrieval-{name}.json").exists()
    }


def load_answers(name):
    path = RESULTS / f"answers-{name}.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


async def run_answers(only, limit):
    import httpx
    from openai import AsyncOpenAI
    from ragas.llms import llm_factory
    from ragas.metrics.collections import ContextRecall, Faithfulness

    retrieval = load_retrieval()
    if not only and len(retrieval) < len(configs()):
        raise SystemExit("รันรอบ 1 (retrieval) ให้ครบทุกชุดก่อน")
    names = only or pick({n: retrieval_scores(rows) for n, rows in retrieval.items()})

    calls = 0

    async def count(_request):
        nonlocal calls
        calls += 1
        # shortcut: เว้นคงที่ให้ไม่เกินลิมิตต่อนาทีของ free tier, ลดได้เมื่อใช้ paid tier
        await asyncio.sleep(5)

    # ใช้ endpoint แบบ OpenAI-compatible ตามเอกสาร Ragas เรื่อง Gemini
    client = AsyncOpenAI(
        api_key=os.environ["GOOGLE_API_KEY"],
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        max_retries=5,
        http_client=httpx.AsyncClient(event_hooks={"request": [count]}, timeout=120),
    )
    llm = llm_factory(CHAT_MODEL, provider="openai", client=client, max_tokens=4096)
    recall, faithfulness = ContextRecall(llm=llm), Faithfulness(llm=llm)
    questions = {q["id"]: q for q in load_questions()}

    for name in names:
        done = {r["id"] for r in load_answers(name)}
        todo = [r for r in retrieval[name] if r["id"] not in done][:limit]
        for item in todo:
            q = questions[item["id"]]
            contexts = [r["content"] for r in item["records"]]
            before = calls
            # แอปตอบ NOT_FOUND ทันทีเมื่อค้นไม่เจอ จึงไม่เรียกโมเดล
            answer = NOT_FOUND
            if contexts:
                reply = await client.chat.completions.create(
                    model=CHAT_MODEL,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT.format(context="\n".join(contexts))},
                        {"role": "user", "content": q["question"]},
                    ],
                )
                answer = reply.choices[0].message.content.strip()
            row = {"id": item["id"], "answer": answer, "refused": "ไม่พบข้อมูล" in squash(answer)}
            if item["answerable"]:
                row["context_recall"] = 0.0
                row["faithfulness"] = None
                if contexts:
                    result = await recall.ascore(
                        user_input=q["question"], retrieved_contexts=contexts, reference=q["answer"]
                    )
                    row["context_recall"] = result.value
                    result = await faithfulness.ascore(
                        user_input=q["question"], response=answer, retrieved_contexts=contexts
                    )
                    row["faithfulness"] = result.value
            row["llm_calls"] = calls - before
            with open(RESULTS / f"answers-{name}.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"{name} ข้อ {item['id']}: {answer[:60]} (calls {row['llm_calls']})", flush=True)


def mean(values):
    values = [v for v in values if v is not None and not math.isnan(v)]
    return sum(values) / len(values) if values else None


def number(value):
    return "-" if value is None else f"{value:.2f}"


def report():
    retrieval = load_retrieval()
    lines = [
        "# ผลวัดคุณภาพ RAG",
        "",
        "ค่าค้นคืน: hybrid 0.8/0.2, Top K 4, threshold 0.6, chunk overlap 50",
        "",
        "ข้อจำกัด: ใน Dify 1.20.0 โหมด hybrid ใช้คะแนน full-text แทนคะแนน vector เมื่อ chunk ถูกค้นเจอทั้งสองทาง คอลัมน์ embedding ในตารางนี้จึงยังเทียบโมเดลกันไม่ได้",
        "",
        "## รอบ 1: การค้นคืน (ไม่ใช้ LLM)",
        "",
        '| ชุด | chunk | ตัวแบ่ง | embedding | Hit rate | MRR | ข้อ "ไม่รู้" ที่ค้นไม่เจออะไร |',
        "|---|---|---|---|---|---|---|",
    ]
    scores = {n: retrieval_scores(rows) for n, rows in retrieval.items()}
    for name in sorted(scores, key=lambda n: (scores[n]["hit_rate"], scores[n]["mrr"]), reverse=True):
        size, sep, emb = configs()[name]
        s = scores[name]
        mark = " (ของแอป)" if name == BASELINE else ""
        unknown = sum(1 for r in retrieval[name] if not r["answerable"])
        lines.append(
            f"| {name}{mark} | {size} | `{SEPARATORS[sep]!r}` | {EMBEDDINGS[emb]} | "
            f"{s['hit_rate']:.2f} | {s['mrr']:.2f} | {s['unknown_empty']}/{unknown} |"
        )
    lines += [
        "",
        f"## รอบ 2: คำตอบ (Ragas, ตัวตัดสิน {CHAT_MODEL})",
        "",
        '| ชุด | ContextRecall | Faithfulness | ตอบว่าไม่พบทั้งที่มีคำตอบ | ข้อ "ไม่รู้" ตอบถูก | LLM calls |',
        "|---|---|---|---|---|---|",
    ]
    for name, rows in retrieval.items():
        answers = {r["id"]: r for r in load_answers(name)}
        if not answers:
            continue
        known = [answers[r["id"]] for r in rows if r["answerable"] and r["id"] in answers]
        unknown = [answers[r["id"]] for r in rows if not r["answerable"] and r["id"] in answers]
        lines.append(
            f"| {name} | {number(mean(a['context_recall'] for a in known))} | "
            f"{number(mean(a['faithfulness'] for a in known))} | "
            f"{sum(a['refused'] for a in known)}/{len(known)} | "
            f"{sum(a['refused'] for a in unknown)}/{len(unknown)} | "
            f"{sum(a['llm_calls'] for a in answers.values())} |"
        )
    lines += ["", "คำถามมีแค่ 20 ข้อ ความต่างเล็กน้อยไม่พอสรุปว่าชุดไหนดีกว่า", ""]
    (HERE / "results.md").write_text("\n".join(lines), encoding="utf-8")
    print("เขียน results.md แล้ว")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["retrieval", "answers", "report"])
    parser.add_argument("--only", nargs="+", choices=list(configs()), help="รันเฉพาะชุดที่ระบุ")
    parser.add_argument("--limit", type=int, help="รอบ 2: จำนวนข้อสูงสุดต่อชุด (ไว้ทดลอง)")
    args = parser.parse_args()
    if args.step == "retrieval":
        run_retrieval(args.only)
    elif args.step == "answers":
        asyncio.run(run_answers(args.only, args.limit))
    report()


if __name__ == "__main__":
    main()
